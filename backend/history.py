"""Chats: the SQLite store (agent.db: turns + an FTS5 index over question, answer and tool calls/results), the selected chat."""

import json, sqlite3, sys, threading
from collections import Counter
from datetime import datetime, timedelta, timezone
import config as C

CHAT = None  # chat the next question belongs to (set at startup to the newest one)
conn = None  # opened on first use, so tests can repoint C.DB first
DB_LOCK = threading.RLock()  # serializes shared sqlite3.Connection access across FastAPI worker threads & background vector indexing
INDEXING = threading.Lock()  # one index_vectors() at a time: the startup backfill thread vs a turn saved meanwhile
MAX_DISTANCE = 0.38  # cosine distance cut for vector hits (Granite-107M-Multilingual Q8_0: 12 ES<->EN paraphrases 0.14-0.29, unrelated 0.49-0.59, +0.198 gap), since
# nearest neighbours always exist and an unrelated web turn must not come back and pause trust mode
MIN_VEC_CHARS = 40  # shorter turns ("ok", "thanks") get no vector: they sit ~0.27 from any short query; keyword search still finds them
SCHEMA_VERSION = 3
_CHATS_CACHE = [None]  # (id(conn), total_changes, list[dict])


SCHEMA = """
CREATE TABLE IF NOT EXISTS turns(
  id INTEGER PRIMARY KEY, chat TEXT NOT NULL, ord REAL NOT NULL,  -- ord: position in the chat (compact slots the summary in before the kept turns)
  question TEXT, answer TEXT, tools TEXT,  -- tools: tool calls + results from msgs, for search
  data TEXT,  -- JSON: trace, stats, msgs?
  web INTEGER, compacted INTEGER DEFAULT 0, rating INTEGER DEFAULT 0, created TEXT);
CREATE INDEX IF NOT EXISTS turns_chat ON turns(chat, ord);
CREATE INDEX IF NOT EXISTS turns_chat_active ON turns(chat, compacted, ord);
CREATE TABLE IF NOT EXISTS chat_meta(chat TEXT PRIMARY KEY, data TEXT NOT NULL);  -- JSON: the sidebar's pinned, title, unread, archived, project
CREATE TABLE IF NOT EXISTS cache(chat TEXT, tool TEXT, key TEXT, result TEXT, created TEXT, PRIMARY KEY(chat, tool, key));
CREATE INDEX IF NOT EXISTS cache_created ON cache(created);
CREATE INDEX IF NOT EXISTS cache_tool_created ON cache(tool, created, key);
CREATE TABLE IF NOT EXISTS failed_runs(id INTEGER PRIMARY KEY, chat TEXT NOT NULL, question TEXT, outcome TEXT, detail TEXT, seconds INTEGER, created TEXT, kind TEXT);  -- runs that ended in error or Stop: they save no turn, so the ledger reads them here
CREATE INDEX IF NOT EXISTS failed_runs_created ON failed_runs(created DESC, id DESC);
CREATE TABLE IF NOT EXISTS turn_runs(
  id INTEGER PRIMARY KEY, chat TEXT NOT NULL, created TEXT, outcome, detail, model, seconds, tokens, exact, calls INTEGER, question TEXT);  -- denormalized ledger summary so runs() never re-parses large turns.data blobs
CREATE INDEX IF NOT EXISTS turn_runs_created ON turn_runs(created DESC, id DESC);
CREATE VIRTUAL TABLE IF NOT EXISTS turns_fts USING fts5(question, answer, tools, content='turns', content_rowid='id');
CREATE TRIGGER IF NOT EXISTS turns_ai AFTER INSERT ON turns BEGIN
  INSERT INTO turns_fts(rowid, question, answer, tools) VALUES (new.id, new.question, new.answer, new.tools);
END;
CREATE TRIGGER IF NOT EXISTS turns_ad AFTER DELETE ON turns BEGIN
  INSERT INTO turns_fts(turns_fts, rowid, question, answer, tools) VALUES ('delete', old.id, old.question, old.answer, old.tools);
END;
CREATE TRIGGER IF NOT EXISTS turn_runs_ad AFTER DELETE ON turns BEGIN
  DELETE FROM turn_runs WHERE id = old.id;
END;
CREATE VIRTUAL TABLE IF NOT EXISTS turns_vec USING vec0(embedding float[%d] distance_metric=cosine);  -- rowid = turns.id
CREATE TRIGGER IF NOT EXISTS turns_vec_ad AFTER DELETE ON turns BEGIN
  DELETE FROM turns_vec WHERE rowid = old.id;
END;
""" % C.EMBED_DIM


