import fnmatch, itertools, os, re, time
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


def walk(
    path, glob, skip=frozenset()
):  # files under local_path(path) whose name or relative path matches glob, sorted, PRUNE skipped; skip: relative paths to leave out ("dir/" for a folder, as git ls-files --directory prints them)
    root = local_path(path)
    assert root.is_dir(), f"not a folder: {path!r}"
    for d, dirs, files in os.walk(root):
        pre = "" if Path(d) == root else Path(d).relative_to(root).as_posix() + "/"
        dirs[:] = sorted(x for x in dirs if x not in PRUNE and pre + x + "/" not in skip)
        for f in sorted(files):
            p = Path(d) / f
            if pre + f in skip:
                continue
            if fnmatch.fnmatch(f, glob) or fnmatch.fnmatch(
                p.relative_to(root).as_posix(), glob
            ):
                yield root, p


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
    hits, note, t0 = [], "", time.monotonic()
    for n, (root, p) in enumerate(walk(path, glob)):
        if (
            time.monotonic() - t0 > SEARCH_SECONDS
        ):  # all of C:/Projects is tens of thousands of files
            note = f"\n[stopped after {SEARCH_SECONDS} s and {n} files: narrow the path or glob to search the rest]"
            break
        if guard.SECRET.fullmatch(p.name) or p.stat().st_size > 1_000_000:
            continue
        data = p.read_bytes()
        if b"\0" in data[:1024]:
            continue
        text = data.decode("utf-8", "replace")
        if not rx.search(
            text
        ):  # one pass per file; only files with a match are scanned line by line
            continue
        for i, line in enumerate(text.splitlines(), 1):
            if rx.search(line):
                hits.append(f"{p.relative_to(root).as_posix()}:{i}: {line[:200]}")
        if len(hits) > 100:
            note = "\n[more than 100 matches: narrow the pattern, path or glob]"
            break  # ponytail: stops after the first file past 100 hits, the count is not exact
    return (
        clip(("\n".join(hits[:100]) + note).strip()) if hits or note else "no matches"
    )


@guard.tool(
    "List file paths under a folder matching a glob (max 500).",
    {"glob": {"type": "string", "description": "e.g. *.tsx or src/*.py"}, "path": {"type": "string", "description": guard.WS_PATH + "; default your workspace"}},
    ["glob"],
)
def find_files(glob, path=""):
    names = [
        p.relative_to(root).as_posix()
        for root, p in itertools.islice(walk(path, glob), 501)
    ]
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
