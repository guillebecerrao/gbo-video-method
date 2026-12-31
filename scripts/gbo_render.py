"""GBO vertical render — project script on top of video-use helpers.

Adds what render.py doesn't cover for gbo-video:
  - punch-ins per range (hard cut 1.00 → punch_scale, via zoompan on `it`)
  - B-roll inserts (silent video over the talking head; voice continues)
  - ASS captions per estilo.md: 2–4 word chunks, sentence case, 1 emphasis word
    per chunk in an accent color, lower third inside the safe zone, 80 ms fade-in
Reuses render.py: concat_segments, build_final_composite (subtitles LAST),
apply_loudnorm_two_pass (-14 LUFS / -1 dBTP).

Usage (run with video-use's venv):
    python edit/gbo_render.py edit/edl.json --preview -o entregas/reel/ia_charla-agentes_reel_v01.mp4   # 540×960, fast
    python edit/gbo_render.py edit/edl.json -o entregas/reel/ia_charla-agentes_reel_v02.mp4             # 1080×1920 final
    The output gets the ratio of its real size (BL-011; both sizes are 9:16): -o …_reel_v01.mp4 writes
    …_reel_9x16_v01.mp4 (+ its sidecars); an -o that declares another ratio is refused.
    Pass -o with a name per references/nombres.md (one counter from preview to final) in entregas/<piece>/
    (what the creator reviews, one folder per piece: reel | yt | feed | reel-N-slug; created if missing; then
    edit/deliver.py archives the previous version). Without -o the default is
    edit/preview_vertical.mp4 / edit/final_vertical.mp4: a check render, not a deliverable. Projects without
    proyecto.json (before the folder template) keep rendering to edit/.
    Next to the output only the deliverable sidecars are written (<out>.timeline.json); intermediates
    (<stem>.cards.json, captions, work_*/) stay in edit/.

Optional EDL keys:
    "hflip": true            mirror-correct selfie footage (text on clothes/objects reads backwards)
    "grade": "<ffmpeg vf>"   color grade applied in the same pass (e.g. eq=…,colorbalance=…,curves=…)
    "color_chain": "<ffmpeg vf>"  source conversion applied BEFORE the grade (e.g. HLG/PQ → SDR bt709 with
                             zscale+tonemap, or a log LUT). Decide it from the metadata, never from the camera model.
    "fps": 30                output frame rate (default 24)
    per range: "speed": 1.2  (setpts/atempo; captions and sidecar follow), "mute": true (silence that range)
    per b-roll: "at": [range_index, source_time]   anchor resolved to output time (survives re-cuts)
    "cards": [{"from": [i, t] | seconds, "to": [i, t] | seconds | "end", ...}]  timed overlays resolved to
                             output time and written to edit/<out stem>.cards.json (for Remotion props)
    "cover": "<stem>" | null  cover that opens the video (by aspect ratio: 9:16 cover-9x16, 16:9 thumb-16x9, 4:5 cover-4x5):
                             the asset's full stem, resolved only inside entregas/<piece>/ (publicacion/<artifact>/ or
                             the piece folder); null = no cover. --cover overrides it (and also takes a path)
    "cover_frames": 1        cover frames at the start (default 1; 0 = no cover frames, cover art only). The cover is
                             composed in the final encode, audio is delayed cover_frames/fps, the cover goes in as MP4
                             cover art (v:1 attached_pic; --no-cover-art) and the sidecars are in file time
    "silencios": "silencios/silencios.json"   multitrack: stretches muted by silenciar_pistas.py (recording time =
                             source time); the timeline sidecar declares them as `muted` in file time (Frameback contract)
    caption_style.rounded: true   rounded box drawn in ASS behind each chunk (needs PIL + the caption font file,
                             GBO_CAPTION_FONT_FILE); size / y optional
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

# ffmpeg with libass/drawtext: GBO_FFMPEG_DIR, or Homebrew's keg-only ffmpeg-full if present.
_ff = os.environ.get("GBO_FFMPEG_DIR", "/opt/homebrew/opt/ffmpeg-full/bin")
if Path(_ff).is_dir():
    os.environ["PATH"] = _ff + os.pathsep + os.environ["PATH"]
# video-use checkout (its helpers/render.py is reused): VIDEO_USE_DIR, default ~/Developer/video-use.
sys.path.insert(0, str(Path(os.environ.get("VIDEO_USE_DIR", Path.home() / "Developer/video-use")) / "helpers"))
import render  # noqa: E402
# procesos.py va junto a este script; una copia suelta (p. ej. en edit/ sin procesos.py) lo busca en la skill instalada
# y, si tampoco está, usa una alternativa mínima que se comporta como antes (sin detener nietos al interrumpir).
try:
    from procesos import run_group, ejecutar_main  # noqa: E402
except ImportError:
    sys.path.insert(0, str(Path.home() / ".claude/skills/gbo-video/scripts"))
    try:
        from procesos import run_group, ejecutar_main  # noqa: E402
    except ImportError:
        run_group = subprocess.run

        def ejecutar_main(fn) -> int:
            try:
                return fn() or 0
            except KeyboardInterrupt:
                print("interrumpido", file=sys.stderr)
                return 130
# deliver.py (stdlib, next to this script in scripts/ or in the project's edit/): names and aspect ratios (BL-011)
sys.path.insert(0, str(Path(__file__).resolve().parent))


def _load_deliver(*names):
    """deliver.py next to this script; if that copy predates BL-011 (an old edit/ copy), the skill's own one."""
    import importlib.util
    here = Path(__file__).resolve().parent
    for d in (here, Path.home() / ".claude/skills/gbo-video/scripts"):
        f = d / "deliver.py"
        if not f.is_file():
            continue
        spec = importlib.util.spec_from_file_location(f"gbo_deliver_{abs(hash(str(f)))}", f)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        if all(hasattr(mod, n) for n in names):
            return [getattr(mod, n) for n in names]
    sys.exit("deliver.py con soporte de ratio (BL-011) no encontrado: copia scripts/deliver.py junto a este script")


