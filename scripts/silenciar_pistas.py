"""Mute each speaker's microphone while they are not talking, in a multitrack recording (one track per speaker).

    python silenciar_pistas.py silenciar ana=audio/ana.wav beto=audio/beto.mp4 -o edit/silencios \
        --words ana=edit/transcripts/ana.json --words beto=edit/transcripts/beto.json
    python silenciar_pistas.py silenciar ... --no-silenciar beto --excluir 312.5-330   # creator said "no silenciar"
    python silenciar_pistas.py silenciar ... --solo-plan                                 # decide and report, no audio
    python silenciar_pistas.py timeline edit/silencios/silencios.json entregas/yt/<video>.timeline.json \
        --edl edit/yt/edl.json [--offset 0.04]        # or --map edit/yt/voice_map.json (format of voice_qa.py)

`silenciar` writes `<out>/<speaker>_silenciado.wav` (same rate and channels as the original, 24-bit) and
`<out>/silencios.json`: `{"muted": [{"speaker", "start", "end"}], "totals": {...}, "params": {...}}`, in seconds of
the recording. The tracks must share one clock (Riverside exports them aligned; otherwise align them first).

Who speaks, per 10 ms frame (envelope of cut_energy.py, RMS dBFS):
  - own voice: the track is above its voice threshold (as voice_qa.py: max(floor + 10, p95 - 25) dB) AND above the
    bleed the other tracks predict there (their level minus the measured coupling between both mics) + --margen dB.
    So a laugh, a «claro» or an interruption over the other speaker stays open; the other's voice leaking in does not.
  - words (edit/transcripts/<track>.json, `words` with start/end): every transcribed word keeps its track open, unless
    the same word, at the same time, is in a louder track's transcript and this track never rises above the bleed
    (Whisper transcribing the leak). Without --words it decides by energy only.
Each open stretch gets --antes / --despues seconds of margin (consonants, tails); muted stretches shorter than --minimo
stay open (no pumping); each mute fades in and out over --fundido seconds INSIDE the muted stretch. Attenuation is
--atenuar dB (default 30), or --silencio-total. --no-silenciar SPEAKER and --excluir START-END (recording seconds,
repeatable) leave those untouched.

`timeline` adds `muted: [{speaker, start, end}]` in FILE time to a Frameback `.timeline.json`, mapping recording time
through the cut (EDL ranges with speed, or a voice map with at/speed). Frameback contract (PROTOCOL, BL-163): `speaker`
= `multicam.speakers[].id`, seconds of the deliverable, at most 2000 stretches (more are cut here with a warning;
Frameback drops invalid ones). gbo_render.py does the same when the EDL has `"silencios": "<path to silencios.json>"`.

QA: voice_qa.py on the processed mix with --map pointing to the ORIGINAL tracks must give 0 lost. Needs numpy
(video-use venv) and ffmpeg.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from cut_energy import envelope  # noqa: E402  (RMS in dBFS per 10 ms; also puts ffmpeg-full on PATH)

FR = 100  # envelope frames per second


# ------------------------------------------------------------------ decide ----

def runs(mask: np.ndarray) -> list[tuple[int, int]]:
    """[start, end) of the True stretches."""
    d = np.diff(np.concatenate(([0], mask.astype(np.int8), [0])))
    return list(zip(np.flatnonzero(d == 1).tolist(), np.flatnonzero(d == -1).tolist()))


def voice_threshold(e: np.ndarray) -> float:
    return max(float(np.percentile(e, 10)) + 10.0, float(np.percentile(e, 95)) - 25.0)


def coupling(ej: np.ndarray, thr_j: float, ei: np.ndarray) -> float:
    """dB that track j loses when it leaks into mic i: median gap while j is loud (mostly j alone)."""
    loud = (ej > thr_j) & (ej > np.percentile(ej, 90))
    return float(np.median(ej[loud] - ei[loud])) if loud.sum() >= 50 else 20.0


def norm(t: str) -> str:
    return re.sub(r"[^\w]", "", t.lower())


def load_words(path: Path) -> list[dict]:
    doc = json.loads(path.read_text(encoding="utf-8"))
    return [w for w in doc.get("words", doc if isinstance(doc, list) else [])
            if w.get("type", "word") == "word" and str(w.get("text", "")).strip()]


def decide(env: dict[str, np.ndarray], words: dict[str, list[dict]], a: argparse.Namespace) -> dict:
    names = list(env)
    n = max(len(e) for e in env.values())
    env = {k: np.pad(e, (0, n - len(e)), constant_values=-120.0) for k, e in env.items()}
    thr = {k: a.voz_db if a.voz_db is not None else voice_threshold(e) for k, e in env.items()}
    coup = {(j, i): coupling(env[j], thr[j], env[i]) for j in names for i in names if i != j}
    bleed = {i: np.max(np.stack([env[j] - coup[(j, i)] for j in names if j != i]), axis=0) if len(names) > 1
             else np.full(n, -200.0) for i in names}
    pre, post, short = round(a.antes * FR), round(a.despues * FR), round(a.minimo * FR)
    excl = np.zeros(n, bool)
    for lo, hi in a.excluir:
        excl[max(0, round(lo * FR)):round(hi * FR)] = True

    out, report = [], {}
    for i in names:
        own = (env[i] > thr[i]) & (env[i] > bleed[i] + a.margen)
        for b, e in runs(own):   # a click is not speech; words below still protect short ones
            if e - b < 5:
                own[b:e] = False
        keep, as_bleed = own.copy(), 0
        for w in words.get(i, []):
            b, e = int(w["start"] * FR), max(int(w["start"] * FR) + 1, int(np.ceil(w["end"] * FR)))
            mine = bool((env[i][b:e] > bleed[i][b:e] + a.margen).any())
            louder = [j for j in names if j != i and (env[j][b:e] > env[i][b:e]).mean() > 0.5]
            echoed = any(norm(v["text"]) == norm(w["text"]) and v["start"] < w["end"] and v["end"] > w["start"]
                         for j in louder for v in words.get(j, []))
            w["bleed"] = echoed and not mine
            if w["bleed"]:
                as_bleed += 1
                continue
            keep[b:e] = True
        grown = keep.copy()
        for b, e in runs(keep):
            grown[max(0, b - pre):min(n, e + post)] = True
        grown |= excl
        if i in a.no_silenciar:
            grown[:] = True
        mutes = [(b, e) for b, e in runs(~grown) if e - b >= short]
        out += [{"speaker": i, "start": round(b / FR, 2), "end": round(e / FR, 2)} for b, e in mutes]
        total = sum(e - b for b, e in mutes) / FR
        report[i] = {"muted_s": round(total, 2), "of_s": round(len(env[i]) / FR, 2), "stretches": len(mutes),
                     "words_as_bleed": as_bleed, "threshold_db": round(thr[i], 1),
                     "coupling_db": {j: round(coup[(j, i)], 1) for j in names if j != i}}
    out.sort(key=lambda m: (m["start"], m["speaker"]))
    return {"muted": out, "totals": report}


def words_inside(muted: list[dict], words: dict[str, list[dict]]) -> int:
    """Transcribed words of a track (not taken as bleed) that overlap one of its muted stretches."""
    return sum(1 for m in muted for w in words.get(m["speaker"], [])
               if not w.get("bleed") and w["start"] < m["end"] and w["end"] > m["start"])


# ------------------------------------------------------------------- apply ----

def probe(src: Path) -> tuple[int, int]:
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a:0", "-show_entries",
                          "stream=sample_rate,channels", "-of", "json", str(src)],
                         capture_output=True, text=True, check=True).stdout
    s = json.loads(out)["streams"][0]
    return int(s["sample_rate"]), int(s["channels"])


def gain_points(mutes: list[dict], gain: float, fade: float) -> tuple[np.ndarray, np.ndarray]:
    """Breakpoints of the gain curve: 1 outside, `gain` inside, linear ramps of `fade` s inside each stretch."""
    t, g = [0.0], [1.0]
    for m in mutes:
        f = min(fade, (m["end"] - m["start"]) / 2)
        t += [m["start"], m["start"] + f, m["end"] - f, m["end"]]
        g += [1.0, gain, gain, 1.0]
    return np.array(t), np.array(g)


def apply(src: Path, dst: Path, mutes: list[dict], gain: float, fade: float) -> None:
    sr, ch = probe(src)
    bt, bg = gain_points(mutes, gain, fade)
    dec = subprocess.Popen(["ffmpeg", "-v", "error", "-i", str(src), "-vn", "-f", "f32le", "-ac", str(ch),
                            "-ar", str(sr), "-"], stdout=subprocess.PIPE)
    enc = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "f32le", "-ar", str(sr), "-ac", str(ch), "-i", "-",
                            "-c:a", "pcm_s24le", str(dst)], stdin=subprocess.PIPE)
    done, block = 0, sr * 10
    while True:
        raw = dec.stdout.read(block * ch * 4)
        if not raw:
            break
        x = np.frombuffer(raw, np.float32).reshape(-1, ch)
        tt = (done + np.arange(len(x))) / sr
        enc.stdin.write((x * np.interp(tt, bt, bg, left=1.0, right=1.0)[:, None]).astype(np.float32).tobytes())
        done += len(x)
    enc.stdin.close()
    if dec.wait() or enc.wait():
        raise RuntimeError(f"ffmpeg failed on {src}")


# ---------------------------------------------------------------- timeline ----

def map_to_output(muted: list[dict], segments: list[dict]) -> list[dict]:
    """Recording-time stretches → output time through a cut: segments [{start, end, at, speed}] (voice_qa.py map)."""
    out = []
    for m in muted:
        for s in segments:
            lo, hi = max(m["start"], s["start"]), min(m["end"], s["end"])
            if hi - lo < 0.01:
                continue
            sp = s.get("speed", 1.0)
            a, b = s["at"] + (lo - s["start"]) / sp, s["at"] + (hi - s["start"]) / sp
            prev = next((o for o in reversed(out) if o["speaker"] == m["speaker"]), None)
            if prev and abs(prev["end"] - a) < 0.02:
                prev["end"] = round(b, 3)
            else:
                out.append({"speaker": m["speaker"], "start": round(a, 3), "end": round(b, 3)})
    return sorted(out, key=lambda o: (o["start"], o["speaker"]))


def edl_segments(edl: dict, offset: float = 0.0) -> list[dict]:
    """EDL ranges of gbo_render.py → segments with output time `at` (muted ranges have no voice to announce)."""
    segs, at = [], offset
    for r in edl["ranges"]:
        sp = r.get("speed", 1.0)
        if not r.get("mute"):
            segs.append({"start": r["start"], "end": r["end"], "at": at, "speed": sp})
        at += (r["end"] - r["start"]) / sp
    return segs


MAX_MUTED = 2000   # Frameback PROTOCOL: `muted` takes at most 2000 stretches


def fit_contract(muted: list[dict], timeline: dict) -> list[dict]:
    """Frameback `muted` contract: warn on speakers that are not multicam.speakers[].id; keep the longest 2000."""
    ids = {s.get("id") for s in (timeline.get("multicam") or {}).get("speakers", [])}
    bad = sorted({m["speaker"] for m in muted} - ids) if ids else []
    if bad:
        print(f"WARNING: speakers {bad} are not multicam.speakers[].id {sorted(ids)}: Frameback will not match them", file=sys.stderr)
    if len(muted) > MAX_MUTED:
        print(f"WARNING: {len(muted)} stretches; Frameback takes {MAX_MUTED}: keeping the longest", file=sys.stderr)
        muted = sorted(sorted(muted, key=lambda m: m["start"] - m["end"])[:MAX_MUTED], key=lambda m: m["start"])
    return muted


def cmd_timeline(a: argparse.Namespace) -> int:
    muted = json.loads(a.silencios.read_text(encoding="utf-8"))["muted"]
    if a.edl:
        segs = edl_segments(json.loads(a.edl.read_text(encoding="utf-8")), a.offset)
    else:
        segs = [{**s, "at": s["at"] + a.offset} for s in json.loads(a.map.read_text(encoding="utf-8"))["segments"]]
    tl = json.loads(a.timeline.read_text(encoding="utf-8"))
    tl["muted"] = map_to_output(muted, segs)
    tl["muted"] = fit_contract(tl["muted"], tl)
    a.timeline.write_text(json.dumps(tl, ensure_ascii=False, indent=1))
    print(f"timeline: {len(tl['muted'])} muted stretches → {a.timeline.name} (field `muted`)")
    return 0


# -------------------------------------------------------------------- main ----

def pairs(items: list[str], what: str) -> dict[str, Path]:
    out = {}
    for it in items:
        if "=" not in it:
            raise SystemExit(f"silenciar_pistas: {what} wants NAME=PATH, got {it!r}")
        k, v = it.split("=", 1)
        out[k] = Path(v)
    return out


def span(s: str) -> tuple[float, float]:
    lo, hi = (float(x) for x in s.split("-"))
    return lo, hi


def summary(res: dict, top: int = 5) -> str:
    lines = []
    for k, t in res["totals"].items():
        longest = sorted((m for m in res["muted"] if m["speaker"] == k), key=lambda m: m["start"] - m["end"])[:top]
        fmt = ", ".join(f"{int(m['start'] // 60)}:{m['start'] % 60:04.1f}–{int(m['end'] // 60)}:{m['end'] % 60:04.1f}"
                        for m in sorted(longest, key=lambda m: m["start"]))
        lines.append(f"{k}: {t['muted_s']:.1f} s silenced of {t['of_s']:.1f} s ({t['stretches']} stretches; "
                     f"words taken as bleed {t['words_as_bleed']})" + (f"; longest: {fmt}" if fmt else ""))
    return "\n".join(lines)


def cmd_silenciar(a: argparse.Namespace) -> int:
    tracks, wfiles = pairs(a.pistas, "track"), pairs(a.words, "--words")
    for k in list(wfiles) + a.no_silenciar:
        if k not in tracks:
            print(f"silenciar_pistas: unknown speaker {k!r} (tracks: {', '.join(tracks)})", file=sys.stderr)
            return 2
    try:
        env = {k: envelope(p) for k, p in tracks.items()}
        words = {k: load_words(p) for k, p in wfiles.items()}
    except Exception as e:  # missing file, ffmpeg error, bad JSON
        print(f"silenciar_pistas: {type(e).__name__}: {e}", file=sys.stderr)
        return 2
    res = decide(env, words, a)
    gain = 0.0 if a.silencio_total else 10 ** (-abs(a.atenuar) / 20)
    res["params"] = {"atenuar_db": None if a.silencio_total else -abs(a.atenuar), "fundido": a.fundido,
                     "antes": a.antes, "despues": a.despues, "minimo": a.minimo, "margen_db": a.margen,
                     "no_silenciar": a.no_silenciar, "excluir": a.excluir,
                     "mode": "words+energy" if words else "energy only"}
    a.out.mkdir(parents=True, exist_ok=True)
    (a.out / "silencios.json").write_text(json.dumps(res, ensure_ascii=False, indent=1))
    print(summary(res))
    if words:
        print(f"transcribed words inside a muted stretch: {words_inside(res['muted'], words)} (must be 0)")
    else:
        print("no --words: decided by energy only")
    if not a.solo_plan:
        for k, p in tracks.items():
            dst = a.out / f"{k}_silenciado.wav"
            apply(p, dst, [m for m in res["muted"] if m["speaker"] == k], gain, a.fundido)
            print(f"→ {dst}")
    print(f"→ {a.out / 'silencios.json'}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("silenciar", help="decide and mute (one track per speaker)")
    s.add_argument("pistas", nargs="+", metavar="NAME=PATH", help="original track of each speaker (wav, or mp4 audio)")
    s.add_argument("-o", "--out", type=Path, required=True, help="output folder (processed tracks + silencios.json)")
    s.add_argument("--words", action="append", default=[], metavar="NAME=JSON", help="word transcript of that track")
    s.add_argument("--atenuar", type=float, default=30.0, help="dB of attenuation while muted (default 30)")
    s.add_argument("--silencio-total", action="store_true", help="full silence instead of --atenuar")
    s.add_argument("--fundido", type=float, default=0.05, help="fade in/out of each mute, s (default 0.05)")
    s.add_argument("--antes", type=float, default=0.15, help="margin kept open before speech, s (default 0.15)")
    s.add_argument("--despues", type=float, default=0.30, help="margin kept open after speech, s (default 0.30)")
    s.add_argument("--minimo", type=float, default=0.60, help="shortest muted stretch, s (default 0.6)")
    s.add_argument("--margen", type=float, default=6.0, help="dB above the predicted bleed that count as own voice")
    s.add_argument("--voz-db", type=float, default=None, help="voice threshold for every track (dBFS; default auto)")
    s.add_argument("--no-silenciar", action="append", default=[], metavar="SPEAKER", help="leave this track as is")
    s.add_argument("--excluir", action="append", default=[], type=span, metavar="START-END",
                   help="recording seconds never muted on any track (repeatable)")
    s.add_argument("--solo-plan", action="store_true", help="write silencios.json and the report, no audio")
    t = sub.add_parser("timeline", help="add `muted` (file time) to a Frameback .timeline.json")
    t.add_argument("silencios", type=Path)
    t.add_argument("timeline", type=Path)
    g = t.add_mutually_exclusive_group(required=True)
    g.add_argument("--edl", type=Path, help="EDL of gbo_render.py (ranges, recording time = source time)")
    g.add_argument("--map", type=Path, help="voice map of voice_qa.py (segments with at/speed)")
    t.add_argument("--offset", type=float, default=0.0, help="seconds before the cut starts in the file (cover)")
    a = ap.parse_args()
    return cmd_silenciar(a) if a.cmd == "silenciar" else cmd_timeline(a)


if __name__ == "__main__":
    sys.exit(main())
