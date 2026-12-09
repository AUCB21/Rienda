import difflib
from pathlib import Path
import config as C
from config import clip, grant, load_perms, local_path, memory_facts, project_of
from . import guard
from .checkpoint import checkpoint_once


@guard.tool("Save a fact or note to your memory, kept across all chats. Short facts go into the system prompt; longer notes (multi-line or >200 chars) are searchable via recall.", {"fact": guard.STR}, ["fact"])
def remember(fact):
    fact = fact.strip()
    assert fact, "fact must be non-empty"
    if "\n" in fact or len(fact) > 200:
        lines = fact.split("\n", 1)
        title = lines[0].strip()
        body = lines[1].strip() if len(lines) > 1 else title
        C.save_memory_note(title, body)
        return "remembered (note: searchable via recall)"
    if fact in memory_facts():
        return "already remembered"
    C.save_memory(memory_facts() + [fact])
    return "remembered"


def writable_file(p):  # the checks every write of a workspace file shares (the agent's, and the UI's inline comment)
    # Windows drops trailing dots/spaces and reads "x::$DATA" as x: such names would slip past the checks below
    assert all(
        ":" not in s and s == s.rstrip(". ") for s in p.relative_to(C.TMP if p.is_relative_to(C.TMP) else C.LOCAL).parts
    ), f"not a plain file name: {p.as_posix()}"
    rel = p.relative_to(C.TMP if p.is_relative_to(C.TMP) else C.LOCAL).parts  # <project>/.rienda holds Rienda's state (snapshots, .gitignore); only its out/ is the agent's
    assert not (rel[1:2] == (".rienda",) and rel[2:3] != ("out",)), f"{p.as_posix()} is Rienda's state and can only be changed by Rienda"
    # the agent may edit the project (its UI in web/, etc.) but never its own code, control files, state or runtime
    assert p not in (
        C.HOME / "run.sh",
        C.PERMS,
        C.SETTINGS,
        C.DB,
        C.MEMORY,
        C.MEMORY_NOTES,
    ) and not any(p.is_relative_to(d) for d in (C.HOME / ".venv", C.HOME / "backend", C.HOME / "checkpoints", C.LLAMA)), (
        f"{p.as_posix()} is the agent's own code/state and can only be changed by the user"
    )


async def guard_local(
    path, emit, label, extra=""
):  # shared gate for write/delete: resolves path, checks safety, asks for project access if needed
    p = local_path(path)
    writable_file(p)
    project = project_of(p)
    free = p.is_relative_to(C.TMP) or (p.is_relative_to(o := Path(project) / ".rienda/out") and p != o and Path(project).is_dir())  # this run's chat folder, or a project's .rienda/out: not an edit, ignored, outside undo
    if free and not p.is_relative_to(C.TMP):
        C.rienda_dir(project)  # its .gitignore first
    assert not p.is_dir() and not (free and p.as_posix() == project), f"not a file: {path!r}"  # a folder (the chat folder's root included) is refused before any ask
    if not free and project not in load_perms():
        choice = await guard.approve(
            emit,
            f"{label} {p.as_posix()}{extra}\nin {project}, not writable yet",
            {
                "once": "Allow once",
                "always": f"Always allow writing in {project}",
                "deny": "Deny",
            },
        )
        if choice == "deny":
            return None
        if choice == "always":
            grant(project)
    if not free:
        await checkpoint_once(project, emit)  # before the write/delete, so the user can undo it
    return p, free


# a line comment's syntax by file type: (before, after). A type that is not here has no comment to write (json, a binary, plain text)
COMMENTS = {
    **dict.fromkeys("js jsx mjs cjs ts tsx java c h cpp hpp cs go rs swift kt scala php scss dart".split(), ("// ", "")),
    **dict.fromkeys("py sh bash zsh yaml yml toml rb ps1 r pl conf cfg ini gitignore dockerfile".split(), ("# ", "")),
    **dict.fromkeys("sql lua hs".split(), ("-- ", "")),
    **dict.fromkeys("css".split(), ("/* ", " */")),
    **dict.fromkeys("html htm md xml svg vue".split(), ("<!-- ", " -->")),
    "tex": ("% ", ""),
    "bat": ("REM ", ""),
}


