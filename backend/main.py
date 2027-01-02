r"""Local LLM agent: web UI + API. Browses via Playwright MCP, works in the folders you add as projects, starts/stops model servers.
usage: ./run.sh, or .venv\Scripts\python backend\main.py   ->   http://127.0.0.1:8000"""

import sys

if __name__ == "__main__" and sys.argv[1:2] == ["undo"]:  # CLI fast path: skip web/LLM/MCP imports for `main.py undo`
    from tools.checkpoint import undo
    sys.exit(undo(*sys.argv[2:4]))

import asyncio, ctypes, functools, itertools, json, os, shutil, signal, subprocess, tempfile, threading, time, webbrowser
from ctypes import wintypes
from importlib import import_module
from pathlib import Path
from typing import Annotated
from urllib.parse import quote, unquote, urlsplit
from urllib.request import urlopen
from fastapi import Body, FastAPI, Query
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware
import config as C
import history, lifetime, runs, services
from config import cfg, load_perms, local_path, memory_facts, project_of, save_memory, save_perms, save_settings
from history import compact_chat, delete_chat, select_chat, truncate_from, turns
from services import health, script_for, searxng_health, searxng_stop, searxng_up, start_model, stop_model

WEB = (
    C.HOME / "web" / "dist"
)  # the built UI (cd web; npm run build); npm run dev serves it with hot reload instead


def status():
    h, searx = health(), searxng_health()
    scripts = list(map(str, services.MODEL_SCRIPTS()))
    c = C.cfg()
    mode = c["mode"]
    if mode == "local" and h == "ready":
        with urlopen(C.LLM_URL.removesuffix("/v1") + "/props", timeout=5) as r:
            props = json.load(r)
    else:
        props = None
    running = None if mode != "local" else (
        services.CURRENT
        if h == "loading"
        else script_for(props["model_path"], scripts) or (services.CURRENT if services.CURRENT and services.unmatchable(services.CURRENT) else None)
        if h == "ready"
        else None
    )
    perms = C.read_json(C.PERMS)
    shell_mod = sys.modules.get("tools.shell")
    return {
        "models": scripts,
        "running": running,
        "health": h,
        "mode": mode,
        "router": {"enabled": bool(c["router"]["enabled"])},
        "n_ctx": props and props["default_generation_settings"]["n_ctx"],  # Local with a model running, else null
        "model": c["model"] or None,  # the selected id outside Local (Local: whatever the launcher runs, see running) and its provider, for the mode indicator
        "provider": None if mode == "local" else "lan" if mode == "lan" else next((m["provider"] for m in c["models"] if m["id"] == c["model"]), None),
        "effort": None if mode == "local" or not c["model"] else c["model_settings"].get(c["model"], {}).get("reasoning_effort"),
        "searxng": searx,
        "chat": history.CHAT,
        "active": runs.active(),
        "gpu": dict(services.GPU),
        "shots": runs.shots(),
        "roots": {"out": C.TMP.as_posix()},
        "secret": import_module("tools.guard").SECRET.pattern,  # the UI matches file names with the same rule (case-insensitive, whole name)
        "chats": history.chats(),
        "servers": [
            {
                "id": k,
                "command": v["command"],
                "cwd": v["cwd"],
                "running": v["proc"].poll() is None,
                "chat": v["chat"],
            }
            for k, v in (shell_mod.SERVERS.items() if shell_mod else ())
        ],
        "subagents": [{"id": n, "chat": s["chat"], "task": s["task"], "files": [p.as_posix() for p in s["files"]]} for n, s in list(runs.SUBS.items())],
        "projects": [
            {
                "path": d,
                "writable": d in perms,
                "trusted": bool(perms.get(d, {}).get("trust")),
            }
            for d in C.projects()
            if os.path.isdir(d)
        ],
    }


app = FastAPI()  # blocking endpoints are plain def (threadpool); only /api/run is async
app.add_middleware(
    TrustedHostMiddleware, allowed_hosts=C.allowed_hosts()
)  # loopback plus exact hosts from ALLOWED_HOSTS in ENV_FILE (see dispatch.BLOCKED)
app.mount(
    "/out", StaticFiles(directory=C.TMP, check_dir=False)
)  # the files of chats without a project (TMP/<chat>/…), for preview and download


@app.exception_handler(AssertionError)
async def refused(request, e):  # a route's assert reaches the page as {"error"} it can show, not a bare 500
    return JSONResponse({"error": str(e)}, status_code=400)


OWN = set(C.allowed_origins())  # the app, vite's dev server (web/vite.config.ts), and exact hosts from ALLOWED_HOSTS in ENV_FILE
_OWN_BYTES = frozenset(o.encode("latin-1") for o in OWN)
_CSP_HEADER = (b"content-security-policy", b"sandbox allow-scripts allow-forms allow-popups allow-modals allow-downloads")


class _SecurityMiddleware:  # pure ASGI, no BaseHTTPMiddleware per-request task groups. CSRF: any page in the browser can POST here (no-cors), a body-less one stops the model or quits the app; a sandboxed page sends origin "null", curl and run.sh none. Agent-made pages open in a tab: a CSP sandbox gives them an opaque origin, so their scripts can't call /api
    def __init__(self, asgi_app):
        self.app = asgi_app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        if scope["method"] != "GET":
            for k, v in scope["headers"]:
                if k == b"origin":
                    if v not in _OWN_BYTES:
                        resp = JSONResponse({"error": f"cross-origin {scope['method']} refused from {v.decode('latin-1')}"}, status_code=403)
                        return await resp(scope, receive, send)
                    break
        if scope["path"].startswith(("/out/", "/local/")):
            async def send_csp(msg):
                if msg["type"] == "http.response.start":
                    headers = list(msg.get("headers", ()))
                    headers.append(_CSP_HEADER)
                    msg = {**msg, "headers": headers}
                await send(msg)
            return await self.app(scope, receive, send_csp)
        return await self.app(scope, receive, send)


app.add_middleware(_SecurityMiddleware)


def servable(p):
    return p.is_file() and C.in_project(p) and not import_module("tools.guard").SECRET.fullmatch(p.name)


