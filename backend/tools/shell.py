import asyncio, itertools, os, re, shutil, subprocess, tempfile, time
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
    r"[;&|<>`\n\r]|\$\("
)  # chained/redirected commands always ask: an allowed prefix can't smuggle more in
SERVERS, SERVER_IDS, SERVER_WARMUP = (
    {},
    itertools.count(1),
    6,
)  # background commands: id -> {proc, log, command, cwd}; seconds of first output run_command(background) waits for

_SIMPLE_CMD = re.compile(r"^[A-Za-z0-9_./:@+-]+(?:[ \t]+[A-Za-z0-9_./:@+-]+)*$")
_BASH_BUILTINS = frozenset(
    "alias bg bind break builtin caller cd command compgen complete continue declare dirs disown echo enable eval exec exit export false fc fg getopts hash help history jobs kill let local logout mapfile popd printf pushd pwd read readarray readonly return set shift shopt source suspend test times trap true type typeset ulimit umask unalias unset wait".split()
)
_WHICH_CACHE = {}
_MISSING = object()


def _direct_argv(command):  # safe direct .exe argv skipping bash.exe (~35ms MSYS2 init), or None to run via bash
    s = command.strip()
    if not s or not _SIMPLE_CMD.match(s):
        return None
    argv = s.split()
    cmd = argv[0]
    if cmd in _BASH_BUILTINS or "/" in cmd or any(a.startswith("/") for a in argv):
        return None
    path_env = C.SHELL_ENV.get("PATH", "")
    key = (cmd, path_env)
    exe = _WHICH_CACHE.get(key, _MISSING)
    if exe is _MISSING:
        found = shutil.which(cmd, path=path_env)
        exe = found if found and found.lower().endswith(".exe") and not found.startswith((".\\", "./")) else None
        if len(_WHICH_CACHE) > 256:
            _WHICH_CACHE.clear()
        _WHICH_CACHE[key] = exe
    return [exe, *argv[1:]] if exe else None


def _argv(command, shell):  # what Popen takes. bash: today's; cmd is ONE command-line string, a list's \" escapes mean nothing to it
    if shell == "bash":
        return _direct_argv(command) or [C.BASH, "-c", command]  # the direct fast path is bash-only: `ls`/`sort` under cmd must not become Git's usr/bin ones
    if shell == "powershell":
        return [shutil.which("pwsh") or "powershell.exe", "-NoProfile", "-NonInteractive", "-Command", "[Console]::OutputEncoding=[Text.Encoding]::UTF8; " + command]
    assert shell == "cmd", f"shell must be bash, powershell or cmd: {shell!r}"
    return f'cmd.exe /d /s /c "chcp 65001>nul & {command}"'


def _env(shell):  # SHELL_ENV puts Git's usr/bin first on PATH: only bash wants that
    return C.SHELL_ENV if shell == "bash" else C.SHELL_ENV | {"PATH": os.environ["PATH"]}