def add_comment(path, line, expect, comment, before=None):  # the UI's "+" on a line: append `comment` to that line of the file in the file's own comment syntax. Deterministic, no model. Refuses a line whose text is no longer `expect` (the view was stale). before: called once everything is checked, just ahead of the write (the checkpoint, so a refused comment leaves none). -> the text written
    p = local_path(path)
    writable_file(p)
    assert p.is_file() and not guard.SECRET.fullmatch(p.name), f"not a file the UI may edit: {path!r}"
    syn = COMMENTS.get(p.suffix.lower().lstrip(".") or p.name.lower().lstrip("."))
    assert syn, f"no comment syntax known for {p.name}"
    comment = comment.strip()
    assert comment and not any(c in comment for c in "\r\n") and not (syn[1] and syn[1].strip() in comment), "a comment is one non-empty line" + (f" without {syn[1].strip()}" if syn[1] else "")
    lines = p.read_bytes().decode("utf-8").split("\n")  # strict: a binary file fails here; "\r" stays on its line, so CRLF files keep their endings
    assert 1 <= line <= len(lines), f"line {line} is not in {p.name} ({len(lines)} lines)"
    cur, cr = lines[line - 1].removesuffix("\r"), "\r" * lines[line - 1].endswith("\r")
    assert cur.removeprefix("\ufeff") == expect, f"line {line} of {p.name} changed since it was shown: reload the file"  # the browser drops a BOM from line 1, so the view never has it
    text = syn[0] + comment + syn[1]
    lines[line - 1] = (cur + "  " + text if cur.strip() else cur + text) + cr
    before and before()
    p.write_bytes("\n".join(lines).encode("utf-8"))
    return text


@guard.tool(
    "Delete a single file in your workspace (not a directory). Deleting in a project asks first and is undoable via the checkpoint; .rienda/out is not.",
    {"path": {"type": "string", "description": guard.WS_PATH}},
    ["path"],
    writes=True,
)
async def delete_file(path, emit):  # same guards as write_any; a project delete is checkpointed (undoable)
    assert local_path(path).is_file(), f"not an existing file (a directory or missing path can't be deleted): {path!r}"  # before any ask
    g = await guard_local(path, emit, "delete_file")
    if g is None:
        return guard.DENIED
    p, _ = g
    p.unlink()
    if emit:
        emit({"type": "diff", "text": f"deleted {p.as_posix()}"})
    return f"deleted {p.as_posix()}"


@guard.tool(
    "Write a UTF-8 text file in your workspace (the selected project, or this chat's temp folder). Output that is not a project edit goes in .rienda/out/.",
    {
        "path": {"type": "string", "description": guard.WS_PATH},
        "append": {"type": "boolean", "description": "true adds content to the end of an existing file, to write a big file in parts"},  # before content: a cut-off call keeps it
        "content": guard.STR,
    },
    ["path", "content"],
    name="write_file",
    writes=True,
)
async def write_any(
    path, content, emit, append=False
):  # relative -> the run's workspace; free in a chat folder, else (a project) asking first if it isn't writable yet
    assert not append or local_path(path).is_file(), f"append needs an existing file: {path!r} does not exist (write it first without append)"
    g = await guard_local(path, emit, "write_file", f" ({len(content)} chars)")
    if g is None:
        return guard.DENIED
    p, free = g
    old = p.read_bytes().decode("utf-8", "replace") if p.is_file() else ""
    added = len(content.splitlines())
    if append:
        content = old + content
    assert not (p.is_file() and old == content), f"no change: {p.as_posix()} already has this content"  # a rewrite that changes nothing is no progress: the loop must score it a failure
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(
        content, encoding="utf-8", newline=""
    )  # as given: no \n -> \r\n, code stays LF (edit_file restores a CRLF file's endings)
    if emit and old != content:  # what changed, for the page
        emit(
            {
                "type": "diff",
                "text": clip(
                    "\n".join(
                        difflib.unified_diff(
                            old.splitlines(),
                            content.splitlines(),
                            "before",
                            p.as_posix(),
                            n=2,
                            lineterm="",
                        )
                    )
                ),
            }
        )
    if append:
        return f"appended {added} lines: {p.as_posix()} now has {len(content.splitlines())} lines"
    return f"wrote {len(content)} chars to {p.as_posix()}"


@guard.tool(
    "Replace one exact piece of text in an existing file in your workspace. Fails unless old occurs exactly once.",
    {"path": {"type": "string", "description": "relative to your workspace (e.g. main.py), or absolute C:/Projects/..."}, "old": guard.STR, "new": guard.STR},
    ["path", "old", "new"],
    writes=True,
)
async def edit_file(path, old, new, emit):  # all guards and approvals are write_any's
    assert old, "old must not be empty"
    assert old != new, "old and new are identical: nothing to change"
    raw = (
        local_path(path).read_bytes().decode("utf-8")
    )  # the model saw \n (read_file): match on that, write the file's own endings back
    crlf, text = "\r\n" in raw, raw.replace("\r\n", "\n")
    assert (n := text.count(old)) == 1, (
        f"old occurs {n} times in {path}, it must occur exactly once: add surrounding lines to make it unique"
        if n
        else f"old not found in {path} (0 occurrences): read the file again and copy the text exactly"
    )
    text = text.replace(old, new.replace("\r\n", "\n"))
    r = await write_any(path, text.replace("\n", "\r\n") if crlf else text, emit)
    return (
        f"edited {path}: replaced {len(old)} chars with {len(new)}"
        if r.startswith("wrote")
        else r
    )