def unurl(rel):  # "C/Users/x/f.txt" (a /local/ URL after the prefix) -> C:/Users/x/f.txt
    assert len(rel) >= 2 and rel[1] == "/" and rel[0].isascii() and rel[0].isalpha(), f"not a file link: {rel}"
    return Path(f"{rel[0]}:{rel[1:]}").resolve()


@app.get("/local/{path:path}")
def local_file(
    path: str,
):  # any non-secret file inside a project (read_file reads those too)
    p = unurl(path)
    assert servable(p), f"not a servable file: {path}"
    return FileResponse(p)


# opening these runs them: the agent wrote them, maybe from web text, so a click only shows them in Explorer
# ponytail: a blocklist (the user wants HTML, PDF etc. in their default apps); an allowlist if odd handlers keep turning up
RUNS_ON_OPEN = {".py", ".pyw", ".pyz", ".bat", ".cmd", ".ps1", ".psm1", ".ps1xml", ".sh", ".exe", ".com", ".pif", ".msi", ".msp", ".mst", ".scr", ".vbs", ".vbe",
                ".js", ".jse", ".mjs", ".cjs", ".wsf", ".wsh", ".wsc", ".hta", ".lnk", ".url", ".reg", ".inf", ".jar", ".jnlp", ".cpl", ".msc", ".scf", ".chm",
                ".application", ".appref-ms", ".diagcab", ".settingcontent-ms", ".library-ms", ".docm", ".xlsm", ".pptm", ".rb", ".pl", ".ahk"}


@functools.cache
def _user32():  # lazy: only loaded when /api/open or /api/project/add runs; (user32, callback type of EnumWindows)
    u = ctypes.WinDLL("user32", use_last_error=True)
    u.GetForegroundWindow.restype = wintypes.HWND
    for f in (u.SetForegroundWindow, u.BringWindowToTop, u.IsWindowVisible):
        f.argtypes = [wintypes.HWND]
    u.GetWindowThreadProcessId.argtypes, u.GetClassNameW.argtypes = [wintypes.HWND, ctypes.c_void_p], [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    return u, ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)


def windows(cls, pid=None):  # the visible windows of a class now (of one process, if pid)
    u, ENUM = _user32()
    out, b, owner = set(), ctypes.create_unicode_buffer(16), wintypes.DWORD()
    u.EnumWindows(ENUM(lambda h, _: (u.IsWindowVisible(h) and u.GetClassNameW(h, b, 16) and b.value == cls and (pid is None or (u.GetWindowThreadProcessId(h, ctypes.byref(owner)), owner.value)[1] == pid) and out.add(h)) or True), 0)
    return out


def explorers():  # Explorer's folder windows open now
    return windows("CabinetWClass")


def to_front(find):  # the new window find() returns, brought to the front: Windows keeps a background process's new window behind the app the user just clicked, so this thread borrows that app's input queue to hand it the focus
    u = _user32()[0]
    for _ in range(50):  # ponytail: gives up after 5 s (Explorer reused a window, or none opened)
        if new := find():
            u.IsGUIThread(True)  # AttachThreadInput needs a message queue on this thread
            fg, me = u.GetWindowThreadProcessId(u.GetForegroundWindow(), None), ctypes.windll.kernel32.GetCurrentThreadId()
            u.AttachThreadInput(me, fg, True)
            u.SetForegroundWindow(h := new.pop())
            u.BringWindowToTop(h)
            u.AttachThreadInput(me, fg, False)
            return
        time.sleep(0.1)


@app.post("/api/open")
def api_open(url: str = Body(embed=True), reveal: bool = Body(False, embed=True)):  # a file or folder the UI links (/out/… or /local/…), opened by Windows with its default app (reveal: shown in Explorer instead, as the programs below always are)
    if url.startswith(("http://", "https://")):  # a web link in an answer: the default browser, not the Edge app window
        assert urlsplit(url).netloc, f"not a web link: {url}"
        webbrowser.open(url)
        return {"ok": True}
    kind, _, rel = url.removeprefix("/").partition("/")
    assert kind in ("out", "local"), f"not a file link: {url}"
    p = (C.TMP / unquote(rel) if kind == "out" else unurl(unquote(rel))).resolve()
    assert (p.is_relative_to(C.TMP) if kind == "out" else C.in_project(p)) and (p.is_dir() or (p.is_file() and (kind == "out" or servable(p)))), f"not a servable file or folder: {url}"  # a folder opens in Explorer
    before, explorer = explorers(), reveal is True or p.suffix.lower() in RUNS_ON_OPEN  # `is True`: a direct call (test_agent.py) that leaves reveal out gets the Body() default object, which is truthy
    if explorer:
        subprocess.Popen(f'explorer /select,"{p}"')
    else:
        os.startfile(p)
    if explorer or p.is_dir():  # a file opened by its default app comes up as it will
        threading.Thread(target=to_front, args=(lambda: explorers() - before,), daemon=True).start()
    return {"ok": True}


def workspace(project, chat):  # a chat's workspace folder: the project (a registered one), else its temp folder, created on first look
    root = Path(project).resolve() if project else C.chat_dir(chat)
    if not project:
        root.mkdir(parents=True, exist_ok=True)
    assert root.is_dir() and (C.in_project(root) or not project), f"not one of your projects: {project!r}"
    C.WORKDIR.set(root)  # routes run outside a run: local_path must admit this chat's folder
    return root


def _url_prefix(d: Path):  # URL prefix for files directly under folder d: the one spelling every list uses, because an open tab is matched by it
    if d.is_relative_to(C.TMP):
        rel = d.relative_to(C.TMP).as_posix()
        return "/out/" + ("" if rel == "." else quote(rel) + "/")
    return "/local/" + quote(d.as_posix().replace(":", "", 1)) + "/"


def _scan_files(root_dir, limit, ign, prune, secret_re, base_rel=""):  # first `limit` files in walk order: [(mtime, relative path, full path)]
    walk_files = import_module("tools.search").walk_files
    return [(os.stat(full).st_mtime, base_rel + rel, full.replace("\\", "/")) for rel, full in itertools.islice(walk_files(root_dir, ign, prune), limit) if not secret_re.fullmatch(rel.rpartition("/")[2])]


