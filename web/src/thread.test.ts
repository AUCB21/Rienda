import test from "node:test";
import assert from "node:assert/strict";
import type { Item, Pair } from "./api.ts";
import { askMeta, askOptions, blocks, chatFiles, checkpoints, draftFileSpans, hostsOf, label, parseEnding, resolvePath, scanChatFiles, summary, touched, turn, turnItems, type Block } from "./thread.ts";

const diff = "--- before\n+++ C:/x/a.py\n@@ -1,1 +1,2 @@\n a\n+b";
const cp = "checkpoint refs/agent/abc in C:/x (undo: git ...)";
const call = (name: string, step: number, out?: string): Item => ({ type: "tool", text: name + " {}", step, ...(out != null && { out }) });
// the same turn as the backend saves it (narration is "content") and as the live run builds it ("nar")
const mk = (nar: string): Item[] => [
  { type: "reasoning", text: "hm" }, { type: nar, text: "Looking at x first." },
  call("read_file", 1, "ok"), { type: "diff", text: diff }, { type: "nar", text: cp },
];
const pair = (trace: Item[], answer = "done"): Pair => ({ id: 1, question: "q", answer, rating: 0, trace, stats: { model: "m", prompt_tps: null, gen_tps: 1, seconds: 1 }, created: "2026-01-01T00:00:00Z" });  // the shape the backend saves
// a block tree without the item payloads: its shape
const shape = (bs: Block[]): unknown[] => bs.map(b => b.kind === "fold" ? { k: b.kind, key: b.key, head: b.head, in: shape(b.blocks) }
  : { k: b.kind, key: b.key, t: b.kind === "item" ? b.it.type : "" });
const L = (text: string, live = false) => label({ type: "tool", text, step: 1 }, live);

test("a saved turn and its live run give the same blocks", () => {
  const saved = blocks(turnItems(pair(mk("content"))), false), live = blocks(mk("nar"), false);
  assert.deepEqual(shape(saved), shape(live));
  assert.equal(saved[0].kind, "fold");
});

test("summary: past tense, and thoughts only when the fold has no calls", () => {
  const t = [call("read_file", 1, "a"), call("read_file", 2, "b"), call("run_command", 3, "c")];
  assert.equal(summary(t), "Read 2 files, ran a command");
  const [f] = blocks([{ type: "reasoning", text: "x" }, ...t], false);
  assert.equal(f.kind === "fold" && f.head, "Read 2 files, ran a command");
  const th: Item[] = [1, 2, 3, 4].map(() => ({ type: "reasoning", text: "x" }));
  const [fold] = blocks(th, false);
  assert.equal(fold.kind === "fold" && fold.head, "Thought 4 times");
  assert.equal((blocks(th.slice(0, 1), false)[0] as { head: string }).head, "Thought once");
});

test("a fold with only diffs counts file changes", () => {
  const [g] = blocks([{ type: "diff", text: diff }, { type: "diff", text: diff }], false);
  assert.equal(g.kind === "fold" && g.head, "2 file changes");
});

test("live: every plain section is in the one live fold, the newest included", () => {
  const items: Item[] = [1, 2, 3, 4].flatMap(n => [{ type: "reasoning", text: "t" + n }, { type: "nar", text: "n" + n }]);
  const sec = (running: boolean) => blocks(items, running);
  assert.equal(sec(false).length, 1);
  const live = sec(true);
  assert.equal(live.length, 1);
  assert.ok(live[0].kind === "fold" && live[0].blocks.length === 8 && live[0].live && live[0].current);
});

test("live: the running call is the first one without a result", () => {
  const [f] = blocks([call("read_file", 1, "ok"), call("run_command", 2)], true);
  assert.deepEqual(f.kind === "fold" && f.blocks.map(b => b.kind === "call" && b.live), [false, true]);
  assert.ok(blocks([call("run_command", 2)], false).every(b => b.kind === "fold"));
});

test("a thought attaches to the next call; a final one stays its own block", () => {
  const th: Item = { type: "reasoning", text: "why" }, fin: Item = { type: "reasoning", text: "done" };
  const [f] = blocks([th, call("read_file", 1, "ok"), fin], false);
  assert.ok(f.kind === "fold" && f.blocks.length === 2);
  const [c, t] = f.blocks;
  assert.ok(c.kind === "call" && c.thought === th && t.kind === "think" && t.it === fin);
  const [g] = blocks([th, { type: "nar", text: "n" }], false);  // narration, not a call, follows
  assert.ok(g.kind === "fold" && g.blocks[0].kind === "think");
});

