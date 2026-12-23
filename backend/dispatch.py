"""Runs every tool call the model makes, local or browser, and says what came of it (an Outcome), so the loop never re-reads result text."""

import asyncio, base64, inspect, json, os, re, shutil, sys, tempfile
import jsonschema  # mcp's own dependency
from contextlib import asynccontextmanager
from pathlib import Path
from typing import NamedTuple
from urllib.parse import urlparse
from urllib.request import url2pathname
import config as C
import runs
from tools import TOOLS, guard

# The agent's browser must not open this app's own page or API: from there it could approve itself (POST /api/settings).
# ponytail: a blocklist, and Playwright says it's no security boundary. 5199 = this UI's own dev server (web/vite.config.ts), so Vite's default 5173 stays free for the agent's projects;
# TrustedHostMiddleware in main.py refuses other names for 127.0.0.1. Upgrade: a token the page gets out of band.
BLOCKED = ";".join(
    f"http://{h}:{p}" for h in ("127.0.0.1", "localhost") for p in (C.PORT, 5199)
)
PLAYWRIGHT_MCP_VERSION = "0.0.86"  # pinned: the version in the npx cache (2026-11-19); bump deliberately
_MCP_FLAGS = [
    "--headless",
    "--isolated",
    "--blocked-origins",
    BLOCKED,
    "--allow-unrestricted-file-access",  # file:// pages; file_outside() limits navigation to projects
    "--output-dir",
    str(Path(tempfile.gettempdir()) / "agent-playwright"),  # screenshots stay out of the project
]
_PAGE_URL = re.compile(r"- Page URL: (\S+)")


def _playwright_cmd():  # invoke cached @playwright/mcp cli.js directly with node (~4x faster than npx -y); npx seeds the cache on a fresh install
    if node := shutil.which("node"):
        roots = []
        if v := os.environ.get("NPM_CONFIG_CACHE"):
            roots.append(Path(v) / "_npx")
        if v := os.environ.get("LOCALAPPDATA"):
            roots.append(Path(v) / "npm-cache" / "_npx")
        roots.append(Path.home() / ".npm" / "_npx")
        for root in roots:
            if not root.is_dir():
                continue
            for pkg in root.glob("*/node_modules/@playwright/mcp/package.json"):
                try:
                    if json.loads(pkg.read_text("utf-8")).get("version") == PLAYWRIGHT_MCP_VERSION:
                        cli = pkg.parent / "cli.js"
                        if cli.is_file():
                            return node, [str(cli), *_MCP_FLAGS]
                except (OSError, ValueError):
                    continue
    return "npx", ["-y", f"@playwright/mcp@{PLAYWRIGHT_MCP_VERSION}", *_MCP_FLAGS]


def __getattr__(name):  # lazy-load mcp (~740ms): not needed at startup or on runs that never use the browser
    if name in ("ClientSession", "MCPError", "StdioServerParameters"):
        import mcp
        for k in ("ClientSession", "MCPError", "StdioServerParameters"):
            globals().setdefault(k, getattr(mcp, k))
        return globals()[name]
    if name == "stdio_client":
        from mcp.client.stdio import stdio_client
        globals().setdefault("stdio_client", stdio_client)
        return globals()[name]
    if name == "MCP":
        params_cls = globals().get("StdioServerParameters") or __getattr__("StdioServerParameters")
        cmd, args = _playwright_cmd()
        globals()["MCP"] = params_cls(command=cmd, args=args)
        return globals()["MCP"]
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


# The model sees only these; the other Playwright tools cost context and don't help (it can't see screenshots;
# Browser.shot calls browser_take_screenshot through the session directly).
BROWSER_TOOLS = {"browser_navigate", "browser_snapshot", "browser_click", "browser_type", "browser_evaluate", "browser_console_messages"}


def new_live():  # a chat's latest screenshot of the agent's browser, shown in the UI
    return {"v": 0, "url": "", "img": b"", "mime": ""}