@app.get("/api/files")
def api_files(project: str = ""):  # the chat's workspace: its project folder, or its temp folder
    root = workspace(project, history.CHAT)
    root_posix = root.as_posix()
    cp, guard_mod, prune = import_module("tools.checkpoint"), import_module("tools.guard"), import_module("tools.search").PRUNE
    # ponytail: first 5000 files in walk order, newest 300 of those; an index if a project outgrows it
    fs = _scan_files(str(root), 5000, cp.ignored(root_posix), prune, guard_mod.SECRET)  # gitignored files are not the project's
    o = root / ".rienda/out"
    if o.is_dir():  # what the agent produced: PRUNE and .gitignore hide .rienda (its checkpoints stay hidden), but not its out/
        fs += _scan_files(str(o), 1000, frozenset(), prune, guard_mod.SECRET, ".rienda/out/")
    fs.sort(key=lambda x: x[0], reverse=True)
    prefix = _url_prefix(root)
    items = [
        {
            "name": rel,
            "path": full,
            "url": prefix + quote(rel),
        }
        for _, rel, full in fs[:300]
    ]
    if project:  # the panel's top 10: +N -M and the patch against the newest checkpoint, as Undo would revert
        ch = cp.changes(root_posix, [f["name"] for f in items[:10] if not f["name"].startswith(".rienda/")])  # git add refuses ignored files
        for f in items[:10]:
            if f["name"] in ch:
                f["adds"], f["dels"], f["diff"] = ch[f["name"]]
    return items


@app.get("/api/tree")
def api_tree(project: str = "", dir: str = ""):  # one folder of the workspace (the project, or the chat's temp folder), folders first: [{name (relative to the workspace), dir, url (files)}]; what /api/files leaves out (pruned, gitignored, secret-looking) is not listed here either
    root = workspace(project, history.CHAT)
    d = (root / dir).resolve()
    assert d.is_dir() and d.is_relative_to(root), f"not a folder of the workspace: {dir!r}"
    cp, guard_mod, prune = import_module("tools.checkpoint"), import_module("tools.guard"), import_module("tools.search").PRUNE
    pre, ro = "" if d == root else d.relative_to(root).as_posix() + "/", ".rienda/out/"
    inout = pre.startswith(ro)  # .rienda/out is the one part of .rienda that is listed
    ign = frozenset() if inout else cp.ignored(root.as_posix())
    assert not any(x in prune for x in pre.removeprefix(ro).split("/")) and not any(pre.startswith(i) for i in ign if i.endswith("/")), f"hidden folder: {dir!r}"  # asking for node_modules directly must not list what the tree hides
    out = [{"name": ".rienda/out", "dir": True}] * (d == root and (root / ".rienda/out").is_dir())
    url_pre, secret_re = _url_prefix(d), guard_mod.SECRET
    with os.scandir(d) as it:
        for e in it:
            name = e.name
            rel, isdir = pre + name, e.is_dir()
            if (isdir and (name in prune or rel + "/" in ign)) or (not isdir and (rel in ign or secret_re.fullmatch(name))):
                continue
            out.append({"name": rel, "dir": isdir} if isdir else {"name": rel, "dir": False, "url": url_pre + quote(name)})
    out.sort(key=lambda x: (not x["dir"], x["name"].lower()))
    return out[:500] + [{"name": pre + "...", "dir": False, "more": len(out) - 500}] * (len(out) > 500)  # ponytail: first 500 entries of a folder, then one note entry; paging if one ever has more


@app.get("/api/diff")
def api_diff(project: str, chat: str, path: str):  # one file against the chat's first checkpoint (the project before the chat's first change): {adds, dels, patch}; {} when the chat made no checkpoint or did not change this file
    root = Path(project).resolve()
    assert C.in_project(root) and root.is_dir(), f"not one of your projects: {project!r}"
    p = Path(path).resolve()
    guard_mod, cp = import_module("tools.guard"), import_module("tools.checkpoint")
    assert p.is_file() and p.is_relative_to(root) and not guard_mod.SECRET.fullmatch(p.name), f"not a file of the project: {path!r}"
    rel, ign = p.relative_to(root).as_posix(), cp.ignored(root.as_posix())
    if rel.startswith(".rienda/out/"):  # outputs, outside checkpoints: no diff
        return {}
    assert not any(rel == i or (i.endswith("/") and rel.startswith(i)) for i in ign), f"git ignores {rel}"  # the same files /api/files leaves out; git add refuses them
    base = cp.chat_base(root.as_posix(), chat)
    ch = cp.changes(root.as_posix(), [rel], base) if base else {}
    return dict(zip(("adds", "dels", "patch"), ch[rel])) if rel in ch else {}


@app.get("/api/status")
def api_status():
    now = time.monotonic()
    stale = now - services.SEEN[0] >= 10
    services.SEEN[0] = now  # wakes the GPU sampler
    if stale:
        services._GPU_WAKE.set()
    return status()


@app.get("/api/budget")
async def api_budget(chat: str, project: str | None = None, think: bool = False):  # what the next run starts with, same shape as a run's budget event; never a provider call
    return await import_module("loop").next_budget(chat, project or None, think,  # the UI sends "" for no project
        C.cfg()["mode"] == "local" and await asyncio.to_thread(health) == "ready")


@app.post("/api/rate")
def api_rate(turn: int = Body(embed=True), rating: int = Body(embed=True)):
    history.rate_turn(turn, rating)
    return {"ok": True}


@app.get("/api/search")
def api_search(q: str):
    return history.search(q)


@app.get("/api/shot")
def api_shot(chat: str):
    d = runs.SHOTS.get(chat)
    assert d and d["img"], "no screenshot yet"  # the UI only requests it after status reports a shot for the chat
    return Response(d["img"], media_type=d["mime"])


@app.get("/api/log")
def api_log(
    start: int = Query(alias="from"),
):  # bytes of C.LOG after offset; offset past the end = log was restarted
    try:
        with open(C.LOG, "rb") as f:
            size = os.fstat(f.fileno()).st_size
            if start == size:
                return {"text": "", "next": size, "reset": start == 0}
            start = 0 if start > size else start
            if start:
                f.seek(start)
            chunk = f.read()
    except FileNotFoundError:
        return {"text": "", "next": 0, "reset": True}
    return {
        "text": chunk.decode("utf-8", "replace"),
        "next": start + len(chunk),
        "reset": start == 0,
    }


