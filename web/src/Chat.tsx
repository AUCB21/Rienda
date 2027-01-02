import "./chat.css";
import { FormEvent, Fragment, memo, ReactNode, RefObject, TouchEvent as RTouchEvent, useCallback, useEffect, useId, useLayoutEffect, useMemo, useRef, useState } from "react";
import { ArrowDown, ArrowUp, Bolt, Check, Chevron, Cloud, CopyBtn, File, Folder, More, Paperclip, Pencil, Plus, Shield, Sidebar, SidebarRight, Lightbulb, Stop, Terminal, ThumbDown, ThumbUp, Undo, Upload, Warn, X } from "./Dialog";
import { flushSync } from "react-dom";
import { Cause } from "./Cause";
import type { Slot } from "./runSession";
import { addProject, ago, base, modelName, dur, forkChat, get, localUrl, nearStop, rootUrl, tidy, toast, FileItem, ModelList, openOS, post, renameChat, useLaunch, Item, Live, Pair, Queued, RouteDecision, Status, when } from "./api";
import { chatRoute, openSettings, settingsTo, useHash } from "./route";
import { Md, openLink } from "./md";
import { isDelete, parsePatch, patchPath, patchStat } from "./patch.ts";
import { askMeta, askOptions, askParts, Block, blocks, commandArgs, draftFileSpans, label, parts, turn } from "./thread.ts";
import { Button, DiffNums, REDUCED_MOTION, IconButton, IconSwap, items, Menu, RenameInput, SwapText, Switch, tip, useStable } from "./ui";

// a "wrote N chars to <path>", "edited <path>: ..." or "+++ <path>" line whose path is under a served root -> a clickable preview link (a deleted file has nothing to open)
const linkLine = (l: string, s: Status, open: (name: string, url: string) => void, scratch: string): ReactNode => {
  const m = /^(wrote \d+ chars to |edited |\+\+\+ )(.+?)(: replaced .*)?$/.exec(l), f = m && rootUrl(m[2], s);
  return f ? <>{m[1]}<a onClick={() => open(...f)}>{tidy(m[2], scratch)}</a>{m[3]}</> : l;
};
// render multi-line tool output / diff text, linkifying any file-path line
const lines = (text: string, link: (l: string) => ReactNode) =>
  text.split("\n").map((l, i) => <span key={i}>{link(l)}{"\n"}</span>);

const CMDS: Record<string, string> = { "/compact": "Summarize older turns to free context", "/clear": "Delete this chat's turns and start a new one" };

type Props = {
  ml?: ModelList; onSaved: () => void; refresh: () => Promise<unknown>; onOpen: (id: string) => void;  // the model list outside Local (the composer's picker switches it); a selection is a settings save
  since?: number; s: Status; hidden: boolean; files: FileItem[]; chat: string; project: string | null; onProject: (p: string | null) => void; pairs: Pair[]; live: Live | null; running: boolean; elsewhere: boolean; slot: Slot | null; think: boolean; onThink: (v: boolean) => void;
  draft: string; onDraft: (v: string) => void; onSubmit: (text?: string) => void; onEnter: () => void; onAnswerNow: () => void; choose: (it: Item, v: string, feedback?: string) => void;
  queue: Queued[]; onUnqueue: (q: Queued) => void; onRetry: () => void; onFile: (name: string, url: string) => void;
  onClear: () => void; onUndo: (project: string, ref: string) => void; onEdit: (turnId: number, text: string) => void; busy: { text: string; cmd?: string } | null;
  handoff: { chat: string; task: string; decision: RouteDecision } | null; onHandoffAccept: () => void; onHandoffStay: () => void;
  sideOpen: boolean; onSide: () => void; railOpen: boolean; onRail: () => void;  // busy: a non-run job in progress (/compact, routing/handoff)
};

// 👍/👎 on a saved answer: clicking the chosen one again clears it; recall ranks rated turns up or down
function Rate({ turn, rating }: { turn: number; rating?: number }) {
  const [r, setR] = useState(rating ?? 0);
  const set = (v: number) => { const n = r === v ? 0 : v; setR(n); post("/api/rate", { turn, rating: n }).catch((e: Error) => { setR(r); toast("rating failed: " + e.message); }); };
  return <>{([[1, "Good answer", ThumbUp], [-1, "Bad answer", ThumbDown]] as const).map(([v, label, Ic]) =>
    <button key={v} className={"iconbtn" + (r === v ? " is-on" : "")} type="button" aria-label={label} {...tip(label)} aria-pressed={r === v}
      onClick={() => set(v)}><Ic className="ic" /></button>)}</>;
}

const kept = new Map<string, boolean>();  // ponytail: in-memory, lost on reload; keyed chat|question|block so the saved turn reopens as its live block was
// a block that opens while it is live and stays as it is when the run ends: only the user closes it
function useKept(id: string, live: boolean): [boolean, (v: boolean) => void] {
  const [o, setS] = useState(() => kept.get(id)), setO = (v: boolean) => { kept.set(id, v); setS(v); };
  useEffect(() => { if (live && o === undefined) setO(true); }, [live]);
  return [o ?? live, setO];
}
const Think = memo(function Think({ it, busy, current, id }: { it: Item; busy: boolean; current: boolean; id: string }) {
  const [picked, setPicked] = useState(() => kept.get(id)), open = picked ?? current, setO = (v: boolean) => { kept.set(id, v); setPicked(v); };
  const body = useRef<HTMLDivElement>(null), up = useRef(false);  // up: the user scrolled the body away from its end
  useEffect(() => { if (body.current && !up.current) body.current.scrollTop = body.current.scrollHeight; }, [it.text]);  // follows the stream
  return <div className={"think" + (open ? " is-open" : "") + (busy ? " is-live" : "")}>
    <button className="ri" type="button" aria-expanded={open} onClick={() => setO(!open)}>
      <Lightbulb className="ic-s" /><span className={"think-l" + (busy ? " shine" : "")}>{busy ? "Thinking" : "Thought"}</span><Chevron className="chev" />
    </button>
    <div className="acc"><div className="acc-in" inert={!open}><div ref={body} className="think-b" onScroll={e => { const p = e.currentTarget; up.current = p.scrollHeight - p.scrollTop - p.clientHeight > 30; }}>{it.text}{busy && <span className="caret" aria-hidden />}</div></div></div>
  </div>;
});

