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
    python3 scripts/borrador.py sellar entregas/yt/x_y_yt_16x9_v05.mp4 --de entregas/yt/x_y_yt_16x9_v04.round \
            [--aplicado chapter-pill=true subtitles=false] [--mezcla edit/mezcla_final.wav]
        lo mismo para una versión en vivo aprobada (PROTOCOL §9.9.3): `renderOf` = la carpeta, los cortes de su sidecar
        y, si el manifiesto trae `options`, las que afirmas haber aplicado al renderizar (`--aplicado`, todas). Si la
        versión tiene pistas de audio, `--mezcla` es la mezcla de `ronda.py mezclar --final` (con su `.pistas.json`):
        se compara con las pistas del manifiesto y los volúmenes aprobados, y el sidecar declara `audioTracks`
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
import ronda  # noqa: E402  (las pistas de audio: mismas funciones que arman la versión en vivo y la mezcla)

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


def read_json(p: Path) -> dict:
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise BorradorError("invalid_json", f"no se puede leer {p.name}: {e if isinstance(e, ValueError) else e.strerror}")
    if not isinstance(data, dict):
        raise BorradorError("invalid_json", f"{p.name} no es un objeto JSON")
    return data


def check_names(full: Path, draft: Path) -> None:
    fi, di = deliver.parse(full.name), deliver.parse(draft.name)
    if not fi or not di:
        raise BorradorError("invalid_name", "los nombres deben seguir references/nombres.md (…_vNN.mp4)")
    if fi["key"] != di["key"]:
        raise BorradorError("other_piece", f"{full.name} y {draft.name} no son de la misma pieza")
    if fi["n"] <= di["n"]:
        raise BorradorError("not_newer", f"{full.name} debe tener una versión mayor que {draft.name}")


def check_render(full: Path, draft: Path, full_side: dict, draft_side: dict) -> None:
    """Raise BorradorError with Frameback's code when `full` would not pass `frameback final deliver`."""
    if not is_draft(draft_side):
        raise BorradorError("not_a_draft", f"{draft.name} no es borrador (su sidecar no dice quality: draft)")
    check_names(full, draft)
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


def primary_track(sidecar: dict) -> tuple[int, list] | None:
    """(index, items in order) of the track Frameback reads the cuts from (its `primaryCuts`), or None."""
    def placed(i):
        return bool(i.get("source")) and i.get("end") is not None and i["end"] > i["start"]

    tracks = sidecar.get("tracks") or []
    for any_type in (True, False):
        for n, tr in enumerate(tracks):
            if any_type and tr.get("id") != "cuts":
                continue
            items = [i for i in tr.get("items", []) if placed(i) and (any_type or i.get("type") == "range")]
            if items:
                return n, sorted(items, key=lambda i: i["start"])
    return None


def cut_list(sidecar: dict) -> list:
    """Frameback's `cutList`: [source, start, end, source start, source end], contiguous pieces of one source joined."""
    out: list = []
    found = primary_track(sidecar)
    for i in found[1] if found else []:
        src = i["source"]
        end = src.get("end")
        if end is None:
            end = src["start"] + (i["end"] - i["start"])
        c = [src["name"], i["start"], i["end"], src["start"], end]
        last = out[-1] if out else None
        if last and last[0] == c[0] and abs(last[2] - c[1]) < 0.05 and abs(last[4] - c[3]) < 0.05:
            last[2], last[4] = c[2], c[4]
        else:
            out.append(c)
    return out


def cuts_differ(approved: list, render: list) -> str | None:
    """Frameback's `cutsDiffer` (0.1 s of tolerance)."""
    if not render:
        return "el sidecar del render no trae cortes"
    for n in range(max(len(approved), len(render))):
        a = approved[n] if n < len(approved) else None
        b = render[n] if n < len(render) else None
        if not a or not b or a[0] != b[0] or any(abs(a[k] - b[k]) > DURATION_TOLERANCE for k in (1, 2, 3, 4)):
            return f"primera diferencia en {(a or b)[1]:.1f} s"
    return None