@app.post("/api/chat")
def api_chat(id: str | None = Body(embed=True)):
    r = select_chat(id, live=bool(id) and runs.busy(id))
    return r | {"failed": history.last_failed(id) if id else None}  # a new chat may reuse the id of one that never got an answer


def kill_servers(chat):  # what a chat's agents started dies on its Stop, when it is emptied or deleted, and when the model is turned off; closing Rienda is lifetime's job
    if shell_mod := sys.modules.get("tools.shell"):
        shell_mod.stop_chat(chat)


def forget(chat):  # its turns, its name on the grants it made, its saved prompt cache (loop.slot) and its last shot
    kill_servers(chat)  # first: a process keeps its folder open
    delete_chat(chat)
    C.forget_grants(chat)
    runs.SHOTS.pop(chat, None)
    if loop_mod := sys.modules.get("loop"):  # chat ids are reused: a new chat must not continue a deleted one's messages
        loop_mod.HOT.pop(chat, None)
    for f in C.SLOTS.glob("*.bin"):  # names compared, never globbed: chat comes from the request (code scanning: path injection)
        if f.name.endswith(f"__{chat}.bin"): f.unlink()
    shutil.rmtree(C.chat_dir(chat), ignore_errors=True)  # a no-project chat's files (a project's .rienda/out stays)


def sweep_chat_dirs():  # startup: folders of chats that no longer exist (the app died before forget, or the DB was edited)
    try:
        entries = list(os.scandir(C.TMP))
    except FileNotFoundError:
        return
    if not entries:
        return
    alive = history.existing_chats()
    for e in entries:
        if e.name not in alive:  # not chats(): a chat whose turns are all compacted is unlisted but alive
            shutil.rmtree(e.path, ignore_errors=True)


@app.post("/api/chat/delete")
async def api_chat_delete(id: str = Body(embed=True)):  # a running chat is stopped first: a live run would save a turn or a ledger row and bring the chat back
    assert history._exists(id), f"unknown chat {id!r}"
    while runs.busy(id):
        assert id not in runs.LOCKS, "this chat is being compacted; wait for it to finish"
        await runs.stop(id)  # stop wakes a tick after the run ends: an api_run in that tick starts a new one
    forget(id)  # no await since the last busy check
    return {"ok": True}


@app.post("/api/chat/meta")
def api_chat_meta(id: str = Body(), pinned: bool | None = Body(None), title: str | None = Body(None), unread: bool | None = Body(None),
                  archived: bool | None = Body(None), project: str | None = Body(None)):  # the sidebar's per-chat menu and the composer's project chip; only the fields sent change
    assert project is None or not runs.busy(id), "chat is running; stop it first"  # the run's workdir is fixed; pin, rename, unread and archive are fine meanwhile
    history.set_meta(id, **{k: v for k, v in dict(pinned=pinned, title=title, unread=unread, archived=archived, project=project).items() if v is not None})
    return {"ok": True}


DIALOG = threading.Lock()


@app.post("/api/project/add")
def api_project_add():  # the sidebar's and composer's "Add project": Windows' folder dialog in a process of its own (Tk would block this one; it dies with Rienda), brought to the front; the chosen folder joins the list (not writable until the first "Always"). {path}: null when cancelled
    assert DIALOG.acquire(blocking=False), "a folder dialog is already open"
    try:
        p, job = lifetime.spawn([sys.executable, "-X", "utf8", "-c", 'import tkinter as t, tkinter.filedialog as d\nr = t.Tk(); r.withdraw(); r.attributes("-topmost", True)\nprint(d.askdirectory(parent=r, mustexist=True, title="Add project"))'],
                                stdout=subprocess.PIPE, text=True, encoding="utf-8")
        threading.Thread(target=to_front, args=(lambda: windows("#32770", p.pid),), daemon=True).start()
        out = p.communicate()[0].strip()
        lifetime.kill(job)
        assert p.returncode == 0, "the folder dialog failed"
    finally:
        DIALOG.release()
    return {"path": C.add_project(out) if out else None}


@app.post("/api/project/remove")
def api_project_remove(path: str = Body(embed=True)):
    C.remove_project(path)
    return {"ok": True}


@app.post("/api/chat/fork")
def api_chat_fork(id: str = Body(embed=True)):  # allowed during a run: it copies the saved turns only, which a run changes only when it finishes
    return {"chat": history.fork_chat(id)}


@app.post("/api/clear")
def api_clear(chat: str = Body(embed=True)):
    assert not runs.busy(chat), "chat is running; stop it first"
    forget(chat)
    if history.CHAT == chat:
        select_chat(None)
    return {"ok": True, "chat": history.CHAT}


@app.get("/api/runs")
def api_runs():  # the #runs page: every run, newest first, with its outcome
    return history.runs()


@app.get("/api/sources")
def api_sources():  # Settings > Search > Sources: the pages the agent read, across chats; days: how long the cache keeps them
    return {"days": C.cfg()["cache_days"], "pages": history.sources()}


@app.get("/api/checkpoints")
def api_checkpoints(project: str):  # the project page: its checkpoints (newest first) and its AGENT.md check with the newest result of it
    p = project_of(local_path(project))
    assert Path(p).is_dir(), f"no such project folder: {project}"
    cmd, last = import_module("tools.shell").check_command(p), C.read_json(C.CHECKS).get(p)
    return {"checkpoints": import_module("tools.checkpoint").listing(p), "check": {"cmd": cmd, "last": last if last and last["cmd"] == cmd else None}}


@app.post("/api/undo")
def api_undo(project: str = Body(embed=True), ref: str = Body(embed=True), chat: str | None = Body(None, embed=True)):  # the Undo button under a checkpoint line (chat: that chat must not run) and Restore on the project page (no chat: no run at all, any of them may be writing here)
    assert chat is None or not runs.busy(chat), "chat is running; stop it first"
    assert chat is not None or not runs.busy(), "a run is active; stop it first"
    return {"ok": True, "text": import_module("tools.checkpoint").undo(project, ref)}


