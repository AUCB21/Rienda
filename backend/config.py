"""Paths, knobs and settings shared by every module. Tests repoint these (config.PROJECTS = ...): other modules read them as C.NAME."""

import contextvars, json, os, re, shutil, sys, tempfile, threading, time
from datetime import datetime
from pathlib import Path

_JSON_CACHE = {}  # str(path) -> (stat_sig, obj, trusted_atomic)
_TEXT_CACHE = {}  # str(path) -> (stat_sig, parsed)
_CFG_CACHE = [None]  # (cache_key, merged_dict)
_DEFAULTS_CACHE = {}  # (mode, CMD_TIMEOUT, SYSTEM, frozenset(CONFIRM)) -> dict
_PROJECTS_CACHE = [None]  # (stat_sig, str(PROJECTS), list[str], tuple[(q_low, q_slash, q)])
_TOOLS_MOD = None
_NOTE_SPLIT = re.compile(r"^## ", re.M)
_RACY_NS = 50_000_000  # 50 ms: bypass non-atomic cache within Windows NTFS coarse mtime window


def _clone(v):  # fast recursive copy for JSON-shaped dicts/lists
    t = type(v)
    if t is dict:
        return {k: _clone(val) for k, val in v.items()}
    if t is list:
        return [_clone(val) for val in v]
    return v


def _stat_sig(path):
    try:
        st = os.stat(path)
        return (st.st_ino, st.st_mtime_ns, st.st_size)
    except FileNotFoundError:
        return None


def _read_json_ro(path):  # internal read-only cached JSON loader; callers must not mutate the result
    key, sig = str(path), _stat_sig(path)
    if sig is None:
        _JSON_CACHE.pop(key, None)
        return None, {}
    hit = _JSON_CACHE.get(key)
    if hit is not None and hit[0] == sig and (hit[2] or time.time_ns() - sig[1] > _RACY_NS):
        return sig, hit[1]
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    _JSON_CACHE[key] = (sig, data, False)
    return sig, data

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
SEARX_FLAG = ETC / "searxng.started"  # written when Rienda starts SearXNG: lifetime's waiter stops the container only if it is there
LOG = ETC / "llama.log"  # output of the model server started from the UI
DB = ETC / "agent.db"  # chats: SQLite, see history.py
ENV_FILE = Path(os.environ["APPDATA"]) / "Rienda" / ".env"  # API keys and the LAN URL: outside every workspace, so no file tool reaches it
KEYS = ("GEMINI_API_KEY", "ANTHROPIC_API_KEY", "OPENAI_API_KEY", "LAN_URL", "LAN_API_KEY")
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
CMD_TIMEOUT = 120  # seconds per run_command
SETTINGS = (
    ETC / "settings.json"
)  # agent settings edited in the page (keys of cfg()); missing keys = the defaults here
SHELL_ENV = {
    **os.environ,
    "PATH": str(Path(BASH).parent) + os.pathsep + os.environ["PATH"],
}  # Git Bash's ls, grep, sleep...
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
EMBED_URL = "http://127.0.0.1:9932"  # CPU-only llama-server for recall's vector search (services.embed)
# EmbeddingGemma-2 Q8_0 (310 MB, ggml-org/embeddinggemma-2-GGUF): 768 dims, 8192-token window, multilingual (Spanish
# queries find English turns), prefixes in services.embed. -ngl 0 + --device none (+ CUDA hidden in services.embed_up):
# no VRAM taken from the chat model
LLAMA = Path(os.environ.get("LLAMA_DIR") or HOME / "llama")  # llama.cpp binaries, models/ (GGUFs), slots/ and the run_*.sh launchers; gitignored, never published. LLAMA_DIR: a worktree or another install points at the real folder
EMBED_CMD = [str(LLAMA / "llama-server.exe"), "-m", str(LLAMA / "models/embeddinggemma-2-Q8_0.gguf"), "--embedding",
             "--host", "127.0.0.1", "--port", "9932", "-ngl", "0", "--device", "none", "-np", "1",
             "-c", "8192", "-b", "8192", "-ub", "8192"]
