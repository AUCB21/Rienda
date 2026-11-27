import { useState } from "react";
import { base, Mode, PROVIDER, post } from "../api";
import Dialog, { X } from "../Dialog";
import { IconButton } from "../ui";
import { Num, P, Row, Sec, SLink, Spec, TestRow } from "./ui";

const SAMPLING: Spec[] = [
  ["temperature", "Temperature", "Sampling randomness when Think is off. Lower keeps code and tool calls deterministic.", 0, 2, 0.05],
  ["temperature_think", "Temperature (Think)", "The same when Think is on.", 0, 2, 0.05],
  ["top_p", "Top-p", "Only the likeliest words that add up to this share are considered when Think is off.", 0.01, 1, 0.01],
  ["top_p_think", "Top-p (Think)", "The same when Think is on.", 0.01, 1, 0.01],
];
const ANSWER: Spec = ["answer_tokens", "Answer token cap", "Longest single reply, and the room kept free in the context for it.", 256, 32768, 256];
const MODES: [Mode, string, string][] = [
  ["local", "Local", "llama-server on this PC, started from the sidebar."],
  ["lan", "LAN", "A server on your network (llama-server, Ollama, vLLM or LM Studio). Its URL is set in Providers."],
  ["remote", "Remote", "A cloud provider. Code and files you send leave this PC."],
];
const keyMissing = (p: P, provider?: string) => !p.d.keys[PROVIDER[provider as keyof typeof PROVIDER].key];

function ModeSwitch({ p }: { p: P }) {
  const [ask, setAsk] = useState(false);  // the data-use note before the first switch to Remote
  const to = (m: Mode) => m !== p.a.mode && (m === "remote" && !localStorage.remoteNoticeOk ? setAsk(true) : p.sa("mode", m));
  return <>
    <div className="tabs" role="group" aria-label="Mode">
      {MODES.map(([m, label]) => <button key={m} type="button" className="tab" aria-pressed={p.a.mode === m} onClick={() => to(m)}>{label}</button>)}
    </div>
    <p className="muted">{MODES.find(m => m[0] === p.a.mode)![2]}</p>
    {p.e("mode") && <div className="error" role="alert">{p.e("mode")}</div>}
    {ask && <Dialog label="Before you use Remote" head className="small" onClose={() => setAsk(false)}><div className="mbody">
      <p>On Gemini's free tier, Google may use your prompts and responses to improve its products, and human reviewers may read them.</p>
      <p>Don't send sensitive, confidential or personal information.</p>
      <div className="row"><button className="primary" onClick={() => { localStorage.remoteNoticeOk = "1"; setAsk(false); p.sa("mode", "remote"); }}>Confirm</button>
        <button onClick={() => setAsk(false)}>Cancel</button></div>
    </div></Dialog>}
  </>;
}

// one selectable model: a radio (off until its context window is known), its id, the context field, and what the mode adds
function Pick({ p, id, context, onContext, children }: { p: P; id: string; context?: number | null; onContext: (n: number) => void; children?: React.ReactNode }) {
  const err = p.e("ctx:" + id);
  return <div className="mrow">
    <input type="radio" name="model" id={"m-" + id} checked={p.a.model === id} disabled={context == null} onChange={() => p.sa("model", id)} />
    <label htmlFor={"m-" + id} className="mono">{id}</label>
    <input type="number" aria-label={`Context window of ${id}`} min={1} step={1024} placeholder="Context" key={String(context)} defaultValue={context ?? ""}
      aria-describedby={context == null ? "need-" + id : undefined}
      onBlur={ev => ev.target.valueAsNumber !== context && onContext(ev.target.valueAsNumber)} />
    {children}
    {context == null && <span className="muted mrow-n" id={"need-" + id}>Enter its context window to use this model.</span>}
    {err && <div className="error mrow-n" role="alert">{err}</div>}
  </div>;
}