@app.post("/api/comment")
def api_comment(project: str = Body(embed=True), path: str = Body(embed=True), line: int = Body(embed=True), expect: str = Body(embed=True), comment: str = Body(embed=True), chat: str = Body(embed=True)):  # the file pane's "+" on a line: a comment appended to that line. A project needs write access already (granted by a run's approval; this never grants it) and is snapshotted first, so Undo restores the file; a chat folder is free
    assert not runs.busy(chat), "chat is running; stop it first"
    p = Path(path).resolve()
    root = workspace(project, chat)
    assert p.is_relative_to(root), f"not a file of the workspace: {path!r}"
    assert not project or project in C.read_json(C.PERMS), f"{project} is not writable yet: let a chat write there first"

    def snapshot():  # after add_comment's checks, so a refused comment takes none (it would use a KEEP slot and could become the chat's baseline)
        C.RUN.set({"web": False, "checkpointed": set(), "chat": chat, "title": "Comment on " + p.name})
        import_module("tools.checkpoint").checkpoint(project)

    return {"ok": True, "text": import_module("tools.write").add_comment(p.as_posix(), line, expect, comment, snapshot if project else None)}


@app.post("/api/start")
def api_start(script: str = Body(embed=True)):
    start_model(script)
    return {"ok": True}


@app.post("/api/stop")
async def api_stop():
    if C.cfg()["mode"] == "local":  # the agents ran on it
        for chat in {*runs.RUNS, *(s["chat"] for s in getattr(sys.modules.get("tools.shell"), "SERVERS", {}).values())}:
            await runs.stop(chat)
            kill_servers(chat)
    return {"output": await asyncio.to_thread(stop_model)}


@app.post("/api/searxng/start")
def api_searxng_start():
    return {"output": searxng_up()}


@app.post("/api/searxng/stop")
def api_searxng_stop():
    return {"output": searxng_stop()}


@app.post("/api/route")
def api_route(task: str = Body(embed=True), chat: str | None = Body(None, embed=True)):  # classify prompt for active mode's Smart Router
    assert isinstance(task, str) and task.strip(), "task must not be empty"
    return import_module("router").decide(task, chat, C.cfg())


@app.post("/api/router/switch")
def api_router_switch(target: str = Body(embed=True)):  # switch active model within the current mode (Local: stop+start Strata; LAN/Remote: save model id)
    assert not runs.busy(), "a run is active; stop it first"
    c = C.cfg()
    rt_mod = import_module("router")
    avail = set(rt_mod.available_models(c))
    assert target in avail, f"target model not available in {c['mode']} mode: {target!r}"
    if c["mode"] == "local":
        switched = services.switch_model(target)
    else:
        switched = c["model"] != target
        if switched:
            save_settings({"model": target})
    return {"ok": True, "switched": switched, "target": target, "label": rt_mod.model_label(target)}


@app.post("/api/chat/handoff")
async def api_handoff(
    from_chat: str = Body(embed=True),
    target: str = Body(embed=True),
    project: str | None = Body(None, embed=True),
    switch: bool = Body(True, embed=True),
):  # summarize `from_chat` while outgoing model is still warm, create a new chat seeded with the handoff, and optionally switch to `target`
    assert not runs.busy(), "a run is active; stop it first"
    c = C.cfg()
    rt_mod = import_module("router")
    assert target in set(rt_mod.available_models(c)), f"target model not available in {c['mode']} mode: {target!r}"
    past = turns(from_chat)
    assert past, "no turns to hand off"
    llm_mod, loop_mod = import_module("llm"), import_module("loop")
    src_model = c["model"] or (rt_mod.model_label(rs) if (rs := services.running_script()) else "current")
    # fast-path: if the chat is already a single compacted/handoff summary, reuse it instantaneously without another LLM pass
    if len(past) == 1 and past[0]["answer"].startswith(("[Earlier conversation compacted]", "[Handoff from chat #")):
        summary = past[0]["answer"].split("\n", 1)[1].strip() if "\n" in past[0]["answer"] else past[0]["answer"]
    else:
        text = (
            "[Create a concise handoff note for a specialist model taking over in a fresh session: "
            "state the goal, files created or edited, key decisions, and what needs to be addressed next.]\n\n"
            + "\n\n".join(
                f"Q: {t['question']}\nA: {t['answer']}"
                + ("\ntools: " + ", ".join(c_["function"]["name"] for m in t.get("msgs", []) for c_ in m.get("tool_calls") or []) if t.get("msgs") else "")
                for t in past
            )
        )
        try:
            a = llm_mod.active()
            src_model = a["model"]
            async with llm_mod.client(a) as cl:
                summary = await loop_mod.summarize(cl, a, text)
        except llm_mod.ProviderError as e:
            raise AssertionError(str(e)) from None
        except Exception as e:
            if llm_mod.is_connection_error(e):
                raise AssertionError(llm_mod.UNREACHABLE) from None
            raise
    src_proj = project or history.chat_project(from_chat)
    tgt_label = rt_mod.model_label(target)
    src_title = history.chat_title(from_chat) or f"Chat {from_chat}"
    new_chat = history.handoff_chat(
        from_chat,
        f"[Handoff from chat #{from_chat} ({src_model} → {tgt_label})]\n{summary}",
        title=f"{src_title} · {tgt_label}",
        project=src_proj,
    )
    if switch is True:
        if c["mode"] == "local":
            await asyncio.to_thread(services.switch_model, target)
        elif c["model"] != target:
            save_settings({"model": target})
    select_chat(new_chat)
    return {"ok": True, "chat": new_chat, "pairs": turns(new_chat), "project": src_proj, "target": target, "label": tgt_label}


@app.post("/api/router/feedback")
def api_router_feedback(
    task: str = Body(embed=True),
    predicted: str = Body(embed=True),
    chosen: str = Body(embed=True),
    accepted: bool = Body(embed=True),
):
    n = import_module("router").record_feedback(task, predicted, chosen, accepted)
    return {"ok": True, "feedback_count": n}