(name_with_ratio,) = _load_deliver("name_with_ratio")
# modo_revision.py (BL-041), igual que procesos.py: junto a este script o en la skill instalada
try:
    import modo_revision  # noqa: E402
except ImportError:
    sys.path.append(str(Path.home() / ".claude/skills/gbo-video/scripts"))
    try:
        import modo_revision  # noqa: E402
    except ImportError:
        modo_revision = None

FPS = "24"
HFLIP = False  # set from edl["hflip"]: mirror-correct selfie footage
GRADE = ""     # set from edl["grade"]: ffmpeg filter chain (color grade)
COLOR = ""     # set from edl["color_chain"]: source conversion (HDR→SDR / log LUT), runs before GRADE
def hex_to_ass(h: str) -> str:
    h = h.lstrip("#")
    return f"&H00{h[4:6]}{h[2:4]}{h[0:2]}&".upper().replace("&H00", "&H00", 1)


# Defaults for burned-in captions; override per project in the EDL (caption_style.accent_hex) or via env.
ACCENT_ASS = hex_to_ass(os.environ.get("GBO_CAPTION_ACCENT", "#4DA3FF"))   # never yellow
FONT = os.environ.get("GBO_CAPTION_FONT", "Inter")  # must be installed system-wide (libass)
DANGLING = {"un", "una", "el", "la", "los", "las", "de", "del", "a", "al", "en", "y", "que",
            "su", "sus", "con", "por", "para", "o", "e", "se", "lo", "te", "mi"}


# ---------------------------------------------------------------- video ----

def run(cmd: list[str]) -> None:
    r = run_group(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
    if r.returncode != 0:
        sys.exit(f"ffmpeg failed:\n{' '.join(cmd)}\n{r.stderr[-2000:]}")


def encode_args(preview: bool) -> list[str]:
    if preview:
        return ["-c:v", "libx264", "-preset", "veryfast", "-crf", "28"]
    return ["-c:v", "libx264", "-preset", "slow", "-crf", "18"]


def extract_range(src: Path, start: float, end: float, punches: list[list[float]],
                  scale: float, W: int, H: int, out: Path, preview: bool,
                  voice_chain: str = "", mute: bool = False, speed: float = 1.0) -> None:
    dur = end - start
    pre = (f"setpts=(PTS-STARTPTS)/{speed}," if speed != 1 else "") + video_pre()
    if punches:
        cond = "+".join(f"between(it,{(a - start) / speed:.3f},{(b - start) / speed:.3f})" for a, b in punches)
        vf = (pre + f"scale={W * 2}:{H * 2},setsar=1,"
              f"zoompan=z='if({cond},{scale},1)':x='iw/2-(iw/zoom/2)':y='(ih-ih/zoom)*0.08'"
              f":d=1:s={W}x{H}:fps={FPS}")
    else:
        vf = pre + f"scale={W}:{H},setsar=1"
    dur = dur / speed   # output length; "-t" below is an output option
    af = (f"atempo={speed}," if speed != 1 else "") + ("volume=0," if mute else "") + (voice_chain + "," if voice_chain else "") + f"afade=t=in:st=0:d=0.03,afade=t=out:st={max(0, dur - 0.03):.3f}:d=0.03"
    run(["ffmpeg", "-y", "-ss", f"{start:.3f}", "-i", str(src), "-t", f"{dur:.3f}",
         "-vf", vf, "-af", af, *encode_args(preview), "-pix_fmt", "yuv420p", "-r", FPS,
         "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-movflags", "+faststart", str(out)])


def video_pre() -> str:
    """Source conversion → grade → mirror fix, as a vf prefix ('' when nothing is set)."""
    chain = [c for c in (COLOR, GRADE, "hflip" if HFLIP else "") if c]
    return ",".join(chain) + "," if chain else ""


def extract_broll(src: Path, start: float, dur: float, W: int, H: int, out: Path,
                  preview: bool) -> None:
    run(["ffmpeg", "-y", "-ss", f"{start:.3f}", "-i", str(src), "-t", f"{dur:.3f}",
         "-vf", "".join(c + "," for c in (COLOR, GRADE) if c) + f"scale={W}:{H},setsar=1", "-an", *encode_args(preview),
         "-pix_fmt", "yuv420p", "-r", FPS, str(out)])


def probe_duration(p: Path) -> float:
    return float(run_group(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                                 "-of", "csv=p=0", str(p)], capture_output=True, text=True).stdout)


# ----------------------------------------------------------------- cover ----
# The chosen cover opens the video for `coverFrames` frames (composed in the final render, never a second pass) and
# goes into the MP4 as cover art (attached_pic, v:1). The artifact follows the video's aspect ratio (PROTOCOL §10.10,
# 2 % tolerance): 9:16 → cover-9x16, 16:9 → thumb-16x9, 4:5 → cover-4x5 (all scaled to the video size); any other
# ratio gets no cover. Every sidecar is in file time: content times + coverFrames/fps.

COVER_IMAGE_EXT = (".jpg", ".jpeg", ".png", ".webp")
COVER_ARTIFACT_RE = re.compile(r"_(?P<artifact>cover-9x16|cover-4x5|thumb-16x9)(?:_[a-z])?_(?:v\d{2,}|final)$")


