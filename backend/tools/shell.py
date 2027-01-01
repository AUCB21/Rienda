import asyncio, codecs, contextlib, io, itertools, re, subprocess, tempfile, threading, time
from datetime import datetime
from pathlib import Path
import config as C, lifetime
from config import RUN, cfg, clip, grant, load_perms, local_path, project_of, workdir
from . import guard
from .checkpoint import checkpoint_once

NET = re.compile(
    r"\b(curl|wget|iwr|irm|Invoke-WebRequest|Invoke-RestMethod|Net\.WebClient|DownloadString|DownloadFile)\b", re.I
)  # ponytail: the obvious fetchers only; a script that downloads isn't seen
SHELL_OPS = re.compile(
    r"[;&|<>`(\n\r]|\$\("
)  # chained/redirected commands always ask: an allowed prefix can't smuggle more in; ( because PowerShell evaluates `(cmd)` arguments
SERVERS, SERVER_IDS, SERVER_WARMUP = (
    {},
    itertools.count(1),
    6,
)  # background commands: id -> {proc, job, log, command, cwd, chat}; seconds of first output run_command(background) waits for

ARGV = [C.PWSH, "-NoProfile", "-NonInteractive", "-Command"]  # the one way a command is spawned (env=C.PWSH_ENV)
PRELUDE = "[Console]::OutputEncoding=[Text.Encoding]::UTF8; $PSStyle.OutputRendering='PlainText'; "  # UTF-8 output, no ANSI colors in errors


async def command_ok(
    tool, command, cwd, emit
):  # -> the folder to run in, or None if denied. Free if an allowed prefix of its project matches
    d = local_path(cwd)
    assert d.is_dir(), f"not a folder: {cwd}"
    project, chained = project_of(d), SHELL_OPS.search(command)
    scratch = d.is_relative_to(C.TMP)  # a no-project chat folder: nothing "Always" can be granted on it
    perms = load_perms()
    trust = perms.get(project, {}).get("trust")
    if C.is_auto() or (trust and not RUN.get()["web"]):
        return d
    allowed = perms.get(project, {"allow": []})["allow"] + perms.get("*", {"allow": []})["allow"]  # "*": prefixes for every project
    if chained or not any(command == a or command.startswith(a + " ") for a in allowed):
        words = command.split()  # prefix = "npm test", "python app.py"; never a flag ("python -c", "bash -c", "rm -rf" would allow anything)
        prefix = (
            None if chained or words[1:] and words[1][0] == "-" else " ".join(words[:2])
        )
        offer_auto = C.bump_ask()
        choice = await guard.approve(
            emit,
            f"{tool}{'' if scratch else ' in ' + d.as_posix()}\n{command}"  # a no-project chat's folder is no place to name: the page already says No project
            + ("\ntrust is paused: this chat has web content" if trust else ""),
            {
                "once": "Allow once",
                **(
                    {"always": f"Always allow \u201c{prefix}\u201d in {project}"}
                    if prefix and not scratch
                    else {}
                ),
                **({"everywhere": f"Always allow “{prefix}” in every project"} if prefix else {}),
                **({} if trust or scratch else {"trust": f"Always allow all commands in {project}"}),
                **({"auto": "Allow all in this chat"} if offer_auto else {}),
                "deny": "Deny",
            },
        )
        if choice == "deny":
            return None
        if choice == "auto":
            C.set_auto(True)
        elif choice == "everywhere":
            grant("*", prefix)
        elif choice in ("always", "trust"):
            grant(project, prefix if choice == "always" else None, trust=choice == "trust")
    return d