const Ask = memo(function Ask({ it, choose }: { it: Item; choose: (it: Item, v: string, feedback?: string) => void }) {
  const first = useRef<HTMLButtonElement>(null), inp = useRef<HTMLInputElement>(null), steerRef = useRef<HTMLInputElement>(null), id = useId();
  const [reply, setReply] = useState(""), [sel, setSel] = useState(0);
  const card = useRef<HTMLDivElement>(null);
  const meta = useMemo(() => it.question ? null : askMeta(it.text), [it.question, it.text]);
  const opts = useMemo(() => it.question || !it.options ? [] : askOptions(it.options, !!meta?.shell), [it.question, it.options, meta?.shell]);
  const denyOn = !it.question && opts[sel]?.id === "deny";
  // a new approval or question comes into view and takes focus, unless the user is typing (composer, search) (then the role=alert text only announces it)
  useEffect(() => {
    card.current?.scrollIntoView({ block: "nearest" });
    if (!document.activeElement?.matches("input,textarea")) (it.question ? (first.current ?? inp.current) : card.current)?.focus({ preventScroll: true });
  }, []);
  useEffect(() => { if (denyOn) steerRef.current?.focus({ preventScroll: true }); }, [denyOn]);
  useEffect(() => {
    if (it.chosen || it.question || !opts.length) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.defaultPrevented || e.ctrlKey || e.metaKey || e.altKey) return;
      if (document.querySelector("dialog[open],.menu:popover-open")) return;
      const ae = document.activeElement as HTMLElement | null;
      if (ae && (ae.matches("input,textarea,select,[contenteditable]") || ae.isContentEditable)) return;
      if (e.key === "ArrowDown" || e.key === "j") { e.preventDefault(); setSel(i => (i + 1) % opts.length); }
      else if (e.key === "ArrowUp" || e.key === "k") { e.preventDefault(); setSel(i => (i - 1 + opts.length) % opts.length); }
      else if (/^[1-9]$/.test(e.key)) {
        const idx = Number(e.key) - 1;
        if (idx >= opts.length) return;
        e.preventDefault();
        setSel(idx);
        if (opts[idx].id !== "deny") choose(it, opts[idx].id);
      } else if (e.key === "Enter") {
        e.preventDefault();
        const chosen = opts[sel];
        if (!chosen) return;
        choose(it, chosen.id, chosen.id === "deny" ? reply.trim() || undefined : undefined);
      } else if (e.key === "Escape") {
        e.preventDefault();
        choose(it, "deny");
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [it, opts, sel, reply, choose]);
  if (it.chosen) return <Done text={it.text} label={it.chosen} deny={!it.question && it.chosen === it.options!.deny} question={it.question} />;
  if (it.question) {
    const qOpts = Object.entries(it.options ?? {});
    const send = (e: FormEvent) => { e.preventDefault(); const v = reply.trim(); if (v) choose(it, v); };
    return <div ref={card} className="panel ask" role="group" aria-labelledby={id}>
      <span className="sr" role="alert">Question: {it.text.split("\n")[0]}</span>
      <div className="ask-t"><span id={id}>Question</span></div>
      <div className="md"><Md text={it.text} /></div>
      {!!qOpts.length && <div className="ask-a is-opts">{qOpts.map(([v, label], i) =>
        <Button key={v} ref={i === 0 ? first : undefined} type="button" variant={i === 0 ? "primary" : undefined} onClick={() => choose(it, v)}>{label}</Button>)}</div>}
      <form className="ask-a" onSubmit={send}>
        <input ref={inp} type="text" value={reply} onChange={e => setReply(e.target.value)} placeholder="Type a reply…" aria-label="Reply" />
        <Button type="submit" variant={qOpts.length ? undefined : "primary"} disabled={!reply.trim()}>Reply</Button>
      </form>
    </div>;
  }
  const m = meta!;
  return <div ref={card} tabIndex={-1} className="panel ask is-perm" role="group" aria-labelledby={id}>
    <span className="sr" role="alert">Approval needed: {m.title}</span>
    <div className="ask-head">
      <span id={id} className="ask-title"><Bolt className="ic-s" />{m.title}</span>
      {m.cwd && <span className="ask-cwd" title={m.cwd}>{m.cwd}</span>}
    </div>
    <div className={"ask-cmd" + (m.shell ? " is-shell" : "")}>
      {m.shell && <span className="ask-ps" aria-hidden>$</span>}
      <code>{m.command}</code>
    </div>
    {m.why && <p className="ask-why">{m.why}</p>}
    <p className="ask-q">Do you want to proceed?</p>
    <div className="ask-list" role="listbox" aria-label="Permission options">
      {opts.map((opt, idx) => {
        const active = idx === sel;
        return <button key={opt.id} type="button" role="option" aria-selected={active} title={opt.raw}
          className={"ask-opt" + (active ? " is-on" : "")}
          onClick={() => { setSel(idx); if (opt.id !== "deny") choose(it, opt.id); }}>
          <span className="ask-opt-l">
            <span className="ask-cur" aria-hidden>{active ? "❯" : ""}</span>
            <span className="ask-idx" aria-hidden>{idx + 1}.</span>
            <span className="ask-lbl">{opt.label}</span>
          </span>
          {opt.hint && <span className="ask-hint">{opt.hint}</span>}
        </button>;
      })}
    </div>
    {denyOn && <form className="ask-steer" onSubmit={e => { e.preventDefault(); choose(it, "deny", reply.trim() || undefined); }}>
      <input ref={steerRef} type="text" className="ask-steer-in" value={reply} onChange={e => setReply(e.target.value)}
        placeholder="Type instruction for agent and press Enter…" aria-label="Instruction for agent"
        onKeyDown={e => {
          if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); steerRef.current?.blur(); card.current?.focus({ preventScroll: true }); }
          else if (e.key === "ArrowUp") { e.preventDefault(); e.stopPropagation(); setSel(i => (i - 1 + opts.length) % opts.length); card.current?.focus({ preventScroll: true }); }
          else if (e.key === "ArrowDown") { e.preventDefault(); e.stopPropagation(); setSel(i => (i + 1) % opts.length); card.current?.focus({ preventScroll: true }); }
        }} />
      <button type="submit" className="ask-steer-go">{reply.trim() ? "Steer" : "Deny"}</button>
    </form>}
  </div>;
});

const allowed = (label: string) => label.replace(/^(Always a|A)llow\b/, "$1llowed");  // past tense: "Allow once" -> "Allowed once"
// the one-line outcome of an approval or question card, live or saved: what was decided and the command or question (struck through when denied)
const Done = memo(function Done({ text, label, deny, at, question }: { text: string; label: string; deny: boolean; at?: string; question?: boolean }) {
  const { head, body } = askParts(text);
  const verb = question ? `Answered: ${label}` : deny ? "Denied" : allowed(label);
  return <div className={"decision" + (deny ? " is-deny" : "")}>{!question && <Shield className="ic-s" />}<span>{verb}</span>
    <span className="decision-text mono">{question ? head : body.replaceAll("\n", " ") || head}</span>{at && <span className="muted" title={at}>{at.slice(11, 16)}</span>}</div>;
});

// a diff as numbered lines (new-side numbers; removed lines get none), gaps between hunks folded; link turns the header path into a link
export const DiffView = memo(function DiffView({ text, path, link }: { text: string; path: string; link?: (l: string) => ReactNode }) {
  const rows = useMemo(() => parsePatch(text), [text]);
  return <div className="code">
    <div className="hbar mono"><span title={path}>{link ? link("+++ " + path) : path}</span><CopyBtn text={text} label="Copy diff" /></div>
    <div className="diff-body">{rows.map((r, j) => r.kind === "fold"
      ? <div key={j} className="diff-fold">{r.count} unchanged line{r.count > 1 ? "s" : ""}</div>
      : <div key={j} className={"diff-line" + (r.kind === "ctx" ? "" : " " + r.kind)}>
        <span className="diff-num">{r.n}</span><span className="diff-text">{(r.kind === "add" ? "+" : r.kind === "del" ? "-" : r.n === "" ? "" : " ") + r.text}</span></div>)}</div>
  </div>;
});