SLOTS = LLAMA / "slots"  # llama-server's --slot-save-path: one prompt-cache file per model+chat (loop.slot)
EMBED_DIM = 768
EMBED_CHARS = 6000  # input cut, well inside the window even for dense text (8000 random symbols fit); prose ~2.5 s on CPU


MODES = ("local", "lan", "remote")  # one at a time: settings.json = shared keys + "mode" + one dict of MODE_KEYS per mode
SAMPLING = ("temperature", "temperature_think", "top_p", "top_p_think")  # a number, or None = not sent (the provider's default); Remote's default. Local never sends them (llm.stream)
REMOTE_PROVIDERS = ("gemini", "anthropic", "openai")  # llm.PROVIDERS minus lan and local: what a Remote model entry may name
GEMINI = ("gemini-3.8-flash", "gemini-3.6-flash", "gemini-4-hydrogen")  # Remote's default list; input window 1,048,576 on all three (aistudio.google.com/docs/models, 2026-11-27)
MODE_KEYS = {"model", "models", "temperature", "temperature_think", "top_p", "top_p_think", "answer_tokens", "tokens_per_call", "fail_limit", "search_budget", "search_unread",
             "result_chars", "past_result_chars", "page_chars", "all_browser_tools", "verified_ending", "subagents"}
LIMITS = {  # the small-model limits (Local and LAN) and the "off" of each (Remote): 0 = off; all_browser_tools and verified_ending are on/off
    "tokens_per_call": (512, 0),  # tool-call cap per task = n_ctx // this (64K ctx: 128, 128K: 256); stops loops. Not told to the model, so it doesn't stop early
    "fail_limit": (6, 0),  # failure score that forces the final answer
    "search_budget": (8, 0),  # web_searches per run (usage data: 12 of 25 searching turns went over 8, max 28)
    "search_unread": (3, 0),  # web_searches in a row without reading a page
    "result_chars": (24_000, 0),  # per tool result, cut with a visible marker (~60 s of prompt processing each)
    "past_result_chars": (2000, 0),  # what a finished turn keeps of each tool result in history
    "page_chars": (8000, 0),  # page text browser_navigate returns: ~2K tokens, so 3-4 pages fit the Q8 context
    "all_browser_tools": (False, True),  # False: only dispatch.BROWSER_TOOLS reach the model
    "verified_ending": (True, False),  # forced answers end with "Verified:" / "Not verified:" lists
    "subagents": (0, 0),  # background helpers one run may have at once (max 3); 0 = none
}


def _defaults_ro(mode="local"):  # cached base defaults; callers must not mutate
    assert mode in MODES, f"mode must be one of {MODES}: {mode!r}"
    ck = (mode, CMD_TIMEOUT, SYSTEM, frozenset(CONFIRM))
    d = _DEFAULTS_CACHE.get(ck)
    if d is None:
        d = {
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
            "model": GEMINI[0] if mode == "remote" else "",  # the selected id and the mode's list; Local uses neither (the model is whatever the launcher runs). LAN entries: {"id", "context"}; Remote: {"id", "provider"} (the provider fixes the context)
            "models": [{"id": m, "provider": "gemini"} for m in GEMINI] if mode == "remote" else [],
        } | {k: v[mode == "remote"] for k, v in LIMITS.items()} | {k: None for k in SAMPLING if mode != "lan"}
        if len(_DEFAULTS_CACHE) > 8:
            _DEFAULTS_CACHE.clear()
        _DEFAULTS_CACHE[ck] = d
    return d


def defaults(mode="local"):  # every setting; mode picks the limits (Remote: all off)
    d = _defaults_ro(mode)
    return d | {"confirm_tools": list(d["confirm_tools"]), "models": [dict(m) for m in d["models"]]}


