import test from "node:test";
import assert from "node:assert/strict";
import type { Ev, Pair } from "./api.ts";
import { createRunSession, type Deps } from "./runSession.ts";

const done = (chat = "c"): Ev => ({ type: "done", turn: 7, answer: "A", trace: [], chat, stats: { model: "m", prompt_tps: null, gen_tps: 1, seconds: 1 } });
const frame = (evs: Ev[]) => evs.map(e => `data: ${JSON.stringify(e)}\n\n`).join("");
// a streaming answer cut in pieces of n characters, so frames split mid-event
const stream = (text: string, n = 7) => new ReadableStream<Uint8Array>({ start(c) { for (let i = 0; i < text.length; i += n) c.enqueue(new TextEncoder().encode(text.slice(i, i + n))); c.close(); } });
const sse = (evs: Ev[], n?: number) => new Response(stream(frame(evs), n));
// a stream the test closes itself: events can be fed one at a time
const open = () => { let c!: ReadableStreamDefaultController<Uint8Array>; const body = new ReadableStream<Uint8Array>({ start: k => { c = k; } }); return { res: new Response(body), send: (evs: Ev[]) => c.enqueue(new TextEncoder().encode(frame(evs))), end: () => c.close() }; };
const tick = () => new Promise(r => setTimeout(r, 0));

function setup(replies: (url: string, body: any) => Response | Promise<Response> | Error, extra: Partial<Deps> = {}) {
  const calls: { url: string; body: any }[] = [], posts: [string, any][] = [], dones: [string, Pair][] = [], notes: string[] = [], frames: (() => void)[] = [];
  let refreshed = 0, now = 0, wrote = 0, open = "c";
  const session = createRunSession({
    fetch: async (url, init) => { const body = JSON.parse(String(init?.body)); calls.push({ url: String(url), body }); const r = await replies(String(url), body); if (r instanceof Error) throw r; return r; },
    post: async (u, b) => { posts.push([u, b]); return {}; }, notify: (pre, b) => notes.push(pre + b), now: () => now,
    frame: f => { frames.push(f); return () => { const i = frames.indexOf(f); if (i >= 0) frames.splice(i, 1); }; },
    chat: () => open, think: () => true, projectOf: id => id === "c" ? "/p" : null,
    onDone: (c, p) => dones.push([c, p]), onWrote: () => wrote++, refresh: () => refreshed++, clear: async () => {}, ...extra,
  });
  return { session, calls, posts, dones, notes, frames, get refreshed() { return refreshed; }, get wrote() { return wrote; }, setNow: (n: number) => now = n, setOpen: (c: string) => open = c };
}

test("a run reaches done: the pair goes to onDone, live clears, the line says how long", async () => {
  const t = setup(() => sse([{ type: "stats", model: "m", prompt_tps: 3, gen_tps: 4 }, { type: "content", text: "hi" }, done()]));
  const p = t.session.ask("q", "c");
  assert.equal(t.session.get().running, true);
  assert.deepEqual(t.session.get().live, { chat: "c", task: "q", items: [], budget: undefined, signals: undefined });
  t.setNow(65_000);
  await p;
  const s = t.session.get();
  assert.equal(s.running, false); assert.equal(s.live, null);
  assert.deepEqual(s.slot, { kind: "done", text: "done in 1m 5s · m · prompt 3 t/s · gen 4 t/s" });
  assert.equal(t.dones.length, 1); assert.equal(t.dones[0][0], "c");
  assert.deepEqual({ ...t.dones[0][1], created: "" }, { id: 7, question: "q", answer: "A", rating: 0, trace: [], stats: done().type === "done" ? (done() as any).stats : 0, created: "" });
  assert.deepEqual(t.calls[0], { url: "/api/run", body: { task: "q", think: true, chat: "c", project: "/p" } });
  assert.ok(t.notes.includes("✓ Run finished"));
  assert.equal(t.refreshed, 1); assert.equal(t.session.streaming("c"), false);
});

test("a 409 attaches to the chat's live run", async () => {
  const t = setup(url => url === "/api/run" ? new Response("{}", { status: 409 }) : sse([{ type: "content", text: "x" }, done()]));
  await t.session.ask("q", "c");
  assert.deepEqual(t.calls.map(c => c.url), ["/api/run", "/api/attach"]);
  assert.equal(t.session.get().slot?.kind, "done");
});

test("a refused run (400) is the error item and its line", async () => {
  const t = setup(() => Response.json({ error: "no project\nmore" }, { status: 400 }));
  await t.session.ask("q", "c");
  const s = t.session.get();
  assert.deepEqual(s.slot, { kind: "error", text: "run failed: no project. Retry from the thread" });
  assert.deepEqual(s.live?.items, [{ type: "error", text: "no project\nmore", kind: undefined }]);
  assert.equal(s.running, false);
});

test("an error event keeps its cause in the slot and its item in the live answer", async () => {
  const t = setup(() => sse([{ type: "error", error: "429 slow down", kind: "quota" }]));
  await t.session.ask("q", "c");
  assert.deepEqual(t.session.get().slot, { kind: "error", text: "run failed: 429 slow down. Retry from the thread", cause: "quota" });
  assert.equal(t.session.get().live?.items[0].type, "error");
  assert.ok(t.notes.includes("✗ Run failed: 429 slow down"));
});