// one tool call as a row: what it did, its diff, and the thought that led to it (both inside, when opened)
// Accordion body mounts lazily on first open and stays mounted afterwards so close transitions stay smooth.
const Call = memo(function Call({ b, link, scratch }: { b: Extract<Block, { kind: "call" }>; link: (l: string) => ReactNode; scratch: string }) {
  const { it, diff, thought, allowed: ok, live } = b;
  const okText = ok && allowed(ok.label ?? ok.chosen!);
  const [o, setO] = useState(false);
  const [ever, setEver] = useState(false);
  const pre = useRef<HTMLPreElement>(null), up = useRef(false);  // up: the user scrolled the live draft away from its end
  useEffect(() => { if (pre.current && !up.current) pre.current.scrollTop = pre.current.scrollHeight; }, [it.draft]);
  const { verb, obj, mono, range } = useMemo(() => label(it, live), [it, live]);
  const why = ok && askParts(ok.text).why;
  const cmd = useMemo(() => { const c = commandArgs(it); return c && ok ? { ...c, command: askParts(ok.text).body } : c; }, [it, ok]);  // the approval holds the whole command, the call a cut one
  const gone = !!diff && isDelete(diff.text);  // delete_file emits "deleted <path>", no hunks
  const path = useMemo(() => diff ? patchPath(diff.text) : "", [diff]);
  const [adds, dels] = useMemo(() => diff ? (gone ? [0, 0] : patchStat(diff.text)) : [0, 0], [diff, gone]);
  const outLines = useMemo(() => ever && !diff && it.out != null ? lines(it.out, link) : null, [ever, diff, it.out, link]);
  const toggle = () => { if (!o && !ever) setEver(true); setO(!o); };
  return <div className={"step" + (o ? " is-open" : "")}>
    <button className="ri" type="button" aria-expanded={o} title={it.type === "diff" ? path : it.text} onClick={toggle}>
      {live ? <span className="spin" aria-hidden /> : (diff || it.out != null) && <Check className="step-ok" />}
      <span className={"call-sig" + (live ? " shine" : "")}>{verb && verb + " "}<span className={"call-o" + (mono ? " mono" : "")}>{tidy(obj, scratch)}</span>{range && <span className="call-r"> {range}</span>}</span>
      <DiffNums adds={adds} dels={dels} />
      {okText && <span className="step-allowed" role="img" aria-label={okText} {...tip(okText)}><Shield className="ic-s" /></span>}
      <Chevron className="chev" />
    </button>
    {it.draft != null && it.out == null && <div className="step-b"><pre ref={pre} className="code io" onScroll={e => { const p = e.currentTarget; up.current = p.scrollHeight - p.scrollTop - p.clientHeight > 30; }}>{it.draft}</pre></div>}
    <div className="acc"><div className="acc-in" inert={!o}>{ever && <div className="step-b">
      {thought && <div className="think-b">{thought.text}</div>}
      {okText && <div className="muted step-ok-t">{okText}{ok.at && ` at ${ok.at.slice(11, 16)}`}{why && `. ${why}`}</div>}
      {cmd && <>
        <div className="io-label">Command{cmd.cwd && <span className="muted mono"> · {tidy(cmd.cwd, scratch)}</span>}</div>
        <pre className="code io">{cmd.command}</pre>
      </>}
      {gone ? <pre className="code io">{diff.text}</pre> : diff ? <DiffView text={diff.text} path={path} link={link} /> : it.out != null && <>
        <div className="io-label">Result</div>
        <pre className="code io">{outLines}</pre>
      </>}
    </div>}</div></div>
  </div>;
}, (a, b) => a.b.it === b.b.it && a.b.diff === b.b.diff && a.b.thought === b.b.thought && a.b.allowed === b.b.allowed && a.b.live === b.b.live && a.link === b.link && a.scratch === b.scratch);

const sameBlock = (a: Block, b: Block): boolean => {
  if (a === b) return true;
  if (a.kind !== b.kind || a.key !== b.key) return false;
  if (a.kind === "call" && b.kind === "call") return a.it === b.it && a.diff === b.diff && a.thought === b.thought && a.allowed === b.allowed && a.live === b.live;
  if (a.kind === "think" && b.kind === "think") return a.it === b.it && a.nth === b.nth && a.busy === b.busy;
  if (a.kind === "item" && b.kind === "item") return a.it === b.it;
  if (a.kind === "fold" && b.kind === "fold") return a.head === b.head && a.live === b.live && a.current === b.current && a.doing === b.doing && a.adds === b.adds && a.dels === b.dels && sameBlocks(a.blocks, b.blocks);
  return false;
};
const sameBlocks = (a: Block[], b: Block[]): boolean => a === b || (a.length === b.length && a.every((x, i) => sameBlock(x, b[i])));

// one assistant turn's trace; running = this is the live run (spinners, caret), retry = offered after a failed or stopped run
// a turn's thoughts, tool calls and file changes are one group under one line: open while the run adds steps, closed in a turn read from history
type AiProps = { id: string; list: Block[]; running: boolean; retry?: () => void; fix: string; link: (l: string) => ReactNode; scratch: string; choose: (it: Item, v: string, feedback?: string) => void; since?: number };  // since: when the live run started (ms)

function Elapsed({ since }: { since: number }) {
  const [now, setNow] = useState(Date.now);
  useEffect(() => { const t = setInterval(() => setNow(Date.now()), 1000); return () => clearInterval(t); }, []);
  return <span className="muted elapsed" aria-hidden>{dur(Math.max(0, Math.floor((now - since) / 1000)))}</span>;
}

// the work between two things the agent said: one line, open only while it is the current one. A single step, or a turn's only group, needs no line of its own
function Group({ b, id, alone, current, children }: { b: Extract<Block, { kind: "fold" }>; id: string; alone: boolean; current: boolean; children: ReactNode }) {
  const [picked, setPicked] = useState(() => kept.get(id)), bare = alone || b.blocks.length === 1, open = bare || (picked ?? current);
  const ever = useRef(open);
  if (open) ever.current = true;
  return <div className={"group" + (open ? " is-open" : "") + (bare ? " is-bare" : "")}>
    {!bare && <button className="ri tool-group-head" type="button" aria-expanded={open} onClick={() => { kept.set(id, !open); setPicked(!open); }}>
      <span className="tool-group-count">{b.head}</span><DiffNums adds={b.adds} dels={b.dels} /><Chevron className="chev" />
    </button>}
    <div className="acc"><div className="acc-in" inert={!open}>{ever.current && <div className="group-in">{children}</div>}</div></div>
  </div>;
}

const Steps = memo(function Steps({ b, id, since, running, retry, fix, link, scratch, choose }: { b: Extract<Block, { kind: "fold" }> } & Omit<AiProps, "list">) {
  const [open, setOpen] = useKept(id + "|" + b.key, running);
  const ever = useRef(open), list = useMemo(() => parts(b.blocks), [b.blocks]);
  if (open) ever.current = true;  // the list mounts on the first open and stays, so closing stays smooth
  return <div className={"tool-group" + (open ? " is-open" : "")}>
    <button className="ri tool-group-head" type="button" aria-expanded={open} onClick={() => setOpen(!open)}>
      <Bolt className="ic-s" />
      {b.doing ? <SwapText className="shine" text={b.doing} /> : <span className="tool-group-count">{b.head}</span>}
      {b.live && since && <Elapsed since={since} />}
      <DiffNums adds={b.adds} dels={b.dels} />
      {!!b.blocks.length && <Chevron className="chev" />}
    </button>
    <div className="acc"><div className="acc-in" inert={!open}>{ever.current && !!b.blocks.length && <div className="steps">{list.map((p, i, _, current = !!b.current && i === list.length - 1) =>
      p.kind === "fold" ? <Group key={p.key} b={p} id={id + "|" + b.key + "|" + p.key} alone={list.length === 1} current={current}>
        <Ai id={id} list={p.blocks} running={current} retry={retry} fix={fix} link={link} scratch={scratch} choose={choose} /></Group>
      : p.kind === "item" && <div key={p.key} className="md"><Md text={p.it.text} /></div>)}</div>}</div></div>
  </div>;
}, (a, b) => sameBlock(a.b, b.b) && a.since === b.since && a.id === b.id && a.running === b.running && a.retry === b.retry && a.fix === b.fix && a.link === b.link && a.scratch === b.scratch && a.choose === b.choose);

const Sources = memo(function Sources({ hosts }: { hosts: Map<string, string> }) {
  return hosts.size ? <div className="sources" onClick={openLink}><span>Sources</span>{[...hosts].map(([h, u]) => <a key={h} className="mlink" href={u} target="_blank" rel="noopener">{h}</a>)}</div> : null;
});

// S4: a forced answer (cap, failures, Answer now) ends with Verified / Not verified lists: they become a two-column card, the rest stays prose. Continue (last turn, nothing running) sends the follow-up
const Answer = memo(function Answer({ answer, v, file, onContinue }: { answer: string; v: ReturnType<typeof turn>["verdict"]; file: (c: string) => string | undefined; onContinue?: () => void }) {
  if (!v) return <div className="md"><Md text={answer} file={file} /></div>;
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
});

