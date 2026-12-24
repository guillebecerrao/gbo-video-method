#!/usr/bin/env python3
"""Revisar en baja, aprobar en alta (BL-023; contrato de Frameback BL-164, PROTOCOL §9.9.2).

Un borrador es una versión cuyo sidecar `<stem>.timeline.json` dice `"quality": "draft"`: se revisa en baja y,
cuando el creador lo aprueba, Frameback no copia nada a final/: emite `review.final_requested`. Entonces se renderiza
en alta una versión nueva de la misma pieza (`_vNN` mayor) con el mismo montaje y `"renderOf": "<archivo del
borrador>"`, y se entrega con `frameback final deliver <archivo>`. Ese render se abre como revisión propia y pasa a
final solo cuando el creador lo aprueba ahí.

    python3 scripts/borrador.py marcar entregas/yt/x_y_yt_16x9_v03.mp4
        marca como borrador un render ya hecho (p. ej. uno de Remotion); gbo_render.py y reel_render.py lo hacen
        solos con --borrador
    python3 scripts/borrador.py sellar entregas/yt/x_y_yt_16x9_v04.mp4 --de entregas/yt/x_y_yt_16x9_v03.mp4
        prepara el sidecar del render en alta para entregarlo: comprueba lo que Frameback va a comprobar, le pone
        `renderOf` y el montaje exacto del borrador, y le quita `quality`; con --render-of los renders lo hacen solos
    python3 scripts/borrador.py pedidos <proyecto> [--json]
        los pedidos de render en alta abiertos (`.frameback/drafts.json`, solo lectura)

Solo stdlib (ffprobe para medir). Nunca escribe en final/ ni en .frameback/.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import deliver  # noqa: E402  (junto a este script: scripts/ o la copia en edit/)

# PROTOCOL §9.9.2: the montage is the SHA-256 of these keys of the resolved sidecar; quality, renderOf, video,
# multicam and speakers are not part of it.
MONTAGE_KEYS = ("duration", "cover", "coverFrames", "tracks", "muted")
DURATION_TOLERANCE = 0.1   # s, Frameback's duration_differs


class BorradorError(Exception):
    """A check Frameback would fail, with its code."""

    def __init__(self, code: str, msg: str):
        super().__init__(f"{code}: {msg}")
        self.code = code


def sidecar_path(video: Path) -> Path:
    return video.with_suffix(".timeline.json")


def load_sidecar(video: Path) -> dict:
    p = sidecar_path(video)
    if not p.is_file():
        raise BorradorError("no_sidecar", f"falta {p.name} junto a {video.name}")
    return json.loads(p.read_text(encoding="utf-8"))


def write_sidecar(video: Path, sidecar: dict) -> Path:
    p = sidecar_path(video)
    p.write_text(json.dumps(sidecar, ensure_ascii=False, indent=1), encoding="utf-8")
    return p


def is_draft(sidecar: dict) -> bool:
    q = sidecar.get("quality")
    return isinstance(q, str) and q.strip().lower() == "draft"


def mark_draft(sidecar: dict) -> dict:
    """The sidecar of a draft (in place): `quality: "draft"`, never `renderOf`."""
    sidecar["quality"] = "draft"
    sidecar.pop("renderOf", None)
    return sidecar


def cut_sources(sidecar: dict) -> list:
    """What the montage cut from the sources (EDL decisions, independent of the render's resolution)."""
    out = []
    for tr in sidecar.get("tracks", []):
        for it in tr.get("items", []):
            src = it.get("source")
            if src:
                out.append((tr.get("id"), it.get("id"), src.get("name"),
                            round(float(src.get("start", 0)), 2), round(float(src.get("end", 0)), 2)))
    return out


def probe_duration(video: Path) -> float | None:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(video)],
                       capture_output=True, text=True)
    try:
        return float(r.stdout.strip())
    except ValueError:
        return None


