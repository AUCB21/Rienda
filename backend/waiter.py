"""Started by lifetime.bind() before Rienda joins its job, so it and what it starts outlive Rienda. Each line on stdin starts Docker Desktop, which is the user's and must not die with Rienda;
stdin closing means Rienda ended (any route): then it stops the SearXNG container if Rienda started it.
usage: waiter.py <home> <started flag> <secret file> <agent.log>  (no config import: the paths come from lifetime.bind)"""
import contextlib, json, os, shutil, subprocess, sys
from pathlib import Path

home, flag, secret, log = sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3]), Path(sys.argv[4])
docker = shutil.which("docker")
for _ in sys.stdin:
    r = docker and subprocess.run([docker, "desktop", "start", "--timeout", "180"], stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8", errors="replace", creationflags=subprocess.CREATE_NO_WINDOW)
    with contextlib.suppress(OSError):  # Rienda ended meanwhile: go on to stop the container
        print(json.dumps([r.returncode, (r.stdout + r.stderr).strip()] if r else [1, "docker not found on PATH: install Docker Desktop"]), flush=True)
try:
    flag.unlink()
except FileNotFoundError:
    sys.exit(0)

r = docker and subprocess.run([docker, "compose", "stop", "searxng"], cwd=home, env=os.environ | {"SEARXNG_SECRET": secret.read_text().strip()}, capture_output=True, text=True, creationflags=subprocess.CREATE_NO_WINDOW)
if not r or r.returncode:  # nobody is watching: leave the reason in the log
    with log.open("a") as f:
        f.write(f"waiter: SearXNG not stopped: {'docker not found' if not r else r.stderr.strip()}\n")
    sys.exit(1)
