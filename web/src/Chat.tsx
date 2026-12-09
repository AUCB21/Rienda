import "./chat.css";
import { CSSProperties, Fragment, memo, ReactNode, useCallback, useEffect, useId, useLayoutEffect, useMemo, useRef, useState } from "react";
import { ArrowDown, Bolt, Check, Chevron, Cloud, CopyBtn, Enter, File, Folder, More, Paperclip, Pencil, Shield, Sidebar, Lightbulb, Stop, Terminal, ThumbDown, ThumbUp, Undo, Upload, Warn, X } from "./Dialog";
import { Cause } from "./Cause";
import { ago, base, dur, nearStop, FileItem, Kind, ModelList, openOS, pickModel, post, useLaunch, Item, Live, Pair, Queued, Status, when } from "./api";
import { chatRoute, openSettings, settingsTo, useHash } from "./route";
import { Md, openLink } from "./md";
import { forcedReason, parseEnding } from "./verified";
import { Button, DiffNums, IconButton, IconSwap, items, Menu, RenameInput, SwapText, Switch, tip } from "./ui";

// timeline item: thinking (collapsible), tool call, narration, approval card...; live items also use content/error/stopped
// a "wrote N chars to <path>", "edited <path>: ..." or "+++ <path>" line whose path is under a served root -> a clickable preview link (a deleted file has nothing to open)
// an absolute path under a served root -> [its name relative to the root, its URL]
export const rootUrl = (p: string, roots: Status["roots"]): [string, string] | undefined => {
  const r = Object.entries(roots).find(([, d]) => p.startsWith(d + "/"));
  const name = r && p.slice(r[1].length + 1);
  return r && [name!, `/${r[0]}/${name!.split("/").map(encodeURIComponent).join("/")}`];
};
const linkLine = (l: string, roots: Status["roots"], open: (name: string, url: string) => void): ReactNode => {
  const m = /^(wrote \d+ chars to |edited |\+\+\+ )(.+?)(: replaced .*)?$/.exec(l), f = m && rootUrl(m[2], roots);
  return f ? <>{m[1]}<a onClick={() => open(...f)}>{m[2]}</a>{m[3]}</> : l;
};
// render multi-line tool output / diff text, linkifying any file-path line
const lines = (text: string, link: (l: string) => ReactNode) =>
  text.split("\n").map((l, i) => <span key={i}>{link(l)}{"\n"}</span>);

type Tool = Item & { step?: number };  // a tool call with a step or an output is a real call; a bare one is a system notice ("compacting context…")
const isStep = (it: Item): it is Tool => it.type === "tool" && ((it as Tool).step != null || it.out != null);
const grouped = (it: Item) => ["diff", "confirm", "approval"].includes(it.type) || isStep(it);
// "read_file {...}" -> ["read_file", "{...}"], args on one line
const split = (text: string): [string, string] => {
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
] as [string, string[]][]) for (const n of names.split(" ")) SAY[n] = row;
const OTHER = ["used", "using", "another tool", "N other tools"];  // MCP and anything unregistered
const say = (row: string[], v: number, n: number) => `${row[v]} ${n === 1 ? row[2] : row[3].replace("N", String(n))}`;
// finished calls in the past tense, the running one (if any) in the present: "Read 2 files, running a command"; tail: the fold's thoughts (a fold can hold thoughts only)
function summary(tools: Tool[], running?: Tool, tail?: string) {
  const rows = new Map<string[], number>();
  for (const t of tools) if (t !== running) { const r = SAY[split(t.text)[0]] ?? OTHER; rows.set(r, (rows.get(r) ?? 0) + 1); }
  const parts = [...rows].map(([r, n]) => say(r, 0, n));
  if (running) parts.push(say(SAY[split(running.text)[0]] ?? OTHER, 1, 1));
  if (tail) parts.push(tail);
  const text = parts.join(", ");
  return text.charAt(0).toUpperCase() + text.slice(1);
}
// a diff's body: from the first "@@" on, hunk headers dropped (so "--- x" body lines stay); with no hunk, the file headers go
const diffBody = (text: string): string[] => {
  const ls = text.split("\n"), h = ls.findIndex(l => l.startsWith("@@"));
  return h < 0 ? ls.filter(l => !/^(\+\+\+ |--- )/.test(l)) : ls.slice(h).filter(l => !l.startsWith("@@"));
};
// a diff item's file: "deleted <path>" or the "+++ <path>" header
export const diffPath = (it: Item) => it.text.startsWith("deleted ") ? it.text.slice(8) : (it.text.split("\n").find(l => l.startsWith("+++ ")) ?? "").slice(4);
export const diffStat = (text: string): [number, number] => {
  const ls = diffBody(text);
  return [ls.filter(l => l[0] === "+").length, ls.filter(l => l[0] === "-").length];
};
// consecutive tool calls, diffs and approvals form one group; everything else is its own section
const sections = (trace: Item[]) => {
  const out: Item[][] = [];
  for (const it of trace) {
    const last = out[out.length - 1];
    if (grouped(it) && last && grouped(last[0])) last.push(it);
    else out.push([it]);
  }
  return out;
};
// old entries have a "reasoning" string instead of a trace
export const trace = (p: Pair): Item[] => p.trace ?? (p.reasoning ? [{ type: "reasoning", text: p.reasoning }] : []);
const CMDS: Record<string, string> = { "/compact": "Summarize older turns to free context", "/clear": "Delete this chat's turns and start a new one" };

type Props = {
  ml?: ModelList; onSaved: () => void; refresh: () => Promise<unknown>; onOpen: (id: string) => void;  // the model list outside Local (the composer's picker switches it); a selection is a settings save
  s: Status; hidden: boolean; files: FileItem[]; chat: string; project: string | null; onProject: (p: string | null) => void; pairs: Pair[]; live: Live | null; running: boolean; elsewhere: boolean; msg: string; failKind: Kind; think: boolean; onThink: (v: boolean) => void;
  draft: string; onDraft: (v: string) => void; onSubmit: (text?: string) => void; onEnter: () => void; onAnswerNow: () => void; choose: (it: Item, v: string) => void;
  queue: Queued[]; onUnqueue: (q: Queued) => void; onRetry: () => void; onFile: (name: string, url: string) => void;
  onClear: () => void; onUndo: (project: string, ref: string) => void; busy: string | null; sideOpen: boolean; onSide: () => void; railOpen: boolean; onRail: () => void;  // busy: a non-run job in progress (/compact), narrated at the end of the thread
};

