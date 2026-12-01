import asyncio, atexit, itertools, re, subprocess, tempfile
from datetime import datetime
from pathlib import Path
import config as C
from config import RUN, cfg, clip, grant, load_perms, local_path, project_of, workdir
from . import guard
from .checkpoint import checkpoint_once

NET = re.compile(
    r"\b(curl|wget|iwr|Invoke-WebRequest)\b", re.I
)  # ponytail: the obvious fetchers only; a script that downloads isn't seen
SHELL_OPS = re.compile(
    r"[;&|<>`\n\r]|\$\("
)  # chained/redirected commands always ask: an allowed prefix can't smuggle more in
SERVERS, SERVER_IDS, SERVER_WARMUP = (
    {},
    itertools.count(1),
    6,
)  # background commands: id -> {proc, log, command, cwd}; seconds of first output run_command(background) waits for


async def command_ok(
    tool, command, cwd, emit
):  # -> the folder to run in, or None if denied. Free if an allowed prefix of its project matches
    d = local_path(cwd)
    assert d.is_dir(), f"not a folder: {cwd}"
    project, chained = project_of(d), SHELL_OPS.search(command)
    perms = load_perms()
    trust, allowed = perms.get(project, {}).get("trust"), perms.get(project, {"allow": []})["allow"] + perms.get("*", {"allow": []})["allow"]  # "*": prefixes for every project
    if trust and not RUN.get()["web"]:
        return d
    if chained or not any(command == a or command.startswith(a + " ") for a in allowed):
        words = command.split()  # prefix = "npm test", "python app.py"; never a flag ("python -c", "bash -c", "rm -rf" would allow anything)
        prefix = (
            None if chained or words[1:] and words[1][0] == "-" else " ".join(words[:2])
        )
        choice = await guard.approve(
            emit,
            f"{tool} in {d.as_posix()}\n{command}"
            + ("\ntrust is paused: this chat has web content" if trust else ""),
            {
                "once": "Allow once",
                **(
                    {"always": f"Always allow \u201c{prefix}\u201d in {project}"}
                    if prefix
                    else {}
                ),
                **({"everywhere": f"Always allow “{prefix}” in every project"} if prefix else {}),
                **({} if trust else {"trust": f"Always allow all commands in {project}"}),
                "deny": "Deny",
            },
        )
        if choice == "deny":
            return None
        if choice == "everywhere":
            grant("*", prefix)
        elif choice in ("always", "trust"):
            grant(project, prefix if choice == "always" else None, trust=choice == "trust")
    return d


@guard.tool(
    "Run a bash command in your workspace by default (e.g. python app.py, npm test). Returns exit code and output.",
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
        return await asyncio.to_thread(shell, command, d)
    sid = str(
        next(SERVER_IDS)
    )  # background: output goes to a temp log file, read with command_output
    log = Path(tempfile.gettempdir()) / f"agent-server-{sid}.log"
    with log.open("wb") as f:  # the child keeps its own handle
        proc = subprocess.Popen(
            [C.BASH, "-c", command],
            cwd=d,
            stdin=subprocess.DEVNULL,
            stdout=f,
            stderr=subprocess.STDOUT,
            env=C.SHELL_ENV,
            creationflags=subprocess.CREATE_NO_WINDOW
            | subprocess.CREATE_NEW_PROCESS_GROUP,
        )
    SERVERS[sid] = {"proc": proc, "log": log, "command": command, "cwd": d.as_posix()}
    await asyncio.sleep(
        SERVER_WARMUP
    )  # most dev servers print their URL or their error by then
    return f"background id {sid}\n" + command_output(sid)


@guard.tool("Latest output of a background command, and whether it still runs.", {"id": guard.STR}, ["id"])
def command_output(id):
    assert id in SERVERS, f"no background command {id!r}; running: {list(SERVERS)}"
    s = SERVERS[id]
    state = (
        "running"
        if s["proc"].poll() is None
        else f"exited with code {s['proc'].returncode}"
    )
    return (
        f"{state}; output" + (f" (latest {cap} chars)" if (cap := cfg()["result_chars"]) else "") + ":\n"
        + s["log"].read_text("utf-8", errors="replace")[-cap:]  # cap 0 = all
    )


@guard.tool("Stop a background command and everything it started.", {"id": guard.STR}, ["id"])
def stop_command(id):
    assert id in SERVERS, f"no background command {id!r}; running: {list(SERVERS)}"
    subprocess.run(
        ["taskkill", "/F", "/T", "/PID", str(SERVERS.pop(id)["proc"].pid)],
        capture_output=True,
    )  # /T: node & co. too
    return f"background command {id} stopped"


atexit.register(
    lambda: [stop_command(i) for i in list(SERVERS)]
)  # Ctrl+C on main.py doesn't leave dev servers behind


def shell(
    command, cwd
):  # ponytail: stopping the run doesn't kill a running command; C.CMD_TIMEOUT bounds it
    p = subprocess.Popen(
        [C.BASH, "-c", command],
        cwd=cwd,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        env=C.SHELL_ENV,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    try:
        out, head = (
            p.communicate(timeout=(t := cfg()["cmd_timeout"]))[0],
            f"exit code {p.returncode}",
        )
    except (
        subprocess.TimeoutExpired
    ):  # /T: npm & co. spawn children that would keep the output pipe open
        k = subprocess.run(["taskkill", "/F", "/T", "/PID", str(p.pid)], capture_output=True, text=True)
        assert k.returncode in (0, 128), f"timed out, but taskkill of PID {p.pid} failed ({k.returncode}): {(k.stdout + k.stderr).strip()}"  # 128: it exited meanwhile
        try:
            out, head = p.communicate(timeout=5)[0], f"TIMED OUT after {t} s, killed"
        except subprocess.TimeoutExpired:  # an orphan taskkill /T couldn't see (a dev server) still holds the pipe
            raise AssertionError(f"timed out after {t} s and was killed, but a process it started still holds its output (a server?): start long-running commands with background=true")
    return clip(f"{head}\n{out.decode('utf-8', 'replace')}")


CHECK = re.compile(r"^check:[ \t]*(\S.*?)\s*$", re.M)  # the line in a project's AGENT.md: check: npx tsc --noEmit


def check_command(project):  # the check: line of the project's AGENT.md (read fresh: the model may just have written it), or None
    notes = Path(project) / "AGENT.md"
    return m[1] if notes.exists() and (m := CHECK.search(notes.read_text("utf-8"))) else None


async def check(project, files, emit):  # runs the project's check once, after a step that changed `files`; its result for the model, None without a check line
    if not (cmd := check_command(project)):
        return None
    if (d := await command_ok("check", cmd, project, emit)) is None:  # same approvals as run_command
        return f"CHECK {cmd}: denied"
    head, _, out = (await asyncio.to_thread(shell, cmd, d)).partition("\n")
    C.save_json(C.CHECKS, C.read_json(C.CHECKS) | {Path(project).as_posix(): {"cmd": cmd, "ok": head == "exit code 0", "head": head[:200], "at": datetime.now().isoformat(timespec="seconds")}})  # the project page shows the newest
    if head == "exit code 0":
        return f"CHECK {cmd}: exit 0"
    names = {Path(f).name for f in files}  # lines naming a changed file come first (its path in the project contains its name)
    lines = sorted(out.splitlines(), key=lambda l: not any(n in l for n in names))
    return "\n".join([f"CHECK {cmd}: {head}", *lines])[:3000]
