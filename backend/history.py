"""Chats: the SQLite store (agent.db: turns + an FTS5 index over question, answer and tool calls/results), the selected chat."""

import json, sqlite3, sys, threading
from datetime import datetime, timedelta, timezone
import sqlite_vec
import config as C
import services

CHAT = None  # chat the next question belongs to (set at startup to the newest one)
conn = None  # opened on first use, so tests can repoint C.DB first
INDEXING = threading.Lock()  # one index_vectors() at a time: the startup backfill thread vs a turn saved meanwhile
MAX_DISTANCE = 0.30  # cosine distance cut for vector hits (EmbeddingGemma-2, 12 paraphrases incl. Spanish: 0.13-0.28, unrelated >= 0.307), since
# nearest neighbours always exist and an unrelated web turn must not come back and pause trust mode
MIN_VEC_CHARS = 40  # shorter turns ("ok", "thanks") get no vector: they sit ~0.27 from any short query; keyword search still finds them

SCHEMA = """
CREATE TABLE IF NOT EXISTS turns(
  id INTEGER PRIMARY KEY, chat TEXT NOT NULL, ord REAL NOT NULL,  -- ord: position in the chat (compact slots the summary in before the kept turns)
  question TEXT, answer TEXT, tools TEXT,  -- tools: tool calls + results from msgs, for search
  data TEXT,  -- JSON: trace, stats, msgs?
  web INTEGER, compacted INTEGER DEFAULT 0, rating INTEGER DEFAULT 0, created TEXT);
CREATE INDEX IF NOT EXISTS turns_chat ON turns(chat, ord);
CREATE TABLE IF NOT EXISTS chat_meta(chat TEXT PRIMARY KEY, data TEXT NOT NULL);  -- JSON: the sidebar's pinned, title, unread, archived, project
CREATE TABLE IF NOT EXISTS cache(chat TEXT, tool TEXT, key TEXT, result TEXT, created TEXT, PRIMARY KEY(chat, tool, key));
CREATE TABLE IF NOT EXISTS failed_runs(id INTEGER PRIMARY KEY, chat TEXT NOT NULL, question TEXT, outcome TEXT, detail TEXT, seconds INTEGER, created TEXT, kind TEXT);  -- runs that ended in error or Stop: they save no turn, so the ledger reads them here
CREATE VIRTUAL TABLE IF NOT EXISTS turns_fts USING fts5(question, answer, tools, content='turns', content_rowid='id');
CREATE TRIGGER IF NOT EXISTS turns_ai AFTER INSERT ON turns BEGIN
  INSERT INTO turns_fts(rowid, question, answer, tools) VALUES (new.id, new.question, new.answer, new.tools);
END;
CREATE TRIGGER IF NOT EXISTS turns_ad AFTER DELETE ON turns BEGIN
  INSERT INTO turns_fts(turns_fts, rowid, question, answer, tools) VALUES ('delete', old.id, old.question, old.answer, old.tools);
END;
CREATE VIRTUAL TABLE IF NOT EXISTS turns_vec USING vec0(embedding float[%d] distance_metric=cosine);  -- rowid = turns.id
CREATE TRIGGER IF NOT EXISTS turns_vec_ad AFTER DELETE ON turns BEGIN
  DELETE FROM turns_vec WHERE rowid = old.id;
END;
""" % C.EMBED_DIM


def db():
    global conn
    if conn is None:
        conn = sqlite3.connect(C.DB, check_same_thread=False)  # writes run on the event loop one at a time
        conn.enable_load_extension(True)
        sqlite_vec.load(conn)
        conn.enable_load_extension(False)
        conn.executescript(SCHEMA)
        if "kind" not in [r[1] for r in conn.execute("PRAGMA table_info(failed_runs)")]:  # a ledger from before kinds
            conn.execute("ALTER TABLE failed_runs ADD COLUMN kind TEXT")
        with conn:  # purge: cached tool results past cache_days
            conn.execute("DELETE FROM cache WHERE created < ?", (_cutoff(),))
        index_memory(C.memory_notes())
    return conn


def _cutoff():  # ISO UTC, same format as created: rows below it are stale
    return (datetime.now(timezone.utc) - timedelta(days=C.cfg()["cache_days"])).isoformat(timespec="seconds")


def cached(chat, tool, key):  # the stored result, or None when missing or stale
    row = db().execute(
        "SELECT result FROM cache WHERE chat = ? AND tool = ? AND key = ? AND created >= ?", (chat, tool, key, _cutoff())
    ).fetchone()
    return row[0] if row else None


