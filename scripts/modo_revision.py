#!/usr/bin/env python3
"""Cómo toca revisar una pieza (BL-041, BL-042): en vivo si se puede; si no, en baja; el alta, solo al aprobar.

    python3 scripts/modo_revision.py entregas/<pieza> --composicion GboLongform      # la primera vez; después sin ella
    python3 scripts/modo_revision.py entregas/<pieza> --traductor src/mia/ronda.ts  # composición propia del perfil
    python3 scripts/modo_revision.py entregas/<pieza> --composicion ninguna         # sin traductor: se revisa en baja
    python3 scripts/modo_revision.py --plantilla [--proyecto DIR]                   # ¿tu plantilla Remotion alcanza?

Imprime `vivo`, `baja` o `plantilla` (tu copia de Remotion no tiene lo que la versión en vivo necesita), el motivo, el
puerto de Frameback y el comando siguiente; sale 0. Guarda la composición en `edit/<pieza>/revision.json`; el puerto y
el modo no se guardan: se comprueban cada vez. Nunca escribe en el proyecto de Remotion.

`deliver.py`, `gbo_render.py` y `reel_render.py` usan `exigir`: si tocaba la versión en vivo, no dan nombre, no
renderizan ni entregan un MP4 sin `--mp4 "motivo"`. Solo stdlib.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import sys
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
INSTALADA = Path.home() / ".claude/skills/gbo-video"
PUERTOS = range(4747, 4757)

# composición → (traductor, archivos donde se declara la prop `ronda`), relativos al proyecto de Remotion
# (references/ronda.md § Traductores incluidos)
COMPOSICIONES = {
    "GboLongform": ("src/long/ronda.ts", ("src/long/types.ts", "src/long/GboLongform.tsx")),
    "GboReel": ("src/reel/ronda.ts", ("src/reel/types.ts", "src/reel/GboReel.tsx")),
    "GboVertical": ("src/ronda-vertical.ts", ("src/types.ts", "src/GboVertical.tsx")),
    "GboMontage": ("src/reel/ronda-montage.ts", ("src/reel/GboMontage.tsx",)),
}
COMUN = "src/ronda-comun.ts"
PROP_RE = re.compile(r"\bronda\?\s*:")


# ── Frameback ───────────────────────────────────────────────────────────────────────────────────────────────────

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


def encontrar(feature: str, port: int | None = None) -> int | None:
    """El primer puerto local cuyo Frameback declara `feature` (4747 a 4756); con `port`, solo ese."""
    return next((p for p in ([port] if port else PUERTOS) if supports(feature, p)[0]), None)


def donde(port: int | None) -> str:
    return f"el puerto {port}" if port else f"los puertos {PUERTOS[0]} a {PUERTOS[-1]}"


# ── plantilla de Remotion (BL-042) ──────────────────────────────────────────────────────────────────────────────

def skill_remotion() -> Path:
    d = HERE.parent / "remotion"
    return d if (d / COMUN).is_file() else INSTALADA / "remotion"


def proyecto_remotion(proyecto: Path | str | None = None) -> Path:
    """El proyecto de Remotion del creador (references/remotion.md); sin copia propia, la plantilla de la skill."""
    if proyecto or os.environ.get("GBO_REMOTION_DIR"):
        return Path(proyecto or os.environ["GBO_REMOTION_DIR"]).expanduser()
    perfiles = [os.environ.get("GBO_VIDEO_PROFILE"), str(Path.home() / ".config/gbo-video")]
    for p in filter(None, perfiles):
        d = Path(p).expanduser() / "remotion"
        if d.is_dir():
            return d
    return skill_remotion()


def faltantes(composicion: str, proyecto: Path) -> list[dict]:
    """Lo que le falta a ese proyecto para la versión en vivo de la composición: solo si existen el traductor,
    ronda-comun.ts y la prop `ronda`. No compara contenidos: el perfil difiere a propósito (marca, composiciones)."""
    traductor, declaran = COMPOSICIONES[composicion]
    skill, out = skill_remotion(), []
    for rel in (traductor, COMUN):
        if not (proyecto / rel).is_file():
            out.append({"falta": rel, "portar_desde": str(skill / rel)})
    if not any((proyecto / r).is_file() and PROP_RE.search((proyecto / r).read_text(errors="replace")) for r in declaran):
        out.append({"falta": f"la prop `ronda` en {composicion} ({' o '.join(declaran)})",
                    "portar_desde": " y ".join(str(skill / r) for r in declaran)})
    return out


def lista(faltan: list[dict]) -> str:
    return "\n".join(f"  - {f['falta']}" + (f"  ← {f['portar_desde']}" if f["portar_desde"] else "") for f in faltan)


def revisar(composicion: str | None, traductor: Path | None, proyecto: Path) -> list[dict]:
    """Lo que falta para armar en vivo: de una composición propia (`--traductor`) solo se comprueba que exista."""
    if traductor:
        return [] if traductor.is_file() else [{"falta": str(traductor), "portar_desde": None}]
    return faltantes(composicion, proyecto)


# ── revision.json ───────────────────────────────────────────────────────────────────────────────────────────────

def revision_path(project: Path, piece: str) -> Path:
    return project / "edit" / piece / "revision.json"


def leer(project: Path, piece: str) -> dict | None:
    """{"composicion", "traductor" (Path | None)} de la pieza, o None si no está decidido (o el archivo no sirve)."""
    try:
        d = json.loads(revision_path(project, piece).read_text(encoding="utf-8"))
        comp, trad = d.get("composicion"), d.get("traductor")
        trad = project / trad if trad else None   # una ruta absoluta se queda igual
    except (OSError, ValueError, AttributeError, TypeError):
        return None
    return {"composicion": comp, "traductor": trad} if trad or comp in (*COMPOSICIONES, "ninguna") else None


def guardar(project: Path, piece: str, composicion: str | None, traductor: Path | None) -> None:
    if traductor:
        traductor = os.path.relpath(traductor, project) if project in traductor.parents else str(traductor)
    path = revision_path(project, piece)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"composicion": composicion, "traductor": traductor}, ensure_ascii=False) + "\n",
                    encoding="utf-8")


# ── comandos ────────────────────────────────────────────────────────────────────────────────────────────────────

def script(name: str) -> str:
    f = HERE / name
    return str(f if f.is_file() else INSTALADA / "scripts" / name)


def rel(p: Path) -> str:
    return os.path.relpath(p)


def comandos_vivo(project: Path, piece: str, traductor: Path | str | None, salida: str) -> list[str]:
    escena = rel(project / "edit" / piece / "escena.json")
    trad = traductor or "<traductor de la composición>"
    return [f"python3 {script('ronda.py')} traducir {trad} <props.json> -o {escena}",
            f"python3 {script('ronda.py')} armar {escena} -o {salida}"]


# ── exigir (BL-041) ─────────────────────────────────────────────────────────────────────────────────────────────

_DELIVER = None


def _deliver():
    """deliver.py junto a este módulo (o el de la skill instalada): los nombres y las versiones se leen con él."""
    global _DELIVER
    if _DELIVER is None:
        f = HERE / "deliver.py"
        if not f.is_file():
            f = INSTALADA / "scripts" / "deliver.py"
        spec = importlib.util.spec_from_file_location("gbo_deliver_modo", f)
        _DELIVER = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(_DELIVER)
    return _DELIVER


def tiene_revision(piece_dir: Path, previous: str, piece: str, below: int) -> bool:
    """¿Alguna versión anterior del video de la pieza se abrió en Frameback? (review/ propio o en anteriores/)"""
    for d in (piece_dir / "review", piece_dir / previous / "review"):
        if d.is_dir():
            for sub in d.iterdir():
                info = _deliver().parse(sub.name + ".x")
                if sub.is_dir() and info and not info["artifact"] and info["piece"] == piece and info["n"] < below:
                    return True
    return False


def exigir(video: Path, *, composicion: str | None = None, solo_decidido: bool = False, port: int | None = None,
           piece_dir: Path | None = None, project: Path | None = None, previous: str = "anteriores",
           proyecto: Path | None = None) -> dict | None:
    """¿Se puede hacer este video como MP4? None = sí. Si no, {"modo": vivo | plantilla | sin-decidir, "mensaje"}.

    Solo se exige la versión en vivo a versiones del video (nunca covers, thumbs ni post) con número >= 2, en una pieza
    que ya tiene revisión de Frameback y con un servidor `live` encendido. `composicion` es la que el llamador sabe que
    va a renderizar (manda revision.json); si no está en COMPOSICIONES (propia del perfil, o "" si no la dice), cuenta
    como sin decidir. Con `solo_decidido`, sin revision.json solo se exige si la última versión es `.round`."""
    video = Path(video).absolute()
    info = _deliver().parse(video.name)
    suffix = video.suffix.lower()
    if not info or info["artifact"] or info["n"] < 2 or suffix == ".round" or suffix not in _deliver().VIDEO_EXT:
        return None
    piece, piece_dir = info["piece"], piece_dir or video.parent
    project = project or (piece_dir.parent if piece_dir.name == "entregas" else piece_dir.parent.parent)
    if not tiene_revision(piece_dir, previous, piece, info["n"]):
        return None
    rev = leer(project, piece)
    if rev and rev["composicion"] == "ninguna":
        return None
    propia = composicion is not None and composicion not in COMPOSICIONES
    composicion = None if propia else composicion
    en_vivo = False   # sin revision.json ni composición conocida: ¿la última versión de la pieza es una ronda?
    if not rev and not composicion:
        last = _deliver().latest_video(_deliver().number_dirs(piece_dir, previous, ""), info["key"], below=info["n"])
        en_vivo = bool(last) and last[1].suffix == ".round"
        if solo_decidido and not en_vivo:
            return None
    live = encontrar("live", port)
    if not live:
        return None
    ronda = rel(video.with_suffix(".round"))
    escape = 'Si de verdad toca un MP4 (p. ej. el render en alta ya aprobado), repite con --mp4 "motivo".'
    comp = rev["composicion"] if rev else composicion
    trad = rev["traductor"] if rev else None
    if rev or composicion:
        proyecto = proyecto_remotion(proyecto)
        faltan = revisar(comp, trad, proyecto)
        if faltan:
            return {"modo": "plantilla", "mensaje":
                    f"toca la versión en vivo (Frameback en el puerto {live}), pero a {trad or proyecto} le falta:\n"
                    f"{lista(faltan)}\nPórtalo sin pisar tu marca y arma la ronda. {escape}"}
        trad = trad or proyecto / COMPOSICIONES[comp][0]
    elif not en_vivo:
        opciones = ("--traductor RUTA   (composición propia; si no tiene traductor, --composicion ninguna)" if propia
                    else f"--composicion {'|'.join(COMPOSICIONES)}|ninguna   (o --traductor RUTA)")
        return {"modo": "sin-decidir", "mensaje":
                f"hay un Frameback con versión en vivo en el puerto {live} y la pieza {piece!r} no tiene modo de "
                f"revisión decidido. Dilo una vez:\n  python3 {script('modo_revision.py')} {rel(piece_dir)} {opciones}\n"
                f"{escape}"}
    cmds = "\n".join(f"  {c}" for c in comandos_vivo(project, piece, trad, ronda))
    return {"modo": "vivo", "mensaje":
            f"toca la versión en vivo, no un MP4 (Frameback en el puerto {live}). Arma la ronda:\n{cmds}\n{escape}"}


# ── CLI ─────────────────────────────────────────────────────────────────────────────────────────────────────────

def ubicar(folder: Path) -> tuple[Path, str]:
    """(proyecto, pieza) de `entregas/<pieza>` (la carpeta puede no existir todavía)."""
    d = _deliver()
    folder = Path(os.path.abspath(folder))
    piece = folder.name
    if not d.PIECE_RE.match(piece):
        sys.exit(f"modo_revision: {folder} no es la carpeta de una pieza (entregas/<pieza>: reel, yt, feed, reel-1-…)")
    project = next((p for p in list(folder.parents)[:4] if any((p / m).is_file() for m in d.MANIFESTS)), None)
    if project is None:
        if folder.parent.name != "entregas":
            sys.exit(f"modo_revision: se espera <proyecto>/entregas/{piece}, no {folder}")
        project = folder.parent.parent
    return project, piece


def modo(folder: Path, composicion: str | None, traductor: Path | None, port: int | None,
         proyecto: Path | None) -> dict:
    d = _deliver()
    project, piece = ubicar(folder)
    if composicion or traductor:
        traductor = Path(os.path.abspath(traductor)) if traductor else None
        guardar(project, piece, composicion, traductor)
    else:
        rev = leer(project, piece)
        composicion, traductor = (rev["composicion"], rev["traductor"]) if rev else (None, None)
    live = encontrar("live", port)
    out = {"modo": "baja", "motivo": "", "puerto": live, "composicion": composicion,
           "traductor": str(traductor) if traductor else None, "faltan": [], "comandos": []}
    if live and not (composicion or traductor):
        sys.exit(f"modo_revision: falta decir qué se renderiza: --composicion {'|'.join(COMPOSICIONES)}|ninguna "
                 "(o --traductor RUTA)")
    proyecto = proyecto_remotion(proyecto)
    if composicion != "ninguna" and (composicion or traductor):
        out["faltan"] = revisar(composicion, traductor, proyecto)

    piece_dir = Path(os.path.abspath(folder))
    versions = [v for dd in d.number_dirs(piece_dir, "anteriores", "") if dd.is_dir() for f in dd.iterdir()
                if (v := d.parse(f.name)) and not v["artifact"] and v["piece"] == piece]
    m = d.PROJECT_FOLDER_RE.match(project.name)
    key = max(versions, key=lambda v: v["n"])["key"] if versions else \
        f"{m.group('base') if m else '<topico>_<situacion>'}_{piece}"
    siguiente = f"python3 {script('deliver.py')} --next {rel(piece_dir / key)}"

    baja = [siguiente, "renderiza ese nombre en baja: gbo_render.py | reel_render.py … --borrador (tras "
                       f"`npx remotion render`, python3 {script('borrador.py')} marcar <video>)"]
    if composicion == "ninguna":
        out.update(motivo="la pieza no tiene traductor (composición ninguna)", comandos=baja)
    elif not live:
        out.update(motivo=f"ningún Frameback con versión en vivo (`live`) en {donde(port)}", comandos=baja)
    elif out["faltan"]:
        out.update(modo="plantilla", motivo=f"a {traductor or proyecto} le falta lo que la versión en vivo necesita",
                   comandos=["porta lo que falta (sin pisar tu marca) y vuelve a correr este comando"])
    else:
        salida = rel(piece_dir / f"<nombre de --next>.round")
        trad = traductor or proyecto / COMPOSICIONES[composicion][0]
        out.update(modo="vivo", motivo=f"hay traductor y el Frameback del puerto {live} declara live",
                   comandos=[siguiente, *comandos_vivo(project, piece, trad, salida)])
    return out


def parse_port(s: str) -> int:
    port = int(s)
    if not 1 <= port <= 65535:
        raise argparse.ArgumentTypeError("puerto de 1 a 65535")
    return port


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("pieza", type=Path, nargs="?", help="la carpeta de la pieza: entregas/<pieza>")
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--composicion", choices=[*COMPOSICIONES, "ninguna"], help="lo que renderiza la pieza")
    g.add_argument("--traductor", type=Path, help="traductor de una composición propia del perfil")
    ap.add_argument("--port", type=parse_port, help=f"puerto de Frameback (def. busca de {PUERTOS[0]} a {PUERTOS[-1]})")
    ap.add_argument("--proyecto", type=Path, help="proyecto de Remotion (def. GBO_REMOTION_DIR o el del perfil)")
    ap.add_argument("--plantilla", action="store_true", help="revisar las composiciones de tu plantilla y salir")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()

    if a.plantilla:
        proyecto = proyecto_remotion(a.proyecto)
        faltan = {c: faltantes(c, proyecto) for c in COMPOSICIONES}
        if a.json:
            print(json.dumps({"proyecto": str(proyecto), "faltan": faltan}, ensure_ascii=False, indent=1))
        else:
            print(f"plantilla: {proyecto}")
            for c, f in faltan.items():
                print(f"{c}: falta\n{lista(f)}" if f else f"{c}: lista para la versión en vivo")
        return 0
    if a.pieza is None:
        ap.error("falta la carpeta de la pieza (entregas/<pieza>), o --plantilla")
    out = modo(a.pieza, a.composicion, a.traductor, a.port, a.proyecto)
    if a.json:
        print(json.dumps(out, ensure_ascii=False, indent=1))
        return 0
    print(out["modo"])
    print(f"motivo: {out['motivo']}")
    print(f"puerto: {out['puerto'] or 'ninguno'}")
    if out["faltan"]:
        print(f"falta:\n{lista(out['faltan'])}")
    print("sigue:\n" + "\n".join(f"  {c}" for c in out["comandos"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
