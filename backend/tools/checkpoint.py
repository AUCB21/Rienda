import asyncio, contextlib, json, re, shutil, subprocess, tempfile, threading
from datetime import datetime, timedelta
from pathlib import Path
import config as C
from config import RUN, local_path, project_of
from .search import PRUNE

LOCK = threading.Lock()  # one snapshot at a time: chats that share a project share its snapshot repo's index
KEEP = 20  # checkpoints kept per project
_DIFF_SPLIT = re.compile(r"^(?=diff --git )", re.M)


@contextlib.contextmanager
def _scratch():  # a temp folder for a private git index, removed after
    tmp = Path(tempfile.mkdtemp())
    try:
        yield tmp
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def snap_repo(project):  # a git-less project's snapshot repo: inside its .rienda/, which ignores itself
    return Path(project) / ".rienda/checkpoints"


def _refs(project, desc=False):  # [(refname, subject)] of the checkpoints
    out = git(project, "for-each-ref", f"--sort={'-' if desc else ''}refname", "--format=%(refname) %(contents:subject)", "refs/agent").splitlines()
    return [(r, s) for r, _, s in (l.partition(" ") for l in out)]


def git(
    project, *a, index=None, strip=True, input=None
):  # git on a project's snapshots: in its own repo, or in .rienda/checkpoints (the project's files are untouched; .rienda ignores itself)
    p = Path(project)
    extra = {"GIT_INDEX_FILE": str(index)} if index else None
    if not (p / ".git").exists():
        d = snap_repo(project)
        if not d.exists():
            C.rienda_dir(project)
            subprocess.run(
                ["git", "init", "-q", "--bare", str(d)],
                check=True,
                capture_output=True,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
            (d / "info/exclude").write_text(
                "".join(f"{x}/\n" for x in sorted(PRUNE))
            )  # no .gitignore to go by
        extra = (extra or {}) | {"GIT_DIR": str(d), "GIT_WORK_TREE": project}
    env = C.SHELL_ENV | extra if extra else C.SHELL_ENV
    r = subprocess.run(
        ["git", *a],
        cwd=project,
        env=env,
        input=input,
        capture_output=True,
        encoding="utf-8",  # not the ANSI codepage: a diff with "·" or "÷" made the reader thread die and stdout None
        errors="replace",
        timeout=60,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    assert r.returncode == 0, r.stderr.strip() or f"git {a[0]} exit code {r.returncode}"
    return r.stdout.strip() if strip else r.stdout  # strip=False: a patch's last line may be a blank context line, " "



def checkpoint(
    project,
):  # snapshot of the working tree as refs/agent/<ts>, without touching branch, HEAD or index. -> the trace line
    p = Path(project)
    has_git = (p / ".git").exists()
    own = has_git and (idx := p / ".git/index").is_file()
    C.rienda_dir(project)  # its .gitignore first: git add must never take .rienda along
    with LOCK, _scratch() as tmp:
        index = tmp / "index" if has_git else None  # a .rienda/checkpoints repo has an index of its own to reuse
        if own:
            shutil.copyfile(idx, index)  # a warm index: git doesn't rehash every file
        git(project, "add", "-A", index=index)
        commit = git(
            project,
            "-c",
            "user.name=agent",
            "-c",
            "user.email=agent@localhost",
            "commit-tree",
            git(project, "write-tree", index=index),
            "-m",
            "agent checkpoint " + json.dumps({"chat": RUN.get().get("chat"), "title": RUN.get().get("title", "")}),  # the JSON trailer: which chat made it; listing() reads it back
        )
        ts = datetime.now().strftime("%Y%m%d-%H%M%S-%f")  # microseconds: two in one second don't overwrite each other
        git(project, "update-ref", f"refs/agent/{ts}", commit)
        _drop(project, [r for r, _ in _refs(project, desc=True)[KEEP:]])
        return f"checkpoint refs/agent/{ts} in {project} (undo: python backend/main.py undo {project} refs/agent/{ts})"


def undo(
    project, ref=None
):  # the project's files back to a checkpoint (default: the newest): changes reverted, files created since removed
    project = project_of(local_path(project))
    assert ref is None or ref.startswith("refs/agent/"), f"not a checkpoint: {ref!r}"
    ref = ref or next((r for r, _ in _refs(project, desc=True)), "")
    assert ref, f"no checkpoint in {project}"
    with _scratch() as tmp:
        git(project, "read-tree", ref, index=tmp / "index")
        git(
            project, "clean", "-fd", index=tmp / "index"
        )  # with the checkpoint as index, "untracked" = created since; ignored files stay
        git(
            project, "checkout-index", "-a", "-f", index=tmp / "index"
        )  # (git restore fails on a checkpoint of an empty folder)
    return f"{project} restored to {ref}"


def listing(project):  # the project's checkpoints, newest first: {ref, at (local time), chat, title (the JSON trailer; old ones have none), files (first 3), n (how many), adds, dels}. The counts are what changed after the checkpoint until the next one, the newest until now = what Restore to it reverts. Creates no snapshot repo
    if not has_repo(project):
        return []
    out = []
    refs = [l.split(" ", 2) for l in git(project, "for-each-ref", "--sort=-refname", "--format=%(objectname) %(refname) %(contents:subject)", "refs/agent").splitlines()]
    stats = {oid: [] for oid, _, _ in refs}
    if refs:
        with _scratch() as tmp:  # the newest: until the working tree, through a copy of the index git already has, so only changed files are hashed
            idx = Path(project) / ".git/index" if (Path(project) / ".git").exists() else snap_repo(project) / "index"
            if idx.is_file():
                shutil.copyfile(idx, tmp / "index")
            git(project, "add", "-A", index=tmp / "index")
            stats[refs[0][0]] = git(project, "-c", "core.quotepath=off", "diff", "--no-renames", "--numstat", "--cached", refs[0][0], index=tmp / "index").splitlines()
    older = {refs[i - 1][0]: refs[i][0] for i in range(1, len(refs))}  # each older one: until the next, all pairs in one diff-tree ("<newer> <older>" diffs older to newer; it prints the newer id, then its numstat, nothing for no change)
    if older:
        for l in git(project, "-c", "core.quotepath=off", "diff-tree", "--stdin", "--no-renames", "--numstat", "-r", input="".join(f"{a} {b}\n" for a, b in older.items())).splitlines():
            if "\t" in l:
                stats[cur].append(l)
            else:
                cur = older[l]
    for oid, ref, subject in refs:
        rows = [l.split("\t", 2) for l in stats[oid]]
        ts = ref.removeprefix("refs/agent/")
        meta = json.loads(subject.removeprefix("agent checkpoint").strip() or "{}")
        out.append({"ref": ref, "at": f"{ts[:4]}-{ts[4:6]}-{ts[6:8]}T{ts[9:11]}:{ts[11:13]}:{ts[13:15]}", "chat": meta.get("chat"), "title": meta.get("title", ""),
                    "files": [r[2] for r in rows][:3], "n": len(rows), "adds": sum(int(r[0]) for r in rows if r[0] != "-"), "dels": sum(int(r[1]) for r in rows if r[1] != "-")})
    return out


def _chat(subject):  # the chat that made a checkpoint, from its JSON trailer
    return json.loads(subject.removeprefix("agent checkpoint").strip() or "{}").get("chat")


def expire(pinned, log):  # at startup: every project's checkpoints older than C.EXPIRE_DAYS, except those of pinned chats
    cut = f"refs/agent/{(datetime.now() - timedelta(days=C.EXPIRE_DAYS)).strftime('%Y%m%d-%H%M%S')}"
    for project in filter(has_repo, C.projects()):
        try:
            with LOCK:
                old = [r for r, s in _refs(project) if r < cut and str(_chat(s)) not in pinned]
                _drop(project, old)
        except (AssertionError, OSError, subprocess.TimeoutExpired) as e:  # one broken repo must not keep the others' forever
            log(f"checkpoints of {project} not cleaned: {e}")
            continue
        if old:
            log(f"deleted {len(old)} checkpoints of {project}: older than {C.EXPIRE_DAYS} days")


def _drop(project, refs):
    if refs:
        git(project, "update-ref", "--stdin", "-z", input="".join(f"delete {r}\0\0" for r in refs))
        git(project, "gc", "--auto", "--quiet")  # their objects


def has_repo(project):  # its own .git or a snapshot repo already exists: asking git() then creates nothing
    p = Path(project)
    return (p / ".git").exists() or snap_repo(project).exists()


def chat_base(project, chat):  # the oldest checkpoint this chat made = the project as it was before the chat's first change (the JSON trailer names the chat); None when it made none, or its oldest was pruned (KEEP)
    if not has_repo(project):
        return None
    for ref, subject in _refs(project):
        if str(_chat(subject)) == str(chat):
            return ref


def ignored(project):  # what git ignores there (.gitignore, the snapshot repo's PRUNE excludes; "dir/" for whole folders): not listed as its files, and `git add` refuses it
    return frozenset(git(project, "-c", "core.quotepath=off", "ls-files", "--others", "--ignored", "--exclude-standard", "--directory").splitlines()) if has_repo(project) else frozenset()


def changes(
    project, rels, ref=None
):  # {rel: (adds, dels, patch)} of these files (none ignored) against a checkpoint (ref; default the newest = what undo would revert); {} without one. Creates no snapshot repo (git add only stores the files' blobs)
    if not has_repo(project):
        return {}
    ref = ref or next((r for r, _ in _refs(project, desc=True)), "")
    if not ref or not rels:
        return {}
    with _scratch() as tmp:
        i = tmp / "index"
        git(project, "update-index", "--add", "--remove", "--", *rels, index=i)  # an empty index plus these files as they are now (new ones too, gone ones not): against the checkpoint, the rest of it is out of the pathspec; add -A errors on a path in neither
        raw = git(project, "-c", "core.quotepath=off", "diff", "--cached", "--no-renames", "--numstat", "-p", ref, "--", *rels, index=i, strip=False)
    stats, _, patch = raw.partition("\n\ndiff --git ")  # numstat lines, a blank line, the patch
    stats = stats.splitlines() if raw else []
    parts = _DIFF_SPLIT.split("diff --git " + patch)[1:] if raw else []  # same order as numstat; only headers start a line with it (content lines start with " ", + or -)
    assert len(parts) == len(stats), (stats, patch)
    out = {}
    for line, part in zip(stats, parts):
        adds, dels, rel = line.split("\t", 2)
        if adds != "-":  # binary
            out[rel] = (int(adds), int(dels), part.rstrip("\n"))
    return out


async def checkpoint_once(
    project, emit
):  # before the first write or command of a project in a run; emit may be None
    if Path(project).is_relative_to(C.TMP):  # a chat folder is scratch, deleted with its chat: no snapshot repo
        return
    if project not in (done := RUN.get()["checkpointed"]):
        text = Path(project).is_dir() and await asyncio.to_thread(checkpoint, project)  # a failure raises: the write/command doesn't happen, nor do later ones; a new folder has nothing to snapshot
        done.add(project)
        if emit and text:
            emit({"type": "nar", "text": text})