// 👍/👎 on a saved answer: clicking the chosen one again clears it; recall ranks rated turns up or down
function Rate({ turn, rating }: { turn: number; rating?: number }) {
  const [r, setR] = useState(rating ?? 0);
  const set = (v: number) => { const n = r === v ? 0 : v; setR(n); post("/api/rate", { turn, rating: n }).catch(() => setR(r)); };
  return <>{([[1, "Good answer", ThumbUp], [-1, "Bad answer", ThumbDown]] as const).map(([v, label, Ic]) =>
    <button key={v} className={"iconbtn" + (r === v ? " is-on" : "")} type="button" aria-label={label} {...tip(label)} aria-pressed={r === v}
      onClick={() => set(v)}><Ic className="ic" /></button>)}</>;
}

const thinkOpen = new Map<string, boolean>();  // ponytail: in-memory, lost on reload; keyed chat|question|nth thought so the saved turn reopens as its live block was
function Think({ it, busy, id }: { it: Item; busy: boolean; id: string }) {
  const [o, setS] = useState(() => thinkOpen.get(id)), setO = (v: boolean) => { thinkOpen.set(id, v); setS(v); };
  const body = useRef<HTMLDivElement>(null), up = useRef(false);  // up: the user scrolled the body away from its end
  const open = o ?? !!it.open;
  useEffect(() => { if (it.open && o === undefined) setO(true); }, [it.open]);  // a live block opens with its stream and stays as it is when the stream ends: only the user closes it
  useEffect(() => { if (body.current && !up.current) body.current.scrollTop = body.current.scrollHeight; }, [it.text]);  // follows the stream
  return <div className={"think" + (open ? " is-open" : "") + (busy ? " is-live" : "")}>
    <button className="ri think-h" type="button" aria-expanded={open} onClick={() => setO(!open)}>
      <Lightbulb className="ic-s think-ic" /><span className={"think-l" + (busy ? " shine" : "")}>{busy ? "Thinking" : "Thought"}</span><Chevron className="chev" />
    </button>
    <div className="acc"><div className="acc-in" inert={!open}><div ref={body} className="panel think-b" onScroll={e => { const p = e.currentTarget; up.current = p.scrollHeight - p.scrollTop - p.clientHeight > 30; }}>{it.text}{busy && <span className="caret" aria-hidden />}</div></div></div>
  </div>;
}

function Ask({ it, choose }: { it: Item; choose: (it: Item, v: string) => void }) {
  const first = useRef<HTMLButtonElement>(null), id = useId(), a = "--" + id.replace(/\W/g, "");  // a: this card's anchor name for its menu
  // a new approval takes focus, unless the user is typing (composer, search) (then the role=alert text only announces it)
  useEffect(() => { if (!document.activeElement?.matches("input,textarea")) first.current?.focus(); }, []);
  const [head, ...rest] = it.text.split("\n"), body = rest.join("\n");  // "run_command in C:/…" heads the card; the box shows just the command
  // the card already names the project: "… in C:/Projects/x" -> "… here"; the full label stays as the tooltip
  const short = (l: string) => l.replace(/ in [A-Za-z]:\/\S*$/, " here").replace(/ in every project$/, " everywhere");
  // three controls: the first option (once) is Primary, "deny" is Text danger, every other option (the "always" scopes) goes under "Always allow"
  const [[once, onceLabel], ...more] = Object.entries(it.options!), always = more.filter(([v]) => v !== "deny");
  // deciding collapses the card (grid rows to 0, opacity out), then the one-line outcome fades in after it
  return <div className={"ask-g" + (it.chosen ? "" : " is-open")}>
    <div className="acc"><div className="acc-in" inert={!!it.chosen}><div className="panel ask" role="group" aria-labelledby={id}>
    {!it.chosen && <span className="sr" role="alert">Approval needed: {it.text.split("\n")[0]}</span>}
    <div className="ask-t"><Shield className="ic-s" /><span id={id}>Allow this?</span><span className="muted ask-w" title={head}>{head}</span></div>
    <pre className="code"><code>{body || head}</code></pre>
    {!it.chosen &&
      <div className="ask-a">
        <Button ref={first} type="button" variant="primary" title={onceLabel} onClick={() => choose(it, once)}>{onceLabel}</Button>
        {!!always.length && <>
          <Button type="button" aria-haspopup="menu" popoverTarget={id + "m"} style={{ anchorName: a } as CSSProperties}>Always allow<Chevron className="chev" /></Button>
          <Menu id={id + "m"} anchor={a} label="Always allow"
            onToggle={e => { if (e.newState === "open") items(e.currentTarget)[0]?.focus(); }}>
            {always.map(([v, label]) => <button key={v} type="button" role="menuitem" className="ri" title={label} onClick={() => choose(it, v)}>{short(label)}</button>)}
          </Menu></>}
        {more.filter(([v]) => v === "deny").map(([v, label]) => <Button key={v} type="button" title={label} onClick={() => choose(it, v)}>{label}</Button>)}
      </div>}
    </div></div></div>
    {it.chosen && <Done text={it.text} label={it.chosen} deny={it.chosen === it.options!.deny} />}
  </div>;
}

// the one-line outcome of an approval card, live or saved: what was decided and the command (struck through when denied)
function Done({ text, label, deny, at }: { text: string; label: string; deny: boolean; at?: string }) {
  const [head, ...rest] = text.split("\n");
  return <div className={"decision" + (deny ? " is-deny" : "")}><Shield className="ic-s" /><span>{deny ? "Denied" : label.replace(/^(Always a|A)llow /, "$1llowed ")}</span>{/* past tense: "Allow once" -> "Allowed once" */}
    <span className="decision-text mono">{rest.join(" ") || head}</span>{at && <span className="muted" title={at}>{at.slice(11, 16)}</span>}</div>;
}

