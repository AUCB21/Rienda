"""Paths, knobs and settings shared by every module. Tests repoint these (config.PROJECTS = ...): other modules read them as C.NAME."""

import contextvars, json, os, re, sys, tempfile, threading
from datetime import datetime
from pathlib import Path

_NOTE_SPLIT = re.compile(r"^## ", re.M)


def _atomic_write(path, text):  # write aside, then swap, so a crash mid-write can't corrupt the file
    path.parent.mkdir(exist_ok=True)
    tmp = path.with_suffix(f".{threading.get_ident()}.tmp")
    tmp.write_text(text, "utf-8")
    tmp.replace(path)


LLM_URL = os.environ.get("LLM_URL", "http://127.0.0.1:9931/v1")
if sys.flags.optimize:
    raise SystemExit("run without -O: every guard in this file is an assert")
PORT = int(os.environ.get("RIENDA_PORT") or 8000)  # RIENDA_PORT / RIENDA_ETC: a dev instance beside the running app, with a copy of etc/
HOME = (
    Path(__file__).resolve().parent.parent
)  # the project root (this file is in backend/): write_file never writes backend/ or state (permissions, settings, history)
ETC = Path(os.environ.get("RIENDA_ETC") or HOME / "etc")  # runtime data: db, logs, settings, permissions (gitignored, created on first use)
TMP = Path(tempfile.gettempdir()).resolve() / ("Rienda" if not os.environ.get("RIENDA_ETC") else f"Rienda-{PORT}")  # a dev instance gets its own: its chat ids and sweep must never reach the app's; a no-project run works in TMP/<chat id>, removed with the chat (main.forget) or at startup if orphaned
BASH = r"C:\Program Files\Git\usr\bin\bash.exe"  # Git Bash; a plain "bash" resolves to WSL on Windows
PWSH = r"C:\Program Files\PowerShell\7\pwsh.exe"  # the shell of run_command and the check: line
assert Path(PWSH).exists(), f"PowerShell 7 missing: install its MSI, not the Store/MSIX package: winget install Microsoft.PowerShell --version 7.6.11.0 --installer-type wix ({PWSH})"
SEARX_SECRET = ETC / "searxng_secret"
SEARX_FLAG = ETC / "searxng.started"  # written when Rienda starts SearXNG: lifetime's waiter stops the container only if it is there
LOG = ETC / "llama.log"  # output of the model server started from the UI
DB = ETC / "agent.db"  # chats: SQLite, see history.py
ENV_FILE = Path(os.environ["APPDATA"]) / "Rienda" / ".env"  # API keys and the LAN URL: outside every workspace, so no file tool reaches it
KEYS = ("GEMINI_API_KEY", "OPENAI_API_KEY", "LAN_URL", "LAN_API_KEY")
ENV = {}  # ENV_FILE parsed (load_env). Never copied into os.environ: SHELL_ENV hands that to every command
PROJECTS = ETC / "projects.json"  # ["C:/x/app", ...]: the folders the user added (add_project); list_dir/read_file read anything inside them, and they can be written
PERMS = (
    ETC / "permissions.json"
)  # {"<project path>": {"allow": [command prefixes], "trust"?: true}}: set by the page's "Always" buttons
# or by hand, never by the model (write_file refuses this file).
CHECKS = ETC / "checks.json"  # {"<project path>": {"cmd", "ok", "head", "at"}}: the newest result of each project's AGENT.md check, for its project page
# "*" = {"allow": [prefixes]} holds command prefixes for every project (no trust, not a project). Each entry may have "meta":
# {"cmd:<prefix>" | "trust" | "write": {"at", "chat", "title"}}: who granted what, when.
# State of the current run: web = web content is in the chat's context (trust is paused), checkpointed = projects snapshotted this run,
# chat/title = who asks (recorded in grants).
# The default dict serves code called outside run() (tests).
RUN = contextvars.ContextVar("run", default={"web": False, "checkpointed": set(), "chat": None, "title": ""})
WORKDIR = contextvars.ContextVar("workdir", default=None)  # the run's one workspace: the selected project, else the chat's folder in TMP (None outside run(); tests set it)
EVENTS = {"meta", "step", "reasoning", "content", "tool", "result", "progress", "draft", "stats", "signals", "budget", "confirm", "approval", "nar", "diff", "inject", "warn", "done", "error", "stopped"}  # SSE event types of a run: runs.emit refuses others; web/src/api.ts Ev is the same list with fields
EXPIRE_DAYS = 30  # a chat unused this long (unless pinned) and a checkpoint this old are deleted at startup
CMD_TIMEOUT = 300  # seconds per run_command
SETTINGS = (
    ETC / "settings.json"
)  # agent settings edited in the page (keys of cfg()); missing keys = the defaults here
SHELL_ENV = dict(os.environ)  # what commands inherit; ENV (the keys) is never merged in
PYTHON = Path(sys._base_executable).parent  # the interpreter Rienda runs on: `python`/`pip` in commands, a real file and not the WindowsApps alias
PWSH_ENV = SHELL_ENV | {"PATH": os.pathsep.join([str(PYTHON), str(PYTHON / "Scripts"), *(p for p in os.environ["PATH"].split(os.pathsep) if "\\git\\usr\\" not in p.lower() and "\\microsoft\\windowsapps" not in p.lower())]), "PYTHONUTF8": "1"}  # no Git usr/bin: MSYS tools can create files Windows can't handle (nul); no WindowsApps: a packaged-app alias starts outside the job, so stop/exit would not kill it; Python children print UTF-8, not cp1252
CONFIRM = {
    "browser_run_code_unsafe",
    "browser_file_upload",
}  # tools that can reach this PC: each call waits for Allow/Deny in the page
MEMORY = (
    ETC / "memory.md"
)  # global memory: one "- fact" per line, shared by all chats, editable by hand
MEMORY_NOTES = ETC / "memory_notes.md"  # longer notes: ## title\nbody, searched via recall
SYSTEM = """You are an agent on the user's Windows PC. Do the work with your tools, then answer in plain text.

## Workspace
- You work in one workspace: the chosen project, or a temp folder of this chat when none. Plain filenames act there: write_file('x.py'), read_file('x.py'), run_command('python x.py').
- Edit project files in place. In a project, anything that is not a project edit (reports, screenshots, scratch files) goes in .rienda/out/.
- An absolute path reaches another of the user's projects. Other local files are out of reach.
- The user approves new folders and commands in the app: never ask them to confirm or say "yes" in chat.

## Which tool for which job
- Find files: find_files (glob). Find code: search (regex). See a folder: list_dir. Symbols of code (with line numbers): outline, then read_file with lines for just that part.
- Change a file: edit_file (one exact, unique old text -> new text). New file: write_file, at most about 400 lines per call. Bigger file: first write_file a short skeleton with one <!-- SECTION: name --> marker per section, then fill each section with edit_file replacing its marker. Remove a file: delete_file.
- Run code or tests: run_command. Dev servers and other long-running commands: run_command with background=true, read them with command_output, end them with stop_command.
- Research: web_search, then fetch_page on 3+ of the best results with your question as query. Snippets are not research. Never guess URLs.
- Read a web page: fetch_page. browser_navigate (returns the text; read_page with start=N for more) only to click/type, for JS pages, or to check a page you built. Click or type on a page: browser_snapshot first to get element refs, then browser_click or browser_type with that ref as target.
- Open a local HTML file: browser_navigate to file:///<absolute path>. Never start a server just to show a file. A dev server you started: http://localhost:<port>.
- Check a page you built: browser_evaluate to read what rendered (getComputedStyle(el).display and colors of key elements, el.getBoundingClientRect() sizes, text color differs from its background), then browser_console_messages for errors.
- You cannot see images.
- Past chats: recall. A lasting fact about the user, or "remember this": remember.
- Ambiguous requirements or choices (never command/file approvals): ask_question (optional quick-reply options).

## When to use tools
- Chat, translation, rewriting, simple math, or something said earlier in the chat: answer directly, no tools.
- Asked to edit, run, check, find or build something: do it with the tools. Never describe a change instead of making it.

## Rules
- Several steps: before each tool call write one short line saying what is done and what you do now (e.g. "Colors section done; now: typography").
- Never invent page content or results: if a page or command fails, say so.
- A call failed: read the file again and fix your input once. The same call failed twice: change approach or give your final answer.
- Before you say something works or is done, verify it with a tool (re-read the file, run the test, evaluate the page). Report success only if the result shows it; if you could not verify, say so plainly.
- Cite source URLs for facts from the web.
- Final answer: what you did and what the checks showed. No status tables, no restating the plan."""
SEARX = "http://127.0.0.1:8888"  # the local SearXNG (docker-compose.yml)
EMBED_URL = "http://127.0.0.1:9932"  # CPU-only llama-server for recall's vector search and Smart Router (services.embed)
# IBM Granite Embedding 107M Multilingual Q8_0 (121 MB, bartowski/granite-embedding-107m-multilingual-GGUF):
# 384 dims, 512-token window, CLS pooling, no prefixes, multilingual (ES<->EN). -ngl 0 + --device none (+ CUDA hidden
# in services.embed_up): 0 VRAM, ~336 MB private RAM, ~4 ms short / ~65 ms doc on CPU.
LLAMA = HOME / "llama"  # llama.cpp: bin/ (llama-server for the embedder), models/ (its GGUF), slots/; gitignored, never published
STRATA = HOME / "strata"  # Strata: control/ (the engine), home/ (its state and logs), modelos/<model>/ (GGUF, pack/, config.json, start.sh); gitignored
EMBED_CMD = [str(LLAMA / "bin" / "llama-server.exe"), "-m", str(LLAMA / "models/granite-embedding-107m-multilingual-Q8_0.gguf"),
             "--embedding", "--pooling", "cls", "--host", "127.0.0.1", "--port", "9932", "-ngl", "0", "--device", "none",
             "-np", "1", "-c", "512", "-b", "512", "-ub", "512", "--sleep-idle-seconds", "300"]  # 5 min unused: unloads model; wakes in ~1 s
