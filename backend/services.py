"""External processes: the local SearXNG container, the llama-server model and the embedding server."""

import ctypes, json, os, re, secrets, shutil, socket, subprocess, threading, time
from ctypes import wintypes
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen
import config as C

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
    deadline = time.monotonic() + 60.0
    while time.monotonic() < deadline:
        assert EMBEDDER.poll() is None, f"embedding server exited: see {C.ETC / 'embed.log'}"
        if listening(C.EMBED_URL):
            try:
                with urlopen(C.EMBED_URL + "/health", timeout=2) as r:
                    return r
            except OSError:  # 503 while it loads
                pass
        time.sleep(0.05)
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
    with r:
        return [d["embedding"] for d in json.load(r)["data"]]


def _model_scripts():  # model launchers listed in the UI (re-scanned on each refresh)
    try:
        with os.scandir(C.LLAMA) as it:
            return sorted(Path(e.path) for e in it if e.name.lower().endswith(".sh"))
    except FileNotFoundError:
        return []


MODEL_SCRIPTS = _model_scripts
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
        with urlopen(C.SEARX + "/healthz", timeout=2) as r:
            return "up" if r.status == 200 else "down"
    except OSError:
        return "down"


_IPHLP = None
_V4_LOOPBACK = frozenset((0, 0x0100007F))  # 0.0.0.0 and 127.0.0.1 in network byte order
_V6_LOOPBACK = frozenset((b"\x00" * 16, b"\x00" * 15 + b"\x01", b"\x00" * 10 + b"\xff\xff\x7f\x00\x00\x01"))


class _MIB_TCPROW(ctypes.Structure):
    _fields_ = [("dwState", wintypes.DWORD), ("dwLocalAddr", wintypes.DWORD), ("dwLocalPort", wintypes.DWORD),
                ("dwRemoteAddr", wintypes.DWORD), ("dwRemotePort", wintypes.DWORD)]


class _MIB_TCP6ROW_OWNER_PID(ctypes.Structure):
    _fields_ = [("LocalAddr", ctypes.c_ubyte * 16), ("dwLocalScopeId", wintypes.DWORD), ("dwLocalPort", wintypes.DWORD),
                ("RemoteAddr", ctypes.c_ubyte * 16), ("dwRemoteScopeId", wintypes.DWORD), ("dwRemotePort", wintypes.DWORD),
                ("dwState", wintypes.DWORD), ("dwOwningPid", wintypes.DWORD)]


def _tcp_table(af, tc):  # fetch a Windows listener table via GetExtendedTcpTable; retries once if table grew between size and read
    global _IPHLP
    if _IPHLP is None:
        _IPHLP = ctypes.WinDLL("iphlpapi.dll")
    sz = wintypes.ULONG(0)
    _IPHLP.GetExtendedTcpTable(None, ctypes.byref(sz), False, af, tc, 0)
    for _ in range(2):
        if not sz.value:
            return None
        buf = ctypes.create_string_buffer(sz.value)
        rc = _IPHLP.GetExtendedTcpTable(buf, ctypes.byref(sz), False, af, tc, 0)
        if rc == 0:
            return buf
        if rc != 122:  # ERROR_INSUFFICIENT_BUFFER
            return None
    return None


def _local_listening(port):
    port_nbo = socket.htons(port)
    if (buf := _tcp_table(2, 0)) is not None:  # AF_INET, TCP_TABLE_BASIC_LISTENER
        n = wintypes.DWORD.from_buffer(buf, 0).value
        for r in (_MIB_TCPROW * n).from_buffer(buf, 4):
            if (r.dwLocalPort & 0xFFFF) == port_nbo and r.dwLocalAddr in _V4_LOOPBACK:
                return True
    if (buf6 := _tcp_table(23, 3)) is not None:  # AF_INET6, TCP_TABLE_OWNER_PID_LISTENER
        n6 = wintypes.DWORD.from_buffer(buf6, 0).value
        for r in (_MIB_TCP6ROW_OWNER_PID * n6).from_buffer(buf6, 4):
            if (r.dwLocalPort & 0xFFFF) == port_nbo and bytes(r.LocalAddr) in _V6_LOOPBACK:
                return True
    return False


