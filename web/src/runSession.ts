// The client of a run: it streams the events into the live answer, keeps the queue, the status line and the re-attach rule.
// One state for the whole app, like launch.ts. React-free (the browser's fetch, timers and frames come in as deps) so node --test runs it.
import type { Ev, Item, Kind, Live, Pair, Queued } from "./api.ts";
import { dur } from "./api.ts";
import { edit, fold, init, type Fold } from "./fold.ts";

// the ONE line under the thread: the newest message wins. note: anything App says; done is only announced, working is the ticker
export type Slot = { kind: "note" | "working" | "done" | "error" | "stopped" | "lost"; text: string; cause?: Kind };
export type RunState = { live: Live | null; running: boolean; queue: Queued[]; slot: Slot | null };
export type Deps = {
  fetch: typeof fetch; post: (url: string, body: object) => Promise<unknown>; notify: (pre: string, body: string) => void; now: () => number;
  frame: (f: () => void) => () => void;  // returns its cancel
  every: (f: () => void, ms: number) => () => void;
  chat: () => string; think: () => boolean; projectOf: (id: string) => string | null;
  onDone: (chat: string, pair: Pair) => void;  // the saved answer: App appends it when that chat is open
  onWrote: () => void;  // a write happened: the file lists read again
  refresh: () => void;  // a run ended with nothing queued: re-read /api/status
  clear: (chat: string) => Promise<void>;  // a queued /clear reaching the front: clear that chat
};