const Ai = memo(function Ai({ id, since, list, running, retry, fix, link, scratch, choose }: AiProps) {
  return <>{list.map((b): ReactNode => {
    if (b.kind === "think") return <Think key={b.key} id={id + "|" + b.nth} it={b.it} busy={b.busy} current={running} />;
    if (b.kind === "call") return <Call key={b.key} b={b} link={link} scratch={scratch} />;
    if (b.kind === "fold") return <Steps key={b.key} b={b} id={id} since={since} running={running} retry={retry} fix={fix} link={link} scratch={scratch} choose={choose} />;
    const it = b.it;
    if (it.type === "confirm") return <Ask key={b.key} it={it} choose={choose} />;
    if (it.type === "approval") return <Done key={b.key} text={it.text} label={it.label!} deny={!it.question && it.choice === "deny"} at={it.at} question={it.question} />;
    if (it.type === "content") return <div key={b.key} className="md md-live"><Md text={it.text} />{running && <span className="caret" aria-hidden />}</div>;
    if (it.type === "error") return <div key={b.key} className="err-line" role="alert"><Warn className="ic-s tone-bad" /><span><b className="tone-bad">{it.text}</b> This turn wasn't saved. {it.kind ? <Cause kind={it.kind} /> : fix}</span>{retry && <Button size="s" type="button" onClick={retry}>Retry</Button>}</div>;
    if (it.type === "stopped") return <div key={b.key} className="err-line"><span>Stopped. Retry asks the same question again.</span>{retry && <Button size="s" type="button" onClick={retry}>Retry</Button>}</div>;
    if (it.type === "inject") return <div key={b.key} className="user-wrap"><div className="user-msg is-q">{it.text}</div></div>;
    return <div key={b.key} className={"reply-note" + (it.type === "warn" ? " tone-warn" : "")}>{it.text}</div>;
  })}</>;
}, (a, b) => a.id === b.id && a.since === b.since && a.running === b.running && a.retry === b.retry && a.fix === b.fix && a.link === b.link && a.scratch === b.scratch && a.choose === b.choose && sameBlocks(a.list, b.list));

// a saved turn: memoized, so only a change of its own props (or of the run state, the file list, the link rules) renders it again
const Turn = memo(function Turn({ p, n, chat, last, running, canSend, file, link, scratch, choose, onUndo, onEdit, onSubmit }: { p: Pair; n: number; chat: string; last: boolean; running: boolean; canSend: boolean; file: (c: string) => string | undefined; scratch: string;
  link: (l: string) => ReactNode; choose: Props["choose"]; onUndo: Props["onUndo"]; onEdit: Props["onEdit"]; onSubmit: Props["onSubmit"] }) {
  const t = useMemo(() => turn(p), [p]), cps = running ? [] : t.checkpoints;  // one Undo per project, offered only while no run is active
  const [editing, setEditing] = useState(false), [val, setVal] = useState(p.question);
  const ta = useRef<HTMLTextAreaElement>(null);
  const editable = !running && p.id != null && !p.answer.startsWith("[Earlier conversation compacted]") && !p.answer.startsWith("[Handoff from chat #");
  useEffect(() => { if (running) setEditing(false); }, [running]);
  useLayoutEffect(() => {
    const el = ta.current;
    if (!editing || !el) return;
    el.style.height = "auto";
    el.style.height = el.scrollHeight + "px";
  }, [editing, val]);
  useEffect(() => { if (editing && ta.current) { ta.current.focus(); ta.current.setSelectionRange(ta.current.value.length, ta.current.value.length); } }, [editing]);
  const save = () => { if (!val.trim() || !canSend || p.id == null) return; setEditing(false); onEdit(p.id, val); };
  return <>
    <div className={"user-wrap" + (editing ? " is-edit" : "")} data-turn={n}>
      {editing ? <div className="user-edit">
        <textarea ref={ta} aria-label="Edit message" rows={1} value={val} onChange={e => setVal(e.target.value)}
          onKeyDown={e => { if (e.key === "Escape") { e.preventDefault(); setEditing(false); } else if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); save(); } }} />
        <div className="user-edit-bar">
          <Button size="s" type="button" onClick={() => setEditing(false)}>Cancel</Button>
          <Button size="s" type="button" variant="primary" disabled={!val.trim() || !canSend} title={canSend ? "Re-run from this message (Enter)" : "Start a model to send"} onClick={save}>Send</Button>
        </div>
      </div> : <>
        <div className="user-msg">{p.question}</div>
        {editable && <div className="user-actions">
          <IconButton label="Edit message" title="Edit message" onClick={() => { setVal(p.question); setEditing(true); }}><Pencil /></IconButton>
        </div>}
      </>}
    </div>
    <article className="reply">
      <Ai id={chat + "|" + p.question} list={t.blocks} running={false} fix="" link={link} scratch={scratch} choose={choose} />
      <Answer answer={p.answer} v={t.verdict} file={file} onContinue={last ? () => onSubmit("continue from Not verified") : undefined} />
      <Sources hosts={t.sources} />
      <div className="reply-actions"><CopyBtn text={p.answer} label="Copy answer" />{p.id != null && <Rate turn={p.id} rating={p.rating} />}
        {(typeof p.stats?.seconds === "number" || p.created) && <span className="muted" title={p.created ? when(p.created) : undefined}>{[typeof p.stats?.seconds === "number" && `Worked for ${dur(p.stats.seconds)}`, p.created && ago(p.created)].filter(Boolean).join(" · ")}</span>}
        {cps.map(c => <Button key={c.ref} size="s" icon={Undo} arm="Restore files?" {...tip(cps.length > 1 ? `Restore ${c.project}'s files to this checkpoint` : "Restore the project's files to this checkpoint")} onClick={() => onUndo(c.project, c.ref)}>Undo changes</Button>)}</div>
    </article>
  </>;
});

const sameChatStatus = (a: Status, b: Status) =>
  a === b || (a.mode === b.mode && a.health === b.health && a.running === b.running && a.model === b.model && a.effort === b.effort && a.router?.enabled === b.router?.enabled && a.models === b.models && a.roots === b.roots && a.projects === b.projects && a.chats === b.chats && a.searxng === b.searxng);

const sameChatProps = (a: Props, b: Props) =>
  sameChatStatus(a.s, b.s) && a.since === b.since && a.ml === b.ml && a.hidden === b.hidden && a.files === b.files && a.chat === b.chat && a.project === b.project &&
  a.pairs === b.pairs && a.live === b.live && a.running === b.running && a.elsewhere === b.elsewhere && a.slot === b.slot && a.think === b.think &&
  a.draft === b.draft && a.queue === b.queue && a.busy === b.busy && a.handoff === b.handoff && a.sideOpen === b.sideOpen && a.railOpen === b.railOpen &&
  a.onSaved === b.onSaved && a.refresh === b.refresh && a.onOpen === b.onOpen && a.onProject === b.onProject && a.onThink === b.onThink &&
  a.onDraft === b.onDraft && a.onSubmit === b.onSubmit && a.onEnter === b.onEnter && a.onAnswerNow === b.onAnswerNow && a.choose === b.choose &&
  a.onUnqueue === b.onUnqueue && a.onRetry === b.onRetry && a.onFile === b.onFile && a.onClear === b.onClear && a.onUndo === b.onUndo && a.onEdit === b.onEdit &&
  a.onHandoffAccept === b.onHandoffAccept && a.onHandoffStay === b.onHandoffStay &&
  a.onSide === b.onSide && a.onRail === b.onRail;

