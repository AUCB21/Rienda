import re

from tree_sitter_language_pack import get_parser

from config import clip, local_path, text_slice
from . import guard
from .search import walk

MAX_READ_BYTES = 20_000_000  # read_file loads the whole file to slice it by characters
LANG = {".py": "python", ".ts": "typescript", ".tsx": "tsx", ".js": "javascript", ".jsx": "javascript"}
KIND = {  # tree-sitter node type -> label shown in the outline
    "function_definition": "def", "class_definition": "class", "function_declaration": "function", "class_declaration": "class",
    "method_definition": "method", "interface_declaration": "interface", "type_alias_declaration": "type", "enum_declaration": "enum",
}
FN = {"arrow_function", "function_expression", "function"}  # const f = () => ... counts as a function
WRAP = {"export_statement", "decorated_definition", "lexical_declaration", "variable_declaration"}  # look inside, same depth


def symbols(node, depth=0):
    for c in node.children:
        v = c.child_by_field_name("value")
        kind = KIND.get(c.type) or ("function" if c.type == "variable_declarator" and v and v.type in FN else "")
        if kind:
            ps = (v or c).child_by_field_name("parameters")
            sig = " ".join(ps.text.decode().split()) if ps else ""
            yield f"{'  ' * depth}{c.start_point.row + 1}: {kind} {c.child_by_field_name('name').text.decode()}{sig}"
            if "class" in c.type:
                yield from symbols(c.child_by_field_name("body"), depth + 1)
        elif c.type in WRAP:
            yield from symbols(c, depth)


def outline_file(p):
    return "\n".join(symbols(get_parser(LANG[p.suffix]).parse(p.read_bytes()).root_node))


@guard.tool(
    "Symbols of a code file or folder (.py .ts .tsx .js .jsx) with line numbers: aim read_file lines at them.",
    {"path": {"type": "string", "description": guard.WS_PATH}},
    ["path"],
)
def outline(path):
    p = local_path(path)
    if p.is_file():
        assert p.suffix in LANG, f"outline supports {' '.join(LANG)}, not {p.suffix or p.name!r}"
        return clip(outline_file(p) or "no symbols")
    blocks = ((q.relative_to(root).as_posix(), outline_file(q)) for root, q in walk(path, "*") if q.suffix in LANG)
    return clip("\n".join(f"{name}\n{out}" for name, out in blocks if out) or "no symbols")


@guard.tool('List a folder ("" = your workspace).', {"path": {"type": "string", "description": guard.WS_PATH}}, ["path"])
def list_dir(path):
    return clip(
        "\n".join(
            f"{c.name}/" if c.is_dir() else f"{c.name}  ({c.stat().st_size} bytes)"
            for c in sorted(local_path(path).iterdir())
        )
    )


def read_file(path, start=0, lines=""):
    p = local_path(path)
    assert p.stat().st_size <= MAX_READ_BYTES, (
        f"{p.stat().st_size} bytes is too big for read_file: use run_command (head, grep)"
    )
    text = p.read_text("utf-8", errors="replace")
    if not lines:
        return text_slice(text, start, "read_file")
    assert not start, "use start or lines, not both"
    m = re.fullmatch(r"(\d+)-(\d+)", lines)
    assert m and 1 <= int(m[1]) <= int(m[2]), f"lines must be like 120-180, got {lines!r}"
    a, b, rows = int(m[1]), int(m[2]), text.splitlines(keepends=True)
    assert a <= len(rows), f"file has {len(rows)} lines"
    return f"[lines {a}-{min(b, len(rows))} of {len(rows)}]\n" + clip("".join(rows[a - 1 : b]))


@guard.tool(
    "Read a text file from character offset start, or a line range.",
    {
        "path": {"type": "string", "description": guard.WS_PATH},
        "start": {"type": "integer", "description": "default 0"},
        "lines": {"type": "string", "description": "line range like 120-180, instead of start"},
    },
    ["path"],
    name="read_file",
)
async def read_any(path, emit, start=0, lines=""):  # see guard.SECRET
    p = local_path(path)
    if (
        guard.SECRET.fullmatch(p.name)
        and await guard.approve(
            emit,
            f"read_file {p.as_posix()}\nlooks like a secret",
            {"once": "Allow once", "deny": "Deny"},
        )
        == "deny"
    ):
        return guard.DENIED
    return read_file(path, start, lines)