async def command_ok(
    tool, command, cwd, emit, shell="bash"
):  # -> the folder to run in, or None if denied. Free if an allowed prefix of its project matches
    d = local_path(cwd)
    assert d.is_dir(), f"not a folder: {cwd}"
    project, chained = project_of(d), SHELL_OPS.search(command)
    scratch = d.is_relative_to(C.TMP)  # a no-project chat folder: nothing "Always" can be granted on it
    perms = load_perms()
    trust = perms.get(project, {}).get("trust")
    if trust and not RUN.get()["web"]:
        return d
    allowed = perms.get(project, {"allow": []})["allow"] + perms.get("*", {"allow": []})["allow"]  # "*": prefixes for every project
    if shell != "bash":  # saved prefixes are bash's: powershell/cmd ask every time (the trust above still frees them)
        allowed, chained = [], True  # chained: no prefix option either
    if chained or not any(command == a or command.startswith(a + " ") for a in allowed):
        words = command.split()  # prefix = "npm test", "python app.py"; never a flag ("python -c", "bash -c", "rm -rf" would allow anything)
        prefix = (
            None if chained or words[1:] and words[1][0] == "-" else " ".join(words[:2])
        )
        choice = await guard.approve(
            emit,
            f"{tool}{'' if shell == 'bash' else ' (' + shell + ')'}{'' if scratch else ' in ' + d.as_posix()}\n{command}"  # a no-project chat's folder is no place to name: the page already says No project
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
    "Run a command in your workspace (e.g. python app.py, npm test). Bash by default (discard output to /dev/null, not nul); shell=powershell or cmd for Windows commands. Returns exit code and output.",
    {
        "command": guard.STR,
        "cwd": {"type": "string", "description": guard.WS_PATH},
        "background": {"type": "boolean", "description": "true for commands that keep running (npm run dev): returns an id and the first output"},
        "shell": {"type": "string", "enum": ["bash", "powershell", "cmd"], "description": "default bash"},
    },
    ["command"],
)
async def run_command(command, cwd=None, emit=None, background=False, shell="bash"):
    cwd = cwd or workdir().as_posix()
    if (d := await command_ok("run_command", command, cwd, emit, shell)) is None:
        return guard.DENIED
    await checkpoint_once(project_of(d), emit)
    RUN.get()["web"] |= bool(
        NET.search(command)
    )  # its output is web content too: the next commands ask again
    if not background:
        return await asyncio.to_thread(execute, command, d, shell)
    sid = str(
        next(SERVER_IDS)
    )  # background: output goes to a temp log file, read with command_output
    log = Path(tempfile.gettempdir()) / f"agent-server-{sid}.log"
    with log.open("wb") as f:  # the child keeps its own handle
        proc, job = lifetime.spawn(
            _argv(command, shell),
            cwd=d,
            stdin=subprocess.DEVNULL,
            stdout=f,
            stderr=subprocess.STDOUT,
            env=_env(shell),
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
    SERVERS[sid] = {"proc": proc, "job": job, "log": log, "command": command, "cwd": d.as_posix()}
    deadline = time.monotonic() + SERVER_WARMUP  # most dev servers print their URL or their error by then; stop waiting early if it already exited
    while (rem := deadline - time.monotonic()) > 0:
        if proc.poll() is not None:
            break
        await asyncio.sleep(min(0.05, rem))
    return f"background id {sid}\n" + command_output(sid)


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
    assert id in SERVERS, f"no background command {id!r}; running: {list(SERVERS)}"
    s = SERVERS[id]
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
    assert id in SERVERS, f"no background command {id!r}; running: {list(SERVERS)}"
    lifetime.kill(SERVERS.pop(id)["job"])  # the job: node & co. too, even orphans
    return f"background command {id} stopped"


def execute(
    command, cwd, shell="bash"
):  # ponytail: stopping the run doesn't kill a running command; C.CMD_TIMEOUT bounds it
    p, job = lifetime.spawn(
        _argv(command, shell),
        cwd=cwd,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        env=_env(shell),
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    try:
        out, head = (
            p.communicate(timeout=(t := cfg()["cmd_timeout"]))[0],
            f"exit code {p.returncode}",
        )
    except (
        subprocess.TimeoutExpired
    ):  # the whole job dies: npm & co. spawn children that would keep the output pipe open
        lifetime.kill(job)
        out, head = p.communicate(timeout=5)[0], f"TIMED OUT after {t} s, killed"
    else:
        assert lifetime.K.CloseHandle(job), "CloseHandle failed"
    return clip(f"{head}\n{out.decode('utf-8', 'replace')}")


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
    head, _, out = (await asyncio.to_thread(execute, cmd, d)).partition("\n")
    C.save_json(C.CHECKS, C.read_json(C.CHECKS) | {d.as_posix(): {"cmd": cmd, "ok": head == "exit code 0", "head": head[:200], "at": datetime.now().isoformat(timespec="seconds")}})  # the project page shows the newest
    if head == "exit code 0":
        return f"CHECK {cmd}: exit 0"
    names = {Path(f).name for f in files}  # lines naming a changed file come first (its path in the project contains its name)
    lines = sorted(out.splitlines(), key=lambda l: not any(n in l for n in names))
    return "\n".join([f"CHECK {cmd}: {head}", *lines])[:3000]