def _cfg_ro():  # cached merged settings; internal read-only callers avoid copying
    sig, s = _read_json_ro(SETTINGS)
    ck = (str(SETTINGS), sig, CMD_TIMEOUT, SYSTEM, frozenset(CONFIRM))
    hit = _CFG_CACHE[0]
    if hit is not None and hit[0] == ck:
        return hit[1]
    mode = s.get("mode", "local")
    merged = _defaults_ro(mode) | {k: v for k, v in s.items() if k not in MODE_KEYS and k not in MODES} | s.get(mode, {})
    _CFG_CACHE[0] = (ck, merged)
    return merged


def cfg():  # read per use: changes saved in the page apply to the next question or command. Defaults | the file's shared keys | the active mode's saved keys
    d = _cfg_ro()
    return d | {"confirm_tools": list(d["confirm_tools"]), "models": [dict(m) for m in d["models"]]}


RANGES = {  # inclusive (min, max) per number setting; max None = none (the limits: 0 is their off, the right value depends on the GPU)
    "tokens_per_call": (0, None), "cmd_timeout": (1, 3600), "temperature": (0, 2), "temperature_think": (0, 2),
    "top_p": (0.01, 1), "top_p_think": (0.01, 1), "answer_tokens": (256, 32768), "search_results": (1, 20),
    "result_chars": (0, None), "cache_days": (0, 365), "slots_keep": (1, 50), "fail_limit": (0, None), "search_budget": (0, None),
    "search_unread": (0, None), "past_result_chars": (0, None), "page_chars": (0, None), "subagents": (0, 3),
}
def save_settings(
    changes,
):  # any subset of the settings: shared ones at the top level, MODE_KEYS under the active mode ("mode" in the same call switches first), merged into the saved ones; asserts give the page a readable error
    s = read_json(SETTINGS)
    mode = changes.get("mode", s.get("mode", "local"))
    d = defaults(mode)  # refuses an unknown mode
    for k, v in changes.items():
        assert k in d, f"unknown setting: {k}"
        if k in SAMPLING and v is None:  # not sent: the provider's default
            continue
        if k in RANGES:  # a float setting takes an int from JSON, never a bool
            assert type(v) in ((int, float) if k in SAMPLING or type(d[k]) is float else (int,)), f"{k} must be a number" + (" or null" if k in SAMPLING else "")
            lo, hi = RANGES[k]
            assert lo <= v and (hi is None or v <= hi), f"must be at least {lo}" if hi is None else f"must be between {lo} and {hi}"  # shown under the field, which names it
        else:
            assert type(v) is type(d[k]), f"{k} must be a {type(d[k]).__name__}"
    if "models" in changes:  # entries {"id", "context"} in LAN, {"id", "provider"} in Remote: unique non-empty ids, a whole context of at least 1 (LAN)
        keys = {"id", "provider"} if mode == "remote" else {"id", "context"}
        for m in changes["models"]:
            assert isinstance(m, dict) and set(m) == keys, f"each model must have exactly {sorted(keys)}"
            assert isinstance(m["id"], str) and m["id"].strip(), "model id must be a non-empty string"
            assert mode == "remote" or (type(m["context"]) is int and m["context"] >= 1), f"context of {m['id']} must be a whole number of at least 1"
            assert mode != "remote" or m["provider"] in REMOTE_PROVIDERS, f"provider of {m['id']} must be one of {REMOTE_PROVIDERS}"
        assert len({m["id"] for m in changes["models"]}) == len(changes["models"]), "model ids must be unique"
    assert changes.get("system_prompt", "x").strip(), "system prompt can't be empty"
    assert all(isinstance(t, str) and t for t in changes.get("confirm_tools", [])), (
        "confirm_tools must be tool names"
    )
    own = {k: v for k, v in changes.items() if k in MODE_KEYS}
    save_json(SETTINGS, s | {k: v for k, v in changes.items() if k not in MODE_KEYS} | ({mode: s.get(mode, {}) | own} if own else {}))