// a diff as lines with new-side numbers (removed lines get none); link turns the header path into a link
export function DiffView({ text, path, link }: { text: string; path: string; link?: (l: string) => ReactNode }) {
  let n = 0;
  return <div className="code">
    <div className="hbar mono"><span title={path}>{link ? link("+++ " + path) : path}</span><CopyBtn text={text} label="Copy diff" /></div>
    <div className="diff-body">{diffBody(text).map((l, j) => {
      const num = l[0] === "-" ? "" : ++n;
      return <div key={j} className={"diff-line" + (l[0] === "+" ? " add" : l[0] === "-" ? " del" : "")}>
        <span className="diff-num">{num}</span><span className="diff-text">{l}</span></div>;
    })}</div>
  </div>;
}

function Step({ it, link, live }: { it: Item; link: (l: string) => ReactNode; live?: boolean }) {
  const [o, setO] = useState(false);
  const pre = useRef<HTMLPreElement>(null), up = useRef(false);  // up: the user scrolled the live draft away from its end
  useEffect(() => { if (pre.current && !up.current) pre.current.scrollTop = pre.current.scrollHeight; }, [it.draft]);
  const diff = it.type === "diff";
  const gone = diff && it.text.startsWith("deleted ");  // delete_file emits "deleted <path>", no hunks
  const path = diff ? diffPath(it) : "";
  const [name, args] = diff ? [gone ? "deleted" : "diff", path] : split(it.text);
  const [adds, dels] = diff ? diffStat(it.text) : [0, 0];
  return <div className={"step" + (o ? " is-open" : "") + (live ? " is-run" : "")}>
    <button className="ri" type="button" aria-expanded={o} title={diff ? path : it.text} onClick={() => setO(!o)}>
      {live ? <span className="spin" aria-hidden /> : (diff || it.out != null) && <Check className="step-ok" />}
      <span className={"call-sig" + (live ? " shine" : "")}><span className="call-name">{name}</span><span className="call-punct">(</span><span className="call-args">{args}</span><span className="call-punct">)</span></span>
      <DiffNums adds={adds} dels={dels} />
      <Chevron className="chev" />
    </button>
    {it.draft != null && it.out == null && <div className="step-b"><pre ref={pre} className="code io" onScroll={e => { const p = e.currentTarget; up.current = p.scrollHeight - p.scrollTop - p.clientHeight > 30; }}>{it.draft}</pre></div>}
    <div className="acc"><div className="acc-in" inert={!o}><div className="step-b">
      {gone ? <pre className="code io">{it.text}</pre> : diff ? <DiffView text={it.text} path={path} link={link} /> : it.out != null && <>
        <div className="io-label">Result</div>
        <pre className="code io">{lines(it.out, link)}</pre>
      </>}
    </div></div></div>
  </div>;
}

function Group({ items, running, link, choose }: { items: Item[]; running: boolean; link: (l: string) => ReactNode; choose: (it: Item, v: string) => void }) {
  const [o, setO] = useState<boolean>();
  const tools = items.filter(isStep);
  const last = tools.find(t => t.out == null);  // calls are listed as the model writes them; the first without a result is the one running
  const pending = items.some(i => i.type === "confirm" && !i.chosen);  // a waiting approval always shows its group open
  const spin = running && !!last;
  const open = pending || (o ?? spin);  // open while its calls run, like a live thinking block, unless toggled
  const diffs = items.filter(i => i.type === "diff");
  const [adds, dels] = diffs.map(i => diffStat(i.text)).reduce(([a, d], [x, y]) => [a + x, d + y], [0, 0]);
  const head = tools.length ? summary(tools, spin ? last : undefined) : `${diffs.length} file change${diffs.length === 1 ? "" : "s"}`;  // a group of only diffs (the end-of-turn file changes) has no tool calls to name
  return <div className={"tool-group" + (open ? " is-open" : "") + (pending ? " is-wait" : "") + (spin ? " is-run" : "")}>
    <button className="ri tool-group-head" type="button" aria-expanded={open} onClick={() => setO(!open)}>
      <Bolt className="ic-s" />
      <span className="tool-group-count">{head}</span>
      {pending && <span className="pill tone-warn"><span className="dot" aria-hidden /><span>needs approval</span></span>}
      <DiffNums adds={adds} dels={dels} />
      <Chevron className="chev" />
    </button>
    <div className="acc"><div className="acc-in" inert={!open}><div className="steps">
      {items.map((it, j) => isStep(it) && items[j + 1]?.type === "confirm" && !items[j + 1].chosen ? null  // the waiting card shows this call already
        : it.type === "confirm"
        ? <Ask key={j} it={it} choose={choose} />
        : it.type === "approval" ? <Done key={j} text={it.text} label={it.label!} deny={it.choice === "deny"} at={it.at} />
        : <Step key={j} it={it} link={link} live={spin && it === last} />)}
    </div></div></div>
  </div>;
}

// one assistant turn's trace; running = this is the live run (spinners, caret), retry = offered after a failed or stopped run
// a finished turn's thoughts, tool calls and file changes fold into one line that opens to the same list, however short
function Steps({ secs, children }: { secs: Item[][]; children: ReactNode }) {
  const [open, setOpen] = useState(false);
  const tools = secs.flat().filter(isStep), thoughts = secs.filter(s => s[0].type === "reasoning").length;
  const diffs = secs.flat().filter(i => i.type === "diff"), [adds, dels] = diffs.map(i => diffStat(i.text)).reduce(([a, d], [x, y]) => [a + x, d + y], [0, 0]);
  return <div className={"tool-group" + (open ? " is-open" : "")}>
    <button className="ri tool-group-head" type="button" aria-expanded={open} onClick={() => setOpen(!open)}>
      <Bolt className="ic-s" />
      <span className="tool-group-count">{summary(tools, undefined, thoughts ? `thought ${thoughts === 1 ? "once" : thoughts + " times"}` : undefined) || `${diffs.length} file change${diffs.length === 1 ? "" : "s"}`}</span>
      <DiffNums adds={adds} dels={dels} />
      <Chevron className="chev" />
    </button>
    <div className="acc"><div className="acc-in" inert={!open}><div className="reply">{children}</div></div></div>
  </div>;
}

// the sites a saved turn read: its successful fetch_page / browser_navigate calls, one link per hostname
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
function Sources({ items }: { items: Item[] }) {
  const hosts = hostsOf(items);
  return hosts.size ? <div className="sources" onClick={openLink}><span>Sources</span>{[...hosts].map(([h, u]) => <a key={h} className="mlink" href={u} target="_blank" rel="noopener">{h}</a>)}</div> : null;
}

