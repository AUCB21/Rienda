// The rules that turn one turn's run items (saved or live) into what Chat draws, and the turn's facts. React-free so node --test runs it.
import type { Item, Pair } from "./api.ts";
import { isDelete, patchPath, patchStat } from "./patch.ts";

// a tool call with a step or an output is a real call; a bare one is a system notice ("compacting context…")
const isStep = (it: Item) => it.type === "tool" && (it.step != null || it.out != null);
const waiting = (it: Item) => it.type === "confirm" && !it.chosen;
// "read_file {...}" -> ["read_file", "{...}"], args on one line
export const split = (text: string): [string, string] => {
  const i = text.indexOf(" ");
  return i < 0 ? [text, ""] : [text.slice(0, i), text.slice(i + 1).replace(/\s*\n\s*/g, " ")];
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
  ["spawn_subagent", ["started", "starting", "a subagent", "N subagents"]],
  ["kill_subagent", ["stopped", "stopping", "a subagent", "N subagents"]],
  ["ask_question", ["asked", "asking", "a question", "N questions"]],
] as [string, string[]][]) for (const n of names.split(" ")) SAY[n] = row;
const OTHER = ["used", "using", "another tool", "N other tools"];  // MCP and anything unregistered
const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);
const say = (row: string[], n: number) => `${row[0]} ${n === 1 ? row[2] : row[3].replace("N", String(n))}`;
// the fold's head: the calls in the past tense, "Read 2 files, ran a command"
export function summary(tools: Item[]) {
  const rows = new Map<string[], number>();
  for (const t of tools) { const r = SAY[split(t.text)[0]] ?? OTHER; rows.set(r, (rows.get(r) ?? 0) + 1); }
  return cap([...rows].map(([r, n]) => say(r, n)).join(", "));
}

// a string field of a call's JSON. The page keeps ~200 chars of a call, so the last field may have no closing quote: it reads up to the cut, with "…"
const field = (args: string, key: string): string | undefined => {
  const m = new RegExp(`"${key}"\\s*:\\s*"((?:[^"\\\\]|\\\\.)*)("?)`).exec(args);
  if (!m) return undefined;
  try { return JSON.parse(`"${m[2] ? m[1] : m[1].replace(/\\u[0-9a-f]{0,3}$/i, "")}"`) + (m[2] ? "" : "…"); } catch { return undefined; }
};

// one call's row: a verb (the running call's in the present), its object (mono = data: path, command, url), a muted range
export type Label = { verb: string; obj: string; mono: boolean; range?: string };
export function label(it: Item, live = false): Label {
  const [name, args] = split(it.text), row = SAY[name] ?? OTHER, V = row[live ? 1 : 0];
  const q = (verb: string, obj: string, mono = false, range?: string): Label => ({ verb: cap(verb), obj, mono, range });
  if (it.type === "diff") return q(isDelete(it.text) ? "deleted" : "edited", patchPath(it.text), true);  // a change no call in this turn made
  let a: Record<string, unknown> = {};
  try { a = JSON.parse(args || "{}"); } catch { /* the page keeps ~200 chars of a call, so a long write's JSON is cut: its string fields still read by field() */ }
  try {  // anything else unexpected falls back to the raw signature
    const g = (k: string): string => {
      const v = typeof a[k] === "string" ? a[k] : field(args, k);
      if (typeof v !== "string") throw new Error(k);
      return v;
    };
    switch (name) {
      case "web_search": return q(V, `"${g("query")}"`);
      case "search": return q(V + " the project for", `"${g("pattern")}"`);
      case "find_files": return q(V + " the project for", g("glob"), true);
      case "recall": return q(V + " memory for", `"${g("query")}"`);
      case "fetch_page": case "browser_navigate": return q(V, g("url").replace(/^[a-z]+:\/\/(www\.)?/i, ""), true);
      case "read_page": return q(V, "the page");
      case "read_file": return q(V, g("path"), true, a.start ? `#L${a.start}` : a.lines ? `#L${a.lines}` : undefined);
      case "outline": return q(V, g("path"), true, "outline");
      case "list_dir": case "write_file": case "edit_file": case "delete_file": return q(V, g("path"), true);
      case "run_command": return q(a.background ? (live ? "starting" : "started") : V, g("command"), true);
      case "command_output": return q(V + " output of", g("id"), true);
      case "stop_command": return q(V, g("id"), true);
      case "remember": return q(V, "a memory");
      case "ask_question": return q(V, `"${g("question")}"`);
      case "kill_subagent": return q(live ? "stopping" : "stopped", "subagent " + a.id);
      case "spawn_subagent": return q(live ? "starting subagent" : "started subagent", `"${g("task")}"`);
      default: if (name.startsWith("browser_")) return q(V + " the browser:", name.slice(8)); throw new Error(name);
    }
  } catch { return { verb: "", obj: `${name}(${args})`, mono: true }; }
}