export default memo(function Chat({ since, ml, onSaved, refresh, onOpen, s, hidden, files, chat, project, onProject, pairs, live, running, elsewhere, slot, think, onThink, draft, onDraft, onSubmit, onEnter, onAnswerNow, choose, queue, onUnqueue, onRetry, onFile, onClear, onUndo, onEdit, busy, handoff, onHandoffAccept, onHandoffStay, sideOpen, onSide, railOpen, onRail }: Props) {
  const local = s.mode === "local";
  const scratch = s.roots.out + "/" + chat + "/";  // a no-project chat's own folder: paths inside it show relative
  const link = useCallback((l: string) => linkLine(l, s, onFile, scratch), [s.roots, s.projects, onFile, scratch]);  // stable, so the memoized saved turns skip polls, keystrokes and stream frames
  const liveList = useMemo(() => live ? blocks(live.items, running) : null, [live?.items, running]);
  const [asked, setAsked] = useState(false);  // Answer now was pressed for this run
  useEffect(() => setAsked(false), [running, live?.chat, live?.task]);  // a new run (even a queued one starting at once) resets it
  const [pickOpen, setPickOpen] = useState(false);  // the composer's project chip menu (mirrors the popover, for aria-expanded)
  const missing = !!project && !s.projects.some(p => p.path === project), gone = "Not in your projects anymore. Pick another from this menu."; // status lists only the folders that exist
  const pickRef = useRef<HTMLDivElement>(null);
  const launch = useLaunch(s, refresh);
  // the header's ⋯ menu (Rename, Fork, Clear): the sidebar row menu's actions on the open chat
  const menuRef = useRef<HTMLDivElement>(null), [armed, setArmed] = useState(false), [renaming, setRenaming] = useState(false);
  const curChat = s.chats.find(c => c.id === chat), title = curChat?.title, saved = title != null, canClear = !!pairs.length && !running;
  const rename = (v: string | null) => { setRenaming(false); renameChat(chat, title!, v, refresh); };
  const fork = () => forkChat(chat, refresh, onOpen);
  const go = (f: () => void) => () => { menuRef.current!.hidePopover(); f(); };
  const [modelOpen, setModelOpen] = useState(false), modelRef = useRef<HTMLDivElement>(null), modeRef = useRef<HTMLButtonElement>(null);  // the composer picker's model menu (all modes)
  const [plusOpen, setPlusOpen] = useState(false), plusRef = useRef<HTMLDivElement>(null), fileIn = useRef<HTMLInputElement>(null);  // mobile compact + menu (Attach + Project)
  const boxRef = useRef<HTMLDivElement>(null), [mobOpen, setMobOpen] = useState(false);  // single fluid mobile expand/collapse state (focus, menus, or swipe up/down)
  const cSwipe = useRef<{ x: number; y: number; dy: number; lock: "v" | "h" | null } | null>(null), downAt = useRef(0);
  // mobile popover toggle guard: on iOS touch, light-dismiss closes the popover before click fires, so popoverTarget would immediately re-open it. Capture open state on pointerDown and toggle manually instead.
  const wasOpen = useRef<Record<string, boolean>>({});
  const popToggle = (id: string, ref: RefObject<HTMLDivElement | null>) => ({
    onPointerDown: () => { wasOpen.current[id] = !!ref.current?.matches(":popover-open"); },
    onClick: () => {
      const m = ref.current;
      if (!m) return;
      if (wasOpen.current[id] || m.matches(":popover-open")) m.hidePopover();
      else { setMobOpen(true); m.showPopover(); }
      wasOpen.current[id] = false;
    },
  });
  const onCompTouchStart = (e: RTouchEvent<HTMLDivElement>) => {
    if (e.touches.length !== 1) return void (cSwipe.current = null);
    const t = e.touches[0];
    cSwipe.current = { x: t.clientX, y: t.clientY, dy: 0, lock: null };
  };
  const onCompTouchMove = (e: RTouchEvent<HTMLDivElement>) => {
    const s0 = cSwipe.current;
    if (!s0 || e.touches.length !== 1) return;
    const dx = e.touches[0].clientX - s0.x, dy = e.touches[0].clientY - s0.y;
    s0.dy = dy;
    if (!s0.lock && Math.hypot(dx, dy) > 8) s0.lock = Math.abs(dy) >= Math.abs(dx) ? "v" : "h";
  };
  const onCompTouchEnd = (e: RTouchEvent<HTMLDivElement>) => {
    const s0 = cSwipe.current;
    cSwipe.current = null;
    if (!s0 || s0.lock !== "v" || Math.abs(s0.dy) < 18) return;
    if (s0.dy < 0) {
      // swipe up: expand composer + open iOS keyboard synchronously in the exact same gesture tick so both animate as one motion
      e.preventDefault();
      flushSync(() => setMobOpen(true));
      ta.current?.focus({ preventScroll: true });
    } else if ((ta.current?.scrollTop ?? 0) <= 0) {
      // swipe down: compact composer + dismiss keyboard together in one motion
      downAt.current = Date.now();
      setMobOpen(false);
      ta.current?.blur();
      modelRef.current?.hidePopover();
      plusRef.current?.hidePopover();
      pickRef.current?.hidePopover();
    }
  };
  const onCompTouchCancel = () => { cSwipe.current = null; };
  // the menu is a popover="auto" opened by the chip: outside click, Escape, close button or re-tapping the trigger close it cleanly
  const pickProject = (p: string | null) => { onProject(p); pickRef.current?.hidePopover(); plusRef.current?.hidePopover(); };
  useEffect(() => { if (running) { pickRef.current?.hidePopover(); modelRef.current?.hidePopover(); plusRef.current?.hidePopover(); menuRef.current?.hidePopover(); setPickOpen(false); setPlusOpen(false); } }, [running]);  // a run starts: Clear is gone and the pickers close
  const pickModelId = async (id: string) => {
    modelRef.current!.hidePopover();
    try { await post("/api/settings", { agent: { model: id } }); } catch (e) { toast("model switch failed: " + (e as Error).message); }  // LAN and Remote: the selected model is a setting of the mode
    onSaved();
  };
  const pickEffort = async (v: string | null) => {
    if (!s.model) return;
    try {
      const d = await get("/api/settings");
      const all = { ...(d.agent.model_settings ?? {}) };
      const { reasoning_effort: _, ...rest } = all[s.model] ?? {};
      const next = v ? { ...rest, reasoning_effort: v } : rest;
      if (Object.keys(next).length) all[s.model] = next; else delete all[s.model];
      await post("/api/settings", { agent: { model_settings: all } });
      onSaved();
    } catch (e) { toast("effort switch failed: " + (e as Error).message); }
  };
  // stable between renders (only a changed file list makes a new one) so the memoized Md of saved answers skips SSE and keystroke renders
  const fileUrl = useMemo(() => {
    const urls = new Map<string, string>();
    for (let i = 0; i < files.length; i++) { const f = files[i]; urls.set(f.name, f.url); urls.set(f.path, f.url); }
    return (c: string) => urls.get(c.replace(/^file:\/\/\//, "").replace(/\\/g, "/").replace(/&amp;/g, "&"));  // "x.html", "C:/work/…/x.html" or "file:///…" in an answer
  }, [files]);
  const conv = useRef<HTMLDivElement>(null);
  const stick = useRef(true);  // follow new content only while the user is already at the bottom; scrolling up frees them
  const [away, setAway] = useState(false), [unseen, setUnseen] = useState(false);
  const last = useRef({ top: 0, h: 0 });
  const held = useRef(-1), sent = useRef<HTMLDivElement>(null), sending = useRef(false);  // held: the scroll offset that puts the sent question at the top (-1: not held); the answer grows below it and never pushes it. sending: a question was sent here and its run has not shown yet (a run this page joins follows the end instead)
  const send = useStable((text?: string) => { sending.current = !running; text ? onSubmit(text) : onEnter(); });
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
    if (el.scrollTop <= held.current + 1) return;  // on its way to the question, or there: being at the end too must not start following it
    held.current = -1;
    if (up) stick.current = false;  // only a move up lets go: content growing between events must not, or a big chunk unsticks it
    else if (el.scrollHeight - el.scrollTop - el.clientHeight < 40) stick.current = true;
    setAway(!stick.current);
    if (stick.current) setUnseen(false);
  };
  // the user's own move frees the view before the scroll event lands; otherwise a streamed update in between pulls it back down
  const free = () => { if (!conv.current!.scrollTop) return;  // nothing above to scroll to (short chat or already at top)
    held.current = -1; stick.current = false; setAway(true); last.current = { top: Infinity, h: 0 }; };  // top: the next scroll event counts as up
  const userScroll = {
    onWheel: (e: { deltaY: number }) => { if (e.deltaY < 0) free(); },
    onKeyDown: (e: { key: string }) => { if (["ArrowUp", "PageUp", "Home"].includes(e.key)) free(); },
    onTouchMove: free,
    onPointerDown: (e: { target: EventTarget; currentTarget: EventTarget }) => { if (e.target === e.currentTarget) free(); },  // the scrollbar
  };
  useEffect(() => { pos.current = 1e9; held.current = -1; sending.current = false; stick.current = true; setAway(false); setUnseen(false); conv.current!.scrollTop = conv.current!.scrollHeight; }, [chat]);  // switching chat jumps to bottom
  useEffect(() => { if (!pairs.length && !live) (conv.current!.firstElementChild as HTMLElement).style.minHeight = ""; }, [pairs, live]);  // a new chat may reuse a deleted one's id, and with it this element and its room
  // a question just sent goes to the top, with one view of room for its answer
  useEffect(() => {
    const el = conv.current!, q = sent.current;
    if (!q || !sending.current) return;
    sending.current = false;
    const th = q.parentElement!, top = q.offsetTop - th.offsetTop;
    th.style.minHeight = `calc(${top}px + 100cqh)`;
    held.current = top; stick.current = false; setAway(false); setUnseen(false);
    el.scrollTo({ top, behavior: REDUCED_MOTION?.matches ? "auto" : "smooth" });
  }, [live]);
  useEffect(() => { if (stick.current || busy) conv.current!.scrollTop = conv.current!.scrollHeight; else if (conv.current!.scrollHeight - Math.max(conv.current!.scrollTop, held.current) - conv.current!.clientHeight > 40) { setAway(true); setUnseen(true); } }, [pairs, live, busy, slot]);  // dot only when something new is below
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

  // files: text files are saved in the workspace, the model reads them with read_file (drop and the paperclip share this)
  const upload = async (files: File[]) => {
    for (const f of files) {
      const r = await post("/api/upload", { name: f.name, content: await f.text(), project: project ?? "", chat });
      const d = ta.current!.value;  // what is typed by now, not when the upload began
      flushSync(() => onDraft(`${d}${d && "\n"}Attached file at ${r.path}; read it with read_file.`));
    }
  };
  const [dragging, setDragging] = useState(false);
  const depth = useRef(0);  // dragenter/dragleave fire for every child element; count them
  const drop = (e: React.DragEvent) => { e.preventDefault(); depth.current = 0; setDragging(false); upload([...e.dataTransfer.files]); };

  // @file tagging: the "@query" before the caret opens a list of workspace files; picking one replaces it with the path
  // "/" at the start of a draft (no space yet) opens the command list
  const ta = useRef<HTMLTextAreaElement>(null), hlRef = useRef<HTMLDivElement>(null);
  const fileSet = useMemo(() => new Set(files.map(f => f.name)), [files]);
  const draftSpans = useMemo(() => draftFileSpans(draft, fileSet), [draft, fileSet]);
  const hasFileRef = draftSpans.some(x => x.file);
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
  const canRouteStart = s.mode === "local" && !!s.router?.enabled;
  const steer = running && !!draft.trim(), stopping = running && !steer, noModel = !running && s.health !== "ready" && !canRouteStart && draft.trim() !== "/clear";  // /clear is local: no model needed; local router auto-starts models
  const main = stopping ? "Stop (Esc)" : steer ? "Send to the running task (Enter). Esc stops" : noModel ? "Start a model to send the prompt" : elsewhere ? "Queue (Enter)" : "Send (Enter)";
  const start = (m: string) => { localStorage.lastModel = m; launch.start(m); };
  const started = !!(pairs.length || live);  // once a chat starts, its project is locked (shown in the header) and leaves the composer
  const modeLabel = s.mode === "local" ? (s.running ? modelName(s.running) : "No model") : (s.model || "No model");
  const modeNote = !local && s.effort ? s.effort[0].toUpperCase() + s.effort.slice(1) : think ? "Think" : "";  // calm muted suffix right beside the model name ("qwen4  Think", "gemini  High")
  const boxOpen = mobOpen || plusOpen || modelOpen || pickOpen;
  const syncHl = () => {
    const el = ta.current, hl = hlRef.current;
    if (!el || !hl) return;
    hl.style.width = el.clientWidth + "px";
    hl.scrollTop = el.scrollTop;
    hl.scrollLeft = el.scrollLeft;
  };
  // auto-grow textarea only when expanded with text; compact resting state keeps single-line height
  useLayoutEffect(() => {
    const el = ta.current;
    if (!el) return;
    if (!draft || !boxOpen) { el.style.height = ""; syncHl(); return; }
    el.style.height = "auto";
    el.style.height = el.scrollHeight + "px";
    syncHl();
  }, [draft, boxOpen, hasFileRef]);
  useEffect(() => {
    const el = ta.current;
    if (!el || !hasFileRef || typeof ResizeObserver === "undefined") return;
    const ro = new ResizeObserver(syncHl);
    ro.observe(el);
    return () => ro.disconnect();
  }, [hasFileRef]);

  return (
    <main className="main" hidden={hidden} onDragEnter={() => { depth.current++; setDragging(true); }} onDragOver={e => e.preventDefault()}
      onDragLeave={() => { if (--depth.current === 0) setDragging(false); }} onDrop={drop}>
      <header className="top">
        <IconButton label="Menu" className="top-menu" aria-expanded={sideOpen} onClick={onSide}><Sidebar /></IconButton>
        <div className="top-t">
          {renaming ? <RenameInput title={title!} onDone={rename} /> : <h1 className="page-title">{title ?? "New chat"}</h1>}
          <div className="sub muted"><Folder className="ic-s" /> <span className={missing ? "tone-warn" : undefined} title={missing ? gone : project ?? undefined}>{project ? project + (missing ? " (missing)" : "") : "No project"}</span></div>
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
        <IconButton label="Activity" className="top-act" aria-expanded={railOpen} aria-controls="rail" onClick={onRail}><SidebarRight /></IconButton>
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
              : <>{modeLabel}. Model {s.health}.</>}</p>
          </div>}

          {pairs.map((p, i) => <Turn key={p.id ?? i} p={p} n={i + 1} chat={chat} last={i === pairs.length - 1 && !running && !elsewhere} running={running || !!busy} canSend={s.health === "ready" && !running && !busy} file={fileUrl} link={link} scratch={scratch} choose={choose} onUndo={onUndo} onEdit={onEdit} onSubmit={send} />)}

          {live && <Fragment>
            <div ref={sent} className="user-wrap"><div className="user-msg">{live.task}</div></div>
            <article className="reply">
              <Ai since={since} id={live.chat + "|" + live.task} list={liveList!} running={running} scratch={scratch} fix={s.health === "ready" ? "Check the model and your connection, then retry." : "Start or pick a model from the picker in the composer, then retry."} retry={running ? undefined : onRetry} link={link} choose={choose} />
            </article>
          </Fragment>}

          {queue.map((q, i) => <div key={i} className="queue-row"><span>{q.text}</span>
            <IconButton type="button" label="Edit queued message" title="Edit" onClick={() => { onDraft(draft.trim() ? draft + "\n" + q.text : q.text); onUnqueue(q); ta.current!.focus(); }}><Pencil /></IconButton>
            <IconButton tone="danger" type="button" label="Remove from queue" title="Remove" onClick={() => onUnqueue(q)}><X /></IconButton>
          </div>)}

          {busy && <Fragment>
            {busy.cmd && <div className="user-wrap"><div className="user-msg">{busy.cmd}</div></div>}
            <div className="reply-note" role="status"><span className="spin" aria-hidden />{busy.text}</div>
          </Fragment>}
          {!running && !live && !busy && slot && slot.kind !== "done" && <div className={"reply-note" + (slot.kind === "error" ? " tone-bad" : "")}>{slot.text}{slot.kind === "error" && <Cause kind={slot.cause} />}</div>}  {/* a note (compact result, undo, a refused command); a failed or stopped run shows in its own trace, and "done in" is only announced */}
        </div>
      </div>

      <div className="composer" onTouchStart={onCompTouchStart} onTouchMove={onCompTouchMove} onTouchEnd={onCompTouchEnd} onTouchCancel={onCompTouchCancel}>
        <IconButton floating type="button" label="Jump to latest" aria-hidden={!away} inert={!away}
          onClick={() => { held.current = -1; stick.current = true; setAway(false); setUnseen(false); conv.current!.scrollTop = conv.current!.scrollHeight; }}>{/* instant: a smooth scroll aims at the old bottom and drifts back up while text streams in */}
          <ArrowDown />{unseen && <span className="jump-dot" aria-hidden />}
        </IconButton>
        {(running || s.health !== "ready") && <div className="comp-pill-wrap">
          {running ? (
            <button type="button" className={"comp-pill" + (nearStop(live?.signals) ? " is-urgent" : "")} disabled={asked} onClick={() => { setAsked(true); onAnswerNow(); }}>
              <span className="is-running"><span className="dot" aria-hidden /></span>
              <SwapText text={asked ? "Answering…" : "Working · Answer now"} />
            </button>
          ) : s.mode !== "local" && s.health === "not set up" ? (
            <button type="button" className="comp-pill" onClick={() => openSettings("model")}>
              <span>Set up a model</span><Chevron className="chev" />
            </button>
          ) : (
            <button type="button" className="comp-pill is-warn" aria-haspopup="menu" aria-expanded={modelOpen} {...popToggle("model", modelRef)}>
              <span>{s.health === "stopped" && s.mode !== "local" ? "LAN unreachable" : "Model " + s.health}</span>
              <Chevron className="chev" />
            </button>
          )}
        </div>}
        {handoff && <div className="handoff-card" role="region" aria-label="Model handoff suggestion">
          <div className="handoff-head">
            <Bolt className="ic-s" />
            <span><b>{handoff.decision.target_label ?? handoff.decision.target}</b> fits this task better ({handoff.decision.route}, {Math.round((handoff.decision.confidence ?? 0) * 100)}%).</span>
          </div>
          <div className="handoff-sub muted">Opens a new session carrying a compact summary from this chat and switches model.</div>
          <div className="handoff-actions">
            <Button size="s" variant="primary" type="button" onClick={onHandoffAccept}>Handoff to {handoff.decision.target_label ?? handoff.decision.target}</Button>
            <Button size="s" type="button" onClick={onHandoffStay}>Stay on {handoff.decision.current_label ?? "current"}</Button>
          </div>
        </div>}
        <span className="sr" role="status">{running ? "Working…" : slot?.text}</span>  {/* announces transitions only */}
        <div ref={boxRef} className={"box" + (boxOpen ? " is-exp" : "")}
          onBlur={e => { if (!boxRef.current?.contains(e.relatedTarget as Node | null) && !draft.trim() && !plusOpen && !modelOpen && !pickOpen) setMobOpen(false); }}>
          <div className="pop" id="composer-pop" role="listbox" aria-label={snap.current.at ? "Files" : "Commands"} data-open={popOpen || undefined}>
            <div className="menu-t" aria-hidden>{snap.current.at ? "Files" : "Commands"}</div>
            {snap.current.list.map((it, i) => <button key={it.key} id={"pop-" + i} role="option" aria-selected={i === hi} tabIndex={-1} type="button" className="ri"
              onMouseDown={e => { e.preventDefault(); it.pick(); }} onMouseEnter={() => setHi(i)}>
              <PopIcon className="ic-s" /><span className="pop-l">{it.label}</span><span className="pop-d muted">{it.desc}</span>
            </button>)}
          </div>
          <div className={"ta-wrap" + (hasFileRef ? " has-hl" : "")}>
            {hasFileRef && <div ref={hlRef} className="ta-hl" aria-hidden>{draftSpans.map((sp, i) =>
              sp.file ? <mark key={i} className="ta-file">{sp.text}</mark> : <Fragment key={i}>{sp.text}</Fragment>
            )}{draft.endsWith("\n") ? "\u200b" : ""}</div>}
            <textarea ref={ta} aria-label="Message" rows={1} value={draft} placeholder="Ask or give a task"
              role="combobox" aria-autocomplete="list" aria-expanded={popOpen} aria-controls={popOpen ? "composer-pop" : undefined} aria-activedescendant={popOpen ? "pop-" + hi : undefined}
              onFocus={() => { if (Date.now() - downAt.current > 300) setMobOpen(true); }} onClick={() => { if (Date.now() - downAt.current > 300) setMobOpen(true); }}
              onScroll={syncHl}
              onChange={e => { onDraft(e.target.value); setCaret(e.target.selectionStart); setHi(0); setOff(false); }} onSelect={e => setCaret(e.currentTarget.selectionStart)}
              onKeyDown={e => {
                if (list.length && !e.nativeEvent.isComposing) {  // the open list takes these keys; Enter picks instead of sending
                  const k = e.key;
                  if (k === "ArrowDown" || k === "ArrowUp") { e.preventDefault(); setHi((hi + (k === "ArrowDown" ? 1 : list.length - 1)) % list.length); return; }
                  if (k === "Enter" || k === "Tab") { e.preventDefault(); return list[hi].pick(); }
                  if (k === "Escape") { e.preventDefault(); return setOff(true); }
                }
                if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); send(); }
              }} />
          </div>
          <div className="bar-acc"><div className="bar-in"><div className="bar">
            {!started ? <>
              <button type="button" className="iconbtn mob-plus" aria-label="Attach files or choose project" aria-haspopup="menu" aria-expanded={plusOpen} {...popToggle("plus", plusRef)}><Plus /></button>
              <Menu ref={plusRef} id="comp-plus-menu" anchor="--plus" up minWidth="14rem" label="Composer options"
                onToggle={e => { setPlusOpen(e.newState === "open"); if (e.newState === "open") items(e.currentTarget)[0]?.focus(); }}>
                <div className="menu-head"><span>Add &amp; project</span><IconButton label="Close menu" onClick={() => plusRef.current?.hidePopover()}><X /></IconButton></div>
                <button type="button" role="menuitem" className="ri" onClick={() => { plusRef.current?.hidePopover(); fileIn.current?.click(); }}>
                  <span>Attach files</span><Paperclip className="ic-s" />
                </button>
                <hr className="cm-sep" />
                <div className="menu-t" aria-hidden>Project</div>
                <button type="button" role="menuitem" className="ri" disabled={running} onClick={() => pickProject(null)}><span>No project</span>{!project && <Check className="ic-s" />}</button>
                {s.projects.map(p => <button key={p.path} type="button" role="menuitem" className="ri" disabled={running} title={p.path} onClick={() => pickProject(p.path)}>
                  <span><span>{base(p.path)}</span>{p.trusted ? <small> trusted</small> : p.writable && <small> writable</small>}</span>{project === p.path && <Check className="ic-s" />}
                </button>)}
                <hr className="cm-sep" />
                <button type="button" role="menuitem" className="ri" disabled={running} onClick={() => { plusRef.current?.hidePopover(); addProject(refresh).then(p => p && onProject(p)); }}><span>Add project…</span></button>
              </Menu>
            </> : <button type="button" className="iconbtn mob-plus" aria-label="Attach files" onClick={() => fileIn.current?.click()}><Plus /></button>}
            <label className="iconbtn attach" title="Attach files">
              <Plus />
              <input ref={fileIn} className="sr" type="file" multiple aria-label="Attach files"
                onChange={e => { const files = [...e.target.files!]; e.target.value = ""; upload(files); }} />
            </label>
            <button ref={modeRef} className="mode picker picker-s" type="button" {...tip(local ? "Model & thinking" : "Switch model & effort")} disabled={!local && running}
              aria-haspopup="menu" aria-expanded={modelOpen} {...popToggle("model", modelRef)}>
              {s.mode === "remote" && <Cloud className="ic-s" />}
              <span className="mode-t">{modeLabel}</span>{modeNote && <span className="mode-note">{modeNote}</span>}<Chevron className="chev" />
            </button>
            <Menu ref={modelRef} id="model-menu" anchor="--mode" up minWidth="16rem" label="Model"
              onToggle={e => { setModelOpen(e.newState === "open"); if (e.newState === "open") (e.currentTarget.querySelector<HTMLElement>("[aria-checked=true]") ?? items(e.currentTarget)[0])?.focus(); }}>
              <div className="menu-head"><span>Model</span><IconButton label="Close menu" onClick={() => modelRef.current?.hidePopover()}><X /></IconButton></div>
              <div className="menu-t menu-desk-t" aria-hidden>Model</div>
              {s.mode === "remote" && <p className="menu-t">Code and files you send leave this PC</p>}
              {local ? <>
                {s.models.map(m => {
                  const on = m === s.running, busy = launch.pend === (on ? "stop" : "start:" + m);
                  return <button key={m} type="button" role="menuitem" className="ri" title={m} aria-checked={on || undefined} disabled={busy || (!on && (s.health !== "stopped" || !!launch.pend))} onClick={() => on ? launch.stop() : start(m)}>
                    <span>{modelName(m)}</span><span className={on ? "cm-bad" : "cm-ok"}><SwapText text={busy ? (on ? "Stopping…" : "Starting…") : on ? "Stop" : "Start"} /></span></button>;
                })}
                {!s.models.length && <p className="menu-t">No models in strata/modelos/</p>}
                {launch.stray && <button type="button" role="menuitem" className="ri" disabled={launch.pend === "stop"} onClick={launch.stop}><span>Model not from this list</span><span className="cm-bad">Stop</span></button>}
                {launch.err && <p className="menu-t tone-bad" role="alert">{launch.err}</p>}
              </> : ml?.mode !== s.mode ? <button type="button" role="menuitem" className="ri" disabled>Loading…</button> : ml.error ? <p className="menu-t">{ml.error.startsWith("LAN_URL is not set") ? "No server URL yet" : ml.error}</p>
                : ml.models.map(m => {
                  const need = s.mode === "lan" && m.context == null;  // a LAN model needs its context window first (Settings > Model)
                  return <button key={m.id} type="button" role="menuitemradio" aria-checked={m.id === s.model} className="ri" onClick={() => need ? (modelRef.current!.hidePopover(), openSettings("model")) : pickModelId(m.id)}>
                    <span><span>{m.id}</span>{m.key_missing && <small className="flag"> key missing</small>}{need && <small className="flag"> needs context</small>}</span>{m.id === s.model && <Check className="ic-s" />}
                  </button>;
                })}
              {ml?.mode === s.mode && !ml.error && !ml.models.length && <p className="menu-t">{s.mode === "lan" ? "The server lists no models" : "No models in your list"}</p>}
              <hr className="cm-sep" />
              <div className="menu-row">
                <span className="menu-row-l"><Lightbulb className="ic-s" />Thinking</span>
                <Switch checked={think} onChange={onThink} aria-label="Thinking" />
              </div>
              {!local && s.model && <div className="effort-bar" role="group" aria-label="Thinking effort">
                {([["", "Auto"], ["low", "Low"], ["high", "High"], ["max", "Max"]] as const).map(([v, l]) => (
                  <button key={v} type="button" className={"effort-btn" + ((s.effort ?? "") === v ? " is-on" : "")} aria-pressed={(s.effort ?? "") === v} onClick={() => pickEffort(v || null)}>{l}</button>
                ))}
              </div>}
              <hr className="cm-sep" />
              <button type="button" role="menuitem" className="ri" onClick={() => { modelRef.current!.hidePopover(); openSettings("model"); }}><span>Model settings</span></button>
            </Menu>
            {!started && <>
              <button className="proj-chip picker picker-s" type="button" aria-haspopup="menu" aria-expanded={pickOpen} disabled={running} title={missing ? gone : project ?? undefined}
                aria-label={`Working folder: ${project ?? "No project"}${missing ? " (missing)" : ""}. Change project`} popoverTarget="folder-menu"><Folder className="ic-s" />
                <span className={"proj-chip-name" + (missing ? " tone-warn" : "")}>{project ? base(project) : "No project"}{missing && " (missing)"}</span><Chevron className="chev" /></button>
              <Menu ref={pickRef} id="folder-menu" anchor="--proj" up minWidth="14rem" label="Project"
                onToggle={e => { setPickOpen(e.newState === "open"); if (e.newState === "open") items(e.currentTarget)[s.projects.findIndex(p => p.path === project) + 1]?.focus(); }}>
                <button type="button" role="menuitem" className="ri" onClick={() => pickProject(null)}><span>No project</span>{!project && <Check className="ic-s" />}</button>
                {s.projects.map(p => <button key={p.path} type="button" role="menuitem" className="ri" title={p.path} onClick={() => pickProject(p.path)}>
                  <span><span>{base(p.path)}</span>{p.trusted ? <small> trusted</small> : p.writable && <small> writable</small>}</span>{project === p.path && <Check className="ic-s" />}
                </button>)}
                <hr className="cm-sep" />
                <button type="button" role="menuitem" className="ri" onClick={() => { pickRef.current?.hidePopover(); addProject(refresh).then(p => p && onProject(p)); }}><span>Add project…</span></button>
                <button type="button" role="menuitem" className="ri" onClick={() => { pickRef.current?.hidePopover(); openOS(project ? localUrl(project) : "/out/" + chat); }}><span>Open in Explorer</span></button>
              </Menu>
            </>}
            <span className="bar-spacer" aria-hidden />
            {s.health !== "ready" && <span className={"nomodel" + (s.health === "not set up" ? " muted" : " tone-warn")}>{s.mode !== "local" && s.health === "not set up" ? <button type="button" onClick={() => openSettings("model")}>Set up a model</button>
              : s.health === "stopped" && s.mode !== "local" ? "Can't reach the LAN server"
              : "Model " + s.health}</span>}
            {running && <Button type="button" variant={nearStop(live?.signals) ? "primary" : "text"} disabled={asked} onClick={() => { setAsked(true); onAnswerNow(); }}
              {...tip("Stop calling tools and write the final answer now", asked)}><SwapText text={asked ? "Answering…" : "Answer now"} /></Button>}
            <Button variant={stopping ? "danger" : elsewhere && !noModel ? "text" : "primary"} type="button" aria-label={main} {...tip(main, !chat)}
              disabled={!chat} aria-disabled={noModel} onClick={noModel ? undefined : stopping ? () => onSubmit() : () => send()}>
              <IconSwap on={stopping} a={<ArrowUp className="ic-s" />} b={<Stop className="ic-s" />} />
            </Button>
          </div></div></div>
        </div>
      </div>

      {dragging && <div className="drop" aria-hidden><div className="drop-in">
        <span className="drop-ic"><Upload /></span><b>Drop to attach</b>
      </div></div>}
    </main>
  );
}, sameChatProps);
