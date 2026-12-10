import asyncio, hashlib, json, os, re, shutil, subprocess, tempfile, threading, time
from pathlib import Path
import config as C
from config import RUN, local_path, project_of
from .search import PRUNE

KEEP = 20  # checkpoints kept per project
_DIFF_SPLIT = re.compile(r"^(?=diff --git )", re.M)
_HEX_OID = re.compile(r"^[0-9a-f]{40}(?:[0-9a-f]{24})?$")

# Bounded immutable OID-keyed caches (git commit subjects, commit-to-commit numstats, commit trees, content-addressed file diffs)
_CACHE_LOCK = threading.Lock()
_CACHE_LIMIT = 512
_SUBJECT_CACHE = {}    # (repo_key, commit_oid) -> subject
_DIFFSTAT_CACHE = {}   # (repo_key, old_oid, new_oid) -> tuple[(adds, dels, path), ...]
_TREE_CACHE = {}       # (repo_key, commit_oid) -> dict[rel_posix, blob_oid]
_FILE_DIFF_CACHE = {}  # (repo_key, commit_oid, rel, disk_oid) -> (adds, dels, patch) | None
_AUTOCRLF_CACHE = {}   # repo_key -> bool (core.autocrlf is true/input)


def _cache_put(cache, key, val):
    with _CACHE_LOCK:
        if len(cache) >= _CACHE_LIMIT:
            for k in list(cache)[: _CACHE_LIMIT // 2]:
                del cache[k]
        cache[key] = val


def _cache_get(cache, key, default=None):
    with _CACHE_LOCK:
        return cache.get(key, default)


def snap_repo(project):  # a git-less project's snapshot repo: inside its .rienda/, which ignores itself
    return Path(project) / ".rienda/checkpoints"


def _repo_key(project):
    return Path(project).resolve().as_posix()


def _git_dir(project):  # existing standard git dir (own .git dir or bare snap_repo), else None
    p = Path(project)
    g = p / ".git"
    if g.is_dir():
        return g
    if not g.exists() and (d := snap_repo(project)).is_dir():
        return d
    return None


def _loose_agent_refs(project):  # sorted [(refname, oid)] directly from loose refs when unambiguous, else None
    gd = _git_dir(project)
    if gd is None or (gd / "reftable").exists():
        return None
    packed = gd / "packed-refs"
    if packed.is_file():
        try:
            if b"refs/agent/" in packed.read_bytes():
                return None
        except OSError:
            return None
    refs_dir = gd / "refs/agent"
    if not refs_dir.is_dir():
        return []
    out = []
    try:
        with os.scandir(refs_dir) as it:
            for e in it:
                if not e.is_file(follow_symlinks=False):
                    return None
                with open(e.path, "rb") as fh:
                    oid = fh.read().strip().decode("ascii", "replace")
                if not _HEX_OID.match(oid):
                    return None
                out.append((f"refs/agent/{e.name}", oid))
    except OSError:
        return None
    out.sort()
    return out


def git(
    project, *a, index=None, strip=True, input=None
):  # git on a project's snapshots: in its own repo, or in .rienda/checkpoints (the project's files are untouched; .rienda ignores itself)
    p = Path(project)
    extra = {"GIT_INDEX_FILE": str(index)} if index else None
    rienda = p / ".rienda"
    if rienda.is_dir() and not (rienda / ".gitignore").exists():  # a .rienda from before v1.6.25 has no .gitignore: undo's clean would delete .rienda/out, listing would count it
        C.rienda_dir(project)
    if not (p / ".git").exists():
        d = snap_repo(project)
        if not d.exists() and (old := C.HOME / "checkpoints" / p.name).exists():  # the old global location: moved once, undo history kept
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


def _refs_with_subjects(project, desc=False):  # [(refname, oid, subject)]
    rkey = _repo_key(project)
    loose = _loose_agent_refs(project)
    if loose is not None:
        if desc:
            loose.reverse()
        missing = []
        with _CACHE_LOCK:
            for _, oid in loose:
                if (rkey, oid) not in _SUBJECT_CACHE and oid not in missing:
                    missing.append(oid)
        if missing:
            raw = git(project, "show", "-s", "--format=%H%x00%s", *missing, strip=False)
            for line in raw.splitlines():
                oid, sep, subj = line.partition("\0")
                if sep:
                    _cache_put(_SUBJECT_CACHE, (rkey, oid), subj)
        with _CACHE_LOCK:
            return [(ref, oid, _SUBJECT_CACHE.get((rkey, oid), "")) for ref, oid in loose]
    raw = git(project, "for-each-ref", f"--sort={'-' if desc else ''}refname", "--format=%(refname)%00%(objectname)%00%(contents:subject)", "refs/agent")
    out = []
    for line in raw.splitlines():
        ref, oid, subj = line.split("\0", 2)
        _cache_put(_SUBJECT_CACHE, (rkey, oid), subj)
        out.append((ref, oid, subj))
    return out


def checkpoint(
    project,
):  # snapshot of the working tree as refs/agent/<ts>, without touching branch, HEAD or index. -> the trace line
    ts = time.strftime("%Y%m%d-%H%M%S")
    p = Path(project)
    has_git = (p / ".git").exists()
    own = has_git and (idx := p / ".git/index").is_file()
    tmp = Path(tempfile.mkdtemp()) if has_git else None
    index = tmp / "index" if tmp is not None else None  # a .rienda/checkpoints repo has an index of its own to reuse
    C.rienda_dir(project)  # its .gitignore first: git add must never take .rienda along
    try:
        if own:
            shutil.copyfile(idx, index)  # a warm index: git doesn't rehash every file
        git(project, "add", "-A", index=index)
        msg = "agent checkpoint " + json.dumps({"chat": RUN.get().get("chat"), "title": RUN.get().get("title", "")})  # the JSON trailer: which chat made it; listing() reads it back
        commit = git(
            project,
            "-c",
            "user.name=agent",
            "-c",
            "user.email=agent@localhost",
            "commit-tree",
            git(project, "write-tree", index=index),
            "-m",
            msg,
        )
        new_ref = f"refs/agent/{ts}"
        loose = _loose_agent_refs(project)
        existing = [r for r, _ in loose] if loose is not None else git(project, "for-each-ref", "--format=%(refname)", "refs/agent").splitlines()
        all_refs = sorted(set(existing) | {new_ref}, reverse=True)
        cmds = [f"update {new_ref}\0{commit}\0\0"] + [f"delete {old}\0\0" for old in all_refs[KEEP:] if old != new_ref]
        git(project, "update-ref", "--stdin", "-z", input="".join(cmds))
        _cache_put(_SUBJECT_CACHE, (_repo_key(project), commit), msg)
        return f"checkpoint {new_ref} in {project} (undo: python backend/main.py undo {project} {new_ref})"
    finally:
        if tmp is not None:
            shutil.rmtree(tmp, ignore_errors=True)


def undo(
    project, ref=None
):  # the project's files back to a checkpoint (default: the newest): changes reverted, files created since removed
    project = project_of(local_path(project))
    assert ref is None or ref.startswith("refs/agent/"), f"not a checkpoint: {ref!r}"
    if ref is None:
        loose = _loose_agent_refs(project)
        if loose is not None:
            ref = loose[-1][0] if loose else ""
        else:
            ref = git(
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


def _batch_diffstats(project, rkey, pairs):  # populate _DIFFSTAT_CACHE for uncached (old_oid, new_oid) pairs using batched git diff-tree --stdin
    pending = []
    seen = set()
    with _CACHE_LOCK:
        for old_oid, new_oid in pairs:
            if old_oid == new_oid:
                _DIFFSTAT_CACHE[(rkey, old_oid, new_oid)] = ()
            elif (rkey, old_oid, new_oid) not in _DIFFSTAT_CACHE and (old_oid, new_oid) not in seen:
                seen.add((old_oid, new_oid))
                pending.append((old_oid, new_oid))
    while pending:
        batch, rest, used_new = [], [], set()
        for pair in pending:
            if pair[1] in used_new:
                rest.append(pair)
            else:
                used_new.add(pair[1])
                batch.append(pair)
        inp = "".join(f"{new_oid} {old_oid}\n" for old_oid, new_oid in batch)
        raw = git(project, "-c", "core.quotepath=off", "diff-tree", "--stdin", "-r", "--no-renames", "--numstat", input=inp, strip=False)
        by_new = {}
        cur = None
        for line in raw.splitlines():
            if "\t" not in line:
                cur = line
                by_new[cur] = []
            elif cur is not None:
                by_new[cur].append(tuple(line.split("\t", 2)))
        for old_oid, new_oid in batch:
            _cache_put(_DIFFSTAT_CACHE, (rkey, old_oid, new_oid), tuple(by_new.get(new_oid, ())))
        pending = rest


def listing(project):  # the project's checkpoints, newest first: {ref, at (local time), chat, title (the JSON trailer; old ones have none), files (first 3), n (how many), adds, dels}. The counts are what changed after the checkpoint until the next one, the newest until now = what Restore to it reverts. Creates no snapshot repo
    if not has_repo(project):
        return []
    refs = _refs_with_subjects(project, desc=True)
    if not refs:
        return []
    rkey = _repo_key(project)
    if len(refs) > 1:
        _batch_diffstats(project, rkey, [(refs[i][1], refs[i - 1][1]) for i in range(1, len(refs))])
    # Working tree vs newest checkpoint (i == 0): copy the existing index so only changed files are hashed
    tmp = Path(tempfile.mkdtemp())
    try:
        p = Path(project)
        idx = p / ".git/index" if (p / ".git").exists() else snap_repo(project) / "index"
        if idx.is_file():
            shutil.copyfile(idx, tmp / "index")
        git(project, "add", "-A", index=tmp / "index")
        stat0 = git(project, "-c", "core.quotepath=off", "diff", "--no-renames", "--numstat", "--cached", refs[0][1], index=tmp / "index").splitlines()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    out = []
    for i, (ref, oid, subject) in enumerate(refs):
        rows = [l.split("\t", 2) for l in stat0] if i == 0 else _cache_get(_DIFFSTAT_CACHE, (rkey, oid, refs[i - 1][1]), ())
        ts = ref.removeprefix("refs/agent/")
        meta = json.loads(subject.removeprefix("agent checkpoint").strip() or "{}")
        out.append({"ref": ref, "at": f"{ts[:4]}-{ts[4:6]}-{ts[6:8]}T{ts[9:11]}:{ts[11:13]}:{ts[13:]}", "chat": meta.get("chat"), "title": meta.get("title", ""),
                    "files": [r[2] for r in rows][:3], "n": len(rows), "adds": sum(int(r[0]) for r in rows if r[0] != "-"), "dels": sum(int(r[1]) for r in rows if r[1] != "-")})
    return out


def has_repo(project):  # its own .git or a snapshot repo already exists: asking git() then creates nothing
    p = Path(project)
    return (p / ".git").exists() or snap_repo(project).exists() or (C.HOME / "checkpoints" / p.name).exists()  # the old repo counts: git() moves it


def chat_base(project, chat):  # the oldest checkpoint this chat made = the project as it was before the chat's first change (the JSON trailer names the chat); None when it made none, or its oldest was pruned (KEEP)
    if not has_repo(project):
        return None
    target = str(chat)
    for ref, _, subject in _refs_with_subjects(project, desc=False):
        if str(json.loads(subject.removeprefix("agent checkpoint").strip() or "{}").get("chat")) == target:
            return ref


def ignored(project):  # what git ignores there (.gitignore, the snapshot repo's PRUNE excludes; "dir/" for whole folders): not listed as its files, and `git add` refuses it
    return frozenset(git(project, "-c", "core.quotepath=off", "ls-files", "--others", "--ignored", "--exclude-standard", "--directory").splitlines()) if has_repo(project) else frozenset()


def _resolve_ref_oid(project, ref):
    loose = _loose_agent_refs(project)
    if loose is not None:
        if ref is None:
            return loose[-1][1] if loose else None
        for r, oid in loose:
            if r == ref:
                return oid
    if ref is None:
        return git(project, "for-each-ref", "--sort=-refname", "--count=1", "--format=%(objectname)", "refs/agent") or None
    return git(project, "rev-parse", "--verify", ref)


def _get_tree(project, rkey, commit_oid):  # cached {rel_posix: blob_oid} of an immutable checkpoint commit
    tree = _cache_get(_TREE_CACHE, (rkey, commit_oid))
    if tree is not None:
        return tree
    raw = git(project, "-c", "core.quotepath=off", "ls-tree", "-r", "-z", commit_oid, strip=False)
    tree = {}
    for entry in raw.split("\0"):
        if entry:
            meta, _, path = entry.partition("\t")
            tree[path] = meta.rsplit(" ", 1)[1]
    _cache_put(_TREE_CACHE, (rkey, commit_oid), tree)
    return tree


def _is_autocrlf(project, rkey):
    val = _cache_get(_AUTOCRLF_CACHE, rkey)
    if val is None:
        r = subprocess.run(
            ["git", "config", "--get", "core.autocrlf"],
            cwd=project,
            env=C.SHELL_ENV,
            capture_output=True,
            text=True,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        val = r.stdout.strip().lower() in ("true", "input")
        _cache_put(_AUTOCRLF_CACHE, rkey, val)
    return val


def changes(
    project, rels, ref=None
):  # {rel: (adds, dels, patch)} of these files (none ignored) against a checkpoint (ref; default the newest = what undo would revert); {} without one. Creates no snapshot repo (git add only stores the files' blobs)
    if not rels or not has_repo(project):
        return {}
    commit_oid = _resolve_ref_oid(project, ref)
    if not commit_oid:
        return {}
    rkey = _repo_key(project)
    tree = _get_tree(project, rkey, commit_oid)
    root = Path(project)
    has_attrs = (root / ".gitattributes").exists()
    out = {}
    dirty = []  # (rel, disk_oid, exists)
    for rel in dict.fromkeys(rels):
        p = root / rel
        ref_oid = tree.get(rel)
        if p.is_file() and not p.is_symlink():
            data = p.read_bytes()
            disk_oid = hashlib.sha1(f"blob {len(data)}\0".encode() + data).hexdigest()
            if ref_oid == disk_oid and len(ref_oid) == 40:
                continue  # byte-for-byte identical to checkpoint
            if not has_attrs and ref_oid and len(ref_oid) == 40 and b"\r\n" in data:
                lf = data.replace(b"\r\n", b"\n")
                if hashlib.sha1(f"blob {len(lf)}\0".encode() + lf).hexdigest() == ref_oid and _is_autocrlf(project, rkey):
                    continue  # autocrlf normalizes CRLF -> LF identically to checkpoint
            ck = (rkey, commit_oid, rel, disk_oid)
            with _CACHE_LOCK:
                hit = ck in _FILE_DIFF_CACHE
                val = _FILE_DIFF_CACHE.get(ck)
            if hit:
                if val is not None:
                    out[rel] = val
                continue
            dirty.append((rel, disk_oid, True))
        elif p.exists() or p.is_symlink():
            dirty.append((rel, None, True))
        else:
            if ref_oid is None:
                continue  # absent in both checkpoint and disk
            ck = (rkey, commit_oid, rel, None)
            with _CACHE_LOCK:
                hit = ck in _FILE_DIFF_CACHE
                val = _FILE_DIFF_CACHE.get(ck)
            if hit:
                if val is not None:
                    out[rel] = val
                continue
            dirty.append((rel, None, False))
    if not dirty:
        return out
    dirty_rels = [r for r, _, _ in dirty]
    existing = [r for r, _, ex in dirty if ex]
    tmp = Path(tempfile.mkdtemp())
    try:
        i = tmp / "index"
        if existing:
            git(project, "add", "-A", "--", *existing, index=i)  # these files as they are now, new ones too
        raw = git(project, "-c", "core.quotepath=off", "diff", "--cached", "--no-renames", "--numstat", "-p", commit_oid, "--", *dirty_rels, index=i, strip=False)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    got = {}
    if raw:
        stats_part, sep, patch_part = raw.partition("\n\ndiff --git ")
        assert sep, raw
        stats = stats_part.splitlines()
        parts = _DIFF_SPLIT.split("diff --git " + patch_part)[1:]  # same order as numstat; only headers start a line with it (content lines start with " ", + or -)
        assert len(parts) == len(stats), (stats, patch_part)
        for line, part in zip(stats, parts):
            adds, dels, rel = line.split("\t", 2)
            if adds != "-":  # binary
                got[rel] = (int(adds), int(dels), part.rstrip("\n"))
    for rel, disk_oid, ex in dirty:
        val = got.get(rel)
        if not (ex and disk_oid is None):  # skip caching non-regular files/symlinks
            _cache_put(_FILE_DIFF_CACHE, (rkey, commit_oid, rel, disk_oid), val)
        if val is not None:
            out[rel] = val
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