// full command + optional cwd for a run_command call (shown inside the accordion both while running and after finishing)
export function commandArgs(it: Item): { command: string; cwd?: string } | null {
  if (it.type !== "tool") return null;
  const [name, args] = split(it.text);
  if (name !== "run_command") return null;
  let a: Record<string, unknown> = {};
  try { a = JSON.parse(args || "{}"); } catch { /* cut JSON fallback below */ }
  const g = (k: string) => typeof a[k] === "string" ? a[k] as string : field(args, k);
  const command = g("command");
  if (!command) return null;
  const cwd = g("cwd");
  return cwd ? { command, cwd } : { command };
}

const stat = (diffs: Item[]) => diffs.map(i => patchStat(i.text)).reduce(([a, d], [x, y]) => [a + x, d + y], [0, 0]);

// what Chat draws, in order; key is unique among its siblings
export type Block =
  | { kind: "think"; key: string; it: Item; nth: number; busy: boolean }  // nth: its place among the turn's thoughts
  | { kind: "call"; key: string; it: Item; diff?: Item; thought?: Item; allowed?: Item; live: boolean }  // a tool call (or a change no call made: it is the diff), its diff, the thought that led to it and the approval that let it run (see parts); live: the call running now
  | { kind: "fold"; key: string; head: string; adds: number; dels: number; blocks: Block[]; live?: boolean; current?: boolean; doing?: string }  // live: the running turn's newest one; current: the work goes on there, so its last group is open; doing: its head while nothing follows it ("Running a command")
  | { kind: "item"; key: string; it: Item };  // answer text, error, stop, injected message, note, approval

// plain blocks fold; a waiting approval stays out: it must be seen
const plain = (b: Block) => b.kind !== "item" || ["nar", "tool", "approval"].includes(b.it.type) || b.it.type === "confirm" && !waiting(b.it);

// one line for a run of plain blocks; nth: how many folds come before it, so its key holds while the run adds steps and once the turn is saved
const foldOf = (bs: Block[], nth: number): Extract<Block, { kind: "fold" }> => {
  const tools = bs.flatMap(b => b.kind === "call" && isStep(b.it) ? [b.it] : []), diffs = bs.flatMap(b => b.kind === "call" && b.diff ? [b.diff] : []);
  const n = bs.filter(b => b.kind === "think").length, [adds, dels] = stat(diffs);
  return { kind: "fold", key: "f" + nth, adds, dels, blocks: bs,
    head: summary(tools) || (diffs.length ? `${diffs.length} file change${diffs.length === 1 ? "" : "s"}` : `Thought ${n === 1 ? "once" : n + " times"}`) };
};

const doing = (bs: Block[]) => {
  const c = bs.find(b => b.kind === "call" && b.live), last = bs.at(-1);
  if (c?.kind === "call") { const r = SAY[split(c.it.text)[0]] ?? OTHER; return cap(`${r[1]} ${r[2].replace(/ once$/, "")}`); }
  return last?.kind === "think" && last.busy ? "Thinking" : "Working";
};

