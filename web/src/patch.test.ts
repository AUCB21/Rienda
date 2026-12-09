import test from "node:test";
import assert from "node:assert/strict";
import { isDelete, parsePatch, patchPath, patchStat } from "./patch.ts";

const nums = (t: string, total?: number) => parsePatch(t, total).map(r => r.kind === "fold" ? `fold${r.count}` : `${r.kind}${r.n}`);

const git = [
  "diff --git a/x.py b/x.py", "index 1..2 100644", "--- a/x.py", "+++ b/x.py",
  "@@ -200,4 +200,5 @@ def f():", " c1", " c2", "-old", "+new1", "+new2", " c3",
  "@@ -300,3 +301,3 @@", " d1", "-gone", "+here", " d2", "",
].join("\n");
const difflib = ["--- before", "+++ C:/x/app.py", "@@ -3,4 +3,4 @@", " a", " b", "-c", "+C", "+D", " e"].join("\n");

test("git patch: numbers start at the hunk, a fold between hunks and before the first", () => {
  assert.deepEqual(nums(git), ["fold199", "ctx200", "ctx201", "del", "add202", "add203", "ctx204", "fold96", "ctx301", "del", "add302", "ctx303"]);
  assert.equal(patchPath(git), "b/x.py");
});

test("difflib n=2 event", () => {
  assert.equal(patchPath(difflib), "C:/x/app.py");
  assert.deepEqual(nums(difflib), ["fold2", "ctx3", "ctx4", "del", "add5", "add6", "ctx7"]);
});

test("new file", () => {
  assert.deepEqual(nums("--- before\n+++ C:/x/n.py\n@@ -0,0 +1,3 @@\n+a\n+b\n+c"), ["add1", "add2", "add3"]);
});

test("+N,0: the hunk sits after line N", () => {
  const t = "--- a/x\n+++ b/x\n@@ -5,2 +4,0 @@\n-a\n-b";
  assert.deepEqual(nums(t, 10), ["fold4", "del", "del", "fold6"]);
});

test("no newline marker and the closing newline are not rows", () => {
  const no = "\\ No newline at end of file";
  assert.deepEqual(nums(`+++ b/x\n@@ -1 +1 @@\n-a\n${no}\n+b\n${no}\n`), ["del", "add1"]);
});

test("a last context line of one space is a blank row", () => {
  assert.deepEqual(nums("+++ b/x\n@@ -1,2 +1,2 @@\n-a\n+b\n "), ["del", "add1", "ctx2"]);
});

test("delete event", () => {
  const t = "deleted C:/x/gone.py";
  assert.ok(isDelete(t));
  assert.equal(patchPath(t), "C:/x/gone.py");
  assert.deepEqual(patchStat(t), [0, 0]);
});

test("fold after the last hunk, only with a total", () => {
  assert.deepEqual(nums(difflib, 20), ["fold2", "ctx3", "ctx4", "del", "add5", "add6", "ctx7", "fold13"]);
  assert.deepEqual(nums(difflib, 7), ["fold2", "ctx3", "ctx4", "del", "add5", "add6", "ctx7"]);
});

test("no hunk: lines minus the headers, unnumbered", () => {
  assert.deepEqual(parsePatch("--- before\n+++ C:/x/a\n+cut"), [{ kind: "ctx", n: "", text: "+cut" }]);
});

test("adds and dels equal the old diffStat (counted by hand)", () => {
  assert.deepEqual(patchStat(git), [3, 2]);
  assert.deepEqual(patchStat(difflib), [2, 1]);
  assert.deepEqual(patchStat("--- a/x\n+++ b/x\n@@ -5,2 +4,0 @@\n-a\n-b"), [0, 2]);
});

test("config.clip's marker after a patch is one unnumbered row with its whole line", () => {
  const m = "[TRUNCATED: showing 10 of 99 chars]";
  const rows = parsePatch(difflib + "\n" + m);
  assert.deepEqual(rows.at(-1), { kind: "ctx", n: "", text: m });
  assert.deepEqual(nums(difflib + "\n" + m).slice(0, -1), nums(difflib));
});