COVER_FOR_RATIO = (("cover-9x16", 9 / 16), ("thumb-16x9", 16 / 9), ("cover-4x5", 4 / 5))
RATIO_TOLERANCE = 0.02


def cover_artifact_for_size(W: int, H: int) -> str | None:
    """The cover artifact a W×H video takes (§10.10), or None for any other aspect ratio."""
    r = W / H
    return next((art for art, want in COVER_FOR_RATIO if abs(r - want) / want <= RATIO_TOLERANCE), None)


def cover_artifact(stem: str) -> str | None:
    m = COVER_ARTIFACT_RE.search(stem)
    return m.group("artifact") if m else None


def resolve_cover(spec: str | None, piece_dir: Path, W: int, H: int, allow_path: bool = False) -> Path | None:
    """Cover file for a video of W×H delivered in `piece_dir` (entregas/<pieza>/).

    `spec` is the full stem of the asset (`…_reel_cover-9x16_b_v02`), an identifier resolved only inside the piece:
    `publicacion/<artefacto>/` (BL-009), the piece folder itself (0.6.0), then the same two under `anteriores/`.
    With `allow_path` (only `--cover` on the command line) an explicit image path is also accepted.
    """
    if spec is None or str(spec).strip() == "":
        return None
    s = str(spec).strip()
    want = cover_artifact_for_size(W, H)
    if want is None:
        sys.exit(f"cover {s!r}: un video de {W}×{H} no lleva portada (solo 9:16, 16:9 y 4:5; PROTOCOL §10.10)")
    looks_like_path = "/" in s or "\\" in s or Path(s).suffix.lower() in COVER_IMAGE_EXT
    if looks_like_path:
        if not allow_path:
            sys.exit(f"cover {s!r}: en el EDL va el stem completo del asset, nunca una ruta (--cover sí acepta rutas)")
        p = Path(s).expanduser().resolve()
        if not p.is_file() or p.suffix.lower() not in COVER_IMAGE_EXT:
            sys.exit(f"cover {s!r}: no existe o no es jpg|jpeg|png|webp")
    else:
        if s in (".", "..") or s.startswith("."):
            sys.exit(f"cover {s!r}: no es un stem válido")
        art = cover_artifact(s)
        if art is None:
            sys.exit(f"cover {s!r}: el stem debe ser de un `{want}` (…_{want}[_<letra>]_vNN), ver references/nombres.md")
        dirs = [piece_dir / "publicacion" / art, piece_dir,
                piece_dir / "anteriores" / "publicacion" / art, piece_dir / "anteriores"]
        p = next((d / f"{s}{ext}" for d in dirs for ext in COVER_IMAGE_EXT if (d / f"{s}{ext}").is_file()), None)
        if p is None:
            sys.exit(f"cover {s!r}: no está en {piece_dir}/publicacion/{art}/ ni en {piece_dir}/ (ni en anteriores/)")
    art = cover_artifact(p.stem)
    if art is not None and art != want:
        sys.exit(f"cover {p.name}: un video de {W}×{H} lleva un `{want}`, no `{art}`")
    if art is None:   # explicit path without a canonical name: its aspect ratio has to match the video's
        r = run_group(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height",
                            "-of", "csv=p=0", str(p)], capture_output=True, text=True)
        try:
            iw, ih = (int(x) for x in r.stdout.strip().split(",")[:2])
        except ValueError:
            sys.exit(f"cover {p}: no se pudo leer la imagen")
        if cover_artifact_for_size(iw, ih) != want:
            sys.exit(f"cover {p.name}: {iw}×{ih} no calza con un video de {W}×{H} (lleva un `{want}`)")
    return p


def piece_folder(out: Path) -> Path:
    """Folder where the covers of this piece live: the output's own, or entregas/<piece>/ when the render waits for QA in
    <project>/edit/<piece>/staging/ (references/orquestacion.md)."""
    d = out.resolve().parent
    if d.name == "staging" and d.parent.parent.name == "edit":
        delivered = d.parent.parent.parent / "entregas" / d.parent.name
        if delivered.is_dir():
            return delivered
    return out.parent


def cover_settings(cli_cover: str | None, no_cover: bool, cli_frames: int | None, edl: dict,
                   piece_dir: Path, W: int, H: int) -> tuple[Path | None, int]:
    """(cover file or None, coverFrames). CLI over EDL (`cover`: stem | null, `cover_frames`: n, default 1)."""
    frames = cli_frames if cli_frames is not None else int(edl.get("cover_frames", 1))
    if frames < 0:
        sys.exit("coverFrames debe ser >= 0")
    if no_cover:
        return None, 0
    if cli_cover is not None:
        cover = resolve_cover(cli_cover, piece_dir, W, H, allow_path=True)
    else:
        cover = resolve_cover(edl.get("cover"), piece_dir, W, H)
    return cover, (frames if cover else 0)


def cover_input(cover: Path, n: int, fps: str) -> list[str]:
    """ffmpeg input args for the looped cover still (enough frames for `n`)."""
    return ["-loop", "1", "-framerate", fps, "-t", f"{(n + 1) / float(eval_fps(fps)):.4f}", "-i", str(cover)]


def cover_filter(idx: int, n: int, W: int, H: int, fps: str, label: str = "cov") -> str:
    """Filter that turns input `idx` (the looped cover) into exactly `n` frames of W×H."""
    return (f"[{idx}:v]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},setsar=1,"
            f"format=yuv420p,fps={fps},trim=end_frame={n},setpts=PTS-STARTPTS[{label}]")


def cover_delay_samples(n: int, fps: str, sr: int = 48000) -> int:
    return int(round(n * sr / eval_fps(fps)))


def eval_fps(fps) -> float:
    s = str(fps)
    if "/" in s:
        a, b = s.split("/", 1)
        return float(a) / float(b)
    return float(s)


