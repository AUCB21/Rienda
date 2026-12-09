import asyncio, json, re, shutil, subprocess, tempfile, time
from pathlib import Path
import config as C
from config import RUN, local_path, project_of
from .search import PRUNE

KEEP = 20  # checkpoints kept per project

def snap_repo(project):  # a git-less project's snapshot repo: inside its .rienda/, which ignores itself
    return Path(project) / ".rienda/checkpoints"


def git(
    project, *a, index=None, strip=True
):  # git on a project's snapshots: in its own repo, or in .rienda/checkpoints (the project's files are untouched; .rienda ignores itself)
    env = C.SHELL_ENV | (
        {"GIT_INDEX_FILE": str(index)} if index else {}
    )  # a separate index: the user's stays as it is
    if (Path(project) / ".rienda").is_dir():  # a .rienda from before v1.6.25 has no .gitignore: undo's clean would delete .rienda/out, listing would count it
        C.rienda_dir(project)
    if not (Path(project) / ".git").exists():
        d = snap_repo(project)
        if not d.exists() and (old := C.HOME / "checkpoints" / Path(project).name).exists():  # the old global location: moved once, undo history kept
            C.rienda_dir(project)
            shutil.move(old, d)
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
        env |= {"GIT_DIR": str(d), "GIT_WORK_TREE": project}
    r = subprocess.run(
        ["git", *a],
        cwd=project,
        env=env,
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
    ts, tmp = time.strftime("%Y%m%d-%H%M%S"), Path(tempfile.mkdtemp())
    own = (idx := Path(project) / ".git/index").is_file()
    index = (
        tmp / "index" if (Path(project) / ".git").exists() else None
    )  # a .rienda/checkpoints repo has an index of its own to reuse
    C.rienda_dir(project)  # its .gitignore first: git add must never take .rienda along
    try:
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
        git(project, "update-ref", f"refs/agent/{ts}", commit)
        for old in git(
            project,
            "for-each-ref",
            "--format=%(refname)",
            "--sort=-refname",
            "refs/agent",
        ).splitlines()[KEEP:]:
            git(project, "update-ref", "-d", old)
        return f"checkpoint refs/agent/{ts} in {project} (undo: python backend/main.py undo {project} refs/agent/{ts})"
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def undo(
    project, ref=None
):  # the project's files back to a checkpoint (default: the newest): changes reverted, files created since removed
    project = project_of(local_path(project))
    assert ref is None or ref.startswith("refs/agent/"), f"not a checkpoint: {ref!r}"
    ref = ref or git(
        project,
        "for-each-ref",
        "--format=%(refname)",
        "--sort=-refname",
        "--count=1",
        "refs/agent",
    )
    assert ref, f"no checkpoint in {project}"
    tmp = Path(tempfile.mkdtemp())
    try:
        git(project, "read-tree", ref, index=tmp / "index")
        git(
            project, "clean", "-fd", index=tmp / "index"
        )  # with the checkpoint as index, "untracked" = created since; ignored files stay
        git(
            project, "checkout-index", "-a", "-f", index=tmp / "index"
        )  # (git restore fails on a checkpoint of an empty folder)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return f"{project} restored to {ref}"


def listing(project):  # the project's checkpoints, newest first: {ref, at (local time), chat, title (the JSON trailer; old ones have none), files (first 3), n (how many), adds, dels}. The counts are what changed after the checkpoint until the next one, the newest until now = what Restore to it reverts. Creates no snapshot repo
    if not has_repo(project):
        return []
    out = []
    refs = git(project, "for-each-ref", "--sort=-refname", "--format=%(refname) %(contents:subject)", "refs/agent").splitlines()
    for i, line in enumerate(refs):
        ref, _, subject = line.partition(" ")
        stat, tmp = [], Path(tempfile.mkdtemp())
        try:
            d = ["-c", "core.quotepath=off", "diff", "--no-renames", "--numstat"]
            if i:
                stat = git(project, *d, ref, refs[i - 1].partition(" ")[0]).splitlines()
            else:  # the working tree: a copy of the index git already has, so only changed files are hashed
                idx = Path(project) / ".git/index" if (Path(project) / ".git").exists() else snap_repo(project) / "index"
                if idx.is_file():
                    shutil.copyfile(idx, tmp / "index")
                git(project, "add", "-A", index=tmp / "index")
                stat = git(project, *d, "--cached", ref, index=tmp / "index").splitlines()
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        rows = [l.split("\t", 2) for l in stat]
        ts = ref.removeprefix("refs/agent/")
        meta = json.loads(subject.removeprefix("agent checkpoint").strip() or "{}")
        out.append({"ref": ref, "at": f"{ts[:4]}-{ts[4:6]}-{ts[6:8]}T{ts[9:11]}:{ts[11:13]}:{ts[13:]}", "chat": meta.get("chat"), "title": meta.get("title", ""),
                    "files": [r[2] for r in rows][:3], "n": len(rows), "adds": sum(int(r[0]) for r in rows if r[0] != "-"), "dels": sum(int(r[1]) for r in rows if r[1] != "-")})
    return out


def has_repo(project):  # its own .git or a snapshot repo already exists: asking git() then creates nothing
    return (Path(project) / ".git").exists() or snap_repo(project).exists() or (C.HOME / "checkpoints" / Path(project).name).exists()  # the old repo counts: git() moves it


def chat_base(project, chat):  # the oldest checkpoint this chat made = the project as it was before the chat's first change (the JSON trailer names the chat); None when it made none, or its oldest was pruned (KEEP)
    if not has_repo(project):
        return None
    for line in git(project, "for-each-ref", "--sort=refname", "--format=%(refname) %(contents:subject)", "refs/agent").splitlines():
        ref, _, subject = line.partition(" ")
        if str(json.loads(subject.removeprefix("agent checkpoint").strip() or "{}").get("chat")) == str(chat):
            return ref


def ignored(project):  # what git ignores there (.gitignore, the snapshot repo's PRUNE excludes; "dir/" for whole folders): not listed as its files, and `git add` refuses it
    return frozenset(git(project, "-c", "core.quotepath=off", "ls-files", "--others", "--ignored", "--exclude-standard", "--directory").splitlines()) if has_repo(project) else frozenset()


def changes(
    project, rels, ref=None
):  # {rel: (adds, dels, patch)} of these files (none ignored) against a checkpoint (ref; default the newest = what undo would revert); {} without one. Creates no snapshot repo (git add only stores the files' blobs)
    if not has_repo(project):
        return {}
    ref = ref or git(project, "for-each-ref", "--sort=-refname", "--count=1", "--format=%(refname)", "refs/agent")
    if not ref or not rels:
        return {}
    tmp = Path(tempfile.mkdtemp())
    try:
        i = tmp / "index"
        git(project, "read-tree", ref, index=i)
        git(project, "add", "-A", "--", *rels, index=i)  # these files as they are now, new ones too
        d = ["-c", "core.quotepath=off", "diff", "--cached", "--no-renames"]
        stats = git(project, *d, "--numstat", ref, "--", *rels, index=i).splitlines()
        patch = git(project, *d, ref, "--", *rels, index=i, strip=False)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    parts = re.split(r"^(?=diff --git )", patch, flags=re.M)[1:]  # same order as numstat; only headers start a line with it (content lines start with " ", + or -)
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