MCP_TOOLS = []  # the Playwright MCP server's tool schemas, all of them: every run fills it from its session, /api/budget once if no run has


class Outcome(NamedTuple):
    text: str  # exactly what the model sees
    ok: bool = True  # False: an ERROR, a denial, or Playwright's "### Error"
    wrote: bool = False  # a write tool changed a file
    read: bool = False  # a page was read: resets the count of searches without reading


def file_outside(url):  # the browser reads file:// only where read_file can (a project, or this run's chat folder); returns the refusal, or None
    # ponytail: checks browser_navigate only; a file:// page could still script its way to another file. Upgrade: a Playwright route filter
    if not url.lower().startswith("file:"):
        return None
    p = Path(url2pathname(urlparse(url).path)).resolve()
    return None if (C.in_project(p) or p.is_relative_to(C.workdir())) and not guard.SECRET.fullmatch(p.name) else f"ERROR: file:// can only open non-secret files inside your projects or this chat's folder: {url}"


@asynccontextmanager
async def session():  # one initialized Playwright MCP session
    sc = globals().get("stdio_client") or __getattr__("stdio_client")
    cs = globals().get("ClientSession") or __getattr__("ClientSession")
    mcp_params = globals().get("MCP") or __getattr__("MCP")
    async with sc(mcp_params) as (r, w), cs(r, w) as s:
        await s.initialize()
        yield s


async def list_schemas(s):
    MCP_TOOLS[:] = [{"type": "function", "function": {"name": t.name, "description": t.description, "parameters": t.input_schema}} for t in (await s.list_tools()).tools]


async def cached_schemas():  # for a caller with no session of its own (/api/budget): one short session if no run has filled the list yet
    if not MCP_TOOLS:
        async with session() as s:
            await list_schemas(s)


class Browser:
    """The agent's Playwright browser: its session (as an async context manager), schemas, and what a call to it returns."""

    def __init__(self, live, page_chars, lazy=False):  # live: the dict the latest screenshot goes into; lazy: spawn only on first browser call
        self.live, self.page_chars, self.s, self.lazy = live, page_chars, None, lazy
        self._cm = None

    @property
    def available(self):
        return self.s is not None or self.lazy

    async def _open(self, fetch_schemas=True):
        cm = session()
        s = await cm.__aenter__()
        if fetch_schemas:
            try:
                await list_schemas(s)
            except BaseException:  # incl. Stop's cancel: a failed __aenter__ never gets __aexit__, so close the session (and its child) here
                await cm.__aexit__(*sys.exc_info())
                raise
        self._cm, self.s = cm, s

    async def ensure(self):
        if self.s is None and self.lazy:
            await self._open(fetch_schemas=not MCP_TOOLS)
        return self.s

    async def __aenter__(self):
        if not self.lazy:
            await self._open(fetch_schemas=True)
        return self

    async def __aexit__(self, *exc):
        if self._cm is not None:
            cm, self._cm, self.s = self._cm, None, None
            return await cm.__aexit__(*exc)

    def refuse(self, name, args):  # the refusal text, or None
        return file_outside(args.get("url", "")) if name == "browser_navigate" else None

    async def run(self, name, args):
        s = await self.ensure()
        try:  # a protocol error or request timeout is the model's to see; a dead process still raises
            res = await s.call_tool(name, args)
        except Exception as e:
            err = globals().get("MCPError") or getattr(sys.modules.get("mcp"), "MCPError", None)
            if err is not None and isinstance(e, err):
                return f"ERROR: {e.message}"
            raise
        out = C.clip("\n".join(x.text if x.type == "text" else f"[{x.type} omitted]" for x in res.content))
        if name.startswith("browser_") and name not in ("browser_take_screenshot", "browser_close"):
            await self.shot(out)
        if name == "browser_navigate" and "### Error" not in out:  # navigate alone returns no content: the model would never read
            out += "\n### Page text\n" + await TOOLS["read_page"](s, size=self.page_chars)
        return out

    async def shot(self, out):  # screenshot for the UI only: never added to the model's messages
        if m := _PAGE_URL.search(out):
            self.live["url"] = m[1]
        # ponytail: Playwright also saves each shot to .playwright-mcp/ (a `filename` makes it return no image at all)
        res = await self.s.call_tool("browser_take_screenshot", {"type": "jpeg"})
        if img := next((x for x in res.content if x.type == "image"), None):  # none after a blocked or failed navigation: keep the last shot
            self.live.update(v=self.live["v"] + 1, img=base64.b64decode(img.data), mime=img.mime_type)


