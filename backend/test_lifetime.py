"""Force-kill a scratch Rienda and check that everything it started dies with it: run `python backend/test_lifetime.py`.
The scratch process (this file with `driver`) runs lifetime.bind() and starts stand-ins through the real code paths (shell.py's background command, services.start_model, services.embed_up, services.searxng_up) on a temp RIENDA_ETC / LLAMA_DIR and a stub docker.
Never touches the real etc, a model, Docker or SearXNG."""
import asyncio, os, subprocess, sys, tempfile, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
PY = sys.executable
STANDIN = "import os, sys, time; open(sys.argv[2], 'w').write(str(os.getpid())); time.sleep(600)"
SERVE = "import http.server, os, sys; open(sys.argv[2], 'w').write(str(os.getpid())); http.server.HTTPServer(('127.0.0.1', int(sys.argv[3])), type('H', (http.server.BaseHTTPRequestHandler,), {'do_GET': lambda s: (s.send_response(200), s.end_headers())})).serve_forever()"  # the embedder stand-in: answers GET /health with 200


def alive(pid):
    return str(pid) in subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/FO", "CSV", "/NH"], capture_output=True, text=True).stdout


def driver(tmp):
    sys.path.insert(0, str(HERE))
    import config as C, lifetime, services
    from tools import guard, shell
    lifetime.bind()
    C.TMP = tmp / "Rienda"  # the command's workspace is a no-project chat folder: here, not in the real %TEMP%
    services.llama_pids = lambda: set()  # the real machine's model servers are not this test's business
    C.EMBED_CMD, C.EMBED_URL = [PY, "-c", SERVE, "embed", str(tmp / "embed.pid"), "19945"], "http://127.0.0.1:19945"
    services.embed_up()
    services.start_model(str(services.MODEL_SCRIPTS()[0]))
    services.searxng_up()
    async def once(*a): return "once"
    guard.approve = once
    C.RUN.set({"web": False, "checkpointed": set(), "chat": "t"})
    shell.SERVER_WARMUP = 1
    C.chat_dir("1").mkdir(parents=True)
    C.WORKDIR.set(C.chat_dir("1"))
    asyncio.run(shell.run_command(f'& "{PY}" -c "{STANDIN}" dev "{tmp / "dev.pid"}"'.replace("\\", "/"), None, None, True))
    print("ready", os.getpid(), flush=True)  # the real interpreter: the venv python.exe is a launcher in front of it
    time.sleep(600)


def main():
    tmp = Path(tempfile.mkdtemp())
    (tmp / "llama").mkdir(), (tmp / "etc").mkdir(), (tmp / "bin").mkdir(), (tmp / "strata" / "modelos" / "fake").mkdir(parents=True)
    (tmp / "strata" / "modelos" / "fake" / "start.sh").write_text(f'exec "{Path(PY).as_posix()}" -c "{STANDIN}" model "{(tmp / "model.pid").as_posix()}"' + chr(10))
    (tmp / "bin" / "docker.bat").write_text(f'@echo off\necho %* >> "{tmp / "docker.log"}"\nif "%2"=="stop" (echo stub stop refused 1>&2& exit /b 1)\n')  # the stub: every call is recorded, none reaches Docker; its stop fails, so the waiter must log it
    env = os.environ | {"RIENDA_ETC": str(tmp / "etc"), "LLAMA_DIR": str(tmp / "llama"), "STRATA_DIR": str(tmp / "strata"), "LLM_URL": "http://127.0.0.1:19944/v1", "PATH": str(tmp / "bin") + os.pathsep + os.environ["PATH"]}
    p = subprocess.Popen([PY, __file__, "driver", str(tmp)], env=env, stdout=subprocess.PIPE, text=True)
    try:
        check(p, tmp)
    finally:
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(p.pid)], capture_output=True)  # a failed run leaves nothing behind


def check(p, tmp):
    word, pid = p.stdout.readline().split()
    assert word == "ready", "the scratch Rienda did not come up"
    pids = {n: int((tmp / f"{n}.pid").read_text()) for n in ("embed", "model", "dev")}
    assert all(alive(x) for x in pids.values()), pids
    assert (tmp / "etc" / "searxng.started").exists() and "stop" not in (tmp / "docker.log").read_text()
    subprocess.run(["taskkill", "/F", "/PID", pid], capture_output=True)  # no /T: only the process itself dies, its children must follow through the job
    log, agent_log = tmp / "docker.log", tmp / "etc" / "agent.log"
    failed = lambda: agent_log.exists() and "SearXNG not stopped" in agent_log.read_text()
    for _ in range(50):  # the job kills at once; the waiter then runs the stub
        if not any(alive(x) for x in pids.values()) and "compose stop searxng" in log.read_text() and failed():
            break
        time.sleep(0.2)
    left = {n: x for n, x in pids.items() if alive(x)}
    assert not left, f"survived the kill: {left}"
    assert "compose stop searxng" in log.read_text(), "the waiter did not stop SearXNG"
    assert failed(), "the waiter's failed stop is not in agent.log"
    print("ok: embedder, model and dev-server stand-ins died with the scratch Rienda; the waiter ran its SearXNG stop and logged its failure")


if __name__ == "__main__":
    driver(Path(sys.argv[2])) if sys.argv[1:2] == ["driver"] else main()