function Lan({ p }: { p: P }) {
  const { a, ml } = p, saved = new Map(a.models.map(m => [m.id, m.context]));
  // the context field saves the whole list; an empty one drops the entry
  const ctx = (id: string, n: number) => p.save("ctx:" + id, { agent: { models: [...a.models.filter(m => m.id !== id), ...(n ? [{ id, context: n }] : [])] } });
  const ids = ml?.mode === "lan" && !ml.error ? ml.models.map(m => m.id) : null;
  return <Sec name="Server models">
    <div className="muted">Pick the model to run. The context window is what the server was started with: the agent can't read it.</div>
    <div role="status">
      {!ml || ml.mode !== "lan" ? <p className="muted">Loading the server's models…</p>
        : ml.error?.startsWith("LAN_URL is not set") ? <p className="muted">No server URL yet. <SLink to="providers">Set it in Providers.</SLink></p>  // a setup step, not a failure
        : ml.error ? <p className="error">{ml.error} <SLink to="providers">Open Providers</SLink> <button type="button" className="reset" onClick={p.reload}>Try again</button></p>
        : !ml.models.length && <p className="muted">The server lists no models.</p>}
    </div>
    {ids && <div className="list" role="radiogroup" aria-label="Model">
      {ids.map(id => <Pick key={id} p={p} id={id} context={saved.get(id) ?? null} onContext={n => ctx(id, n)} />)}
    </div>}
    {ids && a.model && !ids.includes(a.model) && <p className="error" role="alert">The selected model, {a.model}, isn't on the server.</p>}
  </Sec>;
}

function Remote({ p }: { p: P }) {
  const { a } = p;
  const [nid, setNid] = useState(""), [prov, setProv] = useState<keyof typeof PROVIDER>("gemini"), [nctx, setNctx] = useState("");
  const [f, setF] = useState<{ ids?: string[]; err?: string; busy?: boolean }>({});
  const put = (models: P["a"]["models"], more: object = {}) => ({ agent: { models, ...more } });
  const add = async () => {
    const id = nid.trim();
    if (await p.save("add", put([...a.models, { id, provider: prov, context: nctx === "" ? null : Number(nctx) } as P["a"]["models"][0]], a.model ? {} : { model: id }))) { setNid(""); setNctx(""); }
  };
  const fetchIds = async () => {  // lists the provider's ids; their context windows aren't listed, so the field stays the user's to fill
    setF({ busy: true });
    setF(await post("/api/models/fetch", { provider: prov }).then(r => ({ ids: r.ids as string[] }), (x: Error) => ({ err: x.message })));
  };
  const free = (f.ids ?? []).filter(i => !a.models.some(m => m.id === i));
  return <Sec name="Models">
    <div className="muted">Your list. Pick the model to run; every entry needs its context window.</div>
    <div className="list" role="radiogroup" aria-label="Model">
      {a.models.map(m => <Pick key={m.id} p={p} id={m.id} context={m.context} onContext={n => p.save("ctx:" + m.id, put(a.models.map(x => x.id === m.id ? { ...x, context: n } : x)))}>
        <span className="muted mrow-p">{PROVIDER[m.provider as keyof typeof PROVIDER].name}</span>
        {keyMissing(p, m.provider) && <SLink to="providers">Key missing</SLink>}
        <IconButton label={"Remove " + m.id} title="Remove" className="iconbtn-s" onClick={() => p.save("add", put(a.models.filter(x => x.id !== m.id), a.model === m.id ? { model: "" } : {}))}><X className="ic-s" /></IconButton>
      </Pick>)}
    </div>
    {a.model && !a.models.some(m => m.id === a.model) && <p className="error" role="alert">The selected model, {a.model}, isn't in the list.</p>}
    <form className="addm" onSubmit={e => { e.preventDefault(); add(); }}>
      <input aria-label="Model id" placeholder="Model id" list="fetched-ids" value={nid} onChange={e => setNid(e.target.value)} />
      <select aria-label="Provider" value={prov} onChange={e => setProv(e.target.value as keyof typeof PROVIDER)}>
        {Object.entries(PROVIDER).map(([k, v]) => <option key={k} value={k} disabled={!v.live}>{v.name}{v.live ? "" : " (coming later)"}</option>)}
      </select>
      <input type="number" aria-label="Context window" placeholder="Context" min={1} step={1024} value={nctx} onChange={e => setNctx(e.target.value)} />
      <button className="primary" disabled={!nid.trim()}>Add</button>
      <button type="button" disabled={f.busy} onClick={fetchIds}>{f.busy ? "Fetching…" : "Fetch from provider"}</button>
    </form>
    <datalist id="fetched-ids">{free.map(i => <option key={i} value={i} />)}</datalist>
    {p.e("add") && <div className="error" role="alert">{p.e("add")}</div>}
    <div role="status" className={f.err ? "error" : "muted"}>
      {f.busy ? "Asking the provider…" : f.err ?? (f.ids && `${PROVIDER[prov].name} lists ${f.ids.length} models${free.length ? `: type in the id field to pick one, then enter its context window.` : ", all already in your list."}`)}
    </div>
  </Sec>;
}

export default function Model({ p }: { p: P }) {
  const { a, s } = p;
  return <>
    <Sec name="Mode"><ModeSwitch p={p} /></Sec>
    {a.mode === "local" && <Sec name="Running model">
      <Row title="Model" desc="Started from the sidebar; its launch script sets the context window.">
        <span className="mono" role="status">{s.running ? base(s.running) + (s.n_ctx ? ` · ${s.n_ctx.toLocaleString()} context` : "") : "None running"}</span></Row>
    </Sec>}
    {a.mode === "lan" && <Lan p={p} />}
    {a.mode === "remote" && <Remote p={p} />}
    <Sec name="Sampling and answer length">
      <div className="grid2">{SAMPLING.map(sp => <Num key={sp[0]} p={p} spec={sp} nullable />)}<Num p={p} spec={ANSWER} /></div>
    </Sec>
    <Sec name="Test">{a.mode === "local" && !s.running ? <p className="muted">Start a model from the sidebar to test it.</p> : <TestRow what="model" title="Test connection" desc={a.mode === "local" ? "Send a tiny message to the running model and measure its speed." : `Send a tiny message to ${a.model || "the selected model"} and measure its speed.`} />}</Sec>
  </>;
}