SLOTS = LLAMA / "slots"  # llama-server's --slot-save-path: one prompt-cache file per model+chat (loop.slot)
EMBED_DIM = 384
EMBED_CHARS = 1400  # input cut inside the 512-token window even for dense Spanish/code (~65 ms on CPU)
ROUTER_WEIGHTS = ETC / "router_weights.npz"
ROUTER_FEEDBACK = ETC / "router_feedback.jsonl"


MODES = ("local", "lan", "remote")  # one at a time: settings.json = shared keys + "mode" + one dict of MODE_KEYS per mode
SAMPLING = ("temperature", "temperature_think", "top_p", "top_p_think")  # a number, or None = not sent (the provider's default); Remote's default. Local never sends them (llm.stream)
REMOTE_PROVIDERS = ("gemini", "openai")  # built in: llm.PROVIDERS minus lan and local. The user adds more in Settings › Providers ("providers" in settings.json)
PRESETS = {"nvidia": {"name": "NVIDIA build", "url": "https://integrate.api.nvidia.com/v1"}}  # Settings › Providers' Add list; any other OpenAI-compatible endpoint is added by name and URL
EFFORTS = ("low", "high", "max")  # a model's reasoning_effort, sent only when set
PER_MODEL = ("answer_tokens", "reasoning_effort", "context", *SAMPLING)  # a model's own settings, "model_settings": {model id: {...}} per mode. Each one set overrides the mode's value for that model; context: a Remote model's window when its provider can't say it (llm.window)
GEMINI = ("gemini-3.8-flash", "gemini-3.6-flash", "gemini-4-hydrogen")  # Remote's default list; input window 1,048,576 on all three (aistudio.google.com/docs/models, 2026-11-27)
LIMITS = {  # the small-model limits (Local and LAN) and the "off" of each (Remote): 0 = off; all_browser_tools and verified_ending are on/off
    "tokens_per_call": (512, 0),  # tool-call cap per task = n_ctx // this (64K ctx: 128, 128K: 256); stops loops. Not told to the model, so it doesn't stop early
    "fail_limit": (6, 0),  # failure score that forces the final answer
    "search_budget": (8, 0),  # web_searches per run (usage data: 12 of 25 searching turns went over 8, max 28)
    "search_unread": (3, 0),  # web_searches in a row without reading a page
    "result_chars": (24_000, 0),  # per tool result, cut with a visible marker (~60 s of prompt processing each)
    "page_chars": (8000, 0),  # page text browser_navigate returns: ~2K tokens, so 3-4 pages fit the Q8 context
    "all_browser_tools": (False, True),  # False: only dispatch.BROWSER_TOOLS reach the model
    "verified_ending": (True, False),  # an answer is sent back while the edited code was not run or the project's check fails; forced answers end with "Verified:" / "Not verified:" lists
    "subagents": (0, 0),  # subagents one run may have at once in LAN and Remote (max 3), 0 = none; Local: its launcher's slots (llm.slots)
}
MODE_KEYS = {"model", "models", "model_settings", "router", "temperature", "temperature_think", "top_p", "top_p_think", "answer_tokens"} | LIMITS.keys()


