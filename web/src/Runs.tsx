import { ComponentType, useEffect, useLayoutEffect, useRef, useState } from "react";
import { get, Kind, Status, when } from "./api";
import { Cause } from "./Cause";
import { Check, Stop, Warn, X } from "./Dialog";
import { chatHash } from "./route";
import { Row, Sec } from "./settings/ui";
import { Button, Tabs } from "./ui";

type Run = { chat: string; created: string; outcome: "done" | "forced" | "error" | "stopped" | null; detail: string | null; model: string | null; seconds: number | null; tokens: number | null; est: boolean; calls: number | null; turn: number | null; title: string; kind?: Kind };
const OUTCOME: Record<string, [string, ComponentType<{ className?: string }>, string]> = { done: ["Done", Check, "tone-ok"], forced: ["Forced", Warn, "tone-warn"], error: ["Error", X, "tone-bad"], stopped: ["Stopped", Stop, "muted"] };
const FILTERS = [["all", "All"], ["forced", "Forced"], ["error", "Errors"]] as const;
const dur = (s: number) => s >= 60 ? `${Math.floor(s / 60)}m ${s % 60}s` : `${s}s`;

// an error's text in two lines; "Show more" appears only when it is longer (the whole text stays in the page either way)
function Clamp({ text, className }: { text: string; className?: string }) {
  const el = useRef<HTMLDivElement>(null), [open, setOpen] = useState(false), [long, setLong] = useState(false);
  useLayoutEffect(() => {
    const t = el.current!, check = () => !open && setLong(t.scrollHeight > t.clientHeight);
    check(); const ro = new ResizeObserver(check); ro.observe(t); return () => ro.disconnect();
  }, [text, open]);
  return <><div ref={el} className={(className ? className + " " : "") + (open ? "" : "clamp2")}>{text}</div>
    {(long || open) && <div className="flush"><Button size="s" type="button" aria-expanded={open} onClick={() => setOpen(!open)}>{open ? "Show less" : "Show more"}</Button></div>}</>;
}

// Settings > Runs: every run newest first with how it ended (R-D26). Runs saved before outcomes were recorded show "—". A row opens its turn (#chat/<id>/t/<n>); ≈ marks a token count that was estimated.
// No export: the harness writes no output files
export default function Runs({ s, onTurn }: { s: Status; onTurn: (chat: string, turn: number | null) => void }) {
  const [runs, setRuns] = useState<Run[]>(), [err, setErr] = useState(""), [f, setF] = useState<(typeof FILTERS)[number][0]>("all");
  useEffect(() => { get("/api/runs").then(setRuns, (e: Error) => setErr(e.message)); }, []);
  const shown = (runs?.filter(r => f === "all" || r.outcome === f) ?? []).reduce<(Run & { n: number })[]>((a, r) => {  // consecutive failed runs of the same task with the same error are one row, the newest, counted
    const l = a[a.length - 1];
    if (l && r.outcome === "error" && l.outcome === "error" && l.title === r.title && l.detail === r.detail) l.n++; else a.push({ ...r, n: 1 });
    return a;
  }, []);
  return <>
    <Tabs items={FILTERS} value={f} onChange={setF} label="Filter runs" />
    {err && <p className="tone-bad" role="alert">Could not load the runs: {err}</p>}
    <Sec name="Runs">{runs && (shown.length ? shown.map((r, i) => {
      const [label, I, tone] = OUTCOME[r.outcome ?? ""] ?? [];
      const meta = [r.n > 1 ? `${r.n} times, last ${when(r.created)}` : when(r.created), r.model, r.seconds != null && dur(r.seconds), r.tokens != null && `${r.est ? "≈" : ""}${r.tokens.toLocaleString()} tokens`, r.calls != null && `${r.calls} call${r.calls === 1 ? "" : "s"}`].filter(Boolean).join(" · ");
      return <Row key={i} title={s.chats.some(c => c.id === r.chat)
          ? <a href={chatHash(r.chat, r.turn)} onClick={e => { e.preventDefault(); onTurn(r.chat, r.turn); }}>{r.title}</a> : r.title}
        desc={<>{meta}{r.detail && <Clamp text={r.detail} className={r.outcome === "error" ? "tone-bad" : undefined} />}{r.outcome === "error" && <Cause kind={r.kind} />}</>}>
        {label ? <span className={"pill " + tone}><I className="ic-s" />{label}</span> : <span className="muted" title="Saved before outcomes were recorded">—</span>}
      </Row>;
    }) : <p className="empty">{runs.length ? "No run matches this filter." : "No runs yet: each question you run shows up here with how it ended."}</p>)}</Sec>
    {runs && runs.length >= 300 && <p className="muted">The newest 300 runs.</p>}
  </>;
}
