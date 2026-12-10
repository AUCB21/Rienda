// The rules that turn one turn's run items (saved or live) into what Chat draws, and the turn's facts. React-free so node --test runs it.
import type { Item, Pair } from "./api.ts";
import { isDelete, patchPath, patchStat } from "./patch.ts";

// a tool call with a step or an output is a real call; a bare one is a system notice ("compacting context…")
const isStep = (it: Item) => it.type === "tool" && (it.step != null || it.out != null);
const waiting = (it: Item) => it.type === "confirm" && !it.chosen;
// "read_file {...}" -> ["read_file", "{...}"], args on one line
export const split = (text: string): [string, string] => {
  const i = text.indexOf(" ");
  if (i < 0) return [text, ""];
  const rest = text.slice(i + 1);
  return [text.slice(0, i), rest.includes("\n") ? rest.replace(/\s*\n\s*/g, " ") : rest];
};

// the one-line summary of tool calls, like "Read 2 files, ran a command": each tool says [past verb, present verb, one, many (N = the count)]; phrases keep the order of the first call
const SAY: Record<string, string[]> = {};
for (const [names, row] of [
  ["read_file outline", ["read", "reading", "a file", "N files"]],
  ["list_dir", ["listed", "listing", "a folder", "N folders"]],
  ["find_files search", ["searched", "searching", "the project once", "the project N times"]],
  ["web_search", ["searched", "searching", "the web once", "the web N times"]],
  ["fetch_page read_page browser_navigate", ["read", "reading", "a page", "N pages"]],
  ["browser_snapshot browser_click browser_type browser_evaluate browser_console_messages", ["used", "using", "the browser once", "the browser N times"]],
  ["run_command", ["ran", "running", "a command", "N commands"]],
  ["command_output", ["checked", "checking", "a command's output", "command output N times"]],
  ["stop_command", ["stopped", "stopping", "a command", "N commands"]],
  ["write_file", ["wrote", "writing", "a file", "N files"]],
  ["edit_file", ["edited", "editing", "a file", "N files"]],
  ["delete_file", ["deleted", "deleting", "a file", "N files"]],
  ["recall", ["searched", "searching", "memory", "memory N times"]],
  ["remember", ["saved", "saving", "a memory", "N memories"]],
] as [string, string[]][]) for (const n of names.split(" ")) SAY[n] = row;
const OTHER = ["used", "using", "another tool", "N other tools"];  // MCP and anything unregistered
const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);
const say = (row: string[], n: number) => `${row[0]} ${n === 1 ? row[2] : row[3].replace("N", String(n))}`;
// the fold's head: the calls in the past tense, "Read 2 files, ran a command"
export function summary(tools: Item[]) {
  const rows = new Map<string[], number>();
  for (let i = 0; i < tools.length; i++) {
    const t = tools[i].text, sp = t.indexOf(" "), name = sp < 0 ? t : t.slice(0, sp);
    const r = SAY[name] ?? OTHER;
    rows.set(r, (rows.get(r) ?? 0) + 1);
  }
  let out = "";
  for (const [r, n] of rows) out = out ? out + ", " + say(r, n) : say(r, n);
  return cap(out);
}

const KEY_RE: Record<string, RegExp> = {};
for (const k of ["query", "pattern", "glob", "url", "path", "command", "id", "task"]) {
  KEY_RE[k] = new RegExp(`"${k}"\\s*:\\s*("(?:[^"\\\\]|\\\\.)*")`);
}
const URL_PROTO = /^[a-z]+:\/\/(www\.)?/i;
const EMPTY_ARGS: Record<string, unknown> = {};

// cached diff metadata per immutable diff Item (auto-collected via WeakMap, validated by text identity)
const diffCache = new WeakMap<Item, { text: string; path: string; stat: [number, number]; del: boolean }>();
const diffMeta = (it: Item) => {
  const hit = diffCache.get(it);
  if (hit && hit.text === it.text) return hit;
  const del = isDelete(it.text);
  const entry = { text: it.text, del, path: patchPath(it.text), stat: del ? [0, 0] as [number, number] : patchStat(it.text) };
  diffCache.set(it, entry);
  return entry;
};

