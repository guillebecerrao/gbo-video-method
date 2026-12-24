#!/usr/bin/env python3
"""Comprueba lo que se va a entregar, antes de entregarlo. Solo lee (stdlib; ffmpeg y ffprobe en el PATH).

    python3 <skill>/scripts/verificar_entrega.py <proyecto> [<pieza> ...] [--archivo <mp4>] [--edl <edl.json>]

Sin piezas revisa todas las de entregas/. Con --archivo comprueba ese render (de una sola pieza) antes de moverlo a
entregas/<pieza>/: sus sidecars (<stem>.timeline.json, <stem>.script.json) deben estar junto al archivo. Sin --archivo
revisa el video vigente de la pieza (el único *_vNN.mp4 de su carpeta).

FALLA (sale con 1; con fallas no se entrega):
  - la portada declarada: el `cover` del EDL (--edl; por defecto edit/<pieza>/edl.json o edit/edl.json) y el `cover` del
    timeline no coinciden, la imagen no existe en entregas/<pieza>/ (publicacion/<artefacto>/, la carpeta de la pieza o
    anteriores/), o el primer cuadro del video no se parece a ella (cuando hay coverFrames);
  - tiempos negativos, invertidos o fuera de la duración del video en los sidecars (se ignora `source`, que está en
    tiempo de la grabación);
  - comentarios de las revisiones vigentes sin cerrar, informativos incluidos: los que siguen `pending` o `in_progress`.
    Se aceptan `applied`, `declined`, `needs_info` (espera al creador) y los que el creador ya cerró o borró.
Sale con 0 si todo está bien. Solo se muestra el id del comentario, nunca su texto.
"""
import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

CERRADO_HUMANO = ("deleted", "verified", "resolved_by_human")
CERRADO_AGENTE = ("applied", "declined", "needs_info")
TIEMPOS = ("start", "end", "time", "at")


def leer(p: Path):
    return json.loads(p.read_text(encoding="utf-8"))


def duracion(v: Path) -> float:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "json", str(v)],
                       capture_output=True, text=True, check=True)
    return float(json.loads(r.stdout)["format"]["duration"])


def tamano(v: Path):
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height",
                        "-of", "json", str(v)], capture_output=True, text=True, check=True)
    s = json.loads(r.stdout)["streams"][0]
    return s["width"], s["height"]


def parecido(video: Path, img: Path, w: int, h: int):
    f = (f"[0:v:0]trim=end_frame=1,scale={w}:{h},format=yuv420p[a];"
         f"[1:v]scale={w}:{h},format=yuv420p[b];[a][b]ssim")
    r = subprocess.run(["ffmpeg", "-nostdin", "-hide_banner", "-i", str(video), "-i", str(img), "-lavfi", f,
                        "-f", "null", "-"], capture_output=True, text=True)
    m = re.search(r"All:([\d.]+)", r.stderr)
    return float(m[1]) if m else None


def tiempos(x, dur: float, ruta: str = ""):
    """Rutas de los tiempos negativos, invertidos o pasados de la duración, sin entrar en `source`."""
    if isinstance(x, dict):
        for k in TIEMPOS:
            v = x.get(k)
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                if v < 0 or (k != "at" and v > dur + 0.15):
                    yield f"{ruta or '.'}{k}={v:g}"
        if isinstance(x.get("start"), (int, float)) and isinstance(x.get("end"), (int, float)) and x["end"] < x["start"]:
            yield f"{ruta or '.'}end<start"
        for k, y in x.items():
            if k != "source":
                yield from tiempos(y, dur, f"{ruta}{k}.")
    elif isinstance(x, list):
        for i, y in enumerate(x):
            yield from tiempos(y, dur, f"{ruta}[{i}].")


def imagen_portada(d: Path, stem: str):
    for base in (d, d / "anteriores"):
        for f in [*base.glob(f"publicacion/*/{stem}.*"), *base.glob(f"{stem}.*"), *base.glob(f"publicacion/{stem}.*")]:
            if f.suffix.lower() in (".jpg", ".jpeg", ".png"):
                return f
    return None


def edl_de(P: Path, pieza: str, explicito):
    for f in ([Path(explicito)] if explicito else [P / "edit" / pieza / "edl.json", P / "edit" / "edl.json"]):
        if f.exists():
            return f
    return None


