#!/usr/bin/env python3
"""Ronda en vivo (BL-031; motor de Frameback BL-166/BL-169): revisar una versión sin renderizarla.

Una ronda es un manifiesto que Frameback compone en el Mac mientras el creador mira: qué tramo de cada cámara va en
qué caja, qué imagen o clip con alfa encima, y la mezcla. Mover un corte o un gráfico es reescribir el manifiesto
(segundos), no renderizar. El render en alta se hace una sola vez, al aprobar, desde los mismos datos.

La skill no sabe de composiciones: el traductor de cada composición convierte sus props a una **escena** neutra
(references/ronda.md) y este script hace lo pesado una sola vez, con caché por contenido:

    python3 scripts/ronda.py armar <escena.json> -o <carpeta_ronda> [--size WxH] [--cache DIR]
        copias livianas de las fuentes, clips de Remotion con alfa, subtítulos como imágenes, la mezcla recortada
        y manifest.json; lo ya hecho se reutiliza, así que una ronda nueva tarda segundos salvo lo que cambió
    python3 scripts/ronda.py revisar <escena.json>
        solo valida la escena y dice cuántas capas y fuentes simultáneas tendría
    python3 scripts/ronda.py traducir <traductor.ts> <props.json> -o <escena.json> [--opciones '{"desde": 60}']
        corre la traducción de una composición (`export function ronda(props, opciones)` junto a ella, con el mismo
        código que calcula sus cajas) y escribe la escena; esbuild y node del proyecto de Remotion, nada más

        --extras <graficos.json>: suma gráficos hechos aparte, que no están en las props
    python3 scripts/ronda.py soporta live.options [--port 4747]
        pregunta al Frameback de ese puerto (127.0.0.1) si soporta esa capacidad antes de pedir `casillas`; sale 0 o 1
    python3 scripts/ronda.py mezclar <escena.json> -o <mezcla.wav> [--final] [--aplicado opcion=true|false …]
        mezcla las pistas de audio de la escena (`audio` como lista) en un WAV de 48 kHz estéreo; con --final, además
        loudnorm de dos pasadas (-14 LUFS, -1 dBTP): es la mezcla del render en alta. `--aplicado` deja fuera las pistas
        cuyo grupo quedó apagado. Escribe `<mezcla>.pistas.json` con lo sumado, que `borrador.py sellar --mezcla` compara
        con la versión en vivo
    (armar ... --pistas auto|si|no [--port 4747]: pistas separadas en el manifiesto si Frameback declara
        `live.audio-tracks`; si no, las mezcla en un solo audio)

Requiere ffmpeg/ffprobe; Pillow para subtítulos; npx remotion para capas `remotion`.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import signal
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path, PurePosixPath

# procesos.py va junto a este script; una copia suelta (p. ej. en edit/ sin procesos.py) lo busca en la skill instalada
# y, si tampoco está, usa una alternativa mínima que se comporta como antes (sin detener nietos al interrumpir).
try:
    from procesos import Interrumpido, ejecutar_main, matar_hijos, run_group  # noqa: E402
except ImportError:
    sys.path.insert(0, str(Path.home() / ".claude/skills/gbo-video/scripts"))
    try:
        from procesos import Interrumpido, ejecutar_main, matar_hijos, run_group  # noqa: E402
    except ImportError:
        run_group = subprocess.run

        def ejecutar_main(fn) -> int:
            try:
                return fn() or 0
            except KeyboardInterrupt:
                print("interrumpido", file=sys.stderr)
                return 130

        class Interrumpido(BaseException):
            signum = 15

        def matar_hijos() -> None:
            pass

# Topes del contrato de Frameback (BL-169, «Contrato del manifiesto»)
MAX_LAYERS = 5000         # por ronda
MAX_ON_SCREEN = 16        # capas visibles a la vez
MAX_SIMULTANEOUS = 16     # fuentes de video a la vez
MAX_DURATION = 3 * 3600   # s
MAX_MANIFEST = 4 * 1024 * 1024
MAX_FILES = 4000          # archivos distintos
MAX_SIZE = (1920, 1080)
EXTRAS_Z = 21   # los gráficos sumados con --extras van sobre las capas de la composición, salvo que traigan `z`
LONG_SIDE = (1440, 1024)  # lado largo de salida por defecto: horizontal (o cuadrado), vertical
MAX_KEYS_LAYER = 8        # claves por capa
MAX_KEYS = 20000          # claves en total
MAX_ANIMATED = 4          # capas animándose a la vez (Frameback lo está midiendo)
MIN_TRANSITION = 0.2      # s: una transición entre dos claves distintas dura al menos esto
FITS = {"cover", "contain"}
EASES = {"linear", "inOut"}
FF = shutil.which("ffmpeg") or "ffmpeg"
FP = shutil.which("ffprobe") or "ffprobe"
KINDS = {"video", "image", "clip", "remotion", "subs"}
# Casillas de la versión (contrato de Frameback §9.14.3): `group` en las capas y `options` en la escena
IDENT = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}")
IDENT_HELP = "de 1 a 64 letras, dígitos, _ . o -, empezando por letra o dígito"
MAX_OPTIONS = 16
MAX_GROUPS = 16           # por opción
MAX_LABEL = 80
# Pistas de audio de la versión en vivo (capacidad `live.audio-tracks`; topes y rangos de Frameback)
MAX_TRACKS = 8
MAX_AUDIO_CLIPS = 500     # en total
MAX_GAIN_KEYS = 5000      # en total
MAX_CLIPS_AT_ONCE = 8     # clips sonando a la vez, entre todas las pistas
GAIN_RANGE = (-60.0, 12.0)  # dB: `gain[].dB` y `master`
SILENCE_DB = -60          # una ganancia <= esto es silencio (ganancia 0)
VOLUME_RANGE = (-24, 12)  # dB enteros: volumen por pista que fija el creador en la página (`live.track-volume`)
MIN_SPEED, MAX_SPEED = 0.25, 4.0
MAX_AUDIO_INPUTS = 32     # entradas de audio de ffmpeg por segundo de versión (PROTOCOL §9.14.5)
MAX_SKIP = 3.0            # s: dos clips seguidos que saltan hasta esto por su archivo comparten una entrada
AUDIO_EXTS = {".m4a", ".mp4", ".aac", ".wav", ".mp3"}
MIX_RATE = 48000
MIX_VERSION = 1           # sube si cambia la técnica de mezcla: invalida la caché


class EscenaError(Exception):
    pass


# ── utilidades ────────────────────────────────────────────────────────────────────────────────────────────────

def sha(obj) -> str:
    return hashlib.sha256(json.dumps(obj, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:20]


def file_key(p: Path) -> dict:
    st = p.stat()
    return {"path": str(p.resolve()), "size": st.st_size, "mtime": int(st.st_mtime)}


def run(cmd: list[str], cwd: Path | None = None) -> None:
    r = run_group(cmd, cwd=cwd, capture_output=True, text=True)
    if r.returncode:
        raise EscenaError(f"falló {Path(cmd[0]).name}: {(r.stderr or r.stdout).strip()[-800:]}")


def probe_wh(p: Path) -> tuple[int, int]:
    r = run_group([FP, "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height",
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


STORE = "contenido"   # almacén por contenido dentro de la caché: <sha256[:32]><ext>


def file_digest(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        while block := f.read(1 << 20):
            h.update(block)
    return h.hexdigest()[:32]


class Cache:
    """Archivos por clave de entradas; la carpeta de la ronda los enlaza (hardlink, o copia entre discos). Además, todo
    archivo nuevo se guarda por contenido: si otra clave ya produjo los mismos bytes, ambas comparten el archivo."""

    def __init__(self, root: Path):
        self.root = root = root.resolve()   # absoluta: `npx remotion still` escribe en ella con cwd en su proyecto
        root.mkdir(parents=True, exist_ok=True)
        self.hits = self.made = self.same = 0

    def get(self, key: str, ext: str, make) -> Path:
        p = self.root / f"{key}{ext}"
        if p.exists():
            self.hits += 1
            return p
        with tempfile.TemporaryDirectory(dir=self.root) as td:
            tmp = Path(td) / f"tmp{ext}"
            make(tmp)
            self._store(tmp, p, ext)
        self.made += 1
        return p

    def _store(self, tmp: Path, p: Path, ext: str) -> None:
        try:
            store = self.root / STORE
            store.mkdir(exist_ok=True)
            blob = store / f"{file_digest(tmp)}{ext}"
            if blob.exists():
                os.link(blob, p)      # mismo contenido que otro ya guardado: se descarta el recién hecho
                tmp.unlink()
                self.same += 1
                return
            os.link(tmp, blob)
            try:
                os.link(blob, p)
            except OSError:
                blob.unlink(missing_ok=True)
                raise
            tmp.unlink()
            return
        except OSError:               # otro disco o sin hardlinks: como antes, sin almacén
            pass
        os.replace(tmp, p)


def same_note(cache: Cache) -> str:
    return f" · {cache.same} {'igual' if cache.same == 1 else 'iguales'} a otro ya guardado" if cache.same else ""


def link_into(src: Path, folder: Path, name: str | None = None) -> str:
    dst = folder / "media" / (name or src.name)
    dst.parent.mkdir(parents=True, exist_ok=True)
    if not dst.exists():
        try:
            os.link(src, dst)
        except OSError:
            shutil.copy2(src, dst)
    return f"media/{dst.name}"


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
    if esc.get("audio") in (False, None):
        esc.pop("audio", None)
    if isinstance(esc.get("audio"), list):
        check_tracks(esc, rel)
    else:
        if "master" in esc:
            raise EscenaError("master solo vale con audio como lista de pistas")
        if "audio" in esc:
            if not isinstance(esc["audio"], dict):
                raise EscenaError("audio debe ser {path, start?}, una lista de pistas o false")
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
        if "group" in L and not is_ident(L["group"]):
            raise EscenaError(f"capa {i} ({L.get('id', k)}): group {L['group']!r} inválido ({IDENT_HELP})")
        if "keys" in L:
            check_keys(L, i)
        if "fit" in L and L["fit"] not in FITS | ({"none"} if k == "video" else set()):
            raise EscenaError(f"capa {i}: fit {L['fit']!r} (cover | contain)")
        if "fit" in L and "crop" in L:
            raise EscenaError(f"capa {i}: crop explícito no se combina con fit")
        for f in ("path", "entry"):
            if f in L:
                L[f] = rel(L[f])
                if not L[f].exists():
                    raise EscenaError(f"capa {i} ({L.get('id', k)}): no existe {L[f]}")
        if k == "remotion" and L.get("public"):
            L["public"] = rel(L["public"])
            if not L["public"].is_dir():
                raise EscenaError(f"capa {i} ({L.get('id', k)}): public no es una carpeta: {L['public']}")
    check_options(esc)
    return esc


def is_ident(x) -> bool:
    return isinstance(x, str) and IDENT.fullmatch(x) is not None


def check_options(esc: dict) -> None:
    """`options`: las casillas que el creador puede encender o apagar en la versión en vivo."""
    if "options" not in esc:
        return
    opts = esc["options"]
    if not isinstance(opts, list):
        raise EscenaError("options debe ser una lista")
    if len(opts) > MAX_OPTIONS:
        raise EscenaError(f"{len(opts)} opciones: Frameback admite {MAX_OPTIONS}")
    present = {L["group"] for L in esc.get("layers", []) if "group" in L}
    present |= {t["group"] for t in scene_tracks(esc) if "group" in t}
    ids, owner = set(), {}
    for i, o in enumerate(opts):
        if not isinstance(o, dict):
            raise EscenaError(f"opción {i}: debe ser un objeto {{id, label, groups, default}}")
        oid = o.get("id")
        if not is_ident(oid):
            raise EscenaError(f"opción {i}: id {oid!r} inválido ({IDENT_HELP})")
        if oid in ids:
            raise EscenaError(f"opción {oid}: id repetido")
        ids.add(oid)
        label = o.get("label")
        if not isinstance(label, str) or not label.strip() or len(label) > MAX_LABEL or not label.isprintable():
            raise EscenaError(f"opción {oid}: label debe ser un texto de 1 a {MAX_LABEL} caracteres")
        groups = o.get("groups")
        if not isinstance(groups, list) or not 1 <= len(groups) <= MAX_GROUPS:
            raise EscenaError(f"opción {oid}: groups debe ser una lista de 1 a {MAX_GROUPS} grupos")
        for g in groups:
            if not is_ident(g):
                raise EscenaError(f"opción {oid}: grupo {g!r} inválido ({IDENT_HELP})")
            if owner.get(g) == oid:
                raise EscenaError(f"opción {oid}: el grupo {g} está repetido")
            if g in owner:
                raise EscenaError(f"el grupo {g} está en dos opciones ({owner[g]} y {oid}): va en una sola")
            owner[g] = oid
            if g not in present:
                raise EscenaError(f"opción {oid}: ninguna capa tiene el grupo {g}")
        if not isinstance(o.get("default"), bool):
            raise EscenaError(f"opción {oid}: default es obligatorio y va true o false")


def live_options(options: list[dict], layers: list[dict], tracks: list[dict] = ()) -> list[dict]:
    """Las opciones del manifiesto: sin los grupos que se quedaron sin capas (descartadas al armar) ni las opciones
    que se quedaron sin grupos. Una pista con `group` cuenta como una capa."""
    present = {L["group"] for L in layers if "group" in L} | {t["group"] for t in tracks if "group" in t}
    out = []
    for o in options:
        groups = [g for g in o["groups"] if g in present]
        gone = [g for g in o["groups"] if g not in present]
        if gone:
            what = "se quita la opción" if not groups else "se quitan grupos de la opción"
            print(f"aviso: {what} {o['id']}: sin capas para {', '.join(gone)}", file=sys.stderr)
        if groups:
            out.append({"id": o["id"], "label": o["label"], "groups": groups, "default": o["default"]})
    return out


def check_keys(L: dict, i: int) -> None:
    """Claves de caja (contrato de Frameback): t relativo al inicio de la capa, la primera en 0 y en orden estricto."""
    ks = L["keys"]
    name = L.get("id", L.get("source", L["kind"]))
    if not isinstance(ks, list) or not ks:
        raise EscenaError(f"capa {i} ({name}): keys debe ser una lista no vacía")
    if len(ks) > MAX_KEYS_LAYER:
        raise EscenaError(f"capa {i} ({name}): {len(ks)} claves; Frameback admite {MAX_KEYS_LAYER} por capa")
    if ks[0].get("t") != 0:
        raise EscenaError(f"capa {i} ({name}): la primera clave va en t=0")
    dur = L["end"] - L["start"]
    for j, kk in enumerate(ks):
        if len(kk.get("box", [])) != 4:
            raise EscenaError(f"capa {i} ({name}), clave {j}: box [x,y,w,h]")
        e = kk.get("ease", "linear")
        if not ((isinstance(e, str) and e in EASES) or (isinstance(e, list) and len(e) == 4 and 0 <= e[0] <= 1 and 0 <= e[2] <= 1)):
            raise EscenaError(f"capa {i} ({name}), clave {j}: ease {e!r} (linear | inOut | [x1,y1,x2,y2] con x en 0..1)")
        if not 0 <= kk.get("opacity", 1) <= 1:
            raise EscenaError(f"capa {i} ({name}), clave {j}: opacity entre 0 y 1")
        if j:
            prev = ks[j - 1]
            if not kk["t"] > prev["t"]:
                raise EscenaError(f"capa {i} ({name}): las claves van en t estrictamente creciente")
            moves = kk["box"] != prev["box"] or kk.get("opacity", 1) != prev.get("opacity", 1)
            if moves and kk["t"] - prev["t"] < MIN_TRANSITION - 1e-3:
                raise EscenaError(f"capa {i} ({name}): transición de {kk['t'] - prev['t']:.3f} s; el mínimo es {MIN_TRANSITION} s")
    if ks[-1]["t"] > dur + 1e-3:
        raise EscenaError(f"capa {i} ({name}): una clave cae después del final de la capa")


def animated_span(L: dict) -> tuple[float, float] | None:
    """Tramo (en s de la ronda) en que la capa se anima: de la primera a la última clave que cambia algo."""
    ks = L.get("keys") or []
    t = [ks[j]["t"] for j in range(1, len(ks))
         if ks[j]["box"] != ks[j - 1]["box"] or ks[j].get("opacity", 1) != ks[j - 1].get("opacity", 1)]
    if not t:
        return None
    first = max(kk["t"] for kk in ks if kk["t"] < t[0])
    return L["start"] + first, L["start"] + t[-1]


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
        # Dos hablantes que empiezan en el mismo instante: la línea que corta el cambio de hablante se queda sin tiempo
        # (el recorte a la siguiente la deja en start == end) y no hay dónde mostrarla; se omite (`armar` lo avisa).
        if end > ln[0]["start"]:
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



# ── pistas de audio ───────────────────────────────────────────────────────────────────────────────────────────────

def scene_tracks(esc: dict) -> list[dict]:
    a = esc.get("audio")
    return a if isinstance(a, list) else []


def _num(x, what: str, lo: float | None = None, hi: float | None = None) -> float:
    if isinstance(x, bool) or not isinstance(x, (int, float)) or not math.isfinite(x):
        raise EscenaError(f"{what}: debe ser un número ({x!r})")
    if (lo is not None and x < lo) or (hi is not None and x > hi):
        raise EscenaError(f"{what}: {x} fuera de rango ({lo} a {hi})")
    return float(x)


def check_tracks(esc: dict, rel) -> None:
    """`audio` como lista de pistas (+ `master`): valida y normaliza en el sitio (números a float, `gain` y `speed` con
    su valor por omisión, `path` absoluto). Los topes de total (clips, claves, a la vez) los miden `revisar` y `armar`."""
    tracks, dur = esc["audio"], esc["duration"]
    esc["master"] = _num(esc.get("master", 0), "master", *GAIN_RANGE)
    if not tracks:
        raise EscenaError("audio: la lista de pistas está vacía")
    if len(tracks) > MAX_TRACKS:
        raise EscenaError(f"{len(tracks)} pistas de audio: Frameback admite {MAX_TRACKS}")
    ids = set()
    for n, t in enumerate(tracks):
        if not isinstance(t, dict):
            raise EscenaError(f"pista {n}: debe ser un objeto {{id, label, path, clips, gain?}}")
        tid = t.get("id")
        if not is_ident(tid):
            raise EscenaError(f"pista {n}: id {tid!r} inválido ({IDENT_HELP})")
        if tid in ids:
            raise EscenaError(f"pista {tid}: id repetido")
        ids.add(tid)
        label = t.get("label")
        if not isinstance(label, str) or not label.strip() or len(label) > MAX_LABEL or not label.isprintable():
            raise EscenaError(f"pista {tid}: label obligatorio, un texto de 1 a {MAX_LABEL} caracteres")
        if "group" in t and not is_ident(t["group"]):
            raise EscenaError(f"pista {tid}: group {t['group']!r} inválido ({IDENT_HELP})")
        if not isinstance(t.get("path"), str):
            raise EscenaError(f"pista {tid}: falta path")
        t["path"] = rel(t["path"])
        if t["path"].suffix.lower() not in AUDIO_EXTS:
            raise EscenaError(f"pista {tid}: {t['path'].suffix or 'sin extensión'} no vale; Frameback admite "
                              f"{', '.join(sorted(AUDIO_EXTS))}")
        if not t["path"].exists():
            raise EscenaError(f"pista {tid}: no existe {t['path']}")
        t["speed"] = _num(t.get("speed", 1), f"pista {tid}: speed", MIN_SPEED, MAX_SPEED)
        clips = t.get("clips")
        if not isinstance(clips, list) or not clips:
            raise EscenaError(f"pista {tid}: clips debe ser una lista no vacía")
        prev_end = None
        for j, c in enumerate(clips):
            if not isinstance(c, dict):
                raise EscenaError(f"pista {tid}, clip {j}: debe ser {{start, end, srcStart}}")
            a, b = _num(c.get("start"), f"pista {tid}, clip {j}: start"), _num(c.get("end"), f"pista {tid}, clip {j}: end")
            src = _num(c.get("srcStart", 0), f"pista {tid}, clip {j}: srcStart", 0)
            if not (0 <= a < b <= dur + 1e-6):
                raise EscenaError(f"pista {tid}, clip {j}: se exige 0 <= start < end <= duration ({a}, {b}, {dur})")
            if prev_end is not None and a < prev_end - 1e-9:
                raise EscenaError(f"pista {tid}, clip {j}: empieza en {a} s, antes de que termine el anterior "
                                  f"({prev_end} s); los clips van ordenados y sin solaparse")
            prev_end = b
            clips[j] = {"start": a, "end": b, "srcStart": src}
        gain = t.get("gain", [])
        if not isinstance(gain, list):
            raise EscenaError(f"pista {tid}: gain debe ser una lista de [t, dB]")
        norm = []
        for j, g in enumerate(gain):
            if not isinstance(g, (list, tuple)) or len(g) != 2:
                raise EscenaError(f"pista {tid}, gain {j}: debe ser [t, dB]")
            gt, gdb = _num(g[0], f"pista {tid}, gain {j}: t"), _num(g[1], f"pista {tid}, gain {j}: dB", *GAIN_RANGE)
            if norm and not gt > norm[-1][0]:
                raise EscenaError(f"pista {tid}: las claves de gain van en t estrictamente creciente "
                                  f"({gt} después de {norm[-1][0]})")
            norm.append([gt, gdb])
        t["gain"] = norm


def audio_stats(tracks: list[dict]) -> dict:
    clips = [c for t in tracks for c in t["clips"]]
    return {"tracks": len(tracks), "clips": len(clips), "keys": sum(len(t["gain"]) for t in tracks),
            "at_once": simultaneous(clips, key=id) if clips else 0}


def audio_input_peak(tracks: list[dict], duration: float) -> int:
    """Máximo de entradas de audio de ffmpeg que Frameback abre en una ventana de 1 s de la versión. Los clips seguidos de
    una pista que avanzan por su archivo (el siguiente arranca en `srcStart` >= donde terminó el anterior en la fuente, a
    no más de MAX_SKIP s) comparten una entrada; cada grupo cuenta una vez en cada ventana [n, n+1) que toca."""
    n = int(math.ceil(duration)) + 1
    load = [0] * (n + 1)
    for t in tracks:
        groups: list[list[float]] = []   # [start, end] de cada grupo
        prev = None
        for c in t["clips"]:
            if prev is not None:
                gap = c["srcStart"] - (prev["srcStart"] + (prev["end"] - prev["start"]))
                if -1e-6 <= gap <= MAX_SKIP + 1e-6:
                    groups[-1][1] = c["end"]
                    prev = c
                    continue
            groups.append([c["start"], c["end"]])
            prev = c
        for a, b in groups:
            for w in range(int(math.floor(a)), min(n, int(math.ceil(b)))):
                load[w] += 1
    return max(load)


def check_audio_limits(tracks: list[dict]) -> None:
    st = audio_stats(tracks)
    for n, cap, what in ((st["clips"], MAX_AUDIO_CLIPS, "clips de audio"), (st["keys"], MAX_GAIN_KEYS, "claves de gain"),
                         (st["at_once"], MAX_CLIPS_AT_ONCE, "clips de audio a la vez")):
        if n > cap:
            raise EscenaError(f"{n} {what}: Frameback admite {cap}")


def media_name(t: dict) -> str:
    """Nombre del archivo de una pista dentro de `media/` del manifiesto (único por id; el nombre original puede repetirse)."""
    return f"pista-{t['id']}{Path(t['path']).suffix.lower()}"


def parse_volumes(pairs: list[str] | None, tracks: list[dict]) -> dict:
    """`--volumen id=dB` (repetible): dB entero por pista (-24 a +12). Se suma al gain de la pista; nunca va al gain de la escena."""
    out: dict = {}
    ids = {t["id"] for t in tracks}
    for pair in pairs or []:
        name, sep, value = pair.partition("=")
        try:
            db = int(value)
        except ValueError:
            db = None
        if not sep or db is None or name in out:
            raise EscenaError(f"--volumen espera id=dB (entero), sin repetir: {pair!r}")
        if name not in ids:
            raise EscenaError(f"--volumen: la escena no tiene la pista {name} (hay {', '.join(sorted(ids))})")
        if not VOLUME_RANGE[0] <= db <= VOLUME_RANGE[1]:
            raise EscenaError(f"--volumen {name}={db}: va de {VOLUME_RANGE[0]} a +{VOLUME_RANGE[1]} dB")
        out[name] = db
    return out


def with_volumes(tracks: list[dict], volumes: dict | None) -> list[dict]:
    return [{**t, "volume": volumes[t["id"]]} if volumes and volumes.get(t["id"]) else dict(t) for t in tracks]


def tracks_decl(tracks: list[dict], master: float) -> dict:
    """Lo que se declara de las pistas sumadas, igual en el manifiesto, en `pistas.json` y en el `audioTracks` del sidecar
    del render: Frameback compara estos valores uno a uno."""
    return {"master": master, "tracks": [{"id": t["id"], "path": f"media/{media_name(t)}",
                                          "clips": [dict(c) for c in t["clips"]], "gain": [list(g) for g in t["gain"]],
                                          **({"volume": t["volume"]} if t.get("volume") else {})}
                                         for t in tracks]}


def manifest_audio(esc: dict, out: Path) -> dict:
    """Formato del manifiesto con pistas (el único lugar donde se escribe; provisional hasta el PROTOCOL de Frameback):
    `audio` es la lista de pistas y `master` va al lado, en la raíz."""
    tracks = []
    for t in esc["audio"]:
        link_into(t["path"], out, media_name(t))
        tracks.append({"id": t["id"], "label": t["label"], "path": f"media/{media_name(t)}",
                       **({"group": t["group"]} if "group" in t else {}),
                       "clips": [dict(c) for c in t["clips"]], "gain": [list(g) for g in t["gain"]]})
    return {"audio": tracks, "master": esc["master"]}


def parse_applied(pairs: list[str] | None) -> dict | None:
    if pairs is None:
        return None
    out: dict = {}
    for pair in pairs:
        name, sep, value = pair.partition("=")
        if not sep or not name or value not in ("true", "false") or name in out:
            raise EscenaError(f"--aplicado espera opcion=true|false, sin repetir: {pair!r}")
        out[name] = value == "true"
    return out


def active_tracks(tracks: list[dict], options: list[dict], applied: dict | None) -> list[dict]:
    """Las pistas que se suman: se quedan fuera las de un grupo cuya opción está apagada (lo aplicado; si falta, el
    `default` de la opción)."""
    applied = applied or {}
    off = {g for o in options for g in o["groups"] if not applied.get(o["id"], o.get("default", True))}
    return [t for t in tracks if t.get("group") not in off]


def audio_spec(audio: dict) -> dict:
    """La especificación que determina el sonido de la mezcla (clave de caché; incluye cada archivo)."""
    return {"master": audio["master"], "tracks": [
        {"id": t["id"], "file": file_key(Path(t["path"])), "speed": t["speed"], "clips": t["clips"], "gain": t["gain"],
        "volume": t.get("volume", 0)} for t in audio["tracks"]]}


def gain_expr(keys: list[list[float]]) -> str | None:
    """Expresión de `volume` (eval=frame, `t` = segundo de la versión) de la envolvente: lineal en dB entre claves, el
    valor de la primera antes de ella y el de la última después; <= -60 dB es silencio. Un árbol binario de `if(lt(t,…))`
    (profundidad log2 n) en lugar de una suma de n términos. None si es 0 dB constante."""
    if all(abs(g) < 1e-12 for _, g in keys):
        return None
    f = lambda x: f"{x:.12g}"
    amp = lambda db: 0.0 if db <= SILENCE_DB else 10 ** (db / 20)
    segs: list[tuple[float, str]] = []   # (inicio, expresión) de cada tramo; el primero empieza en -inf
    segs.append((float("-inf"), f(amp(keys[0][1]))))
    for (t0, g0), (t1, g1) in zip(keys, keys[1:]):
        if g0 == g1:
            segs.append((t0, f(amp(g0))))
        else:
            db = f"({f(g0)}+{f((g1 - g0) / (t1 - t0))}*(t-{f(t0)}))"
            segs.append((t0, f"if(lte({db},{SILENCE_DB}),0,pow(10,{db}/20))"))
    segs.append((keys[-1][0], f(amp(keys[-1][1]))))

    def tree(lo: int, hi: int) -> str:
        if hi - lo == 1:
            return segs[lo][1]
        mid = (lo + hi) // 2
        return f"if(lt(t,{f(segs[mid][0])}),{tree(lo, mid)},{tree(mid, hi)})"
    return tree(0, len(segs))


def probe_channels(p: Path) -> int:
    r = run_group([FP, "-v", "error", "-select_streams", "a:0", "-show_entries", "stream=channels", "-of", "csv=p=0",
                        str(p)], capture_output=True, text=True)
    try:
        return int(r.stdout.strip().split(",")[0])
    except ValueError:
        raise EscenaError(f"{p}: no tiene audio") from None


def render_mix(audio: dict, duration: float, dst: Path) -> None:
    """Suma las pistas a 48 kHz estéreo, sin otra dinámica. Cada pista es un `concat` de silencios y clips de largo exacto
    en muestras (cada clip: su propio `-ss` de entrada, resample, atempo si speed≠1, apad+atrim); la envolvente va con
    `volume=eval=frame` sobre la pista entera y `amix=normalize=0` suma. Memoria y tiempo lineales en la duración."""
    SR = MIX_RATE
    T = round(duration * SR)
    inputs: list[str] = []
    lines: list[str] = []
    outs = []
    for ti, t in enumerate(audio["tracks"]):
        chans = probe_channels(Path(t["path"]))
        pan = {1: "pan=stereo|c0=c0|c1=c0,", 2: ""}.get(chans, "pan=stereo|c0=c0|c1=c1,")   # mono: igual en L y R
        sp = t["speed"]
        tempo = ""
        if abs(sp - 1) > 1e-9:
            tempo = ("atempo=0.5," + f"atempo={sp / 0.5:.9f}," if sp < 0.5 else f"atempo={sp:.9f},")
        parts, pos = [], 0
        for ci, c in enumerate(t["clips"]):
            S, E = round(c["start"] * SR), min(T, round(c["end"] * SR))
            S = max(S, pos)
            if E <= S:
                continue
            if S > pos:
                lines.append(f"anullsrc=r={SR}:cl=stereo,atrim=end_sample={S - pos},asetpts=PTS-STARTPTS[g{ti}_{ci}]")
                parts.append(f"[g{ti}_{ci}]")
            k = len(inputs) // 4
            inputs += ["-ss", f"{c['srcStart']:.6f}", "-i", str(t["path"])]
            n = E - S
            lines.append(f"[{k}:a]aresample={SR},{pan}aformat=sample_fmts=fltp:channel_layouts=stereo,{tempo}"
                         f"apad=whole_len={n},atrim=end_sample={n},asetpts=PTS-STARTPTS[c{ti}_{ci}]")
            parts.append(f"[c{ti}_{ci}]")
            pos = E
        if pos < T:
            lines.append(f"anullsrc=r={SR}:cl=stereo,atrim=end_sample={T - pos},asetpts=PTS-STARTPTS[g{ti}_end]")
            parts.append(f"[g{ti}_end]")
        post = ""
        if (expr := gain_expr(t["gain"])):
            # cuadros de 10 ms: la envolvente escalona cada 10 ms (un cuadro de 1024 muestras sería de 21 ms)
            post = f",asetnsamples=n={SR // 100}:p=0,volume='{expr}':eval=frame:precision=float"
        if t.get("volume"):   # volumen por pista del creador: ganancia constante además del gain. Multiplica después de la
            # envolvente, así que donde el gain es -60 (silencio, ganancia 0) el volumen no lo sube.
            post += f",volume={t['volume']}dB"
        lines.append(f"{''.join(parts)}concat=n={len(parts)}:v=0:a=1{post}[t{ti}]")
        outs.append(f"[t{ti}]")
    tail = f"volume={audio['master']:.6f}dB," if abs(audio["master"]) > 1e-12 else ""
    if len(outs) == 1:
        lines.append(f"{outs[0]}{tail}atrim=end_sample={T}[out]")
    else:
        lines.append(f"{''.join(outs)}amix=inputs={len(outs)}:normalize=0:duration=longest,{tail}atrim=end_sample={T}[out]")
    with tempfile.TemporaryDirectory() as td:
        script = Path(td) / "mezcla.filter"
        script.write_text(";\n".join(lines))
        for opt in ("-/filter_complex", "-filter_complex_script"):   # ffmpeg 7+ / anteriores
            try:
                run([FF, "-nostdin", "-v", "error", "-y", *inputs, opt, str(script), "-map", "[out]",
                     "-c:a", "pcm_f32le", "-ar", str(SR), "-ac", "2", str(dst)])
                break
            except EscenaError as e:
                if "Unrecognized option" not in str(e) or opt != "-/filter_complex":
                    raise


LOUDNORM = "I=-14:TP=-1:LRA=11"


def loudnorm_two_pass(src: Path, dst: Path) -> None:
    """-14 LUFS integrados, true peak -1 dBTP: medir y aplicar (lineal si cabe). loudnorm sube a 192 kHz: se vuelve a 48."""
    r = run_group([FF, "-nostdin", "-hide_banner", "-i", str(src), "-af", f"loudnorm={LOUDNORM}:print_format=json",
                        "-f", "null", "-"], capture_output=True, text=True)
    m = re.search(r"\{[^{}]*\"input_i\"[^{}]*\}", r.stderr, re.S)
    if r.returncode or not m:
        raise EscenaError(f"loudnorm (medición) falló: {r.stderr.strip()[-400:]}")
    d = json.loads(m.group(0))
    try:
        vals = {k: float(d[k]) for k in ("input_i", "input_tp", "input_lra", "input_thresh", "target_offset")}
    except (KeyError, ValueError):
        raise EscenaError("loudnorm no devolvió la medición esperada") from None
    if not all(math.isfinite(v) for v in vals.values()):
        raise EscenaError("la mezcla es silencio: no hay nada que normalizar")
    af = (f"loudnorm={LOUDNORM}:measured_I={vals['input_i']}:measured_TP={vals['input_tp']}:measured_LRA={vals['input_lra']}"
          f":measured_thresh={vals['input_thresh']}:offset={vals['target_offset']}:linear=true,aresample={MIX_RATE}")
    run([FF, "-nostdin", "-v", "error", "-y", "-i", str(src), "-af", af, "-c:a", "pcm_s24le", "-ar", str(MIX_RATE), str(dst)])


def mix_tracks(cache: Cache, audio: dict, duration: float, final: bool = False) -> Path:
    """La mezcla de las pistas (`audio` = {"master", "tracks"}) en un WAV de la caché: lo usan la caída de `armar` y el
    render en alta (`mezclar`). `final` añade loudnorm de dos pasadas. Clave: la especificación, la duración, `final` y
    la versión del mezclador, así que una mezcla sin cambios no se rehace."""
    key = sha({"mix": audio_spec(audio), "dur": duration, "final": bool(final), "v": MIX_VERSION})
    if final:
        base = mix_tracks(cache, audio, duration, False)
        return cache.get(key, ".wav", lambda tmp: loudnorm_two_pass(base, tmp))
    return cache.get(key, ".wav", lambda tmp: render_mix(audio, duration, tmp))


def mix_aac(cache: Cache, audio: dict, duration: float) -> Path:
    """La caída de `armar`: la mezcla (sin loudnorm) en AAC, como hoy `audio_cut`."""
    wav = mix_tracks(cache, audio, duration)
    key = sha({"aac": wav.name, "v": 1})
    return cache.get(key, ".m4a", lambda tmp: run([FF, "-nostdin", "-v", "error", "-y", "-i", str(wav), "-vn", "-c:a", "aac",
                                                   "-b:a", "192k", str(tmp)]))


def use_native_tracks(mode: str, port: int, tracks: list[dict] = (), log=print) -> bool:
    slow = any(abs(t["speed"] - 1) > 1e-9 for t in tracks)
    if mode == "si":
        if slow:
            raise EscenaError("speed por pista no existe en Frameback: no se pueden mandar pistas en vivo (usa --pistas no)")
        return True
    if mode == "auto" and slow:
        log("  aviso: speed por pista no existe en Frameback: audio mezclado en uno")
        return False
    if mode == "no":
        log("  audio mezclado en uno (--pistas no)")
        return False
    ok, why = supports("live.audio-tracks", port)
    if not ok:
        log(f"  aviso: Frameback sin live.audio-tracks: audio mezclado en uno ({why})")
    return ok


# ── piezas ────────────────────────────────────────────────────────────────────────────────────────────────────

def proxy(cache: Cache, src: Path, h: int) -> tuple[Path, tuple[int, int]]:
    sw, sh = probe_wh(src)
    pw, ph = even(sw * h / sh), h
    key = sha({"proxy": file_key(src), "w": pw, "h": ph, "v": 2})

    def make(tmp: Path):
        # Sin B-frames (`-bf 0`) el pts del primer cuadro es 0 y no hace falta lista de edición: con B-frames, x264 guarda los
        # cuadros 2 pasos (0,08 s a 25 fps) más tarde en el archivo y una «lista de edición» los devuelve a su sitio; un
        # lector que la ignore mostraría la imagen corrida esos cuadros. `-fps_mode passthrough` conserva los pts de la
        # fuente tal cual (nada de duplicar ni soltar cuadros).
        run([FF, "-nostdin", "-v", "error", "-y", "-i", str(src), "-an", "-vf", f"scale={pw}:{ph},format=yuv420p",
             "-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-g", "30", "-keyint_min", "30",
             "-sc_threshold", "0", "-bf", "0", "-fps_mode", "passthrough", "-threads", "2", "-movflags", "+faststart",
             str(tmp)])
    return cache.get(key, ".mp4", make), (pw, ph)


def audio_cut(cache: Cache, a: dict, dur: float) -> Path:
    start = float(a.get("start", 0))
    key = sha({"audio": file_key(a["path"]), "start": start, "dur": dur, "v": 1})

    def make(tmp: Path):
        run([FF, "-nostdin", "-v", "error", "-y", "-ss", f"{start:.3f}", "-t", f"{dur:.3f}", "-i", str(a["path"]),
             "-vn", "-c:a", "aac", "-b:a", "192k", str(tmp)])
    return cache.get(key, ".m4a", make)


def code_hash(root: Path) -> str:
    """Huella de TODO el código de una carpeta (.ts/.tsx/.js/.css/.json fuera de node_modules)."""
    h = hashlib.sha256()
    for p in sorted(root.rglob("*")):
        if "node_modules" in p.parts or not p.is_file() or p.suffix not in {".ts", ".tsx", ".js", ".css", ".json"}:
            continue
        h.update(str(p.relative_to(root)).encode())
        h.update(p.read_bytes())
    return h.hexdigest()[:20]


CODE_ASSET_EXT = (".png", ".jpg", ".jpeg", ".webp", ".gif", ".svg", ".ttf", ".otf", ".woff", ".woff2",
                  ".mp3", ".wav", ".mp4", ".mov", ".webm")
PROJECT_FILES = ("package.json", "tsconfig.json", "remotion.config.ts", "remotion.config.js", "remotion.config.mjs")


def entry_files(proj: Path, entry: Path) -> list[Path] | None:
    """Archivos del proyecto que `entry` importa de verdad (esbuild del proyecto, metafile); None si no se puede."""
    esbuild = proj / "node_modules" / ".bin" / "esbuild"
    if not esbuild.exists():
        return None
    with tempfile.TemporaryDirectory() as td:
        meta = Path(td) / "meta.json"
        cmd = [str(esbuild), str(Path(entry).resolve()), "--bundle", "--platform=browser", "--format=esm", "--jsx=automatic",
               "--log-level=error", "--packages=external", f"--metafile={meta}", f"--outfile={Path(td) / 'out.js'}",
               *(f"--loader:{x}=file" for x in CODE_ASSET_EXT)]
        r = run_group(cmd, cwd=proj, capture_output=True, text=True)
        if r.returncode or not meta.exists():
            return None
        try:
            inputs = json.loads(meta.read_text())["inputs"]
        except (ValueError, KeyError):
            return None
    out = []
    for rel in inputs:
        f = (proj / rel).resolve()
        if "node_modules" in f.parts:
            continue
        if not f.is_file():
            return None               # algo que no entiendo (módulo virtual): ante la duda, todo el proyecto
        out.append(f)
    return sorted(set(out))


def project_hash(proj: Path, entry: Path) -> str:
    """Huella del proyecto de Remotion para ese entry: solo los archivos que el entry importa, `public/`, la configuración
    y las versiones de remotion y @remotion/*. Si esbuild falla o no está, la de todo el proyecto (más amplia)."""
    files = entry_files(proj, entry)
    if files is None:
        print(f"  aviso: no pude calcular qué importa {Path(entry).name}; la huella cubre todo el proyecto", file=sys.stderr)
        return code_hash(proj)
    proj = proj.resolve()
    h = hashlib.sha256(b"entry-v1")
    extra = [proj / n for n in PROJECT_FILES if (proj / n).is_file()]
    if (proj / "public").is_dir():
        extra += sorted(p for p in (proj / "public").rglob("*") if p.is_file())
    for f in sorted(set(files) | set(extra)):
        name = os.path.relpath(f, proj)   # relativo al proyecto (también lo de fuera, p. ej. ../marcas/…)
        h.update(name.encode() + b"\0")
        if f.name == "package.json" and f.parent == proj:
            try:
                pj = json.loads(f.read_text())
            except ValueError:
                h.update(f.read_bytes())
                continue
            deps = {**pj.get("devDependencies", {}), **pj.get("dependencies", {})}
            h.update(json.dumps({k: v for k, v in sorted(deps.items()) if k == "remotion" or k.startswith("@remotion/")}).encode())
        else:
            h.update(f.read_bytes())
    for pkg in ("remotion", "@remotion/cli", "@remotion/renderer", "@remotion/bundler"):   # versión instalada
        v = proj / "node_modules" / pkg / "package.json"
        if v.is_file():
            try:
                h.update(f"{pkg}@{json.loads(v.read_text()).get('version')}".encode())
            except ValueError:
                h.update(v.read_bytes())
    return h.hexdigest()[:20]


def project_of(entry: Path) -> Path:
    for d in [entry.parent, *entry.parents]:
        if (d / "package.json").exists() or (d / "node_modules").exists():
            return d
    raise EscenaError(f"{entry}: no encuentro package.json de Remotion")


def public_files(L: dict) -> list[str]:
    """Los archivos de `public` que nombran las props de la capa: cada texto que, relativo a esa carpeta, es un archivo
    dentro de ella (sin `..` ni rutas absolutas)."""
    base, found = L["public"], set()

    def walk(x):
        if isinstance(x, (dict, list)):
            for v in x.values() if isinstance(x, dict) else x:
                walk(v)
        elif isinstance(x, str) and x:
            p = PurePosixPath(x)
            if p.is_absolute() or ".." in p.parts:
                return
            try:
                if (base / p).is_file():
                    found.add(p.as_posix())
            except (OSError, ValueError):   # un texto que no puede ser un nombre de archivo
                pass
    walk(L.get("props", {}))
    return sorted(found)


def clone(src, dst) -> None:
    """Clon APFS; si no se puede, copia."""
    if run_group(["cp", "-c", str(src), str(dst)], capture_output=True).returncode:
        shutil.copyfile(src, dst)


class Bundles:
    """Un solo `remotion bundle` por entry y `public` en cada armado (empaquetar cuesta ~10 s; renderizar desde el bundle,
    no). Con `public`, se empaqueta una carpeta temporal: el `public/` del proyecto más los archivos que nombran las props
    de sus capas (ante el mismo nombre gana `public`); la carpeta indicada no se copia entera."""

    def __init__(self, layers: list[dict] = ()):
        self.td = tempfile.TemporaryDirectory()
        self.done: dict = {}
        self.files: dict = {}
        for L in layers:
            if L["kind"] == "remotion" and L.get("public"):
                self.files.setdefault((L["entry"], L["public"]), set()).update(public_files(L))

    def get(self, entry: Path, public: Path | None = None) -> Path:
        key = (entry, public)
        if key not in self.done:
            n = len(self.done)
            out, proj = Path(self.td.name) / f"b{n}", project_of(entry)
            cmd = ["npx", "remotion", "bundle", str(entry), f"--out-dir={out}", "--log=error"]
            if names := self.files.get(key):
                tmp = Path(self.td.name) / f"p{n}"
                if (proj / "public").is_dir():
                    shutil.copytree(proj / "public", tmp, copy_function=clone)
                for name in sorted(names):
                    dst = tmp / name
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    dst.unlink(missing_ok=True)
                    clone(public / name, dst)
                cmd.append(f"--public-dir={tmp}")
            run(cmd, cwd=proj)
            self.done[key] = out
        return self.done[key]


def remotion_clip(cache: Cache, L: dict, k: float, speed: float, fps: int, codes: dict, bundles: Bundles) -> Path:
    proj = project_of(L["entry"])
    code = []
    if (proj, L["entry"]) not in codes:
        codes[(proj, L["entry"])] = project_hash(proj, L["entry"])
    code.append(codes[(proj, L["entry"])])
    for r in (Path(c) for c in L.get("code", [])):   # `code`: otras carpetas que el entry importa
        if r not in codes:
            codes[r] = code_hash(r)
        code.append(codes[r])
    a, b = L["frames"]
    still = bool(L.get("still"))
    public = L.get("public")
    assets = {}
    if public and (names := public_files(L)):   # sin `public` (o sin nombrar nada de ella), la clave no cambia
        assets = {"public": [[n, file_digest(public / n)] for n in names]}
    key = sha({"remotion": str(L["entry"]), "comp": L["composition"], "props": L.get("props", {}), "frames": [a, b],
               "k": k, "speed": 1 if still or not L.get("speedup", True) else speed, "fps": fps, "code": code,
               "still": still, "v": 1, **assets})

    def make_still(tmp: Path):
        with tempfile.TemporaryDirectory() as td:
            props = Path(td) / "props.json"
            props.write_text(json.dumps(L.get("props", {}), ensure_ascii=False))
            run(["npx", "remotion", "still", str(bundles.get(L["entry"], public)), L["composition"], str(tmp), f"--props={props}",
                 f"--frame={a}", "--image-format=png", f"--scale={k}", "--log=error"], cwd=proj)

    def make(tmp: Path):
        with tempfile.TemporaryDirectory() as td:
            props = Path(td) / "props.json"
            props.write_text(json.dumps(L.get("props", {}), ensure_ascii=False))
            raw = Path(td) / "raw.mov"
            run(["npx", "remotion", "render", str(bundles.get(L["entry"], public)), L["composition"], str(raw), f"--props={props}",
                 f"--frames={a}-{b}", "--codec=prores", "--prores-profile=4444", "--pixel-format=yuva444p10le",
                 "--image-format=png", f"--scale={k}", "--concurrency=2", "--log=error"], cwd=proj)
            sp = speed if L.get("speedup", True) else 1
            run([FF, "-nostdin", "-v", "error", "-y", "-i", str(raw), "-vf", f"setpts=PTS/{sp},fps={fps}",
                 "-c:v", "prores_ks", "-profile:v", "4444", "-pix_fmt", "yuva444p10le", str(tmp)])
    return cache.get(key, ".png", make_still) if still else cache.get(key, ".mov", make)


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


def default_size(design) -> tuple[int, int]:
    """Tamaño de salida sin --size: la proporción de `design` en cajas pares, dentro de LONG_SIDE y de MAX_SIZE."""
    dw, dh = design
    long = LONG_SIDE[0] if dw >= dh else LONG_SIDE[1]
    k = min(long / max(dw, dh), MAX_SIZE[0] / dw, MAX_SIZE[1] / dh)
    # los dos lados salen del mismo factor (ninguno pasa su tope, que es par); si al redondear a pares la proporción se
    # corre, se achica hasta pasar el mismo chequeo que hace build
    w, h = even(dw * k), even(dh * k)
    while max(w, h) > 2 and abs(h / dh - w / dw) > 0.01:
        k -= 2 / max(dw, dh)
        w, h = even(dw * k), even(dh * k)
    return w, h


# ── armar ─────────────────────────────────────────────────────────────────────────────────────────────────────

def build(esc: dict, out: Path, size: tuple[int, int], cache: Cache, proxy_h: int, log=print,
          native_tracks: bool = True, volumes: dict | None = None) -> dict:
    W, H = size
    dw, dh = esc["design"]
    k = W / dw
    if abs(H / dh - k) > 0.01:
        raise EscenaError(f"--size {W}x{H} no mantiene la proporción de design {dw}x{dh}")
    sc = lambda box: [round(v * k) for v in box]

    def sc_video(box) -> list[int]:
        """Caja de un video, redondeada hacia afuera: si queda corta, asoma 1 px de la tarjeta que el fondo dibuja detrás."""
        x, y, w, h = box
        x0, y0 = math.floor(x * k + 1e-6), math.floor(y * k + 1e-6)
        return [x0, y0, math.ceil((x + w) * k - 1e-6) - x0, math.ceil((y + h) * k - 1e-6) - y0]

    out.mkdir(parents=True, exist_ok=True)
    speed, fps = esc["speed"], esc["fps"]

    sources, pdims = {}, {}
    for sid, s in esc.get("sources", {}).items():
        t = time.time()
        p, pdims[sid] = proxy(cache, s["path"], proxy_h)
        sources[sid] = {"path": link_into(p, out)}
        log(f"  fuente {sid}: {p.name} ({time.time() - t:.1f} s)")

    layers, codes, bundles = [], {}, Bundles(esc.get("layers", []))

    def motion(L: dict, M: dict) -> dict:
        """keys, radius y opacity al tamaño de salida (cajas y radio se escalan; t, opacity y ease pasan tal cual);
        el `group` de la casilla pasa igual."""
        if "group" in L:
            M["group"] = L["group"]
        if "keys" in L:
            to_px = sc_video if L["kind"] == "video" else sc
            M["keys"] = [{**kk, "box": to_px(kk["box"])} for kk in L["keys"]]
            for kk in M["keys"]:
                if kk["box"][2] < 2 or kk["box"][3] < 2:
                    raise EscenaError(f"{L.get('id', L.get('source'))}: una clave queda con w o h menor que 2 px")
        if "radius" in L:
            M["radius"] = round(L["radius"] * k)
        if "opacity" in L:
            M["opacity"] = L["opacity"]
        return M

    for L in esc.get("layers", []):
        kind, z = L["kind"], L.get("z", 0)
        if kind == "video":
            box = sc_video(L["box"])
            M = {"kind": "video", "source": L["source"], "start": L["start"], "end": L["end"],
                 "srcStart": L["srcStart"], "box": box, "z": z}
            pw, ph = pdims[L["source"]]
            if L.get("fit") in FITS:   # el motor recalcula el recorte en cada cuadro desde la caja (interpolada)
                M["fit"] = L["fit"]
                M["focus"] = L.get("focus", [0.5, 0.5])
            elif "crop" in L:   # en píxeles de la fuente original → de la copia liviana
                sw, sh = probe_wh(esc["sources"][L["source"]]["path"])
                M["crop"] = [round(v * pw / sw) for v in L["crop"]]
            elif L.get("fit", "cover") == "cover":
                fx, fy = L.get("focus", [0.5, 0.5])
                c = cover_crop(box[2], box[3], pw, ph, fx, fy)
                if c != [0, 0, pw, ph]:
                    M["crop"] = c
            layers.append(motion(L, M))
        elif kind in ("image", "clip"):
            p = cache.get(sha({"file": file_key(L["path"])}), L["path"].suffix, lambda t, s=L["path"]: shutil.copy2(s, t))
            M = {"kind": kind, "id": L["id"], "path": link_into(p, out), "start": L["start"], "end": L["end"], "z": z}
            if "box" in L:
                M["box"] = sc(L["box"])
            layers.append(motion(L, M))
        elif kind == "remotion":
            t = time.time()
            p = remotion_clip(cache, L, k, speed, fps, codes, bundles)
            M = {"kind": "image" if L.get("still") else "clip", "id": L["id"], "path": link_into(p, out),
                 "start": L["start"], "end": L["end"], "z": z}
            if "box" in L:
                M["box"] = sc(L["box"])
            layers.append(motion(L, M))
            log(f"  remotion {L['id']}: {p.name} ({time.time() - t:.1f} s)")
        elif kind == "subs":
            st = L.get("style", {})
            bottom = st.get("bottom", 96) * k
            for i, ln in enumerate(sub_lines(L)):
                p, (w, h) = sub_png(cache, ln["text"], st, k)
                layers.append({"kind": "image", "id": f"{L.get('id', 'sub')}-{i:04d}", "path": link_into(p, out),
                               "start": round(ln["start"], 3), "end": round(ln["end"], 3),
                               "box": [round((W - w) / 2), round(H - bottom - h), w, h], "z": z,
                               **({"group": L["group"]} if "group" in L else {})})

    layers = drop_invalid(layers, esc["duration"], fps)
    check_limits(esc["duration"], layers)
    tracks = scene_tracks(esc)
    check_audio_limits(tracks)

    man = {"version": 1, "duration": esc["duration"], "fps": fps, "size": [W, H], "speed": speed,
           "sources": sources, "layers": layers}
    if options := live_options(esc.get("options", []), layers, tracks if native_tracks else []):
        man["options"] = options
    if tracks and native_tracks:
        if (n := audio_input_peak(tracks, esc["duration"])) > MAX_AUDIO_INPUTS:
            raise EscenaError(f"{n} entradas de audio en un mismo segundo: Frameback admite {MAX_AUDIO_INPUTS} "
                              "(clips seguidos de una pista que saltan hasta 3 s por su archivo comparten una)")
        if volumes:
            log("  aviso: --volumen se ignora con pistas en vivo: lo aplica Frameback")
        man.update(manifest_audio(esc, out))
    elif tracks:
        # Caída: un Frameback sin `live.audio-tracks` rechaza la lista. Se mezcla todo en un audio (master incluido, sin
        # loudnorm); las casillas de audio no tienen efecto. `pistas.json` queda en la carpeta (Frameback no lo lee) para sellar.
        t0 = time.time()
        # Las pistas de un grupo cuya opción viene apagada por defecto no se suman, igual que en `mezclar` sin --aplicado.
        if any("group" in t for t in tracks):
            log("  aviso: las casillas de grupos de audio no tienen efecto en el audio mezclado en uno "
                "(se usa el default de cada opción)")
        tracks = with_volumes(active_tracks(tracks, esc.get("options", []), None), volumes)
        if not tracks:
            raise EscenaError("con el default de las opciones no queda ninguna pista que sumar")
        man["audio"] = {"path": link_into(mix_aac(cache, {"master": esc["master"], "tracks": tracks}, esc["duration"]), out)}
        (out / "pistas.json").write_text(json.dumps({**tracks_decl(tracks, esc["master"]), "caida": True},
                                                    ensure_ascii=False, indent=1))
        log(f"  audio: {len(tracks)} pistas mezcladas en una ({time.time() - t0:.1f} s)")
    elif "audio" in esc:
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


# Una composición puede importar imágenes de su marca; el traductor solo calcula cajas y tiempos, así que van vacías.
ASSET_EXT = (".png", ".jpg", ".jpeg", ".webp", ".svg", ".gif")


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
             "--log-level=warning", *(f"--loader:{x}=empty" for x in ASSET_EXT), f"--outfile={bundle}"], cwd=proj)
        runner.write_text(RUNNER)
        out.parent.mkdir(parents=True, exist_ok=True)
        tmp = out.with_name(out.name + ".tmp")
        env = {**os.environ, "RONDA_PROYECTO": str(proj), "RONDA_TRADUCTOR": str(module.resolve())}
        r = run_group([node, str(runner), bundle.as_uri(), str(props.resolve()), json.dumps(opts), str(tmp), name],
                           capture_output=True, text=True, env=env)
        if r.returncode:
            raise EscenaError(f"falló el traductor: {(r.stderr or r.stdout).strip()[-800:]}")
        if opts.get("public") and (public := Path(opts["public"]).expanduser()).is_dir():
            esc = json.loads(tmp.read_text())   # las capas `remotion` se empaquetan con el mismo `public`
            for L in esc.get("layers", []):
                if L.get("kind") == "remotion":
                    L.setdefault("public", str(public.resolve()))
            tmp.write_text(json.dumps(esc, ensure_ascii=False, indent=1))
        os.replace(tmp, out)
    return json.loads(out.read_text())


def media_seconds(p: Path) -> float:
    r = run_group([FP, "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)],
                       capture_output=True, text=True)
    try:
        return float(r.stdout.strip())
    except ValueError:
        raise EscenaError(f"no pude medir {p}") from None


def add_extras(scene: Path, extras: Path, canvas: tuple[int, int] | None) -> int:
    """Suma a la escena gráficos hechos aparte, que no están en las props (los que en un render se pegan después)."""
    esc = json.loads(scene.read_text())
    dw, dh = esc.get("design", [1920, 1080])
    cw, ch = canvas or (dw, dh)
    if abs(cw / dw - ch / dh) > 0.01:
        raise EscenaError(f"--extras-lienzo {cw}x{ch} no mantiene la proporción de design {dw}x{dh}")
    rows = json.loads(extras.read_text())
    if not isinstance(rows, list):
        raise EscenaError(f"{extras}: tiene que ser una lista")
    ids = {L.get("id") for L in esc["layers"]}
    for g in rows:
        faltan = [f for f in ("id", "file", "start", "end", "x", "y", "width", "height") if f not in g]
        if faltan:
            raise EscenaError(f"{extras}: a {g.get('id', 'un gráfico')} le falta {', '.join(faltan)}")
        if g["id"] in ids:
            raise EscenaError(f"{extras}: el id {g['id']} ya existe en la escena")
        ids.add(g["id"])
        f = Path(g["file"]).expanduser().resolve()   # una ruta relativa parte de la carpeta donde se corre el comando
        if not f.exists():
            raise EscenaError(f"{extras}: no existe {f}")
        still, end = f.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp"), g["end"]
        if not still and g["start"] + media_seconds(f) < end - 0.05:
            end = round(g["start"] + media_seconds(f), 3)
            print(f"aviso: {g['id']} dura menos que su ventana; termina en {end} s", file=sys.stderr)
        esc["layers"].append({"kind": "image" if still else "clip", "id": g["id"], "path": str(f), "start": g["start"],
                              "end": end, "z": g.get("z", EXTRAS_Z),
                              "box": [g["x"] * dw / cw, g["y"] * dh / ch, g["width"] * dw / cw, g["height"] * dh / ch],
                              **({"group": g["group"]} if "group" in g else {})})
    scene.write_text(json.dumps(esc, ensure_ascii=False))
    return len(rows)


def drop_invalid(layers: list[dict], duration: float, fps: float) -> list[dict]:
    """Red de seguridad: el motor no dibuja una capa que dura menos de un cuadro ni una fuera de [0, duration].
    Una capa sin claves que se pasa del final se recorta a `duration`; con claves, o si queda fuera, se descarta."""
    eps = 1e-3
    keep, dropped = [], []
    for L in layers:
        a, b = L["start"], L["end"]
        why = None
        if a < -eps or a >= duration - eps or b <= eps:
            why = f"fuera de [0, {duration}]"
        elif b > duration + eps:
            if "keys" in L:
                why = f"termina en {b}, después de {duration}"
            else:
                L["end"] = b = duration
        if not why and b - a < 1 / fps - eps:
            why = f"dura {b - a:.3f} s (menos de un cuadro de {fps} fps)"
        if why:
            dropped.append((L.get("id", L.get("source", L["kind"])), a, b, why))
        else:
            keep.append(L)
    if dropped:
        cuales = ", ".join(f"{i} {a}-{b}" for i, a, b, _ in dropped[:6]) + ("…" if len(dropped) > 6 else "")
        print(f"aviso: {len(dropped)} capas descartadas ({cuales}); la primera: {dropped[0][3]}", file=sys.stderr)
    return keep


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
    if (n := sum(len(L.get("keys", [])) for L in layers)) > MAX_KEYS:
        raise EscenaError(f"{n} claves: Frameback admite {MAX_KEYS}")
    if (n := animated_at_once(layers)) > MAX_ANIMATED:
        raise EscenaError(f"{n} capas animándose a la vez: Frameback admite {MAX_ANIMATED}")


def animated_at_once(layers: list[dict]) -> int:
    spans = [s for L in layers if (s := animated_span(L))]
    return simultaneous([{"start": a, "end": b} for a, b in spans], key=id) if spans else 0


ROUND_RE = re.compile(r"^(?P<stem>.+_v(?P<n>\d{2,}))\.round$")


def default_cache(out: Path) -> Path:
    """La caché va en el taller: <proyecto>/edit/rondas/ si la ronda está en <proyecto>/entregas/…."""
    o = out.resolve()
    for d in o.parents:
        if d.name == "entregas":
            return d.parent / "edit" / "rondas"
    return o.parent / "rondas-cache"


def clean_cache(cache: Path) -> tuple[int, int]:
    """Borra de la caché lo que ninguna ronda usa. Un archivo (inodo) se conserva si tiene más vínculos que los que
    la propia caché le da (archivos de clave y del almacén por contenido); si no, se borran todos sus nombres. Una
    copia entre discos no cuenta como enlace."""
    entries = [p for p in cache.iterdir() if p.is_file()]
    store = cache / STORE
    if store.is_dir():
        entries += [p for p in store.iterdir() if p.is_file()]
    by_ino: dict[tuple[int, int], list[Path]] = {}
    for p in entries:
        st = p.stat()
        by_ino.setdefault((st.st_dev, st.st_ino), []).append(p)
    n = b = 0
    for names in by_ino.values():
        st = names[0].stat()
        if st.st_nlink > len(names):
            continue                  # alguna ronda (u otro nombre fuera de la caché) lo usa
        b += st.st_size
        for p in names:
            p.unlink()
            n += 1
    return n, b


def supports(feature: str, port: int, timeout: float = 2.0) -> tuple[bool, str]:
    """¿El Frameback que escucha en ese puerto declara `feature` en `supports` de /api/health? (sí/no, motivo). Solo
    127.0.0.1, sin proxy y sin seguir redirecciones; no decide por número de versión."""
    url = f"http://127.0.0.1:{port}/api/health"

    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *args):
            return None

    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect)
        with opener.open(url, timeout=timeout) as r:
            data = json.loads(r.read(1 << 20))
    except Exception as e:   # sin servidor, sin respuesta a tiempo, error HTTP, JSON roto…: siempre «no», sin traceback
        why = " ".join(str(getattr(e, "reason", e)).split())[:200]
        return False, f"sin respuesta válida de {url} ({why or type(e).__name__})"
    if not isinstance(data, dict) or data.get("app") != "frameback":
        return False, f"lo que responde en el puerto {port} no es Frameback"
    have = data.get("supports")
    if not isinstance(have, list):
        return False, "ese Frameback no declara `supports` (anterior a las capacidades)"
    if feature not in have:
        return False, f"ese Frameback no declara {feature}"
    return True, f"el Frameback del puerto {port} declara {feature}"


def parse_port(s: str) -> int:
    port = int(s)
    if not 1 <= port <= 65535:
        raise argparse.ArgumentTypeError("puerto de 1 a 65535")
    return port


def parse_size(s: str) -> tuple[int, int]:
    w, h = (int(v) for v in s.lower().split("x"))
    if w > MAX_SIZE[0] or h > MAX_SIZE[1] or w % 2 or h % 2:
        raise argparse.ArgumentTypeError(f"tamaño par y como máximo {MAX_SIZE[0]}x{MAX_SIZE[1]}")
    return w, h


def mezclar(esc: dict, args) -> int:
    all_tracks = scene_tracks(esc)
    if not all_tracks:
        raise EscenaError("la escena no tiene pistas de audio (audio como lista)")
    applied = parse_applied(args.aplicado)
    unknown = [k for k in applied or {} if k not in {o["id"] for o in esc.get("options", [])}]
    if unknown:
        raise EscenaError(f"--aplicado: la escena no tiene las opciones {', '.join(unknown)}")
    tracks = with_volumes(active_tracks(all_tracks, esc.get("options", []), applied),
                          parse_volumes(args.volumen, all_tracks))
    if not tracks:
        raise EscenaError("con esas opciones no queda ninguna pista que sumar")
    check_audio_limits(tracks)
    audio = {"master": esc["master"], "tracks": tracks}
    t = time.time()
    cache = Cache(args.cache or args.escena.resolve().parent / "rondas")
    wav = mix_tracks(cache, audio, esc["duration"], args.final)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    if run_group(["cp", "-c", str(wav), str(args.out)], capture_output=True).returncode:   # clon APFS; si no, copia
        shutil.copyfile(wav, args.out)
    side = args.out.with_suffix(".pistas.json")
    decl = tracks_decl(tracks, esc["master"])
    for d, tr in zip(decl["tracks"], tracks):
        d.update(label=tr["label"], speed=tr["speed"], file=str(tr["path"]), **({"group": tr["group"]} if "group" in tr else {}))
    side.write_text(json.dumps({**decl, "final": bool(args.final), "duration": esc["duration"]}, ensure_ascii=False, indent=1))
    print(f"mezcla: {args.out} · {', '.join(t['id'] for t in tracks)} · {'final (-14 LUFS)' if args.final else 'sin loudnorm'} · "
          f"{args.out.stat().st_size / 1048576:.0f} MiB · caché {cache.hits} reutilizados, {cache.made} nuevos{same_note(cache)} · {time.time() - t:.1f} s")
    return 0


def main() -> int:
    return ejecutar_main(_main)


def _main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sp = ap.add_subparsers(dest="cmd", required=True)
    a = sp.add_parser("armar", help="arma la carpeta de la ronda")
    a.add_argument("escena", type=Path)
    a.add_argument("-o", "--out", type=Path, required=True)
    a.add_argument("--size", type=parse_size, help="WxH de salida; def. según design: 16:9 → 1440x810, "
                                                    "9:16 → 576x1024")
    a.add_argument("--proxy-h", type=int, default=540, help="alto de las copias livianas (def. 540)")
    a.add_argument("--cache", type=Path, help="def. <proyecto>/edit/rondas/ (el taller)")
    a.add_argument("--pistas", choices=("auto", "si", "no"), default="auto",
                   help="audio como lista de pistas: auto pregunta a Frameback (live.audio-tracks); no las mezcla en uno")
    a.add_argument("--port", type=parse_port, default=4747, help="puerto de Frameback para --pistas auto (def. 4747)")
    a.add_argument("--volumen", nargs="+", action="extend", metavar="ID=dB",
                   help="volumen por pista (entero, -24 a +12) que el creador fijó en la página; solo lo aplica la caída "
                        "a audio único (con pistas en vivo lo aplica Frameback)")
    z = sp.add_parser("mezclar", help="mezcla las pistas de audio de la escena en un WAV")
    z.add_argument("escena", type=Path)
    z.add_argument("-o", "--out", type=Path, required=True, help="WAV de salida")
    z.add_argument("--final", action="store_true", help="loudnorm de dos pasadas: -14 LUFS, -1 dBTP (render en alta)")
    z.add_argument("--aplicado", nargs="+", action="extend", metavar="OPCION=true|false",
                   help="deja fuera las pistas cuyo grupo quedó apagado (lo que falta usa el default de la opción)")
    z.add_argument("--volumen", nargs="+", action="extend", metavar="ID=dB",
                   help="volumen por pista (entero, -24 a +12) del pedido aprobado; se suma al gain de la pista")
    z.add_argument("--cache", type=Path, help="def. <carpeta de la escena>/rondas")
    r = sp.add_parser("revisar", help="valida la escena sin armar nada")
    r.add_argument("escena", type=Path)
    t = sp.add_parser("traducir", help="props de una composición → escena, con su traductor")
    t.add_argument("traductor", type=Path, help="archivo .ts/.tsx que exporta ronda(props, opciones)")
    t.add_argument("props", type=Path)
    t.add_argument("-o", "--out", type=Path, required=True)
    t.add_argument("--opciones", default="{}", help="JSON que recibe el traductor (p. ej. un tramo para probar)")
    t.add_argument("--export", default="ronda", help="nombre de la función (def. ronda)")
    t.add_argument("--proyecto", type=Path, help="proyecto de Remotion (def. el que contiene al traductor)")
    t.add_argument("--extras", type=Path, help="JSON con gráficos hechos aparte que se suman como capas "
                                               "(lista de {id, file, start, end, x, y, width, height[, z]})")
    t.add_argument("--extras-lienzo", type=parse_size, help="WxH en que están medidas sus cajas (def. design)")
    s = sp.add_parser("soporta", help="¿el Frameback de ese puerto soporta esa capacidad? (sí: sale 0; no: sale 1)")
    s.add_argument("capacidad", help="p. ej. live, live.approve, live.options")
    s.add_argument("--port", type=parse_port, default=4747, help="puerto en 127.0.0.1 (def. 4747)")
    c = sp.add_parser("limpiar", help="borra de la caché lo que ya no usa ninguna ronda")
    c.add_argument("cache", type=Path)
    args = ap.parse_args()
    if args.cmd == "soporta":
        ok, why = supports(args.capacidad, args.port)
        print(f"{'sí' if ok else 'no'}: {why}")
        return 0 if ok else 1
    if args.cmd == "limpiar":
        n, b = clean_cache(args.cache)
        print(f"caché: {n} archivos sin ronda borrados ({b / 1048576:.0f} MiB)")
        return 0
    try:
        if args.cmd == "traducir":
            t = time.time()
            translate(args.traductor, args.props, args.out, json.loads(args.opciones), args.export, args.proyecto)
            if args.extras:
                print(f"extras: {add_extras(args.out, args.extras, args.extras_lienzo)} gráficos sumados")
            esc = load(args.out)
            print(f"escena: {args.out} · {len(esc.get('layers', []))} capas · {esc['duration']} s · {time.time() - t:.1f} s")
            return 0
        esc = load(args.escena)
        if args.cmd == "mezclar":
            return mezclar(esc, args)
        if args.cmd == "revisar":
            n = sum(len(sub_lines(L)) if L["kind"] == "subs" else 1 for L in esc.get("layers", []))
            vids = [L for L in esc.get("layers", []) if L["kind"] == "video"]
            lays = esc.get("layers", [])
            nk = sum(len(L.get("keys", [])) for L in lays)
            na = animated_at_once(lays)
            on = simultaneous([L for L in lays if L["kind"] != "subs"], key=id) + (1 if any(L["kind"] == "subs" for L in lays) else 0)
            if (ats := scene_tracks(esc)):
                st = audio_stats(ats)
                print(f"audio: {st['tracks']} pistas, {st['clips']} clips, {st['keys']} claves de gain, "
                      f"hasta {st['at_once']} clips a la vez, master {esc['master']} dB")
            print(f"ok: {n} capas ({len(vids)} de video, {sum(1 for L in lays if 'keys' in L)} con claves), "
                  f"{simultaneous(vids)} fuentes a la vez, hasta {on} capas visibles a la vez, {nk} claves, "
                  f"{na} animándose a la vez, {esc['duration']} s")
            bad = [(n > MAX_LAYERS, f"pasa el tope de {MAX_LAYERS} capas"), (on > MAX_ON_SCREEN, f"más de {MAX_ON_SCREEN} visibles"),
                   (nk > MAX_KEYS, f"más de {MAX_KEYS} claves"), (na > MAX_ANIMATED, f"más de {MAX_ANIMATED} animándose a la vez")]
            ast = audio_stats(scene_tracks(esc))
            peak = audio_input_peak(scene_tracks(esc), esc["duration"]) if scene_tracks(esc) else 0
            bad += [(peak > MAX_AUDIO_INPUTS, f"más de {MAX_AUDIO_INPUTS} entradas de audio en un segundo ({peak})"),
                    (ast["clips"] > MAX_AUDIO_CLIPS, f"más de {MAX_AUDIO_CLIPS} clips de audio"),
                    (ast["keys"] > MAX_GAIN_KEYS, f"más de {MAX_GAIN_KEYS} claves de gain"),
                    (ast["at_once"] > MAX_CLIPS_AT_ONCE, f"más de {MAX_CLIPS_AT_ONCE} clips de audio a la vez")]
            for b, msg in bad:
                if b:
                    print(f"aviso: {msg} (Frameback)", file=sys.stderr)
            if any(b for b, _ in bad):
                return 1
            return 0
        if not ROUND_RE.match(args.out.name):
            raise EscenaError(f"{args.out.name}: la carpeta se llama como el MP4 de esa versión, con .round "
                              "(<base>_<pieza>[_<ratio>]_vNN.round)")
        if args.out.exists():
            raise EscenaError(f"{args.out} ya existe: una ronda no se reescribe, va en la versión siguiente")
        t = time.time()
        native = use_native_tracks(args.pistas, args.port, scene_tracks(esc)) if scene_tracks(esc) else True
        cache = Cache(args.cache or default_cache(args.out))
        work = args.out.with_name(args.out.name + ".tmp")   # Frameback no reconoce este nombre: no ve rondas a medias
        man = build(esc, work, args.size or default_size(esc["design"]), cache, args.proxy_h, native_tracks=native,
                    volumes=parse_volumes(args.volumen, scene_tracks(esc)) if args.volumen else None)
        os.rename(work, args.out)
        print(f"ronda: {args.out / 'manifest.json'} · {len(man['layers'])} capas · {man['duration']} s · "
              f"caché {cache.hits} reutilizados, {cache.made} nuevos{same_note(cache)} · {time.time() - t:.1f} s")
        return 0
    except (EscenaError, KeyError, ValueError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