def db():
    global conn
    with DB_LOCK:
        if conn is None:
            c = sqlite3.connect(C.DB, check_same_thread=False)  # serialized via DB_LOCK across threads
            c.execute("PRAGMA journal_mode=WAL")
            c.execute("PRAGMA synchronous=NORMAL")
            c.execute("PRAGMA temp_store=MEMORY")
            c.execute("PRAGMA cache_size=-16000")
            c.execute("PRAGMA busy_timeout=5000")
            c.enable_load_extension(True)
            import sqlite_vec  # lazy: loaded only when the DB opens
            sqlite_vec.load(c)
            c.enable_load_extension(False)
            ver = c.execute("PRAGMA user_version").fetchone()[0]
            if ver < SCHEMA_VERSION:
                if ver and ver < 3:  # Granite-107M switch: rebuild turns_vec from float[768] to float[384]
                    c.execute("DROP TABLE IF EXISTS turns_vec")
                c.executescript(SCHEMA)
                c.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
            cut = _cutoff()
            if c.execute("SELECT 1 FROM cache WHERE created < ? LIMIT 1", (cut,)).fetchone():
                with c:  # purge: cached tool results past cache_days
                    c.execute("DELETE FROM cache WHERE created < ?", (cut,))
            conn = c
            _CHATS_CACHE[0] = None
            index_memory(C.memory_notes())
        return conn


def _cutoff():  # ISO UTC, same format as created: rows below it are stale
    return (datetime.now(timezone.utc) - timedelta(days=C.cfg()["cache_days"])).isoformat(timespec="seconds")


def cached(chat, tool, key):  # the stored result, or None when missing or stale
    cut = _cutoff()
    with DB_LOCK:
        row = db().execute(
            "SELECT result FROM cache WHERE chat = ? AND tool = ? AND key = ? AND created >= ?", (chat, tool, key, cut)
        ).fetchone()
    return row[0] if row else None


def cache_put(chat, tool, key, result):
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    with DB_LOCK, db() as c:
        c.execute(
            "INSERT OR REPLACE INTO cache(chat, tool, key, result, created) VALUES (?, ?, ?, ?, ?)",
            (chat, tool, key, result, now),
        )


def sources():  # the pages fetch_page read, across chats, newest read first: {url, chats: how many chats read it, last}. Addresses and dates, never the cached text; the stale purge runs only when the DB opens, so the cutoff is applied here too
    cut = _cutoff()
    with DB_LOCK:
        rows = db().execute(
            "SELECT key, count(*), max(created) FROM cache WHERE tool = 'fetch_page' AND created >= ? GROUP BY key ORDER BY max(created) DESC LIMIT 500", (cut,)
        ).fetchall()
    return [{"url": r[0], "chats": r[1], "last": r[2]} for r in rows]


def _insert(chat, question, answer, trace, stats, msgs, web=None, outcome=None):  # web=None: computed from msgs; outcome: "done" or "forced" (turns saved before it was stored have none)
    msgs = msgs or []
    calls = [c["function"] for m in msgs for c in m.get("tool_calls") or []]
    tools = "\n".join(
        [f"{f['name']} {f['arguments']}" for f in calls] + [m["content"] for m in msgs if m["role"] == "tool"]
    )
    data = {"trace": trace, "stats": stats} | ({"msgs": msgs} if msgs else {}) | ({"outcome": outcome} if outcome else {})
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    is_web = int(web if web is not None else any(C.is_web(f["name"]) for f in calls))
    payload = json.dumps(data)
    with DB_LOCK, db() as c:
        tid = c.execute(  # -> the new turn's id
            "INSERT INTO turns(chat, ord, question, answer, tools, data, web, created) VALUES "
            "(?, coalesce((SELECT max(ord) + 1 FROM turns WHERE chat = ?), 1), ?, ?, ?, ?, ?, ?)",
            (chat, chat, question, answer, tools, payload, is_web, now),
        ).lastrowid
        if chat != "_memory" and isinstance(stats, dict) and stats:
            forced = stats.get("forced")
            if isinstance(forced, bool):
                forced = int(forced)
            budget = stats.get("budget") if isinstance(stats.get("budget"), dict) else None
            exact = budget.get("exact") if budget else None
            if isinstance(exact, bool):
                exact = int(exact)
            n_calls = sum(1 for x in (trace or ()) if isinstance(x, dict) and x.get("type") == "tool" and x.get("step") is not None)
            c.execute(
                "INSERT INTO turn_runs(id, chat, created, outcome, detail, model, seconds, tokens, exact, calls, question) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (tid, chat, now, outcome, forced, stats.get("model"), stats.get("seconds"), budget.get("n") if budget else None, exact, n_calls, question),
            )
        return tid


