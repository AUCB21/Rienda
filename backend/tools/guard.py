"""What every tool shares: asking the user (approve), the refusal text, secret-looking file names."""

import asyncio, re
from contextvars import ContextVar
from datetime import datetime

# Reads are free and so is browsing: injected page text could make the model ship a file out. So secret-looking names ask first.
# ponytail: by file name only; secrets inside ordinary source files still read freely. Upgrade: ask before browsing once a local file was read.
SECRET = re.compile(
    r"\.env.*|.*\.(?:pem|key|pfx|p12|kdbx)|id_(?:rsa|dsa|ecdsa|ed25519).*|\.(?:npmrc|pypirc|netrc|git-credentials)|.*(?:secret|credential).*",
    re.I,
)
DENIED = "The user denied this call. Don't retry it: continue another way or answer."
PENDING = {}  # approval id -> (future resolved by /api/confirm, its options)
TOOLS = {}  # model tool name -> its function (each has .schema, the definition the model sees); filled by @tool
WS_PATH = "relative to your current workspace (the selected project, or this chat's temp folder), or the absolute path of another of the user's projects. Non-edit output: .rienda/out/."
STR = {"type": "string"}


def tool(description, properties=None, required=(), name=None, web=False, reads=False, writes=False, poll=False):  # registers a model tool; the run passes emit/session if the function names them. Kinds: web taints the chat, reads = a page read (resets the unread-search count), writes changes a file, poll may repeat the same call
    def reg(f):
        f.web, f.reads, f.writes, f.poll = web, reads, writes, poll
        params = {"type": "object", "properties": properties or {}} | ({"required": list(required)} if required else {})
        f.schema = {"type": "function", "function": {"name": name or f.__name__, "description": description, "parameters": params}}
        TOOLS[f.schema["function"]["name"]] = f
        return f

    return reg


OWNED = ContextVar("OWNED", default=lambda: None)  # raises when the file being written is a subagent's; dispatch sets it per call


async def approve(
    emit, text, options
):  # options {choice: button label}; returns the clicked choice. Stopping the run cancels the wait
    fut = asyncio.get_running_loop().create_future()
    PENDING[key := str(id(fut))] = fut, options
    emit({"type": "confirm", "id": key, "text": text, "options": options})
    try:
        choice = await fut
    finally:
        del PENDING[key]
    emit({"type": "approval", "id": key, "text": text, "choice": choice, "label": options[choice], "at": datetime.now().isoformat(timespec="seconds")})  # the decision, kept in the trace
    return choice