def revisar_portada(P: Path, d: Path, v: Path, tl: dict, edl, F: list, A: list) -> None:
    ct = tl.get("cover")
    if edl is None:
        A.append("sin EDL: no se compara la portada declarada del EDL")
    else:
        ce = leer(edl).get("cover")
        if (ce or None) != (ct or None):
            F.append(f"la portada del EDL ({ce}) y la del timeline ({ct}) no coinciden")
    if not ct:
        return
    img = imagen_portada(d, ct)
    if not img:
        F.append(f"declara la portada {ct}, que no existe en entregas/{d.name}/")
    elif tl.get("coverFrames", 1) > 0:
        w, h = tamano(v)
        s = parecido(v, img, w, h)
        if s is None or s < 0.97:
            F.append(f"declara la portada {ct}, pero el primer cuadro del video es otro (parecido {s})")


def revisar_comentarios(d: Path, F: list) -> int:
    n = 0
    rev = [*d.glob("review/*/review.json"), *d.glob("publicacion/*/review/*/review.json")]
    for r in sorted(p.parent for p in rev):
        for cj in sorted(r.glob("comments/c-*.json")):
            c = leer(cj)
            n += 1
            if c.get("openedBy") == "agent" or c["human"]["status"] in CERRADO_HUMANO:
                continue
            if c["agent"]["status"] not in CERRADO_AGENTE:
                F.append(f"{r.name} {c['id']}: sin cerrar, en «{c['agent']['status']}»")
    return n


def revisar(P: Path, d: Path, v: Path, edl, F: list, A: list) -> int:
    dur = duracion(v)
    tlp, scp = v.with_suffix(".timeline.json"), v.with_suffix(".script.json")
    for p in (tlp, scp):
        if not p.exists():
            F.append(f"falta {'.'.join(p.name.split('.')[-2:])}")
    if tlp.exists():
        tl = leer(tlp)
        revisar_portada(P, d, v, tl, edl, F, A)
        mal = list(tiempos(tl.get("tracks", []), dur))
        if mal:
            F.append("tiempos negativos o fuera del video en el timeline: " + ", ".join(mal[:5]) +
                     (f" y {len(mal) - 5} más" if len(mal) > 5 else ""))
    if scp.exists():
        mal = list(tiempos({k: y for k, y in leer(scp).items() if k != "video"}, dur))
        if mal:
            F.append("tiempos negativos o fuera del video en el guion: " + ", ".join(mal[:5]))
    return revisar_comentarios(d, F)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("proyecto", type=Path)
    ap.add_argument("piezas", nargs="*")
    ap.add_argument("--archivo", type=Path, help="render por entregar (una sola pieza)")
    ap.add_argument("--edl", type=Path, help="EDL del que salió el render")
    o = ap.parse_args()
    P = o.proyecto.resolve()
    dirs = sorted(x for x in (P / "entregas").glob("*") if x.is_dir())
    falta = set(o.piezas) - {d.name for d in dirs}
    if falta:
        raise SystemExit(f"no existe en entregas/: {', '.join(sorted(falta))}")
    if o.archivo and len(o.piezas) != 1:
        raise SystemExit("--archivo necesita exactamente una pieza")
    mal = leidos = 0
    for d in dirs:
        if o.piezas and d.name not in o.piezas:
            continue
        F, A = [], []
        vids = [o.archivo.resolve()] if o.archivo else sorted(d.glob("*_v[0-9][0-9].mp4"))
        if len(vids) != 1:
            if vids:
                F.append(f"hay {len(vids)} videos vigentes; debe haber uno")
            else:
                continue
        else:
            try:
                leidos += revisar(P, d, vids[0], edl_de(P, d.name, o.edl), F, A)
            except (subprocess.CalledProcessError, KeyError, ValueError, OSError) as e:
                F.append(f"no se pudo comprobar: {type(e).__name__} {e}")
        mal += bool(F)
        print(("FALLA " if F else "aviso " if A else "ok    ") + d.name)
        for x in F:
            print("   ✗", x)
        for x in A:
            print("   ·", x)
    print(f"comentarios leídos: {leidos}")
    return 1 if mal else 0


if __name__ == "__main__":
    sys.exit(main())
