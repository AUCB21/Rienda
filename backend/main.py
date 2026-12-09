r"""Local LLM agent: web UI + API. Browses via Playwright MCP, works in C:/Projects, starts/stops model servers.
usage: ./run.sh, or .venv\Scripts\python backend\main.py   ->   http://127.0.0.1:8000"""

import asyncio, itertools, json, os, re, shutil, signal, subprocess, sys, tempfile, threading, time, webbrowser
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import quote, unquote, urlsplit
from urllib.request import urlopen
import uvicorn
from fastapi import Body, FastAPI, Query
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware
import config as C
import dispatch, history, lifetime, llm, loop, services
from openai import APIConnectionError
from config import cfg, load_perms, local_path, memory_facts, project_of, save_memory, save_perms, save_settings
from history import add_to_history, compact_chat, delete_chat, select_chat, turns
from loop import run
from services import health, script_for, searxng_health, searxng_stop, searxng_up, start_model, stop_model
from tools import guard, shell
from tools.checkpoint import changes, chat_base, checkpoint, ignored, listing, undo
from tools.search import PRUNE, walk
from tools.web import searx
from tools.shell import stop_command
from tools.write import add_comment, remember

WEB = (
    C.HOME / "web" / "dist"
)  # the built UI (cd web; npm run build); npm run dev serves it with hot reload instead


def status():
    with ThreadPoolExecutor() as ex:  # a closed port costs its whole timeout: probe both at once
        h, searx = ex.map(lambda probe: probe(), (health, searxng_health))
    scripts = list(map(str, services.MODEL_SCRIPTS()))
    c = cfg()
    mode = c["mode"]
    props = json.load(urlopen(C.LLM_URL.removesuffix("/v1") + "/props", timeout=5)) if mode == "local" and h == "ready" else None
    running = None if mode != "local" else (
        services.CURRENT
        if h == "loading"
        else script_for(props["model_path"], scripts)
        if h == "ready"
        else None
    )
    perms = load_perms()
    return {
        "models": scripts,
        "running": running,
        "health": h,
        "mode": mode,
        "n_ctx": props and props["default_generation_settings"]["n_ctx"],  # Local with a model running, else null
        "model": c["model"] or None,  # the selected id outside Local (Local: whatever the launcher runs, see running) and its provider, for the mode indicator
        "provider": None if mode == "local" else "lan" if mode == "lan" else next((m["provider"] for m in c["models"] if m["id"] == c["model"]), None),
        "searxng": searx,
        "chat": history.CHAT,
        "active": [{"chat": c, "task": r["task"]} for c, r in RUNS.items() if not r["done"]],
        "gpu": dict(services.GPU),
        "shot": dispatch.LIVE["v"],
        "url": dispatch.LIVE["url"],
        "roots": {"out": C.OUT.as_posix(), "local": C.LOCAL.as_posix()},
        "chats": history.chats(),
        "servers": [
            {
                "id": k,
                "command": v["command"],
                "cwd": v["cwd"],
                "running": v["proc"].poll() is None,
            }
            for k, v in shell.SERVERS.items()
        ],
        "projects": [
            {
                "path": d.as_posix(),
                "writable": d.as_posix() in perms,
                "trusted": bool(perms.get(d.as_posix(), {}).get("trust")),
            }
            for d in sorted(C.LOCAL.iterdir())
            if d.is_dir() and d.name[0] != "."
        ],
    }


app = FastAPI()  # blocking endpoints are plain def (threadpool); only /api/run is async
app.add_middleware(
    TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"]
)  # no DNS names pointing at 127.0.0.1 (see BLOCKED)
app.mount(
    "/out", StaticFiles(directory=C.OUT, check_dir=False)
)  # generated files, for preview and download


@app.exception_handler(AssertionError)
async def refused(request, e):  # a route's assert reaches the page as {"error"} it can show, not a bare 500
    return JSONResponse({"error": str(e)}, status_code=400)


OWN = {f"http://{h}:{p}" for h in ("127.0.0.1", "localhost") for p in (C.PORT, 5199)}  # the app and vite's dev server (web/vite.config.ts)