def cover_art_args(cover: Path, idx: int) -> list[str]:
    """Map input `idx` (the cover image) as v:1 attached_pic. jpg/png are copied; anything else becomes mjpeg."""
    codec = "copy" if cover.suffix.lower() in (".jpg", ".jpeg", ".png") else "mjpeg"
    return ["-map", f"{idx}:v", "-c:v:1", codec, "-disposition:v:1", "attached_pic"]


def shift_timeline(sidecar: dict, offset: float, n: int, cover: Path | None) -> dict:
    """Content time → file time: every item start/end and the duration + offset; declares coverFrames/cover."""
    if offset:
        for tr in sidecar.get("tracks", []):
            for it in tr.get("items", []):
                for k in ("start", "end"):
                    if isinstance(it.get(k), (int, float)):
                        it[k] = round(it[k] + offset, 3)
        for m in sidecar.get("muted", []):
            m["start"], m["end"] = round(m["start"] + offset, 3), round(m["end"] + offset, 3)
        sidecar["duration"] = round(sidecar["duration"] + offset, 3)
    sidecar["coverFrames"] = n
    sidecar["cover"] = cover.stem if cover else None
    return sidecar


def add_cover_args(ap) -> None:
    g = ap.add_argument_group("portada (cover como primer frame, references/frameback.md § Portada en el video)")
    g.add_argument("--cover", metavar="STEM|RUTA",
                   help="cover del video: stem completo del asset (según la relación de aspecto: 9:16 cover-9x16, 16:9 thumb-16x9, 4:5 cover-4x5), "
                        "buscado en entregas/<pieza>/publicacion/<artefacto>/ y entregas/<pieza>/, o una ruta "
                        "explícita a la imagen. Default: \"cover\" del EDL (stem o null)")
    g.add_argument("--cover-frames", type=int, metavar="N",
                   help="frames de portada al inicio (default: \"cover_frames\" del EDL o 1; 0 = sin portada en el video)")
    g.add_argument("--no-cover", action="store_true", help="ignorar el cover del EDL: sin portada ni cover art")
    g.add_argument("--no-cover-art", action="store_true",
                   help="no incrustar el cover como cover art del MP4 (attached_pic, v:1)")


def final_with_cover(base: Path, overlays: list[dict], subs: Path | None, out: Path, edit_dir: Path,
                     cover: Path | None, n: int, cover_art: bool, W: int, H: int) -> None:
    """Final pass with the cover, in ONE encode: base → b-roll overlays → subtitles → [cover × n frames] + main;
    audio: two-pass loudnorm (same targets as render.py, measured on the base) then delayed n/fps; cover art as v:1.
    Same H.264/AAC settings as render.build_final_composite + apply_loudnorm_two_pass."""
    inputs = ["-i", str(base)]
    parts: list[str] = []
    for idx, ov in enumerate(overlays, start=1):
        inputs += ["-i", str(render.resolve_path(ov["file"], edit_dir))]
        parts.append(f"[{idx}:v]setpts=PTS-STARTPTS+{float(ov['start_in_output'])}/TB[a{idx}]")
    cur = "[0:v]"
    for idx, ov in enumerate(overlays, start=1):
        t, end = float(ov["start_in_output"]), float(ov["start_in_output"]) + float(ov["duration"])
        parts.append(f"{cur}[a{idx}]overlay=enable='between(t,{t:.3f},{end:.3f})'[v{idx}]")
        cur = f"[v{idx}]"
    if subs is not None and subs.exists():
        sa = str(subs.resolve()).replace(":", r"\:").replace("'", r"\'")
        parts.append(f"{cur}subtitles='{sa}':force_style='{render.SUB_FORCE_STYLE}',format=yuv420p,setsar=1[main]")
    else:
        parts.append(f"{cur}format=yuv420p,setsar=1[main]")
    vout = "[main]"
    if cover and n:
        ci = len(overlays) + 1
        inputs += cover_input(cover, n, FPS)
        parts.append(cover_filter(ci, n, W, H, FPS))
        parts.append("[cov][main]concat=n=2:v=1:a=0[outv]")
        vout = "[outv]"
    m = render.measure_loudness(base)
    ln = f"loudnorm=I={render.LOUDNORM_I}:TP={render.LOUDNORM_TP}:LRA={render.LOUDNORM_LRA}"
    if m:
        ln += (f":measured_I={m['input_i']}:measured_TP={m['input_tp']}:measured_LRA={m['input_lra']}"
               f":measured_thresh={m['input_thresh']}:offset={m['target_offset']}:linear=true")
    else:
        print("  loudnorm: medición falló; 1 pasada", file=sys.stderr)
    af = ln + ",aresample=48000" + (f",adelay=delays={cover_delay_samples(n, FPS)}S:all=1" if cover and n else "")
    parts.append(f"[0:a]{af}[outa]")
    art = []
    if cover and cover_art:
        inputs += ["-i", str(cover)]
        art = cover_art_args(cover, len(overlays) + (2 if n else 1))
    cmd = ["ffmpeg", "-y", *inputs, "-filter_complex", ";".join(parts), "-map", vout, "-map", "[outa]", *art,
           "-c:v:0", "libx264", "-preset", "fast", "-crf", "18", "-pix_fmt:v:0", "yuv420p",
           "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-movflags", "+faststart", str(out)]
    print(f"compositing → {out.name}  (cover: {cover.name if cover else '—'} × {n} frames"
          f"{', cover art' if cover and cover_art else ''})")
    run(cmd)


# -------------------------------------------------------------- captions ----

def norm(w: str) -> str:
    return re.sub(r"[^\wáéíóúñü]", "", w.lower())


