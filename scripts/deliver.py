"""Deliver a new version: keep only the current one in its folder, archive the older ones in entregas/<piece>/anteriores/.

Folder template (SKILL.md § Estructura de carpeta por video; Frameback PROTOCOL §9.2, BL-090, BL-104): every piece has
its own folder, also when the project has a single piece. `entregas/<piece>/` (`<piece>` = the piece part of the name:
reel | yt | feed | <format>-<N>-<slug>) holds the current video of that piece; its publishing assets live one folder per
artifact in `entregas/<piece>/publicacion/<artifact>/` (`cover-9x16`, `cover-4x5`, `thumb-16x9`, `post`), each with the
current round + its variants. When the video's vNN+1 is delivered, vNN moves to `entregas/<piece>/anteriores/` together
with its sidecars (`.srt`, `.timeline.json`, `.script.json`, any `<stem>.*`) and its Frameback review dir
`entregas/<piece>/review/<stem>/`, so the review keeps playing its video and the `previous` chain keeps working. An
asset round moves mirroring the tree: `publicacion/<artifact>/<files>` and `publicacion/<artifact>/review/<stem>/` go to
`anteriores/publicacion/<artifact>/` (never flat in `anteriores/`).

Usage (from the project folder; stdlib only, no venv needed):
    python3 edit/deliver.py entregas/reel/ia_charla-agentes_reel_v02.mp4 --dry-run   # show the plan, move nothing
    python3 edit/deliver.py entregas/reel/ia_charla-agentes_reel_v02.mp4             # archive v01 (+ sidecars + review)
    python3 edit/deliver.py entregas/reel-1-hook/ia_charla_reel-1-hook_v03.mp4       # one of several reels
    python3 edit/deliver.py entregas/reel/publicacion/cover-9x16/ia_charla_reel_cover-9x16_a_v02.jpg
        # a cover round: archives v01 (all its variants + its review) in entregas/reel/anteriores/publicacion/cover-9x16/
    python3 edit/deliver.py --next entregas/reel/publicacion/cover-9x16/ia_charla_reel_cover-9x16 --variants 3 --ext jpg
        # prints the names of the next round of that artifact (…/publicacion/cover-9x16/…_cover-9x16_a_v02.jpg …
        # _c_v02.jpg); writes nothing. `entregas/reel/ia_charla_reel_cover-9x16` (without publicacion/) also works

Counters (references/nombres.md, PROTOCOL §9.3 / §10.1): every (piece, artifact) has its own counter. The video
(no artifact suffix) counts from the first preview to the final; `cover-9x16`, `cover-4x5`, `thumb-16x9` and `post`
each count on their own (v01, v02…), unrelated to the video's vNN. The variants of one round share the number
(`_a_v03`, `_b_v03`); a lone file without a letter is variant a, and a cover/thumb round never mixes lettered and
unlettered files. Post variants (`_post_a_vNN.md`, …) go with an unlettered `_post_vNN.md` primary, a copy of the
recommended one (PROTOCOL §10.9: a post review is still one file); the whole round is archived together. `--next`
reads, for the video, entregas/<piece>/, its anteriores/ and both review/ folders; for an asset,
publicacion/<artifact>/, anteriores/publicacion/<artifact>/ and their review/ folders, plus (read only) the place of
gbo-video 0.6.0, entregas/<piece>/ and anteriores/ flat. So a number the creator already opened is never reused.
A live round (BL-031, Frameback BL-169) is a folder `<stem>.round/manifest.json`: it counts, archives and carries
its review like a video file of the same series (`…_yt_16x9_v03.round` → `…_yt_16x9_v04.mp4` archives the round).
`_final` is written only by Frameback (never here, never in final/) and does not count.

Aspect ratio (BL-011, Frameback BL-109, PROTOCOL §9.3): a video and its same-stem sidecars may carry the ratio right
after the piece (`…_reel_9x16_v04.mp4`, 9x16 | 4x5 | 16x9 | 1x1); an artifact never does (refused,
`ratio_with_artifact`). Counter and archive compare the series key `<topic>_<situation>_<piece>[_<artifact>]` + version,
never the literal stem: `…_reel_v03` → `…_reel_9x16_v04` is one series, and delivering v04 archives v03 with its
sidecars and review although its stem has no ratio. A ratio change between versions only warns. One base per piece:
a file whose `<topic>_<situation>` (its base) is not the one of its piece's video gets a warning (Frameback refuses it
as cover or final, `foreign_base`).

The new file must already be in its folder (the video in entregas/<piece>/, an asset in
entregas/<piece>/publicacion/<artifact>/; elsewhere it refuses and names the right folder) and follow
references/nombres.md. Every older version of the same artifact (same topic, situation, piece and artifact; any
variant) in that folder is archived, each file with its sidecars, plus the review dir of each older version:
`review/<stem>/` for the video, `review/<stem without the variant letter>/` for a cover, thumb or post (one review per
artifact + version, PROTOCOL §10.1). The new version's own variants (same vNN) stay. Folders of entregas/ that are not
piece folders (e.g. entregas/muestras/) are never touched. Assets of 0.6.0 still directly in entregas/<piece>/ (or its
anteriores/) are only read, to count numbers: they are not moved (migrating old projects is Frameback's BL-106).
Projects still in the flat layout of 0.4.x (files directly in entregas/) keep working as before for the video
(archive in entregas/anteriores/): nothing is migrated here.

Safety: only moves (never deletes, renames or overwrites); checks every destination before moving anything; refuses
symlinks, other volumes and anything under final/ or .frameback/ (Frameback writes those). If the old version has
a Frameback review and the new one does not yet, it refuses: open the new version in Frameback first
(`frameback open entregas/<piece>/<new>`) so the comments carry over, or pass --no-review-check. It never writes
proyecto.json (Frameback writes `finals` there under its own lock); it only warns when the manifest needs a fix.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

# modo_revision.py (BL-041) va junto a este script; una copia suelta en edit/ lo busca en la skill instalada.
try:
    import modo_revision
except ImportError:
    sys.path.append(str(Path.home() / ".claude/skills/gbo-video/scripts"))
    try:
        import modo_revision
    except ImportError:
        modo_revision = None

PART = r"[a-z0-9]+(?:-[a-z0-9]+)*"
PIECE = rf"(?:reel|yt|feed)(?:-[1-9][0-9]*-{PART})?"
PIECE_RE = re.compile(rf"^{PIECE}$")
# BL-109 / BL-011: a video (and its same-stem sidecars) may declare its aspect ratio right after the piece
# (`…_reel_9x16_v04.mp4`); an artifact never does (ratio and artifact are exclusive, `ratio_with_artifact`).
RATIOS = ("9x16", "4x5", "16x9", "1x1")
RATIO_TOLERANCE = 0.02  # 540x960 and 720x1280 are 9x16, 1080x1350 is 4x5
ARTIFACT = r"cover-9x16|cover-4x5|thumb-16x9|post"
RATIO = "|".join(RATIOS)
ASSET_RE = re.compile(
    rf"^(?P<topic>{PART})_(?P<situation>{PART})_(?P<piece>{PIECE})"
    rf"(?:_(?P<ratio>{RATIO})|_(?P<artifact>{ARTIFACT}))?(?:_(?P<variant>[a-z]))?"
    r"_v(?P<n>[0-9]{2,})\.(?P<ext>[a-z0-9]+(?:\.[a-z0-9]+)*)$"
)
RATIO_WITH_ARTIFACT_RE = re.compile(rf"_(?:{RATIO})_(?:{ARTIFACT})_|_(?:{ARTIFACT})_(?:{RATIO})_")
PROJECT_FOLDER_RE = re.compile(rf"^[0-9]{{4}}-[0-9]{{2}}-[0-9]{{2}}_(?P<base>{PART}_{PART})$")
# `previous` is relative to each piece folder (PROTOCOL §9.1); a pre BL-090 value "entregas/anteriores" reads as "anteriores"
DEFAULT_LAYOUT = {"deliveries": "entregas", "previous": "anteriores", "final": "final"}
FORBIDDEN = (".frameback",)
PUBLICATION = "publicacion"  # entregas/<piece>/publicacion/<artifact>/ (PROTOCOL §9.2, §10.1, BL-104); fixed name
MANIFESTS = ("proyecto.json", "frameback.project.json")


PREFIX_RE = re.compile(
    rf"^(?P<topic>{PART})_(?P<situation>{PART})_(?P<piece>{PIECE})"
    rf"(?:_(?P<ratio>{RATIO})|_(?P<artifact>{ARTIFACT}))?$"
)
DEFAULT_EXT = {"": "mp4", "cover-9x16": "jpg", "cover-4x5": "jpg", "thumb-16x9": "png", "post": "md"}
IMAGE_EXT = ("jpg", "jpeg", "png", "webp")  # PROTOCOL §10.1: never svg
VIDEO_EXT = (".mp4", ".mov", ".m4v", ".webm", ".round")
ROUND_EXT = ".round"  # a live round (BL-031, Frameback BL-169): a folder `<stem>.round/manifest.json`, one version


def is_round(p: Path) -> bool:
    """A live-round folder: counts, archives and carries its review like a video file."""
    return p.suffix == ROUND_EXT and p.is_dir() and not p.is_symlink() and (p / "manifest.json").is_file()


def is_item(p: Path) -> bool:
    """A delivered file, or a live-round folder."""
    return (p.is_file() and not p.is_symlink()) or is_round(p)


def parse(name: str):
    """The parts of a delivered name, or None. Identity (PROTOCOL §9.3, BL-109):
    `base` = `<topic>_<situation>` (the one-base-per-piece rule compares it); `key` = the series key
    `<topic>_<situation>_<piece>[_<artifact>]`, without the ratio, so `…_reel_v03` and `…_reel_9x16_v04` are one
    series (counter and archive compare key + version, never the literal stem); `stem` keeps the ratio."""
    m = ASSET_RE.match(name)
    if not m:
        return None
    d = m.groupdict()
    stem = name[: -(len(d["ext"]) + 1)]
    # PROTOCOL §10.1 (assetReviewStem): one review per artifact + version, named without the variant letter
    review = re.sub(r"_[a-z](_v[0-9]+)$", r"\1", stem) if d["artifact"] and d["variant"] else stem
    base = f"{d['topic']}_{d['situation']}"
    key = f"{base}_{d['piece']}" + (f"_{d['artifact']}" if d["artifact"] else "")
    return {"key": key, "base": base, "n": int(d["n"]), "stem": stem, "piece": d["piece"],
            "artifact": d["artifact"] or "", "ratio": d["ratio"] or "", "variant": d["variant"] or "",
            "review": review, "ext": d["ext"]}


def why_invalid(name: str) -> str:
    """A readable reason for a name `parse` rejects (only the BL-109 case is specific)."""
    if RATIO_WITH_ARTIFACT_RE.search(name):
        return ("ratio_with_artifact: an artifact (cover-9x16, cover-4x5, thumb-16x9, post) never carries a ratio; "
                "only the video and its same-stem sidecars do (references/nombres.md)")
    return "does not follow references/nombres.md (needs …_vNN.<ext>)"


def ratio_of_size(w: int | None, h: int | None) -> str | None:
    """The ratio of a W×H frame (2 % tolerance), or None when it is none of RATIOS."""
    if not w or not h or w <= 0 or h <= 0:
        return None
    r = w / h
    for ratio in RATIOS:
        a, b = (int(x) for x in ratio.split("x"))
        if abs(r / (a / b) - 1) <= RATIO_TOLERANCE:
            return ratio
    return None


def probe_size(path: Path) -> tuple[int, int] | None:
    """Displayed W×H of the first non-cover video stream (rotation applied), or None (no ffprobe, no video)."""
    import shutil
    import subprocess
    if is_round(Path(path)):
        try:
            w, h = json.loads((Path(path) / "manifest.json").read_text())["size"]
            return int(w), int(h)
        except (ValueError, KeyError, TypeError):
            return None
    if not shutil.which("ffprobe") or not Path(path).is_file():
        return None
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v", "-show_entries",
                        "stream=width,height,disposition=attached_pic:stream_side_data=rotation", "-of", "json",
                        str(path)], capture_output=True, text=True)
    try:
        streams = json.loads(r.stdout).get("streams", [])
    except ValueError:
        return None
    for st in streams:
        if (st.get("disposition") or {}).get("attached_pic"):
            continue
        w, h = st.get("width"), st.get("height")
        rot = next((abs(int(sd.get("rotation", 0))) for sd in st.get("side_data_list", []) if "rotation" in sd), 0)
        if w and h:
            return (h, w) if rot % 180 == 90 else (w, h)
    return None


def measured_ratio(path: Path) -> str | None:
    size = probe_size(path)
    return ratio_of_size(*size) if size else None


def name_with_ratio(out: Path, w: int, h: int, who: str = "render") -> Path:
    """The output path a render of W×H writes (BL-011): a video name per references/nombres.md gets the ratio of
    its real size (`…_reel_v03.mp4` → `…_reel_9x16_v03.mp4`); a name that declares another ratio is refused; a size
    that is none of RATIOS keeps the name without a ratio (with a warning). Other names (edit/preview_vertical.mp4,
    an artifact) are returned untouched."""
    info = parse(out.name)
    if not info or info["artifact"]:
        if RATIO_WITH_ARTIFACT_RE.search(out.name):
            sys.exit(f"{who}: {out.name}: {why_invalid(out.name)}")
        return out
    measured = ratio_of_size(w, h)
    if info["ratio"]:
        if info["ratio"] != measured:
            sys.exit(f"{who}: {out.name} dice {info['ratio']} pero la salida mide {w}x{h}"
                     f"{f' ({measured})' if measured else ' (ningún ratio de la lista)'}: corrige el nombre"
                     f"{f' a _{measured}_' if measured else ' (sin ratio)'} o el tamaño del render")
        return out
    if not measured:
        print(f"{who}: aviso: {w}x{h} no calza con {', '.join(RATIOS)} (2 %): {out.name} va sin ratio",
              file=sys.stderr)
        return out
    v = f"_{info['variant']}" if info["variant"] else ""
    named = out.with_name(f"{info['key']}_{measured}{v}_v{info['n']:02d}.{info['ext']}")
    print(f"{who}: {out.name} → {named.name} (ratio de la salida, {w}x{h}; references/nombres.md)")
    return named


def piece_base(piece_dir: Path, previous: str, piece: str, project: Path | None) -> str | None:
    """The base (`<topic>_<situation>`) of a piece (PROTOCOL §9.3, one base per piece): the project folder's when a
    video of the piece uses it, else the base of its highest-version video; None without videos."""
    videos = []
    for d in (piece_dir, piece_dir / previous):
        if d.is_dir():
            for f in d.iterdir():
                info = parse(f.name)
                if info and not info["artifact"] and info["piece"] == piece and f.is_file():
                    videos.append(info)
    if not videos:
        return None
    m = PROJECT_FOLDER_RE.match(project.name) if project else None
    if m and any(v["base"] == m.group("base") for v in videos):
        return m.group("base")
    return max(videos, key=lambda v: v["n"])["base"]


def check_base(name: str, base: str, piece_base_: str | None, piece: str) -> None:
    if piece_base_ and base != piece_base_:
        warn(f"{name}: su base {base!r} no es la de la pieza {piece!r} ({piece_base_!r}, la de su video). Una base "
             f"por pieza (PROTOCOL §9.3): Frameback no lo lista como de la pieza, lo deja sin clasificar y no lo "
             f"acepta como cover ni como final (400 foreign_base). Renómbralo a {piece_base_}_{piece}_…")


def latest_video(dirs: list[Path], key: str, below: int | None = None):
    """(info, path) of the highest version of a video series in `dirs` (only versions < `below`), or None."""
    best = None
    for d in dirs:
        if not d.is_dir():
            continue
        for f in d.iterdir():
            info = parse(f.name)
            if (info and info["key"] == key and not info["artifact"] and is_item(f)
                    and f.suffix.lower() in VIDEO_EXT and (below is None or info["n"] < below)
                    and (best is None or info["n"] > best[0]["n"])):
                best = (info, f)
    return best


def video_ratio(info: dict, path: Path) -> str | None:
    """The ratio a video declares, else the one it measures (ffprobe), else None."""
    return info["ratio"] or measured_ratio(path)


def versions_in(folder: Path, key: tuple) -> set[int]:
    """Numbers already used by `key` in a folder: its files (any variant, sidecars included) and its review dirs."""
    used: set[int] = set()
    for d in (folder, folder / "review"):
        if not d.is_dir():
            continue
        for f in d.iterdir():
            info = parse(f.name) or parse(f.name + ".x")  # review dirs are bare stems
            if info and info["key"] == key:
                used.add(info["n"])
    return used


def next_names(prefix: Path, variants: int, ext: str | None, previous: str, project: Path | None = None) -> list[Path]:
    """Names of the next round of one (piece, artifact): max(used) + 1, or v01 when nothing was delivered yet.

    The video counts per series key (with or without the ratio, BL-011). A video prefix may carry the ratio
    (`…_reel_9x16`); without one, the ratio of the latest version (declared, else measured) is proposed."""
    if RATIO_WITH_ARTIFACT_RE.search(prefix.name + "_"):
        fail(f"--next {prefix.name}: {why_invalid(prefix.name + '_')}")
    m = PREFIX_RE.match(prefix.name)
    if not m:
        fail(f"--next needs entregas/<piece>/<topic>_<situation>_<piece>[_<ratio>|_<artifact>], got {prefix.name!r}")
    d = m.groupdict()
    artifact = d["artifact"] or ""
    folder = prefix.parent
    if artifact and folder.name == artifact and folder.parent.name == PUBLICATION:
        folder = folder.parent.parent  # entregas/<piece>/publicacion/<artifact>/<prefix>
    if folder.name != d["piece"]:
        where = f"entregas/{d['piece']}/{PUBLICATION}/{artifact}/" if artifact else f"entregas/{d['piece']}/"
        fail(f"--next: {prefix.parent} is not the folder of {artifact or 'the video'} of piece {d['piece']!r} ({where})")
    base = f"{d['topic']}_{d['situation']}"
    key = f"{base}_{d['piece']}" + (f"_{artifact}" if artifact else "")
    check_base(prefix.name, base, piece_base(folder, previous, d["piece"], project), d["piece"])
    ext = (ext or DEFAULT_EXT[artifact]).lower().lstrip(".")
    if artifact == "post" and ext != "md":
        fail("--next: the post text is always .md (PROTOCOL §10.4)")
    if artifact.startswith(("cover", "thumb")) and ext not in IMAGE_EXT:
        fail(f"--next: {artifact} must be one of {', '.join(IMAGE_EXT)} (PROTOCOL §10.1)")
    used = set()
    for f in number_dirs(folder, previous, artifact):
        used |= versions_in(f, key)
    n = max(used, default=0) + 1
    letters = [f"_{chr(ord('a') + i)}" for i in range(variants)] if variants else [""]
    if variants and artifact == "post":  # §10.9: a post review is still one file: the primary = the recommended variant
        letters.append("")
    out = folder / PUBLICATION / artifact if artifact else folder
    name = key
    if not artifact:
        last = latest_video(number_dirs(folder, previous, ""), key)
        last_ratio = video_ratio(*last) if last else None
        ratio = d["ratio"] or last_ratio
        if d["ratio"] and last_ratio and d["ratio"] != last_ratio:
            warn(f"el ratio cambia de {last_ratio} (v{last[0]['n']:02d}) a {d['ratio']}: una pieza tiene un solo "
                 "ratio; dos ratios a la vez son dos piezas (p. ej. reel y feed). Sigue, solo avisa")
        elif ratio and not d["ratio"]:
            warn(f"ratio {ratio} propuesto desde v{last[0]['n']:02d}; el render escribe el de su tamaño real "
                 f"(pasa {key}_<ratio> para fijar otro)")
        elif not ratio:
            warn("sin ratio: no hay una versión anterior medible; el render agrega el de su tamaño real "
                 f"({', '.join(RATIOS)})")
        if ratio:
            name = f"{key}_{ratio}"
    return [out / f"{name}{v}_v{n:02d}.{ext}" for v in letters]


def number_dirs(piece_dir: Path, previous: str, artifact: str) -> list[Path]:
    """Folders whose files and review/ dirs hold the numbers already used by one (piece, artifact).

    The video: the piece folder and its `previous`. An asset (BL-104): publicacion/<artifact>/ and
    <previous>/publicacion/<artifact>/, plus the 0.6.0 place (the piece folder and its `previous`, flat), read only."""
    dirs = [piece_dir, piece_dir / previous]
    if artifact:
        dirs = [piece_dir / PUBLICATION / artifact, piece_dir / previous / PUBLICATION / artifact] + dirs
    return dirs


def warn(msg: str) -> None:
    print(f"deliver: aviso: {msg}", file=sys.stderr)


def check_manifest(manifest: Path, data: dict) -> None:
    """Warn (never fix, never fail) when the manifest would not pass Frameback's validation."""
    import datetime as _dt
    problems = []
    try:
        _dt.date.fromisoformat(str(data.get("created", "")))
    except ValueError:
        problems.append(f"created={data.get('created')!r} no es una fecha AAAA-MM-DD real")
    if not isinstance(data.get("name"), str) or not data["name"].strip() or "<" in data["name"]:
        problems.append(f"name={data.get('name')!r} sigue con el placeholder de la plantilla")
    pieces = data.get("pieces")
    if pieces is not None:
        if not isinstance(pieces, list) or not all(isinstance(p, dict) for p in pieces):
            problems.append('pieces debe ser una lista [{"id": …}]')
        else:
            ids = [p.get("id") for p in pieces]
            bad = [i for i in ids if not isinstance(i, str) or not PIECE_RE.match(i)]
            if bad:
                problems.append(f"pieces con id inválido {bad!r} (reel|yt|feed o <formato>-<N>-<slug>)")
            dup = sorted({i for i in ids if isinstance(i, str) and ids.count(i) > 1})
            if dup:
                problems.append(f"pieces repite {dup!r}")
    if problems:
        warn(f"{manifest.name} no pasa la validación de Frameback ({'; '.join(problems)}); corrígelo (fecha de la "
             "carpeta, <topico>_<situacion>, ids de pieza de references/nombres.md)")
    check_brands(manifest, data)