@app.middleware("http")
async def same_origin(request, call_next):  # CSRF: any page in the browser can POST here (no-cors); a body-less one stops the model or quits the app
    o = request.headers.get("origin")
    if request.method != "GET" and o is not None and o not in OWN:  # a sandboxed page sends "null"; curl and run.sh send none
        return JSONResponse({"error": f"cross-origin {request.method} refused from {o}"}, status_code=403)
    return await call_next(request)


@app.middleware("http")
async def sandbox_files(request, call_next):  # agent-made pages open in a tab: an opaque origin, so their scripts can't call /api
    r = await call_next(request)
    if request.url.path.startswith(("/out/", "/local/")):
        r.headers["Content-Security-Policy"] = "sandbox allow-scripts allow-forms allow-popups allow-modals allow-downloads"
    return r


def servable(p):
    return p.is_file() and p.is_relative_to(C.LOCAL) and not guard.SECRET.fullmatch(p.name)


@app.get("/local/{path:path}")
def local_file(
    path: str,
):  # any non-secret file under C:/Projects (read_file reads those too)
    p = (C.LOCAL / path).resolve()
    assert servable(p), f"not a servable file: {path}"
    return FileResponse(p)


# opening these runs them: the agent wrote them, maybe from web text, so a click only shows them in Explorer
# ponytail: a blocklist (the user wants HTML, PDF etc. in their default apps); an allowlist if odd handlers keep turning up
RUNS_ON_OPEN = {".py", ".pyw", ".pyz", ".bat", ".cmd", ".ps1", ".psm1", ".ps1xml", ".sh", ".exe", ".com", ".pif", ".msi", ".msp", ".mst", ".scr", ".vbs", ".vbe",
                ".js", ".jse", ".mjs", ".cjs", ".wsf", ".wsh", ".wsc", ".hta", ".lnk", ".url", ".reg", ".inf", ".jar", ".jnlp", ".cpl", ".msc", ".scf", ".chm",
                ".application", ".appref-ms", ".diagcab", ".settingcontent-ms", ".library-ms", ".docm", ".xlsm", ".pptm", ".rb", ".pl", ".ahk"}


@app.post("/api/open")
def api_open(url: str = Body(embed=True), reveal: bool = Body(False, embed=True)):  # a file or folder the UI links (/out/… or /local/…), opened by Windows with its default app (reveal: shown in Explorer instead, as the programs below always are)
    if url.startswith(("http://", "https://")):  # a web link in an answer: the default browser, not the Edge app window
        assert urlsplit(url).netloc, f"not a web link: {url}"
        webbrowser.open(url)
        return {"ok": True}
    kind, _, rel = url.removeprefix("/").partition("/")
    assert kind in ("out", "local"), f"not a file link: {url}"
    p = ((C.OUT if kind == "out" else C.LOCAL) / unquote(rel)).resolve()
    root = (C.OUT if kind == "out" else C.LOCAL).resolve()
    assert (p.is_dir() and p.is_relative_to(root)) or (p.is_file() and (p.is_relative_to(root) if kind == "out" else servable(p))), f"not a servable file or folder: {url}"  # a folder opens in Explorer
    if reveal is True or p.suffix.lower() in RUNS_ON_OPEN:  # `is True`: a direct call (test_agent.py) that leaves reveal out gets the Body() default object, which is truthy
        subprocess.Popen(f'explorer /select,"{p}"')
    else:
        os.startfile(p)
    return {"ok": True}


def file_url(p: Path):  # where a file of out/ or a project is served: the one spelling every list uses, because an open tab is matched by it
    return "/out/" + quote(p.relative_to(C.OUT).as_posix()) if p.is_relative_to(C.OUT) else "/local/" + quote(p.relative_to(C.LOCAL).as_posix())


