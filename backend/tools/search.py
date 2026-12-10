import fnmatch, itertools, os, re, time
from concurrent.futures import ThreadPoolExecutor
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


def walk_files(root, skip=frozenset(), prune=PRUNE):  # (relative posix path, full path) of every file under root, sorted pre-order; prune: folder names never entered; skip: relative paths left out ("dir/" for a folder)
    root = str(root)
    for d, dirs, files in os.walk(root):
        pre = d[len(root) :].replace(os.sep, "/").lstrip("/")
        pre = pre + "/" if pre else ""
        dirs[:] = sorted(x for x in dirs if x not in prune and pre + x + "/" not in skip)
        for f in sorted(files):
            if pre + f not in skip:
                yield pre + f, os.path.join(d, f)


def _walk_entries(root, glob, skip=frozenset()):  # walk_files narrowed to files whose name or relative path matches glob
    for rel, full in walk_files(root, skip):
        if fnmatch.fnmatch(rel.rpartition("/")[2], glob) or fnmatch.fnmatch(rel, glob):
            yield rel, full


def walk(path, glob, skip=frozenset()):  # files under local_path(path) whose name or relative path matches glob, sorted, PRUNE skipped; skip: relative paths to leave out ("dir/" for a folder, as git ls-files --directory prints them)
    root = local_path(path)
    assert root.is_dir(), f"not a folder: {path!r}"
    for _, full in _walk_entries(root, glob, skip):
        yield root, Path(full)


def _scan_one(rel, path, rx):  # "path:line: text" lines of one file, [] for secrets, big files and binaries
    if guard.SECRET.fullmatch(os.path.basename(path)) or os.stat(path).st_size > 1_000_000:
        return []
    with open(path, "rb") as fh:
        data = fh.read()
    if b"\0" in data[:1024]:
        return []
    text = data.decode("utf-8", "replace")
    if not rx.search(text):  # one pass per file; only files with a match are scanned line by line
        return []
    return [f"{rel}:{i}: {line[:200]}" for i, line in enumerate(text.splitlines(), 1) if rx.search(line)]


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
    hits, note, t0, walked = [], "", time.monotonic(), 0
    it = _walk_entries(root, glob)
    with ThreadPoolExecutor(6) as pool:  # file reads release the GIL; batches keep the time and hit limits
        while not note and (batch := list(itertools.islice(it, 256))):
            if time.monotonic() - t0 > SEARCH_SECONDS:  # a big project is tens of thousands of files
                note = f"\n[stopped after {SEARCH_SECONDS} s and {walked} files: narrow the path or glob to search the rest]"
                break
            walked += len(batch)
            for m in pool.map(lambda e: _scan_one(*e, rx), batch):
                hits += m
            if len(hits) > 100:
                note = "\n[more than 100 matches: narrow the pattern, path or glob]"
    return clip(("\n".join(hits[:100]) + note).strip()) if hits or note else "no matches"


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