def chunk(words: list[dict]) -> list[list[dict]]:
    """2–4 words; break after punctuation or a ≥0.3 s pause; prefer 3."""
    chunks, cur = [], []
    for i, w in enumerate(words):
        cur.append(w)
        nxt = words[i + 1] if i + 1 < len(words) else None
        punct = w["text"].rstrip()[-1:] in ".,;:!?"
        pause = nxt is not None and nxt["start"] - w["end"] >= 0.3
        if nxt is None or len(cur) >= 4 or (len(cur) >= 2 and (punct or pause)) or \
                (len(cur) >= 3 and nxt is not None and len(nxt["text"]) > 9):
            chunks.append(cur)
            cur = []
    if cur:
        if chunks and len(cur) == 1 and len(chunks[-1]) < 4:
            chunks[-1] += cur
        else:
            chunks.append(cur)
    # never end a chunk on a dangling function word ("…tienen un" / "…construyendo la")
    for i in range(len(chunks) - 1):
        while len(chunks[i]) > 1 and norm(chunks[i][-1]["text"]) in DANGLING \
                and len(chunks[i + 1]) < 5:
            chunks[i + 1].insert(0, chunks[i].pop())
    return [c for c in chunks if c]


_FONT_CACHE: dict = {}
def text_width(s: str, size: int) -> float:
    """Approximate libass width of `s` at `size` (libass font size = ascent+descent, so PIL's em is rescaled).
    Uses GBO_CAPTION_FONT_FILE (the same font libass uses); falls back to an average glyph width."""
    try:
        from PIL import ImageFont
        if size not in _FONT_CACHE:
            path = os.environ.get("GBO_CAPTION_FONT_FILE",
                                  str(Path.home() / "Library/Fonts/Inter-VariableFont_opsz,wght.ttf"))
            f = ImageFont.truetype(path, 100)
            try:
                f.set_variation_by_name("Bold")
            except Exception:
                pass
            a, d = f.getmetrics()
            _FONT_CACHE[size] = (f, size / (a + d))
        f, k = _FONT_CACHE[size]
        b = f.getbbox(s)
        return (b[2] - b[0]) * k
    except Exception:
        return len(s) * size * 0.56


def rrect(x: float, y: float, w: float, h: float, r: float) -> str:
    """ASS vector drawing of a rounded rectangle."""
    X, Y, R = x + w, y + h, r
    p = lambda *v: " ".join(str(int(round(n))) for n in v)  # noqa: E731
    return (f"m {p(x + R, y)} l {p(X - R, y)} b {p(X, y, X, y, X, y + R)} l {p(X, Y - R)} "
            f"b {p(X, Y, X, Y, X - R, Y)} l {p(x + R, Y)} b {p(x, Y, x, Y, x, Y - R)} l {p(x, y + R)} "
            f"b {p(x, y, x, y, x + R, y)}")


def ass_time(t: float) -> str:
    cs = int(round(t * 100))
    h, cs = divmod(cs, 360000)
    m, cs = divmod(cs, 6000)
    s, cs = divmod(cs, 100)
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def build_ass(edl: dict, edit_dir: Path, seg_durs: list[float], out: Path) -> int:
    emphasis = {norm(e) for e in edl.get("emphasis", [])}
    cs = edl.get("caption_style", {})
    accent = hex_to_ass(cs["accent_hex"]) if cs.get("accent_hex") else ACCENT_ASS
    used: set[str] = set()
    events = []
    json_chunks = []   # same chunks, for Remotion (output-timeline seconds)
    offset = 0.0
    prev_closed = True
    for r, sdur in zip(edl["ranges"], seg_durs):
        tr = json.loads((edit_dir / "transcripts" / f"{r['source']}.json").read_text())
        lo, hi = r["caption_words"]
        words = [dict(w) for w in tr["words"] if w["type"] == "word" and w["text"].strip() and lo <= w["start"] <= hi]
        if words and prev_closed:  # previous range ended a sentence → this one opens one
            words[0]["text"] = words[0]["text"].strip()[:1].upper() + words[0]["text"].strip()[1:]

        def to_out(t: float) -> float:
            return offset + min(max((t - r["start"]) / r.get("speed", 1.0), 0.0), sdur)

        cks = chunk(words)
        for i, ck in enumerate(cks):
            a = to_out(ck[0]["start"])
            b = to_out(cks[i + 1][0]["start"]) if i + 1 < len(cks) else to_out(ck[-1]["end"] + 0.25)
            b = min(max(b, a + 0.4), offset + sdur)   # never spill into the next range
            parts, hit, jw = [], False, []
            for w in ck:
                txt = w["text"].strip()
                key = norm(txt)
                emph = False
                if not hit and key in emphasis and key not in used:
                    parts.append(f"{{\\c{accent}}}{txt}{{\\c&H00FFFFFF&}}")
                    used.add(key)
                    hit = emph = True
                else:
                    parts.append(txt)
                jw.append({"text": txt, "start": round(to_out(w["start"]), 3),
                           "end": round(to_out(w["end"]), 3), "emph": emph})
            if jw:
                jw[-1]["text"] = jw[-1]["text"].rstrip(",;:.")
            json_chunks.append({"start": round(a, 3), "end": round(b, 3), "words": jw})
            text = " ".join(parts).rstrip(",;:.")
            text = re.sub(r"[,;:.](\{\\c&H00FFFFFF&\})$", r"\1", text)
            if cs.get("rounded"):   # rounded box drawn as an ASS shape behind the text
                size, y = cs.get("size", 72), cs.get("y", 1340)
                bw = text_width(" ".join(w["text"] for w in jw), size) + 2 * 30
                bh = size * 1.18 + 2 * 14
                x0, y0 = 540 - bw / 2, y - bh / 2
                events.append(f"Dialogue: 0,{ass_time(a)},{ass_time(b)},Box,,0,0,0,,"
                              f"{{\\an7\\pos(0,0)\\fad(80,0)\\p1}}{rrect(x0, y0, bw, bh, 26)}{{\\p0}}")
                events.append(f"Dialogue: 1,{ass_time(a)},{ass_time(b)},Cap,,0,0,0,,"
                              f"{{\\an5\\pos(540,{y})\\fad(80,0)}}{text}")
            else:
                events.append(f"Dialogue: 0,{ass_time(a)},{ass_time(b)},Cap,,0,0,0,,{{\\fad(80,0)}}{text}")
        prev_closed = bool(words) and words[-1]["text"].rstrip()[-1:] in ".!?"
        offset += sdur

    out.with_suffix(".json").write_text(json.dumps(json_chunks, indent=1, ensure_ascii=False))
    if cs.get("rounded"):
        style_line = (f"Style: Cap,{FONT},{cs.get('size', 72)},&H00FFFFFF,&H00FFFFFF,&H00000000,&H00000000,"
                      "-1,0,0,0,100,100,0,0,1,0,0,5,60,60,0,1\n"
                      "Style: Box,Arial,20,&H2A0E0C0C,&H2A0E0C0C,&H00000000,&H00000000,"
                      "0,0,0,0,100,100,0,0,1,0,0,7,0,0,0,1")
    elif cs.get("box"):   # BorderStyle 3 = opaque box; OutlineColour = box color, Outline = padding
        style_line = (f"Style: Cap,{FONT},70,&H00FFFFFF,&H00FFFFFF,&H50101010,&H00000000,"
                      "-1,0,0,0,100,100,0,0,3,18,0,2,120,160,540,1")
    else:
        style_line = (f"Style: Cap,{FONT},72,&H00FFFFFF,&H00FFFFFF,&H00000000,&H90000000,"
                      "-1,0,0,0,100,100,0,0,1,0,3,2,120,160,540,1")
    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
{style_line}

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    out.write_text(header + "\n".join(events) + "\n", encoding="utf-8")
    return len(events)


