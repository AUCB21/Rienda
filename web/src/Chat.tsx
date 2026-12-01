import "./chat.css";
import { AnimatePresence, m } from "motion/react";
import { MENU, CLOSE } from "./motion";
import { CSSProperties, Fragment, ReactNode, useEffect, useId, useLayoutEffect, useMemo, useRef, useState } from "react";
import { ArrowDown, ArrowUp, Bolt, Check, Chevron, Cloud, CopyBtn, File, Folder, More, Paperclip, Shield, Sidebar, Lightbulb, Stop, Terminal, ThumbDown, ThumbUp, Undo, Upload, Warn, X } from "./Dialog";
import { base, FileItem, ModelList, openOS, pickModel, post, useLaunch, Item, Live, Metrics, Pair, PROVIDER, Queued, spillMsg, Status } from "./api";
import { openSettings } from "./settings/route";
import { Md, openLink } from "./md";
import { IconButton, IconSwap, RenameInput, SwapText, Switch, tip } from "./ui";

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
const dur = (s: number) => s < 60 ? `${s}s` : `${Math.floor(s / 60)}m ${s % 60}s`;  // 2m 32s
const items = (menu: HTMLElement) => [...menu.querySelectorAll<HTMLElement>("[role^=menuitem]:not(:disabled)")];
const menuKeys = (e: React.KeyboardEvent<HTMLElement>) => {  // arrows, Home/End move between items
  const it = items(e.currentTarget), i = it.indexOf(document.activeElement as HTMLElement);
  const n = ({ ArrowDown: i + 1, ArrowUp: i - 1, Home: 0, End: it.length - 1 } as Record<string, number>)[e.key];
  if (n != null) { e.preventDefault(); it[(n + it.length) % it.length].focus(); }
};
const CMDS: Record<string, string> = { "/compact": "Summarize older turns to free context", "/clear": "Delete this chat's turns and start a new one" };

type Props = {
  ml?: ModelList; onSaved: () => void; refresh: () => Promise<unknown>; onOpen: (id: string) => void;  // the model list outside Local (the header chip switches it); a selection is a settings save
  s: Status; hidden: boolean; lanHost: string; files: FileItem[]; chat: string; project: string | null; onProject: (p: string | null) => void; pairs: Pair[]; live: Live | null; running: boolean; msg: string; think: boolean; onThink: (v: boolean) => void;
  draft: string; onDraft: (v: string) => void; onSubmit: () => void; onEnter: () => void; onAnswerNow: () => void; choose: (it: Item, v: string) => void;
  queue: Queued[]; onUnqueue: (q: Queued) => void; onRetry: () => void; onFile: (name: string, url: string) => void;
  metrics: Metrics | null; onClear: () => void; onUndo: (project: string, ref: string) => void; busy: string | null; sideOpen: boolean; onSide: () => void; railOpen: boolean; onRail: () => void;  // busy: a non-run job in progress (/compact), shown in the status line
};

// 👍/👎 on a saved answer: clicking the chosen one again clears it; recall ranks rated turns up or down
function Rate({ turn, rating }: { turn: number; rating?: number }) {
  const [r, setR] = useState(rating ?? 0);
  const set = (v: number) => { const n = r === v ? 0 : v; setR(n); post("/api/rate", { turn, rating: n }).catch(() => setR(r)); };
  return <>{([[1, "Good answer", ThumbUp], [-1, "Bad answer", ThumbDown]] as const).map(([v, label, Ic]) =>
    <button key={v} className={"iconbtn iconbtn-s" + (r === v ? " is-on" : "")} type="button" aria-label={label} {...tip(label)} aria-pressed={r === v}
      onClick={() => set(v)}><Ic className="ic" /></button>)}</>;
}

