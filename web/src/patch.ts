// The one parser of unified patch text: a chat write event (difflib, "+++ <path>"), a delete event ("deleted <path>") and a git patch (file headers, 3 context lines).
export type Row = { kind: "add" | "del" | "ctx"; n: number | ""; text: string } | { kind: "fold"; count: number };  // n: the new-side line number, none on a removed line; text has no +/-/space marker, except on the unnumbered plain rows, which keep their whole line

const HUNK = /^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@/;

export const isDelete = (text: string) => text.startsWith("deleted ");
export const patchPath = (text: string) => isDelete(text) ? text.slice(8) : (text.split("\n").find(l => l.startsWith("+++ ")) ?? "").slice(4);

// folds: each stretch the hunks leave out becomes one fold row; total (the file's line count) adds the fold after the last hunk.
// A text with no hunk (clipped, or not a diff) is its lines minus the ---/+++ headers, as unnumbered context rows
export function parsePatch(text: string, total?: number): Row[] {
  const ls = text.split("\n");
  if (!ls.some(l => HUNK.test(l))) return ls.filter(l => !/^(\+\+\+ |--- )/.test(l)).map(l => ({ kind: "ctx", n: "", text: l }));
  const out: Row[] = [];
  let n = 0, shown = 0, started = false;  // n: the new-side line the next row is; shown: lines up to this one are drawn or folded
  const fold = (to: number) => { if (to > shown) out.push({ kind: "fold", count: to - shown }); shown = to; };
  for (const l of ls) {
    const h = HUNK.exec(l);
    if (h) { shown = Math.max(shown, n - 1); started = true; n = +h[1] - (h[2] === "0" ? 0 : 1); fold(n); n++; continue; }  // "+N,0": the hunk sits after line N
    if (!started || l[0] === "\\" || l === "") continue;  // file headers; "\ No newline at end of file"; the text's closing newline
    if (!" +-@".includes(l[0])) out.push({ kind: "ctx", n: "", text: l });  // config.clip's "[TRUNCATED: ...]" marker: not a source line
    else if (l[0] === "-") out.push({ kind: "del", n: "", text: l.slice(1) });
    else out.push({ kind: l[0] === "+" ? "add" : "ctx", n: n++, text: l.slice(1) });
  }
  shown = Math.max(shown, n - 1);
  if (total != null) fold(total);
  return out;
}

export const patchStat = (text: string): [number, number] => {
  const rows = parsePatch(text);
  return [rows.filter(r => r.kind === "add").length, rows.filter(r => r.kind === "del").length];
};