@app.get("/api/files")
def api_files(project: str = ""):  # the chat's workspace: its project folder, or out/
    root = Path(project).resolve() if project else C.OUT
    assert root.is_relative_to(C.LOCAL) and root.is_dir(), f"not a folder under {C.LOCAL}: {project!r}"
    # ponytail: first 5000 files in walk order, newest 300 of those; an index if a project outgrows it
    fs = [p for _, p in itertools.islice(walk(root.as_posix(), "*", ignored(root.as_posix())), 5000) if not guard.SECRET.fullmatch(p.name)]  # gitignored files are not the project's
    fs.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    items = [
        {
            "name": p.relative_to(root).as_posix(),
            "path": p.as_posix(),
            "url": file_url(p),
        }
        for p in fs[:300]
    ]
    if project:  # the panel's top 10: +N -M and the patch against the newest checkpoint, as Undo would revert
        ch = changes(root.as_posix(), [f["name"] for f in items[:10]])
        for f in items[:10]:
            if f["name"] in ch:
                f["adds"], f["dels"], f["diff"] = ch[f["name"]]
    return items


@app.get("/api/tree")
def api_tree(project: str = "", dir: str = ""):  # one folder of the workspace (the project, or out/), folders first: [{name (relative to the workspace), dir, url (files)}]; what /api/files leaves out (pruned, gitignored, secret-looking) is not listed here either
    root = Path(project).resolve() if project else C.OUT
    assert root.is_relative_to(C.LOCAL) and root.is_dir(), f"not a folder under {C.LOCAL}: {project!r}"
    d = (root / dir).resolve()
    assert d.is_dir() and d.is_relative_to(root), f"not a folder of the workspace: {dir!r}"
    ign, pre = ignored(root.as_posix()), "" if d == root else d.relative_to(root).as_posix() + "/"
    assert not any(x in PRUNE for x in pre.split("/")) and not any(pre.startswith(i) for i in ign if i.endswith("/")), f"hidden folder: {dir!r}"  # asking for node_modules directly must not list what the tree hides
    out = []
    with os.scandir(d) as it:
        for e in it:
            rel, isdir = pre + e.name, e.is_dir()
            if (isdir and (e.name in PRUNE or rel + "/" in ign)) or (not isdir and (rel in ign or guard.SECRET.fullmatch(e.name))):
                continue
            out.append({"name": rel, "dir": isdir} | ({} if isdir else {"url": file_url(Path(e.path))}))
    out.sort(key=lambda x: (not x["dir"], x["name"].lower()))
    return out[:500] + [{"name": pre + "...", "dir": False, "more": len(out) - 500}] * (len(out) > 500)  # ponytail: first 500 entries of a folder, then one note entry; paging if one ever has more


@app.get("/api/diff")
def api_diff(project: str, chat: str, path: str):  # one file against the chat's first checkpoint (the project before the chat's first change): {adds, dels, patch}; {} when the chat made no checkpoint or did not change this file
    root = Path(project).resolve()
    assert root.is_relative_to(C.LOCAL) and root.is_dir(), f"not a folder under {C.LOCAL}: {project!r}"
    p = Path(path).resolve()
    assert p.is_file() and p.is_relative_to(root) and not guard.SECRET.fullmatch(p.name), f"not a file of the project: {path!r}"
    rel, ign = p.relative_to(root).as_posix(), ignored(root.as_posix())
    assert not any(rel == i or (i.endswith("/") and rel.startswith(i)) for i in ign), f"git ignores {rel}"  # the same files /api/files leaves out; git add refuses them
    base = chat_base(root.as_posix(), chat)
    ch = changes(root.as_posix(), [rel], base) if base else {}
    return dict(zip(("adds", "dels", "patch"), ch[rel])) if rel in ch else {}


@app.get("/api/status")
def api_status():
    services.SEEN[0] = time.monotonic()  # wakes the GPU sampler
    return status()


@app.get("/api/budget")
async def api_budget(chat: str, project: str | None = None, think: bool = False):  # what the next run starts with, same shape as a run's budget event; never a provider call
    return await loop.next_budget(chat, project, think, cfg()["mode"] == "local" and await asyncio.to_thread(health) == "ready")


@app.post("/api/rate")
def api_rate(turn: int = Body(embed=True), rating: int = Body(embed=True)):
    history.rate_turn(turn, rating)
    return {"ok": True}


@app.get("/api/search")
def api_search(q: str):
    return history.search(q)