// S4: a forced answer (cap, failures, Answer now) ends with Verified / Not verified lists: they become a two-column card, the rest stays prose. Continue (last turn, nothing running) sends the follow-up
const verdict = (p: Pair) => { const why = forcedReason(p.trace), end = why ? parseEnding(p.answer) : null; return end ? { why, end } : null; };
function Answer({ p, file, onContinue }: { p: Pair; file: (c: string) => string | undefined; onContinue?: () => void }) {
  const v = verdict(p);
  if (!v) return <div className="md"><Md text={p.answer} file={file} /></div>;
  const { why, end } = v;
  return <>
    {end.head && <div className="md"><Md text={end.head} file={file} /></div>}
    <section className="panel verdict" aria-label="Verified and not verified">
      <div className="verdict-cols">
        {([["Verified", end.verified], ["Not verified", end.notVerified]] as const).map(([h, list]) => <div key={h}>
          <div className="verdict-h">{h} <span className="mono">{list.length}</span></div>
          <ul aria-label={h}>{list.map((x, i) => <li key={i} className="md">{h === "Verified" ? <Check className="ic-s tone-ok" /> : <span className="verdict-dash" aria-hidden>–</span>}<Md text={x} /></li>)}</ul>
        </div>)}
      </div>
      <div className="verdict-foot tone-warn"><span>Stopped: {why}</span>{onContinue && <Button size="s" type="button" onClick={onContinue}>Continue</Button>}</div>
    </section>
    {end.tail && <div className="md"><Md text={end.tail} file={file} /></div>}
  </>;
}

function Ai({ id, items, running, retry, fix, link, choose }: { id: string; items: Item[]; running: boolean; retry?: () => void; fix: string; link: (l: string) => ReactNode; choose: (it: Item, v: string) => void }) {
  const plain = (sec: Item[]) => ["reasoning", "nar", "tool"].includes(sec[0].type) || grouped(sec[0]) && !sec.some(i => i.type === "confirm" && !i.chosen);  // a waiting approval stays out: it must be seen
  const runs: Item[][][] = [];  // consecutive plain sections share a run; anything else stands alone
  for (const sec of sections(items)) {
    const last = runs[runs.length - 1];
    if (plain(sec) && last && plain(last[0])) last.push(sec); else runs.push([sec]);
  }
  return <>{runs.map((run, r) => {
    const k = !plain(run[0]) ? 0 : running && r === runs.length - 1 ? run.length - 2 : run.length;  // live: the newest two steps stay in view
    if (k < 1) return run.map((sec, j) => <Fragment key={r + "-" + j}>{one(sec, j)}</Fragment>);
    return <Fragment key={r}>
      <Steps secs={run.slice(0, k)}>{run.slice(0, k).map((sec, j) => <Fragment key={j}>{one(sec, j)}</Fragment>)}</Steps>
      {run.slice(k).map((sec, j) => <Fragment key={"t" + j}>{one(sec, k + j)}</Fragment>)}
    </Fragment>;
  })}</>;
  function one(sec: Item[], j: number) {
    const it = sec[0];
    if (it.type === "reasoning") return <Think key={j} id={id + "|" + items.filter(x => x.type === "reasoning").indexOf(it)} it={it} busy={running && !!it.open} />;
    if (grouped(it)) return <Group key={j} items={sec} running={running} link={link} choose={choose} />;
    if (it.type === "content") return <div key={j} className="md md-live"><Md text={it.text} />{running && <span className="caret" aria-hidden />}</div>;
    if (it.type === "error") return <div key={j} className="err-line" role="alert"><Warn className="ic-s tone-bad" /><span><b className="tone-bad">{it.text}</b> This turn wasn't saved. {it.kind ? <Cause kind={it.kind} /> : fix}</span>{retry && <Button size="s" type="button" onClick={retry}>Retry</Button>}</div>;
    if (it.type === "stopped") return <div key={j} className="err-line"><span>Stopped. Retry asks the same question again.</span>{retry && <Button size="s" type="button" onClick={retry}>Retry</Button>}</div>;
    if (it.type === "inject") return <div key={j} className="user-wrap"><div className="user-msg is-q">{it.text}</div></div>;
    return <div key={j} className={"reply-note" + (it.type === "warn" ? " tone-warn" : "")}>{it.text}</div>;
  }
}

