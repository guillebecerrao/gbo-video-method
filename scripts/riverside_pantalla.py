"""Riverside screen share: padding or not, offset and active spans (stdlib + ffmpeg/ffprobe).

Riverside records screen shares WITHOUT audio, so they cannot be aligned by sound. Downloaded with the padding option
the file lasts as long as the session, starts at session t=0 and is black while nobody shares (offset 0; the active
spans come from blackdetect). Without padding it starts when the share started: the offset has to come from the
image or from the creator.

    python edit/riverside_pantalla.py <pantalla.mp4> <referencia.mp4> [--json out.json] [--no-image]

`referencia` is the session clock: the Riverside mix (`riverside_edit_*`, usually shows the screen) or a raw camera
that spans the whole session (raw cameras can be split in segments: then they are not a valid duration reference).
Prints a readable summary and, at the end, one JSON line (or `--json FILE`):
`{padding, offset, confidence, spans, ...}`. `offset` is the session second at which the screen file starts
(`session_t = offset + screen_t`); `confidence` is `alta|media|baja|n/a`. With `baja` or no match, ask the creator for
the minute at which they started sharing. `--no-image` skips the visual search.

Image search (no padding): the per-frame change of both videos (2 fps, 32x18 grey) is correlated and the best lag is
reported; confidence compares the best peak with the best one outside a +-10 s neighbourhood.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys

TOL_ABS, TOL_REL = 5.0, 0.01  # duration tolerance: max(5 s, 1 %)
SAMPLE_FPS = 2
W, H = 32, 18


def duration(path: str) -> float:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path],
                         capture_output=True, text=True, check=True).stdout.strip()
    return float(out)


def black_spans(path: str, dur: float, min_black: float = 1.0) -> list[tuple[float, float]]:
    p = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", path, "-an", "-vf",
                        f"scale=320:-2,blackdetect=d={min_black}:pix_th=0.10", "-f", "null", "-"],
                       capture_output=True, text=True)
    spans, start = [], None
    for line in p.stderr.splitlines():
        m = re.search(r"black_start:([\d.]+)", line)
        if m:
            start = float(m.group(1))
        m = re.search(r"black_end:([\d.]+)", line)
        if m and start is not None:
            spans.append((start, float(m.group(1))))
            start = None
    if start is not None:  # black until the end
        spans.append((start, dur))
    return spans


def active_spans(black: list[tuple[float, float]], dur: float, min_len: float = 1.0) -> list[tuple[float, float]]:
    out, t = [], 0.0
    for s, e in black + [(dur, dur)]:
        if s - t >= min_len:
            out.append((round(t, 2), round(s, 2)))
        t = max(t, e)
    return out


def change_series(path: str) -> list[float]:
    """Mean absolute difference between consecutive 32x18 grey frames at SAMPLE_FPS."""
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-i", path, "-an", "-vf",
                          f"fps={SAMPLE_FPS},scale={W}:{H},format=gray", "-f", "rawvideo", "-"],
                         stdout=subprocess.PIPE)
    n, prev, out = W * H, None, []
    while True:
        buf = p.stdout.read(n)
        if len(buf) < n:
            break
        if prev is not None:
            out.append(sum(abs(a - b) for a, b in zip(buf, prev)) / n)
        prev = buf
    p.wait()
    return out


def norm(x: list[float]) -> list[float]:
    # clip to damp huge jumps (cuts of the layout), then z-score
    s = sorted(x)
    cap = s[int(len(s) * 0.98)] if s else 0
    x = [min(v, cap) for v in x]
    m = sum(x) / len(x)
    sd = (sum((v - m) ** 2 for v in x) / len(x)) ** 0.5 or 1.0
    return [(v - m) / sd for v in x]


def locate(screen: list[float], ref: list[float]) -> tuple[float, str, float] | None:
    a, b = norm(screen), norm(ref)
    n = len(a)
    if len(b) < n:
        return None
    scores = []
    for lag in range(len(b) - n + 1):
        scores.append(sum(a[i] * b[lag + i] for i in range(n)) / n)
    best = max(range(len(scores)), key=scores.__getitem__)
    far = [s for i, s in enumerate(scores) if abs(i - best) > 10 * SAMPLE_FPS]
    second = max(far) if far else 0.0
    top = scores[best]
    margin = top - second
    conf = "alta" if top >= 0.35 and margin >= 0.15 else "media" if top >= 0.2 and margin >= 0.08 else "baja"
    return best / SAMPLE_FPS, conf, round(top, 3)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("screen")
    ap.add_argument("reference")
    ap.add_argument("--json", dest="json_out")
    ap.add_argument("--no-image", action="store_true")
    a = ap.parse_args()

    ds, dr = duration(a.screen), duration(a.reference)
    tol = max(TOL_ABS, TOL_REL * dr)
    black = black_spans(a.screen, ds)
    lead = black[0][1] - black[0][0] if black and black[0][0] < 0.5 else 0.0
    spans = active_spans(black, ds)
    res: dict = {"screen_duration": round(ds, 2), "reference_duration": round(dr, 2), "leading_black": round(lead, 2),
                 "spans": spans}
    if abs(ds - dr) <= tol:
        res.update(padding=True, offset=0.0, confidence="alta")
        lines = [f"Con padding: dura {ds:.1f}s contra {dr:.1f}s de la referencia (tolerancia {tol:.1f}s).",
                 "Offset 0: el archivo empieza en t=0 de la sesión.",
                 "Tramos activos (segundos de la sesión): " + (", ".join(f"{s:.1f}-{e:.1f}" for s, e in spans) or "ninguno")]
    else:
        res.update(padding=False, offset=None, confidence="n/a")
        lines = [f"Sin padding: dura {ds:.1f}s y la referencia {dr:.1f}s; el archivo empieza al compartir.",
                 "No tiene audio: no se alinea por sonido."]
        if spans and (len(spans) > 1 or spans[0] != (0.0, round(ds, 2))):
            lines.append("Tiene tramos negros internos; tramos activos (segundos del archivo): "
                         + ", ".join(f"{s:.1f}-{e:.1f}" for s, e in spans))
        found = None
        if not a.no_image and ds < dr:
            found = locate(change_series(a.screen), change_series(a.reference))
        if found:
            off, conf, score = found
            res.update(offset=round(off, 1), confidence=conf, correlation=score)
            m, s = divmod(off, 60)
            lines.append(f"Offset propuesto por imagen: {off:.1f}s ({int(m)}:{s:04.1f} de la sesión), confianza {conf} "
                         f"(correlación {score}).")
            if conf == "baja":
                res["offset"] = None
                lines.append("Confianza baja: no usar. Pide al creador el minuto en que empezó a compartir.")
        else:
            lines.append("Sin propuesta por imagen: pide al creador el minuto en que empezó a compartir pantalla.")
    print("\n".join(lines))
    js = json.dumps(res, ensure_ascii=False)
    if a.json_out:
        with open(a.json_out, "w") as f:
            f.write(js + "\n")
    else:
        print(js)


if __name__ == "__main__":
    sys.exit(main())
