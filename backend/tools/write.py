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


async def guard_local(
    path, emit, label, extra=""
):  # shared gate for write/delete: resolves path, checks safety, asks for project access if needed
    p = local_path(path)
    free = not Path(path).is_absolute() and p.is_relative_to(C.OUT)
    # Windows drops trailing dots/spaces and reads "x::$DATA" as x: such names would slip past the checks below
    assert all(
        ":" not in s and s == s.rstrip(". ") for s in p.relative_to(C.LOCAL).parts
    ), f"not a plain file name: {path!r}"
    # the agent may edit the project (its UI in web/, etc.) but never its own code, control files, state or runtime
    assert p not in (
        C.HOME / "run.sh",
        C.PERMS,
        C.SETTINGS,
        C.DB,
        C.MEMORY,
    ) and not any(p.is_relative_to(d) for d in (C.HOME / ".venv", C.HOME / "backend", C.CHECKPOINTS, C.LLAMA)), (
        f"{p.as_posix()} is the agent's own code/state and can only be changed by the user"
    )
    project = project_of(p)
    if free:
        assert p != C.OUT, f"not a file: {path!r}"
    elif project not in load_perms():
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


@guard.tool(
    "Delete a single file in your workspace (not a directory). Deleting in a project asks first and is undoable via the checkpoint.",
    {"path": {"type": "string", "description": guard.WS_PATH}},
    ["path"],
)
async def delete_file(path, emit):  # same guards as write_any; a project delete is checkpointed (undoable)
    g = await guard_local(path, emit, "delete_file")
    if g is None:
        return guard.DENIED
    p, _ = g
    assert p.is_file(), f"not an existing file (a directory or missing path can't be deleted): {path!r}"
    p.unlink()
    if emit:
        emit({"type": "diff", "text": f"deleted {p.as_posix()}"})
    return f"deleted {p.as_posix()}"


@guard.tool(
    "Write a UTF-8 text file in your workspace (the selected project, or out/).",
    {
        "path": {"type": "string", "description": guard.WS_PATH},
        "append": {"type": "boolean", "description": "true adds content to the end of an existing file, to write a big file in parts"},  # before content: a cut-off call keeps it
        "content": guard.STR,
    },
    ["path", "content"],
    name="write_file",
)
async def write_any(
    path, content, emit, append=False
):  # relative -> the run's workspace; free under out/, else (a project) asking first if it isn't writable yet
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
