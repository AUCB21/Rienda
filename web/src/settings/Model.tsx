import { useEffect, useRef, useState } from "react";
import { modelName, Mode, post } from "../api";
import Dialog, { Bolt, Pencil, Plus, RotateCcw, X } from "../Dialog";
import { Button, IconButton, Switch, Tabs } from "../ui";
import { LaunchBtn, Num, Own, P, RouterCfg, RouterRoute, Row, Sec, SLink, Spec, TestRow } from "./ui";

const SAMPLING: Spec[] = [
  ["temperature", "Temperature", "Sampling randomness when Think is off. Lower keeps code and tool calls deterministic.", 0, 2, 0.05],
  ["temperature_think", "Temperature (Think)", "The same when Think is on.", 0, 2, 0.05],
  ["top_p", "Top-p", "Only the likeliest words that add up to this share are considered when Think is off.", 0.01, 1, 0.01],
  ["top_p_think", "Top-p (Think)", "The same when Think is on.", 0.01, 1, 0.01],
];
const ANSWER: Spec = ["answer_tokens", "Answer token cap", "Longest single reply, and the room kept free in the context for it.", 256, 32768, 256];
const MODES: [Mode, string, string][] = [
  ["local", "Local", "A model on this PC. Start it below or from the chat header."],
  ["lan", "LAN", "A server on your network (llama-server, Ollama, vLLM or LM Studio). Its URL is set in Providers."],
  ["remote", "Remote", "A cloud provider. Code and files you send leave this PC."],
];
// one value of a model's own settings (model_settings); undefined drops it, so the mode's value applies again. err: the field that shows a refusal
const setOwn = (p: P, id: string, k: keyof Own, v: unknown, err: string = k) => {
  const { [k]: _, ...rest } = p.a.model_settings[id] ?? {};
  const next: Own = v === undefined ? rest : { ...rest, [k]: v }, all = { ...p.a.model_settings };
  if (Object.keys(next).length) all[id] = next; else delete all[id];
  return p.save(err, { agent: { model_settings: all } });
};

function ModeSwitch({ p }: { p: P }) {
  const [ask, setAsk] = useState(false);  // the data-use note before the first switch to Remote
  const to = (m: Mode) => m !== p.a.mode && (m === "remote" && !localStorage.remoteNoticeOk ? setAsk(true) : p.sa("mode", m));
  return <>
    <Tabs label="Mode" items={MODES.map(([m, l]) => [m, l] as const)} value={p.a.mode} onChange={to} />
    <p className="muted">{MODES.find(m => m[0] === p.a.mode)![2]}</p>
    {p.e("mode") && <div className="tone-bad" role="alert">{p.e("mode")}</div>}
    {ask && <Dialog label="Remote models see your files" head className="small" onClose={() => setAsk(false)}
      foot={close => <><Button type="button" data-focus onClick={close}>Stay local</Button>
        <Button variant="primary" onClick={() => { localStorage.remoteNoticeOk = "1"; setAsk(false); p.sa("mode", "remote"); }}>Use remote</Button></>}>
      <p>Messages and any file the agent reads are sent to the provider. Local models keep everything on this machine.</p>
      <p>On Gemini's free tier, Google may use them to improve its products, and human reviewers may read them. Don't send anything sensitive.</p>
    </Dialog>}
  </>;
}

// a labelled cell of a model row: the label shows only when the rows stack (<=40em); the header row labels the columns above
export const Cell = ({ label, empty, children }: { label: string; empty?: boolean; children: React.ReactNode }) => <div className={"model-cell" + (empty ? " is-empty" : "")}><span className="model-lab">{label}</span>{children}</div>;  // empty: keeps its grid column, but is gone when stacked

// a model's context window (LAN's here, Remote's in Providers): formatted text and a pencil; the number box exists only while editing (Enter or blur saves, Esc cancels, an empty box drops it)
export function Ctx({ id, context, save, clear }: { id: string; context: number | null; save: (n: number) => Promise<boolean>; clear: () => void }) {
  const [edit, setEdit] = useState(false), btn = useRef<HTMLButtonElement>(null), back = useRef(false), busy = useRef(false);
  useEffect(() => { if (!edit && back.current) { back.current = false; btn.current?.focus(); } }, [edit]);  // after Enter or Esc the pencil takes the focus back
  const open = () => { busy.current = false; setEdit(true); };
  const close = (refocus: boolean) => { back.current = refocus; setEdit(false); clear(); };  // a cancel or a save leaves no stale refusal under the row
  const commit = async (el: HTMLInputElement, refocus: boolean) => {
    if (busy.current) return;
    const n = el.value === "" ? 0 : el.valueAsNumber;
    if (Number.isNaN(n) || n === (context ?? 0)) return close(refocus);
    busy.current = true;
    if (await save(n)) close(refocus); else busy.current = false;  // a refusal shows under the row and the box stays
  };
  if (edit) return <input type="number" autoFocus aria-label={`Context window of ${id}, in tokens`} min={1} step={1024} defaultValue={context ?? ""}
    onFocus={ev => ev.target.select()} onBlur={ev => commit(ev.target, false)}
    onKeyDown={ev => { if (ev.key === "Enter") { ev.preventDefault(); commit(ev.currentTarget, true); } else if (ev.key === "Escape") { ev.stopPropagation(); busy.current = true; close(true); } }} />;
  return context == null
    ? <Button icon={Pencil} size="s" type="button" ref={btn} aria-label={"Set context window for " + id} onClick={open}>Set</Button>
    : <><span className="mono">{context.toLocaleString()}</span>
      <IconButton ref={btn} label={"Edit context window for " + id} title="Edit" onClick={open}><Pencil className="ic-s" /></IconButton></>;
}