def web(chat):  # the saved flag: some turn still in this chat's context read web content (a compacted turn's flag lives on in its summary)
    with DB_LOCK:
        return bool(db().execute("SELECT max(web) FROM turns WHERE chat = ? AND NOT compacted", (chat,)).fetchone()[0])


def chat_project(chat):  # saved project path for `chat` from chat_meta, or None
    with DB_LOCK:
        row = db().execute("SELECT json_extract(data, '$.project') FROM chat_meta WHERE chat = ?", (chat,)).fetchone()
    return row[0] if row and row[0] else None


def chat_title(chat):  # single-chat title lookup (matches chats() without scanning every chat)
    if not chat or chat == "_memory":
        return None
    with DB_LOCK:
        c = db()
        row = c.execute("SELECT question FROM turns WHERE chat = ? AND NOT compacted ORDER BY ord LIMIT 1", (chat,)).fetchone()
        if not row:
            return None
        m = c.execute("SELECT data FROM chat_meta WHERE chat = ?", (chat,)).fetchone()
    return _title(row[0], m and json.loads(m[0]))


def _title(question, meta):  # the sidebar title: a rename (chat_meta) wins over the clipped first question
    return (meta or {}).get("title") or clip(question)


def chats():  # newest first; count and title ignore compacted turns; web: some turn used a web tool (trust is paused in that chat); a renamed chat's title and its other sidebar flags come from chat_meta
    with DB_LOCK:
        c = db()
        cid, chg = id(c), c.total_changes
        hit = _CHATS_CACHE[0]
        if hit is not None and hit[0] == cid and hit[1] == chg:
            return [dict(x) for x in hit[2]]
        meta = {ch: json.loads(d) for ch, d in c.execute("SELECT chat, data FROM chat_meta")}
        # min(ord) is the sole min/max aggregate, so SQLite guarantees `question` comes from the min(ord) row
        rows = [
            {"id": r[0], "count": r[2], "web": bool(r[3])} | (m := meta.get(r[0], {})) | {"title": _title(r[1], m)}
            for r in c.execute(
                "SELECT chat, question, count(*), coalesce(sum(web), 0) > 0, min(ord) "
                "FROM turns WHERE NOT compacted AND chat != '_memory' GROUP BY chat ORDER BY CAST(chat AS INTEGER) DESC"
            )
        ]
        _CHATS_CACHE[0] = (cid, chg, rows)
        return [dict(x) for x in rows]


def turns(chat):
    with DB_LOCK:
        rows = db().execute(
            "SELECT id, question, answer, data, rating, created FROM turns WHERE chat = ? AND NOT compacted ORDER BY ord", (chat,)
        ).fetchall()
    return [{"id": i, "question": q, "answer": a, "rating": rt, "created": c} | json.loads(d) for i, q, a, d, rt, c in rows]


def add_to_history(chat, question, answer, trace, stats, msgs=None, outcome=None):  # -> the turn's id
    turn = _insert(chat, question, answer, trace, stats, msgs, outcome=outcome)
    index_new()
    return turn