BRAND_ROLES = ("principal", "presenta", "apoyo")
BRAND_ID_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


def check_brands(manifest: Path, data: dict) -> None:
    """Warn (never fix, never fail) about `marcas` (references/marca.md § Varias marcas): exactly one `principal`,
    known roles, `persona` only in `apoyo`, unique kebab-case ids. Frameback only warns; the skill validates."""
    if "marcas" not in data:
        return
    brands = data["marcas"]
    if not isinstance(brands, list) or not all(isinstance(b, dict) for b in brands):
        warn(f'{manifest.name}: `marcas` debe ser una lista [{{"id": …, "papel": …}}]')
        return
    problems = []
    roles = [b.get("papel") for b in brands]
    if roles.count("principal") != 1:
        problems.append(f"tiene {roles.count('principal')} marcas `principal` (debe haber exactamente una)")
    if roles.count("presenta") > 1:
        problems.append(f"tiene {roles.count('presenta')} marcas `presenta` (cero o una)")
    unknown = [r for r in roles if r not in BRAND_ROLES]
    if unknown:
        problems.append(f"papel desconocido {unknown!r} ({'|'.join(BRAND_ROLES)})")
    stray = [b.get("id") for b in brands if "persona" in b and b.get("papel") != "apoyo"]
    if stray:
        problems.append(f"`persona` fuera de `apoyo` en {stray!r}")
    ids = [b.get("id") for b in brands]
    bad = [i for i in ids if not isinstance(i, str) or not BRAND_ID_RE.match(i)]
    if bad:
        problems.append(f"id inválido {bad!r} (kebab-case, p. ej. programa-x)")
    dup = sorted({i for i in ids if isinstance(i, str) and ids.count(i) > 1})
    if dup:
        problems.append(f"ids repetidos {dup!r}")
    if problems:
        warn(f"{manifest.name}: `marcas` {'; '.join(problems)}; corrígelo (references/marca.md § Varias marcas)")