def key_name(provider):  # where a provider's key lives in ENV_FILE: GEMINI_API_KEY, NVIDIA_API_KEY...
    return provider.upper() + "_API_KEY"


def remote_providers(c=None):  # what a Remote model entry may name: the built-in ones, then the user's
    return REMOTE_PROVIDERS + tuple((c or cfg())["providers"])


def defaults(mode="local"):  # every setting; mode picks the limits (Remote: all off)
    assert mode in MODES, f"mode must be one of {MODES}: {mode!r}"
    return {
        "mode": "local",
        "instructions": "",
        "use_memory": True,
        "generate_memory": True,
        "system_prompt": SYSTEM,
        "cmd_timeout": CMD_TIMEOUT,
        "temperature": 0.4,  # LAN's sampling (Local: the launcher's server decides, Remote: unset); lower than Qwen3's recommended for coding (deterministic code, reliable tool-call JSON)
        "temperature_think": 0.5,
        "top_p": 0.8,
        "top_p_think": 0.95,
        "answer_tokens": 6144,  # cap on one model reply (max_tokens), the room kept free in n_ctx for it, and the compact summary
        "search_results": 10,  # web_search hits returned
        "cache_days": 14,  # tool results cached per chat (history.cached) are reused this long, then purged when the DB opens
        "slots_keep": 5,  # newest prompt-cache files kept (~700 MB each at 31K tokens)
        "confirm_tools": sorted(CONFIRM),
        "auto_approve": False,
        "model": GEMINI[0] if mode == "remote" else "",  # the selected id and the mode's list; Local uses neither (the model is whatever the launcher runs). LAN entries: {"id", "context"}; Remote: {"id", "provider"} (the provider fixes the context)
        "models": [{"id": m, "provider": "gemini"} for m in GEMINI] if mode == "remote" else [],
        "model_settings": {},  # {model id: {key of PER_MODEL: value}}: what each model of this mode sets for itself
        "router": {"enabled": False, "default": "", "threshold": 0.58, "handoff_threshold": 0.68, "routes": []},  # per-mode smart router over this mode's available models
        "providers": {},  # shared: {id: {"name", "url"}}, the OpenAI-compatible endpoints added in Settings › Providers; the key is ENV's key_name(id)
    } | {k: v[mode == "remote"] for k, v in LIMITS.items()} | {k: None for k in SAMPLING if mode != "lan"}