@app.post("/api/router/train")
def api_router_train():
    return {"ok": True, **import_module("router").train(C.cfg())}


@app.post("/api/run")
async def api_run(
    task: str = Body(embed=True),
    think: bool = Body(embed=True),
    chat: str = Body(embed=True),
    project: str | None = Body(None, embed=True),
    auto: bool = Body(False, embed=True),
):
    if chat in runs.LOCKS:  # the page queues the message
        return JSONResponse({"error": "this chat is being compacted"}, status_code=423)
    if runs.busy(chat):  # already running: the page attaches instead
        return JSONResponse({"active": True}, status_code=409)

    t0 = time.monotonic()  # a failed or stopped run's ledger row keeps how long it ran

    async def work(r):
        llm_mod = import_module("llm")
        try:
            run_fn = import_module("loop").run  # inside: a failed loop import gets its run_failed row too
            past = turns(chat)
            first = not past
            answer, trace, stats, msgs = await run_fn(
                task,
                think,
                past,
                lambda e: runs.emit(chat, e),
                project,
                chat=chat,
                live=runs.live(chat),
                control=r.control,
            )
            turn = history._insert(chat, task, answer, trace, stats, msgs, web=C.RUN.get()["web"], outcome="forced" if stats["forced"] else "done")  # web: what the run really read (curl, recall and subagents too), not guessed from tool names
            if first and project:  # the project sticks to the chat from its first turn
                history.set_meta(chat, project=project)
            runs.finish(
                chat,
                {
                    "type": "done",
                    "turn": turn,  # its id, for /api/rate
                    "answer": answer,
                    "trace": trace,
                    "chat": chat,
                    "stats": stats,
                },
            )
            if len(task) + len(answer) >= history.MIN_VEC_CHARS:  # embed off the event loop so "done" arrives immediately
                threading.Thread(target=history.index_new, daemon=True).start()
        except (
            Exception
        ) as e:  # report the failure to the page instead of killing the server
            while isinstance(
                e, BaseExceptionGroup
            ):  # anyio wraps the real error; show the innermost one
                e = e.exceptions[0]
            msg = str(e) if isinstance(e, llm_mod.ProviderError) else f"{type(e).__name__}: {e}"  # a provider's answer is the message itself, without the exception's name
            if llm_mod.is_connection_error(e):
                msg += " — " + llm_mod.UNREACHABLE
            print(f"= ERROR: {msg}", file=sys.stderr)
            k = llm_mod.kind(e)
            runs.finish(chat, {"type": "error", "error": msg, "kind": k})  # the page hears it first: a failing ledger write must not hold the error back
            history.run_failed(chat, task, "error", msg, round(time.monotonic() - t0), k)

    def stopped():  # once its subagents have ended too, so none starts anything after this
        kill_servers(chat)
        history.run_failed(chat, task, "stopped", "", round(time.monotonic() - t0))

    s = runs.start(chat, task, work, stopped, project, auto=auto is True)
    return StreamingResponse(s, media_type="text/event-stream")


@app.post("/api/attach")
async def api_attach(chat: str = Body(embed=True)):
    if chat not in runs.RUNS:
        return Response(media_type="text/event-stream")  # no active run: the page falls back to the saved history
    return StreamingResponse(runs.stream(chat, True), media_type="text/event-stream")


@app.post("/api/steer")
async def api_steer(  # async: mutates the control dict on the event-loop thread, like the run
    chat: str = Body(embed=True),
    message: str | None = Body(None, embed=True),
    answer_now: bool = Body(False, embed=True),
    auto: bool | None = Body(None, embed=True),
):
    if not runs.steer(chat, message, answer_now, auto=auto if isinstance(auto, bool) else None):
        return {"ok": False, "error": "no active run for this chat"}
    return {"ok": True}


@app.post("/api/chat/truncate")
def api_truncate(chat: str = Body(), turn: int = Body()):
    assert not runs.busy(chat), "a run is active; stop it first"
    pairs = truncate_from(chat, turn)
    import_module("loop").HOT.pop(chat, None)
    return {"ok": True, "pairs": pairs}


@app.post("/api/compact")
async def api_compact(chat: str = Body(embed=True)):  # manual /compact: summarize older turns, keep the last 2 verbatim
    keep = 2
    if runs.busy(chat):
        return {"ok": False, "error": "a run is active; stop it first"}
    runs.LOCKS.add(chat)  # no await since the check: a turn saved meanwhile would be compacted without being in the summary
    try:
        return await _compact(chat, keep)
    finally:
        runs.LOCKS.remove(chat)


async def _compact(chat, keep):
    past = turns(chat)
    if not past:
        return {"ok": False, "error": "not enough history to compact"}
    eff_keep = keep if len(past) > keep + 1 else 0
    old = past[:-eff_keep] if eff_keep else past
    text = "\n\n".join(
        f"Q: {t['question']}\nA: {t['answer']}"
        + ("\ntools: " + ", ".join(c["function"]["name"] for m in t.get("msgs", []) for c in m.get("tool_calls") or []) if t.get("msgs") else "")
        for t in old
    )
    llm_mod, loop_mod = import_module("llm"), import_module("loop")
    try:
        a = llm_mod.active()
        async with llm_mod.client(a) as cl:
            summary = await loop_mod.summarize(cl, a, text)
    except llm_mod.ProviderError as e:
        return {"ok": False, "error": str(e)}
    except Exception as e:
        if llm_mod.is_connection_error(e):
            return {"ok": False, "error": llm_mod.UNREACHABLE}
        raise
    compact_chat(chat, "[Earlier conversation compacted]\n" + summary, eff_keep)  # old turns stay searchable
    loop_mod.HOT.pop(chat, None)  # drop cached pre-compact prompt prefix so next turn uses the summary
    tok = lambda ps: asyncio.to_thread(
        llm_mod.text_tokens,
        a,
        "".join(p["question"] + p["answer"] + "".join(str(m.get("content") or "") for m in p.get("msgs", [])) for p in ps),
    )
    after = turns(chat)
    return {"ok": True, "pairs": after, "before": await tok(past), "after": await tok(after)}