@app.get("/api/shot")
def api_shot():
    assert dispatch.LIVE["img"], (
        "no screenshot yet"
    )  # ponytail: surfaces as 500; the UI only requests it after status reports shot > 0
    return Response(dispatch.LIVE["img"], media_type=dispatch.LIVE["mime"])


@app.get("/api/log")
def api_log(
    start: int = Query(alias="from"),
):  # bytes of C.LOG after offset; offset past the end = log was restarted
    data = C.LOG.read_bytes() if C.LOG.exists() else b""
    start = 0 if start > len(data) else start
    return {
        "text": data[start:].decode("utf-8", "replace"),
        "next": len(data),
        "reset": start == 0,
    }


@app.post("/api/chat")
def api_chat(id: str | None = Body(embed=True)):
    return select_chat(id)


def forget(chat):  # its turns and its saved prompt cache (loop.slot)
    delete_chat(chat)
    for f in C.SLOTS.glob(f"*__{chat}.bin"): f.unlink()


@app.post("/api/chat/delete")
def api_chat_delete(id: str = Body(embed=True)):
    assert history._exists(id), f"unknown chat {id!r}"
    forget(id)
    return {"ok": True}


@app.post("/api/chat/meta")
def api_chat_meta(id: str = Body(), pinned: bool | None = Body(None), title: str | None = Body(None), unread: bool | None = Body(None),
                  archived: bool | None = Body(None), project: str | None = Body(None)):  # the sidebar's per-chat menu and the composer's project chip; only the fields sent change
    history.set_meta(id, **{k: v for k, v in dict(pinned=pinned, title=title, unread=unread, archived=archived, project=project).items() if v is not None})
    return {"ok": True}


@app.post("/api/project")
def api_project(name: str = Body(embed=True)):  # the sidebar's "New project": a folder directly in LOCAL, which status() lists; not writable until the first "Always"
    assert re.fullmatch(r"\w([\w.-]*\w)?", name), f"bad project name {name!r}: letters, digits, _ . - (starting and ending with a letter or digit)"
    p = C.LOCAL / name
    assert not p.exists(), f"{p.as_posix()} already exists"
    p.mkdir()
    return {"path": p.as_posix()}


@app.post("/api/chat/fork")
def api_chat_fork(id: str = Body(embed=True)):
    return {"chat": history.fork_chat(id)}


@app.post("/api/clear")
def api_clear(chat: str = Body(embed=True)):
    assert chat not in RUNS, "chat is running; stop it first"
    forget(chat)
    if history.CHAT == chat:
        select_chat(None)
    return {"ok": True, "chat": history.CHAT}


@app.get("/api/runs")
def api_runs():  # the #runs page: every run, newest first, with its outcome
    return history.runs()


@app.get("/api/sources")
def api_sources():  # Settings > Search > Sources: the pages the agent read, across chats; days: how long the cache keeps them
    return {"days": cfg()["cache_days"], "pages": history.sources()}


@app.get("/api/checkpoints")
def api_checkpoints(project: str):  # the project page: its checkpoints (newest first) and its AGENT.md check with the newest result of it
    p = project_of(local_path(project))
    assert Path(p).is_dir(), f"no such project folder: {project}"
    cmd, last = shell.check_command(p), C.read_json(C.CHECKS).get(p)
    return {"checkpoints": listing(p), "check": {"cmd": cmd, "last": last if last and last["cmd"] == cmd else None}}


@app.post("/api/undo")
def api_undo(project: str = Body(embed=True), ref: str = Body(embed=True), chat: str | None = Body(None, embed=True)):  # the Undo button under a checkpoint line (chat: that chat must not run) and Restore on the project page (no chat: no run at all, any of them may be writing here)
    assert chat is None or chat not in RUNS, "chat is running; stop it first"
    assert chat is not None or not RUNS, "a run is active; stop it first"
    return {"ok": True, "text": undo(project, ref)}