def find_project(video: Path) -> Path | None:
    for d in video.resolve().parents:
        if any((d / m).is_file() for m in deliver.MANIFESTS) or (d / ".frameback" / "drafts.json").is_file():
            return d
    return None


def yes_no(options: dict) -> str:
    return ", ".join(f"{k}={'sí' if v else 'no'}" for k, v in options.items())


def approved_request(full: Path, live: Path) -> dict:
    """The open full-quality request of the live version (the last one), or no_request."""
    project = find_project(full)
    requests = [r for r in (open_requests(project) if project else [])
                if Path(r.get("file") or "").name == live.name]
    if not requests:
        raise BorradorError("no_request", f"no hay un pedido abierto de {live.name} en .frameback/drafts.json "
                                          "(el creador tiene que aprobarla en Frameback)")
    return requests[-1]


def check_options(full: Path, live: Path, manifest: dict, applied: dict | None) -> dict | None:
    """What the render's sidecar must declare in `options`: what the renderer affirms, never filled from the request."""
    ids = [o["id"] for o in manifest.get("options") or []]
    if not ids:
        if applied is not None:
            raise BorradorError("invalid_options", f"{live.name} no tiene opciones: quita --aplicado")
        return None
    if applied is None:
        raise BorradorError("invalid_options", "di con --aplicado qué aplicaste al renderizar, todas las opciones: "
                                               + " ".join(f"{i}=true|false" for i in ids))
    missing, extra = [i for i in ids if i not in applied], [i for i in applied if i not in ids]
    if missing or extra:
        raise BorradorError("invalid_options", "; ".join(
            f"{what} en --aplicado: {', '.join(names)}" for what, names in (("faltan", missing), ("sobran", extra))
            if names))
    approved = approved_request(full, live).get("options") or {}
    if set(approved) != set(ids):
        raise BorradorError("montage_differs", f"las opciones de {live.name} cambiaron desde que se aprobó: "
                                               "hay que aprobarla de nuevo")
    wrong = {i: v for i, v in approved.items() if applied[i] != v}
    if wrong:
        raise BorradorError("options_differ", "lo aplicado no es lo aprobado; se aprobó "
                            + ", ".join(f"{i}={'true' if v else 'false'}" for i, v in wrong.items()))
    return {i: applied[i] for i in ids}


TOL = 1e-6   # Frameback compara los valores de las pistas con esta tolerancia


def close(a, b) -> bool:
    return abs(float(a) - float(b)) <= TOL


def same_track(a: dict, b: dict) -> str | None:
    """What differs between two declared tracks (id, path, clips, gain), or None. `volume` is checked apart."""
    if a.get("path") != b.get("path"):
        return f"path {a.get('path')} contra {b.get('path')}"
    ca, cb = a.get("clips") or [], b.get("clips") or []
    if len(ca) != len(cb) or any(not all(close(x[k], y[k]) for k in ("start", "end", "srcStart")) for x, y in zip(ca, cb)):
        return "clips distintos"
    ga, gb = a.get("gain") or [], b.get("gain") or []
    if len(ga) != len(gb) or any(not (close(x[0], y[0]) and close(x[1], y[1])) for x, y in zip(ga, gb)):
        return "gain distinto"
    return None


def mix_declared(mezcla: Path) -> dict:
    side = mezcla.with_suffix(".pistas.json")
    if not mezcla.is_file():
        raise BorradorError("invalid_audio", f"no existe la mezcla {mezcla}")
    if not side.is_file():
        raise BorradorError("invalid_audio", f"falta {side.name} junto a {mezcla.name} (lo escribe `ronda.py mezclar`)")
    decl = read_json(side)
    if not isinstance(decl.get("tracks"), list):
        raise BorradorError("invalid_audio", f"{side.name} no declara pistas")
    if not decl.get("final"):
        raise BorradorError("invalid_audio", f"{mezcla.name} no es una mezcla --final (el render en alta lleva loudnorm)")
    return decl