@app.post("/api/upload")
def api_upload(name: str = Body(embed=True), content: str = Body(embed=True), project: str = Body("", embed=True), chat: Annotated[str, Body(embed=True)] = ""):
    # text files only (the browser reads them as text); saved where the agent's read_file can reach them: the project's .rienda/out, or the chat's temp folder
    root = workspace(project, chat or history.CHAT)
    if project:
        C.rienda_dir(root)
    p = root / ("attachments" if not project else ".rienda/out/attachments") / Path(name).name
    p.parent.mkdir(parents=True, exist_ok=True)
    data, first, n = content.encode("utf-8"), p, 2
    while p.exists() and p.read_bytes() != data:  # another file with this name stays; the same file again is reused
        p, n = first.with_name(f"{first.stem} ({n}){first.suffix}"), n + 1
    p.write_bytes(data)
    return {"path": p.as_posix()}


@app.post("/api/confirm")
async def api_confirm(
    id: str = Body(embed=True), choice: str = Body(embed=True)
):  # async: resolves a future on the event loop
    pending = import_module("tools.guard").PENDING
    assert id in pending, "this approval is no longer pending"
    fut, options = pending[id]
    if options is None:  # ask_question accepts any non-empty reply
        choice = choice.strip()
        assert choice, "reply must not be empty"
    else:
        assert choice in options, f"choice must be one of {list(options)}"
    fut.set_result(choice)
    return {"ok": True}


@app.post("/api/server/stop")
def api_server_stop(id: str = Body(embed=True)):
    return {"output": import_module("tools.shell").stop_server(id)}


@app.post("/api/subagent/stop")
async def api_subagent_stop(id: int = Body(embed=True)):  # async: Task.cancel must run on the event loop thread
    runs.kill_sub(id)
    runs.SUBS[id]["control"]["inject"].append(f"[subagent {id} stopped by the user]")
    return {"ok": True}


@app.get("/api/settings")
def api_settings():  # everything the Settings view edits
    c, llm_mod, r = cfg(), import_module("llm"), cfg("remote")
    return {
        "memory": memory_facts(),
        "permissions": load_perms(),
        "agent": c,
        "defaults": C.defaults(c["mode"]),
        "keys": {k: bool(C.ENV.get(k)) for k in C.keys()},  # set or not, never the value
        "providers": [{"id": i, "name": p["name"], "url": p["url"], "key": p["key"], "builtin": i in C.REMOTE_PROVIDERS, "window": i in llm_mod.WINDOWED}  # Remote's providers, the one list the page shows
                      for i in C.remote_providers(c) for p in [llm_mod.provider(i, c)]],
        "remote": {k: r[k] for k in ("model", "models", "model_settings")},  # Settings › Providers edits them in any mode
        "presets": C.PRESETS, "efforts": C.EFFORTS,
        "router_info": import_module("router").info(c),
        "lan_url": C.ENV.get("LAN_URL", ""),  # a URL, not a secret: shown and editable. LAN_API_KEY and the API keys are never returned
        "paths": {"Chats, settings and logs": C.ETC.as_posix(), "Files of chats without a project": C.TMP.as_posix(), "Prompt cache": C.SLOTS.as_posix()},
    }


@app.get("/api/models")
def api_models():  # the active mode's models, for the picker: {"mode", "model": the selected id or null, "models": [...]}. Local: {"id": launch script}. LAN: the server's ids, {"id", "context"} (null until set in Settings). Remote: the saved list, {"id", "provider", "context" (its own, else the cached window, else null), "key_missing"}
    c = C.cfg()
    if c["mode"] == "local":
        models = [{"id": str(s)} for s in services.MODEL_SCRIPTS()]
    elif c["mode"] == "lan":
        llm_mod = import_module("llm")
        ctx = {m["id"]: m["context"] for m in c["models"]}
        models = [{"id": i, "context": ctx.get(i)} for i in llm_mod.get_models(llm_mod.endpoint("lan"))]
    else:  # the window is cached by Test and runs: no network call here
        llm_mod = import_module("llm")
        ctx = lambda m: c["model_settings"].get(m["id"], {}).get("context") or llm_mod.WINDOWS.get((m["provider"], m["id"]))
        models = [m | {"context": ctx(m), "key_missing": not C.ENV.get(C.key_name(m["provider"]))} for m in c["models"]]  # key_name: no lookup, so a provider removed by hand can't break the list
    return {"mode": c["mode"], "model": c["model"] or None, "models": models}


@app.post("/api/models/fetch")
def api_models_fetch(provider: str = Body(embed=True)):  # "Fetch from provider": the ids one provider lists, to pick from. Reads only: the list in settings changes when the page saves it
    assert provider in (ids := C.remote_providers()), f"provider must be one of {ids}"
    llm_mod = import_module("llm")
    return {"provider": provider, "ids": llm_mod.get_models(llm_mod.endpoint(provider))}


async def test_model():  # LAN and Remote: a 16-token reply through the client; model, context, latency and tok/s from the reported usage (left out when the server reports none)
    llm_mod = import_module("llm")
    usage, t = {}, time.monotonic()
    try:
        a = llm_mod.active()  # inside: its window lookup can raise the provider's own error
        async with llm_mod.client(a) as cl:
            await llm_mod.complete(cl, a, [{"role": "user", "content": "Say hi."}], usage=usage, max_tokens=16)
    except llm_mod.ProviderError as e:  # the provider's message, shown as the page's {"error"}
        raise AssertionError(str(e)) from None
    except Exception as e:
        if llm_mod.is_connection_error(e):
            raise AssertionError(f"can't reach {a['url']}") from None
        raise
    dt = time.monotonic() - t
    return f"{a['model']} · {a['context']:,} context · {round(dt * 1000)} ms" + (f" · {usage['completion'] / dt:.0f} tok/s" if usage.get("completion") else "")