@guard.tool(
    "Run a PowerShell 7 command in your workspace by default (e.g. python app.py, npm test). Returns exit code and output.",
    {
        "command": guard.STR,
        "cwd": {"type": "string", "description": guard.WS_PATH},
        "background": {"type": "boolean", "description": "true for commands that keep running (npm run dev): returns an id and the first output"},
    },
    ["command"],
)
async def run_command(command, cwd=None, emit=None, background=False):
    cwd = cwd or workdir().as_posix()
    if (d := await command_ok("run_command", command, cwd, emit)) is None:
        return guard.DENIED
    await checkpoint_once(project_of(d), emit)
    RUN.get()["web"] |= bool(
        NET.search(command)
    )  # its output is web content too: the next commands ask again
    if not background:
        ev_loop = asyncio.get_running_loop()
        stream = (lambda text: ev_loop.call_soon_threadsafe(emit, {"type": "draft", "text": text})) if emit else None
        return await run_shell(command, d, stream)
    sid = str(
        next(SERVER_IDS)
    )  # background: output goes to a temp log file, read with command_output
    log = Path(tempfile.gettempdir()) / f"agent-server-{sid}.log"
    with log.open("wb") as f:  # the child keeps its own handle
        proc, job = _spawn(command, d, f)
    SERVERS[sid] = {"proc": proc, "job": job, "log": log, "command": command, "cwd": d.as_posix(), "chat": RUN.get()["chat"]}
    deadline = time.monotonic() + SERVER_WARMUP  # most dev servers print their URL or their error by then; stop waiting early if it already exited
    while (rem := deadline - time.monotonic()) > 0:
        if proc.poll() is not None:
            break
        await asyncio.sleep(min(0.05, rem))
    return f"background id {sid}\n" + command_output(sid)


def _mine(id):  # a background command belongs to the chat that started it: its agent and subagents share it, other chats don't see it
    ids = [k for k, s in SERVERS.items() if s["chat"] == RUN.get()["chat"]]
    assert id in ids, f"no background command {id!r}; running: {ids}"
    return SERVERS[id]


def _read_tail(log, cap):  # read only the tail bytes of a large server log when capped
    if not cap:
        return log.read_text("utf-8", errors="replace")
    size = log.stat().st_size
    window = cap * 4 + 64
    if size <= window:
        return log.read_text("utf-8", errors="replace")[-cap:]
    with log.open("rb") as f:
        f.seek(size - window)
        data = f.read()
    return data.decode("utf-8", "replace").replace("\r\n", "\n").replace("\r", "\n")[-cap:]


@guard.tool("Latest output of a background command, and whether it still runs.", {"id": guard.STR}, ["id"], poll=True)
def command_output(id):
    s = _mine(id)
    state = (
        "running"
        if s["proc"].poll() is None
        else f"exited with code {s['proc'].returncode}"
    )
    cap = cfg()["result_chars"]
    return (
        f"{state}; output" + (f" (latest {cap} chars)" if cap else "") + ":\n"
        + _read_tail(s["log"], cap)  # cap 0 = all
    )


@guard.tool("Stop a background command and everything it started.", {"id": guard.STR}, ["id"])
def stop_command(id):
    _mine(id)
    return stop_server(id)


def stop_server(id):  # the panel's Stop: any chat's
    assert id in SERVERS, f"no background command {id!r}"
    lifetime.kill(SERVERS.pop(id)["job"])  # the job: node & co. too, even orphans
    return f"background command {id} stopped"


def stop_chat(chat):  # everything this chat's agents left running
    for id in [k for k, s in SERVERS.items() if s["chat"] == chat]:
        stop_server(id)


def _spawn(command, cwd, stdout):  # -> (process, job): stderr joins stdout
    return lifetime.spawn(
        [*ARGV, PRELUDE + command],
        cwd=cwd,
        stdin=subprocess.DEVNULL,
        stdout=stdout,
        stderr=subprocess.STDOUT,
        env=C.PWSH_ENV,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )


DRAFT_CHARS = 16_000  # live stream cap per draft event: enough tail for the UI without bloating SSE
DRAFT_EVERY = 0.15    # seconds between live output updates


