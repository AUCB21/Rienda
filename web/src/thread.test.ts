import test from "node:test";
import assert from "node:assert/strict";
import type { Item, Pair } from "./api.ts";
import { blocks, checkpoints, hostsOf, parseEnding, summary, touched, turn, turnItems, type Block } from "./thread.ts";

const diff = "--- before\n+++ C:/x/a.py\n@@ -1,1 +1,2 @@\n a\n+b";
const cp = "checkpoint refs/agent/abc in C:/x (undo: git ...)";
const call = (name: string, step: number, out?: string): Item => ({ type: "tool", text: name + " {}", step, ...(out != null && { out }) });
// the same turn as the backend saves it (narration is "content") and as the live run builds it ("nar")
const mk = (nar: string): Item[] => [
  { type: "reasoning", text: "hm" }, { type: nar, text: "Looking at x first." },
  call("read_file", 1, "ok"), { type: "diff", text: diff }, { type: "nar", text: cp },
];
const pair = (trace: Item[], answer = "done"): Pair => ({ question: "q", answer, trace });
// a block tree without the item payloads: its shape
const shape = (bs: Block[]): unknown[] => bs.map(b => b.kind === "fold" ? { k: b.kind, key: b.key, head: b.head, in: shape(b.blocks) }
  : b.kind === "group" ? { k: b.kind, key: b.key, head: b.head, n: b.items.length } : { k: b.kind, key: b.key, t: b.kind === "item" ? b.it.type : "" });

test("a saved turn and its live run give the same blocks", () => {
  const saved = blocks(turnItems(pair(mk("content"))), false), live = blocks(mk("nar"), false);
  assert.deepEqual(shape(saved), shape(live));
  assert.equal(saved[0].kind, "fold");
});

test("summary: past, present and thoughts", () => {
  const t = [call("read_file", 1, "a"), call("read_file", 2, "b"), call("run_command", 3, "c")];
  assert.equal(summary(t), "Read 2 files, ran a command");
  const run = call("run_command", 4);
  assert.equal(summary([...t.slice(0, 2), run], run), "Read 2 files, running a command");
  const th: Item[] = [1, 2, 3, 4].map(() => ({ type: "reasoning", text: "x" }));
  const [fold] = blocks(th, false);
  assert.equal(fold.kind === "fold" && fold.head, "Thought 4 times");
  assert.equal((blocks(th.slice(0, 1), false)[0] as { head: string }).head, "Thought once");
});

test("a fold with only diffs counts file changes", () => {
  const [g] = blocks([{ type: "diff", text: diff }, { type: "diff", text: diff }], false);
  assert.equal(g.kind === "fold" && g.head, "2 file changes");
});

test("live: the newest two plain sections stay out of the fold", () => {
  const items: Item[] = [1, 2, 3, 4].flatMap(n => [{ type: "reasoning", text: "t" + n }, { type: "nar", text: "n" + n }]);
  const sec = (running: boolean) => blocks(items, running);
  assert.equal(sec(false).length, 1);
  const live = sec(true);
  assert.equal(live[0].kind, "fold");
  assert.equal(live.length, 3);  // the fold of the older sections (8 in all), then the newest two
});

test("live: the running step is the first call without a result", () => {
  const [g] = blocks([call("read_file", 1, "ok"), call("run_command", 2)], true);
  assert.ok(g.kind === "group" && g.step?.step === 2 && g.head === "Read a file, running a command");
  assert.equal((blocks([call("run_command", 2)], false)[0] as { step?: Item }).step, undefined);
});

test("a pending approval is not folded", () => {
  const ask: Item = { type: "confirm", text: "run_command", id: "1", options: { once: "Allow once" } };
  const old: Item[] = [{ type: "reasoning", text: "x" }, { type: "nar", text: "n" }, { type: "reasoning", text: "y" }];
  const bs = blocks([...old, call("run_command", 1), ask], true);  // the call comes first: the card shows it
  const g = bs.find(b => b.kind === "group");
  assert.ok(g && g.kind === "group" && g.pending);
  assert.ok(bs.every(b => b.kind !== "fold" || b.blocks.every(x => x.kind !== "group")));
  const [d] = blocks([{ type: "diff", text: diff }, ask], false);  // a section that leads with a non-call stays out on its own
  assert.ok(d.kind === "group" && d.pending);
  const [done] = blocks([call("run_command", 1), { ...ask, chosen: "Allow once" }], false);
  assert.equal(done.kind, "fold");
});

test("verdict: forced reason plus a Verified answer, forced warn dropped", () => {
  const warn: Item = { type: "warn", text: "answered after cap of 128 tool calls reached" };
  const t = turn(pair([call("read_file", 1, "ok"), warn], "Done.\nVerified:\n- a\nNot verified:\n- b\nBye"));
  assert.equal(t.verdict?.why, "cap of 128 tool calls reached");
  assert.deepEqual(t.verdict?.end, { head: "Done.", verified: ["a"], notVerified: ["b"], tail: "Bye" });
  assert.ok(!JSON.stringify(t.blocks).includes("cap of"));
  const plain = turn(pair([warn], "Just prose."));
  assert.equal(plain.verdict, null);
  assert.ok(JSON.stringify(plain.blocks).includes("cap of"));
  assert.equal(turn(pair([], "Verified:\n- a")).verdict, null);  // no forced reason: no card
});

test("parseEnding", () => {
  assert.equal(parseEnding("no lists"), null);
  assert.deepEqual(parseEnding("**Verified:** one plain\nNot verified:\n1) x"), { head: "", verified: ["one plain"], notVerified: ["x"], tail: "" });
  assert.equal(parseEnding("Verified:\n- a\nthen prose")?.tail, "then prose");
  assert.equal(parseEnding("Verified:\n"), null);
});

test("hostsOf skips failed or skipped reads and keeps the first URL per host", () => {
  const read = (u: string, out: string): Item => ({ type: "tool", text: `fetch_page {"url": "${u}"}`, out, step: 1 });
  const h = hostsOf([read("https://www.a.com/1", "ok"), read("https://a.com/2", "ok"), read("https://b.com/", "ERROR x"), read("https://c.com/", "skipped"),
    read("https://d.com/", "### Error"), { type: "tool", text: "run_command {}", out: "ok" }]);
  assert.deepEqual([...h], [["a.com", "https://www.a.com/1"]]);
});

test("checkpoints come from nar lines", () => {
  assert.deepEqual(checkpoints(mk("nar")), [{ ref: "refs/agent/abc", project: "C:/x" }]);
  assert.deepEqual(turn(pair(mk("content"))).checkpoints, [{ ref: "refs/agent/abc", project: "C:/x" }]);
});

test("an old pair has reasoning and no trace", () => {
  const p: Pair = { question: "q", answer: "a", reasoning: "because" };
  assert.deepEqual(turnItems(p), [{ type: "reasoning", text: "because" }]);
  assert.equal(turn(p).blocks[0].kind, "fold");
  assert.deepEqual(turnItems({ question: "q", answer: "a" }), []);
});

test("touched sums a file's diffs", () => {
  const f = touched([{ type: "diff", text: diff }, { type: "diff", text: diff }, { type: "deleted", text: "x" }]);
  assert.deepEqual([...f], [["C:/x/a.py", { adds: 2, dels: 0, gone: false }]]);
});