def run_failed(chat, question, outcome, detail, seconds, kind=""):  # kind: llm.kind(), what the page tells the user to do about an error  # a run that ended in "error" or "stopped": no turn is saved, the ledger keeps a row
    assert outcome in ("error", "stopped"), outcome
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    with DB_LOCK, db() as c:
        c.execute("INSERT INTO failed_runs(chat, question, outcome, detail, seconds, created, kind) VALUES (?, ?, ?, ?, ?, ?, ?)",
                  (chat, question, outcome, detail[:300], seconds, now, kind))


def last_failed(chat):  # the chat's newest question if its run failed or was stopped and nothing was saved after it, else None
    with DB_LOCK:
        r = db().execute(
            "SELECT question, outcome, detail, kind FROM failed_runs WHERE chat = ? "
            "AND created > coalesce((SELECT created FROM turns WHERE chat = ? ORDER BY ord DESC LIMIT 1), '') ORDER BY id DESC LIMIT 1", (chat, chat)
        ).fetchone()
    return r and dict(zip(("question", "outcome", "detail", "kind"), r))


def clip(t, n=80):  # a title of at most n characters, ending in … when it was longer
    return t[:n] + "…" * (len(t) > n)


def runs(limit=300):  # the runs ledger, newest first. Saved turns: outcome done/forced, or None for one saved before outcomes were stored; "turn" is its 1-based place among the chat's shown turns (the #chat/<id>/t/<n> anchor), None once compacted. Then the failed and stopped runs, which have no turn. Compaction summaries (empty stats) and forks' copies are not runs
    with DB_LOCK:
        c = db()
        names = {x["id"]: x["title"] for x in chats()}
        t_rows = c.execute(
            "SELECT id, chat, created, outcome, detail, model, seconds, tokens, exact, calls, question "
            "FROM turn_runs ORDER BY created DESC, id DESC LIMIT ?", (limit,)
        ).fetchall()
        pos = {}
        if t_rows:
            chat_ids = list({r[1] for r in t_rows})
            cur_chat, rank = None, 0
            for tid, ch in c.execute(
                f"SELECT id, chat FROM turns WHERE chat IN ({','.join('?' * len(chat_ids))}) AND NOT compacted ORDER BY chat, ord",
                chat_ids,
            ):
                rank = rank + 1 if ch == cur_chat else 1
                cur_chat = ch
                pos[tid] = rank
        f_rows = c.execute(
            "SELECT chat, created, outcome, detail, seconds, question, kind FROM failed_runs ORDER BY created DESC, id DESC LIMIT ?", (limit,)
        ).fetchall()
    out = [
        {"chat": r[1], "created": r[2], "outcome": r[3], "detail": r[4], "model": r[5], "seconds": r[6], "tokens": r[7], "est": r[8] == 0, "calls": r[9], "turn": pos.get(r[0]), "title": names.get(r[1]) or clip(r[10])}
        for r in t_rows
    ] + [
        {"chat": r[0], "created": r[1], "outcome": r[2], "detail": r[3], "model": None, "seconds": r[4], "tokens": None, "est": False, "calls": None, "turn": None, "title": names.get(r[0]) or clip(r[5]), "kind": r[6] or ""}
        for r in f_rows
    ]
    return sorted(out, key=lambda r: r["created"], reverse=True)[:limit]


def index_new():  # after a save: a failing embedder must not turn the saved answer into an error; the startup backfill retries
    try:
        index_vectors(wait=False)
    except Exception as e:
        print(f"vector index skipped (backfilled at next start): {type(e).__name__}: {e}", file=sys.stderr)


def index_vectors(wait=True):
    if not INDEXING.acquire(blocking=wait):
        return  # the backfill is running: it picks this turn up too
    try:
        while True:
            with DB_LOCK:
                cur_conn = db()
                rows = cur_conn.execute(
                    "SELECT id, question, answer FROM turns WHERE id NOT IN (SELECT rowid FROM turns_vec) "
                    "AND length(question) + length(answer) >= ? LIMIT 16", (MIN_VEC_CHARS,)
                ).fetchall()
            if not rows:
                return
            import services, sqlite_vec
            vecs = services.embed([f"{q}\n{a}" for _, q, a in rows], "search_document")  # question first: always inside the cut; DB_LOCK released during HTTP
            ser = sqlite_vec.serialize_float32
            with DB_LOCK:
                if conn is not cur_conn:  # DB was closed/repointed while embedding
                    return
                ids = [i for i, _, _ in rows]
                ph = ",".join("?" * len(ids))
                with cur_conn:  # guard against concurrent delete_chat leaving orphaned rows in turns_vec
                    live = {r[0] for r in cur_conn.execute(f"SELECT id FROM turns WHERE id IN ({ph})", ids)}
                    already = {r[0] for r in cur_conn.execute(f"SELECT rowid FROM turns_vec WHERE rowid IN ({ph})", ids)}
                    to_ins = [(i, ser(v)) for (i, _, _), v in zip(rows, vecs) if i in live and i not in already]
                    if to_ins:
                        cur_conn.executemany("INSERT INTO turns_vec(rowid, embedding) VALUES (?, ?)", to_ins)
    finally:
        INDEXING.release()