// one call's row: a verb (the running call's in the present), its object (mono = data: path, command, url), a muted range
export type Label = { verb: string; obj: string; mono: boolean; range?: string };
export function label(it: Item, live = false): Label {
  if (it.type === "diff") { const d = diffMeta(it); return { verb: d.del ? "Deleted" : "Edited", obj: d.path, mono: true, range: undefined }; }  // a change no call in this turn made
  const [name, args] = split(it.text), row = SAY[name] ?? OTHER, V = row[live ? 1 : 0];
  const q = (verb: string, obj: string, mono = false, range?: string): Label => ({ verb: cap(verb), obj, mono, range });
  if (name === "read_page") return q(V, "the page");
  if (name === "remember") return q(V, "a memory");
  const raw = (): Label => ({ verb: "", obj: `${name}(${args})`, mono: true });
  // bail out before JSON.parse for unknown/MCP or generic browser_* tools
  if (!(name in SAY) && name !== "delegate") return name.startsWith("browser_") ? q(V + " the browser:", name.slice(8)) : raw();
  let a: Record<string, unknown> = EMPTY_ARGS;
  let parsed = false;
  if (args) {
    // skip guaranteed SyntaxError on truncated ~200-char saved calls that don't end with '}'
    let end = args.length - 1;
    while (end >= 0 && args.charCodeAt(end) <= 32) end--;
    if (end >= 0 && args.charCodeAt(end) === 125) {
      try { a = JSON.parse(args); parsed = true; } catch { /* cut/invalid JSON: string fields still read by pattern below */ }
    }
  }
  const g = (k: string): string | null => {
    const cur = a[k];
    if (typeof cur === "string") return cur;
    if (parsed) return null;
    const m = KEY_RE[k].exec(args);
    if (!m) return null;
    try { const v = JSON.parse(m[1]); return typeof v === "string" ? v : null; } catch { return null; }
  };
  let v: string | null;
  switch (name) {
    case "web_search": return (v = g("query")) != null ? q(V, `"${v}"`) : raw();
    case "search": return (v = g("pattern")) != null ? q(V + " the project for", `"${v}"`) : raw();
    case "find_files": return (v = g("glob")) != null ? q(V + " the project for", v, true) : raw();
    case "recall": return (v = g("query")) != null ? q(V + " memory for", `"${v}"`) : raw();
    case "fetch_page": case "browser_navigate": return (v = g("url")) != null ? q(V, v.replace(URL_PROTO, ""), true) : raw();
    case "read_file": return (v = g("path")) != null ? q(V, v, true, a.start ? `#L${a.start}` : a.lines ? `#L${a.lines}` : undefined) : raw();
    case "outline": return (v = g("path")) != null ? q(V, v, true, "outline") : raw();
    case "list_dir": case "write_file": case "edit_file": case "delete_file": return (v = g("path")) != null ? q(V, v, true) : raw();
    case "run_command": return (v = g("command")) != null ? q(a.background ? (live ? "starting" : "started") : V, v, true) : raw();
    case "command_output": return (v = g("id")) != null ? q(V + " output of", v, true) : raw();
    case "stop_command": return (v = g("id")) != null ? q(V, v, true) : raw();
    case "delegate": return (v = g("task")) != null ? q(live ? "delegating" : "delegated", `"${v}"`) : raw();
    default: return name.startsWith("browser_") ? q(V + " the browser:", name.slice(8)) : raw();
  }
}

const changes = (n: number) => `${n} file change${n === 1 ? "" : "s"}`;

// what Chat draws, in order; key is unique among its siblings
export type Block =
  | { kind: "think"; key: string; it: Item; nth: number; busy: boolean }  // nth: its place among the turn's thoughts
  | { kind: "call"; key: string; it: Item; diff?: Item; thought?: Item; live: boolean }  // a tool call (or a change no call made: it is the diff), its diff and the thought that led to it; live: the call running now
  | { kind: "fold"; key: string; head: string; adds: number; dels: number; blocks: Block[] }
  | { kind: "item"; key: string; it: Item };  // answer text, error, stop, injected message, note, approval

// plain blocks fold; a waiting approval stays out: it must be seen
const plain = (b: Block) => {
  if (b.kind !== "item") return true;
  const t = b.it.type;
  return t === "nar" || t === "tool" || t === "approval" || (t === "confirm" && !waiting(b.it));
};