@app.post("/api/comment")
def api_comment(project: str = Body(embed=True), path: str = Body(embed=True), line: int = Body(embed=True), expect: str = Body(embed=True), comment: str = Body(embed=True), chat: str = Body(embed=True)):  # the file pane's "+" on a line: a comment appended to that line. A project needs write access already (granted by a run's approval; this never grants it) and is snapshotted first, so Undo restores the file; out/ is free
    assert chat not in RUNS, "chat is running; stop it first"
    p = Path(path).resolve()
    root = Path(project).resolve() if project else C.OUT
    assert p.is_relative_to(root) and root.is_relative_to(C.LOCAL), f"not a file of the workspace: {path!r}"
    assert not project or project in load_perms(), f"{project} is not writable yet: let a chat write there first"

    def snapshot():  # after add_comment's checks, so a refused comment takes none (it would use a KEEP slot and could become the chat's baseline)
        C.RUN.set({"web": False, "checkpointed": set(), "chat": chat, "title": "Comment on " + p.name})
        checkpoint(project)

    return {"ok": True, "text": add_comment(p.as_posix(), line, expect, comment, snapshot if project else None)}


@app.post("/api/start")
def api_start(script: str = Body(embed=True)):
    start_model(script)
    return {"ok": True}


@app.post("/api/stop")
def api_stop():
    return {"output": stop_model()}


@app.post("/api/searxng/start")
def api_searxng_start():
    return {"output": searxng_up()}


@app.post("/api/searxng/stop")
def api_searxng_stop():
    return {"output": searxng_stop()}


TASKS = {}  # chat id -> its run's task; strong refs: a run must finish and save even if the page disconnects
STEER = {}  # chat id -> the active run's control dict (see /api/steer)
RUNS = {}  # chat id -> active run: {"task", "events": replay buffer, "subs": live queues, "done"}
TERMINAL = ("done", "error", "stopped")


def emit(chat, e):
    assert e["type"] in C.EVENTS, f"unknown event {e['type']}"
    r = RUNS[chat]
    if e["type"] in ("progress", "stats", "signals", "draft"):  # high-frequency: buffer only the latest of each
        r["events"] = [x for x in r["events"] if x["type"] != e["type"]]
    r["events"].append(e)
    for q in r["subs"]:
        q.put_nowait(e)


def finish(chat, e):  # subscribers hold their queue, so they still drain e after the pop
    if chat in RUNS:
        RUNS[chat]["done"] = True
        emit(chat, e)
        del RUNS[chat]


def stream(chat, replay):  # plain def: subscribe now, not when Starlette first iterates (a fast failure would be lost)
    q = asyncio.Queue()
    r = RUNS[chat]
    for e in r["events"] if replay else ():
        q.put_nowait(e)
    r["subs"].add(q)

    async def gen():
        try:
            while True:
                yield f"data: {json.dumps(e := await q.get())}\n\n"
                if e["type"] in TERMINAL:
                    return
        finally:
            r["subs"].discard(q)

    return gen()


