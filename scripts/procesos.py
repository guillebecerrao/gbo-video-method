"""Procesos hijos que no quedan huérfanos al interrumpir un script (Ctrl-C, SIGTERM, SIGHUP).

Cada hijo corre en su propio grupo de procesos (`start_new_session`), así que al interrumpir se mata el grupo entero:
el hijo y sus nietos (ffmpeg, `npx remotion` → node → chrome). Lo usan ronda.py, reel_render.py, gbo_render.py y
mix_audio.py:

    from procesos import run_group, ejecutar_main
    sys.exit(ejecutar_main(main))
"""
from __future__ import annotations

import os
import signal
import subprocess
import sys
import time


class Interrumpido(BaseException):
    """Señal de terminación (SIGTERM/SIGHUP) convertida en excepción para que corra la limpieza normal."""

    def __init__(self, signum: int = signal.SIGTERM):
        super().__init__(signum)
        self.signum = signum


_VIVOS: set[int] = set()   # pgids de los hijos en curso (cada hijo lidera su grupo)


def _matar_grupo(pgid: int, espera: float = 3.0) -> None:
    """SIGTERM al grupo entero, espera breve, luego SIGKILL a lo que siga vivo."""
    try:
        os.killpg(pgid, signal.SIGTERM)
    except (ProcessLookupError, PermissionError):
        pass
    fin = time.time() + espera
    while time.time() < fin:
        try:
            os.killpg(pgid, 0)
        except (ProcessLookupError, PermissionError):
            return
        time.sleep(0.05)
    try:
        os.killpg(pgid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        pass


def matar_hijos() -> None:
    for pgid in list(_VIVOS):
        _matar_grupo(pgid)
        _VIVOS.discard(pgid)


def run_group(cmd, input=None, capture_output=False, text=False, check=False, **kw):
    """subprocess.run, pero el hijo lidera su propio grupo de procesos: ante cualquier excepción (Ctrl-C, SIGTERM, SIGHUP)
    se mata el grupo entero (hijo y nietos, p. ej. npx → node → chrome/ffmpeg) y se vuelve a levantar."""
    if capture_output:
        kw["stdout"] = kw["stderr"] = subprocess.PIPE
    p = subprocess.Popen(cmd, text=text, stdin=subprocess.PIPE if input is not None else kw.pop("stdin", None),
                         start_new_session=True, **kw)
    _VIVOS.add(p.pid)
    try:
        out, err = p.communicate(input)
    except BaseException:
        _matar_grupo(p.pid)
        p.wait()
        raise
    finally:
        _VIVOS.discard(p.pid)
    if check and p.returncode:
        raise subprocess.CalledProcessError(p.returncode, cmd, out, err)
    return subprocess.CompletedProcess(cmd, p.returncode, out, err)


def ejecutar_main(fn) -> int:
    """Corre `fn()` con SIGTERM/SIGHUP convertidas en excepción; al interrumpir detiene los hijos y devuelve 130 (Ctrl-C)
    o 128 + señal. Si `fn` devuelve None, el código es 0; un `sys.exit` dentro de `fn` se respeta tal cual."""
    def _senal(signum, _frame):
        raise Interrumpido(signum)
    signal.signal(signal.SIGTERM, _senal)
    signal.signal(signal.SIGHUP, _senal)
    try:
        r = fn()
        return 0 if r is None else r
    except (KeyboardInterrupt, Interrumpido) as e:
        matar_hijos()
        print("interrumpido: procesos hijos detenidos", file=sys.stderr)
        return 130 if isinstance(e, KeyboardInterrupt) else 128 + e.signum
    finally:
        matar_hijos()