export function createRunSession(d: Deps) {
  let state: RunState = { live: null, running: false, queue: [], slot: null }, cur: Fold | null = null, cancelFrame: (() => void) | undefined;
  const subs = new Set<() => void>(), streams = new Set<string>();  // streams: chats whose event stream this page is consuming
  const set = (next: Partial<RunState>) => {
    const n = { ...state, ...next };
    if ((Object.keys(n) as (keyof RunState)[]).every(k => Object.is(n[k], state[k]))) return;  // get() stays the same object while nothing changed
    state = n;
    subs.forEach(f => f());
  };
  const slot = (kind: Slot["kind"], text: string, cause?: Kind): Slot => ({ kind, text, ...cause ? { cause } : {} });
  const liveOf = (f: Fold | null): Live | null => f && { chat: f.chat, task: f.task, items: f.items, budget: f.budget, signals: f.signals };
  const flush = () => { cancelFrame?.(); cancelFrame = undefined; set({ live: liveOf(cur) }); };  // one update per frame: a burst of events is one emit; the end of a run flushes at once

  async function ask(task: string, forChat: string, resume = false) {  // forChat: the chat the question belongs to, maybe not the one on screen (queued). resume: attach to its running run
    if (state.running) { if (!resume) set({ queue: [...state.queue, { chat: forChat, text: task }] }); return; }  // cur, the frame and the stream are session-wide: one run at a time, a double submit queues
    streams.add(forChat);
    cur = init(forChat, task);
    set({ running: true });
    flush();
    const t0 = d.now(), secs = () => Math.round((d.now() - t0) / 1000);
    const stopTick = d.every(() => set({ slot: slot("working", `working… ${dur(secs())}${cur!.st}`) }), 1000);
    const handle = (e: Ev) => {
      cur = { ...cur!, got: true };  // before the fold: a throw on the first replayed event must keep the live answer
      cur = fold(cur, e);
      switch (e.type) {
        case "confirm": d.notify("● ", "Approval waiting: " + e.text.split("\n")[0]); break;
        case "diff": d.onWrote(); break;
        case "error": set({ slot: slot("error", `run failed: ${e.error.split("\n")[0]}. Retry from the thread`, e.kind ?? "") }); d.notify("✗ ", "Run failed: " + e.error); break;
        case "stopped": set({ slot: slot("stopped", "stopped") }); d.notify("", "Run stopped"); break;
        case "done": {  // the saved answer replaces the live one
          cancelFrame?.(); cancelFrame = undefined;
          d.onDone(e.chat, { id: e.turn, question: task, answer: e.answer, rating: 0, trace: e.trace, stats: e.stats, created: new Date(d.now()).toISOString() });  // created: the server's is set at save, a moment earlier
          set({ live: null, slot: slot("done", `done in ${dur(secs())}${cur.st}`) }); d.notify("✓ ", "Run finished");
          return;
        }
      }
      e.type === "error" || e.type === "stopped" ? flush() : cancelFrame ??= d.frame(flush);
    };
    try {
      const go = (url: string) => d.fetch(url, { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ task, think: d.think(), chat: forChat, project: d.projectOf(forChat) || null }) });
      let res = await go(resume ? "/api/attach" : "/api/run");
      if (res.status === 409) res = await go("/api/attach");  // this chat already has a live run
      if (!res.ok) return handle({ type: "error", error: (await res.json()).error });  // e.g. 400 from a failed route assert
      const reader = res.body!.getReader(), dec = new TextDecoder();
      let buf = "";
      for (let r; !(r = await reader.read()).done;) {
        buf += dec.decode(r.value, { stream: true });
        const events = buf.split("\n\n");
        buf = events.pop()!;  // incomplete tail: wait for the next chunk
        events.forEach(l => handle(JSON.parse(l.slice(6))));  // "data: " prefix
      }
      if (cur.got && !cur.out) set({ slot: slot("lost", "connection lost: the server closed the stream before the run finished. Check that it is running, then Retry") });  // e.g. the backend restarted mid-run
      if (!cur.got && !resume) handle({ type: "error", error: "the run ended without a response (see etc/agent.log)" });
    } catch (err) {
      set({ slot: slot("lost", "connection lost: " + err + ". Check that the server is running, then Retry") });
    } finally {
      stopTick();
      streams.delete(forChat);
      if (cancelFrame) flush();  // a lost connection: show what arrived
      if (resume && !cur!.got) { cur = null; set({ live: null }); }  // nothing to attach to: the run already finished and saved
      for (let c; (c = state.queue[0])?.text === "/clear";) { set({ queue: state.queue.slice(1) }); await d.clear(c.chat); }  // a queued /clear is a command, never a question: it clears when its turn comes; running stays true meanwhile so a submit queues
      const [q, ...rest] = state.queue;
      set({ running: false, queue: q ? rest : state.queue });
      q ? ask(q.text, q.chat) : d.refresh();
    }
  }

  return {
    subscribe: (f: () => void) => (subs.add(f), () => { subs.delete(f); }),
    get: () => state,
    ask,
    streaming: (chat: string) => streams.has(chat),
    // the status poll's active runs: attach to one, the open chat's first, and only while none is consumed here (the next poll takes the rest)
    attach: (active: { chat: string; task: string }[] = []) => {
      if (state.running) return;
      const free = active.filter(a => !streams.has(a.chat)), a = free.find(a => a.chat === d.chat()) ?? free[0];
      if (a) ask(a.task, a.chat, true);
    },
    drop: () => { if (!state.running) { cur = null; set({ live: null }); } },  // another chat opened: a finished run's leftovers go
    setQueue: (queue: Queued[]) => set({ queue }),
    note: (text: string) => set({ slot: text ? slot("note", text) : null }),
    unnote: (text: string) => { if (state.slot?.kind === "note" && state.slot.text === text) set({ slot: null }); },  // blank only our own message
    stop: (chat: string) => { set({ queue: [] }); return d.post("/api/cancel", { chat }); },  // the run's handler then gets the "stopped" event
    steer: (chat: string, message: string) => d.post("/api/steer", { chat, message }),
    answerNow: (chat: string) => d.post("/api/steer", { chat, answer_now: true }),
    choose: (it: Item, v: string) => {  // a choice on a tool call that waits for approval
      d.post("/api/confirm", { id: it.id, choice: v });
      const i = cur?.items.findIndex(x => x.type === "confirm" && x.id === it.id) ?? -1;
      if (state.live && i >= 0) { cur = { ...cur!, items: edit(cur!.items, i, { chosen: it.options![v] }) }; flush(); }
    },
  };
}
export type RunSession = ReturnType<typeof createRunSession>;