def listening(url):  # Windows takes ~2 s to fail a connect to a closed local port: inspect the kernel TCP listener table directly for loopback
    u = urlsplit(url)
    port = u.port or (443 if u.scheme == "https" else 80)
    if u.hostname in ("127.0.0.1", "localhost", "::1"):
        return _local_listening(port)
    try:
        socket.create_connection((u.hostname, port), timeout=0.3).close()
        return True
    except OSError:
        return False


def health():  # Local: state of whatever llama-server listens on C.LLM_URL. LAN: GET {LAN_URL}/models. Remote: no network, ready when the model's provider key is set
    c = C._cfg_ro()
    mode = c["mode"]
    if mode == "remote":
        import llm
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
            import llm
            with urlopen(llm.models_request(C.ENV["LAN_URL"], C.ENV.get("LAN_API_KEY")), timeout=2):
                pass
        else:
            if not listening(C.LLM_URL):
                return "stopped"
            with urlopen(C.LLM_URL.removesuffix("/v1") + "/health", timeout=2):
                pass
            STARTING[0] = 0.0
        return "ready"
    except HTTPError as e:
        return "loading" if e.code == 503 else f"error {e.code}"
    except OSError:  # URLError, and a raw ConnectionResetError/TimeoutError when the server resets mid-request (restarting, overloaded)
        return "stopped"


START_TIMEOUT = 180  # s: a start that never answers stops blocking the next one after this
STARTING = [0.0]  # monotonic time of the last start_model, 0 once the server answered or stop_model ran

_K32 = None
_MODEL_EXES = frozenset(("llama-server.exe", "strata.exe"))


class _PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [
        ("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD),
        ("th32ProcessID", wintypes.DWORD), ("th32DefaultHeapID", ctypes.c_void_p),
        ("th32ModuleID", wintypes.DWORD), ("cntThreads", wintypes.DWORD),
        ("th32ParentProcessID", wintypes.DWORD), ("pcPriClassBase", wintypes.LONG),
        ("dwFlags", wintypes.DWORD), ("szExeFile", wintypes.WCHAR * 260),
    ]


def llama_pids():  # every llama-server.exe (the embedder included) and strata.exe via Win32 snapshot (no tasklist subprocesses)
    global _K32
    if _K32 is None:
        k = ctypes.WinDLL("kernel32", use_last_error=True)
        k.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
        k.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
        k.Process32FirstW.argtypes = [wintypes.HANDLE, ctypes.POINTER(_PROCESSENTRY32W)]
        k.Process32FirstW.restype = wintypes.BOOL
        k.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(_PROCESSENTRY32W)]
        k.Process32NextW.restype = wintypes.BOOL
        k.CloseHandle.argtypes = [wintypes.HANDLE]
        _K32 = k
    snap = _K32.CreateToolhelp32Snapshot(0x2, 0)  # TH32CS_SNAPPROCESS
    if snap == wintypes.HANDLE(-1).value:
        raise OSError(ctypes.get_last_error(), "CreateToolhelp32Snapshot failed")
    try:
        pe = _PROCESSENTRY32W()
        pe.dwSize = ctypes.sizeof(pe)
        pids = set()
        if _K32.Process32FirstW(snap, ctypes.byref(pe)):
            while True:
                if pe.szExeFile.lower() in _MODEL_EXES:
                    pids.add(pe.th32ProcessID)
                if not _K32.Process32NextW(snap, ctypes.byref(pe)):
                    break
        return pids
    finally:
        _K32.CloseHandle(snap)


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


_M_ARG_RE = re.compile(r"-m\s+(\S+)")
_M_FLAG_RE = re.compile(r"-m\s")
_SCRIPT_CACHE = {}  # str(path) -> (stat_sig, tuple[str] model names, bool has_m)