def shell(command, cwd, on_output=None, stop=None):  # on_output: gets the live output's tail; stop: a threading.Event that kills the command
    p, job = _spawn(command, cwd, subprocess.PIPE)
    t = cfg()["cmd_timeout"]
    stop = stop or threading.Event()
    chunks = []

    def drain():
        text, last = "", 0.0
        dec = io.IncrementalNewlineDecoder(codecs.getincrementaldecoder("utf-8")("replace"), translate=True)  # \r\n and a progress bar's lone \r -> \n
        with contextlib.suppress(OSError), p.stdout:  # a killed command's pipe may break: what was read stays
            while data := p.stdout.read1(4096):
                chunks.append(data)
                if on_output:
                    text = (text + dec.decode(data))[-DRAFT_CHARS:]
                    if (now := time.monotonic()) - last >= DRAFT_EVERY:
                        last = now
                        on_output(text)
        if on_output and (text := (text + dec.decode(b"", final=True))[-DRAFT_CHARS:]):  # final: a character cut at the end
            on_output(text)

    reader = threading.Thread(target=drain, daemon=True)
    reader.start()
    deadline, head = time.monotonic() + t, None
    while reader.is_alive() or p.poll() is None:  # over when nobody holds the output: a child left behind by the command counts
        if stop.wait(0.05) or time.monotonic() > deadline:
            lifetime.kill(job)  # the whole job dies: npm & co. spawn children that would keep the output pipe open
            head = "stopped" if stop.is_set() else f"TIMED OUT after {t} s, killed"
            reader.join(5)
            with contextlib.suppress(subprocess.TimeoutExpired):
                p.wait(5)
            break
    else:
        assert lifetime.K.CloseHandle(job), "CloseHandle failed"
    out = b"".join(chunks)
    return clip(f"{head or f'exit code {p.returncode}'}\n{out.decode('utf-8', 'replace')}".replace("\r\n", "\n"))  # pwsh and Windows tools end lines with CRLF


async def run_shell(command, cwd, on_output=None):  # Stop kills the command and the run ends after it: no output can arrive later
    stop = threading.Event()
    work = asyncio.ensure_future(asyncio.to_thread(shell, command, cwd, on_output, stop))
    try:
        return await asyncio.shield(work)
    except asyncio.CancelledError:
        stop.set()
        await work
        raise


CHECK = re.compile(r"^check:[ \t]*(\S.*?)\s*$", re.M)  # the line in a project's AGENT.md: check: npx tsc --noEmit


def check_command(project):  # the check: line of the project's AGENT.md (read fresh: the model may just have written it), or None
    notes = Path(project) / "AGENT.md"
    return m[1] if notes.exists() and (m := CHECK.search(notes.read_text("utf-8"))) else None


def green(project):  # the project's check passed when it last ran, and AGENT.md still names that command
    r = C.read_json(C.CHECKS).get(Path(project).resolve().as_posix())
    return bool(r and r["ok"] and r["cmd"] == check_command(project))


async def check(project, files, emit):  # runs the project's check once, after a step that changed `files`; its result for the model, None without a check line
    if not (cmd := check_command(project)):
        return None
    if (d := await command_ok("check", cmd, project, emit)) is None:  # same approvals as run_command
        return f"CHECK {cmd}: denied"
    head, _, out = (await run_shell(cmd, d)).partition("\n")
    C.save_json(C.CHECKS, C.read_json(C.CHECKS) | {d.as_posix(): {"cmd": cmd, "ok": head == "exit code 0", "head": head[:200], "at": datetime.now().isoformat(timespec="seconds")}})  # the project page shows the newest
    if head == "exit code 0":
        return f"CHECK {cmd}: exit 0"
    names = {Path(f).name for f in files}  # lines naming a changed file come first (its path in the project contains its name)
    lines = sorted(out.splitlines(), key=lambda l: not any(n in l for n in names))
    return "\n".join([f"CHECK {cmd}: {head}", *lines])[:3000]
