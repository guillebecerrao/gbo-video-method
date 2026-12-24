#!/usr/bin/env python3
"""Reúne lo que el creador escribió en un proyecto, para la retro (fase 9). Solo lee el proyecto (stdlib).

    python3 <skill>/scripts/extraer_comentarios.py <proyecto> [-o edit/retro/comentarios.md] [--chat <sesion.jsonl> ...]

Lee los eventos de TODAS las revisiones de Frameback: entregas/<pieza>/review/<stem>/, entregas/<pieza>/publicacion/
<artefacto>/review/<stem>/ y lo mismo bajo anteriores/ (cada una con su events.ndjson), más los pedidos de
contexto/pedidos/*.md y, si se dan, transcripciones de sesión (.jsonl). Los comentarios que Frameback traspasa a la
versión siguiente se cuentan una sola vez.

La salida es Markdown agrupada por pieza. Al principio, los MARCADOS: mensajes donde el creador pidió guardar, anotar o
recordar algo, o lo dio como regla («guarda», «desde ahora», «siempre», «para todos»…). Cada marcado se cierra en la
retro con un destino (perfil | formato:<tipo> | proyecto) o descartado con su razón. Los textos que escribe el botón de
Frameback (elegir una portada, pedir una generación) no se marcan. Con -o escribe el archivo; sin -o, lo imprime.
"""
import argparse
import json
import re
from pathlib import Path

MARCA = re.compile(
    r"aprendizaj|buena[s]? pr[aá]ctica|\banota|gu[aá]rda(?!do)|guardes|guardar|recu[eé]rd|\bregla|"
    r"de ahora en (adelante|m[aá]s)|desde ahora|a partir de ahora|para todos|todos los (reels|videos|v[ií]deos|shorts)|"
    r"en general|para futuros|a futuro|pr[oó]xim[oa]s? (video|v[ií]deo|reel|vez)|siempre|nunca|que quede",
    re.I,
)
# textos que escribe el botón de Frameback, sin opinión del creador
BOTON = re.compile(r"^(Use \S+ as this video's cover|Generate (cover|post|thumb)[^.]*\.?\s*$)")
PROYECTO = "(proyecto)"


def pieza_de(raiz: Path, f: Path) -> str:
    partes = f.relative_to(raiz).parts          # entregas/<pieza>/...
    return partes[1] if len(partes) > 2 and partes[0] == "entregas" else PROYECTO


def eventos(raiz: Path):
    for f in sorted((raiz / "entregas").rglob("events.ndjson")):
        for linea in f.read_text(encoding="utf-8").splitlines():
            try:
                e = json.loads(linea)
            except ValueError:
                continue
            if e.get("actor") != "human":
                continue
            d = e.get("data") or {}
            texto = d.get("body") or d.get("text") or ""
            if e.get("type") == "choice.set":
                texto = f"(elige la variante {d.get('variant')})"
            if texto:
                donde = f"{f.parent.name} {e.get('commentId') or ''}".strip()
                yield e.get("at", ""), pieza_de(raiz, f), donde, " ".join(texto.split())


def pedidos(raiz: Path):
    for f in sorted((raiz / "contexto" / "pedidos").glob("*.md")):
        t = f.read_text(encoding="utf-8")
        m = re.search(r"<!-- frameback-text \S+ begin[^>]*-->\n(.*?)\n<!-- frameback-text", t, re.S)
        c = re.search(r'^created: "([^"]+)"', t, re.M)
        yield (c.group(1) if c else ""), PROYECTO, f"pedido {f.stem}", " ".join((m.group(1) if m else t).split())


def chat(rutas):
    for r in rutas:
        for linea in Path(r).read_text(encoding="utf-8").splitlines():
            try:
                e = json.loads(linea)
            except ValueError:
                continue
            if e.get("type") != "user" or e.get("isMeta") or e.get("isSidechain") or e.get("isCompactSummary"):
                continue
            c = (e.get("message") or {}).get("content")
            partes = [c] if isinstance(c, str) else [x.get("text", "") for x in c or [] if x.get("type") == "text"]
            t = re.sub(r"<system-reminder>.*?</system-reminder>", "", "\n".join(partes), flags=re.S).strip()
            if t and not t.startswith(("<", "[Request interrupted", "Caveat:", "This session is being continued")):
                yield e.get("timestamp", ""), PROYECTO, "chat", " ".join(t.split())


def linea(f, caja: str = "") -> str:
    return f"- {caja}{f[0][:16]} · {f[2]} · {f[3]}"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("proyecto", type=Path)
    ap.add_argument("-o", "--salida", type=Path)
    ap.add_argument("--chat", nargs="*", default=[], help="transcripciones de sesión (.jsonl), opcional")
    o = ap.parse_args()
    vistos, filas = set(), []
    for f in sorted([*eventos(o.proyecto), *pedidos(o.proyecto), *chat(o.chat)]):
        # Frameback copia los comentarios abiertos a la versión siguiente: queda solo el original
        if f[3].startswith("(elige") or (f[1], f[3]) not in vistos:
            vistos.add((f[1], f[3]))
            filas.append(f)
    marcados = [f for f in filas if MARCA.search(f[3]) and not BOTON.match(f[3])]
    piezas = sorted({f[1] for f in filas}, key=lambda p: (p == PROYECTO, p))
    doc = [f"# Lo que escribió el creador: {o.proyecto.resolve().name}", "",
           f"{len(filas)} mensajes en {len(piezas)} grupos, {len(marcados)} marcados.", "",
           "## Marcados: cada uno necesita destino (perfil | formato:<tipo> | proyecto) o descarte con razón", ""]
    for p in piezas:
        mp = [f for f in marcados if f[1] == p]
        if mp:
            doc += [f"### {p}", "", *[linea(f, "[ ] ") for f in mp], ""]
    if not marcados:
        doc += ["(ninguno)", ""]
    doc += ["## Todo, por pieza y en orden", ""]
    for p in piezas:
        doc += [f"### {p}", "", *[linea(f) for f in filas if f[1] == p], ""]
    if o.salida:
        o.salida.parent.mkdir(parents=True, exist_ok=True)
        o.salida.write_text("\n".join(doc), encoding="utf-8")
        print(f"{o.salida}: {len(filas)} mensajes, {len(marcados)} marcados")
    else:
        print("\n".join(doc))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