def check_render(full: Path, draft: Path, full_side: dict, draft_side: dict) -> None:
    """Raise BorradorError with Frameback's code when `full` would not pass `frameback final deliver`."""
    if not is_draft(draft_side):
        raise BorradorError("not_a_draft", f"{draft.name} no es borrador (su sidecar no dice quality: draft)")
    fi, di = deliver.parse(full.name), deliver.parse(draft.name)
    if not fi or not di:
        raise BorradorError("invalid_name", "los nombres deben seguir references/nombres.md (…_vNN.mp4)")
    if fi["key"] != di["key"]:
        raise BorradorError("other_piece", f"{full.name} y {draft.name} no son de la misma pieza")
    if fi["n"] <= di["n"]:
        raise BorradorError("not_newer", f"{full.name} debe tener una versión mayor que {draft.name}")
    if cut_sources(full_side) != cut_sources(draft_side):
        raise BorradorError("montage_differs", "lo cortado de las fuentes no es lo del borrador: render con el "
                                               "mismo EDL que se aprobó (edl.json, no edl.next.json)")
    for k in ("cover", "coverFrames"):
        if full_side.get(k) != draft_side.get(k):
            raise BorradorError("montage_differs", f"`{k}` distinto del borrador")
    dd, fd = probe_duration(draft), probe_duration(full)
    if dd is None or fd is None:
        raise BorradorError("cannot_check", "ffprobe no pudo medir la duración")
    if abs(dd - fd) > DURATION_TOLERANCE:
        raise BorradorError("duration_differs", f"{fd:.3f}s contra {dd:.3f}s del borrador (tolerancia 0,1 s)")
    ds, fs = deliver.probe_size(draft), deliver.probe_size(full)
    if not ds or not fs:
        raise BorradorError("cannot_check", "ffprobe no pudo medir el tamaño")
    if fs[0] * fs[1] <= ds[0] * ds[1]:
        raise BorradorError("not_higher", f"{fs[0]}x{fs[1]} no tiene más píxeles que {ds[0]}x{ds[1]}")


def seal(full: Path, draft: Path) -> Path:
    """Make `full`'s sidecar the full-quality render of `draft`: checks, the draft's exact montage keys (rounding
    from a different resolution must not break the SHA-256), `renderOf`, no `quality`. Writes only that sidecar."""
    full_side, draft_side = load_sidecar(full), load_sidecar(draft)
    check_render(full, draft, full_side, draft_side)
    for k in MONTAGE_KEYS:
        if k in draft_side:
            full_side[k] = draft_side[k]
        else:
            full_side.pop(k, None)
    full_side.pop("quality", None)
    full_side["renderOf"] = draft.name
    return write_sidecar(full, full_side)


def open_requests(project: Path) -> list[dict]:
    """Frameback's open full-quality requests of a project (read only)."""
    p = project / ".frameback" / "drafts.json"
    if not p.is_file():
        return []
    reqs = (json.loads(p.read_text(encoding="utf-8")).get("requests") or {}).values()
    return [r for r in reqs if r.get("state") in ("requested", "ready")]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    m = sub.add_parser("marcar", help="marcar como borrador un render ya hecho")
    m.add_argument("video", type=Path)
    s = sub.add_parser("sellar", help="preparar el sidecar del render en alta de un borrador")
    s.add_argument("video", type=Path)
    s.add_argument("--de", type=Path, required=True, metavar="BORRADOR", help="el borrador aprobado")
    p = sub.add_parser("pedidos", help="pedidos de render en alta abiertos")
    p.add_argument("proyecto", type=Path)
    p.add_argument("--json", action="store_true")
    a = ap.parse_args()
    try:
        if a.cmd == "marcar":
            side = load_sidecar(a.video)
            if side.get("renderOf"):
                raise BorradorError("is_render", f"{a.video.name} es el render en alta de {side['renderOf']}")
            print(f"borrador → {write_sidecar(a.video, mark_draft(side)).name}")
        elif a.cmd == "sellar":
            seal(a.video, a.de)
            print(f"listo para entregar: frameback final deliver {a.video}")
        else:
            reqs = open_requests(a.proyecto)
            if a.json:
                print(json.dumps(reqs, ensure_ascii=False, indent=1))
            elif not reqs:
                print("sin pedidos de render en alta")
            for r in [] if a.json else reqs:
                extra = f" (listo: {r['readyFile']}, espera que el creador lo apruebe)" if r.get("readyFile") else ""
                print(f"{r.get('piece')}: {r.get('file')} · {r.get('state')}{extra}")
    except BorradorError as e:
        print(f"error {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