test("a stop event keeps the live answer and says stopped", async () => {
  const t = setup(() => sse([{ type: "content", text: "x" }, { type: "stopped" }]));
  await t.session.ask("q", "c");
  assert.deepEqual(t.session.get().slot, { kind: "stopped", text: "stopped" });
  assert.deepEqual(t.session.get().live?.items.map(i => i.type), ["content", "stopped"]);
});

test("resume to an empty stream clears live and is not an error", async () => {
  const t = setup(() => new Response(""));
  await t.session.ask("q", "c", true);
  assert.equal(t.calls[0].url, "/api/attach");
  assert.equal(t.session.get().live, null); assert.equal(t.session.get().slot, null);
});

test("a stream that ends without a terminal event is lost, and the live answer stays", async () => {
  const t = setup(() => sse([{ type: "content", text: "partial" }]));
  await t.session.ask("q", "c");
  assert.deepEqual(t.session.get().slot, { kind: "lost", text: "connection lost: the server closed the stream before the run finished. Check that it is running, then Retry" });
  assert.equal(t.session.get().live?.items[0].text, "partial");
});

test("a failing fetch is lost with the error", async () => {
  const t = setup(() => new Error("offline"));
  await t.session.ask("q", "c");
  assert.deepEqual(t.session.get().slot, { kind: "lost", text: "connection lost: Error: offline. Check that the server is running, then Retry" });
  assert.equal(t.session.get().running, false);
});

test("no events and not a resume is the error item", async () => {
  const t = setup(() => new Response(""));
  await t.session.ask("q", "c");
  assert.deepEqual(t.session.get().slot, { kind: "error", text: "run failed: the run ended without a response (see etc/agent.log). Retry from the thread" });
  assert.equal(t.session.get().live?.items[0].text, "the run ended without a response (see etc/agent.log)");
});

test("a queued /clear clears its chat after the run, never reaches the model, and the next item still runs", async () => {
  const cleared: string[] = [];
  const t = setup((_, b) => sse([{ type: "content", text: b.task }, done(b.chat)]), { clear: async c => { cleared.push(c); } });
  t.session.setQueue([{ chat: "c", text: "/clear" }, { chat: "a", text: "next" }]);
  await t.session.ask("first", "c");
  await tick(); await tick(); await tick();
  assert.deepEqual(cleared, ["c"]);
  assert.deepEqual(t.calls.map(c => c.body.task), ["first", "next"]);
  assert.equal(t.session.get().running, false);
});

test("the queue drains in order after a run ends", async () => {
  const t = setup((_, b) => sse([{ type: "content", text: b.task }, done(b.chat)]));
  t.session.setQueue([{ chat: "a", text: "second" }, { chat: "b", text: "third" }]);
  await t.session.ask("first", "c");
  await tick(); await tick(); await tick();
  assert.deepEqual(t.calls.map(c => [c.body.task, c.body.chat]), [["first", "c"], ["second", "a"], ["third", "b"]]);
  assert.deepEqual(t.session.get().queue, []); assert.equal(t.session.get().running, false);
  assert.equal(t.dones.length, 3); assert.equal(t.refreshed, 1);  // only the last run asks for a status
});

test("re-attach takes the open chat first and one run at a time", async () => {
  const gate = open(), t = setup(() => gate.res);
  const active = [{ chat: "a", task: "ta" }, { chat: "b", task: "tb" }];
  t.setOpen("b");
  t.session.attach(active);
  assert.equal(t.session.get().running, true);
  t.session.attach(active);  // a poll while one is attached: nothing
  await tick();
  assert.deepEqual(t.calls.map(c => [c.url, c.body.chat, c.body.task]), [["/api/attach", "b", "tb"]]);
  assert.equal(t.session.streaming("b"), true);
  gate.send([done("b")]); gate.end();
  await tick(); await tick();
  assert.equal(t.session.get().running, false);
});

test("re-attach skips a chat this page already streams", async () => {
  const gate = open(), t = setup(() => gate.res);
  const p = t.session.ask("q", "c");
  t.session.attach([{ chat: "c", task: "q" }]);  // running: no second stream
  assert.equal(t.calls.length, 1);
  gate.end(); await p;
  t.session.attach([{ chat: "c", task: "q" }]);  // free again
  await tick();
  assert.equal(t.calls.length, 2);
});

test("get() is the same object until something changes, and events batch into one emit per frame", async () => {
  const gate = open(), t = setup(() => gate.res);
  let emits = 0; t.session.subscribe(() => emits++);
  const p = t.session.ask("q", "c");
  await tick();
  const a = t.session.get(); assert.equal(t.session.get(), a);
  t.session.note(""); assert.equal(t.session.get(), a);  // no slot, still none
  const before = emits;
  gate.send([{ type: "content", text: "a" }, { type: "content", text: "b" }, { type: "reasoning", text: "r" }]);
  await tick();
  assert.equal(emits, before); assert.equal(t.session.get(), a);  // folded, not shown yet
  assert.equal(t.frames.length, 1);
  t.frames[0]();
  assert.equal(emits, before + 1);
  assert.deepEqual(t.session.get().live?.items.map(i => i.text), ["ab", "r"]);
  gate.send([{ type: "stopped" }]); await tick();
  assert.equal(t.session.get().slot?.kind, "stopped");  // an error or stop shows at once
  assert.equal(t.frames.length, 0);
  gate.end(); await p;
});