def migrate_settings():  # V3 shape: MODE_KEYS found at the top level of settings.json move under "local" (the old file is kept as settings.json.bak); a saved Remote model's "context" is dropped (the provider fixes it). Returns what it did, one line each
    s = read_json(SETTINGS)
    old, notes = {k: v for k, v in s.items() if k in MODE_KEYS}, []
    if old:
        SETTINGS.with_name(SETTINGS.name + ".bak").write_bytes(SETTINGS.read_bytes())
        s = {k: v for k, v in s.items() if k not in old} | {"local": old | s.get("local", {})}
        notes.append(f"moved {', '.join(sorted(old))} under local; the old file is settings.json.bak")
    if any("context" in m for m in s.get("remote", {}).get("models", [])):
        s["remote"]["models"] = [{k: v for k, v in m.items() if k != "context"} for m in s["remote"]["models"]]
        notes.append("dropped context from the Remote models: the provider fixes it")
    if notes:
        save_json(SETTINGS, s)
    return notes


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


def set_key(name, value):  # set, replace (same line) or, with "", remove one key of ENV_FILE; other lines and comments stay
    assert name in KEYS, f"unknown key: {name}"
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


def move_memory():
    """Startup, once: memory lived in out/ before v1.6.20. Never overwrites: both files present is a conflict for the user to resolve."""
    for new in (MEMORY, MEMORY_NOTES):
        old = HOME / "out" / new.name
        assert not (old.exists() and new.exists()), f"{old} and {new} both exist: keep one, delete the other"
        if old.exists():
            shutil.move(old, new)


def memory_facts():
    key, sig = str(MEMORY), _stat_sig(MEMORY)
    if sig is None:
        _TEXT_CACHE.pop(("facts", key), None)
        return []
    hit = _TEXT_CACHE.get(("facts", key))
    if hit is not None and hit[0] == sig and time.time_ns() - sig[1] > _RACY_NS:
        return list(hit[1])
    facts = [l.removeprefix("- ") for l in MEMORY.read_text("utf-8").splitlines() if l.strip()]
    _TEXT_CACHE[("facts", key)] = (sig, facts)
    return list(facts)


def save_memory(facts):
    assert all(isinstance(f, str) and f.strip() and "\n" not in f for f in facts), (
        "each fact must be one non-empty line"
    )
    MEMORY.parent.mkdir(exist_ok=True)
    tmp = MEMORY.with_suffix(f".{threading.get_ident()}.tmp")
    tmp.write_text("".join(f"- {f.strip()}\n" for f in facts), "utf-8")
    tmp.replace(MEMORY)
    _TEXT_CACHE.pop(("facts", str(MEMORY)), None)


def memory_notes():
    """Parse memory_notes.md into [{"title": ..., "body": ...}]."""
    key, sig = str(MEMORY_NOTES), _stat_sig(MEMORY_NOTES)
    if sig is None:
        _TEXT_CACHE.pop(("notes", key), None)
        return []
    hit = _TEXT_CACHE.get(("notes", key))
    if hit is not None and hit[0] == sig and time.time_ns() - sig[1] > _RACY_NS:
        return [dict(n) for n in hit[1]]
    parts = _NOTE_SPLIT.split(MEMORY_NOTES.read_text("utf-8"))[1:]  # text before the first heading is dropped
    notes = [{"title": h.strip(), "body": b.strip()} for h, _, b in (p.partition("\n") for p in parts)]
    _TEXT_CACHE[("notes", key)] = (sig, notes)
    return [dict(n) for n in notes]


def save_memory_note(title, body):
    """Append or replace a note in memory_notes.md, then re-index."""
    assert title.strip() and body.strip(), "title and body must be non-empty"
    title = title.strip()
    notes = [n for n in memory_notes() if n["title"] != title]
    notes.append({"title": title, "body": body.strip()})
    MEMORY_NOTES.parent.mkdir(exist_ok=True)
    tmp = MEMORY_NOTES.with_suffix(f".{threading.get_ident()}.tmp")
    tmp.write_text("\n".join(f"## {n['title']}\n{n['body']}\n" for n in notes), "utf-8")
    tmp.replace(MEMORY_NOTES)
    _TEXT_CACHE.pop(("notes", str(MEMORY_NOTES)), None)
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


