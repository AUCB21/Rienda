"""Started by lifetime.bind() before Rienda joins its job, so it outlives Rienda: waits for Rienda's PID to end (any route), then stops the SearXNG container if Rienda started it.
usage: waiter.py <rienda pid> <etc> <home>"""
import ctypes, os, sys
from pathlib import Path

pid, etc, home = int(sys.argv[1]), Path(sys.argv[2]), sys.argv[3]
k = ctypes.WinDLL("kernel32")
k.OpenProcess.restype = ctypes.c_void_p
k.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
k.CloseHandle.argtypes = [ctypes.c_void_p]
h = k.OpenProcess(0x00100000, False, pid)  # SYNCHRONIZE
assert h, f"can't open pid {pid}"
try:
    k.WaitForSingleObject(h, 0xFFFFFFFF)
finally:
    k.CloseHandle(h)
try:
    (etc / "searxng.started").unlink()
except FileNotFoundError:
    sys.exit(0)
import shutil, subprocess

if docker := shutil.which("docker"):
    subprocess.run([docker, "compose", "stop", "searxng"], cwd=home, env=os.environ | {"SEARXNG_SECRET": (etc / "searxng_secret").read_text().strip()}, capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)