@app.post("/api/run")
async def api_run(
    task: str = Body(embed=True),
    think: bool = Body(embed=True),
    chat: str = Body(embed=True),
    project: str | None = Body(None, embed=True),
):
    if chat in RUNS:  # already running: the page attaches instead
        return JSONResponse({"active": True}, status_code=409)
    RUNS[chat] = {"task": task, "events": [], "subs": set(), "done": False}

    t0 = time.monotonic()  # a failed or stopped run's ledger row keeps how long it ran

    async def work():
        STEER[chat] = control = {"inject": [], "answer_now": False}
        try:
            first = not turns(chat)
            answer, trace, stats, msgs = await run(
                task,
                think,
                turns(chat),
                lambda e: emit(chat, e),
                project,
                chat=chat,
                control=control,
            )
            turn = add_to_history(chat, task, answer, trace, stats, msgs, outcome="forced" if stats["forced"] else "done")
            if first and project:  # the project sticks to the chat from its first turn
                history.set_meta(chat, project=project)
            finish(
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
        except (
            Exception
        ) as e:  # report the failure to the page instead of killing the server
            while isinstance(
                e, BaseExceptionGroup
            ):  # anyio wraps the real error; show the innermost one
                e = e.exceptions[0]
            msg = str(e) if isinstance(e, llm.ProviderError) else f"{type(e).__name__}: {e}"  # a provider's answer is the message itself, without the exception's name
            if (isinstance(e, URLError) and not isinstance(e, HTTPError)) or "Connection" in type(e).__name__:  # the model server is down or still loading
                msg += " — can't reach the model server; is it running (and finished loading)?"
            print(f"= ERROR: {msg}", file=sys.stderr)
            k = llm.kind(e)
            finish(chat, {"type": "error", "error": msg, "kind": k})  # the page hears it first: a failing ledger write must not hold the error back
            history.run_failed(chat, task, "error", msg, round(time.monotonic() - t0), k)
        finally:
            STEER.pop(chat, None)

    s = stream(chat, False)  # subscribe before work() can finish
    t = TASKS[chat] = asyncio.create_task(work())
    t.add_done_callback(lambda t: TASKS.pop(chat, None))
    def stopped(t):  # also covers a cancel before work() starts
        if t.cancelled():
            finish(chat, {"type": "stopped"})
            history.run_failed(chat, task, "stopped", "", round(time.monotonic() - t0))

    t.add_done_callback(stopped)
    return StreamingResponse(s, media_type="text/event-stream")


@app.post("/api/attach")
async def api_attach(chat: str = Body(embed=True)):
    if chat not in RUNS:
        return Response(media_type="text/event-stream")  # no active run: the page falls back to the saved history
    return StreamingResponse(stream(chat, True), media_type="text/event-stream")


@app.post("/api/steer")
async def api_steer(  # async: mutates the control dict on the event-loop thread, like the run
    chat: str = Body(embed=True),
    message: str | None = Body(None, embed=True),
    answer_now: bool = Body(False, embed=True),
):
    c = STEER.get(chat)
    if not c:
        return {"ok": False, "error": "no active run for this chat"}
    if message and message.strip():
        c["inject"].append(message.strip())
    if answer_now:
        c["answer_now"] = True
    return {"ok": True}


@app.post("/api/compact")
async def api_compact(chat: str = Body(embed=True)):  # manual /compact: summarize older turns, keep the last 2 verbatim
    keep = 2
    if chat in RUNS:
        return {"ok": False, "error": "a run is active; stop it first"}
    past = turns(chat)
    if len(past) <= keep + 1:
        return {"ok": False, "error": "not enough history to compact"}
    old = past[:-keep]
    text = "\n\n".join(
        f"Q: {t['question']}\nA: {t['answer']}"
        + "\ntools: " + ", ".join(c["function"]["name"] for m in t.get("msgs", []) for c in m.get("tool_calls") or [])
        for t in old
    )
    try:
        a = llm.active()
        async with llm.client(a) as cl:
            summary = await loop.summarize(cl, a, text)
    except (URLError, APIConnectionError):  # refused connection (HTTP errors are OSError, not URLError)
        return {"ok": False, "error": "can't reach the model server; is it running (and finished loading)?"}
    except llm.ProviderError as e:
        return {"ok": False, "error": str(e)}
    compact_chat(chat, "[Earlier conversation compacted]\n" + summary, keep)  # old turns stay searchable
    tok = lambda ps: asyncio.to_thread(llm.text_tokens, a, "".join(p["question"] + p["answer"] for p in ps))
    after = turns(chat)
    return {"ok": True, "pairs": after, "before": await tok(past), "after": await tok(after)}


@app.post("/api/upload")
def api_upload(name: str = Body(embed=True), content: str = Body(embed=True)):
    # text files only (the browser reads them as text); saved where the agent's read_file can reach them
    p = C.OUT / "attachments" / Path(name).name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(content, encoding="utf-8")
    return {"path": p.as_posix()}


@app.post("/api/confirm")
async def api_confirm(
    id: str = Body(embed=True), choice: str = Body(embed=True)
):  # async: resolves a future on the event loop
    assert id in guard.PENDING, "this approval is no longer pending"
    fut, options = guard.PENDING[id]
    assert choice in options, f"choice must be one of {list(options)}"
    fut.set_result(choice)
    return {"ok": True}


@app.post("/api/server/stop")
def api_server_stop(id: str = Body(embed=True)):
    return {"output": stop_command(id)}


@app.get("/api/settings")
def api_settings():  # everything the Settings view edits
    return {
        "memory": memory_facts(),
        "permissions": load_perms(),
        "agent": cfg(),
        "defaults": C.defaults(cfg()["mode"]),
        "keys": {k: bool(C.ENV.get(k)) for k in C.KEYS},  # set or not, never the value
        "lan_url": C.ENV.get("LAN_URL", ""),  # a URL, not a secret: shown and editable. LAN_API_KEY and the API keys are never returned
        "paths": {"Chats, settings and logs": C.ETC.as_posix(), "Files of chats without a project": C.OUT.as_posix(), "Prompt cache": C.SLOTS.as_posix()},
    }


@app.get("/api/models")
def api_models():  # the active mode's models, for the picker: {"mode", "model": the selected id or null, "models": [...]}. Local: {"id": launch script}. LAN: the server's ids, {"id", "context"} (null until set in Settings). Remote: the saved list, {"id", "provider", "context" (the cached window or null), "key_missing"}
    c = cfg()
    if c["mode"] == "local":
        models = [{"id": str(s)} for s in services.MODEL_SCRIPTS()]
    elif c["mode"] == "lan":
        ctx = {m["id"]: m["context"] for m in c["models"]}
        models = [{"id": i, "context": ctx.get(i)} for i in llm.get_models(llm.endpoint("lan"))]
    else:  # the window is cached by Test and runs: no network call here
        models = [m | {"context": llm.WINDOWS.get((m["provider"], m["id"])), "key_missing": not C.ENV.get(llm.PROVIDERS[m["provider"]]["key"])} for m in c["models"]]
    return {"mode": c["mode"], "model": c["model"] or None, "models": models}


@app.post("/api/models/fetch")
def api_models_fetch(provider: str = Body(embed=True)):  # "Fetch from provider": the ids one provider lists, to pick from. Reads only: the list in settings changes when the page saves it
    assert provider in C.REMOTE_PROVIDERS, f"provider must be one of {C.REMOTE_PROVIDERS}"
    return {"provider": provider, "ids": llm.get_models(llm.endpoint(provider))}


async def test_model():  # LAN and Remote: a 16-token reply through the client; model, context, latency and tok/s from the reported usage (left out when the server reports none)
    usage, t = {}, time.monotonic()
    try:
        a = llm.active()  # inside: its window lookup can raise the provider's own error
        async with llm.client(a) as cl:
            await llm.complete(cl, a, [{"role": "user", "content": "Say hi."}], usage=usage, max_tokens=16)
    except APIConnectionError:
        raise AssertionError(f"can't reach {a['url']}") from None
    except llm.ProviderError as e:  # the provider's message, shown as the page's {"error"}
        raise AssertionError(str(e)) from None
    dt = time.monotonic() - t
    return f"{a['model']} · {a['context']:,} context · {round(dt * 1000)} ms" + (f" · {usage['completion'] / dt:.0f} tok/s" if usage.get("completion") else "")


@app.post("/api/test")
def api_test(what: str = Body(embed=True)):  # Settings' Test buttons: a one-line report, or the failure as {"error"}
    assert what in ("model", "search"), "what must be model or search"
    if what == "search":
        t = time.monotonic()
        data = searx("test")
        ms = round((time.monotonic() - t) * 1000)
        down = ", ".join(n for n, _ in data.get("unresponsive_engines", []))
        return {"text": f"{len(data['results'])} results in {ms} ms" + (f"; failing: {down}" if down else "")}
    local = cfg()["mode"] == "local"
    assert not local or health() == "ready", "Model server isn't running: start a model first"
    assert not any(not r["done"] for r in RUNS.values()), "busy with a run: try again when it finishes"
    if not local:
        return {"text": asyncio.run(test_model())}
    props = json.load(urlopen(C.LLM_URL.removesuffix("/v1") + "/props", timeout=5))
    r = loop.post("/v1/chat/completions", {"messages": [{"role": "user", "content": "Say hi."}], "max_tokens": 16, "chat_template_kwargs": {"enable_thinking": False}})
    return {"text": f"{Path(props['model_path']).name} · {props['default_generation_settings']['n_ctx']:,} context · {r['timings']['predicted_per_second']:.0f} tok/s"}


@app.get("/api/memory")
def api_memory(project: str = ""):  # the Run tab's Memory card: each fact with what it costs every prompt (exact on Local while its server is up, else an estimate), the notes (free until recalled) and the project's AGENT.md (read-only)
    c, facts = cfg(), memory_facts()
    texts = [f"- {f}\n" for f in facts]
    if project:
        root = Path(project).resolve()
        assert root.is_relative_to(C.LOCAL) and root.is_dir(), f"not a folder under {C.LOCAL}: {project!r}"
        if (root / "AGENT.md").exists():  # a project without one has no cost to show (it was read first: a 500 hid the whole card)
            texts.append((root / "AGENT.md").read_text("utf-8"))
    exact = c["mode"] == "local"
    if exact:
        try:
            n = [llm.tokens(t) for t in texts]
        except OSError:  # no model server up: an estimate still shows the cost
            exact = False
    if not exact:
        n = [llm.estimate({"model": c["model"]}, len(t)) for t in texts]
    return {"use": c["use_memory"], "exact": exact, "facts": [{"text": f, "tokens": k} for f, k in zip(facts, n)], "notes": [x["title"] for x in C.memory_notes()], "agent": n[len(facts)] if len(n) > len(facts) else None}


@app.post("/api/memory/add")
def api_memory_add(text: str = Body(embed=True)):  # as the agent's remember: a long or multi-line text becomes a note
    return {"text": remember(text)}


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
):
    if memory is not None:  # each part is optional: the page saves one section at a time
        save_memory(memory)
    if permissions is not None:
        save_perms(permissions)
    if agent is not None:
        save_settings(agent)
    return {"ok": True}


