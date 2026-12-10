import fnmatch, itertools, os, re, time
from operator import attrgetter, itemgetter
from pathlib import Path
from config import clip, local_path
from . import guard

SEARCH_SECONDS = 15
PRUNE = {
    ".git",
    "node_modules",
    ".venv",
    "venv",
    "site-packages",
    "__pycache__",
    "dist",
    "build",
    ".next",
    "target",
    ".rienda",
}  # folders search and find_files never enter

_IS_NT = os.name == "nt"
_REGEX_META = frozenset(r"\.^$*+?{}[]|()")
_SINGLE_ESCAPES = frozenset("dDwWsSbBAZntrfv")
_POOL = None


def _pool():
    global _POOL
    if _POOL is None:
        from concurrent.futures import ThreadPoolExecutor
        _POOL = ThreadPoolExecutor(max_workers=6)
    return _POOL


def _compile_glob(glob):  # None = match all; (True, suffix) = fast ext match; (False, match_fn, sep_only) = compiled regex
    if glob == "*":
        return None
    if glob.startswith("*.") and not any(c in glob[2:] for c in "*?[/\\"):
        return (True, glob[1:].lower() if _IS_NT else glob[1:])
    pat = re.compile(fnmatch.translate(os.path.normcase(glob))).match
    sep_only = ("/" in glob or "\\" in glob) and "[" not in glob
    return (False, pat, sep_only)


def _walk_entries(root, glob, skip=frozenset()):  # yields (rel_posix, DirEntry) in exact sorted pre-order DFS
    matcher = _compile_glob(glob)
    nt = _IS_NT
    has_skip = bool(skip)
    need_norm = bool(matcher and not matcher[0])
    stack = [(str(root), "", "")]
    while stack:
        d, pre, pre_norm = stack.pop()
        dirs, files = [], []
        try:
            with os.scandir(d) as it:
                for e in it:
                    if e.is_dir(follow_symlinks=False):
                        name = e.name
                        if name not in PRUNE and (not has_skip or pre + name + "/" not in skip):
                            dirs.append((name, e.path))
                    elif not e.is_dir():  # matches os.walk(followlinks=False): symlinked dirs are neither entered nor yielded as files
                        files.append(e)
        except OSError:
            continue
        if dirs:
            dirs.sort(key=itemgetter(0), reverse=True)
            for name, path in dirs:
                sub_pre = pre + name + "/"
                sub_norm = (pre_norm + (name.lower() + "\\" if nt else name + "/")) if need_norm else ""
                stack.append((path, sub_pre, sub_norm))
        if files:
            files.sort(key=attrgetter("name"))
            if matcher is None:
                if has_skip:
                    for e in files:
                        rel = pre + e.name
                        if rel not in skip:
                            yield rel, e
                else:
                    for e in files:
                        yield pre + e.name, e
            elif matcher[0]:
                suf = matcher[1]
                for e in files:
                    name = e.name
                    if (name.lower() if nt else name).endswith(suf):
                        rel = pre + name
                        if not has_skip or rel not in skip:
                            yield rel, e
            else:
                _, pat, sep_only = matcher
                for e in files:
                    name = e.name
                    n = name.lower() if nt else name
                    if sep_only:
                        if not (pre_norm and pat(pre_norm + n)):
                            continue
                    elif not (pat(n) or (pre_norm and pat(pre_norm + n))):
                        continue
                    rel = pre + name
                    if not has_skip or rel not in skip:
                        yield rel, e


def walk(
    path, glob, skip=frozenset()
):  # files under local_path(path) whose name or relative path matches glob, sorted, PRUNE skipped; skip: relative paths to leave out ("dir/" for a folder, as git ls-files --directory prints them)
    root = local_path(path)
    assert root.is_dir(), f"not a folder: {path!r}"
    for _, e in _walk_entries(root, glob, skip):
        yield root, Path(e.path)


def _literal_needle(pattern):  # longest guaranteed literal UTF-8 byte substring for fast pre-filtering, or None
    if any(c in pattern for c in "|([{"):
        return None
    best, cur = "", []
    i, n = 0, len(pattern)
    while i < n:
        c = pattern[i]
        if c == "\\":
            i += 1
            if i >= n:
                break
            nxt = pattern[i]
            if nxt in _SINGLE_ESCAPES:
                if len(cur) > len(best):
                    best = "".join(cur)
                cur.clear()
                i += 1
                continue
            if nxt.isalnum() or nxt == "_":  # \x, \u, \U, \N, backrefs
                return None
            ch = nxt
        elif c in _REGEX_META:
            if len(cur) > len(best):
                best = "".join(cur)
            cur.clear()
            i += 1
            continue
        else:
            ch = c
        if i + 1 < n and pattern[i + 1] in "?*":
            if len(cur) > len(best):
                best = "".join(cur)
            cur.clear()
        else:
            cur.append(ch)
        i += 1
    if len(cur) > len(best):
        best = "".join(cur)
    if len(best) >= 2 and "\ufffd" not in best and "\r" not in best:
        return best.encode("utf-8")
    return None


