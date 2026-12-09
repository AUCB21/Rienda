import test from "node:test";
import assert from "node:assert/strict";
import type { Ev, Item } from "./api.ts";
import { fold, init } from "./fold.ts";

const deepFreeze = <T>(o: T): T => { if (o && typeof o === "object" && !Object.isFrozen(o)) { Object.freeze(o); Object.values(o).forEach(deepFreeze); } return o; };
// every event goes through a frozen state and a frozen event: a mutation throws
const run = (evs: Ev[]) => evs.reduce((s, e) => deepFreeze(fold(s, deepFreeze(e))), deepFreeze(init("c", "q")));
const call: Ev = { type: "tool", text: "read_file {}", step: 1 };

test("reasoning merges across metrics and closes at the next real event", () => {
  const s = run([{ type: "reasoning", text: "a" }, { type: "stats", model: "m", prompt_tps: 1, gen_tps: 2 }, { type: "progress", phase: "prompt", ctx: 1, n_ctx: 2, frac: 0.5 }, { type: "meta", model: "m", n_ctx: 1, steps: null }, { type: "reasoning", text: "b" }]);
  assert.deepEqual(s.items, [{ type: "reasoning", text: "ab", open: true }]);
  const t = fold(s, { type: "content", text: "x" });
  assert.deepEqual(t.items.map(i => [i.type, i.text, i.open]), [["reasoning", "ab", false], ["content", "x", undefined]]);
  assert.equal(fold(t, { type: "reasoning", text: "c" }).items.length, 3);  // a new block
});

test("content accumulates into one text item, a tool turns it into nar, a step starts a new one", () => {
  let s = run([{ type: "content", text: "he" }, { type: "content", text: "llo" }]);
  assert.deepEqual(s.items, [{ type: "content", text: "hello" }]);
  s = run([{ type: "content", text: "look" }, call]);
  assert.deepEqual(s.items.map(i => i.type), ["nar", "tool"]);
  s = run([{ type: "content", text: "a" }, { type: "step" }, { type: "content", text: "b" }]);
  assert.deepEqual(s.items.map(i => i.text), ["a", "b"]);
});

test("result and draft attach to their step's call; a missing step throws", () => {
  const s = run([call, { type: "draft", step: 1, text: "wri" }, { type: "result", step: 1, text: "ok" }]);
  assert.deepEqual(s.items, [{ ...call, draft: "wri", out: "ok" }]);
  assert.throws(() => run([call, { type: "result", step: 2, text: "x" }]), /result for missing step 2/);
  assert.throws(() => run([{ type: "draft", step: 1, text: "x" }]), /draft for missing step 1/);
});

test("confirm, approval (also replayed), nar, diff, inject and warn are items", () => {
  const options = { once: "Run once" };
  let s = run([{ type: "confirm", id: "k", text: "run it?", options }]);
  assert.deepEqual(s.items, [{ type: "confirm", id: "k", text: "run it?", options }]);
  s = fold(s, { type: "approval", id: "k", label: "Run once" });
  assert.equal(s.items[0].chosen, "Run once");
  assert.equal(fold(s, { type: "approval", id: "gone", label: "x" }).items.length, 1);  // no card: nothing to mark
  s = run(["nar", "diff", "inject", "warn"].map(type => ({ type, text: type }) as Ev));
  assert.deepEqual(s.items.map(i => i.type), ["nar", "diff", "inject", "warn"]);
});

test("budget, signals, stats and meta", () => {
  const budget = { n: 1, limit: 2, n_ctx: 3, parts: {} }, signals = { fails: 0, fail_limit: 6, calls: 1, max_calls: null, repeat: null };
  let s = run([{ type: "budget", ...budget }, { type: "signals", ...signals }, { type: "stats", model: "m", prompt_tps: 5, gen_tps: 9 }]);
  assert.equal(s.budget?.n, 1); assert.equal(s.signals?.calls, 1);
  assert.equal(s.st, " · m · prompt 5 t/s · gen 9 t/s");
  s = fold(s, { type: "stats", model: "m", prompt_tps: null, gen_tps: 9 });
  assert.equal(s.st, " · m · gen 9 t/s");  // no prompt speed outside Local
  assert.deepEqual(s.items, []);
});

test("error, stopped and done set the outcome", () => {
  let s = run([{ type: "error", error: "boom\nmore", kind: "quota" }]);
  assert.deepEqual(s.out, { kind: "error", error: "boom\nmore", cause: "quota" });
  assert.deepEqual(s.items, [{ type: "error", text: "boom\nmore", kind: "quota" }]);
  assert.deepEqual(run([{ type: "error", error: "x" }]).out, { kind: "error", error: "x", cause: "" });
  s = run([{ type: "stopped" }]);
  assert.deepEqual(s.out, { kind: "stopped" }); assert.equal(s.items[0].type, "stopped");
  const done: Ev = { type: "done", turn: 3, answer: "a", trace: [], chat: "c", stats: { model: "m", prompt_tps: null, gen_tps: 1, seconds: 2 } };
  s = run([{ type: "content", text: "a" }, done]);
  assert.deepEqual(s.out, { kind: "done", ev: done });
  assert.equal(s.got, true); assert.equal(init("c", "q").got, false);
});

test("an unknown event throws", () => {
  assert.throws(() => fold(init("c", "q"), { type: "nope" } as unknown as Ev), /unknown event nope/);
});

test("a changed item is a new object, the others keep theirs", () => {
  const a = run([call, { type: "content", text: "x" }]), b = fold(a, { type: "result", step: 1, text: "ok" });
  assert.notEqual(b.items[0], a.items[0]); assert.equal(b.items[1], a.items[1]);
  assert.equal(a.items[0].out, undefined);
});

test("content after a tool, with no step between, is a new content item", () => {
  const s = run([{ type: "content", text: "look" }, call, { type: "content", text: "more" }]);
  assert.deepEqual(s.items.map(i => [i.type, i.text]), [["nar", "look"], ["tool", "read_file {}"], ["content", "more"]]);
});