// items: a saved turn's (see turnItems) or the live run's; running: the live run, whose newest two plain blocks stay out of the fold
export function blocks(items: Item[], running: boolean): Block[] {
  const len = items.length;
  const diffByStep = new Map<number, Item>();
  const toolSteps = new Set<number>();
  let live: Item | undefined;
  for (let i = 0; i < len; i++) {
    const it = items[i];
    if (it.type === "diff") {
      if (it.step != null && !diffByStep.has(it.step)) diffByStep.set(it.step, it);
    } else if (isStep(it)) {
      if (it.step != null) toolSteps.add(it.step);
      if (running && !live && it.out == null) live = it;  // calls are listed as the model writes them; the first without a result is the one running
    }
  }
  const merged = new Set<Item>();
  for (const [step, d] of diffByStep) if (toolSteps.has(step)) merged.add(d);
  const hidden = (i: number) => isStep(items[i]) && i + 1 < len && waiting(items[i + 1]);  // the waiting card shows this call already
  const drawn = (i: number) => i < len && isStep(items[i]) && !hidden(i);
  const units: Block[] = [];
  let thoughtIdx = 0;
  for (let i = 0; i < len; i++) {
    const it = items[i], key = String(i);
    if (it.type === "reasoning") {
      const nth = thoughtIdx++;
      if (!drawn(i + 1)) units.push({ kind: "think", key, it, nth, busy: running && !!it.open });  // a thought before a call goes inside it
    } else if (isStep(it)) {
      const d = it.step != null ? diffByStep.get(it.step) : undefined;
      if (!hidden(i)) units.push({ kind: "call", key, it, diff: d, thought: i > 0 && items[i - 1].type === "reasoning" ? items[i - 1] : undefined, live: it === live });
    } else if (it.type === "diff") {
      if (!merged.has(it)) units.push({ kind: "call", key, it, diff: it, live: false });
    } else {
      units.push({ kind: "item", key, it });
    }
  }
  const out: Block[] = [];
  for (let s = 0; s < units.length;) {
    let e = s;
    while (e < units.length && plain(units[e])) e++;  // units[s..e] is one run of plain blocks; anything else stands alone
    if (e === s) { out.push(units[s++]); continue; }
    const k = running && e === units.length ? e - s - 2 : e - s;
    if (k < 1) {
      for (let i = s; i < e; i++) out.push(units[i]);
    } else {
      const fold = units.slice(s, s + k);
      const tools: Item[] = [];
      let adds = 0, dels = 0, diffCount = 0, thinks = 0;
      for (let i = 0; i < fold.length; i++) {
        const b = fold[i];
        if (b.kind === "call") {
          if (isStep(b.it)) tools.push(b.it);
          if (b.diff) {
            diffCount++;
            const [a, d] = diffMeta(b.diff).stat;
            adds += a; dels += d;
          }
        } else if (b.kind === "think") {
          thinks++;
        }
      }
      out.push({ kind: "fold", key: "f" + fold[0].key, adds, dels, blocks: fold,
        head: (tools.length ? summary(tools) : "") || (diffCount ? changes(diffCount) : `Thought ${thinks === 1 ? "once" : thinks + " times"}`) });
      for (let i = s + k; i < e; i++) out.push(units[i]);
    }
    s = e;
  }
  return out;
}

// a saved turn's items. Old entries have a "reasoning" string instead of a trace; the backend saves narration (text before a tool call) as "content", which a live run calls "nar"
export const turnItems = (p: Pair): Item[] => {
  const src = p.trace ?? (p.reasoning ? [{ type: "reasoning", text: p.reasoning }] : []);
  let needsMap = false;
  for (let i = 0; i < src.length; i++) if (src[i].type === "content") { needsMap = true; break; }
  return needsMap ? src.map(it => it.type === "content" ? { ...it, type: "nar" } : it) : src;
};

// the sites a turn read: its successful fetch_page / browser_navigate calls, one link per hostname
const URL_ARG = /"url":\s*"(https?:[^"]+)"/;
const isErrOut = (o: string) => o.startsWith("ERROR") || o.startsWith("skipped") || o.includes("### Error");
const hostOfUrl = (u: string): string => {
  const s = u.indexOf("://");
  if (s > 0) {
    let i = s + 3, e = u.length, colon = -1;
    for (let k = i; k < e; k++) {
      const c = u.charCodeAt(k);
      if (c === 47 || c === 63 || c === 35) { e = k; break; }  // / ? # end authority
      if (c === 64 || c === 91 || c === 92 || c === 37 || c > 127) return new URL(u).hostname.replace(/^www\./, "");  // @ [ \ % non-ASCII: delegate to URL parser
      if (c === 58 && colon < 0) colon = k;  // ':' may be port or user:pass — keep scanning authority for '@' or '\'
    }
    const h = u.slice(i, colon >= 0 ? colon : e).toLowerCase();
    return h.startsWith("www.") ? h.slice(4) : h;
  }
  return new URL(u).hostname.replace(/^www\./, "");
};
export const hostsOf = (items: Item[]) => {  // hostname -> the first page read there
  const hosts = new Map<string, string>();
  for (let i = 0; i < items.length; i++) {
    const t = items[i];
    if (t.type !== "tool") continue;
    if (!t.text.startsWith("fetch_page ") && !t.text.startsWith("browser_navigate ")) continue;
    if (t.out && isErrOut(t.out)) continue;
    const u = URL_ARG.exec(t.text)?.[1];
    if (u) {
      const h = hostOfUrl(u);
      if (!hosts.has(h)) hosts.set(h, u);
    }
  }
  return hosts;
};