def _script_info(script):
    key, sig = str(script), C._stat_sig(script)
    hit = _SCRIPT_CACHE.get(key)
    if sig is not None and hit is not None and hit[0] == sig and time.time_ns() - sig[1] > C._RACY_NS:
        return hit[1], hit[2]
    text = Path(script).read_text("utf-8")
    names = tuple(Path(p.strip("\"'")).name for p in _M_ARG_RE.findall(text))
    has_m = bool(_M_FLAG_RE.search(text))
    if sig is not None:
        _SCRIPT_CACHE[key] = (sig, names, has_m)
    return names, has_m


def script_for(
    model_path, scripts
):  # the script whose -m argument has the loaded model's file name (-hf scripts never match)
    name = Path(model_path).name
    return next((s for s in scripts if name in _script_info(s)[0]), None)


def unmatchable(script):  # an -hf launcher: script_for can't check it against the loaded model, so the one the UI started is taken as running
    return not _script_info(script)[1]  # ponytail: a model started by hand after it still shows its name; tie CURRENT to the pid if that bites


# GPU sampler. When VRAM is full the NVIDIA driver silently puts allocations in shared system memory. Measured, Q6 model: 64K context = 4,897 MB dedicated + 166 MB shared
# (normal pinned host buffers); 128K = 4,978 MB + 1,560 MB shared (~1.4 GB spilled: generation much slower)
SPILL_MB = 512
GPU = {"util": None, "vram_used": None, "vram_total": None, "model_vram": None, "model_ram": None, "spill": False, "error": "sampling…"}  # latest reading; status() copies it, never waits

_GPU_LOCK = threading.Lock()
_NVML = None  # (dll, dev_handle)
_PDH = None  # (dll, query_handle, ded_counter, shr_counter)
_PID_RE = re.compile(r"pid_(\d+)_")


class _NvmlUtil(ctypes.Structure):
    _fields_ = [("gpu", ctypes.c_uint), ("memory", ctypes.c_uint)]


class _NvmlMemV2(ctypes.Structure):
    _fields_ = [("version", ctypes.c_uint), ("total", ctypes.c_ulonglong), ("reserved", ctypes.c_ulonglong),
                ("free", ctypes.c_ulonglong), ("used", ctypes.c_ulonglong)]


class _PdhFmtVal(ctypes.Structure):
    _fields_ = [("CStatus", wintypes.DWORD), ("doubleValue", ctypes.c_double)]


class _PdhFmtItemW(ctypes.Structure):
    _fields_ = [("szName", wintypes.LPWSTR), ("FmtValue", _PdhFmtVal)]


def _nvml_read():  # direct NVML C API (~0.35 ms vs ~55 ms for nvidia-smi subprocess)
    global _NVML
    if _NVML is None:
        dll = ctypes.WinDLL("nvml.dll")
        rc = dll.nvmlInit_v2()
        if rc != 0:
            raise OSError(f"nvmlInit_v2 returned {rc}")
        dev = ctypes.c_void_p()
        rc = dll.nvmlDeviceGetHandleByIndex_v2(0, ctypes.byref(dev))
        if rc != 0:
            raise OSError(f"nvmlDeviceGetHandleByIndex_v2 returned {rc}")
        _NVML = (dll, dev)
    dll, dev = _NVML
    u = _NvmlUtil()
    m = _NvmlMemV2(version=(2 << 24) | ctypes.sizeof(_NvmlMemV2))
    rc1 = dll.nvmlDeviceGetUtilizationRates(dev, ctypes.byref(u))
    rc2 = dll.nvmlDeviceGetMemoryInfo_v2(dev, ctypes.byref(m))
    if rc1 != 0 or rc2 != 0:
        _NVML = None
        raise OSError(f"NVML query failed ({rc1}, {rc2})")
    return int(u.gpu), int(m.used >> 20), int(m.total >> 20)