class Dispatcher:
    """One run's tool calls. note: where a call's events go (the trace and the page). files: a worker subagent's own files and folders; None = all but the ones a subagent owns."""

    def __init__(self, note, browser, files=None, confirm_tools=None):
        self.note, self.browser = note, browser
        self.files = tuple(files) if files is not None else None
        self._confirm = frozenset(confirm_tools) if confirm_tools is not None else None

    async def call(self, name, args, step):  # step: the call's number, put on its events so the page attaches them to it
        emit = lambda e: self.note(e | {"step": step})
        f = TOOLS.get(name)  # not a local tool: the browser's
        if not f and not self.browser.available:  # a subagent has no browser
            return Outcome(f"ERROR: no such tool: {name}", False)
        if not f and (text := self.browser.refuse(name, args)):
            return Outcome(text, False)
        confirm = self._confirm if self._confirm is not None else C.cfg()["confirm_tools"]
        if name in confirm and await guard.approve(emit, f"{name}\n{json.dumps(args, indent=1, ensure_ascii=False)}", {"once": "Allow", "deny": "Deny"}) == "deny":
            return Outcome(guard.DENIED, False)
        if f:  # failed = the tool raised or the user denied it
            text, ok = await self.local(f, args, emit)
            ok = ok and (name == "read_file" or f.reads or not text.startswith("ERROR"))  # a file or page may itself start with ERROR
        else:
            text = await self.browser.run(name, args)
            ok = not (text.startswith("ERROR") or "### Error" in text)  # Playwright reports its errors as results
        return Outcome(
            text,
            ok,
            wrote=getattr(f, "writes", False) and text.startswith(("wrote", "appended", "edited", "deleted")),
            read=(getattr(f, "reads", False) or "### Page text" in text) and ok,
        )

    async def local(self, f, args, emit):  # -> (text, ok). Each tool bounds its own output (a clip here would cut read_file's paging hint)
        sig = inspect.signature(f)
        kw = args
        if "emit" in sig.parameters or "session" in sig.parameters:  # tools that may ask the user get emit; read_page gets the browser's session
            kw = dict(args)
            if "emit" in sig.parameters:
                kw["emit"] = emit
            if "session" in sig.parameters:
                kw["session"] = await self.browser.ensure()
        try:  # the model's arguments: required keys, no unknown ones, JSON types; an error raised inside the tool past this is ours and propagates
            jsonschema.validate(args, f.schema["function"]["parameters"] | {"additionalProperties": False})
        except jsonschema.ValidationError as e:
            return f"ERROR: {e.message}", False
        try:  # sync tools (a search over a big project) run in a thread: the page and Stop keep working
            if f.writes:
                p, inside = C.local_path(args["path"]), lambda files: any(p.is_relative_to(g) for g in files)
                def owned():
                    if self.files is None:
                        assert not (n := next((n for n, s in runs.SUBS.items() if inside(s["files"])), None)), f"subagent {n} is changing {p.as_posix()}: wait for its report"
                    else:
                        assert inside(self.files), f"you may only change: {', '.join(g.as_posix() for g in self.files)}"
                owned()
                guard.OWNED.set(owned)  # asked again after an approval: a subagent may have taken the file meanwhile
            text = await (f(**kw) if inspect.iscoroutinefunction(f) else asyncio.to_thread(f, **kw))
            return text, text != guard.DENIED
        except (AssertionError, OSError, ValueError) as e:
            return f"ERROR: {e}", False
