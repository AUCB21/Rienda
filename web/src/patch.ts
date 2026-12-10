// The one parser of unified patch text: a chat write event (difflib, "+++ <path>"), a delete event ("deleted <path>") and a git patch (file headers, 3 context lines).
export type Row = { kind: "add" | "del" | "ctx"; n: number | ""; text: string } | { kind: "fold"; count: number };  // n: the new-side line number, none on a removed line; text has no +/-/space marker, except on the unnumbered plain rows, which keep their whole line

const HUNK = /^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@/;

export const isDelete = (text: string) => text.startsWith("deleted ");
export const patchPath = (text: string) => {
  if (isDelete(text)) return text.slice(8);
  let s = -1;
  if (text.startsWith("+++ ")) s = 4;
  else {
    const i = text.indexOf("\n+++ ");
    if (i >= 0) s = i + 5;
  }
  if (s < 0) return "";
  const nl = text.indexOf("\n", s);
  return nl < 0 ? text.slice(s) : text.slice(s, nl);
};

// folds: each stretch the hunks leave out becomes one fold row; total (the file's line count) adds the fold after the last hunk.
// A text with no hunk (clipped, or not a diff) is its lines minus the ---/+++ headers, as unnumbered context rows
export function parsePatch(text: string, total?: number): Row[] {
  const ls = text.split("\n");
  const out: Row[] = [];
  let n = 0, shown = 0, started = false;  // n: the new-side line the next row is; shown: lines up to this one are drawn or folded
  const fold = (to: number) => { if (to > shown) out.push({ kind: "fold", count: to - shown }); shown = to; };
  for (let i = 0; i < ls.length; i++) {
    const l = ls[i], c = l.charCodeAt(0);
    if (c === 64) {  // '@'
      const h = HUNK.exec(l);
      if (h) { shown = Math.max(shown, n - 1); started = true; n = +h[1] - (h[2] === "0" ? 0 : 1); fold(n); n++; continue; }  // "+N,0": the hunk sits after line N
    }
    if (!started || c === 92 || l.length === 0) continue;  // file headers; "\ No newline at end of file"; the text's closing newline
    if (c === 45) out.push({ kind: "del", n: "", text: l.slice(1) });  // '-'
    else if (c === 43) out.push({ kind: "add", n: n++, text: l.slice(1) });  // '+'
    else if (c === 32 || c === 64) out.push({ kind: "ctx", n: n++, text: l.slice(1) });  // ' ' or non-hunk '@'
    else out.push({ kind: "ctx", n: "", text: l });  // config.clip's "[TRUNCATED: ...]" marker: not a source line
  }
  if (!started) {
    for (let i = 0; i < ls.length; i++) {
      const l = ls[i];
      if (!l.startsWith("+++ ") && !l.startsWith("--- ")) out.push({ kind: "ctx", n: "", text: l });
    }
    return out;
  }
  shown = Math.max(shown, n - 1);
  if (total != null) fold(total);
  return out;
}

// counts added/deleted lines directly in one zero-allocation pass (equivalent to parsePatch add/del counts)
export const patchStat = (text: string): [number, number] => {
  const len = text.length;
  let pos = 0;
  // locate the first valid @@ hunk header; without one, parsePatch produces only ctx rows -> [0, 0]
  while (pos < len) {
    if (text.charCodeAt(pos) === 64 && text.charCodeAt(pos + 1) === 64 && text.charCodeAt(pos + 2) === 32) {
      const nl = text.indexOf("\n", pos);
      const line = nl < 0 ? text.slice(pos) : text.slice(pos, nl);
      if (HUNK.test(line)) { pos = nl < 0 ? len : nl + 1; break; }
      if (nl < 0) return [0, 0];
      pos = nl + 1;
    } else {
      const next = text.indexOf("\n@@ ", pos);
      if (next < 0) return [0, 0];
      pos = next + 1;
    }
  }
  let adds = 0, dels = 0;
  while (pos < len) {
    const c = text.charCodeAt(pos);
    if (c === 43) adds++;       // '+'
    else if (c === 45) dels++;  // '-'
    const nl = text.indexOf("\n", pos);
    if (nl < 0) break;
    pos = nl + 1;
  }
  return [adds, dels];
};
