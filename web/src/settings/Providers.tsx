import { ReactNode, useEffect, useRef, useState } from "react";
import { post } from "../api";
import { Pencil, Plus, RefreshCw, X } from "../Dialog";
import { Cell, Ctx, Head } from "./Model";
import { P, Provider, Row, Sec } from "./ui";
import { Button, IconButton, SwapText } from "../ui";

// a key is write-only: its state is "Set" or "Not set". The typed value lives in the input alone (never in React state) and is emptied once saved
function KeyRow({ p, name, title, desc }: { p: P; name: string; title: string; desc: ReactNode }) {
  const set = p.d.keys[name], [edit, setEdit] = useState(false), [err, setErr] = useState("");
  const [typed, setTyped] = useState(false);  // whether the input has text (the text itself is never kept): Save turns accent only then, so a view has one accent
  const ref = useRef<HTMLInputElement>(null);
  const put = async (value: string) => {
    const r = await post("/api/keys", { name, value }).catch((x: Error) => ({ error: x.message }));
    setErr(r.error ?? "");
    if (r.error) return;
    if (ref.current) ref.current.value = "";
    setTyped(false);
    setEdit(false);
    await p.reload();
  };
  const editing = !set || edit;
  return <Row id={editing ? name : undefined} title={title} desc={<>{desc} <b>{set ? "Set" : "Not set"}.</b></>} err={err}>
    {editing ? <form className="row" onSubmit={e => { e.preventDefault(); ref.current!.value && put(ref.current!.value); }}>
      <input ref={ref} id={name} type="password" autoComplete="off" aria-describedby={name + "-d"} placeholder={set ? "New key" : "Paste the key"} onChange={e => setTyped(!!e.target.value)} />
      <Button variant={typed ? "primary" : "text"}>Save</Button>
      {set && <Button type="button" onClick={() => { ref.current!.value = ""; setTyped(false); setEdit(false); setErr(""); }}>Cancel</Button>}
    </form> : <div className="row">
      <Button icon={Pencil} onClick={() => setEdit(true)}>Replace</Button>
      <Button arm="Remove key?" onClick={() => put("")}>Remove</Button>
    </div>}
  </Row>;
}

