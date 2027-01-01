"""The live runs: one handle per chat (replay buffer, subscribers, steering, its task) and the one busy rule. Also each chat's last browser shot."""

import asyncio, json, time
import config as C

TERMINAL = frozenset(("done", "error", "stopped"))
_LATEST = frozenset(("progress", "stats", "signals", "draft"))
_MERGE = frozenset(("reasoning", "content"))
RUNS = {}  # chat id -> its Run, while it runs
SUBS = {}  # running subagents of every chat: id -> {chat, task, files (the paths only it may change), control (its parent's), t (its asyncio.Task)}
LOCKS = set()  # chats being compacted: busy, though no run is live
SHOTS = {}  # chat id -> the live dict its runs' browser fills (dispatch.Browser); outlives the run, so the card keeps the last shot


class Run:
    def __init__(self, task, project=None, auto=False):
        self.started = int(time.time() * 1000)  # ms, as the page's clock counts: its "12s" is right on a page that joins later
        self.task, self.project = task, project  # project: for a page that watches a run it didn't start (another device): an unsaved chat keeps its project only in the starting browser
        self._log, self._latest_idx, self._dead, self.subs = [], {}, 0, set()  # _log + tombstoned _latest_idx: chronological O(1) replay buffer; subs: live queues
        self._pending_kind, self._pending_chunks = None, []
        self.control = {"inject": [], "answer_now": False, **({"auto": True} if auto else {})}  # see steer()
        self.steered = []  # the user's mid-run messages, to tell them from subagent reports in inject
        self.t = None  # the asyncio.Task (a strong ref: the run must finish and save even if the page disconnects)
        self.ended = asyncio.Event()  # set when the run's terminal handling is over, whatever the outcome

    def _flush(self):
        if self._pending_kind is not None:
            self._log.append({"type": self._pending_kind, "text": "".join(self._pending_chunks)})
            self._pending_kind = None
            self._pending_chunks.clear()

    def _compact(self):
        idx_to_type = {i: t for t, i in self._latest_idx.items()}
        new_log, new_idx = [], {}
        for i, e in enumerate(self._log):
            if e is not None:
                if (t := idx_to_type.get(i)) is not None:
                    new_idx[t] = len(new_log)
                new_log.append(e)
        self._log, self._latest_idx, self._dead = new_log, new_idx, 0

    @property
    def events(self):
        self._flush()
        return [e for e in self._log if e is not None] if self._dead else list(self._log)


def busy(chat=None):  # chat None: any run
    return bool(RUNS or LOCKS) if chat is None else chat in RUNS or chat in LOCKS


def live(chat):
    return SHOTS.setdefault(chat, {"v": 0, "url": "", "img": b"", "mime": ""})


def shots():  # for status(): only chats that browsed
    return {c: {"v": d["v"], "url": d["url"]} for c, d in SHOTS.items() if d["v"] or d["url"]}


def active():
    return [{"chat": c, "task": r.task, "project": r.project, "started": r.started} for c, r in RUNS.items()]


def emit(chat, e):
    t = e["type"]
    assert t in C.EVENTS, f"unknown event {t}"
    r = RUNS[chat]
    if t in _LATEST:  # high-frequency: tombstone prior slot and append at chronological position (amortized O(1))
        if t != "progress":  # progress is a no-op in fold.ts and must not split coalesced text streams
            r._flush()
        if (old := r._latest_idx.get(t)) is not None:
            r._log[old] = None
            r._dead += 1
        r._latest_idx[t] = len(r._log)
        r._log.append(e)
        if r._dead >= 64 and r._dead * 2 >= len(r._log):
            r._compact()
    elif t in _MERGE and len(e) == 2 and "text" in e:
        if r._pending_kind == t:
            r._pending_chunks.append(e["text"])
        else:
            r._flush()
            r._pending_kind = t
            r._pending_chunks.append(e["text"])
    else:
        r._flush()
        r._log.append(e)
    for q in r.subs:
        q.put_nowait(e)


def finish(chat, e):  # subscribers hold their queue, so they still drain e after the pop
    if r := RUNS.get(chat):
        unread = [m for m in r.control["inject"] if m in r.steered]  # sent too late for the model to read: the page keeps them
        emit(chat, e | {"unread": unread} if unread else e)
        del RUNS[chat]


def stream(chat, replay):  # plain def: subscribe now, not when Starlette first iterates (a fast failure would be lost)
    q = asyncio.Queue()
    r = RUNS[chat]
    if replay:
        for e in r.events:
            q.put_nowait(e)
    r.subs.add(q)

    async def gen():
        dumps = json.dumps
        try:
            while True:
                e = await q.get()
                yield f"data: {dumps(e)}\n\n"
                if e["type"] in TERMINAL:
                    return
        finally:
            r.subs.discard(q)

    return gen()


def start(chat, task, work, on_stopped, project=None, auto=False):  # work(run): the coroutine function that does the run and finish()es it; on_stopped(): the ledger row of a cancel. Returns the first subscriber's stream
    r = RUNS[chat] = Run(task, project, auto=auto)
    s = stream(chat, False)  # subscribe before work() can finish
    r.t = asyncio.create_task(work(r))

    def end(t):  # one callback for every outcome, so `ended` never depends on callback order; also covers a cancel before work() starts
        try:
            x = None if t.cancelled() else t.exception()  # also marks it retrieved, so asyncio doesn't log it
            if RUNS.get(chat) is r:  # a late callback must not finish a newer run of the chat
                if t.cancelled():
                    finish(chat, {"type": "stopped"})
                    on_stopped()
                elif x:  # work() died before finish(): without this the chat stays busy and its streams never end
                    finish(chat, {"type": "error", "error": f"{type(x).__name__}: {x}", "kind": ""})
        finally:
            r.ended.set()

    r.t.add_done_callback(end)
    return s


def steer(chat, message=None, answer_now=False, auto=None):  # False: no run for this chat
    if not (r := RUNS.get(chat)):
        return False
    if message and message.strip():
        r.steered.append(message.strip())
        r.control["inject"].append(message.strip())
    if answer_now:
        r.control["answer_now"] = True
    if auto is not None:
        if auto:
            r.control["auto"] = True
        else:
            r.control.pop("auto", None)
    return True


def kill_sub(n):  # its parent is told only when the user did it: see /api/subagent/stop
    assert n in SUBS, f"no subagent {n}"
    SUBS[n]["t"].cancel()


def cancel(chat):  # Task.cancel must run on the event loop thread. False: the run finished as Stop was clicked
    if r := RUNS.get(chat):
        r.t.cancel()
    return bool(r)


async def stop(chat):  # cancel, and return once the stopped event and the ledger row are done
    # ponytail: a tool thread (asyncio.to_thread: web_search/fetch_page cache_put) or a slot save in flight can't be cancelled and may still
    # write a cache row or slot file after this (and after a delete). The orphans are invisible (chats come from turns) and are purged by
    # cache_days / slots_keep; the upgrade is to await those threads.
    if r := RUNS.get(chat):
        r.t.cancel()
        await r.ended.wait()
