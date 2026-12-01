import { ButtonHTMLAttributes, ComponentType, ReactNode, Ref, useState } from "react";
import { IconButton, SwapText, Switch } from "../ui";
import { Launch, Mode, ModelList, post, Status } from "../api";
import Dialog, { Bolt, Play, Plus, RotateCcw, Stop, X } from "../Dialog";
import { go } from "./route";

export type Entry = { id: string; context?: number; provider?: string };  // a saved model: LAN {id, context}, Remote {id, provider} (the provider fixes the context)
// the active mode's settings (cfg()); the four sampling keys are null = not sent, the provider's default
export type Agent = {
  mode: Mode; instructions: string; use_memory: boolean; generate_memory: boolean; system_prompt: string; confirm_tools: string[]; model: string; models: Entry[];
  temperature: number | null; temperature_think: number | null; top_p: number | null; top_p_think: number | null;
  answer_tokens: number; search_results: number; cmd_timeout: number; cache_days: number; slots_keep: number;
  tokens_per_call: number; fail_limit: number; search_budget: number; search_unread: number; result_chars: number; past_result_chars: number; page_chars: number;
  all_browser_tools: boolean; verified_ending: boolean;
};
export type Meta = { at: string; chat?: string; title?: string };
export type Grant = { allow: string[]; trust?: boolean; meta?: Record<string, Meta> };  // "*" = machine-wide prefixes
export type Data = { memory: string[]; permissions: Record<string, Grant>; agent: Agent; defaults: Agent; keys: Record<string, boolean>; lan_url: string; paths: Record<string, string> };
// what every page gets: the loaded settings and the helpers that save them (Settings.tsx)
export type P = {
  d: Data; a: Agent; df: Agent; s: Status; ml?: ModelList; launch: Launch;  // launch: start/stop of the local model and SearXNG (useLaunch)
  e: (k: string) => string | undefined;  // the error of the field that caused the last failed save
  save: (k: string, body: object) => Promise<boolean>;  // k names the field that shows a refusal
  sa: (k: keyof Agent, v: unknown) => Promise<boolean>;
  reset: (k: keyof Agent) => (() => void) | undefined;
  clear: () => void;  // drop the shown error
  reload: () => Promise<void>;  // after a change made outside save(): settings, status and the model list again
};
// number settings: [key, label, help, min, max, step]; the server enforces the same bounds (config.RANGES) and words the errors
export type Spec = readonly [keyof Agent, string, ReactNode, number | undefined, number | undefined, number];

// a link to another settings page (replaces the history entry: Back still leaves Settings)
export const SLink = ({ to, children }: { to: string; children: ReactNode }) =>
  <a href={"#settings/" + to} onClick={e => { e.preventDefault(); go(to); }}>{children}</a>;

export function Modal({ title, small, onClose, children }: { title: string; small?: boolean; onClose: () => void; children: ReactNode }) {
  return <Dialog label={title} head className={small ? "small" : ""} onClose={onClose}><div className="mbody">{children}</div></Dialog>;
}

// title, grey description, the control on the right; "Reset" shows only when given; id: the control's id, which names it (title) and is described by desc
// an action: a Secondary button with a leading icon (.act); with className "reset" it is a Text link in a row. Not for Primary, Cancel or danger
export const Act = ({ icon: I, className = "", children, ...p }: { icon: ComponentType<{ className?: string }>; ref?: Ref<HTMLButtonElement> } & ButtonHTMLAttributes<HTMLButtonElement>) =>
  <button {...p} className={"act " + className}><I className="ic-s" />{children}</button>;

export function Row({ id, title, desc, err, reset, children }: { id?: string; title: string; desc: ReactNode; err?: string; reset?: () => void; children?: ReactNode }) {
  return (
    <div className="item">
      <div><b>{id ? <label htmlFor={id}>{title}</label> : title}</b>{reset && <Act icon={RotateCcw} type="button" className="btn-s reset" onClick={reset}>Reset</Act>}
        <div className="muted" id={id && id + "-d"}>{desc}</div>{err && <div className="error" role="alert">{err}</div>}</div>
      {children && <div className="ctl">{children}</div>}
    </div>
  );
}

// Status icon: play (--ok) or stop (--bad), no box; a neutral spinner while busy
export const LaunchBtn = ({ label, stop, busy, disabled, onClick }: { label: string; stop?: boolean; busy?: boolean; disabled?: boolean; onClick: () => void }) =>
  <IconButton label={busy ? label.replace(/^Start/, "Starting").replace(/^Stop/, "Stopping") + "…" : label} className={"iconbtn-s sic" + (stop ? " is-stop" : "")} disabled={busy || disabled} onClick={onClick}>
    {busy ? <span className="spin" aria-hidden="true" /> : stop ? <Stop className="ic" /> : <Play className="ic" />}</IconButton>;

