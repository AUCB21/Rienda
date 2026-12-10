"""Runs every tool call the model makes, local or browser, and says what came of it (an Outcome), so the loop never re-reads result text."""

import asyncio, base64, inspect, json, re, sys, tempfile
from contextlib import asynccontextmanager
from pathlib import Path
from typing import NamedTuple
from urllib.parse import urlparse
from urllib.request import url2pathname
from mcp import ClientSession, MCPError, StdioServerParameters
from mcp.client.stdio import stdio_client
import config as C
from tools import TOOLS, guard

# The agent's browser must not open this app's own page or API: from there it could approve itself (POST /api/settings).
# ponytail: a blocklist, and Playwright says it's no security boundary. 5199 = this UI's own dev server (web/vite.config.ts), so Vite's default 5173 stays free for the agent's projects;
# TrustedHostMiddleware in main.py refuses other names for 127.0.0.1. Upgrade: a token the page gets out of band.
BLOCKED = ";".join(
    f"http://{h}:{p}" for h in ("127.0.0.1", "localhost") for p in (C.PORT, 5199)
)
# Each run spawns its own Playwright MCP over stdio; --isolated = in-memory profile, so runs never lock each other.
MCP = StdioServerParameters(
    command="npx",
    args=[
        "-y",
        "@playwright/mcp@0.0.86",  # pinned: the version in the npx cache (2026-11-19); bump deliberately
        "--headless",
        "--isolated",
        "--blocked-origins",
        BLOCKED,
        "--allow-unrestricted-file-access",  # file:// pages; file_outside() limits navigation to C.LOCAL
        "--output-dir",
        str(Path(tempfile.gettempdir()) / "agent-playwright"),
    ],
)  # screenshots stay out of the project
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


def file_outside(url):  # the browser reads file:// only where read_file can (C.LOCAL, or this run's chat folder); returns the refusal, or None
    # ponytail: checks browser_navigate only; a file:// page could still script its way to another file. Upgrade: a Playwright route filter
    if not url.lower().startswith("file:"):
        return None
    p = Path(url2pathname(urlparse(url).path)).resolve()
    return None if (p.is_relative_to(C.LOCAL) or p.is_relative_to(C.workdir())) and not guard.SECRET.fullmatch(p.name) else f"ERROR: file:// can only open non-secret files under {C.LOCAL.as_posix()} or this chat's folder: {url}"


@asynccontextmanager
async def session():  # one initialized Playwright MCP session
    async with stdio_client(MCP) as (r, w), ClientSession(r, w) as s:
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

    def __init__(self, live, page_chars, s=None):  # live: the dict the latest screenshot goes into
        self.live, self.page_chars, self.s = live, page_chars, s

    async def __aenter__(self):
        self._cm = session()
        self.s = await self._cm.__aenter__()
        try:
            await list_schemas(self.s)
        except BaseException:  # incl. Stop's cancel: a failed __aenter__ never gets __aexit__, so close the session (and its npx child) here
            await self._cm.__aexit__(*sys.exc_info())
            raise
        return self

    async def __aexit__(self, *exc):
        return await self._cm.__aexit__(*exc)

    def refuse(self, name, args):  # the refusal text, or None
        return file_outside(args.get("url", "")) if name == "browser_navigate" else None

    async def run(self, name, args):
        try:  # a protocol error or request timeout is the model's to see; a dead process still raises
            res = await self.s.call_tool(name, args)
        except MCPError as e:
            return f"ERROR: {e.message}"
        out = C.clip("\n".join(x.text if x.type == "text" else f"[{x.type} omitted]" for x in res.content))
        if name.startswith("browser_") and name not in ("browser_take_screenshot", "browser_close"):
            await self.shot(out)
        if name == "browser_navigate" and "### Error" not in out:  # navigate alone returns no content: the model would never read
            out += "\n### Page text\n" + await TOOLS["read_page"](self.s, size=self.page_chars)
        return out

    async def shot(self, out):  # screenshot for the UI only: never added to the model's messages
        if m := re.search(r"- Page URL: (\S+)", out):
            self.live["url"] = m[1]
        # ponytail: Playwright also saves each shot to .playwright-mcp/ (a `filename` makes it return no image at all)
        res = await self.s.call_tool("browser_take_screenshot", {"type": "jpeg"})
        if img := next((x for x in res.content if x.type == "image"), None):  # none after a blocked or failed navigation: keep the last shot
            self.live.update(v=self.live["v"] + 1, img=base64.b64decode(img.data), mime=img.mime_type)


class Dispatcher:
    """One run's tool calls. note: where a call's events go (the trace and the page). files: a worker subagent's allowed paths; None = no limit."""

    def __init__(self, note, browser, files=None):
        self.note, self.browser, self.files = note, browser, files

    async def call(self, name, args, step):  # step: the call's number, put on its events so the page attaches them to it
        emit = lambda e: self.note(e | {"step": step})
        f = TOOLS.get(name)  # not a local tool: the browser's
        if not f and self.browser.s is None:  # a subagent has no browser
            return Outcome(f"ERROR: no such tool: {name}", False)
        if not f and (text := self.browser.refuse(name, args)):
            return Outcome(text, False)
        if name in C.cfg()["confirm_tools"] and await guard.approve(emit, f"{name}\n{json.dumps(args, indent=1, ensure_ascii=False)}", {"once": "Allow", "deny": "Deny"}) == "deny":
            return Outcome(guard.DENIED, False)
        text = await (self.local(f, args, emit) if f else self.browser.run(name, args))
        ok = not (text.startswith("ERROR") or text == guard.DENIED or (name.startswith("browser_") and "### Error" in text))  # Playwright reports its errors as results
        return Outcome(
            text,
            ok,
            wrote=getattr(f, "writes", False) and text.startswith(("wrote", "appended", "edited", "deleted")),
            read=(getattr(f, "reads", False) or "### Page text" in text) and not text.startswith("ERROR"),
        )

    async def local(self, f, args, emit):  # each tool bounds its own output (a clip here would cut read_file's paging hint)
        wants = inspect.signature(f).parameters  # tools that may ask the user get emit; read_page gets the browser's session
        kw = args | ({"emit": emit} if "emit" in wants else {}) | ({"session": self.browser.s} if "session" in wants else {})
        try:  # sync tools (a search over all of C:/Projects) run in a thread: the page and Stop keep working
            assert self.files is None or not getattr(f, "writes", False) or C.local_path(args.get("path", "")) in self.files, f"you may only change these files: {', '.join(p.as_posix() for p in self.files)}"
            return await (f(**kw) if inspect.iscoroutinefunction(f) else asyncio.to_thread(f, **kw))
        except (AssertionError, OSError, TypeError, ValueError) as e:
            return f"ERROR: {e}"