def compare_mix(decl: dict, expected: dict, what: str) -> None:
    """Value by value (id, path, clips, gain, master) of the mix against what the live version declares."""
    if not close(decl.get("master", 0), expected.get("master", 0)):
        raise BorradorError("audio_differs", f"master {decl.get('master', 0)} contra {expected.get('master', 0)} de {what}")
    mine, theirs = {t["id"]: t for t in decl["tracks"]}, {t["id"]: t for t in expected["tracks"]}
    if set(mine) != set(theirs):
        raise BorradorError("audio_differs", f"las pistas sumadas son {', '.join(sorted(mine)) or 'ninguna'} y {what} "
                                             f"declara {', '.join(sorted(theirs)) or 'ninguna'}")
    for i, t in mine.items():
        d = same_track(t, theirs[i])
        if d:
            raise BorradorError("audio_differs", f"pista {i}: {d} ({what})")


def check_audio(full: Path, live: Path, manifest: dict, mezcla: Path | None, applied: dict | None) -> dict | None:
    """The `audioTracks` the render's sidecar declares, or None. A live version with tracks (manifest `audio` is a list)
    needs the final mix: its tracks, summed according to the approved options, with `master` and the approved
    per-track `volumes`. The fallback (single audio + `pistas.json` in the .round folder) is compared with what it baked
    in, and nothing is declared (Frameback compares no audio there)."""
    fallback = live / "pistas.json"
    tracks_in_manifest = isinstance(manifest.get("audio"), list)
    if not tracks_in_manifest and not fallback.is_file():
        if mezcla is not None:
            raise BorradorError("invalid_audio", f"{live.name} no tiene pistas de audio: quita --mezcla")
        return None
    if mezcla is None:
        raise BorradorError("invalid_audio", f"{live.name} tiene pistas de audio: pasa con --mezcla la mezcla final "
                                             "(`ronda.py mezclar escena.json -o mezcla.wav --final`)")
    decl = mix_declared(mezcla)
    if not tracks_in_manifest:
        baked = read_json(fallback)
        compare_mix(decl, baked, f"la caída de {live.name}")
        bt = {t["id"]: t for t in baked["tracks"]}
        for t in decl["tracks"]:
            if t.get("volume", 0) != bt[t["id"]].get("volume", 0):
                raise BorradorError("volumes_differ", f"pista {t['id']}: volumen {t.get('volume', 0)} contra "
                                                      f"{bt[t['id']].get('volume', 0)} que horneó la caída")
        return None
    off = {g for o in manifest.get("options") or [] for g in o["groups"] if applied and not applied.get(o["id"], True)}
    summed = [t for t in manifest["audio"] if t.get("group") not in off]
    volumes = approved_request(full, live).get("volumes") or {}
    expected = {"master": manifest.get("master", 0), "tracks": summed}
    compare_mix(decl, expected, live.name)
    mine = {t["id"]: t for t in decl["tracks"]}
    out = []
    for t in summed:
        approved = volumes.get(t["id"], 0)
        if not close(mine[t["id"]].get("volume", 0), approved):
            raise BorradorError("volumes_differ", f"pista {t['id']}: la mezcla lleva {mine[t['id']].get('volume', 0)} dB y "
                                                  f"el creador aprobó {approved} dB")
        out.append({"id": t["id"], "path": t["path"], "clips": t["clips"], "gain": t.get("gain") or [],
                    **({"volume": approved} if approved else {})})
    return {"master": manifest.get("master", 0), "tracks": out}