// one selectable model: a radio (off while a LAN model still needs its context window), its id, the mode's cells, and a note or error under the row
function Pick({ p, id, need, children }: { p: P; id: string; need?: React.ReactNode; children?: React.ReactNode }) {
  const err = p.e("ctx:" + id);
  return <div className="item model-row">
    <div className="model-cell model-id">
      <input type="radio" name="model" id={"m-" + id} checked={p.a.model === id} disabled={!!need} onChange={() => p.sa("model", id)} />
      <label htmlFor={"m-" + id} className="mono">{id}</label>
    </div>
    {children}
    {need && <span className="muted model-row-note" id={"need-" + id}>{need}</span>}
    {err && <div className="tone-bad model-row-note" role="alert">{err}</div>}
  </div>;
}

export const Head = ({ cols }: { cols: string[] }) => <div className="model-head" aria-hidden="true">{cols.map((c, i) => <span key={i}>{c}</span>)}</div>;

function Lan({ p }: { p: P }) {
  const { a, ml } = p, saved = new Map(a.models.map(m => [m.id, m.context ?? null]));
  // the context box saves the whole list; an empty one drops the entry
  const ctx = (id: string, n: number) => p.save("ctx:" + id, { agent: { models: [...a.models.filter(m => m.id !== id), ...(n ? [{ id, context: n }] : [])] } });
  const ids = ml?.mode === "lan" && !ml.error ? ml.models.map(m => m.id) : null;
  return <Sec name="Server models">
    <div className="muted">Pick the model to run. The context window is what the server was started with: the agent can't read it.</div>
    <div role="status">
      {!ml || ml.mode !== "lan" ? <p className="muted">Loading the server's models…</p>
        : ml.error?.startsWith("LAN_URL is not set") ? <p className="muted">No server URL yet. <SLink to="providers">Set it in Providers.</SLink></p>  // a setup step, not a failure
        : ml.error ? <p className="tone-bad">{ml.error} <SLink to="providers">Open Providers</SLink> <Button icon={RotateCcw} size="s" type="button" onClick={p.reload}>Try again</Button></p>
        : !ml.models.length && <p className="muted">The server lists no models.</p>}
    </div>
    {ids && !!ids.length && <div className="list is-lan">
      <Head cols={["Model", "Context window (tokens)"]} />
      <div role="radiogroup" aria-label="Model">
        {ids.map(id => <Pick key={id} p={p} id={id} need={saved.get(id) == null && "Set its context window to use this model."}>
          <Cell label="Context window (tokens)"><Ctx id={id} context={saved.get(id) ?? null} save={n => ctx(id, n)} clear={p.clear} /></Cell>
        </Pick>)}
      </div>
    </div>}
    {ids && a.model && !ids.includes(a.model) && <p className="tone-bad" role="alert">The selected model, {a.model}, isn't on the server.</p>}
  </Sec>;
}

function Remote({ p }: { p: P }) {  // the list itself is edited in Providers, under each provider
  const { a, ml, d } = p, byId = new Map(d.providers.map(v => [v.id, v]));
  const win = new Map(ml?.mode === "remote" ? ml.models.map(m => [m.id, m.context]) : []);  // the one set, or read from the provider by a Test or a run; unknown until then
  return <Sec name="Models">
    {!!a.models.length && <div className="list is-remote">
      <Head cols={["Model", "Provider", "Context window"]} />
      <div role="radiogroup" aria-label="Model">
        {a.models.map(m => {
          const v = byId.get(m.provider ?? ""), n = a.model_settings[m.id]?.context ?? win.get(m.id);  // v undefined: a provider removed by hand; its id shows
          return <Pick key={m.id} p={p} id={m.id} need={!v?.window && a.model_settings[m.id]?.context == null && <>Set its context window in <SLink to="providers/Models">Providers</SLink> to use this model.</>}>
            <Cell label="Provider"><span className="muted">{v?.name ?? m.provider}</span>{(!v || !d.keys[v.key]) && <SLink to="providers">{v ? "Key missing" : "Not set up"}</SLink>}</Cell>
            <Cell label="Context window" empty={n == null}>{n != null && <span className="muted">{n.toLocaleString()} tokens</span>}</Cell>
          </Pick>;
        })}
      </div>
    </div>}
    {a.model && !a.models.some(m => m.id === a.model) && <p className="tone-bad" role="alert">The selected model, {a.model}, isn't in the list.</p>}
    <p className="muted">{!a.models.length && "No models yet. "}<SLink to="providers/Models">Add models in Providers</SLink></p>
  </Sec>;
}

// the selected model's own answer cap, reasoning effort and sampling (LAN and Remote): each model keeps its own; Reset drops the value, so the mode's applies again
function OwnSettings({ p }: { p: P }) {
  const { a } = p, id = a.model, own = a.model_settings[id] ?? {};
  if (!id || !a.models.some(m => m.id === id)) return <Sec name="Sampling and answer length"><p className="muted">Pick a model above: each model keeps its own answer cap, reasoning effort and sampling.</p></Sec>;
  const num = (sp: Spec, nullable?: boolean) => { const k = sp[0] as keyof Own;
    return <Num key={k} p={p} spec={sp} nullable={nullable} save={n => setOwn(p, id, k, n)} reset={k in own ? () => setOwn(p, id, k, undefined) : undefined} />; };
  const err = p.e("reasoning_effort");
  return <Sec name="Sampling and answer length">
    <div className="muted">For <span className="mono">{id}</span> only: each model keeps its own values.</div>
    <div className="grid2">
      {num(ANSWER)}
      <div className="num-field">
        <div><b><label htmlFor="reasoning_effort">Reasoning effort</label></b></div>
        <select id="reasoning_effort" aria-describedby="reasoning_effort-d" value={own.reasoning_effort ?? ""} onChange={e => setOwn(p, id, "reasoning_effort", e.target.value || undefined)}>
          <option value="">Not sent</option>
          {p.d.efforts.map(x => <option key={x} value={x}>{x[0].toUpperCase() + x.slice(1)}</option>)}
        </select>
        <div className="muted" id="reasoning_effort-d">Not every provider takes it.</div>
        {err && <div className="tone-bad" role="alert">{err}</div>}
      </div>
      {SAMPLING.map(sp => num(sp, true))}
    </div>
  </Sec>;
}

function SmartRouter({ p }: { p: P }) {
  const { a, s, d } = p;
  const avail = a.mode === "local" ? s.models : a.models.map(m => m.id);
  const labelOf = (id: string) => a.mode === "local" ? modelName(id) : id;
  const [draft, setDraft] = useState<RouterCfg>(a.router);
  const [trainMsg, setTrainMsg] = useState<{ busy?: boolean; text: string; bad?: boolean }>();
  useEffect(() => setDraft(a.router), [a.mode, a.router]);
  const info = d.router_info;
  const preset = info?.preset;
  const err = p.e("router");

  const saveRouter = (next: RouterCfg) => p.save("router", { agent: { router: next } });
  const toggle = (on: boolean) => {
    if (on && draft.routes.length < 2 && preset) return saveRouter({ ...preset, enabled: true });
    return saveRouter({ ...draft, enabled: on });
  };
  const setRoute = (i: number, patch: Partial<RouterRoute>) =>
    setDraft(r => ({ ...r, routes: r.routes.map((x, j) => j === i ? { ...x, ...patch } : x) }));
  const addRoute = () => setDraft(r => ({
    ...r,
    default: r.default || avail[0] || "",
    routes: [...r.routes, { name: `route_${r.routes.length + 1}`, model: avail[r.routes.length % Math.max(1, avail.length)] ?? "", examples: ["Describe tasks for this model"] }],
  }));
  const delRoute = (i: number) => setDraft(r => ({ ...r, routes: r.routes.filter((_, j) => j !== i) }));
  const train = async () => {
    setTrainMsg({ busy: true, text: "Training…" });
    setTrainMsg(await post("/api/router/train").then(
      r => ({ text: `Trained on ${r.samples} examples (${r.feedback_used} feedback) · LOO accuracy ${Math.round(r.loo_accuracy * 100)}%` }),
      (e: Error) => ({ text: e.message, bad: true }),
    ));
    p.reload();
  };

  return <Sec name="Smart Router">
    <Row id="router-on" title="Auto-route by task" err={err}
      desc={a.mode === "local"
        ? "Auto-switches local models on new chats and suggests a 1-click session handoff mid-chat when the task shifts."
        : `Routes among the models configured in ${a.mode.toUpperCase()} mode using Granite 107M embeddings.`}>
      <Switch id="router-on" aria-describedby="router-on-d" checked={a.router.enabled} disabled={avail.length < 2 && !a.router.enabled} onChange={toggle} />
    </Row>
    {avail.length < 2 && <p className="muted">Add at least 2 models in this mode to enable the router.</p>}
    {avail.length >= 2 && <>
      <div className="router-bar">
        <label className="router-def">
          <span className="muted">Default model</span>
          <select value={draft.default} onChange={e => setDraft({ ...draft, default: e.target.value })}>
            <option value="">Select default…</option>
            {avail.map(id => <option key={id} value={id}>{labelOf(id)}</option>)}
          </select>
        </label>
        {preset && <Button size="s" type="button" onClick={() => saveRouter(preset)}>Load Fable-5 + FEE preset</Button>}
      </div>
      <div className="router-list">
        {draft.routes.map((rt, i) => <div key={i} className="router-card">
          <div className="router-card-head">
            <input aria-label="Route name" value={rt.name} placeholder="route_name" onChange={e => setRoute(i, { name: e.target.value })} />
            <select aria-label="Target model" value={rt.model} onChange={e => setRoute(i, { model: e.target.value })}>
              <option value="">Select model…</option>
              {avail.map(id => <option key={id} value={id}>{labelOf(id)}</option>)}
            </select>
            <IconButton label="Remove route" title="Remove route" onClick={() => delRoute(i)}><X className="ic-s" /></IconButton>
          </div>
          <textarea aria-label={`Examples for ${rt.name}`} rows={3} value={rt.examples.join("\n")}
            placeholder="One example prompt per line (Spanish or English)"
            onChange={e => setRoute(i, { examples: e.target.value.split("\n").map(x => x.trim()).filter(Boolean) })} />
        </div>)}
      </div>
      <div className="router-actions">
        <Button icon={Plus} size="s" type="button" onClick={addRoute}>Add route</Button>
        <Button size="s" variant="primary" type="button" onClick={() => saveRouter(draft)}>Save routes</Button>
        {a.router.routes.length >= 2 && <Button icon={Bolt} size="s" type="button" disabled={trainMsg?.busy} onClick={train}>
          {info?.trained ? "Retrain classifier" : "Train classifier"}
        </Button>}
        <span className="muted">
          {info?.trained ? "Neural head active" : "Prototype mode"}
          {info?.feedback_count ? ` · ${info.feedback_count} feedback` : ""}
        </span>
      </div>
      {trainMsg && <div role="status" className={"test-out " + (trainMsg.bad ? "tone-bad" : "muted")}>{trainMsg.text}</div>}
    </>}
  </Sec>;
}

export default function Model({ p }: { p: P }) {
  const { a, s } = p;
  return <>
    <Sec name="Mode"><ModeSwitch p={p} /></Sec>
    {a.mode === "local" && <Sec name="Running model">
      <Row title="Model" desc="Its launch script sets the context window.">
        <span className={s.running ? "mono" : undefined} role="status">{s.running ? modelName(s.running) + (s.n_ctx ? ` · ${s.n_ctx.toLocaleString()} context` : "") : "None running"}</span></Row>
      {s.models.map(m => {
        const on = m === s.running, l = p.launch;
        return <Row key={m} title={modelName(m)} desc={on ? (s.health === "ready" ? "Running" : "Loading…") : "Stopped"} err={l.errKey === (on ? "stop" : "start:" + m) ? l.err : undefined}>
          {on ? <LaunchBtn label={"Stop " + modelName(m)} stop busy={l.pend === "stop"} onClick={l.stop} />
            : <LaunchBtn label={"Start " + modelName(m)} busy={l.pend === "start:" + m} disabled={s.health !== "stopped" || !!l.pend} onClick={() => l.start(m)} />}</Row>;
      })}
      {!s.models.length && <p className="muted">No models in strata/modelos/.</p>}
      {p.launch.stray && <Row title="Stop model" desc="A model is up that wasn't started from this list." err={p.launch.errKey === "stop" ? p.launch.err : undefined}>
        <LaunchBtn label="Stop model" stop busy={p.launch.pend === "stop"} onClick={p.launch.stop} /></Row>}
    </Sec>}
    {a.mode === "lan" && <Lan p={p} />}
    {a.mode === "remote" && <Remote p={p} />}
    <SmartRouter p={p} />
    {a.mode === "local" ? <Sec name="Answer length"><div className="grid2"><Num p={p} spec={ANSWER} /></div></Sec> : <OwnSettings p={p} />}
    <Sec name="Test">{a.mode === "local" && !s.running ? <p className="muted">Start a model above to test it.</p> : <TestRow what="model" done={p.reload} title="Test connection" desc={a.mode === "local" ? "Send a tiny message to the running model and measure its speed." : `Send a tiny message to ${a.model || "the selected model"} and measure its speed.`} />}</Sec>
  </>;
}