def cfg(mode=None):  # mode: another mode's settings than the active one's. Read per use: changes saved in the page apply to the next question or command. Defaults | the file's shared keys | the active mode's saved keys | the selected model's own answer cap and sampling
    s = read_json(SETTINGS)
    mode = mode or s.get("mode", "local")
    c = defaults(mode) | {k: v for k, v in s.items() if k not in MODE_KEYS and k not in MODES} | s.get(mode, {})
    return c | {k: v for k, v in c["model_settings"].get(c["model"], {}).items() if k in ("answer_tokens", *SAMPLING)}  # the one place a model's values win: the run's reserve, max_tokens and sampling all read these


RANGES = {  # inclusive (min, max) per number setting; max None = none (the limits: 0 is their off, the right value depends on the GPU)
    "tokens_per_call": (0, None), "cmd_timeout": (1, 3600), "temperature": (0, 2), "temperature_think": (0, 2),
    "top_p": (0.01, 1), "top_p_think": (0.01, 1), "answer_tokens": (256, 32768), "search_results": (1, 20),
    "result_chars": (0, None), "cache_days": (0, 365), "slots_keep": (1, 50), "fail_limit": (0, None), "search_budget": (0, None),
    "search_unread": (0, None), "page_chars": (0, None), "subagents": (0, 3),
}
def save_settings(
    changes, mode=None
):  # mode: write to that mode's settings without switching to it. Any subset of the settings: shared ones at the top level, MODE_KEYS under the active mode ("mode" in the same call switches first), merged into the saved ones; asserts give the page a readable error
    s = read_json(SETTINGS)
    mode = mode or changes.get("mode", s.get("mode", "local"))
    d = defaults(mode)  # refuses an unknown mode

    def num(k, v):  # a float setting takes an int from JSON, never a bool
        assert type(v) in ((int, float) if k in SAMPLING or type(d[k]) is float else (int,)), f"{k} must be a number" + (" or null" if k in SAMPLING else "")
        lo, hi = RANGES[k]
        assert lo <= v and (hi is None or v <= hi), f"must be at least {lo}" if hi is None else f"must be between {lo} and {hi}"  # shown under the field, which names it

    for k, v in changes.items():
        assert k in d, f"unknown setting: {k}"
        if k in SAMPLING and v is None:  # not sent: the provider's default
            continue
        if k in RANGES:
            num(k, v)
        else:
            assert type(v) is type(d[k]), f"{k} must be a {type(d[k]).__name__}"
    for i, own in changes.get("model_settings", {}).items():  # each key optional; a sampling null = not sent for this model
        assert isinstance(own, dict) and set(own) <= set(PER_MODEL), f"settings of {i} may only have {list(PER_MODEL)}"
        for k, v in own.items():
            if k == "reasoning_effort":
                assert v in EFFORTS, f"reasoning effort must be one of {EFFORTS}"
            elif k == "context":
                assert type(v) is int and v >= 1, f"context of {i} must be a whole number of at least 1"
            elif v is not None or k not in SAMPLING:
                num(k, v)
    providers = changes.get("providers", s.get("providers", {}))
    for pid, p in changes.get("providers", {}).items():  # OpenAI-compatible endpoints: the id names the key (key_name), so it is a plain word
        assert re.fullmatch(r"[a-z][a-z0-9_]{0,31}", pid), f"provider id {pid!r}: lowercase letters, digits and _, starting with a letter"
        assert pid not in REMOTE_PROVIDERS + ("lan", "local"), f"{pid} is a built-in provider"
        assert isinstance(p, dict) and set(p) == {"name", "url"}, f"provider {pid} must have exactly ['name', 'url']"
        assert isinstance(p["name"], str) and p["name"].strip(), f"name of {pid} must be a non-empty string"
        assert isinstance(p["url"], str) and re.fullmatch(r"https?://[^\s/]+\S*", p["url"]), f"URL of {p['name']} must start with http:// or https://"
    if "providers" in changes:  # a provider goes only once no Remote model names it
        remote = changes["models"] if mode == "remote" and "models" in changes else s.get("remote", {}).get("models", [])
        used = sorted({m["provider"] for m in remote if isinstance(m, dict)} - set(REMOTE_PROVIDERS) - set(providers))
        assert not used, f"{', '.join(used)} still has models: remove them in Settings › Model first"
    if "models" in changes:  # entries {"id", "context"} in LAN, {"id", "provider"} in Remote: unique non-empty ids, a whole context of at least 1 (LAN)
        keys = {"id", "provider"} if mode == "remote" else {"id", "context"}
        for m in changes["models"]:
            assert isinstance(m, dict) and set(m) == keys, f"each model must have exactly {sorted(keys)}"
            assert isinstance(m["id"], str) and m["id"].strip(), "model id must be a non-empty string"
            assert mode == "remote" or (type(m["context"]) is int and m["context"] >= 1), f"context of {m['id']} must be a whole number of at least 1"
            assert mode != "remote" or m["provider"] in (ids := REMOTE_PROVIDERS + tuple(providers)), f"provider of {m['id']} must be one of {ids}"
        assert len({m["id"] for m in changes["models"]}) == len(changes["models"]), "model ids must be unique"
    if "router" in changes:
        rt = changes["router"]
        rkeys = {"enabled", "default", "threshold", "handoff_threshold", "routes"}
        assert isinstance(rt, dict) and set(rt) == rkeys, f"router must have exactly {sorted(rkeys)}"
        assert type(rt["enabled"]) is bool, "router.enabled must be a bool"
        assert isinstance(rt["default"], str), "router.default must be a string"
        for tk in ("threshold", "handoff_threshold"):
            tv = rt[tk]
            assert type(tv) in (int, float) and 0.0 < tv <= 1.0, f"router.{tk} must be between 0 and 1"
        assert isinstance(rt["routes"], list), "router.routes must be a list"
        seen_names = set()
        for entry in rt["routes"]:
            assert isinstance(entry, dict) and set(entry) == {"name", "model", "examples"}, "each route must have name, model and examples"
            assert isinstance(entry["name"], str) and entry["name"].strip(), "route name must be a non-empty string"
            assert entry["name"] not in seen_names, f"duplicate route name: {entry['name']}"
            seen_names.add(entry["name"])
            assert isinstance(entry["model"], str) and entry["model"].strip(), f"route {entry['name']} must name a model"
            assert isinstance(entry["examples"], list) and entry["examples"] and all(isinstance(x, str) and x.strip() for x in entry["examples"]), f"route {entry['name']} needs at least one non-empty example"
        if rt["enabled"]:
            assert len(rt["routes"]) >= 2, "router needs at least 2 routes to be enabled"
            assert rt["default"].strip(), "router.default must be set when enabled"
            if mode == "local":
                import services as _sv
                avail = {str(x) for x in _sv.MODEL_SCRIPTS()}
            else:
                mlist = changes["models"] if "models" in changes else s.get(mode, {}).get("models", d["models"])
                avail = {m["id"] for m in mlist if isinstance(m, dict)}
            assert rt["default"] in avail, f"router.default is not available in {mode} mode: {rt['default']}"
            for entry in rt["routes"]:
                assert entry["model"] in avail, f"route {entry['name']} model not available in {mode} mode: {entry['model']}"
    assert changes.get("system_prompt", "x").strip(), "system prompt can't be empty"
    assert all(isinstance(t, str) and t for t in changes.get("confirm_tools", [])), (
        "confirm_tools must be tool names"
    )
    own = {k: v for k, v in changes.items() if k in MODE_KEYS}
    save_json(SETTINGS, s | {k: v for k, v in changes.items() if k not in MODE_KEYS} | ({mode: s.get(mode, {}) | own} if own else {}))


