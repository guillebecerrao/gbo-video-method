#!/usr/bin/env python3
"""Run one heavy command at a time on this machine (stdlib, macOS/Linux).

    python3 <skill>/scripts/render_lock.py [--cola largo|corto] [--label yt_v03] [--log render.log] -- <command> [args...]

Several agents can prepare pieces in parallel, but two long renders at once choke the machine. Every heavy render goes
through this wrapper: it waits for its queue's lock, runs the command and returns its exit code. There are two queues,
`largo` (the long video) and `corto` (reels and shorts, the default), so a reel does not wait behind a long render.
Inside a queue it is one at a time; between queues they run in parallel and may compete for CPU (measure on a real render).
The locks are per user, shared by all projects: ~/.cache/gbo-video/render.lock (`corto`) and render-largo.lock (`largo`).
GBO_RENDER_LOCK overrides the `corto` path; `largo` adds `-largo` to its name. The system frees a lock if the process dies.
--log sends the command's output to a file, so it never lands in an agent's context; on failure the last lines are printed.
"""
import argparse
import fcntl
import os
import signal
import subprocess
import sys
import time
from pathlib import Path


def main() -> int:
    argv = sys.argv[1:]
    if "--" not in argv:
        if "-h" not in argv and "--help" not in argv:
            print("render_lock: missing `-- <command>`", file=sys.stderr)
            return 2
        split = len(argv)
    else:
        split = argv.index("--")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--cola", choices=("largo", "corto"), default="corto", help="queue: largo or corto (default)")
    ap.add_argument("--label", default="render", help="name shown to whoever is waiting")
    ap.add_argument("--log", type=Path, help="write the command's output here instead of printing it")
    a = ap.parse_args(argv[:split])
    cmd = argv[split + 1:]
    if not cmd:
        print("render_lock: empty command", file=sys.stderr)
        return 2
    path = Path(os.environ.get("GBO_RENDER_LOCK", Path.home() / ".cache/gbo-video/render.lock"))
    if a.cola == "largo":
        path = path.with_name(f"{path.stem}-largo{path.suffix}")
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a+") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            lock.seek(0)
            print(f"waiting for: {lock.read().strip() or 'another render'}", flush=True)
            fcntl.flock(lock, fcntl.LOCK_EX)
        lock.seek(0)
        lock.truncate()
        lock.write(f"{a.label} (pid {os.getpid()}, since {time.strftime('%H:%M:%S')})\n")
        lock.flush()
        t0 = time.time()
        out = None
        if a.log:
            a.log.parent.mkdir(parents=True, exist_ok=True)
            out = open(a.log, "wb")
        try:
            child = subprocess.Popen(cmd, stdout=out, stderr=subprocess.STDOUT if out else None)
        except OSError as e:
            print(f"render_lock: {e}", file=sys.stderr)
            return 127
        for s in (signal.SIGTERM, signal.SIGINT):
            signal.signal(s, lambda n, _f: child.send_signal(n))
        code = child.wait()
        if out:
            out.close()
            if code:
                print("\n".join(a.log.read_text(errors="replace").splitlines()[-15:]))
        print(f"{a.label}: exit {code} in {time.time() - t0:.0f} s" + (f" · log {a.log}" if a.log else ""), flush=True)
        return code if code >= 0 else 128 - code


if __name__ == "__main__":
    sys.exit(main())