def rate_turn(turn_id, rating):
    assert rating in (-1, 0, 1), f"rating must be -1, 0 or 1, got {rating!r}"
    with DB_LOCK:
        c = db()
        assert c.execute("SELECT 1 FROM turns WHERE id = ?", (turn_id,)).fetchone(), f"unknown turn {turn_id}"
        with c:
            c.execute("UPDATE turns SET rating = ? WHERE id = ?", (rating, turn_id))


def _exists(chat_id):
    with DB_LOCK:
        return db().execute("SELECT 1 FROM turns WHERE chat = ? LIMIT 1", (chat_id,)).fetchone() is not None


def existing_chats():  # all chat ids with any turn (including compacted); used by sweep_chat_dirs
    with DB_LOCK:
        return {r[0] for r in db().execute("SELECT DISTINCT chat FROM turns")}


def expired_chats():  # no message for C.EXPIRE_DAYS (a stopped or failed run's counts too) and not pinned
    with DB_LOCK:
        return [r[0] for r in db().execute(
            "SELECT t.chat FROM (SELECT chat, created FROM turns UNION ALL SELECT chat, created FROM failed_runs) t LEFT JOIN chat_meta m ON m.chat = t.chat WHERE t.chat != '_memory' AND NOT coalesce(json_extract(m.data, '$.pinned'), 0) "
            "GROUP BY t.chat HAVING max(max(julianday(t.created)), coalesce(julianday(json_extract(m.data, '$.forked')), 0)) < julianday('now', ?)", (f"-{C.EXPIRE_DAYS} days",))]


def pinned_chats():
    with DB_LOCK:
        return {r[0] for r in db().execute("SELECT chat FROM chat_meta WHERE json_extract(data, '$.pinned')")}


def delete_chat(chat_id):  # an unsaved chat has no turns but may have cache rows
    with DB_LOCK, db() as c:
        c.execute("DELETE FROM turns WHERE chat = ?", (chat_id,))
        c.execute("DELETE FROM cache WHERE chat = ?", (chat_id,))
        c.execute("DELETE FROM chat_meta WHERE chat = ?", (chat_id,))
        c.execute("DELETE FROM failed_runs WHERE chat = ?", (chat_id,))


META = {"pinned": bool, "title": str, "unread": bool, "archived": bool, "project": str, "forked": str, "forked_from": str, "handoff_from": str}  # forked: when, on a fork; forked_from / handoff_from: parent chat id


def set_meta(chat_id, **kw):  # merge sidebar flags; False or "" unsets one (an empty title falls back to the first question)
    assert all(k in META and type(v) is META[k] for k, v in kw.items()), f"bad chat meta: {kw}"
    with DB_LOCK:
        assert _exists(chat_id), f"unknown chat {chat_id!r}"
        c = db()
        row = c.execute("SELECT data FROM chat_meta WHERE chat = ?", (chat_id,)).fetchone()
        merged = (json.loads(row[0]) if row else {}) | {k: v.strip() if type(v) is str else v for k, v in kw.items()}
        data = {k: v for k, v in merged.items() if v}
        with c:
            c.execute("INSERT OR REPLACE INTO chat_meta(chat, data) VALUES (?, ?)", (chat_id, json.dumps(data)))