test("a note takes the line during a run, unnote blanks only its own", async () => {
  const gate = open(), t = setup(() => gate.res);
  const p = t.session.ask("q", "c");
  await tick();
  gate.send([{ type: "stats", model: "m", prompt_tps: 2, gen_tps: 3 }]); await tick();
  t.session.note("clear failed: x");
  assert.equal(t.session.get().slot?.kind, "note");
  t.session.unnote("other"); assert.equal(t.session.get().slot?.text, "clear failed: x");
  t.session.unnote("clear failed: x"); assert.equal(t.session.get().slot, null);
  gate.end(); await p;
});

test("a diff event tells the file lists to read again", async () => {
  const t = setup(() => sse([{ type: "diff", text: "d" }, done()]));
  await t.session.ask("q", "c");
  assert.equal(t.wrote, 1);
});

test("stop posts /api/cancel and empties the queue; steer and answer-now post to /api/steer", async () => {
  const t = setup(() => new Response(""));
  t.session.setQueue([{ chat: "c", text: "x" }]);
  await t.session.stop("c");
  assert.deepEqual(t.posts[0], ["/api/cancel", { chat: "c" }]); assert.deepEqual(t.session.get().queue, []);
  await t.session.steer("c", "hey"); await t.session.answerNow("c");
  assert.deepEqual(t.posts.slice(1), [["/api/steer", { chat: "c", message: "hey" }], ["/api/steer", { chat: "c", answer_now: true }]]);
});

test("choose posts /api/confirm and marks the live card chosen, later events keep it", async () => {
  const gate = open(), t = setup(() => gate.res);
  const p = t.session.ask("q", "c");
  await tick();
  gate.send([{ type: "confirm", id: "k", text: "run?", options: { once: "Run once" } }]); await tick();
  t.frames[0]();
  const card = t.session.get().live!.items[0];
  t.session.choose(card, "once");
  assert.deepEqual(t.posts[0], ["/api/confirm", { id: "k", choice: "once" }]);
  assert.equal(t.session.get().live!.items[0].chosen, "Run once");
  assert.equal(card.chosen, undefined);  // the old item is not mutated
  gate.send([{ type: "content", text: "go" }]); await tick(); t.frames[0]();
  assert.equal(t.session.get().live!.items[0].chosen, "Run once");
  assert.ok(t.notes.includes("● Approval waiting: run?"));
  // denying with steering feedback injects /api/steer before resolving /api/confirm
  gate.send([{ type: "confirm", id: "k2", text: "run2?", options: { once: "Allow once", deny: "Deny" } }]); await tick();
  t.frames[0]();
  const card2 = t.session.get().live!.items[2];
  t.session.choose(card2, "deny", "use pytest instead");
  await tick();
  assert.deepEqual(t.posts.slice(1), [["/api/steer", { chat: "c", message: "use pytest instead" }], ["/api/confirm", { id: "k2", choice: "deny" }]]);
  gate.end(); await p;
});

test("drop clears a finished run's live answer but not a running one's", async () => {
  const gate = open(), t = setup(() => gate.res);
  const p = t.session.ask("q", "c");
  t.session.drop(); assert.ok(t.session.get().live);
  gate.end(); await p;
  t.session.drop(); assert.equal(t.session.get().live, null);
});

test("two asks at once: one run and one queued item, the queued one runs after", async () => {
  const gate = open(), t = setup((_, b) => b.task === "a" ? gate.res : sse([done(b.chat)]));
  const p = t.session.ask("a", "c");
  t.session.ask("b", "c");
  t.session.ask("r", "c", true);  // a resume while running is ignored
  assert.equal(t.calls.length, 1);
  assert.deepEqual(t.session.get().queue, [{ chat: "c", text: "b" }]);
  gate.send([done()]); gate.end(); await p;
  await tick(); await tick();
  assert.deepEqual(t.calls.map(c => c.body.task), ["a", "b"]);
  assert.deepEqual(t.session.get().queue, []);
});

test("done in the same chunk as content leaves no frame queued and live stays null", async () => {
  const t = setup(() => sse([{ type: "content", text: "x" }, done()], 1000));
  await t.session.ask("q", "c");
  assert.equal(t.frames.length, 0);
  t.frames.forEach(f => f());
  assert.equal(t.session.get().live, null);
});

test("a throwing first event of a resume keeps the live answer and says lost", async () => {
  const t = setup(() => sse([{ type: "result", step: 9, text: "x" }]));
  await t.session.ask("q", "c", true);
  assert.equal(t.session.get().slot?.kind, "lost");
  assert.ok(t.session.get().live);
});