@app.post("/api/keys")
def api_keys(name: str = Body(embed=True), value: str = Body(embed=True)):  # set, replace or ("") remove one key of .env; answers set-or-not only
    C.set_key(name, value)
    return {name: bool(C.ENV.get(name))}


@app.post("/api/cancel")
async def api_cancel(chat: str = Body(embed=True)):  # async: Task.cancel must run on the event loop thread. Closing run()'s contexts aborts the llama-server stream
    if t := TASKS.get(chat):  # missing: the run finished as Stop was clicked
        t.cancel()
    return {"cancelled": bool(t)}


def life(msg):  # lifecycle line in etc/agent.log: when this process started, was asked to quit, stopped serving
    print(f"{time.strftime('%Y-%m-%d %H:%M:%S')} pid {os.getpid()}: {msg}", file=sys.stderr, flush=True)


@app.post("/api/quit")
def api_quit():  # run.sh calls this when the app window closes: uvicorn's Ctrl+C path; the process ending kills what it started (lifetime.py)
    life(f"quit requested, {len(RUNS)} run(s) active")
    signal.raise_signal(signal.SIGINT)
    return {"ok": True}


app.mount(
    "/", StaticFiles(directory=WEB, html=True), name="web"
)  # last: every route above wins over it
if __name__ == "__main__":
    if sys.argv[1:2] == ["undo"]:  # backend/main.py undo <project> [ref]
        sys.exit(undo(*sys.argv[2:4]))
    C.ETC.mkdir(exist_ok=True)
    lifetime.bind()  # first: everything started from here on dies with this process
    C.OUT.mkdir(exist_ok=True)
    for note in C.migrate_settings():
        life(f"settings.json: {note}")
    shutil.rmtree(
        Path(tempfile.gettempdir()) / "agent-playwright", ignore_errors=True
    )  # last session's screenshots and logs
    for old in Path(tempfile.gettempdir()).glob("agent-server-*.log"):
        old.unlink(missing_ok=True)
    history.CHAT = next((c["id"] for c in history.chats()), "1")  # resume the newest chat
    threading.Thread(target=services.gpu_loop, daemon=True).start()
    threading.Thread(target=history.index_vectors, daemon=True).start()  # embed turns stored before vector search (or while it was down)
    life(f"start http://127.0.0.1:{C.PORT}")
    uvicorn.run(
        app, host="127.0.0.1", port=C.PORT, log_level="warning", timeout_graceful_shutdown=5
    )  # warning: keep run()'s tool-call lines readable; 5 s: an open run stream can't keep the process alive after quit
    life("stopped serving, exiting")
