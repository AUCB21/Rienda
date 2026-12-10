"""External processes: the local SearXNG container, the llama-server model and the embedding server."""

import csv, json, os, re, secrets, shutil, socket, subprocess, threading, time
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen
import config as C
import llm

EMBEDDER = None  # the embedding llama-server (C.EMBED_CMD), started on first embed(); stop_model kills it too, embed() restarts it


def embed_up():  # waits until it answers; an exit (bad model path, port taken) fails loud
    global EMBEDDER
    C.ETC.mkdir(exist_ok=True)
    with (C.ETC / "embed.log").open("wb") as f:
        EMBEDDER = subprocess.Popen(
            C.EMBED_CMD,
            env={**os.environ, "CUDA_VISIBLE_DEVICES": "-1"},  # the CUDA build would still grab ~300 MB VRAM for its context
            stdout=f,
            stderr=subprocess.STDOUT,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
    for _ in range(120):
        assert EMBEDDER.poll() is None, f"embedding server exited: see {C.ETC / 'embed.log'}"
        try:
            return urlopen(C.EMBED_URL + "/health", timeout=2)
        except OSError:  # refused while it binds, 503 while it loads
            time.sleep(0.5)
    raise AssertionError("embedding server not ready after 60 s")


PREFIX = {"search_query": "task: search result | query: ", "search_document": "title: none | text: "}  # EmbeddingGemma's prompts


def embed(texts, kind):  # kind: "search_query" (what recall looks for) or "search_document" (stored turns)
    body = json.dumps({"input": [PREFIX[kind] + t[: C.EMBED_CHARS] for t in texts]}).encode()
    post = lambda: urlopen(Request(C.EMBED_URL + "/v1/embeddings", body, {"Content-Type": "application/json"}), timeout=300)
    try:
        r = post()
    except HTTPError:
        raise
    except OSError:  # not running (first use, or killed by stop_model): start it, once
        embed_up()
        r = post()
    return [d["embedding"] for d in json.load(r)["data"]]

MODEL_SCRIPTS = lambda: sorted(
    C.LLAMA.glob("*.sh")
)  # model launchers listed in the UI (re-scanned on each refresh)
PROC = None  # the Popen of that script: stop_model kills its tree
CURRENT = None  # script started from the UI, if any (tells which row is loading: /props answers 503 then)


def searx_secret():  # SearXNG's secret_key, made once per install: the tracked settings.yml only holds a placeholder
    f = C.ETC / "searxng_secret"
    if not f.exists():
        f.parent.mkdir(exist_ok=True)
        f.write_text(secrets.token_hex(32))
    return f.read_text().strip()


def docker(*args):  # only the user's start/stop buttons call it: a failure raises and reaches the UI as a 400 with its output
    exe = shutil.which("docker")  # the full path: a PATH-first stub (.bat) wins, as it does for lifetime's waiter
    assert exe, "docker not found on PATH: install Docker Desktop"
    r = subprocess.run([exe, *args], cwd=C.HOME, env=os.environ | {"SEARXNG_SECRET": searx_secret()}, capture_output=True, text=True)  # compose passes it to the container
    assert r.returncode == 0, (r.stdout + r.stderr).strip() or f"docker {args[0]} exit code {r.returncode}"
    return (r.stdout + r.stderr).strip()


def searxng_up():  # idempotent: starts Docker Desktop if it's closed (waits for its engine), then the container
    out = "\n".join(filter(None, (docker("desktop", "start", "--timeout", "180"), docker("compose", "up", "-d", "searxng"))))
    C.SEARX_FLAG.write_text("1")  # Rienda started it: its waiter stops the container when Rienda ends
    return out


def searxng_stop():
    return docker("compose", "stop", "searxng")


def searxng_health():
    if not listening(C.SEARX):
        return "down"
    try:
        return "up" if urlopen(C.SEARX + "/healthz", timeout=2).status == 200 else "down"
    except OSError:
        return "down"


def listening(url):  # Windows takes ~2 s to fail a connect to a closed local port, so the /health GET would wait its whole timeout: a short connect first
    u = urlsplit(url)
    try:
        socket.create_connection((u.hostname, u.port), timeout=0.3).close()
        return True
    except OSError:
        return False


def health():  # Local: state of whatever llama-server listens on C.LLM_URL. LAN: GET {LAN_URL}/models. Remote: no network, ready when the model's provider key is set
    c = C.cfg()
    mode = c["mode"]
    if mode == "remote":
        try:
            m = next((m for m in c["models"] if m["id"] == c["model"]), None)
            assert m, "no model selected"
            llm.endpoint(m["provider"])  # not active(): that asks the provider for the context window
        except AssertionError:  # no model, no key, a format not built yet
            return "not set up"
        return "ready"
    try:
        if mode == "lan":
            if not C.ENV.get("LAN_URL"):
                return "not set up"
            urlopen(llm.models_request(C.ENV["LAN_URL"], C.ENV.get("LAN_API_KEY")), timeout=2)
        else:
            if not listening(C.LLM_URL):
                return "stopped"
            urlopen(C.LLM_URL.removesuffix("/v1") + "/health", timeout=2)
            STARTING[0] = 0.0
        return "ready"
    except HTTPError as e:
        return "loading" if e.code == 503 else f"error {e.code}"
    except OSError:  # URLError, and a raw ConnectionResetError/TimeoutError when the server resets mid-request (restarting, overloaded)
        return "stopped"


START_TIMEOUT = 180  # s: a start that never answers stops blocking the next one after this
STARTING = [0.0]  # monotonic time of the last start_model, 0 once the server answered or stop_model ran


def llama_pids():  # every llama-server.exe (the embedder included) and strata.exe
    out = "".join(subprocess.run(["tasklist", "/FI", f"IMAGENAME eq {n}.exe", "/FO", "CSV", "/NH"], capture_output=True, text=True, check=True, timeout=10, creationflags=subprocess.CREATE_NO_WINDOW).stdout for n in ("llama-server", "strata"))
    return {int(row[1]) for row in csv.reader(out.splitlines()) if len(row) > 1}  # "INFO: No tasks" has one column


def model_pids():  # the chat model's servers: llama-server minus the embedder (Windows lets two bind the same port, so a double click makes copies)
    return llama_pids() - ({EMBEDDER.pid} if EMBEDDER else set())


def start_model(script):
    assert script in map(str, MODEL_SCRIPTS()), f"unknown script: {script!r}"
    assert health() == "stopped", "a model server is already running: stop it first"
    assert not (STARTING[0] and time.monotonic() - STARTING[0] < START_TIMEOUT), "a model is still starting: wait for it, or stop it first"
    assert not model_pids(), "a model server process is already running: stop it first"
    global CURRENT, PROC
    CURRENT = script  # cwd = script folder: some scripts use relative paths without cd "$(dirname "$0")"
    STARTING[0] = time.monotonic()
    # hidden; dies with Rienda (lifetime's job); output goes to C.LOG (shown in the UI's terminal panel)
    with C.LOG.open("wb") as f:
        PROC = subprocess.Popen(
            [C.BASH, script],
            cwd=Path(script).parent,
            stdout=f,
            stderr=subprocess.STDOUT,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )


def stop_model():  # ponytail: kills every llama-server (the embedder too: embed() restarts it in ~1 s on next use) and strata.exe, after the started script's whole tree (Strata's python front end is named python.exe, as Rienda is)
    global CURRENT
    CURRENT = None
    STARTING[0] = 0.0
    kills = [["/PID", str(PROC.pid)]] if PROC and PROC.poll() is None else []
    rs = [subprocess.run(["taskkill", "/F", "/T", *k], capture_output=True, text=True) for k in kills + [["/IM", "llama-server.exe"], ["/IM", "strata.exe"]]]
    return "\n".join((r.stdout + r.stderr).strip() for r in rs)


def script_for(
    model_path, scripts
):  # the script whose -m argument has the loaded model's file name (-hf scripts never match)
    name = Path(model_path).name
    return next(
        (
            s
            for s in scripts
            if name
            in [
                Path(p.strip("\"'")).name
                for p in re.findall(r"-m\s+(\S+)", Path(s).read_text("utf-8"))
            ]
        ),
        None,
    )


def unmatchable(script):  # an -hf launcher: script_for can't check it against the loaded model, so the one the UI started is taken as running
    return not re.search(r"-m\s", Path(script).read_text("utf-8"))  # ponytail: a model started by hand after it still shows its name; tie CURRENT to the pid if that bites


# GPU sampler. When VRAM is full the NVIDIA driver silently puts allocations in shared system memory. Measured, Q6 model: 64K context = 4,897 MB dedicated + 166 MB shared
# (normal pinned host buffers); 128K = 4,978 MB + 1,560 MB shared (~1.4 GB spilled: generation much slower)
SPILL_MB = 512
GPU = {"util": None, "vram_used": None, "vram_total": None, "model_vram": None, "model_ram": None, "spill": False, "error": "sampling…"}  # latest reading; status() copies it, never waits


def sample_gpu():  # -> a GPU-shaped dict; llama-server's counters are summed over the chat model and the CPU-only embedder
    run = lambda *cmd: subprocess.run(cmd, capture_output=True, text=True, check=True, timeout=10, creationflags=subprocess.CREATE_NO_WINDOW).stdout
    r = {k: None for k in GPU} | {"spill": False, "error": None}
    try:
        r["util"], r["vram_used"], r["vram_total"] = map(int, run("nvidia-smi", "--query-gpu=utilization.gpu,memory.used,memory.total", "--format=csv,noheader,nounits").split(","))
        pids = llama_pids()
        if pids:
            head, vals = list(csv.reader(l for l in run("typeperf", "-sc", "1", r"\GPU Process Memory(*)\Dedicated Usage", r"\GPU Process Memory(*)\Shared Usage").splitlines() if l.startswith('"')))[:2]
            mb = {"Dedicated": 0, "Shared": 0}
            for name, v in zip(head, vals):
                if (m := re.search(r"\(pid_(\d+)_[^)]*\)\\(Dedicated|Shared) Usage", name)) and int(m[1]) in pids:
                    mb[m[2]] += float(v) / 2**20
            r["model_vram"], r["model_ram"] = round(mb["Dedicated"]), round(mb["Shared"])
            r["spill"] = r["model_ram"] > SPILL_MB
    except (OSError, subprocess.SubprocessError, ValueError) as e:  # nvidia-smi missing, a counter query failing: shown in the UI, the sampler keeps going
        r["error"] = f"GPU sampler: {type(e).__name__}: {e}"
    return r


SEEN = [0.0]  # monotonic time of the last /api/status: the sampler only works while a page is looking


def gpu_loop():  # ponytail: a reopened page sees a reading up to 3 s stale before the first new sample
    while True:
        if time.monotonic() - SEEN[0] < 10:
            GPU.update(sample_gpu())
        time.sleep(3)