def read_manifest(project: Path) -> tuple[Path | None, dict]:
    manifest = next((project / m for m in MANIFESTS if (project / m).is_file()), None)
    if not manifest:
        return None, {}
    try:
        data = json.loads(manifest.read_text())
    except (ValueError, OSError):
        return manifest, {}  # invalid manifest: Frameback treats it as no template; defaults still apply
    return manifest, data if isinstance(data, dict) else {}


def project_layout(manifest: Path | None, data: dict) -> dict:
    layout = dict(DEFAULT_LAYOUT)
    if manifest and data:
        check_manifest(manifest, data)
        raw = data.get("layout") if isinstance(data.get("layout"), dict) else {}
        for k in DEFAULT_LAYOUT:
            v = raw.get(k)
            if isinstance(v, str) and v and not v.startswith("/") and ".." not in v.split("/"):
                layout[k] = v
    if layout["previous"].startswith(layout["deliveries"] + "/"):  # pre BL-090 manifest value
        layout["previous"] = layout["previous"][len(layout["deliveries"]) + 1:]
    return layout


def check_piece_declared(manifest: Path | None, data: dict, piece: str) -> None:
    """Warn (never write) when the delivered piece is not declared in `pieces` (PROTOCOL §9.1: optional, ordered)."""
    if not manifest or not data:
        return
    pieces = data.get("pieces")
    if not isinstance(pieces, list):
        warn(f'{manifest.name} no declara `pieces`; agrega [{{"id": "{piece}"}}, …] en el orden de las piezas del '
             "proyecto (mientras tanto Frameback las deduce de los nombres)")
    elif piece not in [p.get("id") for p in pieces if isinstance(p, dict)]:
        warn(f'la pieza {piece!r} no está en `pieces` de {manifest.name}; agrégala ({{"id": "{piece}"}}) en su '
             "lugar del orden declarado")