def cache_put(chat, tool, key, result):
    with db() as c:
        c.execute(
            "INSERT OR REPLACE INTO cache(chat, tool, key, result, created) VALUES (?, ?, ?, ?, ?)",
            (chat, tool, key, result, datetime.now(timezone.utc).isoformat(timespec="seconds")),
        )


def sources():  # the pages fetch_page read, across chats, newest read first: {url, chats: how many chats read it, last}. Addresses and dates, never the cached text; the stale purge runs only when the DB opens, so the cutoff is applied here too
    return [{"url": r[0], "chats": r[1], "last": r[2]} for r in db().execute(
        "SELECT key, count(*), max(created) FROM cache WHERE tool = 'fetch_page' AND created >= ? GROUP BY key ORDER BY max(created) DESC LIMIT 500", (_cutoff(),))]


def _insert(chat, question, answer, trace, stats, msgs, ord=None, web=None, outcome=None):  # web=None: computed from msgs; outcome: "done" or "forced" (turns saved before it was stored have none)
    msgs = msgs or []
    calls = [c["function"] for m in msgs for c in m.get("tool_calls") or []]
    tools = "\n".join(
        [f"{f['name']} {f['arguments']}" for f in calls] + [m["content"] for m in msgs if m["role"] == "tool"]
    )
    data = {"trace": trace, "stats": stats} | ({"msgs": msgs} if msgs else {}) | ({"outcome": outcome} if outcome else {})
    with db() as c:
        return c.execute(  # -> the new turn's id
            "INSERT INTO turns(chat, ord, question, answer, tools, data, web, created) VALUES "
            "(?, coalesce(?, (SELECT max(ord) + 1 FROM turns WHERE chat = ?), 1), ?, ?, ?, ?, ?, ?)",
            (chat, ord, chat, question, answer, tools, json.dumps(data),
             int(web if web is not None else any(C.is_web(f["name"]) for f in calls)),datetime.now(timezone.utc).isoformat(timespec="seconds")),
        ).lastrowid


def chats():  # newest first; count and title ignore compacted turns; web: some turn used a web tool (trust is paused in that chat); a renamed chat's title and its other sidebar flags come from chat_meta
    meta = {c: json.loads(d) for c, d in db().execute("SELECT chat, data FROM chat_meta")}
    return [
        {"id": r[0], "title": clip(r[1]), "count": r[2], "web": bool(r[3])} | meta.get(r[0], {})
        for r in db().execute(
            "SELECT chat, (SELECT question FROM turns u WHERE u.chat = t.chat AND NOT compacted ORDER BY ord LIMIT 1), count(*), max(web) "
            "FROM turns t WHERE NOT compacted AND chat != '_memory' GROUP BY chat ORDER BY CAST(chat AS INTEGER) DESC"
        )
    ]


def turns(chat):
    return [
        {"id": i, "question": q, "answer": a, "rating": rt, "created": c} | {k: v for k, v in json.loads(d).items()}
        for i, q, a, d, rt, c in db().execute("SELECT id, question, answer, data, rating, created FROM turns WHERE chat = ? AND NOT compacted ORDER BY ord", (chat,))
    ]


def add_to_history(chat, question, answer, trace, stats, msgs=None, outcome=None):  # -> the turn's id
    turn = _insert(chat, question, answer, trace, stats, msgs, outcome=outcome)
    index_new()
    return turn


def run_failed(chat, question, outcome, detail, seconds, kind=""):  # kind: llm.kind(), what the page tells the user to do about an error  # a run that ended in "error" or "stopped": no turn is saved, the ledger keeps a row
    assert outcome in ("error", "stopped"), outcome
    with db() as c:
        c.execute("INSERT INTO failed_runs(chat, question, outcome, detail, seconds, created, kind) VALUES (?, ?, ?, ?, ?, ?, ?)",
                  (chat, question, outcome, detail[:300], seconds, datetime.now(timezone.utc).isoformat(timespec="seconds"), kind))


def clip(t, n=80):  # a title of at most n characters, ending in … when it was longer
    return t[:n] + "…" * (len(t) > n)


