import test from "node:test";
import assert from "node:assert/strict";
import type { Ev, Item } from "./api.ts";
import { createFoldDraft } from "./fold.ts";

const deepFreeze = <T>(o: T): T => { if (o && typeof o === "object" && !Object.isFrozen(o)) { Object.freeze(o); Object.values(o).forEach(deepFreeze); } return o; };
// every event is frozen: the draft must not mutate it
const feed = (d: ReturnType<typeof createFoldDraft>, evs: Ev[]) => { evs.forEach(e => d.apply(deepFreeze(e))); return d; };
const run = (evs: Ev[]) => feed(createFoldDraft("c", "q"), evs);
const call: Ev = { type: "tool", text: "read_file {}", step: 1 };

test("reasoning merges across metrics and closes at the next real event", () => {
  const d = run([{ type: "reasoning", text: "a" }, { type: "stats", model: "m", prompt_tps: 1, gen_tps: 2 }, { type: "progress", phase: "prompt", ctx: 1, n_ctx: 2, frac: 0.5 }, { type: "meta", model: "m", n_ctx: 1, steps: null }, { type: "reasoning", text: "b" }]);
  assert.deepEqual(d.snapshot().items, [{ type: "reasoning", text: "ab", open: true }]);
  feed(d, [{ type: "content", text: "x" }]);
  assert.deepEqual(d.snapshot().items.map(i => [i.type, i.text, i.open]), [["reasoning", "ab", false], ["content", "x", undefined]]);
  feed(d, [{ type: "reasoning", text: "c" }]);
  assert.equal(d.snapshot().items.length, 3);  // a new block
});

test("content accumulates into one text item, a tool turns it into nar, a step starts a new one", () => {
  assert.deepEqual(run([{ type: "content", text: "he" }, { type: "content", text: "llo" }]).snapshot().items, [{ type: "content", text: "hello" }]);
  assert.deepEqual(run([{ type: "content", text: "look" }, call]).snapshot().items.map(i => i.type), ["nar", "tool"]);
  assert.deepEqual(run([{ type: "content", text: "a" }, { type: "step" }, { type: "content", text: "b" }]).snapshot().items.map(i => i.text), ["a", "b"]);
});

test("result and draft attach to their step's call; a missing step throws", () => {
  const d = run([call, { type: "draft", step: 1, text: "wri" }, { type: "result", step: 1, text: "ok" }]);
  assert.deepEqual(d.snapshot().items, [{ ...call, draft: "wri", out: "ok" }]);
  assert.throws(() => run([call, { type: "result", step: 2, text: "x" }]), /result for missing step 2/);
  assert.throws(() => run([{ type: "draft", step: 1, text: "x" }]), /draft for missing step 1/);
});

test("confirm, approval (also replayed), nar, diff, inject and warn are items", () => {
  const options = { once: "Run once" };
  const d = run([{ type: "confirm", id: "k", text: "run it?", options }]);
  assert.deepEqual(d.snapshot().items, [{ type: "confirm", id: "k", text: "run it?", options }]);
  feed(d, [{ type: "approval", id: "k", label: "Run once" }]);
  assert.equal(d.snapshot().items[0].chosen, "Run once");
  feed(d, [{ type: "approval", id: "gone", label: "x" }]);
  assert.equal(d.snapshot().items.length, 1);  // no card: nothing to mark
  const e = run(["nar", "diff", "inject", "warn"].map(type => ({ type, text: type }) as Ev));
  assert.deepEqual(e.snapshot().items.map(i => i.type), ["nar", "diff", "inject", "warn"]);
});

test("budget, signals, stats and meta", () => {
  const budget = { n: 1, limit: 2, n_ctx: 3, exact: true, parts: {} }, signals = { fails: 0, fail_limit: 6, calls: 1, max_calls: null, repeat: null };
  const d = run([{ type: "budget", ...budget }, { type: "signals", ...signals }, { type: "stats", model: "m", prompt_tps: 5, gen_tps: 9 }]);
  const s = d.snapshot();
  assert.equal(s.budget?.n, 1); assert.equal(s.signals?.calls, 1);
  assert.equal(d.st, " · m · prompt 5 t/s · gen 9 t/s");
  feed(d, [{ type: "stats", model: "m", prompt_tps: null, gen_tps: 9 }]);
  assert.equal(d.st, " · m · gen 9 t/s");  // no prompt speed outside Local
  assert.deepEqual(s.items, []);
});

test("error, stopped and done set the outcome", () => {
  let d = run([{ type: "error", error: "boom\nmore", kind: "quota" }]);
  assert.equal(d.out, "error");
  assert.deepEqual(d.snapshot().items, [{ type: "error", text: "boom\nmore", kind: "quota" }]);
  d = run([{ type: "stopped" }]);
  assert.equal(d.out, "stopped"); assert.equal(d.snapshot().items[0].type, "stopped");
  const done: Ev = { type: "done", turn: 3, answer: "a", trace: [], chat: "c", stats: { model: "m", prompt_tps: null, gen_tps: 1, seconds: 2 } };
  d = run([{ type: "content", text: "a" }, done]);
  assert.equal(d.out, "done");
  assert.equal(d.got, true); assert.equal(createFoldDraft("c", "q").got, false);
});

test("an unknown event throws", () => {
  assert.throws(() => createFoldDraft("c", "q").apply({ type: "nope" } as unknown as Ev), /unknown event nope/);
});

test("a changed item is a new object after a snapshot, the others keep theirs", () => {
  const d = run([call, { type: "content", text: "x" }]), a = d.snapshot();
  feed(d, [{ type: "result", step: 1, text: "ok" }]);
  const b = d.snapshot();
  assert.notEqual(b.items[0], a.items[0]); assert.equal(b.items[1], a.items[1]);
  assert.equal(a.items[0].out, undefined);
});

test("content after a tool, with no step between, is a new content item", () => {
  const d = run([{ type: "content", text: "look" }, call, { type: "content", text: "more" }]);
  assert.deepEqual(d.snapshot().items.map(i => [i.type, i.text]), [["nar", "look"], ["tool", "read_file {}"], ["content", "more"]]);
});