def parse_env(text):  # KEY=VALUE lines; blank lines and # comments skipped
    env = {}
    for i, l in enumerate(text.splitlines(), 1):
        if l.strip() and not l.lstrip().startswith("#"):
            assert "=" in l, f"line {i} of {ENV_FILE} has no '='"  # never its text: it may hold a key
            k, v = l.split("=", 1)
            env[k.strip()] = v.strip()
    return env


def load_env():  # ENV_FILE -> ENV, in place; a missing file = no keys yet
    ENV.clear()
    ENV.update(parse_env(ENV_FILE.read_text("utf-8")) if ENV_FILE.exists() else {})


_HOST_RE = re.compile(r"^[a-z0-9](?:[a-z0-9.-]*[a-z0-9])?$", re.I)


def allowed_hosts():  # exact hosts for Host/Origin checks: always loopback + comma-separated ALLOWED_HOSTS from ENV_FILE (no wildcards/schemes/ports)
    hosts = ["127.0.0.1", "localhost"]
    for raw in ENV.get("ALLOWED_HOSTS", "").split(","):
        h = raw.strip().lower()
        if not h:
            continue
        assert "*" not in h and ".." not in h and _HOST_RE.fullmatch(h), f"invalid host in ALLOWED_HOSTS: {raw.strip()!r}"
        if h not in hosts:
            hosts.append(h)
    return hosts


