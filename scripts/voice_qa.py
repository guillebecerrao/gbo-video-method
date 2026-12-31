"""Compare the rendered voice with the original recordings: voice lost inside a cut, and cuts in the middle of a word.

    python voice_qa.py <render> --edl edit/<piece>/edl.json              # EDL of gbo_render.py (one voice track)
    python voice_qa.py <render> --map edit/<piece>/voice_map.json        # any other cut, e.g. one track per speaker

<render> is the video or audio WITHOUT music (gbo_render.py output before mix_audio.py, or the voice stem): music fills
the holes and hides them. The map lists what should be heard, in seconds; segments may overlap (several speakers):

    {"segments": [{"src": "../audio/voz_raw.wav", "start": 12.4, "end": 20.1, "at": 0.0, "speed": 1.0}]}

`src` must be the ORIGINAL track, never one already gated or denoised: that is what hides the loss.
`lost`: the original has voice and the render is --drop dB below the usual level of that segment for --min seconds.
`cut`: the original has voice on both sides of the cut (a clipped word), unless the next segment continues it.
At the end of a segment, "voice on both sides" = all 8 frames of 10 ms on each side are over the threshold. At the start,
6 of 8 per side are enough if the 2 next to the cut are among them, so a soft frame or two does not hide a clipped word
onset. A cut right after an almost silent onset can still pass.
--only START-END (output seconds) reports only what falls in that stretch, e.g. after a change to one range.
Exit 0 = clean, 1 = findings (one line each, output time), 2 = bad input. Needs numpy (video-use venv).
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from cut_energy import envelope  # noqa: E402  (RMS in dBFS per 10 ms)


CUT_FRAMES = 8    # 10 ms frames looked at on each side of a cut
CUT_VOICED = 6    # at a segment start: how many of those need voice
CUT_ADJACENT = 2  # at a segment start: frames next to the cut that all need voice


def voice_at_cut(voiced: np.ndarray, side: str) -> bool:
    """`voiced`: the CUT_FRAMES before a cut and the CUT_FRAMES after it. `side`: "start" or "end" of the segment."""
    if side == "end":
        return bool(voiced.all())
    before, after = voiced[:CUT_FRAMES], voiced[CUT_FRAMES:]
    return bool(before.sum() >= CUT_VOICED and after.sum() >= CUT_VOICED
                and before[-CUT_ADJACENT:].all() and after[:CUT_ADJACENT].all())


def load_segments(a: argparse.Namespace) -> list[dict]:
    path = (a.edl or a.map).resolve()
    doc = json.loads(path.read_text(encoding="utf-8"))
    place = lambda v: (Path(v) if Path(v).is_absolute() else path.parent / v).resolve()  # noqa: E731
    segs = []
    if a.map:
        for s in doc["segments"]:
            segs.append({**s, "src": place(s["src"]), "speed": s.get("speed", 1.0)})
        return segs
    at = a.offset
    for r in doc["ranges"]:
        speed = r.get("speed", 1.0)
        if not r.get("mute"):
            segs.append({"src": place(doc["sources"][r["source"]]), "start": r["start"], "end": r["end"],
                         "at": at, "speed": speed})
        at += (r["end"] - r["start"]) / speed
    return segs


def runs(mask: np.ndarray, join: int) -> list[tuple[int, int]]:
    """[start, end) of the True stretches; stretches separated by <= join frames are one."""
    idx = np.flatnonzero(mask)
    if not len(idx):
        return []
    parts = np.split(idx, np.flatnonzero(np.diff(idx) > join + 1) + 1)
    return [(int(p[0]), int(p[-1]) + 1) for p in parts]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("render", type=Path)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--edl", type=Path)
    g.add_argument("--map", type=Path)
    ap.add_argument("--offset", type=float, default=0.0, help="with --edl: output time of the first range (cover frames)")
    ap.add_argument("--drop", type=float, default=15.0, help="dB below the segment's usual level that count as lost")
    ap.add_argument("--min", type=float, default=0.12, help="shortest loss reported (s)")
    ap.add_argument("--voice-db", type=float, default=None, help="voice threshold of the originals (dBFS; default: auto)")
    ap.add_argument("--only", metavar="START-END", help="report only findings in this output stretch (seconds)")
    ap.add_argument("--max-lines", type=int, default=40)
    a = ap.parse_args()
    only = None
    if a.only:
        try:
            lo, hi = (float(x) for x in a.only.split("-"))
            only = (lo, hi)
        except ValueError:
            print("voice_qa: --only wants START-END in seconds, e.g. 12.5-31", file=sys.stderr)
            return 2
    try:
        segs = load_segments(a)
        out = envelope(a.render)
        env = {p: envelope(p) for p in {s["src"] for s in segs}}
    except Exception as e:  # unreadable JSON, missing key or file, ffmpeg error
        print(f"voice_qa: {type(e).__name__}: {e}", file=sys.stderr)
        return 2
    if not segs:
        print("voice_qa: no voice segments", file=sys.stderr)
        return 2
    thr = {p: a.voice_db if a.voice_db is not None
           else max(float(np.percentile(e, 10)) + 10.0, float(np.percentile(e, 95)) - 25.0) for p, e in env.items()}

    # the original on the output clock, per segment
    n = len(out)
    for s in segs:
        i0 = max(0, round(s["at"] * 100))
        i1 = min(n, round((s["at"] + (s["end"] - s["start"]) / s["speed"]) * 100))
        src_i = np.round((s["start"] + (np.arange(i0, i1) / 100 - s["at"]) * s["speed"]) * 100).astype(int)
        e = env[s["src"]]
        s["i0"], s["lvl"] = i0, e[np.clip(src_i, 0, len(e) - 1)]
    loudest = np.full(n, -200.0)
    for s in segs:
        sl = slice(s["i0"], s["i0"] + len(s["lvl"]))
        loudest[sl] = np.maximum(loudest[sl], s["lvl"])
    # tolerate +-40 ms between clocks: best render level around each frame
    pad = np.pad(out, 4, mode="edge")
    near = np.max(np.stack([pad[k:k + n] for k in range(9)]), axis=0)

    found, missing = [], 0.0
    gains = {}
    for s in segs:   # usual gain per original track (median over voiced frames), for segments too short to have their own
        voiced = s["lvl"] > thr[s["src"]]
        gains.setdefault(s["src"], []).append((near[s["i0"]:s["i0"] + len(voiced)] - s["lvl"])[voiced])
    gains = {p: float(np.median(np.concatenate(v))) if sum(map(len, v)) else 0.0 for p, v in gains.items()}
    for s in segs:
        sl = slice(s["i0"], s["i0"] + len(s["lvl"]))
        # quieter than another track here = bleed from the other speaker, not a loss
        voiced = (s["lvl"] > thr[s["src"]]) & (s["lvl"] >= loudest[sl] - 1)
        for b, e in runs(voiced & (near[sl] < s["lvl"] + gains[s["src"]] - a.drop), 3):
            if (e - b) / 100 >= a.min:
                found.append(((s["i0"] + b) / 100, "lost", (e - b) / 100, s))
                missing += (e - b) / 100
        src = env[s["src"]]
        for side, t in (("start", s["start"]), ("end", s["end"])):
            k = round(t * 100)
            if k < CUT_FRAMES or k + CUT_FRAMES > len(src):
                continue
            joined = any(o is not s and o["src"] == s["src"] and
                         abs((o["end"] if side == "start" else o["start"]) - t) < 0.05 for o in segs)
            if not joined and voice_at_cut(src[k - CUT_FRAMES:k + CUT_FRAMES] > thr[s["src"]], side):
                at = s["at"] + (0 if side == "start" else (s["end"] - s["start"]) / s["speed"])
                found.append((at, "cut", 0.0, {**s, "side": side}))
    expected = max((s["at"] + (s["end"] - s["start"]) / s["speed"] for s in segs))
    if n / 100 < expected - 0.5:
        print(f"short render: {n / 100:.2f} s, the cut needs {expected:.2f} s")
        missing += expected - n / 100
        found.append((n / 100, "short", expected - n / 100, segs[-1]))
    if only:
        found = [f for f in found if f[1] == "short" or only[0] - 0.1 <= f[0] <= only[1] + 0.1]
        missing = sum(f[2] for f in found if f[1] in ("lost", "short"))
    found.sort(key=lambda f: f[0])
    for at, kind, dur, s in found[:a.max_lines]:
        if kind == "short":
            continue
        src_t = s["start"] + (at - s["at"]) * s["speed"]
        what = f"lost {dur:.2f} s of voice" if kind == "lost" else f"cut inside voice ({s['side']} of segment)"
        print(f"{int(at // 60)}:{at % 60:05.2f}  {what}  · {s['src'].name} @ {src_t:.2f}")
    if len(found) > a.max_lines:
        print(f"… and {len(found) - a.max_lines} more")
    lost = sum(f[1] == "lost" for f in found)
    print(f"voice_qa: {lost} lost stretches ({missing:.2f} s), {sum(f[1] == 'cut' for f in found)} cuts inside voice, "
          f"{len(segs)} segments")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
