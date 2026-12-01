import { ComponentType, useEffect, useState } from "react";
import { get, Status } from "./api";
import { Check, Stop, Warn, X } from "./Dialog";
import Page from "./Page";
import { chatHash } from "./route";
import { Row, Sec } from "./settings/ui";
import { Tabs } from "./ui";

type Run = { chat: string; created: string; outcome: "done" | "forced" | "error" | "stopped" | null; detail: string | null; model: string | null; seconds: number | null; tokens: number | null; est: boolean; calls: number | null; turn: number | null; title: string };
const OUTCOME: Record<string, [string, ComponentType<{ className?: string }>, string]> = { done: ["Done", Check, "tone-ok"], forced: ["Forced", Warn, "tone-warn"], error: ["Error", X, "tone-bad"], stopped: ["Stopped", Stop, "muted"] };
const FILTERS = [["all", "All"], ["forced", "Forced"], ["error", "Errors"]] as const;
const dur = (s: number) => s >= 60 ? `${Math.floor(s / 60)}m ${s % 60}s` : `${s}s`;
const when = (iso: string) => new Date(iso).toLocaleString("en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });

// #runs: every run newest first with how it ended (R-D26). Runs saved before outcomes were recorded show "—". A row opens its turn (#chat/<id>/t/<n>); ≈ marks a token count that was estimated.
// No export: the harness writes no output files
export default function Runs({ s, onTurn, onSide, sideOpen }: { s: Status; onTurn: (chat: string, turn: number | null) => void; onSide: () => void; sideOpen: boolean }) {
  const [runs, setRuns] = useState<Run[]>(), [err, setErr] = useState(""), [f, setF] = useState<(typeof FILTERS)[number][0]>("all");
  useEffect(() => { get("/api/runs").then(setRuns, (e: Error) => setErr(e.message)); }, []);
  const shown = runs?.filter(r => f === "all" || r.outcome === f) ?? [];
  return <Page title="Runs" onSide={onSide} sideOpen={sideOpen}>
    <Tabs items={FILTERS} value={f} onChange={setF} label="Filter runs" />
    {err && <p className="tone-bad" role="alert">Could not load the runs: {err}</p>}
    {runs && (shown.length ? <Sec name={`${shown.length} run${shown.length === 1 ? "" : "s"}`}>{shown.map((r, i) => {
      const [label, I, tone] = OUTCOME[r.outcome ?? ""] ?? [];
      const meta = [when(r.created), r.model, r.seconds != null && dur(r.seconds), r.tokens != null && `${r.est ? "≈" : ""}${r.tokens.toLocaleString()} tokens`, r.calls != null && `${r.calls} call${r.calls === 1 ? "" : "s"}`].filter(Boolean).join(" · ");
      return <Row key={i} title={s.chats.some(c => c.id === r.chat)
          ? <a href={chatHash(r.chat, r.turn)} onClick={e => { e.preventDefault(); onTurn(r.chat, r.turn); }}>{r.title}</a> : r.title}
        desc={<>{meta}{r.detail && <div className={r.outcome === "error" ? "tone-bad" : undefined}>{r.detail}</div>}</>}>
        {label ? <span className={"pill " + tone}><I className="ic-s" />{label}</span> : <span className="muted" title="Saved before outcomes were recorded">—</span>}
      </Row>;
    })}</Sec> : <p className="empty">{runs.length ? "No run matches this filter." : "No runs yet: each question you run shows up here with how it ended."}</p>)}
    {runs && runs.length >= 300 && <p className="muted">The newest 300 runs.</p>}
  </Page>;
}