def _projects_ro():  # cached (list[str], matchers) for projects() and in_project(); inherits _read_json_ro's racy-mtime guard
    sig, ps = _read_json_ro(PROJECTS)
    if sig is None:
        root = Path("C:/Projects")
        save_json(PROJECTS, sorted(d.resolve().as_posix() for d in root.iterdir() if d.is_dir() and d.name[0] != ".") if root.is_dir() else [])
        sig, ps = _read_json_ro(PROJECTS)
    key = str(PROJECTS)
    hit = _PROJECTS_CACHE[0]
    if hit is not None and hit[0] is ps and hit[1] == key:
        return ps, hit[2]
    matchers = tuple((ql := Path(q).as_posix().rstrip("/").lower(), ql + "/", q) for q in ps)
    _PROJECTS_CACHE[0] = (ps, key, matchers)
    return ps, matchers


def projects():  # the folders the user added; first look seeds the list with the folders of C:/Projects, the old fixed root
    return list(_projects_ro()[0])


_real_projects = projects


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
    if projects is _real_projects and ".." not in path.parts:
        _, matchers = _projects_ro()
        p_low = path.as_posix().lower()
        for q_low, q_slash, q in matchers:
            if p_low == q_low or p_low.startswith(q_slash):
                return q
        return None
    return next((q for q in projects() if path.is_relative_to(q)), None)


def project_of(path):  # <project>/... -> the registered "<project>"; TMP/<chat>/... -> TMP/<chat>
    if path.is_relative_to(TMP):
        assert path != TMP, f"not inside a project folder: {path.as_posix()}"
        return (TMP / path.relative_to(TMP).parts[0]).as_posix()
    assert (q := in_project(path)), f"outside your projects and {TMP}: {path.as_posix()}"
    return q


def read_json(path):  # {} until the file exists
    return _clone(_read_json_ro(path)[1])


def save_json(
    path, data
):  # history, permissions, settings: write aside, then swap, so a crash mid-write can't corrupt the file
    tmp = path.with_suffix(f".{threading.get_ident()}.tmp")
    raw = json.dumps(data, ensure_ascii=False, indent=1)
    tmp.write_text(raw, "utf-8")
    tmp.replace(path)
    sig = _stat_sig(path)
    if sig is not None:
        _JSON_CACHE[str(path)] = (sig, json.loads(raw), True)
    _CFG_CACHE[0] = None
    _PROJECTS_CACHE[0] = None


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
    global _TOOLS_MOD
    if _TOOLS_MOD is None:
        from tools import TOOLS
        _TOOLS_MOD = TOOLS
    return getattr(_TOOLS_MOD.get(name), "web", False)


def tainted(past):
    return any(
        is_web(c["function"]["name"])
        for qa in past
        for m in qa.get("msgs", [])
        for c in m.get("tool_calls", [])
    )


def clip(text):
    n, cap = len(text), _cfg_ro()["result_chars"]
    return (
        text
        if not cap or n <= cap  # 0 = no cut
        else text[:cap]
        + f"\n[TRUNCATED: showing {cap} of {n} chars]"
    )


def text_slice(
    text, start, tool, size=None
):  # one chunk (default result_chars; 0 = the rest), telling the model how to get the next
    cap = _cfg_ro()["result_chars"] if size is None else size
    end = start + cap if cap else len(text)
    if end < len(text):
        tail = f"\n[showing chars {start}-{end} of {len(text)}; call {tool} with start={end} for more]"
    elif tool == "read_file":
        tail = f"\n[end of file: {len(text)} chars, {len(text.splitlines())} lines]"
    else:
        tail = f"\n[end of page: {len(text)} chars]"
    return text[start:end] + tail