def fork_chat(chat_id):  # -> a new chat with a copy of every turn (ratings reset), to branch off without touching the original
    with DB_LOCK:
        assert _exists(chat_id), f"unknown chat {chat_id!r}"
        c = db()
        top = c.execute("SELECT coalesce(max(CAST(chat AS INTEGER)), 0) FROM turns").fetchone()[0]
        new = str(max(top, int(CHAT) if CHAT and CHAT.isdigit() else 0) + 1)  # past the open unsaved chat's id too, or its first answer lands in the fork
        first_row = c.execute("SELECT question FROM turns WHERE chat = ? AND NOT compacted ORDER BY ord LIMIT 1", (chat_id,)).fetchone()
        meta_row = c.execute("SELECT data FROM chat_meta WHERE chat = ?", (chat_id,)).fetchone() if first_row else None
        src_meta = json.loads(meta_row[0]) if meta_row else {}
        src_title = src_meta.get("title") or (clip(first_row[0]) if first_row else "")
        with c:  # the insert trigger indexes the copies for keyword search; index_new() embeds them
            c.execute("INSERT INTO turns(chat, ord, question, answer, tools, data, web, compacted, created) "
                      "SELECT ?, ord, question, answer, tools, json_set(data, '$.fork', 1), web, compacted, created FROM turns WHERE chat = ? ORDER BY ord", (new, chat_id))  # fork: a copy, not a run (the ledger skips it)
        set_meta(new, title=f"{src_title} (fork)", forked=datetime.now(timezone.utc).isoformat(timespec="seconds"), forked_from=chat_id, **({"project": src_meta["project"]} if "project" in src_meta else {}))
    index_new()
    return new


def truncate_from(chat, turn_id):  # drop turn_id and every later active turn in this chat (for editing/re-running a message)
    with DB_LOCK:
        c = db()
        row = c.execute("SELECT ord FROM turns WHERE id = ? AND chat = ? AND NOT compacted", (turn_id, chat)).fetchone()
        assert row, f"unknown turn {turn_id}"
        with c:
            c.execute("DELETE FROM turns WHERE chat = ? AND NOT compacted AND ord >= ?", (chat, row[0]))
            c.execute("DELETE FROM failed_runs WHERE chat = ?", (chat,))
    return turns(chat)


def compact_chat(chat, summary, keep):  # all but the last `keep` turns become compacted (still searchable); summary replaces them (keep=0 compacts all turns)
    assert keep >= 0, "keep must be non-negative"
    with DB_LOCK:
        c = db()
        rows = c.execute("SELECT id, question, web, ord FROM turns WHERE chat = ? AND NOT compacted ORDER BY ord", (chat,)).fetchall()
        assert len(rows) > keep, "not enough turns to compact"
        first = rows[0][1]  # keeps the sidebar title
        old = rows[:-keep] if keep else rows
        web = max((r[2] or 0) for r in old)  # the summary carries web text if they did
        ord_ = (rows[-keep][3] - 0.5) if keep else rows[-1][3]
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        with c:
            c.executemany("UPDATE turns SET compacted = 1 WHERE id = ?", [(r[0],) for r in old])
            c.execute(
                "INSERT INTO turns(chat, ord, question, answer, tools, data, web, created) VALUES (?, ?, ?, ?, '', ?, ?, ?)",
                (chat, ord_, first, summary, '{"trace": [], "stats": {}}', int(bool(web)), now),
            )
    index_new()


def handoff_chat(from_chat, summary, title, project=None):  # new chat seeded with a compact handoff summary from `from_chat`
    with DB_LOCK:
        c = db()
        top = c.execute("SELECT coalesce(max(CAST(chat AS INTEGER)), 0) FROM turns").fetchone()[0]
        new = str(max(top, int(CHAT) if CHAT and CHAT.isdigit() else 0) + 1)
        src_web = int(web(from_chat)) if _exists(from_chat) else 0
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        with c:
            c.execute(
                "INSERT INTO turns(chat, ord, question, answer, tools, data, web, created) VALUES (?, 1, ?, ?, '', ?, ?, ?)",
                (new, f"[Handoff from chat #{from_chat}]", summary, '{"trace": [], "stats": {}, "handoff": true}', src_web, now),
            )
        meta = {"title": title, "handoff_from": from_chat} | ({"project": project} if project else {})
        set_meta(new, **meta)
    index_new()
    return new