def _pdh_gpu_mem(pids):  # direct PDH query for GPU Process Memory (~0.08 ms vs ~1200 ms for typeperf -sc 1)
    global _PDH
    if _PDH is None:
        pdh = ctypes.WinDLL("pdh.dll")
        pdh.PdhOpenQueryW.argtypes = [wintypes.LPCWSTR, ctypes.c_void_p, ctypes.POINTER(wintypes.HANDLE)]
        pdh.PdhAddEnglishCounterW.argtypes = [wintypes.HANDLE, wintypes.LPCWSTR, ctypes.c_void_p, ctypes.POINTER(wintypes.HANDLE)]
        pdh.PdhCollectQueryData.argtypes = [wintypes.HANDLE]
        pdh.PdhGetFormattedCounterArrayW.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p]
        pdh.PdhCloseQuery.argtypes = [wintypes.HANDLE]
        q, c_ded, c_shr = wintypes.HANDLE(), wintypes.HANDLE(), wintypes.HANDLE()
        if pdh.PdhOpenQueryW(None, None, ctypes.byref(q)) != 0:
            raise OSError("PdhOpenQueryW failed")
        if (pdh.PdhAddEnglishCounterW(q, r"\GPU Process Memory(*)\Dedicated Usage", None, ctypes.byref(c_ded)) != 0
                or pdh.PdhAddEnglishCounterW(q, r"\GPU Process Memory(*)\Shared Usage", None, ctypes.byref(c_shr)) != 0):
            pdh.PdhCloseQuery(q)
            raise OSError("PdhAddEnglishCounterW failed")
        _PDH = (pdh, q, c_ded, c_shr)
    pdh, q, c_ded, c_shr = _PDH
    rc = pdh.PdhCollectQueryData(q)
    if rc != 0:
        pdh.PdhCloseQuery(q)
        _PDH = None
        raise OSError(f"PdhCollectQueryData failed: {rc & 0xFFFFFFFF:#x}")
    mb = [0.0, 0.0]
    for idx, ch in enumerate((c_ded, c_shr)):
        buf_sz, cnt = wintypes.DWORD(0), wintypes.DWORD(0)
        pdh.PdhGetFormattedCounterArrayW(ch, 0x00000200, ctypes.byref(buf_sz), ctypes.byref(cnt), None)  # PDH_FMT_DOUBLE
        if buf_sz.value:
            buf = ctypes.create_string_buffer(buf_sz.value)
            rc = pdh.PdhGetFormattedCounterArrayW(ch, 0x00000200, ctypes.byref(buf_sz), ctypes.byref(cnt), buf)
            if rc == 0:
                items = ctypes.cast(buf, ctypes.POINTER(_PdhFmtItemW))
                for i in range(cnt.value):
                    if items[i].FmtValue.CStatus in (0, 1):  # PDH_CSTATUS_VALID_DATA / NEW_DATA
                        name = items[i].szName
                        if name and (m := _PID_RE.search(name)) and int(m[1]) in pids:
                            mb[idx] += items[i].FmtValue.doubleValue / 2**20
    return round(mb[0]), round(mb[1])


def sample_gpu():  # -> a GPU-shaped dict; llama-server's counters are summed over the chat model and the CPU-only embedder
    r = {k: None for k in GPU} | {"spill": False, "error": None}
    try:
        with _GPU_LOCK:
            r["util"], r["vram_used"], r["vram_total"] = _nvml_read()
            pids = llama_pids()
            if pids:
                r["model_vram"], r["model_ram"] = _pdh_gpu_mem(pids)
                r["spill"] = r["model_ram"] > SPILL_MB
    except (OSError, subprocess.SubprocessError, ValueError) as e:  # nvml missing, a counter query failing: shown in the UI, the sampler keeps going
        r["error"] = f"GPU sampler: {type(e).__name__}: {e}"
    return r


SEEN = [0.0]  # monotonic time of the last /api/status: the sampler only works while a page is looking
_GPU_WAKE = threading.Event()


def gpu_loop():  # wakes immediately when a reopened page hits /api/status after idle
    while True:
        if time.monotonic() - SEEN[0] < 10:
            GPU.update(sample_gpu())
        _GPU_WAKE.wait(3)
        _GPU_WAKE.clear()