// items: a saved turn's (see turnItems) or the live run's; every run of plain blocks is one fold. running: the newest fold is live
export function blocks(items: Item[], running: boolean): Block[] {
  const thoughts = items.filter(i => i.type === "reasoning");
  const hidden = (i: number) => isStep(items[i]) && !!items[i + 1] && waiting(items[i + 1]);  // the waiting card shows this call already
  const drawn = (i: number) => i < items.length && isStep(items[i]) && !hidden(i);
  const diffOf = new Map<Item, Item>(items.filter(isStep).flatMap(t => { const d = items.find(x => x.type === "diff" && t.step != null && x.step === t.step); return d ? [[t, d]] : []; }));
  const merged = new Set(diffOf.values());
  const live = running ? items.find(t => isStep(t) && t.out == null) : undefined;  // calls are listed as the model writes them; the first without a result is the one running
  const units: Block[] = [];
  items.forEach((it, i) => {
    const key = String(i);
    if (it.type === "reasoning") { if (!drawn(i + 1)) units.push({ kind: "think", key, it, nth: thoughts.indexOf(it), busy: running && !!it.open }); }  // a thought before a call goes inside it
    else if (isStep(it)) { if (!hidden(i)) units.push({ kind: "call", key, it, diff: diffOf.get(it), thought: items[i - 1]?.type === "reasoning" ? items[i - 1] : undefined, live: it === live }); }
    else if (it.type === "diff") { if (!merged.has(it)) units.push({ kind: "call", key, it, diff: it, live: false }); }
    else units.push({ kind: "item", key, it });
  });
  const out: Block[] = [];
  let n = 0, fold: ReturnType<typeof foldOf> | undefined;
  for (let s = 0; s < units.length;) {
    let e = s;
    while (e < units.length && plain(units[e])) e++;  // units[s..e] is one run of plain blocks; anything else stands alone
    if (e === s) { out.push(units[s++]); continue; }
    out.push(fold = foldOf(units.slice(s, e), n++));
    s = e;
  }
  if (!running) return out;
  const last = out.at(-1);
  if (!last || last.kind === "item" && ["inject", "warn"].includes(last.it.type)) out.push(fold = foldOf([], n));  // nothing yet, or nothing since a message: the head alone
  const end = out.at(-1);
  if (fold) { fold.live = true; fold.current = end === fold || end?.kind === "item" && waiting(end.it); if (end === fold) fold.doing = doing(fold.blocks); }
  return out;
}

