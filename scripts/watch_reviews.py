#!/usr/bin/env python3
"""Listen to every current Frameback review of a project from a single Monitor (stdlib; needs `frameback` in PATH).

    python3 <skill>/scripts/watch_reviews.py -C <project> [--tail-existing] [--every 10]

Runs one `frameback watch --json --actor human,system --cursor gbo-video` per review under entregas/<piece>/review/ and
entregas/<piece>/publicacion/<artifact>/review/, picks up reviews opened later and drops the archived ones. Each event is
one JSON line: {"piece", "artifact", "dir", "event"}. The cursor is saved by Frameback, so stopping and starting this
again delivers what arrived in between, including «Procesar» (review.submitted).

At start it also prints {"event": {"type": "review.unattended"}} for every review already in `submitted`.
--tail-existing: reviews that exist now and have no cursor start at the end of their log (adopting a project with
history); list their open comments afterwards with `frameback list <dir> --json --needs-work`.
Only one copy per project: two would share the cursor. It writes nothing except Frameback's own cursors.
"""
import argparse
import fcntl
import hashlib
import json
import os
import shutil
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

CURSOR = "gbo-video"
out_lock = threading.Lock()


def emit(project: Path, d: Path, event: object) -> None:
    rel = d.relative_to(project)
    artifact = rel.parts[3] if rel.parts[2] == "publicacion" else None
    line = {"piece": rel.parts[1], "artifact": artifact, "dir": str(rel), "event": event}
    with out_lock:
        print(json.dumps(line, ensure_ascii=False), flush=True)


def reviews(project: Path) -> list:
    base = project / "entregas"
    found = [*base.glob("*/review/*/review.json"), *base.glob("*/publicacion/*/review/*/review.json")]
    return sorted(p.parent for p in found if p.relative_to(base).parts[0] != "anteriores")


def pump(project: Path, d: Path, proc: subprocess.Popen) -> None:
    for line in proc.stdout:
        line = line.strip()
        if not line:
            continue
        try:
            emit(project, d, json.loads(line))
        except ValueError:
            print(f"{d.name}: {line}", file=sys.stderr, flush=True)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("-C", "--project", type=Path, default=Path("."))
    ap.add_argument("--every", type=float, default=10, help="seconds between looks for new or archived reviews")
    ap.add_argument("--tail-existing", action="store_true")
    a = ap.parse_args()
    project = a.project.resolve()
    if not (project / "entregas").is_dir():
        print(f"watch_reviews: {project} has no entregas/", file=sys.stderr)
        return 2
    if not shutil.which("frameback"):
        print("watch_reviews: `frameback` is not in PATH", file=sys.stderr)
        return 2
    locks = Path.home() / ".cache/gbo-video"
    locks.mkdir(parents=True, exist_ok=True)
    lock = open(locks / f"watch-{hashlib.sha1(str(project).encode()).hexdigest()[:12]}.lock", "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        print("watch_reviews: already running for this project", file=sys.stderr)
        return 3

    running = {}   # review dir -> (process, start time)
    retry = {}     # review dir -> (not before, delay)

    def stop(*_):
        for proc, _t in running.values():
            proc.terminate()
        os._exit(0)
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)

    first = True
    while True:
        now = time.time()
        current = reviews(project)
        for d in [d for d in running if d not in current]:
            running.pop(d)[0].terminate()
        for d in current:
            if d in running:
                proc, t0 = running[d]
                if proc.poll() is None:
                    continue
                del running[d]
                delay = 5 if now - t0 > 60 else min(retry.get(d, (0, 2.5))[1] * 2, 300)
                retry[d] = (now + delay, delay)
                print(f"{d.name}: watch ended (exit {proc.returncode}), retry in {delay:.0f} s", file=sys.stderr, flush=True)
            if retry.get(d, (0, 0))[0] > now:
                continue
            cmd = ["frameback", "watch", str(d), "--json", "--actor", "human,system", "--cursor", CURSOR]
            if first and a.tail_existing and not (d / ".cursors" / f"{CURSOR}.json").exists():
                cmd.append("--tail")
            proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, text=True, encoding="utf-8")
            running[d] = (proc, now)
            threading.Thread(target=pump, args=(project, d, proc), daemon=True).start()
            if first:
                try:
                    state = json.loads((d / "review.json").read_text(encoding="utf-8")).get("state")
                except (OSError, ValueError):
                    state = None
                if state == "submitted":
                    emit(project, d, {"type": "review.unattended", "state": state})
        first = False
        time.sleep(a.every)


if __name__ == "__main__":
    sys.exit(main())