// two-click Text danger button (Clear, Undo): the first click arms it for 3 s and asks `ask`, the second runs onGo
function Arm({ Icon, label, ask, title, onGo }: { Icon: typeof Undo; label: string; ask: string; title: string; onGo: () => void }) {
  const [armed, setArmed] = useState(false);
  return <button className={"arm" + (armed ? " is-armed" : "")} type="button" {...tip(title)}
    onBlur={() => setArmed(false)} onClick={() => armed ? (setArmed(false), onGo()) : (setArmed(true), setTimeout(() => setArmed(false), 3000))}>
    <Icon className="ic-s" /><SwapText text={armed ? ask : label} /></button>;
}

const thinkOpen = new Map<string, boolean>();  // ponytail: in-memory, lost on reload; keyed chat|question|nth thought so the saved turn reopens as its live block was
function Think({ it, busy, id }: { it: Item; busy: boolean; id: string }) {
  const [o, setS] = useState(() => thinkOpen.get(id)), setO = (v: boolean) => { thinkOpen.set(id, v); setS(v); };
  const body = useRef<HTMLDivElement>(null), up = useRef(false);  // up: the user scrolled the body away from its end
  const open = o ?? !!it.open;
  useEffect(() => { if (it.open && o === undefined) setO(true); }, [it.open]);  // a live block opens with its stream and stays as it is when the stream ends: only the user closes it
  useEffect(() => { if (body.current && !up.current) body.current.scrollTop = body.current.scrollHeight; }, [it.text]);  // follows the stream
  return <div className={"think" + (open ? " is-open" : "") + (busy ? " is-live" : "")}>
    <button className="think-h" type="button" aria-expanded={open} onClick={() => setO(!open)}>
      <Lightbulb className="ic-s think-ic" /><span className="think-l">{busy ? "Thinking" : "Thought"}</span><Chevron className="chev" />
    </button>
    <div className="acc"><div className="acc-in" inert={!open}><div ref={body} className="think-b" onScroll={e => { const p = e.currentTarget; up.current = p.scrollHeight - p.scrollTop - p.clientHeight > 30; }}>{it.text}{busy && <span className="caret" aria-hidden />}</div></div></div>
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
  return <div className="ask" role="group" aria-labelledby={id}>
    {!it.chosen && <span className="sr" role="alert">Approval needed: {it.text.split("\n")[0]}</span>}
    <div className="ask-t"><Shield className="ic-s" /><span id={id}>Allow this?</span><span className="muted ask-w" title={head}>{head}</span></div>
    <pre className="code"><code>{body || head}</code></pre>
    {it.chosen ? <span className="tag tag-ok">{it.chosen}</span> :
      <div className="ask-a">
        <button ref={first} type="button" className="primary" title={onceLabel} onClick={() => choose(it, once)}>{onceLabel}</button>
        {!!always.length && <>
          <button type="button" className="secondary" aria-haspopup="menu" popoverTarget={id + "m"} style={{ anchorName: a } as CSSProperties}>Always allow<Chevron className="chev" /></button>
          <div id={id + "m"} popover="auto" className="menu ask-menu" role="menu" aria-label="Always allow" style={{ positionAnchor: a } as CSSProperties} onKeyDown={menuKeys}
            onToggle={e => { if (e.newState === "open") items(e.currentTarget)[0]?.focus(); }}>
            {always.map(([v, label]) => <button key={v} type="button" role="menuitem" className="cm-i" title={label} onClick={() => choose(it, v)}>{short(label)}</button>)}
          </div></>}
        {more.filter(([v]) => v === "deny").map(([v, label]) => <button key={v} type="button" className="rm" title={label} onClick={() => choose(it, v)}>{label}</button>)}
      </div>}
  </div>;
}

// a saved answer to an approval card: static, no buttons
function Done({ it }: { it: Item }) {
  const no = it.choice === "deny";
  const done = it.label!.replace(/^(Always a|A)llow /, "$1llowed ");  // past tense: "Allow once" -> "Allowed once"
  return <div className={"appr" + (no ? " is-deny" : "")}><Shield className="ic-s" /><span>{no ? "Denied" : done}</span><span className="muted" title={it.at}>{it.at?.slice(11, 16)}</span></div>;
}

