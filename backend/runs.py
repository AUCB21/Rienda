"""The live runs: one handle per chat (replay buffer, subscribers, steering, its task) and the one busy rule. Also each chat's last browser shot."""

import asyncio, json
import config as C
import dispatch

TERMINAL = ("done", "error", "stopped")
RUNS = {}  # chat id -> its Run, while it runs
SHOTS = {}  # chat id -> the live dict its runs' browser fills (dispatch.Browser); outlives the run, so the card keeps the last shot


class Run:
    def __init__(self, task, project=None):
        self.task, self.project = task, project  # project: for a page that watches a run it didn't start (another device): an unsaved chat keeps its project only in the starting browser
        self.events, self.subs = [], set()  # events: replay buffer for a page that attaches late; subs: live queues
        self.control = {"inject": [], "answer_now": False}  # see steer()
        self.t = None  # the asyncio.Task (a strong ref: the run must finish and save even if the page disconnects)
        self.ended = asyncio.Event()  # set when the run's terminal handling is over, whatever the outcome


def busy(chat=None):  # chat None: any run
    return bool(RUNS) if chat is None else chat in RUNS


def live(chat):
    return SHOTS.setdefault(chat, dispatch.new_live())


def shots():  # for status(): only chats that browsed
    return {c: {"v": d["v"], "url": d["url"]} for c, d in SHOTS.items() if d["v"] or d["url"]}


def active():
    return [{"chat": c, "task": r.task, "project": r.project} for c, r in RUNS.items()]


def emit(chat, e):
    assert e["type"] in C.EVENTS, f"unknown event {e['type']}"
    r = RUNS[chat]
    if e["type"] in ("progress", "stats", "signals", "draft"):  # high-frequency: buffer only the latest of each
        r.events = [x for x in r.events if x["type"] != e["type"]]
    r.events.append(e)
    for q in r.subs:
        q.put_nowait(e)


def finish(chat, e):  # subscribers hold their queue, so they still drain e after the pop
    if chat in RUNS:
        emit(chat, e)
        del RUNS[chat]


def stream(chat, replay):  # plain def: subscribe now, not when Starlette first iterates (a fast failure would be lost)
    q = asyncio.Queue()
    r = RUNS[chat]
    for e in r.events if replay else ():
        q.put_nowait(e)
    r.subs.add(q)

    async def gen():
        try:
            while True:
                yield f"data: {json.dumps(e := await q.get())}\n\n"
                if e["type"] in TERMINAL:
                    return
        finally:
            r.subs.discard(q)

    return gen()


def start(chat, task, work, on_stopped, project=None):  # work(run): the coroutine function that does the run and finish()es it; on_stopped(): the ledger row of a cancel. Returns the first subscriber's stream
    r = RUNS[chat] = Run(task, project)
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


def steer(chat, message, answer_now):  # False: no run for this chat
    if not (r := RUNS.get(chat)):
        return False
    if message and message.strip():
        r.control["inject"].append(message.strip())
    if answer_now:
        r.control["answer_now"] = True
    return True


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