test("live: a streaming thought stays its own block until a call follows", () => {
  const th: Item = { type: "reasoning", text: "why", open: true };
  const inside = (items: Item[]) => { const [f] = blocks(items, true); return f.kind === "fold" ? f.blocks : []; };
  const [a] = inside([th]);
  assert.ok(a.kind === "think" && a.busy);
  const bs = inside([{ ...th, open: false }, call("read_file", 1)]);
  assert.deepEqual(bs.map(b => b.kind), ["call"]);
  assert.ok(bs[0].kind === "call" && bs[0].thought && bs[0].live);
});

test("a diff merges into the call with its step; an unmatched one is its own row", () => {
  const edit = call("edit_file", 7, "edited a.py"), d = { type: "diff", text: diff, step: 7 }, lone = { type: "diff", text: diff };
  const [f] = blocks([edit, d, lone], false);
  assert.ok(f.kind === "fold" && f.blocks.length === 2 && f.adds === 2);
  const [row, own] = f.blocks;
  assert.ok(row.kind === "call" && row.it === edit && row.diff === d);
  assert.ok(own.kind === "call" && own.it === lone && own.diff === lone);
  assert.deepEqual(label(lone), { verb: "Edited", obj: "C:/x/a.py", mono: true, range: undefined });
  assert.equal(label({ type: "diff", text: "deleted C:/x/a.py" }).verb, "Deleted");
});

test("labels", () => {
  assert.deepEqual(L(`web_search {"query": "css grid"}`), { verb: "Searched", obj: '"css grid"', mono: false, range: undefined });
  assert.equal(L(`web_search {"query": "css grid"}`, true).verb, "Searching");
  assert.deepEqual(L(`fetch_page {"url": "https://www.w3schools.com/css/x.asp"}`), { verb: "Read", obj: "w3schools.com/css/x.asp", mono: true, range: undefined });
  assert.deepEqual(L(`read_file {"path": "m.html", "start": 100}`), { verb: "Read", obj: "m.html", mono: true, range: "#L100" });
  assert.deepEqual(L(`run_command {"command": "npm run build"}`), { verb: "Ran", obj: "npm run build", mono: true, range: undefined });
  assert.equal(L(`run_command {"command": "x", "background": true}`).verb, "Started");
  assert.deepEqual(L(`edit_file {"path": "m.html"}`), { verb: "Edited", obj: "m.html", mono: true, range: undefined });
  assert.deepEqual(L(`mcp_thing {"a": 1}`), { verb: "", obj: `mcp_thing({"a": 1})`, mono: true });
  assert.deepEqual(L(`read_file {"path": `), { verb: "", obj: `read_file({"path": )`, mono: true });  // invalid JSON
  assert.deepEqual(L(`edit_file {"path":"a \\"b\\".html","old":"x\\n  .cont`), { verb: "Edited", obj: 'a "b".html', mono: true, range: undefined });  // a saved call is cut at ~200 chars
});

