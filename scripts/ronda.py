#!/usr/bin/env python3
"""Ronda en vivo (BL-031; motor de Frameback BL-166/BL-169): revisar una versión sin renderizarla.

Una ronda es un manifiesto que Frameback compone en el Mac mientras el creador mira: qué tramo de cada cámara va en
qué caja, qué imagen o clip con alfa encima, y la mezcla. Mover un corte o un gráfico es reescribir el manifiesto
(segundos), no renderizar. El render en alta se hace una sola vez, al aprobar, desde los mismos datos.

La skill no sabe de composiciones: el traductor de cada composición convierte sus props a una **escena** neutra
(references/ronda.md) y este script hace lo pesado una sola vez, con caché por contenido:

    python3 scripts/ronda.py armar <escena.json> -o <carpeta_ronda> [--size 1440x810] [--cache DIR]
        copias livianas de las fuentes, clips de Remotion con alfa, subtítulos como imágenes, la mezcla recortada
        y manifest.json; lo ya hecho se reutiliza, así que una ronda nueva tarda segundos salvo lo que cambió
    python3 scripts/ronda.py revisar <escena.json>
        solo valida la escena y dice cuántas capas y fuentes simultáneas tendría
    python3 scripts/ronda.py traducir <traductor.ts> <props.json> -o <escena.json> [--opciones '{"desde": 60}']
        corre la traducción de una composición (`export function ronda(props, opciones)` junto a ella, con el mismo
        código que calcula sus cajas) y escribe la escena; esbuild y node del proyecto de Remotion, nada más

Requiere ffmpeg/ffprobe; Pillow para subtítulos; npx remotion para capas `remotion`.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

# Topes del contrato de Frameback (BL-169, «Contrato del manifiesto»)
MAX_LAYERS = 5000         # por ronda
MAX_ON_SCREEN = 16        # capas visibles a la vez
MAX_SIMULTANEOUS = 16     # fuentes de video a la vez
MAX_DURATION = 3 * 3600   # s
MAX_MANIFEST = 4 * 1024 * 1024
MAX_FILES = 4000          # archivos distintos
MAX_SIZE = (1920, 1080)
FF = shutil.which("ffmpeg") or "ffmpeg"
FP = shutil.which("ffprobe") or "ffprobe"
KINDS = {"video", "image", "clip", "remotion", "subs"}


class EscenaError(Exception):
    pass


# ── utilidades ────────────────────────────────────────────────────────────────────────────────────────────────

def sha(obj) -> str:
    return hashlib.sha256(json.dumps(obj, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:20]


def file_key(p: Path) -> dict:
    st = p.stat()
    return {"path": str(p.resolve()), "size": st.st_size, "mtime": int(st.st_mtime)}


def run(cmd: list[str], cwd: Path | None = None) -> None:
    r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)
    if r.returncode:
        raise EscenaError(f"falló {Path(cmd[0]).name}: {(r.stderr or r.stdout).strip()[-800:]}")


def probe_wh(p: Path) -> tuple[int, int]:
    r = subprocess.run([FP, "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height",
                        "-of", "csv=p=0:s=x", str(p)], capture_output=True, text=True)
    try:
        w, h = r.stdout.strip().split("x")[:2]
        return int(w), int(h)
    except ValueError:
        raise EscenaError(f"no pude medir {p}") from None


def even(x: float) -> int:
    return max(2, int(round(x / 2)) * 2)


def cover_crop(bw: float, bh: float, sw: int, sh: int, fx: float, fy: float) -> list[int]:
    """object-fit: cover con object-position fx/fy, en píxeles de la fuente."""
    s = max(bw / sw, bh / sh)
    vw, vh = min(sw, bw / s), min(sh, bh / s)
    return [round((sw - vw) * fx), round((sh - vh) * fy), round(vw), round(vh)]


class Cache:
    """Archivos por clave de contenido; la carpeta de la ronda los enlaza (hardlink, o copia entre discos)."""

    def __init__(self, root: Path):
        self.root = root
        root.mkdir(parents=True, exist_ok=True)
        self.hits = self.made = 0

    def get(self, key: str, ext: str, make) -> Path:
        p = self.root / f"{key}{ext}"
        if p.exists():
            self.hits += 1
            return p
        with tempfile.TemporaryDirectory(dir=self.root) as td:
            tmp = Path(td) / f"tmp{ext}"
            make(tmp)
            os.replace(tmp, p)
        self.made += 1
        return p


def link_into(src: Path, folder: Path) -> str:
    dst = folder / "media" / src.name
    dst.parent.mkdir(parents=True, exist_ok=True)
    if not dst.exists():
        try:
            os.link(src, dst)
        except OSError:
            shutil.copy2(src, dst)
    return f"media/{src.name}"


# ── escena ────────────────────────────────────────────────────────────────────────────────────────────────────

def load(path: Path) -> dict:
    esc = json.loads(path.read_text())
    if esc.get("version") != 1:
        raise EscenaError("version debe ser 1")
    base = path.resolve().parent
    rel = lambda s: (base / s).resolve() if not os.path.isabs(s) else Path(s)
    esc.setdefault("fps", 30)
    esc.setdefault("speed", 1)
    esc.setdefault("design", [1920, 1080])
    for k in ("duration",):
        if not isinstance(esc.get(k), (int, float)) or esc[k] <= 0:
            raise EscenaError(f"{k} debe ser > 0")
    for sid, s in esc.get("sources", {}).items():
        s["path"] = rel(s["path"])
        if not s["path"].exists():
            raise EscenaError(f"fuente {sid}: no existe {s['path']}")
    if "audio" in esc:
        esc["audio"]["path"] = rel(esc["audio"]["path"])
        if not esc["audio"]["path"].exists():
            raise EscenaError(f"audio: no existe {esc['audio']['path']}")
    for i, L in enumerate(esc.get("layers", [])):
        k = L.get("kind")
        if k not in KINDS:
            raise EscenaError(f"capa {i}: kind desconocido {k!r}")
        if k != "subs" and not (0 <= L["start"] < L["end"]):
            raise EscenaError(f"capa {i} ({L.get('id', k)}): start/end inválidos")
        if k == "video" and L["source"] not in esc.get("sources", {}):
            raise EscenaError(f"capa {i}: fuente {L['source']!r} no declarada")
        for f in ("path", "entry"):
            if f in L:
                L[f] = rel(L[f])
                if not L[f].exists():
                    raise EscenaError(f"capa {i} ({L.get('id', k)}): no existe {L[f]}")
    return esc


def sub_lines(L: dict) -> list[dict]:
    """`lines` tal cual, o `words` partidas: corte por largo, por pausa o por cambio de hablante."""
    if "lines" in L:
        return L["lines"]
    st = L.get("style", {})
    maxc, gap, tail = st.get("max_chars", 34), st.get("gap", 0.45), st.get("tail", 0.3)
    lines, cur = [], []
    for w in sorted(L["words"], key=lambda w: w["start"]):
        if cur and (len(" ".join(x["text"] for x in cur + [w])) > maxc or w["start"] - cur[-1]["end"] > gap
                    or w.get("who") != cur[-1].get("who")):
            lines.append(cur)
            cur = []
        cur.append(w)
    if cur:
        lines.append(cur)
    out = []
    for i, ln in enumerate(lines):
        end = ln[-1]["end"] + tail
        if i + 1 < len(lines):
            end = min(end, lines[i + 1][0]["start"])
        out.append({"start": ln[0]["start"], "end": end, "text": " ".join(x["text"] for x in ln)})
    return out


def simultaneous(layers: list[dict], key=lambda L: L["source"]) -> int:
    """Máximo de claves distintas visibles a la vez (por defecto, fuentes de video)."""
    ev = sorted([(L["start"], 1, key(L)) for L in layers] + [(L["end"], 0, key(L)) for L in layers])
    live: dict = {}
    peak = 0
    for _, on, s in ev:
        live[s] = live.get(s, 0) + (1 if on else -1)
        peak = max(peak, sum(1 for v in live.values() if v > 0))
    return peak


# ── piezas ────────────────────────────────────────────────────────────────────────────────────────────────────

def proxy(cache: Cache, src: Path, h: int) -> tuple[Path, tuple[int, int]]:
    sw, sh = probe_wh(src)
    pw, ph = even(sw * h / sh), h
    key = sha({"proxy": file_key(src), "w": pw, "h": ph, "v": 1})

    def make(tmp: Path):
        run([FF, "-nostdin", "-v", "error", "-y", "-i", str(src), "-an", "-vf", f"scale={pw}:{ph},format=yuv420p",
             "-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-g", "30", "-keyint_min", "30",
             "-sc_threshold", "0", "-threads", "2", "-movflags", "+faststart", str(tmp)])
    return cache.get(key, ".mp4", make), (pw, ph)


def audio_cut(cache: Cache, a: dict, dur: float) -> Path:
    start = float(a.get("start", 0))
    key = sha({"audio": file_key(a["path"]), "start": start, "dur": dur, "v": 1})

    def make(tmp: Path):
        run([FF, "-nostdin", "-v", "error", "-y", "-ss", f"{start:.3f}", "-t", f"{dur:.3f}", "-i", str(a["path"]),
             "-vn", "-c:a", "aac", "-b:a", "192k", str(tmp)])
    return cache.get(key, ".m4a", make)


def code_hash(root: Path) -> str:
    h = hashlib.sha256()
    for p in sorted(root.rglob("*")):
        if "node_modules" in p.parts or not p.is_file() or p.suffix not in {".ts", ".tsx", ".js", ".css", ".json"}:
            continue
        h.update(str(p.relative_to(root)).encode())
        h.update(p.read_bytes())
    return h.hexdigest()[:20]


def project_of(entry: Path) -> Path:
    for d in [entry.parent, *entry.parents]:
        if (d / "package.json").exists() or (d / "node_modules").exists():
            return d
    raise EscenaError(f"{entry}: no encuentro package.json de Remotion")


def remotion_clip(cache: Cache, L: dict, k: float, speed: float, fps: int, codes: dict) -> Path:
    proj = project_of(L["entry"])
    roots = [proj] + [Path(c) for c in L.get("code", [])]   # `code`: otras carpetas que el entry importa
    code = []
    for r in roots:
        if r not in codes:
            codes[r] = code_hash(r)
        code.append(codes[r])
    a, b = L["frames"]
    key = sha({"remotion": str(L["entry"]), "comp": L["composition"], "props": L.get("props", {}), "frames": [a, b],
               "k": k, "speed": speed if L.get("speedup", True) else 1, "fps": fps, "code": code, "v": 1})

    def make(tmp: Path):
        with tempfile.TemporaryDirectory() as td:
            props = Path(td) / "props.json"
            props.write_text(json.dumps(L.get("props", {}), ensure_ascii=False))
            raw = Path(td) / "raw.mov"
            run(["npx", "remotion", "render", str(L["entry"]), L["composition"], str(raw), f"--props={props}",
                 f"--frames={a}-{b}", "--codec=prores", "--prores-profile=4444", "--pixel-format=yuva444p10le",
                 "--image-format=png", f"--scale={k}", "--concurrency=2", "--log=error"], cwd=proj)
            sp = speed if L.get("speedup", True) else 1
            run([FF, "-nostdin", "-v", "error", "-y", "-i", str(raw), "-vf", f"setpts=PTS/{sp},fps={fps}",
                 "-c:v", "prores_ks", "-profile:v", "4444", "-pix_fmt", "yuva444p10le", str(tmp)])
    return cache.get(key, ".mov", make)


def sub_png(cache: Cache, text: str, st: dict, k: float) -> tuple[Path, tuple[int, int]]:
    try:
        from PIL import Image, ImageDraw, ImageFont
    except ImportError:
        raise EscenaError("los subtítulos necesitan Pillow (pip install pillow)") from None
    font_path = st.get("font")
    if not font_path or not Path(font_path).exists():
        raise EscenaError(f"subs: style.font debe ser un .ttf que exista ({font_path})")
    size = round(st.get("size", 46) * k)
    px, py = [round(v * k) for v in st.get("pad", [32, 20])]
    rad = round(st.get("radius", 18) * k)
    key = sha({"sub": text, "font": file_key(Path(font_path)), "size": size, "pad": [px, py], "rad": rad,
               "fg": st.get("color", [246, 247, 252, 255]), "bg": st.get("bg", [24, 32, 90, 225]), "v": 1})
    font = ImageFont.truetype(font_path, size)
    x0, _, x1, _ = font.getbbox(text)
    w, h = (x1 - x0) + 2 * px, size + 2 * py

    def make(tmp: Path):
        im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        d.rounded_rectangle([0, 0, w - 1, h - 1], radius=rad, fill=tuple(st.get("bg", [24, 32, 90, 225])))
        asc, _ = font.getmetrics()
        d.text((px - x0, py + (size - asc) // 2 - round(size * 0.1)), text, font=font,
               fill=tuple(st.get("color", [246, 247, 252, 255])))
        im.save(tmp, format="PNG")
    return cache.get(key, ".png", make), (w, h)


# ── armar ─────────────────────────────────────────────────────────────────────────────────────────────────────

def build(esc: dict, out: Path, size: tuple[int, int], cache: Cache, proxy_h: int, log=print) -> dict:
    W, H = size
    dw, dh = esc["design"]
    k = W / dw
    if abs(H / dh - k) > 0.01:
        raise EscenaError(f"--size {W}x{H} no mantiene la proporción de design {dw}x{dh}")
    sc = lambda box: [round(v * k) for v in box]
    out.mkdir(parents=True, exist_ok=True)
    speed, fps = esc["speed"], esc["fps"]

    sources, pdims = {}, {}
    for sid, s in esc.get("sources", {}).items():
        t = time.time()
        p, pdims[sid] = proxy(cache, s["path"], proxy_h)
        sources[sid] = {"path": link_into(p, out)}
        log(f"  fuente {sid}: {p.name} ({time.time() - t:.1f} s)")

    layers, codes = [], {}
    for L in esc.get("layers", []):
        kind, z = L["kind"], L.get("z", 0)
        if kind == "video":
            box = sc(L["box"])
            M = {"kind": "video", "source": L["source"], "start": L["start"], "end": L["end"],
                 "srcStart": L["srcStart"], "box": box, "z": z}
            pw, ph = pdims[L["source"]]
            if "crop" in L:   # en píxeles de la fuente original → de la copia liviana
                sw, sh = probe_wh(esc["sources"][L["source"]]["path"])
                M["crop"] = [round(v * pw / sw) for v in L["crop"]]
            elif L.get("fit", "cover") == "cover":
                fx, fy = L.get("focus", [0.5, 0.5])
                c = cover_crop(box[2], box[3], pw, ph, fx, fy)
                if c != [0, 0, pw, ph]:
                    M["crop"] = c
            layers.append(M)
        elif kind in ("image", "clip"):
            p = cache.get(sha({"file": file_key(L["path"])}), L["path"].suffix, lambda t, s=L["path"]: shutil.copy2(s, t))
            M = {"kind": kind, "id": L["id"], "path": link_into(p, out), "start": L["start"], "end": L["end"], "z": z}
            if "box" in L:
                M["box"] = sc(L["box"])
            layers.append(M)
        elif kind == "remotion":
            t = time.time()
            p = remotion_clip(cache, L, k, speed, fps, codes)
            M = {"kind": "clip", "id": L["id"], "path": link_into(p, out), "start": L["start"], "end": L["end"], "z": z}
            if "box" in L:
                M["box"] = sc(L["box"])
            layers.append(M)
            log(f"  remotion {L['id']}: {p.name} ({time.time() - t:.1f} s)")
        elif kind == "subs":
            st = L.get("style", {})
            bottom = st.get("bottom", 96) * k
            for i, ln in enumerate(sub_lines(L)):
                p, (w, h) = sub_png(cache, ln["text"], st, k)
                layers.append({"kind": "image", "id": f"{L.get('id', 'sub')}-{i:04d}", "path": link_into(p, out),
                               "start": round(ln["start"], 3), "end": round(ln["end"], 3),
                               "box": [round((W - w) / 2), round(H - bottom - h), w, h], "z": z})

    check_limits(esc["duration"], layers)

    man = {"version": 1, "duration": esc["duration"], "fps": fps, "size": [W, H], "speed": speed,
           "sources": sources, "layers": layers}
    if "audio" in esc:
        man["audio"] = {"path": link_into(audio_cut(cache, esc["audio"], esc["duration"]), out)}
    text = json.dumps(man, ensure_ascii=False, indent=1)
    if len(text.encode()) > MAX_MANIFEST:
        text = json.dumps(man, ensure_ascii=False, separators=(",", ":"))
    if len(text.encode()) > MAX_MANIFEST:
        raise EscenaError(f"manifest.json pesa más de {MAX_MANIFEST // 1048576} MiB")
    files = {L["path"] for L in layers if "path" in L} | {s["path"] for s in sources.values()}
    if len(files) > MAX_FILES:
        raise EscenaError(f"{len(files)} archivos distintos: Frameback admite {MAX_FILES}")
    tmp = out / ".manifest.json.tmp"
    tmp.write_text(text)
    os.replace(tmp, out / "manifest.json")   # Frameback nunca ve un manifiesto a medias
    return man


RUNNER = """import { readFileSync, writeFileSync } from "node:fs";
const [mod, propsPath, optsJson, out, name] = process.argv.slice(2);
const m = await import(mod);
if (typeof m[name] !== "function") { console.error(`el traductor no exporta la función ${name}`); process.exit(3); }
const escena = await m[name](JSON.parse(readFileSync(propsPath, "utf8")), JSON.parse(optsJson));
writeFileSync(out, JSON.stringify(escena, null, 1));
"""


def translate(module: Path, props: Path, out: Path, opts: dict, name: str = "ronda", proj: Path | None = None) -> dict:
    """Empaqueta el traductor con el esbuild de su proyecto de Remotion y lo corre en node: props → escena."""
    proj = proj.resolve() if proj else project_of(module.resolve())
    esbuild = proj / "node_modules" / ".bin" / "esbuild"
    if not esbuild.exists():
        raise EscenaError(f"no encuentro {esbuild} (npm install en {proj})")
    node = shutil.which("node")
    if not node:
        raise EscenaError("hace falta node")
    with tempfile.TemporaryDirectory() as td:
        bundle, runner = Path(td) / "traductor.mjs", Path(td) / "run.mjs"
        run([str(esbuild), str(module.resolve()), "--bundle", "--platform=node", "--format=esm", "--jsx=automatic",
             "--log-level=warning", f"--outfile={bundle}"], cwd=proj)
        runner.write_text(RUNNER)
        out.parent.mkdir(parents=True, exist_ok=True)
        tmp = out.with_name(out.name + ".tmp")
        run([node, str(runner), bundle.as_uri(), str(props.resolve()), json.dumps(opts), str(tmp), name])
        os.replace(tmp, out)
    return json.loads(out.read_text())


def check_limits(duration: float, layers: list[dict]) -> None:
    if duration > MAX_DURATION:
        raise EscenaError(f"{duration} s: Frameback admite hasta {MAX_DURATION} s")
    if len(layers) > MAX_LAYERS:
        raise EscenaError(f"{len(layers)} capas: Frameback admite {MAX_LAYERS}")
    vids = [L for L in layers if L["kind"] == "video"]
    if (n := simultaneous(vids)) > MAX_SIMULTANEOUS:
        raise EscenaError(f"{n} fuentes de video a la vez: Frameback admite {MAX_SIMULTANEOUS}")
    if (n := simultaneous(layers, key=id)) > MAX_ON_SCREEN:
        raise EscenaError(f"{n} capas visibles a la vez: Frameback admite {MAX_ON_SCREEN}")


ROUND_RE = re.compile(r"^(?P<stem>.+_v(?P<n>\d{2,}))\.round$")


def default_cache(out: Path) -> Path:
    """La caché va en el taller: <proyecto>/edit/rondas/ si la ronda está en <proyecto>/entregas/…."""
    o = out.resolve()
    for d in o.parents:
        if d.name == "entregas":
            return d.parent / "edit" / "rondas"
    return o.parent / "rondas-cache"


def clean_cache(cache: Path) -> tuple[int, int]:
    """Borra de la caché lo que ninguna ronda enlaza (un solo vínculo). Una copia entre discos no cuenta como enlace."""
    n = b = 0
    for p in cache.iterdir():
        if p.is_file() and p.stat().st_nlink == 1:
            b += p.stat().st_size
            p.unlink()
            n += 1
    return n, b


def parse_size(s: str) -> tuple[int, int]:
    w, h = (int(v) for v in s.lower().split("x"))
    if w > MAX_SIZE[0] or h > MAX_SIZE[1] or w % 2 or h % 2:
        raise argparse.ArgumentTypeError(f"tamaño par y como máximo {MAX_SIZE[0]}x{MAX_SIZE[1]}")
    return w, h


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sp = ap.add_subparsers(dest="cmd", required=True)
    a = sp.add_parser("armar", help="arma la carpeta de la ronda")
    a.add_argument("escena", type=Path)
    a.add_argument("-o", "--out", type=Path, required=True)
    a.add_argument("--size", type=parse_size, default=(1440, 810))
    a.add_argument("--proxy-h", type=int, default=540, help="alto de las copias livianas (def. 540)")
    a.add_argument("--cache", type=Path, help="def. <proyecto>/edit/rondas/ (el taller)")
    r = sp.add_parser("revisar", help="valida la escena sin armar nada")
    r.add_argument("escena", type=Path)
    t = sp.add_parser("traducir", help="props de una composición → escena, con su traductor")
    t.add_argument("traductor", type=Path, help="archivo .ts/.tsx que exporta ronda(props, opciones)")
    t.add_argument("props", type=Path)
    t.add_argument("-o", "--out", type=Path, required=True)
    t.add_argument("--opciones", default="{}", help="JSON que recibe el traductor (p. ej. un tramo para probar)")
    t.add_argument("--export", default="ronda", help="nombre de la función (def. ronda)")
    t.add_argument("--proyecto", type=Path, help="proyecto de Remotion (def. el que contiene al traductor)")
    c = sp.add_parser("limpiar", help="borra de la caché lo que ya no usa ninguna ronda")
    c.add_argument("cache", type=Path)
    args = ap.parse_args()
    if args.cmd == "limpiar":
        n, b = clean_cache(args.cache)
        print(f"caché: {n} archivos sin ronda borrados ({b / 1048576:.0f} MiB)")
        return 0
    try:
        if args.cmd == "traducir":
            t = time.time()
            translate(args.traductor, args.props, args.out, json.loads(args.opciones), args.export, args.proyecto)
            esc = load(args.out)
            print(f"escena: {args.out} · {len(esc.get('layers', []))} capas · {esc['duration']} s · {time.time() - t:.1f} s")
            return 0
        esc = load(args.escena)
        if args.cmd == "revisar":
            n = sum(len(sub_lines(L)) if L["kind"] == "subs" else 1 for L in esc.get("layers", []))
            vids = [L for L in esc.get("layers", []) if L["kind"] == "video"]
            print(f"ok: {n} capas ({len(vids)} de video), {simultaneous(vids)} fuentes a la vez, {esc['duration']} s")
            if n > MAX_LAYERS:
                print(f"aviso: pasa el tope de {MAX_LAYERS} capas de Frameback", file=sys.stderr)
                return 1
            return 0
        if not ROUND_RE.match(args.out.name):
            raise EscenaError(f"{args.out.name}: la carpeta se llama como el MP4 de esa versión, con .round "
                              "(<base>_<pieza>[_<ratio>]_vNN.round)")
        if args.out.exists():
            raise EscenaError(f"{args.out} ya existe: una ronda no se reescribe, va en la versión siguiente")
        t = time.time()
        cache = Cache(args.cache or default_cache(args.out))
        work = args.out.with_name(args.out.name + ".tmp")   # Frameback no reconoce este nombre: no ve rondas a medias
        man = build(esc, work, args.size, cache, args.proxy_h)
        os.rename(work, args.out)
        print(f"ronda: {args.out / 'manifest.json'} · {len(man['layers'])} capas · {man['duration']} s · "
              f"caché {cache.hits} reutilizados, {cache.made} nuevos · {time.time() - t:.1f} s")
        return 0
    except (EscenaError, KeyError, ValueError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