// a saved turn: memoized, so only a change of its own props (or of the run state, the file list, the link rules) renders it again
const Turn = memo(function Turn({ p, n, chat, last, running, file, link, choose, onUndo, onSubmit }: { p: Pair; n: number; chat: string; last: boolean; running: boolean; file: (c: string) => string | undefined;
  link: (l: string) => ReactNode; choose: Props["choose"]; onUndo: Props["onUndo"]; onSubmit: Props["onSubmit"] }) {
  const cps = running ? [] : trace(p).flatMap(it => { const m = /^checkpoint (refs\/agent\/\S+) in (.+?) \(undo:/.exec(it.text); return m ? [{ ref: m[1], project: m[2] }] : []; });  // a write's checkpoint line: one Undo per project, offered only while no run is active
  return <>
    <div className="user-wrap" data-turn={n}><div className="user-msg">{p.question}</div></div>
    <article className="reply">
      <Ai id={chat + "|" + p.question} items={verdict(p) ? trace(p).filter(it => !(it.type === "warn" && forcedReason([it]))) : trace(p)} running={false} fix="" link={link} choose={choose} />
      <Answer p={p} file={file} onContinue={last ? () => onSubmit("continue from Not verified") : undefined} />
      <Sources items={trace(p)} />
      <div className="reply-actions"><CopyBtn text={p.answer} label="Copy answer" />{p.id != null && <Rate turn={p.id} rating={p.rating} />}
        {(typeof p.stats?.seconds === "number" || p.created) && <span className="muted" title={p.created ? when(p.created) : undefined}>{[typeof p.stats?.seconds === "number" && `Worked for ${dur(p.stats.seconds)}`, p.created && ago(p.created)].filter(Boolean).join(" · ")}</span>}
        {cps.map(c => <Button key={c.ref} size="s" icon={Undo} arm="Restore files?" {...tip(cps.length > 1 ? `Restore ${c.project}'s files to this checkpoint` : "Restore the project's files to this checkpoint")} onClick={() => onUndo(c.project, c.ref)}>Undo changes</Button>)}</div>
    </article>
  </>;
});

export default function Chat({ ml, onSaved, refresh, onOpen, s, hidden, files, chat, project, onProject, pairs, live, running, elsewhere, msg, failKind, think, onThink, draft, onDraft, onSubmit, onEnter, onAnswerNow, choose, queue, onUnqueue, onRetry, onFile, onClear, onUndo, busy, sideOpen, onSide, railOpen, onRail }: Props) {
  const local = s.mode === "local";
  const link = useCallback((l: string) => linkLine(l, s.roots, onFile), [s.roots, onFile]);  // stable, so the memoized saved turns skip polls, keystrokes and stream frames
  const [asked, setAsked] = useState(false);  // Answer now was pressed for this run
  useEffect(() => setAsked(false), [running, live?.chat, live?.task]);  // a new run (even a queued one starting at once) resets it
  const [pickOpen, setPickOpen] = useState(false);  // the composer's project chip menu (mirrors the popover, for aria-expanded)
  const dir = project ?? s.roots.out;  // where the agent works: the project, else out/
  const missing = !!project && !s.projects.some(p => p.path === project), gone = "This folder no longer exists. Pick another project from this menu.";  // status lists only the folders that exist
  const pickRef = useRef<HTMLDivElement>(null), chipRef = useRef<HTMLButtonElement>(null);
  const launch = useLaunch(s, refresh);
  // the header's ⋯ menu (Rename, Fork, Clear): the sidebar row menu's actions on the open chat
  const menuRef = useRef<HTMLDivElement>(null), [armed, setArmed] = useState(false), [renaming, setRenaming] = useState(false);
  const title = s.chats.find(c => c.id === chat)?.title, saved = title != null, canClear = !!pairs.length && !running;
  const rename = (v: string | null) => {  // an unchanged title is not posted, so the default title does not get frozen in as a custom one
    setRenaming(false);
    const t = v?.trim();
    if (t !== undefined && t !== title) post("/api/chat/meta", { id: chat, title: t }).then(refresh);
  };
  const fork = () => post("/api/chat/fork", { id: chat }).then(async r => { await refresh(); onOpen(r.chat); });
  const go = (f: () => void) => () => { menuRef.current!.hidePopover(); f(); };
  const [modelOpen, setModelOpen] = useState(false), modelRef = useRef<HTMLDivElement>(null), modeRef = useRef<HTMLButtonElement>(null);  // the composer picker's model menu (all modes)
  // the menu is a popover="auto" opened by the chip (popovertarget): outside click and Escape close it natively and focus returns to the chip; opening focuses the current project (or "No project")
  const pickProject = (p: string | null) => { onProject(p); pickRef.current!.hidePopover(); };
  useEffect(() => { if (running) { pickRef.current!.hidePopover(); modelRef.current?.hidePopover(); menuRef.current?.hidePopover(); } }, [running]);  // a run starts: Clear is gone and the pickers close
  const pickModelId = async (id: string) => {
    modelRef.current!.hidePopover();
    try { await pickModel(id); } catch (e) { dispatchEvent(new CustomEvent("msg", { detail: "model switch failed: " + (e as Error).message })); }
    onSaved();
  };
  // stable between renders (only a changed file list makes a new one) so the memoized Md of saved answers skips SSE and keystroke renders
  const fileUrl = useMemo(() => {
    const urls = new Map(files.flatMap(f => [[f.name, f.url], [f.path, f.url]]));
    return (c: string) => urls.get(c.replace(/^file:\/\/\//, "").replace(/\\/g, "/").replace(/&amp;/g, "&"));  // "x.html", "C:/Projects/…/x.html" or "file:///…" in an answer
  }, [files]);
  const conv = useRef<HTMLDivElement>(null);
  const stick = useRef(true);  // follow new content only while the user is already at the bottom; scrolling up frees them
  const [away, setAway] = useState(false), [unseen, setUnseen] = useState(false);
  const last = useRef({ top: 0, h: 0 });
  // Settings hides this column instead of unmounting it; a hidden element loses its scroll offset, so the last one seen is put back on return
  const pos = useRef(0);
  useLayoutEffect(() => { if (!hidden) conv.current!.scrollTop = pos.current; }, [hidden]);
  const onScroll = () => {
    const el = conv.current!;
    if (hidden) return;
    // any move up frees the view at once: a smooth wheel scroll's first event is still within 40px of the bottom, and the next
    // streamed update would yank it back. A shrinking page (a block collapsing) also lowers scrollTop, so that one doesn't count
    const up = el.scrollTop < last.current.top - 1 && el.scrollHeight >= last.current.h;
    last.current = { top: el.scrollTop, h: el.scrollHeight };
    pos.current = el.scrollTop;
    if (up) stick.current = false;  // only a move up lets go: content growing between events must not, or a big chunk unsticks it
    else if (el.scrollHeight - el.scrollTop - el.clientHeight < 40) stick.current = true;
    setAway(!stick.current);
    if (stick.current) setUnseen(false);
  };
  // the user's own move frees the view before the scroll event lands; otherwise a streamed update in between pulls it back down
  const free = () => { if (!conv.current!.scrollTop) return;  // nothing above to scroll to (short chat or already at top)
    stick.current = false; setAway(true); last.current = { top: Infinity, h: 0 }; };  // top: the next scroll event counts as up
  const userScroll = {
    onWheel: (e: { deltaY: number }) => { if (e.deltaY < 0) free(); },
    onKeyDown: (e: { key: string }) => { if (["ArrowUp", "PageUp", "Home"].includes(e.key)) free(); },
    onTouchMove: free,
    onPointerDown: (e: { target: EventTarget; currentTarget: EventTarget }) => { if (e.target === e.currentTarget) free(); },  // the scrollbar
  };
  useEffect(() => { pos.current = 1e9; stick.current = true; setAway(false); setUnseen(false); conv.current!.scrollTop = conv.current!.scrollHeight; }, [chat]);  // switching chat jumps to bottom
  useEffect(() => { if (stick.current) conv.current!.scrollTop = conv.current!.scrollHeight; else if (conv.current!.scrollHeight - conv.current!.scrollTop - conv.current!.clientHeight > 40) { setAway(true); setUnseen(true); } }, [pairs, live]);  // dot only when something new is below
  // (declared after the switch-to-bottom effect above, which would undo it) #chat/<id>/t/<n>: once the chat's turns are in, scroll to turn n and flash it (once per hash; a streamed update must not re-scroll)
  const hash = useHash(), seen = useRef("");
  useEffect(() => {
    const n = chatRoute(hash)?.turn, el = n ? conv.current!.querySelector<HTMLElement>(`[data-turn="${n}"]`) : null;
    if (!el || hidden || seen.current === chat + hash) return;
    seen.current = chat + hash;
    stick.current = false; setAway(true);
    el.scrollIntoView({ block: "start" });
    el.classList.add("flash");
    el.addEventListener("animationend", () => el.classList.remove("flash"), { once: true });
  }, [hash, pairs, hidden]);

  // files: text files are saved under out/attachments, the model reads them with read_file (drop and the paperclip share this)
  const upload = async (files: File[]) => {
    let d = draft;
    for (const f of files) {
      const r = await post("/api/upload", { name: f.name, content: await f.text() });
      d += `${d && "\n"}Attached file at ${r.path}; read it with read_file.`;
    }
    onDraft(d);
  };
  const [dragging, setDragging] = useState(false);
  const depth = useRef(0);  // dragenter/dragleave fire for every child element; count them
  const drop = (e: React.DragEvent) => { e.preventDefault(); depth.current = 0; setDragging(false); upload([...e.dataTransfer.files]); };

  // @file tagging: the "@query" before the caret opens a list of workspace files; picking one replaces it with the path
  // "/" at the start of a draft (no space yet) opens the command list
  const ta = useRef<HTMLTextAreaElement>(null);
  const [caret, setCaret] = useState(0), [hi, setHi] = useState(0), [off, setOff] = useState(false);
  const at = /(?<!\S)@([^\s@]*)$/.exec(draft.slice(0, caret));  // "@" must start a word, so "a@b" is not a tag
  const hits = off || !at ? [] : files.filter(f => f.name.toLowerCase().includes(at[1].toLowerCase())).slice(0, 8);
  const slash = !off && /^\/\S*$/.test(draft);
  const cmds = slash ? Object.keys(CMDS).filter(c => c.startsWith(draft)) : [];
  const pick = (name: string) => {
    const pos = caret - at![0].length + name.length;
    onDraft(draft.slice(0, caret - at![0].length) + name + draft.slice(caret));
    setHi(0); requestAnimationFrame(() => { ta.current!.focus(); ta.current!.setSelectionRange(pos, pos); setCaret(pos); });
  };
  const pickCmd = (c: string) => { onDraft(c); setOff(true); setHi(0); ta.current!.focus(); };  // off: Enter now sends instead of re-picking
  const list = at
    ? hits.map(f => ({ key: f.url, label: f.name, desc: "", pick: () => pick(f.name) }))
    : cmds.map(c => ({ key: c, label: c, desc: CMDS[c], pick: () => pickCmd(c) }));
  const popOpen = list.length > 0;  // no items, no popup: Enter then sends as usual
  const snap = useRef({ list, at });
  if (popOpen) snap.current = { list, at };  // the closing popup keeps its last rows while it fades
  const PopIcon = snap.current.at ? File : Terminal;

  // S3: the icon-only main button's name says what Enter/click does. Stop (danger) with nothing typed, steer with text, queue behind another chat's run; with no model ready it is aria-disabled (still hoverable) and says so
  const steer = running && !!draft.trim(), stopping = running && !steer, noModel = !running && s.health !== "ready";
  const main = stopping ? "Stop (Esc)" : steer ? "Send to the running task (Enter). Esc stops" : noModel ? "Start a model to send the prompt" : elsewhere ? "Queue (Enter)" : "Send (Enter)";
  const start = (m: string) => { localStorage.lastModel = m; launch.start(m); };
  const modeLabel = [  // "Local · qwen4b", "LAN · model", "Remote · model": never the host or the provider; what isn't known yet is left out
    ...s.mode === "local" ? ["Local", s.running ? s.running.split(/[\\/]/).pop()!.replace(/^run_|\.sh$/g, "") : "no model running"] : [s.mode === "lan" ? "LAN" : "Remote", s.model],
  ].filter(Boolean).join(" · ");

  return (
    <main className="main" hidden={hidden} onDragEnter={() => { depth.current++; setDragging(true); }} onDragOver={e => e.preventDefault()}
      onDragLeave={() => { if (--depth.current === 0) setDragging(false); }} onDrop={drop}>
      <header className="top">
        <IconButton label="Menu" className="top-menu" aria-expanded={sideOpen} onClick={onSide}><Sidebar /></IconButton>
        <div className="top-t">
          {renaming ? <RenameInput title={title!} onDone={rename} /> : <h1 className="page-title">{title ?? "New chat"}</h1>}
          <div className="sub muted"><Folder className="ic-s" /> <span className={missing ? "tone-warn" : undefined} title={missing ? gone : project ?? undefined}>{project ? project + (missing ? " (missing)" : "") : "No project"}</span> {s.chats.find(c => c.id === chat)?.web && <button type="button" className="pill" popoverTarget="web-menu" aria-haspopup="menu" style={{ anchorName: "--web" } as CSSProperties}>Web content in this chat</button>}</div>
          {s.chats.find(c => c.id === chat)?.web && (
            <Menu id="web-menu" anchor="--web" label="Web content" minWidth="16rem">
              <div className="menu-t">This chat has read the web, so trust is paused: commands ask before they run, even in a trusted project.</div>
              <button type="button" role="menuitem" className="ri" onClick={() => { document.getElementById("web-menu")!.hidePopover(); openSettings("permissions"); }}><span>Trust settings</span></button>
            </Menu>
          )}
        </div>
        {(saved || canClear) && <IconButton label="Chat actions" className="top-more" popoverTarget="more-menu" aria-haspopup="menu"><More /></IconButton>}
        <Menu ref={menuRef} id="more-menu" anchor="--more" label="Chat actions"
          onToggle={e => { setArmed(false); if (e.newState === "open") items(e.currentTarget)[0]?.focus(); }}>
          {saved && <button type="button" role="menuitem" className="ri" onClick={go(() => setRenaming(true))}><span>Rename</span></button>}
          {saved && <button type="button" role="menuitem" className="ri" onClick={go(fork)}><span>Fork</span></button>}
          {saved && canClear && <hr className="cm-sep" />}
          {canClear && <button type="button" role="menuitem" className="ri danger" title="Delete every turn of this chat and start a new one" onClick={() => armed ? go(onClear)() : setArmed(true)}>
            <SwapText text={armed ? "Click again to clear" : "Clear chat"} /></button>}
        </Menu>
        <IconButton label="Activity" className="top-act" aria-expanded={railOpen} aria-controls="rail" onClick={onRail}><Terminal /></IconButton>
      </header>

      <div className="msgs" ref={conv} onScroll={onScroll} {...userScroll}>
        <div key={chat} className="thread">
          {!pairs.length && !live && <div className="welcome">
            <h2><Terminal className="ic" />What should we work on?</h2>
            <p>Type <kbd>@</kbd> to tag a workspace file, <kbd>/</kbd> for commands, or drop text files anywhere here.</p>
            <p>{s.health === "ready" ? <>{modeLabel} is ready.</>
              : s.mode !== "local" && s.health === "not set up" ? <>No model set up. Pick one in <a href="#settings/model" onClick={e => { e.preventDefault(); settingsTo("model"); }}>Settings &gt; Model</a>.</>
              : s.mode === "local" && !s.running ? <>{modeLabel}: start one from the model picker below.</>
              : s.mode === "lan" && s.health === "stopped" ? <>Can't reach the LAN server.</>
              : <>{modeLabel}. Model {s.health}.</>}{!project && " Files go to out/ until you pick a project."}</p>
          </div>}

          {pairs.map((p, i) => <Turn key={p.id ?? i} p={p} n={i + 1} chat={chat} last={i === pairs.length - 1 && !running && !elsewhere} running={running} file={fileUrl} link={link} choose={choose} onUndo={onUndo} onSubmit={onSubmit} />)}

          {live && <Fragment>
            <div className="user-wrap"><div className="user-msg">{live.task}</div></div>
            <article className="reply">
              <Ai id={live.chat + "|" + live.task} items={live.items} running={running} fix={s.health === "ready" ? "Check the model and your connection, then retry." : "Start or pick a model from the picker in the composer, then retry."} retry={running ? undefined : onRetry} link={link} choose={choose} />
              {running && !live.items.length && <div className="think is-live" role="status"><span className="ri think-h"><Lightbulb className="ic-s think-ic" /><span className="think-l shine">{think ? "Thinking" : "Working"}</span></span></div>}  {/* sent, nothing streamed yet (the model is reading the prompt): the real block takes its place */}
            </article>
          </Fragment>}

          {queue.map((q, i) => <div key={i} className="queue-row"><span>{q.text}</span>
            <IconButton type="button" label="Edit queued message" title="Edit" onClick={() => { onDraft(draft.trim() ? draft + "\n" + q.text : q.text); onUnqueue(q); ta.current!.focus(); }}><Pencil /></IconButton>
            <IconButton tone="danger" type="button" label="Remove from queue" title="Remove" onClick={() => onUnqueue(q)}><X /></IconButton>
          </div>)}

          {busy && <div className="reply-note" role="status"><span className="spin" aria-hidden />{busy}</div>}
          {!running && !live && !busy && msg && !msg.startsWith("done in ") && <div className={"reply-note" + (msg.startsWith("run failed: ") ? " tone-bad" : "")}>{msg}{msg.startsWith("run failed: ") && <Cause kind={failKind} />}</div>}  {/* a note (compact result, undo, a refused command); a failed or stopped run shows in its own trace, and "done in" is only announced */}
        </div>
      </div>

      <div className="composer">
        <IconButton floating type="button" label="Jump to latest" aria-hidden={!away} inert={!away}
          onClick={() => { stick.current = true; setAway(false); setUnseen(false); conv.current!.scrollTop = conv.current!.scrollHeight; }}>{/* instant: a smooth scroll aims at the old bottom and drifts back up while text streams in */}
          <ArrowDown />{unseen && <span className="jump-dot" aria-hidden />}
        </IconButton>
        <span className="sr" role="status">{running ? "Working…" : msg}</span>  {/* announces transitions only, not the per-second ticker */}
        <div className="box">
          <div className="pop" id="composer-pop" role="listbox" aria-label={snap.current.at ? "Files" : "Commands"} data-open={popOpen || undefined}>
            <div className="menu-t" aria-hidden>{snap.current.at ? "Files" : "Commands"}</div>
            {snap.current.list.map((it, i) => <button key={it.key} id={"pop-" + i} role="option" aria-selected={i === hi} tabIndex={-1} type="button" className="ri"
              onMouseDown={e => { e.preventDefault(); it.pick(); }} onMouseEnter={() => setHi(i)}>
              <PopIcon className="ic-s" /><span className="pop-l">{it.label}</span><span className="pop-d muted">{it.desc}</span>
            </button>)}
          </div>
          <textarea ref={ta} aria-label="Message" rows={3} value={draft} placeholder="Ask or give a task"
            role="combobox" aria-autocomplete="list" aria-expanded={popOpen} aria-controls={popOpen ? "composer-pop" : undefined} aria-activedescendant={popOpen ? "pop-" + hi : undefined}
            onChange={e => { onDraft(e.target.value); setCaret(e.target.selectionStart); setHi(0); setOff(false); }} onSelect={e => setCaret(e.currentTarget.selectionStart)}
            onKeyDown={e => {
              if (list.length && !e.nativeEvent.isComposing) {  // the open list takes these keys; Enter picks instead of sending
                const k = e.key;
                if (k === "ArrowDown" || k === "ArrowUp") { e.preventDefault(); setHi((hi + (k === "ArrowDown" ? 1 : list.length - 1)) % list.length); return; }
                if (k === "Enter" || k === "Tab") { e.preventDefault(); return list[hi].pick(); }
                if (k === "Escape") { e.preventDefault(); return setOff(true); }
              }
              if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); onEnter(); }
            }} />
          <div className="bar">
            <label className="iconbtn attach" title="Attach files">
              <Paperclip />
              <input className="sr" type="file" multiple aria-label="Attach files"
                onChange={e => { const files = [...e.target.files!]; e.target.value = ""; upload(files); }} />
            </label>
            <button ref={chipRef} className="proj-chip picker picker-s" type="button" aria-haspopup="menu" aria-expanded={pickOpen} disabled={running} title={missing ? gone : dir}
              aria-label={`Working folder: ${dir}${missing ? " (missing)" : ""}. Change project`} popoverTarget="folder-menu"><Folder className="ic-s" />
              <span className={"proj-chip-name" + (missing ? " tone-warn" : "")}>{base(dir)}{missing && " (missing)"}</span><Chevron className="chev" /></button>
            <Menu ref={pickRef} id="folder-menu" anchor="--proj" minWidth="14rem" label="Project"
              onToggle={e => { setPickOpen(e.newState === "open"); if (e.newState === "open") items(e.currentTarget)[s.projects.findIndex(p => p.path === project) + 1]?.focus(); }}>
              <button type="button" role="menuitem" className="ri" onClick={() => pickProject(null)}><span>No project</span>{!project && <Check className="ic-s" />}</button>
              {s.projects.map(p => <button key={p.path} type="button" role="menuitem" className="ri" title={p.path} onClick={() => pickProject(p.path)}>
                <span><span className="mono">{base(p.path)}</span>{p.trusted ? <small> trusted</small> : p.writable && <small> writable</small>}</span>{project === p.path && <Check className="ic-s" />}
              </button>)}
              <hr className="cm-sep" />
              <button type="button" role="menuitem" className="ri" onClick={() => { pickRef.current!.hidePopover(); openOS(project ? "/local/" + project.slice(s.roots.local.length + 1).split("/").map(encodeURIComponent).join("/") : "/out/"); }}><span>Open in Explorer</span></button>
            </Menu>
            <label className="sw-l"><Switch checked={think} onChange={onThink} {...tip("Model reasons before each step: better on tricky tasks, much slower")} />Think</label>
            {s.health !== "ready" && <span className={"nomodel" + (s.health === "not set up" ? " muted" : " tone-warn")}><span className="dot" aria-hidden />{s.mode !== "local" && s.health === "not set up" ? <button type="button" onClick={() => openSettings("model")}>Set up a model</button>
              : s.health === "stopped" && s.mode !== "local" ? "Can't reach the LAN server"
              : "Model " + s.health}</span>}
            {running && <Button type="button" variant={nearStop(live?.signals) ? "primary" : "text"} disabled={asked} onClick={() => { setAsked(true); onAnswerNow(); }}
              {...tip("Stop calling tools and write the final answer now", asked)}><SwapText text={asked ? "Answering…" : "Answer now"} /></Button>}
            <button ref={modeRef} className="mode picker picker-s" type="button" {...tip(local ? "Start or stop a model" : "Switch model")} disabled={!local && running}
              popoverTarget="model-menu" aria-haspopup="menu" aria-expanded={modelOpen}>
              <span className={s.health === "ready" ? "is-running" : s.health === "loading" ? "is-loading" : ""}><span className="dot" aria-hidden /></span>
              {s.mode === "remote" && <Cloud className="ic-s" />}
              <span className="mode-t">{modeLabel}</span><Chevron className="chev" />
            </button>
            <Menu ref={modelRef} id="model-menu" anchor="--mode" minWidth="14rem" label="Model"
              onToggle={e => { setModelOpen(e.newState === "open"); if (e.newState === "open") (e.currentTarget.querySelector<HTMLElement>("[aria-checked=true]") ?? items(e.currentTarget)[0])?.focus(); }}>
              {s.mode === "remote" && <p className="menu-t">Code and files you send leave this PC</p>}
              {local ? <>
                {s.models.map(m => {
                  const on = m === s.running, busy = launch.pend === (on ? "stop" : "start:" + m);
                  return <button key={m} type="button" role="menuitem" className="ri" title={m} disabled={busy || (!on && (s.health !== "stopped" || !!launch.pend))} onClick={() => on ? launch.stop() : start(m)}>
                    <span className="mono">{base(m)}</span><span className={on ? "cm-bad" : "cm-ok"}><SwapText text={busy ? (on ? "Stopping…" : "Starting…") : on ? "Stop" : "Start"} /></span></button>;
                })}
                {!s.models.length && <p className="menu-t">No .sh launchers found in llama/</p>}
                {launch.stray && <button type="button" role="menuitem" className="ri" disabled={launch.pend === "stop"} onClick={launch.stop}><span>Model not from this list</span><span className="cm-bad">Stop</span></button>}
                {launch.err && <p className="menu-t tone-bad" role="alert">{launch.err}</p>}
              </> : ml?.mode !== s.mode ? <button type="button" role="menuitem" className="ri" disabled>Loading…</button> : ml.error ? <p className="menu-t">{ml.error.startsWith("LAN_URL is not set") ? "No server URL yet" : ml.error}</p>
                : ml.models.map(m => {
                  const need = s.mode === "lan" && m.context == null;  // a LAN model needs its context window first (Settings > Model)
                  return <button key={m.id} type="button" role="menuitemradio" aria-checked={m.id === s.model} className="ri" onClick={() => need ? (modelRef.current!.hidePopover(), openSettings("model")) : pickModelId(m.id)}>
                    <span><span className="mono">{m.id}</span>{m.key_missing && <small className="flag"> key missing</small>}{need && <small className="flag"> needs context</small>}</span>{m.id === s.model && <Check className="ic-s" />}
                  </button>;
                })}
              {ml?.mode === s.mode && !ml.error && !ml.models.length && <p className="menu-t">{s.mode === "lan" ? "The server lists no models" : "No models in your list"}</p>}
              <hr className="cm-sep" />
              <button type="button" role="menuitem" className="ri" onClick={() => { modelRef.current!.hidePopover(); openSettings("model"); }}><span>Model settings</span></button>
            </Menu>
            <Button variant={stopping ? "danger" : elsewhere && !noModel ? "text" : "primary"} type="button" aria-label={main} {...tip(main, !chat)}
              disabled={!chat} aria-disabled={noModel} onClick={noModel ? undefined : steer ? onEnter : () => onSubmit()}>
              <IconSwap on={stopping} a={<Enter className="ic-s" />} b={<Stop className="ic-s" />} />
            </Button>
          </div>
        </div>
      </div>

      {dragging && <div className="drop" aria-hidden><div className="drop-in">
        <span className="drop-ic"><Upload /></span><b>Drop to attach</b><span>Text files are saved to out/attachments.</span>
      </div></div>}
    </main>
  );
}