def allowed_origins(hosts=None):  # exact origins for CSRF checks (main.py) and the agent browser's own-UI blocklist (dispatch.py)
    origins = [f"http://{h}:{p}" for h in ("127.0.0.1", "localhost") for p in (PORT, 5199)]
    for h in allowed_hosts() if hosts is None else hosts:
        if h not in ("127.0.0.1", "localhost"):
            origins.extend((f"https://{h}", f"http://{h}", f"http://{h}:{PORT}"))
    return origins


AUTO_ASK_THRESHOLD = 3  # show per-chat "Allow all in this chat" inside Always allow only from the 3rd approval prompt in a chat


def is_auto():  # True when Auto mode is active globally (Settings › Permissions) or for the current chat/run
    ctrl = RUN.get().get("control")
    return bool((ctrl and ctrl.get("auto")) or cfg()["auto_approve"])


def set_auto(on=True):  # flips Auto mode on the active run's control dict (shared by subagents)
    if ctrl := RUN.get().get("control"):
        ctrl["auto"] = bool(on)


def bump_ask():  # counts non-question approval prompts in this chat; returns True once the 3rd prompt is reached
    run = RUN.get()
    if run.get("control") is None:
        return False
    run["asks"] = run.get("asks", 0) + 1
    return run["asks"] >= AUTO_ASK_THRESHOLD


def keys():  # the names ENV_FILE may hold: KEYS and the keys of the providers the user added
    return KEYS + tuple(key_name(p) for p in cfg()["providers"])


def set_key(name, value):  # set, replace (same line) or, with "", remove one key of ENV_FILE; other lines and comments stay
    assert name in keys(), f"unknown key: {name}"
    assert isinstance(value, str) and "\n" not in value and "\r" not in value, "a key is one line of text"
    out, hit = [], False
    for l in ENV_FILE.read_text("utf-8").splitlines() if ENV_FILE.exists() else []:
        if l.partition("=")[0].strip() == name:
            out += [f"{name}={value}"] * (bool(value) and not hit)  # a duplicate line collapses
            hit = True
        else:
            out.append(l)
    out += [f"{name}={value}"] * (bool(value) and not hit)
    ENV_FILE.parent.mkdir(parents=True, exist_ok=True)
    ENV_FILE.write_text("".join(l + "\n" for l in out), "utf-8")
    load_env()


load_env()


def memory_facts():
    return [l.removeprefix("- ") for l in MEMORY.read_text("utf-8").splitlines() if l.strip()] if MEMORY.exists() else []


def save_memory(facts):
    assert all(isinstance(f, str) and f.strip() and "\n" not in f for f in facts), (
        "each fact must be one non-empty line"
    )
    _atomic_write(MEMORY, "".join(f"- {f.strip()}\n" for f in facts))