def runs(limit=300):  # the runs ledger, newest first. Saved turns: outcome done/forced, or None for one saved before outcomes were stored; "turn" is its 1-based place among the chat's shown turns (the #chat/<id>/t/<n> anchor), None once compacted. Then the failed and stopped runs, which have no turn. Compaction summaries (empty stats) and forks' copies are not runs
    names = {c["id"]: c["title"] for c in chats()}
    out = [
        {"chat": r[0], "created": r[1], "outcome": r[2], "detail": r[3], "model": r[4], "seconds": r[5], "tokens": r[6], "est": r[7] == 0, "calls": r[8], "turn": r[9], "title": names.get(r[0]) or clip(r[10])}
        for r in db().execute(
            "SELECT chat, created, json_extract(data, '$.outcome'), json_extract(data, '$.stats.forced'), json_extract(data, '$.stats.model'), json_extract(data, '$.stats.seconds'), "
            "json_extract(data, '$.stats.budget.n'), json_extract(data, '$.stats.budget.exact'), "
            "(SELECT count(*) FROM json_each(t.data, '$.trace') WHERE json_extract(value, '$.type') = 'tool' AND json_extract(value, '$.step') IS NOT NULL), "
            "CASE WHEN NOT compacted THEN (SELECT count(*) FROM turns u WHERE u.chat = t.chat AND NOT u.compacted AND u.ord <= t.ord) END, question "
            "FROM turns t WHERE chat != '_memory' AND json_extract(data, '$.stats') != '{}' AND json_extract(data, '$.fork') IS NULL ORDER BY created DESC, id DESC LIMIT ?", (limit,))
    ] + [
        {"chat": r[0], "created": r[1], "outcome": r[2], "detail": r[3], "model": None, "seconds": r[4], "tokens": None, "est": False, "calls": None, "turn": None, "title": names.get(r[0]) or clip(r[5]), "kind": r[6] or ""}
        for r in db().execute("SELECT chat, created, outcome, detail, seconds, question, kind FROM failed_runs ORDER BY created DESC, id DESC LIMIT ?", (limit,))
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
        while rows := db().execute(
            "SELECT id, question, answer FROM turns WHERE id NOT IN (SELECT rowid FROM turns_vec) "
            "AND length(question) + length(answer) >= ? LIMIT 16", (MIN_VEC_CHARS,)
        ).fetchall():
            vecs = services.embed([f"{q}\n{a}" for _, q, a in rows], "search_document")  # question first: always inside the cut
            with db() as c:
                c.executemany("INSERT INTO turns_vec(rowid, embedding) VALUES (?, ?)",
                              [(i, sqlite_vec.serialize_float32(v)) for (i, _, _), v in zip(rows, vecs)])
    finally:
        INDEXING.release()


def rate_turn(turn_id, rating):
    assert rating in (-1, 0, 1), f"rating must be -1, 0 or 1, got {rating!r}"
    assert db().execute("SELECT 1 FROM turns WHERE id = ?", (turn_id,)).fetchone(), f"unknown turn {turn_id}"
    with db() as c:
        c.execute("UPDATE turns SET rating = ? WHERE id = ?", (rating, turn_id))


def _exists(chat_id):
    return db().execute("SELECT 1 FROM turns WHERE chat = ?", (chat_id,)).fetchone() is not None


def delete_chat(chat_id):  # an unsaved chat has no turns but may have cache rows
    with db() as c:
        c.execute("DELETE FROM turns WHERE chat = ?", (chat_id,))
        c.execute("DELETE FROM cache WHERE chat = ?", (chat_id,))
        c.execute("DELETE FROM chat_meta WHERE chat = ?", (chat_id,))
        c.execute("DELETE FROM failed_runs WHERE chat = ?", (chat_id,))


META = {"pinned": bool, "title": str, "unread": bool, "archived": bool, "project": str}


def set_meta(chat_id, **kw):  # merge sidebar flags; False or "" unsets one (an empty title falls back to the first question)
    assert _exists(chat_id), f"unknown chat {chat_id!r}"
    assert all(k in META and type(v) is META[k] for k, v in kw.items()), f"bad chat meta: {kw}"
    row = db().execute("SELECT data FROM chat_meta WHERE chat = ?", (chat_id,)).fetchone()
    merged = (json.loads(row[0]) if row else {}) | {k: v.strip() if type(v) is str else v for k, v in kw.items()}
    data = {k: v for k, v in merged.items() if v}
    with db() as c:
        c.execute("INSERT OR REPLACE INTO chat_meta(chat, data) VALUES (?, ?)", (chat_id, json.dumps(data)))


def fork_chat(chat_id):  # -> a new chat with a copy of every turn (ratings reset), to branch off without touching the original
    assert _exists(chat_id), f"unknown chat {chat_id!r}"
    top = db().execute("SELECT coalesce(max(CAST(chat AS INTEGER)), 0) FROM turns").fetchone()[0]
    new = str(max(top, int(CHAT) if CHAT and CHAT.isdigit() else 0) + 1)  # past the open unsaved chat's id too, or its first answer lands in the fork
    src = next((c for c in chats() if c["id"] == chat_id), {})  # no listed turns (all compacted): no title or project to copy
    with db() as c:  # the insert trigger indexes the copies for keyword search; index_new() embeds them
        c.execute("INSERT INTO turns(chat, ord, question, answer, tools, data, web, compacted, created) "
                  "SELECT ?, ord, question, answer, tools, json_set(data, '$.fork', 1), web, compacted, created FROM turns WHERE chat = ? ORDER BY ord", (new, chat_id))  # fork: a copy, not a run (the ledger skips it)
    set_meta(new, title=f"{src.get('title', '')} (fork)",**({"project": src["project"]} if "project" in src else {}))
    index_new()
    return new


def compact_chat(chat, summary, keep):  # all but the last `keep` turns become compacted (still searchable); summary replaces them
    assert keep > 0, "keep at least one turn"
    ids = [r[0] for r in db().execute("SELECT id FROM turns WHERE chat = ? AND NOT compacted ORDER BY ord", (chat,))]
    assert len(ids) > keep, "not enough turns to compact"
    first = db().execute("SELECT question FROM turns WHERE id = ?", (ids[0],)).fetchone()[0]  # keeps the sidebar title
    old = ids[:-keep]
    web = db().execute(f"SELECT max(web) FROM turns WHERE id IN ({','.join('?' * len(old))})", old).fetchone()[0]  # the summary carries web text if they did
    with db() as c:
        c.executemany("UPDATE turns SET compacted = 1 WHERE id = ?", [(i,) for i in old])
        ord = c.execute("SELECT min(ord) - 0.5 FROM turns WHERE chat = ? AND NOT compacted", (chat,)).fetchone()[0]
    _insert(chat, first, summary, [], {}, None, ord, web)
    index_new()


def select_chat(
    chat_id,
):  # None = new chat; an empty chat isn't saved until its first answer
    global CHAT
    assert chat_id is None or _exists(chat_id), f"unknown chat {chat_id!r}"
    CHAT = chat_id or str(db().execute("SELECT coalesce(max(CAST(chat AS INTEGER)), 0) + 1 FROM turns").fetchone()[0])
    return {"chat": CHAT, "pairs": turns(CHAT)}


def search(query, limit=20):  # every term quoted, so FTS5 syntax in user/model text can't raise; terms are ANDed
    terms = query.split()
    assert terms, "empty search query"
    match = " ".join('"' + t.replace('"', '""') + '"' for t in terms)
    return [
        {"chat": r[0], "turn": r[1], "question": r[2], "snippet": r[3], "created": r[4], "web": bool(r[5]), "rating": r[6]}
        for r in db().execute(
            "SELECT t.chat, t.id, t.question, snippet(turns_fts, -1, '[', ']', '...', 16), t.created, t.web, t.rating "
            "FROM turns_fts JOIN turns t ON t.id = turns_fts.rowid WHERE turns_fts MATCH ? ORDER BY bm25(turns_fts) LIMIT ?",
            (match, limit),
        )
    ]


def index_memory(notes):  # sync memory notes into turns as chat='_memory' so FTS and vectors pick them up
    with db() as c:
        c.execute("DELETE FROM turns WHERE chat = '_memory'")
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    for n in notes:
        with db() as c:
            c.execute(
                "INSERT INTO turns(chat, ord, question, answer, tools, data, web, compacted, created) "
                "VALUES ('_memory', 1, ?, ?, '', '{}', 0, 0, ?)",
                (n["title"], n["body"], now),
            )


def hybrid(query, limit=20):  # recall: keyword hits (search) and meaning hits (vectors) merged by reciprocal rank fusion
    vec = services.embed([query], "search_query")[0]
    near = [
        {"chat": r[0], "turn": r[1], "question": r[2], "snippet": r[3], "created": r[4], "web": bool(r[5]), "rating": r[6]}
        for r in db().execute(
            "SELECT t.chat, t.id, t.question, substr(t.answer, 1, 200), t.created, t.web, t.rating FROM "
            "(SELECT rowid, distance FROM turns_vec WHERE embedding MATCH ? AND k = ?) v JOIN turns t ON t.id = v.rowid "
            "WHERE v.distance < ? ORDER BY v.distance",
            (sqlite_vec.serialize_float32(vec), limit, MAX_DISTANCE),
        )
    ]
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
