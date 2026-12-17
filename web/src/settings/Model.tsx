import { useEffect, useRef, useState } from "react";
import { modelName, Mode, PROVIDER, post } from "../api";
import Dialog, { Pencil, Plus, RefreshCw, RotateCcw, X } from "../Dialog";
import { Button, IconButton, SwapText, Tabs } from "../ui";
import { LaunchBtn, Num, P, Row, Sec, SLink, Spec, TestRow } from "./ui";

const SAMPLING: Spec[] = [
  ["temperature", "Temperature", "Sampling randomness when Think is off. Lower keeps code and tool calls deterministic.", 0, 2, 0.05],
  ["temperature_think", "Temperature (Think)", "The same when Think is on.", 0, 2, 0.05],
  ["top_p", "Top-p", "Only the likeliest words that add up to this share are considered when Think is off.", 0.01, 1, 0.01],
  ["top_p_think", "Top-p (Think)", "The same when Think is on.", 0.01, 1, 0.01],
];
const ANSWER: Spec = ["answer_tokens", "Answer token cap", "Longest single reply, and the room kept free in the context for it.", 256, 32768, 256];
const MODES: [Mode, string, string][] = [
  ["local", "Local", "llama-server on this PC. Start it below or from the chat header."],
  ["lan", "LAN", "A server on your network (llama-server, Ollama, vLLM or LM Studio). Its URL is set in Providers."],
  ["remote", "Remote", "A cloud provider. Code and files you send leave this PC."],
];
const known = (provider?: string) => PROVIDER[provider as keyof typeof PROVIDER] as (typeof PROVIDER)[keyof typeof PROVIDER] | undefined;  // a provider the backend added at runtime (the bench's nvidia) isn't in this table
const keyMissing = (p: P, provider?: string) => { const k = known(provider); return !!k && !p.d.keys[k.key]; };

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
const Cell = ({ label, empty, children }: { label: string; empty?: boolean; children: React.ReactNode }) => <div className={"model-cell" + (empty ? " is-empty" : "")}><span className="model-lab">{label}</span>{children}</div>;  // empty: keeps its grid column, but is gone when stacked

// a LAN model's context window: formatted text and a pencil; the number box exists only while editing (Enter or blur saves, Esc cancels, an empty box drops it)
function Ctx({ id, context, save, clear }: { id: string; context: number | null; save: (n: number) => Promise<boolean>; clear: () => void }) {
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
function Pick({ p, id, need, children }: { p: P; id: string; need?: boolean; children?: React.ReactNode }) {
  const err = p.e("ctx:" + id);
  return <div className="item model-row">
    <div className="model-cell model-id">
      <input type="radio" name="model" id={"m-" + id} checked={p.a.model === id} disabled={need} onChange={() => p.sa("model", id)} />
      <label htmlFor={"m-" + id} className="mono">{id}</label>
    </div>
    {children}
    {need && <span className="muted model-row-note" id={"need-" + id}>Set its context window to use this model.</span>}
    {err && <div className="tone-bad model-row-note" role="alert">{err}</div>}
  </div>;
}

const Head = ({ cols }: { cols: string[] }) => <div className="model-head" aria-hidden="true">{cols.map((c, i) => <span key={i}>{c}</span>)}</div>;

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
        {ids.map(id => <Pick key={id} p={p} id={id} need={saved.get(id) == null}>
          <Cell label="Context window (tokens)"><Ctx id={id} context={saved.get(id) ?? null} save={n => ctx(id, n)} clear={p.clear} /></Cell>
        </Pick>)}
      </div>
    </div>}
    {ids && a.model && !ids.includes(a.model) && <p className="tone-bad" role="alert">The selected model, {a.model}, isn't on the server.</p>}
  </Sec>;
}