@app.post("/api/test")
def api_test(what: str = Body(embed=True)):  # Settings' Test buttons: a one-line report, or the failure as {"error"}
    assert what in ("model", "search"), "what must be model or search"
    if what == "search":
        t = time.monotonic()
        data = import_module("tools.web").searx("test")
        ms = round((time.monotonic() - t) * 1000)
        down = ", ".join(n for n, _ in data.get("unresponsive_engines", []))
        return {"text": f"{len(data['results'])} results in {ms} ms" + (f"; failing: {down}" if down else "")}
    local = C.cfg()["mode"] == "local"
    assert not local or health() == "ready", "Model server isn't running: start a model first"
    assert not runs.busy(), "busy with a run: try again when it finishes"
    if not local:
        return {"text": asyncio.run(test_model())}
    with urlopen(C.LLM_URL.removesuffix("/v1") + "/props", timeout=5) as resp:
        props = json.load(resp)
    r = import_module("llm").post("/v1/chat/completions", {"messages": [{"role": "user", "content": "Say hi."}], "max_tokens": 16, "chat_template_kwargs": {"enable_thinking": False}})
    return {"text": f"{Path(props['model_path']).name} · {props['default_generation_settings']['n_ctx']:,} context · {r['timings']['predicted_per_second']:.0f} tok/s"}


@app.get("/api/memory")
def api_memory(project: str = ""):  # the Run tab's Memory card: each fact with what it costs every prompt (exact on Local while its server is up, else an estimate), the notes (free until recalled) and the project's AGENT.md (read-only)
    c, facts = C.cfg(), memory_facts()
    texts = [f"- {f}\n" for f in facts]
    if project:
        root = Path(project).resolve()
        assert C.in_project(root) and root.is_dir(), f"not one of your projects: {project!r}"
        if (root / "AGENT.md").exists():  # a project without one has no cost to show (it was read first: a 500 hid the whole card)
            texts.append((root / "AGENT.md").read_text("utf-8"))
    llm_mod = import_module("llm")
    exact = c["mode"] == "local"
    if exact:
        try:
            n = [llm_mod.tokens(t) for t in texts]
        except OSError:  # no model server up: an estimate still shows the cost
            exact = False
    if not exact:
        n = [llm_mod.estimate(llm_mod.known(c, False), len(t)) for t in texts]  # Local stopped: the GGUF stem is unknown, so the start ratio
    return {"use": c["use_memory"], "exact": exact, "facts": [{"text": f, "tokens": k} for f, k in zip(facts, n)], "notes": [x["title"] for x in C.memory_notes()], "agent": n[len(facts)] if len(n) > len(facts) else None}


@app.post("/api/memory/add")
def api_memory_add(text: str = Body(embed=True)):  # as the agent's remember: a long or multi-line text becomes a note
    return {"text": import_module("tools.write").remember(text)}


@app.post("/api/memory/remove")
def api_memory_remove(text: str = Body(embed=True)):  # by text, not position: a run's remember may have changed the list since the card loaded
    facts = memory_facts()
    assert text in facts, f"no such fact: {text!r}"
    facts.remove(text)
    save_memory(facts)
    return {"ok": True}


@app.post("/api/memory/note")
def api_memory_note(text: str = Body(embed=True)):  # Move to notes: out of every prompt, still found by recall
    return {"title": C.move_fact_to_notes(text)}


@app.post("/api/settings")
def api_settings_save(
    memory: list[str] | None = Body(None),
    permissions: dict | None = Body(None),
    agent: dict | None = Body(None),
    remote: Annotated[dict | None, Body()] = None,  # Remote's own settings, whatever mode is active (Settings › Providers: each provider's models)
):
    if memory is not None:  # each part is optional: the page saves one section at a time
        save_memory(memory)
    if permissions is not None:
        save_perms(permissions)
    if agent is not None:
        save_settings(agent)
    if remote is not None:
        save_settings(remote, "remote")
    return {"ok": True}


@app.post("/api/keys")
def api_keys(name: str = Body(embed=True), value: str = Body(embed=True)):  # set, replace or ("") remove one key of .env; answers set-or-not only
    C.set_key(name, value)
    return {name: bool(C.ENV.get(name))}


@app.post("/api/cancel")
async def api_cancel(chat: str = Body(embed=True)):  # async: Task.cancel must run on the event loop thread. Closing run()'s contexts aborts the llama-server stream
    return {"cancelled": runs.cancel(chat)}


def life(msg):  # lifecycle line in etc/agent.log: when this process started, was asked to quit, stopped serving
    print(f"{time.strftime('%Y-%m-%d %H:%M:%S')} pid {os.getpid()}: {msg}", file=sys.stderr, flush=True)


@app.post("/api/quit")
def api_quit():  # run.sh calls this when the app window closes: uvicorn's Ctrl+C path; the process ending kills what it started (lifetime.py)
    life(f"quit requested, {len(runs.RUNS)} run(s) active")
    signal.raise_signal(signal.SIGINT)
    return {"ok": True}


app.mount(
    "/", StaticFiles(directory=WEB, html=True), name="web"
)  # last: every route above wins over it


if __name__ == "__main__":
    import uvicorn
    C.ETC.mkdir(exist_ok=True)
    lifetime.bind()  # first: everything started from here on dies with this process
    C.TMP.mkdir(parents=True, exist_ok=True)
    for id in history.expired_chats():
        forget(id)
        life(f"deleted chat {id}: unused for {C.EXPIRE_DAYS} days")
    sweep_chat_dirs()
    shutil.rmtree(
        Path(tempfile.gettempdir()) / "agent-playwright", ignore_errors=True
    )  # last session's screenshots and logs
    for old in Path(tempfile.gettempdir()).glob("agent-server-*.log"):
        old.unlink(missing_ok=True)
    history.CHAT = next((c["id"] for c in history.chats()), "1")  # resume the newest chat
    threading.Thread(target=services.gpu_loop, daemon=True).start()
    threading.Thread(target=lambda: import_module("tools.checkpoint").expire(history.pinned_chats(), life), daemon=True).start()
    threading.Thread(target=history.index_vectors, daemon=True).start()  # embed turns stored before vector search (or while it was down)
    life(f"start http://127.0.0.1:{C.PORT}")
    uvicorn.run(
        app, host="127.0.0.1", port=C.PORT, log_level="warning", timeout_graceful_shutdown=5
    )  # warning: keep run()'s tool-call lines readable; 5 s: an open run stream can't keep the process alive after quit
    life("stopped serving, exiting")