# ------------------------------------------------------ frameback sidecar ----

def write_frameback_timeline(edl: dict, edit_dir: Path, seg_durs: list[float], out: Path,
                             captions_json: Path | None = None, cover: Path | None = None,
                             cover_frames: int = 0, cover_offset: float = 0.0) -> Path:
    """Emit `<out stem>.timeline.json` (Frameback timeline sidecar, schemaVersion 1).

    Optional and additive: lets Frameback (local review UI, `npx frameback`) show cuts, transitions,
    speaker changes, B-roll, punch-ins, captions and words on its timeline with exact output times.
    Nothing in the render depends on it; failures are reported and ignored.
    """
    def dominant_speaker(words: list[dict]) -> str | None:
        counts: dict[str, int] = {}
        for w in words:
            sp = w.get("speaker_id")
            if sp:
                counts[sp] = counts.get(sp, 0) + 1
        return max(counts, key=counts.get) if counts else None

    cuts, transitions, motion, words_track, speakers = [], [], [], [], []
    offset, prev_speaker = 0.0, None
    for i, (r, sdur) in enumerate(zip(edl["ranges"], seg_durs)):
        tr_file = edit_dir / "transcripts" / f"{r['source']}.json"
        words = []
        if tr_file.exists():
            tr = json.loads(tr_file.read_text())
            words = [w for w in tr["words"] if w.get("type") == "word" and r["start"] <= w["start"] < r["end"]]
        to_out = lambda t: round(offset + min(max((t - r["start"]) / r.get("speed", 1.0), 0.0), sdur), 3)  # noqa: E731
        beat = r.get("beat", "")
        cuts.append({"id": f"range:{i}", "type": "range", "start": round(offset, 3), "end": round(offset + sdur, 3),
                     "label": f"{beat} · {r['source']} {r['start']:.2f}–{r['end']:.2f}".strip(" ·"),
                     "source": {"name": r["source"], "start": r["start"], "end": r["end"]},
                     "meta": {"beat": beat, "punch": r.get("punch", [])}})
        speaker = dominant_speaker(words)
        if i > 0:
            change = bool(speaker and prev_speaker and speaker != prev_speaker)
            gap_after = round(words[0]["start"] - r["start"], 3) if words else None
            transitions.append({"id": f"cut:{i}", "type": "transition", "start": round(offset, 3),
                                "label": f"cut range:{i - 1} → range:{i}" + (" · speaker change" if change else ""),
                                "meta": {"speakerChange": change, "gapAfter": gap_after}})
        for a, b in r.get("punch", []):
            motion.append({"id": f"punch:{i}:{a:.2f}", "type": "punch", "start": to_out(a), "end": to_out(b),
                           "label": f"punch-in x{edl.get('punch_scale', 1.08)}"})
        for k, w in enumerate(words):
            words_track.append({"id": f"w:{i}:{k}", "type": "word", "start": to_out(w["start"]), "end": to_out(w["end"]),
                                "label": w["text"].strip(), "meta": {"speaker": w.get("speaker_id")}})
        if speaker:
            if speakers and speakers[-1]["label"] == speaker:
                speakers[-1]["end"] = round(offset + sdur, 3)
            else:
                speakers.append({"id": f"spk:{i}", "type": "speaker", "start": round(offset, 3),
                                 "end": round(offset + sdur, 3), "label": speaker})
        prev_speaker = speaker or prev_speaker
        offset += sdur

    broll = [{"id": f"broll:{j}", "type": "broll", "start": b["start_in_output"],
              "end": round(b["start_in_output"] + b["duration"], 3),
              "label": f"{b['source']} {b['src_start']:.2f}s",
              "source": {"name": b["source"], "start": b["src_start"], "end": b["src_start"] + b["duration"]}}
             for j, b in enumerate(edl.get("broll", []))]

    captions = []
    if captions_json and captions_json.exists():   # chunks en tiempo de salida, escritos por build_ass
        for k, ck in enumerate(json.loads(captions_json.read_text())):
            captions.append({"id": f"cap:{k}", "type": "caption", "start": ck["start"], "end": ck["end"],
                             "label": " ".join(w["text"] for w in ck["words"])})

    tracks = [("cuts", "Cuts", "segments", cuts), ("transitions", "Transitions", "markers", transitions),
              ("speakers", "Speakers", "segments", speakers), ("motion", "Motion", "segments", motion),
              ("broll", "B-roll", "segments", broll), ("captions", "Captions", "segments", captions),
              ("words", "Words", "segments", words_track)]
    sidecar = {"schemaVersion": 1, "video": out.name, "duration": round(sum(seg_durs), 3), "origin": "gbo-video",
               "tracks": [{"id": i, "label": l, "kind": k, "items": it} for i, l, k, it in tracks if it]}
    if edl.get("silencios"):   # BL-024: muted mics (silenciar_pistas.py), Frameback contract (BL-163)
        import silenciar_pistas  # junto a este script (scripts/ o la copia en edit/)
        sil = json.loads((edit_dir / edl["silencios"]).read_text(encoding="utf-8"))["muted"]
        sidecar["muted"] = silenciar_pistas.fit_contract(silenciar_pistas.map_to_output(sil, silenciar_pistas.edl_segments(edl)), sidecar)
    shift_timeline(sidecar, cover_offset, cover_frames, cover)   # file time; declares coverFrames / cover
    path = out.with_suffix(".timeline.json")
    path.write_text(json.dumps(sidecar, ensure_ascii=False, indent=1))
    return path