export function Sec({ name, children }: { name: string; children: ReactNode }) {
  return <fieldset className="fset"><legend>{name}</legend>{children}</fieldset>;
}

// a number saved on blur; nullable: empty means null (not sent), shown as the placeholder
export function Num({ p, spec: [k, label, help, min, max, step], nullable }: { p: P; spec: Spec; nullable?: boolean }) {
  const v = p.a[k] as number | null, err = p.e(k);
  return <div className="nf">
    <div><b><label htmlFor={k}>{label}</label></b>{p.reset(k) && <Act icon={RotateCcw} type="button" className="btn-s reset" onClick={p.reset(k)}>Reset</Act>}</div>
    <input type="number" id={k} aria-describedby={k + "-d"} aria-invalid={!!err || undefined} min={min} max={max} step={step} key={String(v)} defaultValue={v ?? ""} placeholder={nullable ? "Provider default" : undefined}
      onBlur={ev => { const n = nullable && ev.target.value === "" ? null : ev.target.valueAsNumber; n === v ? p.clear() : p.sa(k, n); }} />
    <div className="muted" id={k + "-d"}>{help}</div>{err && <div className="error" role="alert">{err}</div>}</div>;
}

export function Toggle({ p, k, title, desc }: { p: P; k: "use_memory" | "generate_memory" | "all_browser_tools" | "verified_ending"; title: string; desc: ReactNode }) {
  return <Row id={k} title={title} desc={desc} err={p.e(k)} reset={p.reset(k)}>
    <Switch id={k} aria-describedby={k + "-d"} checked={p.a[k]} onChange={on => p.sa(k, on)} /></Row>;
}

const SETUP = /is not set|no model selected|no context window|is not in the models list/;  // the backend's messages for a setting still to be made (llm.active, llm.endpoint)
// Test button with its result in a live region: running, then the server's text, or its error word for word
export function TestRow({ what, title, desc, done }: { what: "model" | "search"; title: string; desc: string; done?: () => void }) {  // done: after the answer (a model Test may have read its context window)
  const [t, setT] = useState<{ busy?: boolean; text: string; bad?: boolean }>();
  const run = async () => {
    setT({ busy: true, text: "Testing…" });
    setT(await post("/api/test", { what }).then(x => ({ text: x.text as string }), (x: Error) => ({ text: x.message, bad: !SETUP.test(x.message) })));  // a missing setting is a step to do, not a failure: no error color
    done?.();
  };
  return <>
    <Row title={title} desc={desc}><Act icon={Bolt} disabled={t?.busy} onClick={run}><SwapText text={t?.busy ? "Testing…" : "Test"} /></Act></Row>
    <div role="status" className={"test-out " + (t?.bad ? "error" : "muted")}>{t?.text}</div>  {/* under the row, full width: a provider's message can be long */}
  </>;
}

export function Add({ ph, onAdd, list }: { ph: string; onAdd: (v: string) => void; list?: string }) {
  const [v, setV] = useState("");
  const add = () => { if (v.trim()) { onAdd(v.trim()); setV(""); } };
  return (
    <div className="row"><input aria-label={ph} value={v} placeholder={ph} list={list} onChange={e => setV(e.target.value)} onKeyDown={e => e.key === "Enter" && add()} />
      <Act icon={Plus} onClick={add}>Add</Act></div>
  );
}

// editable list of strings: edit inline, X removes, the last row adds
export function List({ items, set, ph, note }: { items: string[]; set: (a: string[]) => void; ph: string; note?: (x: string) => ReactNode }) {
  return (
    <div className="list">
      {items.map((x, i) => (
        <div className="row" key={i}>
          <input aria-label={ph} value={x} onChange={e => set(items.map((y, j) => j === i ? e.target.value : y))} />
          {note?.(x)}
          <IconButton label="Revoke" className="iconbtn-s dng" onClick={() => set(items.filter((_, j) => j !== i))}><X /></IconButton>
        </div>
      ))}
      <Add ph={ph} onAdd={v => set([...items, v])} />
    </div>
  );
}

// "granted 17 Nov, 15:04 · title · chat id" for a tooltip; "" for old grants
export const provText = (m?: Meta) => m ? "granted " + new Date(m.at).toLocaleString("en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" })
  + (m.title ? " · " + m.title : "") + (m.chat ? " · chat " + m.chat : "") : "";