test("a waiting approval is not folded and hides its call", () => {
  const ask: Item = { type: "confirm", text: "run_command", id: "1", options: { once: "Allow once" } };
  const old: Item[] = [{ type: "reasoning", text: "x" }, { type: "nar", text: "n" }, { type: "reasoning", text: "y" }];
  const bs = blocks([...old, call("run_command", 1), ask], true);  // the call comes first: the card shows it
  assert.ok(bs.some(b => b.kind === "item" && b.it === ask));
  assert.ok(bs.every(b => b.kind !== "fold" || b.blocks.every(x => x.kind !== "call" && !(x.kind === "item" && x.it === ask))));
  assert.ok(JSON.stringify(shape(bs)).indexOf('"k":"call"') < 0);
  const [d, w] = blocks([{ type: "diff", text: diff }, ask], false);
  assert.ok(d.kind === "fold" && w.kind === "item" && w.it === ask);
  const [done] = blocks([call("run_command", 1), { ...ask, chosen: "Allow once" }], false);
  assert.ok(done.kind === "fold" && done.blocks.length === 2);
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

test("touched sums a file's diffs", () => {
  const f = touched([{ type: "diff", text: diff }, { type: "diff", text: diff }, { type: "deleted", text: "x" }]);
  assert.deepEqual([...f], [["C:/x/a.py", { adds: 2, dels: 0, gone: false }]]);
});

test("chatFiles tracks one chat's reads, outlines, edits and deletes, newest first", () => {
  assert.equal(resolvePath("C:\\x\\", "./sub/../b.py"), "C:/x/b.py");
  assert.equal(resolvePath("C:/x", "D:\\other\\c.ts"), "D:/other/c.ts");
  const items: Item[] = [
    { type: "tool", text: `read_file {"path": "b.py"}`, out: "print(1)", step: 1 },
    { type: "tool", text: `read_file {"path": "missing.py"}`, out: "ERROR: no such file", step: 2 },
    { type: "tool", text: `read_file {"path": ".env"}`, out: "The user denied this call. Don't retry it: continue another way or answer.", step: 3 },
    { type: "tool", text: `outline {"path": "src"}`, out: "src/app.ts\n1: function f()", step: 4 },  // folder outline: not a file
    { type: "tool", text: `outline {"path": "src/app.ts"}`, out: "1: function f()", step: 5 },
    { type: "tool", text: `read_file {"path": "a.py"}`, out: "a", step: 6 },
    { type: "diff", text: "--- before\n+++ C:/x/A.py\n@@ -1,1 +1,2 @@\n a\n+b" },  // merges case-insensitively with a.py
  ];
  const got = chatFiles(items, "C:/x");
  assert.deepEqual(got.map(f => ({ path: f.path, adds: f.adds, dels: f.dels, gone: f.gone, edited: f.edited, n: f.diffs.length })), [
    { path: "C:/x/A.py", adds: 1, dels: 0, gone: false, edited: true, n: 1 },
    { path: "C:/x/src/app.ts", adds: 0, dels: 0, gone: false, edited: false, n: 0 },
    { path: "C:/x/b.py", adds: 0, dels: 0, gone: false, edited: false, n: 0 },
  ]);
  // live seed: a later read moves b.py to the top; a delete marks A.py gone and drops old patches
  const live: Item[] = [
    { type: "diff", text: "deleted C:/x/A.py" },
    { type: "tool", text: `read_file {"path": "b.py"}`, out: "print(1)", step: 7 },
  ];
  const merged = [...scanChatFiles(live, "C:/x", scanChatFiles(items, "C:/x")).values()].reverse();
  assert.deepEqual(merged, chatFiles([...items, ...live], "C:/x"));
  assert.equal(merged[0].path, "C:/x/b.py");
  assert.ok(merged[1].path === "C:/x/A.py" && merged[1].gone && merged[1].diffs.length === 0);
  // another chat in the same project starts empty
  assert.deepEqual(chatFiles([], "C:/x"), []);
});

test("askMeta and askOptions parse shell, file, secret and MCP approvals cleanly", () => {
  assert.deepEqual(askMeta("run_command in C:/Projects/Rienda\nnpm test\ntrust is paused: this chat has web content"), {
    title: "Run command", cwd: "C:/Projects/Rienda", command: "npm test", shell: true, why: "Trust is paused: this chat has web content",
  });
  assert.deepEqual(askMeta("write_file C:/Projects/Rienda/a.py (12 chars)\nin C:/Projects/Rienda, not writable yet"), {
    title: "Write file", cwd: "C:/Projects/Rienda", command: "C:/Projects/Rienda/a.py (12 chars)", shell: false, why: "",
  });
  assert.deepEqual(askMeta("read_file C:/Projects/Rienda/.env\nlooks like a secret"), {
    title: "Read secret", cwd: "", command: "C:/Projects/Rienda/.env", shell: false, why: "looks like a secret",
  });
  const rows = (o: Record<string, string>, question?: boolean) => askOptions(o, question).map(r => [r.id, r.label, r.hint, !!r.broad]);
  assert.deepEqual(rows({ once: "Allow once", always: "Always allow “npm test” in C:/My Projects/Rienda", everywhere: "Always allow “npm test” in every project", trust: "Always allow all commands in /srv/app", auto: "Allow all in this chat", deny: "Deny" }), [
    ["once", "Allow once", "", false],
    ["always", "Always allow “npm test”", "This project", false],
    ["everywhere", "Always allow “npm test”", "All projects", true],
    ["trust", "Always allow all commands", "This project", true],
    ["auto", "Allow all", "This chat", true],
  ]);
  const q = { "AUCB21 (this repo only)": "AUCB21 (this repo only)", "call f()": "call f()" };
  assert.deepEqual(rows(q, true), [["AUCB21 (this repo only)", "AUCB21", "this repo only", false], ["call f()", "call f()", "", false]]);  // the id, what the agent gets, stays whole
});

test("draftFileSpans highlights workspace file paths with or without @ and surrounding punctuation", () => {
  const fs = new Set(["cc-track/docs/dev/SQLITE_MIGRATION_PLAN.md", "src/app.ts"]);
  assert.deepEqual(draftFileSpans("plain text without files", fs), [{ text: "plain text without files" }]);
  assert.deepEqual(draftFileSpans("el plan cc-track/docs/dev/SQLITE_MIGRATION_PLAN.md está listo?", fs), [
    { text: "el plan " },
    { text: "cc-track/docs/dev/SQLITE_MIGRATION_PLAN.md", file: true },
    { text: " está listo?" },
  ]);
  assert.deepEqual(draftFileSpans("ver (@src/app.ts), gracias!", fs), [
    { text: "ver (" },
    { text: "@src/app.ts", file: true },
    { text: "), gracias!" },
  ]);
});