# ---------------------------------------- borrador / render en alta (BL-023) ----

def add_quality_args(ap) -> None:
    g = ap.add_argument_group("borrador y render en alta (references/frameback.md § Revisar en baja)")
    g.add_argument("--borrador", action="store_true",
                   help="revisión en baja: como --preview y el sidecar dice quality: draft (Frameback no lo copia a final)")
    g.add_argument("--render-of", type=Path, metavar="BORRADOR",
                   help="render en alta del borrador aprobado (review.final_requested): sidecar con renderOf y su montaje")
    g.add_argument("--mp4", metavar="MOTIVO",
                   help="renderizar aunque toque la versión en vivo (p. ej. el alta de una ronda aprobada); pide motivo")
    g.add_argument("--port", type=int, help="puerto de Frameback (def. busca de 4747 a 4756)")


def check_quality_args(ap, args) -> None:
    if args.borrador:
        args.preview = True
    if args.render_of and args.preview:
        ap.error("--render-of es el render en alta: no va con --preview ni --borrador")
    if (args.borrador or args.render_of) and getattr(args, "no_timeline", False):
        ap.error("--borrador y --render-of necesitan el sidecar .timeline.json")
    if args.render_of and args.render_of.suffix == ".round":
        ap.error("--render-of es para un borrador MP4. Para una versión en vivo, renderiza sin --render-of y sella "
                 "después: python3 scripts/borrador.py sellar <render> --de <…_vNN.round> [--aplicado opcion=true|false]")
    if args.render_of and not args.render_of.is_file():
        ap.error(f"no existe el borrador {args.render_of}")
    if args.mp4 is not None and not args.mp4.strip():
        ap.error("--mp4 necesita un motivo")


def check_live(args, out: Path, who: str, **kw) -> None:
    """Antes de renderizar en entregas/: se niega si tocaba la versión en vivo (BL-041). --render-of pasa siempre."""
    if args.mp4 is not None:
        print(f"{who}: MP4 por --mp4: {args.mp4.strip()}", file=sys.stderr)
        return
    if args.render_of or "entregas" not in [d.name for d in out.parents]:
        return
    if modo_revision is None:
        print(f"{who}: aviso: no encuentro modo_revision.py: no compruebo si tocaba la versión en vivo "
              "(cópialo junto a este script)", file=sys.stderr)
        return
    if block := modo_revision.exigir(out, port=args.port, **kw):
        sys.exit(f"{who}: {block['mensaje']}")


def apply_quality(args, out: Path) -> None:
    """After the sidecar is written: mark the draft, or seal the full-quality render (exit 1 if it cannot pass)."""
    if not (args.borrador or args.render_of):
        return
    import borrador  # junto a este script (scripts/ o la copia en edit/)
    if args.borrador:
        borrador.write_sidecar(out, borrador.mark_draft(borrador.load_sidecar(out)))
        print("borrador → quality: draft (revisión en baja; al aprobarlo llega review.final_requested)")
        return
    try:
        borrador.seal(out, args.render_of.resolve())
    except borrador.BorradorError as e:
        sys.exit(f"error: el render en alta no pasaría la entrega de Frameback ({e}); no entregar")
    print(f"render en alta de {args.render_of.name} → entregar: frameback final deliver {out}")


# ------------------------------------------------------------------ main ----