def memory_notes():
    """Parse memory_notes.md into [{"title": ..., "body": ...}]."""
    if not MEMORY_NOTES.exists():
        return []
    parts = _NOTE_SPLIT.split(MEMORY_NOTES.read_text("utf-8"))[1:]  # text before the first heading is dropped
    return [{"title": h.strip(), "body": b.strip()} for h, _, b in (p.partition("\n") for p in parts)]


def save_memory_note(title, body):
    """Append or replace a note in memory_notes.md, then re-index."""
    assert title.strip() and body.strip(), "title and body must be non-empty"
    title = title.strip()
    notes = [n for n in memory_notes() if n["title"] != title]
    notes.append({"title": title, "body": _NOTE_SPLIT.sub("### ", body.strip())})  # a "## " line would start another note
    _atomic_write(MEMORY_NOTES, "\n".join(f"## {n['title']}\n{n['body']}\n" for n in notes))
    import history
    history.index_memory(notes)


def move_fact_to_notes(fact):
    """A fact leaves every prompt but stays findable: the note is saved FIRST, so a failed save loses nothing (the fact stays). Returns the note's title."""
    facts = memory_facts()
    assert fact in facts, f"no such fact: {fact!r}"
    notes = {n["title"]: n["body"] for n in memory_notes()}
    title, k = fact[:60].strip(), 2
    while title in notes and notes[title] != fact:  # never replace another note; the same note again (a retry after a failed removal) is reused
        title, k = f"{fact[:55].strip()} ({k})", k + 1
    save_memory_note(title, fact)
    facts.remove(fact)
    save_memory(facts)
    return title


def save_perms(
    perms,
):  # {project or "*": {"allow": [prefixes], "trust"?: bool, "meta"?: {...}}}; meta of removed items is dropped, the rest is validated
    for k, v in perms.items():
        assert k == "*" or not Path(k).is_relative_to(TMP), f"a chat folder is deleted with its chat: no grant for {k}"
        assert k == "*" or (Path(k).is_absolute() and Path(k).resolve().as_posix() == k and in_project(Path(k)) in (None, k)), (  # a project, or a folder removed from the list (or deleted) that keeps its grants; never a folder inside a project
            f"not a project folder: {k}"
        )
        assert (
            isinstance(v, dict)
            and {"allow"} <= set(v) <= {"allow", "trust", "meta"}
            and type(v.get("trust", False)) is bool
            and not (k == "*" and "trust" in v)
            and isinstance(v["allow"], list)
            and all(isinstance(a, str) and a.strip() for a in v["allow"])
            and isinstance(v.get("meta", {}), dict)
        ), f"bad entry for {k}: {v}"
        if "meta" in v:
            live = {f"cmd:{a}" for a in v["allow"]} | ({"trust"} if v.get("trust") else set()) | ({"write"} if k != "*" else set())
            v["meta"] = {m: w for m, w in v["meta"].items() if m in live}
            assert all(
                isinstance(w, dict) and set(w) == {"at", "chat", "title"} and isinstance(w["at"], str)
                and isinstance(w["chat"], (str, type(None))) and isinstance(w["title"], str)
                for w in v["meta"].values()
            ), f"bad meta for {k}: {v['meta']}"
    save_json(PERMS, perms)


def load_perms():
    return read_json(PERMS)


def grant(
    project, prefix=None, trust=False
):  # an "Always" click: the project becomes writable, plus a command prefix if given ("*" = every project); trust = every command runs without asking. Each new item records who granted it
    assert not Path(project).is_relative_to(TMP), f"a chat folder is deleted with its chat: no grant for {project}"
    p = load_perms()
    marks = ["write"] * (project not in p and project != "*")
    e = p.setdefault(project, {"allow": []})
    if prefix and prefix not in e["allow"]:
        e["allow"].append(prefix)
        marks.append(f"cmd:{prefix}")
    if trust and not e.get("trust"):
        e["trust"] = True
        marks.append("trust")
    r = RUN.get()
    who = {"at": datetime.now().isoformat(timespec="seconds"), "chat": r.get("chat"), "title": r.get("title", "")}
    if marks:
        e.setdefault("meta", {}).update(dict.fromkeys(marks, who))
    save_json(PERMS, p)


def forget_grants(chat):  # a deleted chat's grants stay, without its id (a new chat may reuse it) and title
    p = load_perms()
    if marks := [w for e in p.values() for w in e.get("meta", {}).values() if w["chat"] == chat]:
        for w in marks:
            w |= {"chat": None, "title": ""}
        save_json(PERMS, p)