// one provider's models in Remote's list, edited in any mode: the chosen ones, then its ids to pick from. auto: ask for the ids at once (the user picked this provider), else when the field takes the focus
function ProviderModels({ p, v, auto }: { p: P; v: Provider; auto: boolean }) {
  const r = p.d.remote, mine = r.models.filter(m => m.provider === v.id), k = "models", keyed = p.d.keys[v.key];
  const [q, setQ] = useState(""), [f, setF] = useState<{ ids?: string[]; err?: string; busy?: boolean }>({});
  const list = async () => {
    if (!keyed || f.busy) return;
    setF({ busy: true });
    setF(await post("/api/models/fetch", { provider: v.id }).then(x => ({ ids: x.ids as string[] }), (x: Error) => ({ err: x.message })));
  };
  useEffect(() => { if (auto) list(); }, []);
  const typed = q.trim(), hits = f.ids?.filter(i => !r.models.some(m => m.id === i) && i.toLowerCase().includes(typed.toLowerCase())) ?? [];
  const pick = !typed ? "" : hits.length === 1 ? hits[0] : hits.includes(typed) || !hits.length ? typed : "";  // what Add adds: the only match, or an id typed whole
  const add = async (id: string) => { if (id && await p.save(k, { remote: { models: [...r.models, { id, provider: v.id }], ...(r.model ? {} : { model: id }) } })) setQ(""); };
  const remove = (m: string) => {  // the model and its own settings go together
    const { [m]: _, ...own } = r.model_settings;
    p.save(k, { remote: { models: r.models.filter(x => x.id !== m), model_settings: own, ...(r.model === m ? { model: "" } : {}) } });
  };
  const ctx = (m: string, n: number) => {
    const { [m]: { context: _, ...own } = {}, ...all } = r.model_settings, next = n ? { ...own, context: n } : own;
    return p.save("ctx:" + m, { remote: { model_settings: Object.keys(next).length ? { ...all, [m]: next } : all } });
  };
  return <>
    {!!mine.length && <div className="list is-prov">
      {!v.window && <Head cols={["Model", "Context window", ""]} />}
      {mine.map(m => <div key={m.id} className="item model-row">
        <div className="model-cell model-id"><span className="mono">{m.id}</span></div>
        <Cell label="Context window" empty={v.window}>{!v.window && <Ctx id={m.id} context={r.model_settings[m.id]?.context ?? null} save={n => ctx(m.id, n)} clear={p.clear} />}</Cell>
        <div className="model-cell model-act"><IconButton label={"Remove " + m.id} title="Remove" tone="danger" onClick={() => remove(m.id)}><X className="ic-s" /></IconButton></div>
        {p.e("ctx:" + m.id) && <div className="tone-bad model-row-note" role="alert">{p.e("ctx:" + m.id)}</div>}
      </div>)}
    </div>}
    <form className="addm" onSubmit={e => { e.preventDefault(); add(pick); }}>
      <input aria-label={"Model id for " + v.name} placeholder="Search or type a model id" value={q} onFocus={() => f.ids || list()} onChange={e => setQ(e.target.value)} />
      <Button icon={Plus} disabled={!pick}>Add</Button>
      <Button icon={RefreshCw} type="button" disabled={f.busy || !keyed} onClick={list}><SwapText text={f.busy ? "Fetching…" : "Fetch from provider"} /></Button>
    </form>
    {p.e(k) && <div className="tone-bad" role="alert">{p.e(k)}</div>}
    <div role="status" className={f.err ? "tone-bad" : "muted"}>{f.busy ? "Loading its models…" : f.err ?? (!keyed ? "Set its key to list its models, or type an id." : f.ids && `${hits.length} to add`)}</div>
    {!!hits.length && <div className="pick-list" role="group" aria-label={"Models of " + v.name}>
      {hits.map(i => <button key={i} type="button" className="ri mono" aria-label={"Add " + i} onClick={() => add(i)}><Plus className="ic" />{i}</button>)}
    </div>}
  </>;
}

function Models({ p }: { p: P }) {
  const [id, setId] = useState<string>(), v = p.d.providers.find(x => x.id === id) ?? p.d.providers[0];  // a removed provider falls back to the first
  return <Sec name="Models">
    <Row id="models-of" title="Provider" desc="Its models, for Remote mode.">
      <select id="models-of" value={v.id} onChange={e => { p.clear(); setId(e.target.value); }}>{p.d.providers.map(x => <option key={x.id} value={x.id}>{x.name}</option>)}</select>
    </Row>
    <ProviderModels key={v.id} p={p} v={v} auto={!!id} />
  </Sec>;
}

// a provider added here: its base URL (saved on blur), its key, and Remove (refused while a Remote model still uses it; the key stays until removed above)
function Added({ p, v }: { p: P; v: Provider }) {
  const others = Object.fromEntries(Object.entries(p.a.providers).filter(([k]) => k !== v.id));
  const url = (u: string) => u === v.url ? p.clear() : p.save("url:" + v.id, { agent: { providers: { ...p.a.providers, [v.id]: { name: v.name, url: u } } } });
  return <Sec name={v.name}>
    <Row id={"url-" + v.id} title="Base URL" desc="Its OpenAI-compatible API, usually ending in /v1. Model ids are listed from its /models." err={p.e("url:" + v.id)}>
      <input id={"url-" + v.id} type="url" aria-describedby={"url-" + v.id + "-d"} key={v.url} defaultValue={v.url} onBlur={ev => url(ev.target.value.trim())} />
    </Row>
    <KeyRow p={p} name={v.key} title={v.name + " key"} desc={<>Used in Remote mode. Saved as <span className="mono">{v.key}</span> in Rienda's .env.</>} />
    <Row title="Remove provider" desc="Remove its models below first. Its key stays saved until you remove it above." err={p.e("rm:" + v.id)}>
      <Button arm={"Remove " + v.name + "?"} disabled={p.d.remote.models.some(m => m.provider === v.id)} onClick={() => p.save("rm:" + v.id, { agent: { providers: others } })}>Remove</Button>
    </Row>
  </Sec>;
}

const OTHER = "";  // the select's "any OpenAI-compatible endpoint": named by the user
const slug = (name: string) => name.toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_+|_+$/g, "");  // the id, which names the key: "Together AI" -> together_ai -> TOGETHER_AI_API_KEY