// a diff as lines with new-side numbers (removed lines get none); link turns the header path into a link
export function DiffView({ text, path, link }: { text: string; path: string; link?: (l: string) => ReactNode }) {
  let n = 0;
  return <div className="cv">
    <div className="cv-h"><span title={path}>{link ? link("+++ " + path) : path}</span><CopyBtn text={text} label="Copy diff" /></div>
    <div className="cv-b">{diffBody(text).map((l, j) => {
      const num = l[0] === "-" ? "" : ++n;
      return <div key={j} className={"cl" + (l[0] === "+" ? " add" : l[0] === "-" ? " del" : "")}>
        <span className="cl-n">{num}</span><span className="cl-t">{l}</span></div>;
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
    <button className="step-h" type="button" aria-expanded={o} title={diff ? path : it.text} onClick={() => setO(!o)}>
      {live && <span className="spin" aria-hidden />}
      <span className="sig"><span className="sig-n">{name}</span><span className="sig-p">(</span><span className="sig-a">{args}</span><span className="sig-p">)</span></span>
      {!!adds && <span className="n-add">+{adds}</span>}
      {!!dels && <span className="n-del">-{dels}</span>}
      <Chevron className="chev" />
    </button>
    {it.draft != null && it.out == null && <div className="step-b"><pre ref={pre} className="io-p" onScroll={e => { const p = e.currentTarget; up.current = p.scrollHeight - p.scrollTop - p.clientHeight > 30; }}>{it.draft}</pre></div>}
    <div className="acc"><div className="acc-in" inert={!o}><div className="step-b">
      {gone ? <pre className="io-p">{it.text}</pre> : diff ? <DiffView text={it.text} path={path} link={link} /> : it.out != null && <>
        <div className="io-l">Result</div>
        <pre className="io-p">{lines(it.out, link)}</pre>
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
  const names = new Map<string, number>();
  tools.forEach(t => { const k = split(t.text)[0]; names.set(k, (names.get(k) ?? 0) + 1); });
  const [adds, dels] = items.filter(i => i.type === "diff").map(i => diffStat(i.text)).reduce(([a, d], [x, y]) => [a + x, d + y], [0, 0]);
  const [sn, sa] = spin ? split(last.text) : [];  // running call's signature, same split() as Step's .sig
  return <div className={"grp" + (open ? " is-open" : "") + (pending ? " is-wait" : "") + (spin ? " is-run" : "")}>
    <button className="grp-h" type="button" aria-expanded={open} onClick={() => setO(!open)}>
      <Bolt className="ic-s grp-ic" />
      <span className="grp-s">
        {spin ? <span className="grp-n">{`${sn}(${sa})`}</span> : <>
          <span className="grp-c">{tools.length} tool call{tools.length === 1 ? "" : "s"}</span>
          <span className="grp-n">{[...names].map(([k, c]) => c > 1 ? `${k} ×${c}` : k).join(" · ")}</span>
        </>}
      </span>
      {pending && <span className="wait-chip"><span className="dot" aria-hidden /><span>needs approval</span></span>}
      {!!adds && <span className="n-add">+{adds}</span>}
      {!!dels && <span className="n-del">-{dels}</span>}
      <Chevron className="chev" />
    </button>
    <div className="acc"><div className="acc-in" inert={!open}><div className="steps">
      {items.map((it, j) => isStep(it) && items[j + 1]?.type === "confirm" && !items[j + 1].chosen ? null  // the waiting card shows this call already
        : it.type === "confirm"
        ? <Ask key={j} it={it} choose={choose} />
        : it.type === "approval" ? <Done key={j} it={it} />
        : <Step key={j} it={it} link={link} live={spin && it === last} />)}
    </div></div></div>
  </div>;
}

// one assistant turn's trace; running = this is the live run (spinners, caret), retry = offered after a failed or stopped run
// a finished run's long ladder of thoughts and plain tool calls (no approvals or diffs) folds into one line that opens to the same list
function Steps({ secs, children }: { secs: Item[][]; children: ReactNode }) {
  const [open, setOpen] = useState(false);
  const tools = secs.flat().filter(isStep), thoughts = secs.filter(s => s[0].type === "reasoning").length;
  const names = [...new Set(tools.map(t => split(t.text)[0]))].join(" · ");
  return <div className={"grp" + (open ? " is-open" : "")}>
    <button className="grp-h" type="button" aria-expanded={open} onClick={() => setOpen(!open)}>
      <Bolt className="ic-s grp-ic" />
      <span className="grp-s"><span className="grp-c">{tools.length} tool call{tools.length === 1 ? "" : "s"} · {thoughts} thought{thoughts === 1 ? "" : "s"}</span><span className="grp-n">{names}</span></span>
      <Chevron className="chev" />
    </button>
    <div className="acc"><div className="acc-in" inert={!open}><div className="ai">{children}</div></div></div>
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
  return hosts.size ? <div className="srcs" onClick={openLink}><span>Sources</span>{[...hosts].map(([h, u]) => <a key={h} className="mlink" href={u} target="_blank" rel="noopener">{h}</a>)}</div> : null;
}

function Ai({ id, items, running, retry, fix, undo, link, choose }: { id: string; items: Item[]; running: boolean; retry?: () => void; fix: string; undo?: Props["onUndo"]; link: (l: string) => ReactNode; choose: (it: Item, v: string) => void }) {
  const plain = (sec: Item[]) => sec[0].type === "reasoning" || sec.every(isStep);
  const runs: Item[][][] = [];  // consecutive plain sections share a run; anything else stands alone
  for (const sec of sections(items)) {
    const last = runs[runs.length - 1];
    if (plain(sec) && last && plain(last[0])) last.push(sec); else runs.push([sec]);
  }
  return <>{runs.map((run, r) => {
    if (run.length < 4) return run.map((sec, j) => <Fragment key={r + "-" + j}>{one(sec, j)}</Fragment>);
    const k = running && r === runs.length - 1 ? run.length - 2 : run.length;  // live: the newest two steps stay in view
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
    if (it.type === "error") return <div key={j} className="err-l" role="alert"><Warn className="ic-s" /><span><b>{it.text}</b> This turn wasn't saved. {fix}</span>{retry && <button className="btn-s" type="button" onClick={retry}>Retry</button>}</div>;
    if (it.type === "stopped") return <div key={j} className="err-l"><span>Stopped. Retry asks the same question again.</span>{retry && <button className="btn-s" type="button" onClick={retry}>Retry</button>}</div>;
    if (it.type === "inject") return <div key={j} className="u-wrap"><div className="u is-q">{it.text}</div></div>;
    const m = undo && /^checkpoint (refs\/agent\/\S+) in (.+?) \(undo:/.exec(it.text);  // a write's checkpoint line gets an Undo, offered only while no run is active
    return <div key={j} className={"ai-nar" + (it.type === "warn" ? " is-warn" : "")}>{it.text} {m && <Arm Icon={Undo} label="Undo" ask="Restore files?" title="Restore the project's files to this checkpoint" onGo={() => undo(m[2], m[1])} />}</div>;
  }
}

export default function Chat({ ml, onSaved, refresh, onOpen, s, hidden, lanHost, files, chat, project, onProject, pairs, live, running, msg, think, onThink, draft, onDraft, onSubmit, onEnter, onAnswerNow, choose, queue, onUnqueue, onRetry, onFile, metrics, onClear, onUndo, busy, sideOpen, onSide, railOpen, onRail }: Props) {
  const local = s.mode === "local";
  const link = (l: string) => linkLine(l, s.roots, onFile);
  const [asked, setAsked] = useState(false);  // Answer now was pressed for this run
  useEffect(() => setAsked(false), [running, live?.chat, live?.task]);  // a new run (even a queued one starting at once) resets it
  const [pickOpen, setPickOpen] = useState(false);  // the composer's project chip menu (mirrors the popover, for aria-expanded)
  const dir = project ?? s.roots.out;  // where the agent works: the project, else out/
  const pickRef = useRef<HTMLDivElement>(null), chipRef = useRef<HTMLButtonElement>(null);
  const launch = useLaunch(s, refresh), sx = { up: s.searxng === "up", busy: !!launch.pend?.startsWith("sx:") };  // the SearXNG row in the model menu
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
  const [modelOpen, setModelOpen] = useState(false), modelRef = useRef<HTMLDivElement>(null), modeRef = useRef<HTMLButtonElement>(null);  // the header chip's model menu (LAN and Remote)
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
  const PopIcon = at ? File : Terminal;

  const modeLabel = [  // "Local · qwen4b", "LAN · host · model", "Remote · Gemini · model"; what isn't known yet is left out
    ...s.mode === "local" ? ["Local", s.running ? s.running.split(/[\\/]/).pop()!.replace(/^run_|\.sh$/g, "") : "no model running"]
      : s.mode === "lan" ? ["LAN", lanHost, s.model] : ["Remote", s.provider && s.provider !== "lan" && PROVIDER[s.provider].name, s.model],
  ].filter(Boolean).join(" · ");
  const metricsHead = metrics && [
    dur(Math.round((Date.now() - metrics.t0) / 1000)), `${(metrics.gen ?? 0).toLocaleString()} tokens`, metrics.phase,
  ].join(" · ");
  const metricsTail = metrics && [
    metrics.model, !!metrics.steps && `step ${metrics.step}/${metrics.steps}`,  // no cap (null) or 0: no step item at all
    metrics.ctx != null && `${s.mode === "local" ? "" : "≈"}${metrics.ctx.toLocaleString()} / ${metrics.n_ctx.toLocaleString()} ctx`,  // estimated outside Local
    metrics.tps != null && `${metrics.tps} t/s`,
  ].filter(Boolean).join(" · ");

  return (
    <main className="main" hidden={hidden} onDragEnter={() => { depth.current++; setDragging(true); }} onDragOver={e => e.preventDefault()}
      onDragLeave={() => { if (--depth.current === 0) setDragging(false); }} onDrop={drop}>
      <header className="top">
        <IconButton label="Menu" className="top-menu iconbtn-s" aria-expanded={sideOpen} onClick={onSide}><Sidebar /></IconButton>
        <div className="top-t">
          {renaming ? <RenameInput title={title!} onDone={rename} /> : <h1 className="ttl">{title ?? "New chat"}</h1>}
          <div className="sub"><Folder className="ic-s" /> <span title={project ?? undefined}>{project ?? "No project"}</span> · {pairs.length ? `${pairs.length} question${pairs.length === 1 ? "" : "s"}` : "Empty conversation"}</div>
        </div>
        <button ref={modeRef} className="mode pk" type="button" {...tip(local ? "Start or stop a model" : "Switch model")} disabled={!local && running}
          popoverTarget="model-menu" aria-haspopup="menu" aria-expanded={modelOpen}>
          <span className={s.health === "ready" ? "is-running" : s.health === "loading" ? "is-loading" : ""}><span className="dot" aria-hidden /></span>
          {s.mode === "remote" && <Cloud className="ic-s" />}
          <span className="mode-t">{modeLabel}</span><Chevron className="chev" />
        </button>
        <div ref={modelRef} id="model-menu" popover="auto" className="menu mode-menu" role="menu" aria-label="Model" onKeyDown={menuKeys}
          onBlur={e => { if (!e.currentTarget.contains(e.relatedTarget as Node) && e.relatedTarget !== modeRef.current) e.currentTarget.hidePopover(); }}
          onToggle={e => { setModelOpen(e.newState === "open"); if (e.newState === "open") (e.currentTarget.querySelector<HTMLElement>("[aria-checked=true]") ?? items(e.currentTarget)[0])?.focus(); }}>
          <div className="menu-label" role="presentation">{s.mode === "lan" ? "LAN" : local ? "Local" : "Remote"}</div>
          {s.mode === "remote" && <p className="menu-note">Code and files you send leave this PC</p>}
          {local ? <>
            {s.models.map(m => {
              const on = m === s.running, busy = launch.pend === (on ? "stop" : "start:" + m);
              return <button key={m} type="button" role="menuitem" className="cm-i" title={m} disabled={busy || (!on && (s.health !== "stopped" || !!launch.pend))} onClick={() => on ? launch.stop() : launch.start(m)}>
                <span className="mono">{base(m)}</span><span className={on ? "cm-bad" : "cm-ok"}><SwapText text={busy ? (on ? "Stopping…" : "Starting…") : on ? "Stop" : "Start"} /></span></button>;
            })}
            {!s.models.length && <p className="menu-note">No .sh launchers found in llama/</p>}
            {launch.stray && <button type="button" role="menuitem" className="cm-i" disabled={launch.pend === "stop"} onClick={launch.stop}><span>Model not from this list</span><span className="cm-bad">Stop</span></button>}
            {launch.err && !launch.errKey.startsWith("sx:") && <p className="menu-note error" role="alert">{launch.err}</p>}
          </> : ml?.mode !== s.mode ? <button type="button" role="menuitem" className="cm-i" disabled>Loading…</button> : ml.error ? <p className="menu-note">{ml.error.startsWith("LAN_URL is not set") ? "No server URL yet" : ml.error}</p>
            : ml.models.map(m => {
              const need = s.mode === "lan" && m.context == null;  // a LAN model needs its context window first (Settings > Model)
              return <button key={m.id} type="button" role="menuitemradio" aria-checked={m.id === s.model} className="cm-i" onClick={() => need ? (modelRef.current!.hidePopover(), openSettings("model")) : pickModelId(m.id)}>
                <span><span className="mono">{m.id}</span>{m.key_missing && <small className="flag"> key missing</small>}{need && <small className="flag"> needs context</small>}</span>{m.id === s.model && <Check className="ic-s" />}
              </button>;
            })}
          {ml?.mode === s.mode && !ml.error && !ml.models.length && <p className="menu-note">{s.mode === "lan" ? "The server lists no models" : "No models in your list"}</p>}
          <hr className="cm-sep" />
          <div className="menu-label" role="presentation">Search</div>
          <button type="button" role="menuitem" className="cm-i" disabled={sx.busy} title="The local SearXNG that web_search uses (Docker)" onClick={() => launch.searx(!sx.up)}>
            <span className="live"><span className={sx.up ? "is-running" : ""}><span className="dot" aria-hidden /></span>Search engine · {sx.up ? "up" : "stopped"}</span>
            <span className={sx.up ? "cm-bad" : "cm-ok"}><SwapText text={sx.busy ? (sx.up ? "Stopping…" : "Starting…") : sx.up ? "Stop" : "Start"} /></span></button>
          {launch.errKey.startsWith("sx:") && <p className="menu-note error" role="alert">{launch.err}</p>}
          <hr className="cm-sep" />
          <button type="button" role="menuitem" className="cm-i" onClick={() => { modelRef.current!.hidePopover(); openSettings("model"); }}><span>Model settings</span></button>
        </div>
        {s.last_error && <span className="mode-err" role="status" title={s.last_error}>{s.last_error}</span>}  {/* the newest provider error, until the next success */}
        {(saved || canClear) && <IconButton label="Chat actions" className="top-more iconbtn-s" popoverTarget="chat-menu" aria-haspopup="menu"><More /></IconButton>}
        <div ref={menuRef} id="chat-menu" popover="auto" className="menu chat-menu" role="menu" aria-label="Chat actions" onKeyDown={menuKeys}
          onToggle={e => { setArmed(false); if (e.newState === "open") items(e.currentTarget)[0]?.focus(); }}>
          {saved && <button type="button" role="menuitem" className="cm-i" onClick={go(() => setRenaming(true))}><span>Rename</span></button>}
          {saved && <button type="button" role="menuitem" className="cm-i" onClick={go(fork)}><span>Fork</span></button>}
          {saved && canClear && <hr className="cm-sep" />}
          {canClear && <button type="button" role="menuitem" className="cm-i is-bad" title="Delete every turn of this chat and start a new one" onClick={() => armed ? go(onClear)() : setArmed(true)}>
            <SwapText text={armed ? "Click again to clear" : "Clear chat"} /></button>}
        </div>
        <IconButton label="Activity" className="top-act iconbtn-s" aria-expanded={railOpen} aria-controls="rail" onClick={onRail}><Terminal /></IconButton>
      </header>

      <div className="msgs" ref={conv} onScroll={onScroll} {...userScroll}>
        <div key={chat} className="thread">
          {!pairs.length && !live && <div className="empty">
            <h2><Terminal className="ic" />What should we work on?</h2>
            <p>Type <kbd>@</kbd> to tag a workspace file, <kbd>/</kbd> for commands, or drop text files anywhere here.</p>
          </div>}

          {pairs.map((p, i) => <Fragment key={p.id ?? i}>
            <div className="u-wrap"><div className="u">{p.question}</div></div>
            <article className="ai">
              <Ai id={chat + "|" + p.question} items={trace(p)} running={false} fix="" undo={running ? undefined : onUndo} link={link} choose={choose} />
              <div className="md"><Md text={p.answer} file={fileUrl} /></div>
              <Sources items={trace(p)} />
              <div className="acts"><CopyBtn text={p.answer} label="Copy answer" />{p.id != null && <Rate turn={p.id} rating={p.rating} />}</div>
            </article>
          </Fragment>)}

          {live && <Fragment>
            <div className="u-wrap"><div className="u">{live.task}</div></div>
            <article className="ai">
              <Ai id={live.chat + "|" + live.task} items={live.items} running={running} fix={s.health === "ready" ? "Check the model and your connection, then retry." : "Start or pick a model from the header chip, then retry."} retry={running ? undefined : onRetry} undo={running ? undefined : onUndo} link={link} choose={choose} />
            </article>
          </Fragment>}

          {queue.map((q, i) => <div key={i} className="q-row"><span>{q.text}</span>
            <button className="iconbtn iconbtn-s dng" type="button" aria-label="Remove from queue" {...tip("Remove")} onClick={() => onUnqueue(q)}><X /></button>
          </div>)}
        </div>
      </div>

      <div className="composer">
        <button className={"jump" + (away ? " is-shown" : "")} type="button" aria-label="Jump to latest" aria-hidden={!away} inert={!away}
          onClick={() => { stick.current = true; setAway(false); setUnseen(false); conv.current!.scrollTop = conv.current!.scrollHeight; }}>{/* instant: a smooth scroll aims at the old bottom and drifts back up while text streams in */}
          <ArrowDown />{unseen && <span className="jump-dot" aria-hidden />}
        </button>
        <span className="sr" role="status">{running ? "Working…" : msg}</span>  {/* announces transitions only, not the per-second ticker */}
        {metrics && <div className="status"><span className="spin" aria-hidden />{metricsHead}<span className="dim"> · {metricsTail}</span></div>}
        {s.mode === "local" && s.gpu.spill && <div className="status is-warn" role="status">{spillMsg(s)}</div>}
        {!metrics && busy && <div className="status" role="status"><span className="spin" aria-hidden />{busy}</div>}
        <div className="box">
          <AnimatePresence>{popOpen && <m.div className="pop" id="composer-pop" role="listbox" aria-label={at ? "Files" : "Commands"}
            initial={{ opacity: 0, scale: 0.97 }} animate={{ opacity: 1, scale: 1, transition: MENU }} exit={{ opacity: 0, scale: 0.97, transition: CLOSE }}>
            <div className="menu-label" aria-hidden>{at ? "Files" : "Commands"}</div>
            {list.map((it, i) => <button key={it.key} id={"pop-" + i} role="option" aria-selected={i === hi} tabIndex={-1} type="button" className={"pop-i" + (i === hi ? " is-hl" : "")}
              onMouseDown={e => { e.preventDefault(); it.pick(); }} onMouseEnter={() => setHi(i)}>
              <PopIcon className="ic-s" /><span className="pop-l">{it.label}</span><span className="pop-d">{it.desc}</span>
            </button>)}
          </m.div>}</AnimatePresence>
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
            <label className="iconbtn iconbtn-s attach" title="Attach files">
              <Paperclip />
              <input className="sr" type="file" multiple aria-label="Attach files"
                onChange={e => { const files = [...e.target.files!]; e.target.value = ""; upload(files); }} />
            </label>
            <button ref={chipRef} className="proj-chip pk pk-s" type="button" aria-haspopup="menu" aria-expanded={pickOpen} disabled={running} title={dir}
              aria-label={`Working folder: ${dir}. Change project`} popoverTarget="proj-menu"><Folder className="ic-s" />
              <span className="pc-n">{base(dir)}</span><Chevron className="chev" /></button>
            <div ref={pickRef} id="proj-menu" popover="auto" className="menu proj-menu" role="menu" aria-label="Project" onKeyDown={menuKeys}
              onBlur={e => { if (!e.currentTarget.contains(e.relatedTarget as Node) && e.relatedTarget !== chipRef.current) e.currentTarget.hidePopover(); }}  // Tab out closes it
              onToggle={e => { setPickOpen(e.newState === "open"); if (e.newState === "open") items(e.currentTarget)[s.projects.findIndex(p => p.path === project) + 1]?.focus(); }}>
              <button type="button" role="menuitem" className="cm-i" onClick={() => pickProject(null)}><span>No project</span>{!project && <Check className="ic-s" />}</button>
              {s.projects.map(p => <button key={p.path} type="button" role="menuitem" className="cm-i" title={p.path} onClick={() => pickProject(p.path)}>
                <span><span className="mono">{base(p.path)}</span>{p.trusted ? <small> trusted</small> : p.writable && <small> writable</small>}</span>{project === p.path && <Check className="ic-s" />}
              </button>)}
              <hr className="cm-sep" />
              <button type="button" role="menuitem" className="cm-i" onClick={() => { pickRef.current!.hidePopover(); openOS(project ? "/local/" + project.slice(s.roots.local.length + 1).split("/").map(encodeURIComponent).join("/") : "/out/"); }}><span>Open in Explorer</span></button>
            </div>
            <label className="sw-l"><Switch checked={think} onChange={onThink} {...tip("Model reasons before each step: better on tricky tasks, much slower")} />Think</label>
            {s.health !== "ready" && <span className={"nomodel" + (s.health === "not set up" ? " is-setup" : "")}><span className="dot" aria-hidden />{s.mode !== "local" && s.health === "not set up" ? <button type="button" onClick={() => openSettings("model")}>Set up a model</button>
              : s.health === "stopped" && s.mode !== "local" ? "Can't reach the LAN server"
              : s.health === "stopped" ? <button type="button" onClick={() => modeRef.current!.click()}>Start model</button>
              : "Model " + s.health}</span>}
            {!metrics && <span className="muted foot-msg" title={msg}>{msg}</span>}  {/* the live metrics line above covers a running turn; msg only shows the final status */}
            {running && <button type="button" className="secondary" disabled={asked} onClick={() => { setAsked(true); onAnswerNow(); }}
              {...tip("Stop calling tools and write the final answer now", asked)}><SwapText text={asked ? "Answering…" : "Answer now"} /></button>}
            <button className={"run" + (running ? " stop" : "")} type="button" {...tip(running ? "Stop (Esc)" : undefined, !chat)} disabled={!chat || (!running && s.health !== "ready")} onClick={onSubmit}>
              <IconSwap on={running} a={<ArrowUp className="ic-s" />} b={<Stop className="ic-s" />} /><SwapText text={running ? "Stop" : "Run"} />
            </button>
          </div>
        </div>
      </div>

      {dragging && <div className="drop" aria-hidden><div className="drop-in">
        <span className="drop-ic"><Upload /></span><b>Drop to attach</b><span>Text files are saved to out/attachments.</span>
      </div></div>}
    </main>
  );
}