def projects():  # the folders the user added (any folder can be one)
    return read_json(PROJECTS) or []


def add_project(path):  # -> its posix path. Nested projects would make project_of ambiguous; TMP is the chat folders'
    p = Path(path).resolve()
    assert p.is_dir() and len(p.drive) == 2, f"not a folder on a drive: {path!r}"
    assert p != Path(p.anchor) and p != Path.home(), f"not a drive root or your home folder: {p.as_posix()}"
    assert not (p.is_relative_to(TMP) or TMP.is_relative_to(p)), f"overlaps the chat folders: {p.as_posix()}"
    ps = projects()
    if p in map(Path, ps):
        return p.as_posix()
    assert not any(p.is_relative_to(q) or Path(q).is_relative_to(p) for q in ps), f"overlaps another project: {p.as_posix()}"
    save_json(PROJECTS, ps + [p.as_posix()])
    return p.as_posix()


def remove_project(path):  # the folder, its chats and its permissions stay
    ps = projects()
    assert path in ps, f"not one of your projects: {path!r}"
    save_json(PROJECTS, [q for q in ps if q != path])


def in_project(path):  # the registered project containing path, else None
    return next((q for q in projects() if path.is_relative_to(q)), None)


def project_of(path):  # <project>/... -> the registered "<project>"; TMP/<chat>/... -> TMP/<chat>
    if path.is_relative_to(TMP):
        assert path != TMP, f"not inside a project folder: {path.as_posix()}"
        return (TMP / path.relative_to(TMP).parts[0]).as_posix()
    assert (q := in_project(path)), f"outside your projects and {TMP}: {path.as_posix()}"
    return q


def read_json(path):  # {} until the file exists
    return json.loads(path.read_text("utf-8")) if path.exists() else {}


def save_json(path, data):  # history, permissions, settings
    _atomic_write(path, json.dumps(data, ensure_ascii=False, indent=1))


def rienda_dir(project):  # <project>/.rienda, which ignores itself (`*`): git-backed or not, Rienda's files never show up in the project. Every creator calls this
    d = Path(project) / ".rienda"
    g = d / ".gitignore"
    if not os.path.exists(g):
        d.mkdir(exist_ok=True)
        g.write_text("*\n")
    return d


def chat_dir(chat):  # a no-project chat's folder. Numeric ids only: path-safe, and None fails loud
    assert str(chat).isdigit(), f"not a chat id: {chat!r}"
    return TMP / str(chat)


def workdir():
    assert WORKDIR.get() is not None, "no workspace: only run() sets one (tests set config.WORKDIR)"
    return WORKDIR.get()


def local_path(path):  # relative paths resolve against the run's workspace; absolute ones as-is. Both must stay inside a project, or in the run's own chat folder (not another chat's)
    p = Path(path)
    w = WORKDIR.get()
    if p.is_absolute():
        p = p.resolve()
    else:
        assert w is not None, "no workspace: only run() sets one (tests set config.WORKDIR)"
        p = (w / p).resolve()
    assert (w is not None and p.is_relative_to(w)) or in_project(p) or p.is_relative_to(workdir()), f"outside your projects and the workspace: {path!r}"
    return p


def is_web(name):
    if name.startswith("browser_"):
        return True
    from tools import TOOLS
    return getattr(TOOLS.get(name), "web", False)


def clip(text):
    n, cap = len(text), cfg()["result_chars"]
    return (
        text
        if not cap or n <= cap  # 0 = no cut
        else text[:cap]
        + f"\n[TRUNCATED: showing {cap} of {n} chars]"
    )


def decode(data):  # a text file's bytes -> (text, encoding): UTF-16 by its BOM, UTF-8, else Windows ANSI. Raises on a binary file
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return data.decode("utf-16"), "utf-16"
    try:
        return data.decode("utf-8"), "utf-8"
    except UnicodeDecodeError:
        if b"\0" in data:
            raise
        return data.decode("cp1252"), "cp1252"


def text_slice(
    text, start, tool, size=None
):  # one chunk (default result_chars; 0 = the rest), telling the model how to get the next
    cap = cfg()["result_chars"] if size is None else size
    end = start + cap if cap else len(text)
    if end < len(text):
        tail = f"\n[showing chars {start}-{end} of {len(text)}; call {tool} with start={end} for more]"
    elif tool == "read_file":
        tail = f"\n[end of file: {len(text)} chars, {len(text.splitlines())} lines]"
    else:
        tail = f"\n[end of page: {len(text)} chars]"
    return text[start:end] + tail