// what an open fold shows: the agent's words, and each run of work between them as a fold of its own. An allowed call carries its approval; a denied one keeps its row
export function parts(bs: Block[]): Block[] {
  const out: Block[] = [];
  let run: Block[] | undefined, n = 0;
  for (const b of bs) {
    if (b.kind === "item" && b.it.type === "nar" && !CHECKPOINT.test(b.it.text)) { run = undefined; out.push(b); continue; }
    if (run) out.pop(); else { run = []; n++; }
    const i = b.kind === "item" ? asked(run, b.it) : -1, c = run[i];
    if (b.kind === "item" && c?.kind === "call") run[i] = { ...c, allowed: b.it }; else run.push(b);
    out.push(foldOf(run, n - 1));
  }
  return out;
}
// an approval's text: what asks ("run_command in C:/…"), the command alone, and why a trusted project asks again
export const askParts = (text: string) => {
  const [head, ...rest] = text.split("\n"), why = rest.length > 1 && rest.at(-1)!.startsWith("trust is paused: ") ? cap(rest.pop()!) : "";
  return { head, body: rest.join("\n"), why };
};
// structured metadata for the CLI permission card header & command box
export function askMeta(text: string): { title: string; cwd: string; command: string; shell: boolean; why: string } {
  const { head, body, why } = askParts(text);
  const cmdM = /^(run_command|check)(?: in (.+))?$/.exec(head);
  if (cmdM) return { title: cmdM[1] === "check" ? "Check command" : "Bash command", cwd: cmdM[2] ?? "", command: body, shell: true, why };
  const fileM = /^(write_file|edit_file|delete_file|read_file) (.+)$/.exec(head);
  if (fileM) {
    const titles: Record<string, string> = { write_file: "Write file", edit_file: "Edit file", delete_file: "Delete file", read_file: "Read secret" };
    const ctxM = /^in (.+?), not writable yet$/.exec(body);
    return { title: titles[fileM[1]], cwd: ctxM ? ctxM[1] : "", command: fileM[2], shell: false, why: ctxM ? why : (why || body) };
  }
  return { title: head, cwd: "", command: body || head, shell: false, why };
}
// format backend approval options into clean CLI keyboard rows (label + secondary hint)
export function askOptions(options: Record<string, string>, shell: boolean): { id: string; label: string; hint: string; raw: string }[] {
  const stripScope = (l: string) => l.replace(/^Always allow /, "Yes, don't ask again for ").replace(/ in [A-Za-z]:\/\S*$/, "").replace(/ in every project$/, "");
  return Object.entries(options).map(([id, raw]) => {
    if (id === "once") return { id, raw, label: "Yes", hint: shell ? "Run this command once" : "Allow once" };
    if (id === "always") return { id, raw, label: raw.startsWith("Always allow writing") ? "Yes, allow writing in this project" : stripScope(raw), hint: "This project" };
    if (id === "everywhere") return { id, raw, label: stripScope(raw), hint: "All projects" };
    if (id === "trust") return { id, raw, label: "Yes, trust all commands in this project", hint: "Trust project" };
    if (id === "auto") return { id, raw, label: "Yes, allow all in this chat", hint: "Auto for this chat" };
    if (id === "deny") return { id, raw, label: "No, and tell the agent what to do differently", hint: "Deny & steer" };
    return { id, raw, label: raw, hint: "" };
  });
}
// split a composer draft into plain text and recognized workspace file spans (O(draft length), even with thousands of files)
export function draftFileSpans(draft: string, fileSet: ReadonlySet<string>): { text: string; file?: boolean }[] {
  if (!draft || !fileSet.size) return draft ? [{ text: draft }] : [];
  const out: { text: string; file?: boolean }[] = [];
  const push = (text: string, file?: boolean) => {
    if (!text) return;
    const prev = out.at(-1);
    if (!file && prev && !prev.file) prev.text += text;
    else out.push(file ? { text, file: true } : { text });
  };
  let any = false;
  for (const m of draft.matchAll(/(\s+)|(\S+)/g)) {
    if (m[1]) { push(m[1]); continue; }
    const tok = m[2];
    const lead = /^[(\[{"'`@]+/.exec(tok)?.[0] ?? "";
    const rest = tok.slice(lead.length);
    const trail = /[)\]}"',;:!?]+$/.exec(rest)?.[0] ?? "";
    const core = trail ? rest.slice(0, -trail.length) : rest;
    if (core && fileSet.has(core)) {
      any = true;
      const atLead = lead.endsWith("@");
      push(atLead ? lead.slice(0, -1) : lead);
      push((atLead ? "@" : "") + core, true);
      push(trail);
    } else if (fileSet.has(tok)) {
      any = true;
      push(tok, true);
    } else {
      push(tok);
    }
  }
  return any ? out : [{ text: draft }];
}
// the call an allowed approval was for: the nearest one before it whose tool and object the approval's text names
const asked = (run: Block[], it: Item) => {
  if (it.question || !(it.type === "approval" ? it.choice !== "deny" : it.type === "confirm" && it.chosen !== it.options?.deny)) return -1;
  const flat = (s: string) => s.replace(/[\\/]+/g, "/").replace(/\s+/g, " ");  // a path in JSON has its backslashes doubled
  return run.map(b => b.kind === "call" && !b.allowed && it.text.startsWith(split(b.it.text)[0]) && flat(it.text).includes(flat(label(b.it).obj.replace(/…$/, "")))).lastIndexOf(true);
};

// a saved turn's items. The backend saves narration (text before a tool call) as "content", which a live run calls "nar"
export const turnItems = (p: Pair): Item[] =>
  p.trace.map(it => it.type === "content" ? { ...it, type: "nar" } : it);

// the sites a turn read: its successful fetch_page / browser_navigate calls, one link per hostname
const readUrl = (t: Item) => t.type === "tool" && !/^(ERROR|skipped)|### Error/.test(t.out ?? "") ? /^(?:fetch_page|browser_navigate) .*?"url":\s*"(https?:[^"]+)"/s.exec(t.text)?.[1] : undefined;
export const hostsOf = (items: Item[]) => {  // hostname -> the first page read there
  const hosts = new Map<string, string>();
  for (const t of items) {
    const u = readUrl(t);
    if (u) {
      const h = new URL(u).hostname.replace(/^www\./, "");
      if (!hosts.has(h)) hosts.set(h, u);
    }
  }
  return hosts;
};

// path -> its changes over the items
export const touched = (items: Item[]) => {
  const files = new Map<string, { adds: number; dels: number; gone: boolean }>();
  for (const it of items) if (it.type === "diff") {
    const p = patchPath(it.text), [a, d] = patchStat(it.text), f = files.get(p);
    files.set(p, { adds: (f?.adds ?? 0) + a, dels: (f?.dels ?? 0) + d, gone: isDelete(it.text) });
  }
  return files;
};

// every file the agent read, outlined, wrote, edited or deleted in one chat (most recent activity last in the map, reversed by chatFiles)
export type ChatFile = { path: string; adds: number; dels: number; gone: boolean; edited: boolean; diffs: string[] };

const okCall = (t: Item) => !t.error && t.out != null && !/^(?:ERROR\b|skipped\b|The user denied this call\.)|### Error/.test(t.out);

function argStr(args: string, key: string): string | undefined {
  try {
    const v = JSON.parse(args || "{}")[key];
    if (typeof v === "string") return v;
  } catch { /* saved calls are cut at ~200 chars */ }
  const m = new RegExp(`"${key}"\\s*:\\s*("(?:[^"\\\\]|\\\\.)*")`).exec(args);
  if (m) try { return JSON.parse(m[1]); } catch { /* malformed */ }
  return undefined;
}

export function resolvePath(workspace: string, raw: string): string {
  const ws = workspace.replace(/\\/g, "/").replace(/\/+$/, "");
  const r = raw.trim().replace(/\\/g, "/");
  if (!r) return "";
  const full = /^[A-Za-z]:(?:\/|$)/.test(r) || r.startsWith("/") ? r : (ws ? ws + "/" + r : r);
  const lead = full.startsWith("/") ? "/" : "";
  const out: string[] = [];
  for (const seg of full.split("/")) {
    if (!seg || seg === ".") continue;
    if (seg === "..") { if (out.length > (/^[A-Za-z]:$/.test(out[0]) ? 1 : 0)) out.pop(); }
    else out.push(seg);
  }
  return lead + out.join("/");
}

export function scanChatFiles(items: Item[], workspace: string, seed?: ReadonlyMap<string, ChatFile>): Map<string, ChatFile> {
  const ws = workspace.replace(/\\/g, "/").replace(/\/+$/, ""), wsLow = ws.toLowerCase();
  const files = new Map<string, ChatFile>(seed);
  const keep = (raw: string) => { const p = resolvePath(ws, raw); return p && p.toLowerCase() !== wsLow ? p : ""; };
  for (const it of items) {
    if (it.type === "diff") {
      const p = keep(patchPath(it.text));
      if (!p) continue;
      const k = p.toLowerCase(), prev = files.get(k), gone = isDelete(it.text), [a, d] = gone ? [0, 0] : patchStat(it.text);
      files.delete(k);
      files.set(k, { path: p, adds: (prev?.adds ?? 0) + a, dels: (prev?.dels ?? 0) + d, gone, edited: true, diffs: gone ? [] : [...(prev?.diffs ?? []), it.text] });
    } else if (it.type === "tool" && okCall(it)) {
      const [name, args] = split(it.text);
      if (name === "read_file" || name === "Read") {
        const p = keep(argStr(args, "path") ?? argStr(args, "file_path") ?? "");
        if (!p) continue;
        const k = p.toLowerCase(), prev = files.get(k);
        files.delete(k);
        files.set(k, prev ?? { path: p, adds: 0, dels: 0, gone: false, edited: false, diffs: [] });
      } else if (name === "outline") {
        const raw = argStr(args, "path") ?? "";
        if (!/\.(?:py|tsx?|jsx?)$/i.test(raw) || !/^(?:\s*\d+:|no symbols$)/.test(it.out!)) continue;
        const p = keep(raw);
        if (!p) continue;
        const k = p.toLowerCase(), prev = files.get(k);
        files.delete(k);
        files.set(k, prev ?? { path: p, adds: 0, dels: 0, gone: false, edited: false, diffs: [] });
      } else if (name === "Write" || name === "Edit" || name === "MultiEdit") {
        const p = keep(argStr(args, "file_path") ?? argStr(args, "path") ?? "");
        if (!p) continue;
        const k = p.toLowerCase(), prev = files.get(k);
        files.delete(k);
        files.set(k, prev ? { ...prev, path: p, gone: false, edited: true } : { path: p, adds: 0, dels: 0, gone: false, edited: true, diffs: [] });
      }
    }
  }
  return files;
}

export const chatFiles = (items: Item[], workspace: string): ChatFile[] => [...scanChatFiles(items, workspace).values()].reverse();

// A forced answer (cap, failure score, Answer now) ends with "Verified:" and "Not verified:" lists (backend/referee.py asks for them: Referee.force).
// The card shows them in two columns: the answer text before and after them stays prose, and no heading means no card.
type Ending = { head: string; verified: string[]; notVerified: string[]; tail: string };

const HEAD = /^[\s#>*_]*(not verified|verified)[\s*_]*:[\s*_]*(.*)$/i;
const ITEM = /^\s*(?:[-*•]|\d+[.)])\s+(.*\S)\s*$/;

export function parseEnding(text: string): Ending | null {
  const lines = text.split("\n"), at = lines.findIndex(l => HEAD.test(l));
  if (at < 0) return null;
  const out: Record<string, string[]> = { verified: [], "not verified": [] };
  const tail: string[] = [];  // prose after the lists
  let cur: string[] | null = null, started = false;  // started: the current section already has an item (a plain line then ends it)
  for (const l of lines.slice(at)) {
    const h = HEAD.exec(l);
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
const forcedReason = (items: { text?: string }[]) =>
  items.map(i => /cap of \d+ tool calls reached|too many tool calls failed|answer requested/.exec(i.text ?? "")?.[0]).find(Boolean);

// a write's checkpoint line (a "nar" item): one Undo per project
const CHECKPOINT = /^checkpoint (refs\/agent\/\S+) in (.+?) \(undo:/;
export const checkpoints = (items: Item[]) => items.flatMap(it => { const m = CHECKPOINT.exec(it.text); return m ? [{ ref: m[1], project: m[2] }] : []; });

// a saved turn: what Chat draws and its facts. With a verdict, the forced-answer warning is the card's footer, so the trace drops it
export function turn(p: Pair) {
  const all = turnItems(p), why = forcedReason(all), end = why ? parseEnding(p.answer) : null;
  return {
    blocks: blocks(end ? all.filter(it => !(it.type === "warn" && forcedReason([it]))) : all, false),
    checkpoints: checkpoints(all), sources: hostsOf(all),
    verdict: end && { why: why!, end },
  };
}