// pick NVIDIA build (its URL filled in) or any OpenAI-compatible endpoint, then Add; its key is pasted in the section that appears for it
function AddProvider({ p }: { p: P }) {
  const free = Object.entries(p.d.presets).filter(([k]) => !p.d.providers.some(x => x.id === k));
  const [kind, setKind] = useState(free[0]?.[0] ?? OTHER), [name, setName] = useState(free[0]?.[1].name ?? ""), [url, setUrl] = useState(free[0]?.[1].url ?? "");
  const [err, setErr] = useState("");
  const pick = (k: string) => { setKind(k); setName(p.d.presets[k]?.name ?? ""); setUrl(p.d.presets[k]?.url ?? ""); setErr(""); };
  const id = kind || slug(name);
  const add = async () => {
    if (p.d.providers.some(x => x.id === id)) return setErr(`${name.trim()} is already a provider.`);
    setErr("");
    if (await p.save("prov-add", { agent: { providers: { ...p.a.providers, [id]: { name: name.trim(), url: url.trim() } } } })) pick(free.find(([k]) => k !== id)?.[0] ?? OTHER);
  };
  return <Sec name="Add a provider">
    <div className="muted">Any OpenAI-compatible API. Its key is saved as <span className="mono">{id ? id.toUpperCase() + "_API_KEY" : "NAME_API_KEY"}</span>.</div>
    <form className="addm" onSubmit={e => { e.preventDefault(); add(); }}>
      <select aria-label="Provider" value={kind} onChange={e => pick(e.target.value)}>
        {free.map(([k, v]) => <option key={k} value={k}>{v.name}</option>)}
        <option value={OTHER}>Other OpenAI-compatible…</option>
      </select>
      <input aria-label="Name" placeholder="Name" value={name} onChange={e => setName(e.target.value)} />
      <input type="url" aria-label="Base URL" placeholder="https://host/v1" value={url} onChange={e => setUrl(e.target.value)} />
      <Button icon={Plus} disabled={!name.trim() || !url.trim()}>Add</Button>
    </form>
    {(err || p.e("prov-add")) && <div className="tone-bad" role="alert">{err || p.e("prov-add")}</div>}
  </Sec>;
}

export default function Providers({ p }: { p: P }) {
  const [err, setErr] = useState("");
  const url = async (value: string) => {
    if (value === p.d.lan_url) return setErr("");
    const r = await post("/api/keys", { name: "LAN_URL", value }).catch((x: Error) => ({ error: x.message }));
    setErr(r.error ?? "");
    await p.reload();
  };
  return <>
    <Sec name="Gemini">
      <KeyRow p={p} name="GEMINI_API_KEY" title="Gemini key" desc="Used in Remote mode." />
      <p className="muted">On Gemini's free tier, Google may use prompts and responses to improve its products, and human reviewers may read them. Don't send sensitive, confidential or personal information.</p>
    </Sec>
    {p.d.providers.filter(v => v.id !== "gemini").map(v => v.builtin
      ? <Sec key={v.id} name={v.name}><KeyRow p={p} name={v.key} title={v.name + " key"} desc="Used in Remote mode." /></Sec>
      : <Added key={v.id} p={p} v={v} />)}
    <AddProvider p={p} />
    <Models p={p} />
    <Sec name="LAN server">
      <Row id="LAN_URL" title="Server URL" desc="Where the server listens, as http://host:port/v1: the same form for llama-server, Ollama, vLLM and LM Studio." err={err}>
        <input id="LAN_URL" type="url" aria-describedby="LAN_URL-d" placeholder="http://192.168.1.20:8080/v1" key={p.d.lan_url} defaultValue={p.d.lan_url}
          onBlur={ev => url(ev.target.value.trim())} />
      </Row>
      <KeyRow p={p} name="LAN_API_KEY" title="Server key" desc="Optional: only if the server asks for one." />
    </Sec>
  </>;
}