def fail(msg: str) -> None:
    print(f"deliver: {msg}", file=sys.stderr)
    sys.exit(2)


def live_block(video: Path, **kw) -> dict | None:
    """Why this MP4 version must not be made (BL-041: it was time for a live round), or None."""
    if modo_revision is None:
        warn("no encuentro modo_revision.py: no compruebo si tocaba la versión en vivo (cópialo junto a deliver.py)")
        return None
    return modo_revision.exigir(video, **kw)


def is_sealed(video: Path) -> bool:
    """The full-quality render of an approved version: its sidecar already says `renderOf`."""
    try:
        return bool(json.loads(video.with_suffix(".timeline.json").read_text())["renderOf"])
    except (OSError, ValueError, KeyError, TypeError):
        return False


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("new", type=Path, nargs="?",
                    help="the new version, already in entregas/<piece>/ (video) or "
                         "entregas/<piece>/publicacion/<artifact>/ (asset)")
    ap.add_argument("--dry-run", action="store_true", help="print the plan, move nothing")
    ap.add_argument("--no-review-check", action="store_true",
                    help="archive even if the old version has a Frameback review and the new one does not")
    ap.add_argument("--next", type=Path, metavar="PREFIX",
                    help="print the next file name(s) of one (piece, artifact) and exit, writing nothing: "
                         "entregas/<piece>/<topic>_<situation>_<piece>[_<ratio>] for the video (without a ratio it "
                         "proposes the latest version's), "
                         "entregas/<piece>/publicacion/<artifact>/<topic>_<situation>_<piece>_<artifact> for an asset")
    ap.add_argument("--variants", type=int, metavar="N",
                    help="with --next: N lettered variants (a, b, …) sharing the new number; default one file "
                         "without a letter")
    ap.add_argument("--ext", help="with --next: extension (default mp4 video, jpg cover, png thumb, md post); "
                                  ".round when it is time for a live round")
    ap.add_argument("--mp4", metavar="MOTIVO",
                    help="un MP4 aunque toque la versión en vivo (p. ej. el render en alta ya aprobado); pide motivo")
    ap.add_argument("--port", type=int, help="puerto de Frameback (def. busca de 4747 a 4756)")
    a = ap.parse_args()
    if a.mp4 is not None:
        if not a.mp4.strip():
            fail("--mp4 necesita un motivo")
        print(f"deliver: MP4 por --mp4: {a.mp4.strip()}", file=sys.stderr)

    if a.next is not None:
        if a.new is not None:
            fail("pass either a file to deliver or --next, not both")
        if a.variants is not None and not 1 <= a.variants <= 26:
            fail("--variants must be between 1 and 26 (a–z)")
        prefix = a.next.absolute()
        project = next((d for d in list(prefix.parents)[:5] if any((d / m).is_file() for m in MANIFESTS)), None)
        previous = DEFAULT_LAYOUT["previous"]
        if project is not None:
            previous = project_layout(*read_manifest(project))["previous"]
        else:  # no manifest: entregas/<piece>/<prefix> or entregas/<piece>/publicacion/<artifact>/<prefix>
            up = 4 if prefix.parent.parent.name == PUBLICATION else 2
            project = list(prefix.parents)[up] if len(prefix.parents) > up else None
        names = next_names(prefix, a.variants or 0, a.ext, previous, project)
        ext = (a.ext or "").lower().lstrip(".")
        if a.mp4 is None and ext != "round" and f".{ext or 'mp4'}" in VIDEO_EXT and not parse(names[0].name)["artifact"]:
            block = live_block(names[0].with_suffix(".mp4"), piece_dir=prefix.parent, project=project,
                               previous=previous, port=a.port)
            if block and (ext or block["modo"] != "vivo"):
                fail(block["mensaje"])
            if block:  # no --ext and time for a live round: propose it
                names = [p.with_suffix(ROUND_EXT) for p in names]
                print(f"deliver: {block['mensaje']}", file=sys.stderr)
        for p in names:
            print(os.path.relpath(p))
        return
    if a.new is None:
        ap.error("the file to deliver is required (or --next PREFIX)")
    if a.variants is not None or a.ext:
        fail("--variants and --ext only go with --next")

    new = a.new.absolute()
    if not is_item(new):
        fail(f"not a regular file nor a live-round folder (<stem>.round/manifest.json): {a.new}")
    me = parse(new.name)
    if not me:
        fail(f"{new.name} {why_invalid(new.name)}")
    if new.is_dir() and me["artifact"]:
        fail(f"{new.name}: a live round is a version of the video, never of an artifact")
    piece = me["piece"]
    artifact = me["artifact"]
    in_pub = artifact and new.parent.name == artifact and new.parent.parent.name == PUBLICATION
    # the piece folder entregas/<piece>/ (entregas/ itself in the flat 0.4.x layout)
    deliveries = new.parent.parent.parent if in_pub else new.parent
    # the project is the nearest folder with a manifest (a custom layout may nest entregas/)
    project = next((d for d in list(deliveries.parents)[:4] if any((d / m).is_file() for m in MANIFESTS)), None)
    if project is None:  # no manifest: entregas/<piece>/<file>, or the flat entregas/<file>
        project = deliveries.parent.parent if deliveries.name == piece else deliveries.parent
    manifest, data = read_manifest(project)
    layout = project_layout(manifest, data)
    proj = project.resolve()
    root = (project / layout["deliveries"]).resolve()
    here = deliveries.resolve()
    # where this file belongs: the video in entregas/<piece>/, an asset in entregas/<piece>/publicacion/<artifact>/
    right = f"{layout['deliveries']}/{piece}/" + (f"{PUBLICATION}/{artifact}/" if artifact else "")
    if here == root / piece:
        flat = False
    elif here == root and not artifact:
        flat = True
    elif here.parent == root and not artifact:
        fail(f"{a.new} is in {layout['deliveries']}/{deliveries.name}/ but its piece is {piece!r}: move it to "
             f"{right} (one folder per piece; folders that are not pieces are never touched)")
    else:
        fail(f"{a.new} is not directly in its folder: move it to {right}" +
             (" (assets live in publicacion/<artifact>/ since BL-104; the names do not change)" if artifact else ""))
    if artifact and not in_pub:
        fail(f"{a.new} is an asset ({artifact}) next to the video: deliver it in {right}{new.name} (assets live in "
             "publicacion/<artifact>/ since BL-104; the names do not change)")
    files = new.parent  # the folder of this artifact: the piece folder (video) or publicacion/<artifact>/ (asset)
    here_rel = files.resolve().relative_to(proj).as_posix()
    piece_rel = here.relative_to(proj).as_posix()
    prev_rel = f"{piece_rel}/{layout['previous']}" + (f"/{PUBLICATION}/{artifact}" if artifact else "")
    prev_dir = project / prev_rel
    final_dir = (project / layout["final"]).resolve()
    for p in (files, prev_dir):
        r = p.resolve() if p.exists() else p.absolute()
        if r == final_dir or final_dir in r.parents or any(s in FORBIDDEN for s in r.parts):
            fail(f"refusing to write in {p} (final/ and .frameback/ belong to Frameback)")
    if flat:
        warn(f"layout plano 0.4.x ({layout['deliveries']}/<archivo>): se archiva en {prev_rel}/ como siempre, sin "
             f"migrar. Pasarlo a {layout['deliveries']}/<pieza>/ lo decide el creador y se hace a mano (Frameback lo "
             "sigue leyendo; `frameback adopt` no migra un proyecto ya adoptado, solo avisa `flat_layout`)")
    else:
        check_piece_declared(manifest, data, piece)
    if not artifact and a.mp4 is None and not is_round(new) and not is_sealed(new):
        block = live_block(new, piece_dir=deliveries, project=project, previous=layout["previous"], port=a.port)
        if block:
            fail(block["mensaje"])
    # one base per piece (PROTOCOL §9.3): warn, never refuse (Frameback refuses it as cover/final: foreign_base)
    check_base(new.name, me["base"], piece_base(here, layout["previous"], piece, proj), piece)
    if not artifact:  # one ratio per piece: a change between versions only warns (BL-109)
        last = latest_video(number_dirs(here, layout["previous"], ""), me["key"], below=me["n"])
        if last:
            was, now = video_ratio(*last), video_ratio(me, new)
            if was and now and was != now:
                warn(f"el ratio cambia de {was} (v{last[0]['n']:02d}) a {now} ({new.name}): una pieza tiene un solo "
                     "ratio; dos ratios a la vez son dos piezas (p. ej. reel y feed). Se entrega igual")

    if artifact:
        # numbers of this artifact elsewhere: its archive and the 0.6.0 place (read only, never moved; BL-106)
        for d in number_dirs(deliveries, layout["previous"], artifact)[1:]:
            clash = [n for n in versions_in(d, me["key"]) if n >= me["n"]]
            if clash:
                fail(f"v{max(clash):02d} of {artifact} already exists in {d.relative_to(project).as_posix()}/: "
                     f"{new.name} would reuse or go behind it; take the number from --next")
        if any(n < me["n"] for n in versions_in(deliveries, me["key"])):
            warn(f"{artifact} tiene versiones en la ubicación de 0.6.0 ({piece_rel}/, sin publicacion/): se dejan "
                 f"donde están, sin mover (migrar proyectos antiguos es BL-106 de Frameback); solo se archiva lo que "
                 f"está en {here_rel}/")

    # older versions of the same artifact (any variant), grouped by stem (a stem = the file + its `<stem>.*` sidecars)
    stems: dict[str, int] = {}
    reviews: set[str] = set()  # their review dirs: one per video version, one per artifact + version (§10.1)
    letters: set[str] = set()  # variant letters of the new round ("" = no letter)
    for f in files.iterdir():
        info = parse(f.name)
        if not info or info["key"] != me["key"] or (f.is_dir() and not is_round(f)):
            continue
        if info["n"] > me["n"]:
            fail(f"{f.name} is newer than {new.name}: deliver the newest version")
        if info["n"] < me["n"]:
            stems[info["stem"]] = info["n"]
            reviews.add(info["review"])
        else:
            if not artifact and info["variant"] == me["variant"] and info["stem"] != me["stem"]:
                fail(f"{f.name} and {new.name} are the same version of the video with two names (with and without "
                     "the ratio?): keep one; a number the creator saw is never reused")
            letters.add(info["variant"])
    if artifact and artifact != "post" and "" in letters and len(letters) > 1:
        fail(f"round v{me['n']:02d} of {artifact} mixes files with and without a variant letter: name them all "
             "_a_, _b_… (PROTOCOL §10.1)")
    if artifact == "post" and len(letters) > 1 and "" not in letters:
        warn(f"post v{me['n']:02d} has variants but no primary {me['review']}.md: add it as a copy of the "
             "recommended variant (a post review is one file, PROTOCOL §10.9)")
    if not stems:
        print(f"deliver: nothing to archive; {new.name} is the only version in {here_rel}/")
        return

    moves: list[tuple[Path, Path]] = []
    review_root = files / "review"
    for stem in sorted(stems):
        for f in sorted(files.iterdir()):
            if f.name.startswith(stem + ".") and (not f.is_dir() or is_round(f)):
                moves.append((f, prev_dir / f.name))
    for rstem in sorted(reviews):
        rdir = review_root / rstem
        if rdir.is_dir():
            if not a.no_review_check and not (review_root / me["review"]).is_dir():
                fail(f"{rstem} has a Frameback review but {me['review']} does not yet: open the new version first "
                     f"(frameback open {here_rel}/{new.name}) so comments carry over, or pass --no-review-check")
            moves.append((rdir, prev_dir / "review" / rstem))

    dev = os.stat(files).st_dev
    for src, dst in moves:
        if src.is_symlink():
            fail(f"refusing to move a symlink: {src.relative_to(project)}")
        if os.lstat(src).st_dev != dev:
            fail(f"{src.relative_to(project)} is on another volume; move it by hand")
        if dst.exists() or dst.is_symlink():
            fail(f"destination exists, nothing moved: {dst.relative_to(project)}")
    if prev_dir.exists() and os.stat(prev_dir).st_dev != dev:
        fail(f"{prev_rel}/ is on another volume; nothing moved")

    for src, dst in moves:
        print(f"{'would move' if a.dry_run else 'move'}: {src.relative_to(project)} -> {dst.relative_to(project)}")
        if a.dry_run:
            continue
        dst.parent.mkdir(parents=True, exist_ok=True)
        if dst.exists():  # raced in after the check
            fail(f"destination appeared, stopped: {dst.relative_to(project)}")
        os.rename(src, dst)
    if not a.dry_run:
        print(f"deliver: current = {here_rel}/{new.name}; archived {len(set(stems.values()))} version(s) in "
              f"{prev_rel}/")


if __name__ == "__main__":
    main()