def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("edl", type=Path)
    ap.add_argument("--preview", action="store_true", help="540×960 CRF 28")
    ap.add_argument("-o", "--output", type=Path, default=None)
    ap.add_argument("--no-captions", action="store_true")
    ap.add_argument("--no-timeline", action="store_true",
                    help="no escribir el sidecar <salida>.timeline.json (Frameback, opcional)")
    ap.add_argument("--no-script", action="store_true",
                    help="no escribir el sidecar <salida>.script.json desde edit/guion.json (Frameback, opcional)")
    add_quality_args(ap)
    add_cover_args(ap)
    args = ap.parse_args()
    check_quality_args(ap, args)

    edl_path = args.edl.resolve()
    edit_dir = edl_path.parent
    edl = json.loads(edl_path.read_text())
    global HFLIP
    HFLIP = bool(edl.get("hflip", False))
    global GRADE, COLOR, FPS
    GRADE = edl.get("grade", "")
    COLOR = edl.get("color_chain", "")
    FPS = str(edl.get("fps", FPS))
    W, H = (540, 960) if args.preview else (1080, 1920)
    tag = "preview" if args.preview else "final"
    work = edit_dir / f"work_{tag}"
    out = (args.output or edit_dir / f"{tag}_vertical.mp4").resolve()
    out = name_with_ratio(out, W, H, "gbo_render")   # BL-011: the name says the real output ratio (540x960 → 9x16)
    check_live(args, out, "gbo_render", solo_decidido=True)   # no sabe de composiciones: revision.json o última .round
    work.mkdir(exist_ok=True)
    out.parent.mkdir(parents=True, exist_ok=True)  # entregas/<piece>/ on the first delivery of a piece
    cover, cover_n = cover_settings(args.cover, args.no_cover, args.cover_frames, edl, piece_folder(out), W, H)
    cover_off = cover_n / eval_fps(FPS)

    seg_paths, seg_durs = [], []
    for i, r in enumerate(edl["ranges"]):
        src = render.resolve_path(edl["sources"][r["source"]], edit_dir)
        p = work / f"seg_{i:02d}.mp4"
        print(f"  [{i:02d}] {r['beat']:<12} {r['source'][-4:]} {r['start']:6.2f}-{r['end']:6.2f}"
              f"{'  punch' if r.get('punch') else ''}", flush=True)
        extract_range(src, r["start"], r["end"], r.get("punch", []), edl.get("punch_scale", 1.08),
                      W, H, p, args.preview, edl.get("voice_chain", ""), r.get("mute", False), r.get("speed", 1.0))
        seg_paths.append(p)
        seg_durs.append(probe_duration(p))

    # Anchors [range_index, source_time] → output seconds, so b-roll and cards survive re-cuts
    starts = [sum(seg_durs[:k]) for k in range(len(seg_durs))]
    def at(a):
        i, t = a
        return round(starts[i] + (t - edl["ranges"][i]["start"]) / edl["ranges"][i].get("speed", 1.0), 3)
    for b in edl.get("broll", []):
        if "at" in b:
            b["start_in_output"] = at(b["at"])
    for c in edl.get("cards", []):
        c["start_in_output"] = at(c["from"]) if isinstance(c["from"], list) else c["from"]
        c["end_in_output"] = (at(c["to"]) if isinstance(c["to"], list)
                              else sum(seg_durs) if c["to"] == "end" else c["to"])
    if edl.get("cards"):
        (edit_dir / f"{out.stem}.cards.json").write_text(json.dumps(edl["cards"], indent=1, ensure_ascii=False))

    base = work / "base.mp4"
    render.concat_segments(seg_paths, base, work)

    overlays = []
    for j, b in enumerate(edl.get("broll", [])):
        p = work / f"broll_{j}.mp4"
        extract_broll(render.resolve_path(edl["sources"][b["source"]], edit_dir),
                      b["src_start"], b["duration"], W, H, p, args.preview)
        overlays.append({"file": str(p), "start_in_output": b["start_in_output"],
                         "duration": b["duration"]})

    subs = None
    if not args.no_captions:
        subs = edit_dir / "captions.ass"
        n = build_ass(edl, edit_dir, seg_durs, subs)
        print(f"captions → {subs.name} ({n} cues)")

    render.SUB_FORCE_STYLE = "Alignment=2"   # keep our ASS style; render.py's default is Helvetica 18 caps
    if cover:   # cover frames + cover art in the same final encode (no second pass)
        final_with_cover(base, overlays, subs, out, edit_dir, cover, cover_n, not args.no_cover_art, W, H)
    else:
        tmp = work / f"{out.stem}.prenorm.mp4"   # intermediate: workshop, never next to the deliverable
        render.build_final_composite(base, overlays, subs, tmp, edit_dir)
        render.apply_loudnorm_two_pass(tmp, out, preview=False)
        tmp.unlink(missing_ok=True)
    if not args.no_timeline:
        try:
            tl = write_frameback_timeline(edl, edit_dir, seg_durs, out,
                                          subs.with_suffix(".json") if subs else None,
                                          cover=cover, cover_frames=cover_n, cover_offset=cover_off)
            print(f"timeline → {tl.name} (Frameback, opcional)")
        except Exception as e:  # el sidecar nunca debe romper un render
            print(f"aviso: no se escribió el timeline de Frameback: {e}", file=sys.stderr)
    apply_quality(args, out)
    if not args.no_script and (edit_dir / "guion.json").is_file():
        try:
            import script_sidecar  # junto a este script (scripts/ o la copia en edit/)
            sp = script_sidecar.write_script_sidecar(out, edit_dir, edl=edl_path, cover_offset=cover_off)
            print(f"guion → {sp.name} (Frameback, opcional)")
        except Exception as e:  # el sidecar nunca debe romper un render
            print(f"aviso: no se escribió el guion de Frameback: {e}", file=sys.stderr)
    print(f"\ndone: {out}  ({sum(seg_durs) + cover_off:.2f}s, {out.stat().st_size / 1e6:.1f} MB)")


if __name__ == "__main__":
    sys.exit(ejecutar_main(main))