function Remote({ p }: { p: P }) {
  const { a, ml } = p;
  const [nid, setNid] = useState(""), [prov, setProv] = useState<keyof typeof PROVIDER>("gemini");
  const win = new Map(ml?.mode === "remote" ? ml.models.map(m => [m.id, m.context]) : []);  // read from the provider by a Test or a run; unknown until then
  const [f, setF] = useState<{ ids?: string[]; err?: string; busy?: boolean }>({});
  const put = (models: P["a"]["models"], more: object = {}) => ({ agent: { models, ...more } });
  const add = async () => {
    const id = nid.trim();
    if (await p.save("add", put([...a.models, { id, provider: prov }], a.model ? {} : { model: id }))) setNid("")
  };
  const fetchIds = async () => {  // lists the provider's ids to pick from
    setF({ busy: true });
    setF(await post("/api/models/fetch", { provider: prov }).then(r => ({ ids: r.ids as string[] }), (x: Error) => ({ err: x.message })));
  };
  const free = (f.ids ?? []).filter(i => !a.models.some(m => m.id === i));
  return <Sec name="Models">
    <div className="muted">Your list. Pick the model to run. A model's context window is fixed by its provider: Rienda reads it the first time you test or use the model.</div>
    <div className="list is-remote">
      <Head cols={["Model", "Provider", "Context window", ""]} />
      <div role="radiogroup" aria-label="Model">
        {a.models.map(m => <Pick key={m.id} p={p} id={m.id}>
          <Cell label="Provider"><span className="muted">{known(m.provider)?.name ?? m.provider}</span>{keyMissing(p, m.provider) && <SLink to="providers">Key missing</SLink>}</Cell>
          <Cell label="Context window" empty={win.get(m.id) == null}>{win.get(m.id) != null && <span className="muted">{win.get(m.id)!.toLocaleString()} tokens</span>}</Cell>
          <div className="model-cell model-act"><IconButton label={"Remove " + m.id} title="Remove" tone="danger" onClick={() => p.save("add", put(a.models.filter(x => x.id !== m.id), a.model === m.id ? { model: "" } : {}))}><X className="ic-s" /></IconButton></div>
        </Pick>)}
      </div>
    </div>
    {a.model && !a.models.some(m => m.id === a.model) && <p className="tone-bad" role="alert">The selected model, {a.model}, isn't in the list.</p>}
    <form className="addm" onSubmit={e => { e.preventDefault(); add(); }}>
      <input aria-label="Model id" placeholder="Model id" list="fetched-ids" value={nid} onChange={e => setNid(e.target.value)} />
      <select aria-label="Provider" value={prov} onChange={e => setProv(e.target.value as keyof typeof PROVIDER)}>
        {Object.entries(PROVIDER).map(([k, v]) => <option key={k} value={k} disabled={!v.live}>{v.name}{v.live ? "" : " (coming later)"}</option>)}
      </select>
      <Button icon={Plus} disabled={!nid.trim()}>Add</Button>
      <Button icon={RefreshCw} type="button" disabled={f.busy} onClick={fetchIds}><SwapText text={f.busy ? "Fetching…" : "Fetch from provider"} /></Button>
    </form>
    <datalist id="fetched-ids">{free.map(i => <option key={i} value={i} />)}</datalist>
    {p.e("add") && <div className="tone-bad" role="alert">{p.e("add")}</div>}
    <div role="status" className={f.err ? "tone-bad" : "muted"}>
      {f.busy ? "Asking the provider…" : f.err ?? (f.ids && `${PROVIDER[prov].name} lists ${f.ids.length} models${free.length ? `: type in the id field to pick one.` : ", all already in your list."}`)}
    </div>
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
    <Sec name={a.mode === "local" ? "Answer length" : "Sampling and answer length"}>
      <div className="grid2">{a.mode !== "local" && SAMPLING.map(sp => <Num key={sp[0]} p={p} spec={sp} nullable />)}<Num p={p} spec={ANSWER} /></div>
    </Sec>
    <Sec name="Test">{a.mode === "local" && !s.running ? <p className="muted">Start a model above to test it.</p> : <TestRow what="model" done={p.reload} title="Test connection" desc={a.mode === "local" ? "Send a tiny message to the running model and measure its speed." : `Send a tiny message to ${a.model || "the selected model"} and measure its speed.`} />}</Sec>
  </>;
}
