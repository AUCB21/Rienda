import hashlib, os, re, threading

from config import RUN, clip, decode, local_path, text_slice
from . import guard
from .search import _walk_entries

MAX_READ_BYTES = 20_000_000  # read_file loads the whole file to slice it by characters
LANG = {".py": "python", ".ts": "typescript", ".tsx": "tsx", ".js": "javascript", ".jsx": "javascript"}
KIND = {  # tree-sitter node type -> label shown in the outline
    "function_definition": "def", "class_definition": "class", "function_declaration": "function", "class_declaration": "class",
    "method_definition": "method", "interface_declaration": "interface", "type_alias_declaration": "type", "enum_declaration": "enum",
}
FN = {"arrow_function", "function_expression", "function"}  # const f = () => ... counts as a function
WRAP = {"export_statement", "decorated_definition", "lexical_declaration", "variable_declaration"}  # look inside, same depth
_LINES_RE = re.compile(r"(\d+)-(\d+)")
_TLS = threading.local()
_OUTLINE_LOCK = threading.Lock()
_OUTLINE_CACHE = {}  # (lang, blake2b_16) -> outline string (never retains source bytes)
_OUTLINE_LIMIT = 512


def _parser(lang):
    cache = getattr(_TLS, "parsers", None)
    if cache is None:
        cache = _TLS.parsers = {}
    p = cache.get(lang)
    if p is None:
        from tree_sitter_language_pack import get_parser
        p = cache[lang] = get_parser(lang)
    return p


def symbols(node, depth, data):
    indent = "  " * depth
    for c in node.children:
        ct = c.type
        kind = KIND.get(ct)
        v = None
        if not kind:
            if ct == "variable_declarator":
                v = c.child_by_field_name("value")
                if v and v.type in FN:
                    kind = "function"
            elif ct in WRAP:
                yield from symbols(c, depth, data)
                continue
        if kind:
            ps = (v or c).child_by_field_name("parameters")
            sig = " ".join(data[ps.start_byte : ps.end_byte].decode().split()) if ps else ""
            nm = c.child_by_field_name("name")
            name = data[nm.start_byte : nm.end_byte].decode()
            yield f"{indent}{c.start_point.row + 1}: {kind} {name}{sig}"
            if kind == "class":
                yield from symbols(c.child_by_field_name("body"), depth + 1, data)


def _outline_bytes(lang, data):
    if not data or (lang == "python" and b"def" not in data and b"class" not in data):
        return ""
    key = (lang, hashlib.blake2b(data, digest_size=16).digest())
    with _OUTLINE_LOCK:
        hit = _OUTLINE_CACHE.get(key)
    if hit is not None:
        return hit
    out = "\n".join(symbols(_parser(lang).parse(data).root_node, 0, data))
    with _OUTLINE_LOCK:
        if len(_OUTLINE_CACHE) >= _OUTLINE_LIMIT:
            for k in list(_OUTLINE_CACHE)[: _OUTLINE_LIMIT // 2]:
                del _OUTLINE_CACHE[k]
        _OUTLINE_CACHE[key] = out
    return out


def _outline_path(item):
    rel, path, lang = item
    with open(path, "rb") as fh:
        data = fh.read()
    return rel, _outline_bytes(lang, data)


@guard.tool(
    "Symbols of a code file or folder (.py .ts .tsx .js .jsx) with line numbers: aim read_file lines at them.",
    {"path": {"type": "string", "description": guard.WS_PATH}},
    ["path"],
)
def outline(path):
    p = local_path(path)
    if p.is_file():
        assert p.suffix in LANG, f"outline supports {' '.join(LANG)}, not {p.suffix or p.name!r}"
        return clip(_outline_bytes(LANG[p.suffix], p.read_bytes()) or "no symbols")
    assert p.is_dir(), f"not a folder: {path!r}"
    items = []
    for rel, full in _walk_entries(p, "*"):
        if lang := LANG.get(os.path.splitext(full)[1]):
            items.append((rel, full, lang))
    if not items:
        return "no symbols"
    blocks = map(_outline_path, items)
    return clip("\n".join(f"{name}\n{out}" for name, out in blocks if out) or "no symbols")


@guard.tool('List a folder ("" = your workspace).', {"path": {"type": "string", "description": guard.WS_PATH}}, ["path"])
def list_dir(path):
    with os.scandir(local_path(path)) as it:
        entries = list(it)
    entries.sort(key=lambda e: e.name.lower())
    return clip(
        "\n".join(
            f"{e.name}/" if e.is_dir() else f"{e.name}  ({e.stat(follow_symlinks=e.is_symlink()).st_size} bytes)"
            for e in entries
        )
    )


def _read_path(p, start=0, lines=""):
    size = p.stat().st_size
    assert size <= MAX_READ_BYTES, (
        f"{size} bytes is too big for read_file: use run_command (head, grep)"
    )
    data = p.read_bytes()
    try:
        text, enc = decode(data)
    except UnicodeDecodeError:  # binary: readable parts only
        text, enc = data.decode("utf-8", "replace"), "utf-8"
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    note = ""
    if enc != "utf-8" and p not in (told := RUN.get().setdefault("encodings", set())):  # on a file's first read in a run
        told.add(p)
        note = f"[encoding: {enc}; write_file and edit_file keep it]\n"
    if not lines:
        return note + text_slice(text, start, "read_file")
    assert not start, "use start or lines, not both"
    m = _LINES_RE.fullmatch(lines)
    assert m and 1 <= int(m[1]) <= int(m[2]), f"lines must be like 120-180, got {lines!r}"
    a, b, rows = int(m[1]), int(m[2]), text.splitlines(keepends=True)
    assert a <= len(rows), f"file has {len(rows)} lines"
    return note + f"[lines {a}-{min(b, len(rows))} of {len(rows)}]\n" + clip("".join(rows[a - 1 : b]))


def read_file(path, start=0, lines=""):
    return _read_path(local_path(path), start, lines)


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
    return _read_path(p, start, lines)