def next_chat():  # the id a new chat gets: one past the highest saved
    with DB_LOCK:
        return str(db().execute("SELECT coalesce(max(CAST(chat AS INTEGER)), 0) + 1 FROM turns").fetchone()[0])


def select_chat(
    chat_id, live=False,
):  # None = new chat; an empty chat isn't saved until its first answer; live: it's running its first answer, so it can be opened to watch
    global CHAT
    with DB_LOCK:
        assert chat_id is None or live or _exists(chat_id), f"unknown chat {chat_id!r}"
        CHAT = chat_id or next_chat()
        return {"chat": CHAT, "pairs": turns(CHAT)}


def _hit(r):  # a recall hit from a (chat, id, question, snippet, created, web, rating) row
    return {"chat": r[0], "turn": r[1], "question": r[2], "snippet": r[3], "created": r[4], "web": bool(r[5]), "rating": r[6]}


def search(query, limit=20):  # every term quoted, so FTS5 syntax in user/model text can't raise; terms are ANDed
    terms = query.split()
    assert terms, "empty search query"
    match = " ".join('"' + t.replace('"', '""') + '"' for t in terms)
    with DB_LOCK:
        rows = db().execute(
            "SELECT t.chat, t.id, t.question, snippet(turns_fts, -1, '[', ']', '...', 16), t.created, t.web, t.rating "
            "FROM turns_fts JOIN turns t ON t.id = turns_fts.rowid WHERE turns_fts MATCH ? ORDER BY bm25(turns_fts) LIMIT ?",
            (match, limit),
        ).fetchall()
    return [_hit(r) for r in rows]


def index_memory(notes):  # sync memory notes into turns as chat='_memory' so FTS and vectors pick them up; diff-based to preserve vectors and use one transaction
    with DB_LOCK:
        c = db()
        cur = c.execute("SELECT id, question, answer FROM turns WHERE chat = '_memory' ORDER BY id").fetchall()
        want = [(n["title"], n["body"]) for n in notes]
        if [(q, a) for _, q, a in cur] == want:
            return
        need = Counter(want)
        del_ids, kept = [], Counter()
        for row_id, q, a in cur:
            if kept[q, a] < need[q, a]:
                kept[q, a] += 1
            else:
                del_ids.append((row_id,))
        to_add = []
        for pair in want:
            if kept[pair] > 0:
                kept[pair] -= 1
            else:
                to_add.append(pair)
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        with c:
            if del_ids:
                c.executemany("DELETE FROM turns WHERE id = ?", del_ids)
            if to_add:
                c.executemany(
                    "INSERT INTO turns(chat, ord, question, answer, tools, data, web, compacted, created) "
                    "VALUES ('_memory', 1, ?, ?, '', '{}', 0, 0, ?)",
                    [(t, b, now) for t, b in to_add],
                )


def hybrid(query, limit=20):  # recall: keyword hits (search) and meaning hits (vectors) merged by reciprocal rank fusion
    import services, sqlite_vec
    vec = services.embed([query], "search_query")[0]
    ser_vec = sqlite_vec.serialize_float32(vec)
    with DB_LOCK:
        rows = db().execute(
            "SELECT t.chat, t.id, t.question, substr(t.answer, 1, 200), t.created, t.web, t.rating FROM "
            "(SELECT rowid, distance FROM turns_vec WHERE embedding MATCH ? AND k = ?) v JOIN turns t ON t.id = v.rowid "
            "WHERE v.distance < ? ORDER BY v.distance",
            (ser_vec, limit, MAX_DISTANCE),
        ).fetchall()
    near = [_hit(r) for r in rows]
    score, hit = {}, {}
    for hits in (near, search(query, limit)):  # keyword hits last: their snippet (matched terms marked) wins
        for rank, h in enumerate(hits):
            score[h["turn"]] = score.get(h["turn"], 0) + 1 / (60 + rank)  # 60: the usual RRF constant
            hit[h["turn"]] = h
    for t in score:  # rating boost: tiebreaker, not a hard filter
        r = hit[t].get("rating", 0)
        if r == 1:
            score[t] *= 1.2
        elif r == -1:
            score[t] *= 0.5
    return [hit[t] for t in sorted(score, key=score.get, reverse=True)][:limit]