def seal_live(full: Path, live: Path, applied: dict | None = None, mezcla: Path | None = None) -> Path:
    """`full` as the full-quality render of the live version `live` (PROTOCOL §9.9.3). A live version is a draft by
    nature. Frameback computes the montage from the manifest: no hash here. Writes only `full`'s sidecar."""
    full, live = full.resolve(), live.resolve()
    try:
        full_side = read_json(sidecar_path(full)) if sidecar_path(full).is_file() else load_sidecar(full)
        check_names(full, live)
        manifest = read_json(live / "manifest.json")
        duration, (width, height) = float(manifest["duration"]), manifest["size"]
        fd = probe_duration(full)
        if fd is None:
            raise BorradorError("cannot_check", "ffprobe no pudo medir la duración")
        if abs(duration - fd) > DURATION_TOLERANCE:
            raise BorradorError("duration_differs", f"{fd:.3f}s contra {duration:.3f}s de la versión en vivo "
                                                    "(tolerancia 0,1 s)")
        fs = deliver.probe_size(full)
        if not fs:
            raise BorradorError("cannot_check", "ffprobe no pudo medir el tamaño")
        if fs[0] * fs[1] <= width * height:
            raise BorradorError("not_higher", f"{fs[0]}x{fs[1]} no tiene más píxeles que {width}x{height}")
        if sidecar_path(live).is_file():
            live_side = read_json(sidecar_path(live))
            approved = cut_list(live_side)
            if approved:
                differs = cuts_differ(approved, cut_list(full_side))
                if differs:
                    raise BorradorError("montage_differs", f"los cortes no son los de {live.name} ({differs})")
                track = live_side["tracks"][primary_track(live_side)[0]]
                full_side["tracks"][primary_track(full_side)[0]] = track
        options = check_options(full, live, manifest, applied)
        audio_tracks = check_audio(full, live, manifest, mezcla, applied)
        full_side.pop("quality", None)
        full_side.pop("options", None)
        full_side.pop("audioTracks", None)
        if audio_tracks is not None:
            full_side["audioTracks"] = audio_tracks
        if options is not None:
            full_side["options"] = options
        full_side["renderOf"] = live.name
        return write_sidecar(full, full_side)
    except (KeyError, TypeError, ValueError, AttributeError, IndexError, OSError) as e:
        raise BorradorError("invalid_data", f"faltan datos o tienen otra forma en el manifiesto, un sidecar o "
                                            f"drafts.json ({type(e).__name__}: {e})")


def parse_applied(pairs: list[str] | None) -> dict | None:
    try:
        return ronda.parse_applied(pairs)
    except ronda.EscenaError as e:
        raise BorradorError("invalid_options", str(e))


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
    try:
        reqs = (read_json(p).get("requests") or {}).values()
        return [r for r in reqs if r.get("state") in ("requested", "ready")]
    except AttributeError:
        raise BorradorError("invalid_json", f"{p.name} no tiene la forma esperada")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    m = sub.add_parser("marcar", help="marcar como borrador un render ya hecho")
    m.add_argument("video", type=Path)
    s = sub.add_parser("sellar", help="preparar el sidecar del render en alta de un borrador o versión en vivo")
    s.add_argument("video", type=Path)
    s.add_argument("--de", type=Path, required=True, metavar="BORRADOR",
                   help="el borrador (MP4) o la versión en vivo (…_vNN.round) aprobada")
    s.add_argument("--aplicado", nargs="+", action="extend", metavar="OPCION=true|false",
                   help="versión en vivo con opciones: lo que aplicaste al renderizar (todas)")
    s.add_argument("--mezcla", type=Path, metavar="WAV",
                   help="versión en vivo con pistas de audio: la mezcla final (`ronda.py mezclar --final`), con su "
                        ".pistas.json al lado")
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
            applied = parse_applied(a.aplicado)
            if deliver.is_round(a.de):
                seal_live(a.video, a.de, applied, a.mezcla)
            elif a.de.suffix == deliver.ROUND_EXT:
                raise BorradorError("cannot_check", f"{a.de.name} no es una versión en vivo (carpeta con manifest.json)")
            elif applied is not None or a.mezcla is not None:
                raise BorradorError("invalid_options", "--aplicado y --mezcla solo valen con una versión en vivo (.round)")
            else:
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
                if isinstance(r.get("options"), dict):
                    extra += f" · aprobado: {yes_no(r['options'])}"
                print(f"{r.get('piece')}: {r.get('file')} · {r.get('state')}{extra}")
    except BorradorError as e:
        print(f"error {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
