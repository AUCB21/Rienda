import contextlib, json, sqlite3, warnings
from urllib.parse import urlencode
from http.client import HTTPException
from urllib.request import Request, urlopen
import config as C
from config import text_slice
from . import guard


def _fts_rank(doc, query):  # the doc's ~600-char chunks ranked against the query in a throwaway in-memory FTS5 table
    head, text = doc.split("\n\n", 1)
    cs = [""]  # paragraphs packed into ~600-char chunks; a longer paragraph is its own chunk
    for p in text.split("\n\n"):
        if cs[-1] and len(cs[-1]) + len(p) > 600:
            cs.append(p)
        else:
            cs[-1] = f"{cs[-1]}\n\n{p}".strip()
    if len(cs) <= 4:
        return f"{head}\n\n" + "\n\n".join(cs)
    with contextlib.closing(sqlite3.connect(":memory:")) as db:
        db.execute("CREATE VIRTUAL TABLE c USING fts5(t, tokenize='porter')")
        db.executemany("INSERT INTO c(rowid, t) VALUES (?, ?)", enumerate(cs))
        terms = " OR ".join('"' + t.replace('"', '""') + '"' for t in query.split())
        ids = [r[0] for r in db.execute("SELECT rowid FROM c WHERE c MATCH ? ORDER BY bm25(c) LIMIT 4", (terms,))]
    ids += [i for i in range(len(cs)) if i not in ids][: 4 - len(ids)]  # fewer than 4 matches: the earliest chunks fill up
    more = len(cs) - len(ids)
    return f"{head}\n\n" + "\n\n".join(cs[i] for i in sorted(ids)) + (f"\n[{more} more chunks: call fetch_page with full=true for the whole text]" if more else "")


def searx(query):  # one SearXNG JSON query (also the Settings page's search test)
    url = C.SEARX + "/search?" + urlencode({"q": query, "format": "json", "safesearch": "0"})
    try:
        return json.loads(urlopen(url, timeout=15).read().decode("utf-8", "replace"))
    except OSError as e:  # URLError, a timeout, or a connection dropped while the container boots
        raise AssertionError(f"SearXNG not reachable at {C.SEARX} - is the container running? ({e})")


def _cache_get(tool, key):  # this chat's stored result; None with no chat (a run outside one) or no hit
    if (chat := C.RUN.get()["chat"]) is not None:
        from history import cached
        return cached(chat, tool, key)


def _cache_put(tool, key, result):
    if (chat := C.RUN.get()["chat"]) is not None:
        from history import cache_put
        cache_put(chat, tool, key, result)


@guard.tool(
    "Search the web. Returns the top results as title, URL and snippet: open the good ones with fetch_page.",
    {"query": {"type": "string", "description": "3-6 keywords, no quoted sentences"}}, ["query"], web=True
)
def web_search(query):
    assert query.strip(), "empty query"
    if (hit := _cache_get("web_search", query)) is not None:
        return hit
    data = searx(query)
    assert "results" in data, f"SearXNG answered without results: {str(data)[:200]}"
    hits = [(r.get("title", ""), r.get("url", ""), r.get("content", "")) for r in data["results"]][: C.cfg()["search_results"]]
    down = ", ".join(f"{n} ({why})" for n, why in data.get("unresponsive_engines", []))
    assert hits, (  # "try rephrasing" alone made the model hammer rate-limited engines with ever more queries
        f"no results from SearXNG; engines failing right now: {down}. If most are rate-limited or blocked, stop searching "
        "and answer from what you have; otherwise try a shorter query with fewer quoted phrases"
        if down
        else "no results from SearXNG: try a shorter query with fewer quoted phrases"
    )
    out = "\n".join(f"{i}. {t}\n   {u}\n   {s}" for i, (t, u, s) in enumerate(hits, 1))
    _cache_put("web_search", query, out)
    return out


UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140.0.0.0 Safari/537.36"


@guard.tool(
    "Read a web page without a browser: its main text, the passages most relevant to query. full=true for the whole text (start=N to page).",
    {"url": guard.STR, "query": guard.STR, "full": {"type": "boolean", "description": "default false"}, "start": {"type": "integer", "description": "default 0"}},
    ["url", "query"],
    web=True,
    reads=True,
)
def fetch_page(url, query, full=False, start=0):
    assert url.startswith(("http://", "https://")), f"not an http(s) URL: {url!r}"
    assert query.strip(), "empty query"
    doc = _cache_get("fetch_page", url)
    if doc is None:
        try:
            html = urlopen(Request(url, headers={"User-Agent": UA}), timeout=15).read(5_000_000)
        except (OSError, HTTPException) as e:  # URLError, HTTPError and timeouts; HTTPException: a URL with a space, a broken reply
            raise AssertionError(f"cannot fetch {url} ({e})")
        with warnings.catch_warnings():  # urllib3's optional SOCKS support warns on import; we never use a proxy
            warnings.simplefilter("ignore")
            import trafilatura
        text = trafilatura.extract(html, output_format="markdown")
        assert text and len(text) >= 300, "no readable text (JS-rendered or blocked): use browser_navigate"
        doc = f"{url}\n\n{text}"  # the markdown starts with the page's own heading: no separate title
        _cache_put("fetch_page", url, doc)
    if full:
        return text_slice(doc, start, "fetch_page")
    return _fts_rank(doc, query)


def page_slice(
    raw, start, size=None
):  # raw = browser_evaluate output: '### Result\n"<json string>"\n### Ran Playwright code...'
    if not raw.startswith("### Result\n"):
        return raw
    end = raw.find("\n###", 11)
    if end == -1:  # a tool error (e.g. no page open): pass it to the model as is
        return raw
    return text_slice(json.loads(raw[11:end]), start, "read_page", size)



@guard.tool("Return the visible text of the current page, from character offset start.", {"start": {"type": "integer", "description": "default 0"}}, web=True, reads=True)
async def read_page(session, start=0, size=None):  # browser_evaluate under a smaller name: page text is far smaller than the a11y snapshot; size is for the loop, not the model
    res = await session.call_tool("browser_evaluate", {"function": "() => document.body.innerText"})
    return page_slice(res.content[0].text, start, size)