def _scan_one(rel, path, size, rx, needle):
    with open(path, "rb") as fh:
        if size > 4096:
            head = fh.read(1024)
            if b"\0" in head:
                return None
            data = head + fh.read()
        else:
            data = fh.read()
            if b"\0" in data[:1024]:
                return None
    if needle is not None and needle not in data:
        return None
    text = data.decode("utf-8", "replace")
    if not rx.search(text):  # one pass per file; only files with a match are scanned line by line
        return None
    return [f"{rel}:{i}: {line[:200]}" for i, line in enumerate(text.splitlines(), 1) if rx.search(line)]


def _scan_chunk(chunk, rx, needle):
    out = []
    for rel, path, size in chunk:
        m = _scan_one(rel, path, size, rx, needle)
        if m:
            out.append(m)
    return out


@guard.tool(
    "Regex search in text files under a folder. Returns path:line: text lines (max 100).",
    {
        "pattern": guard.STR,
        "path": {"type": "string", "description": guard.WS_PATH + "; default your workspace"},
        "glob": {"type": "string", "description": "file name filter, e.g. *.py; default *"},
    },
    ["pattern"],
)
def search(pattern, path="", glob="*"):
    try:
        rx = re.compile(pattern)
    except re.error as e:
        raise AssertionError(f"bad regex {pattern!r}: {e}")
    root = local_path(path)
    assert root.is_dir(), f"not a folder: {path!r}"
    needle = _literal_needle(pattern)
    secret_match = guard.SECRET.fullmatch
    hits, note, t0 = [], "", time.monotonic()
    it = _walk_entries(root, glob)
    walked = 0
    # Fast inline path for small directories (avoids thread-pool scheduling overhead)
    for rel, e in it:
        if time.monotonic() - t0 > SEARCH_SECONDS:  # a big project is tens of thousands of files
            note = f"\n[stopped after {SEARCH_SECONDS} s and {walked} files: narrow the path or glob to search the rest]"
            break
        walked += 1
        if secret_match(e.name):
            continue
        size = e.stat(follow_symlinks=e.is_symlink()).st_size
        if size > 1_000_000:
            continue
        if m := _scan_one(rel, e.path, size, rx, needle):
            hits.extend(m)
            if len(hits) > 100:
                note = "\n[more than 100 matches: narrow the pattern, path or glob]"
                break
        if walked == 32:
            break
    else:
        return clip(("\n".join(hits[:100]) + note).strip()) if hits or note else "no matches"
    if not note:
        pool = _pool()
        while True:
            if time.monotonic() - t0 > SEARCH_SECONDS:
                note = f"\n[stopped after {SEARCH_SECONDS} s and {walked} files: narrow the path or glob to search the rest]"
                break
            batch = []
            for rel, e in it:
                walked += 1
                if secret_match(e.name):
                    continue
                size = e.stat(follow_symlinks=e.is_symlink()).st_size
                if size > 1_000_000:
                    continue
                batch.append((rel, e.path, size))
                if len(batch) == 384:
                    break
            if not batch:
                break
            chunks = [batch[i : i + 64] for i in range(0, len(batch), 64)]
            for chunk_hits in pool.map(lambda ch: _scan_chunk(ch, rx, needle), chunks):
                for m in chunk_hits:
                    hits.extend(m)
                    if len(hits) > 100:
                        note = "\n[more than 100 matches: narrow the pattern, path or glob]"
                        break
                if note:
                    break
            if note:
                break
    return (
        clip(("\n".join(hits[:100]) + note).strip()) if hits or note else "no matches"
    )


@guard.tool(
    "List file paths under a folder matching a glob (max 500).",
    {"glob": {"type": "string", "description": "e.g. *.tsx or src/*.py"}, "path": {"type": "string", "description": guard.WS_PATH + "; default your workspace"}},
    ["glob"],
)
def find_files(glob, path=""):
    root = local_path(path)
    assert root.is_dir(), f"not a folder: {path!r}"
    names = [rel for rel, _ in itertools.islice(_walk_entries(root, glob), 501)]
    return (
        clip(
            "\n".join(names[:500])
            + (
                "\n[more than 500 files: narrow the glob or path]"
                if len(names) > 500
                else ""
            )
        )
        if names
        else "no files"
    )