// path -> its changes over the items
export const touched = (items: Item[]) => {
  const files = new Map<string, { adds: number; dels: number; gone: boolean }>();
  for (let i = 0; i < items.length; i++) {
    const it = items[i];
    if (it.type !== "diff") continue;
    const { path: p, stat: [a, d], del: gone } = diffMeta(it), f = files.get(p);
    files.set(p, { adds: (f?.adds ?? 0) + a, dels: (f?.dels ?? 0) + d, gone });
  }
  return files;
};

// A forced answer (cap, failure score, Answer now) ends with "Verified:" and "Not verified:" lists (backend/referee.py asks for them: Referee.force).
// The card shows them in two columns: the answer text before and after them stays prose, and no heading means no card.
export type Ending = { head: string; verified: string[]; notVerified: string[]; tail: string };

const HEAD = /^[\s#>*_]*(not verified|verified)[\s*_]*:[\s*_]*(.*)$/i;
const ITEM = /^\s*(?:[-*•]|\d+[.)])\s+(.*\S)\s*$/;

export function parseEnding(text: string): Ending | null {
  const lines = text.split("\n"), at = lines.findIndex(l => HEAD.test(l));
  if (at < 0) return null;
  const out: Record<string, string[]> = { verified: [], "not verified": [] };
  const tail: string[] = [];  // prose after the lists
  let cur: string[] | null = null, started = false;  // started: the current section already has an item (a plain line then ends it)
  for (let i = at; i < lines.length; i++) {
    const l = lines[i], h = HEAD.exec(l);
    if (h) { cur = out[h[1].toLowerCase()]; started = false; if (h[2].trim()) (cur.push(h[2].trim()), started = true); continue; }
    if (!cur) { tail.push(l); continue; }
    if (!l.trim()) continue;
    const m = ITEM.exec(l);
    if (m) (cur.push(m[1]), started = true);
    else if (started) (cur = null, tail.push(l));  // prose after the lists
    else (cur.push(l.trim()), started = true);  // "Verified:" then one plain line
  }
  const head = lines.slice(0, at).join("\n").trim();
  return out.verified.length + out["not verified"].length ? { head, verified: out.verified, notVerified: out["not verified"], tail: tail.join("\n").trim() } : null;
}

// the forced reason, from the turn's items ("answered after cap of 128 tool calls reached: ..." or the note before it)
const FORCED_RE = /cap of \d+ tool calls reached|too many tool calls failed|answer requested/;
export const forcedReason = (items: { text?: string }[]) => {
  for (let i = 0; i < items.length; i++) {
    const t = items[i].text;
    if (!t) continue;
    const m = FORCED_RE.exec(t);
    if (m) return m[0];
  }
  return undefined;
};

// a write's checkpoint line (a "nar" item): one Undo per project
const CHECKPOINT = /^checkpoint (refs\/agent\/\S+) in (.+?) \(undo:/;
export const checkpoints = (items: Item[]) => {
  const out: { ref: string; project: string }[] = [];
  for (let i = 0; i < items.length; i++) {
    const m = CHECKPOINT.exec(items[i].text);
    if (m) out.push({ ref: m[1], project: m[2] });
  }
  return out;
};

// a saved turn: what Chat draws and its facts. With a verdict, the forced-answer warning is the card's footer, so the trace drops it
export function turn(p: Pair) {
  const all = turnItems(p), why = forcedReason(all), end = why ? parseEnding(p.answer) : null;
  return {
    blocks: blocks(end ? all.filter(it => !(it.type === "warn" && FORCED_RE.test(it.text))) : all, false),
    checkpoints: checkpoints(all), sources: hostsOf(all),
    verdict: end && { why: why!, end },
  };
}
