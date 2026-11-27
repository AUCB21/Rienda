import { IconButton } from "./ui";
import { ReactNode, useEffect, useState } from "react";
import { get, post, Status } from "./api";
import Dialog, { X } from "./Dialog";

type Agent = { instructions: string; use_memory: boolean; generate_memory: boolean; system_prompt: string; confirm_tools: string[] } & Record<Spec[0], number>;
// number settings per section: [key, label, help, min, max, step]; the server enforces the same bounds (config.RANGES) and words the errors
const MODEL = [
  ["temperature", "Temperature", "Sampling randomness when Think is off. Lower keeps code and tool calls deterministic.", 0, 2, 0.05],
  ["temperature_think", "Temperature (Think)", "The same when Think is on.", 0, 2, 0.05],
  ["top_p", "Top-p", "Only the likeliest words that add up to this share are considered when Think is off.", 0.01, 1, 0.01],
  ["top_p_think", "Top-p (Think)", "The same when Think is on.", 0.01, 1, 0.01],
  ["answer_tokens", "Answer token cap", "Longest single reply, and the room kept free in the context for it.", 256, 32768, 256],
] as const;
const SEARCH = [["search_results", "Results per search", "How many hits a web search gives the agent.", 1, 20, 1]] as const;
const ADVANCED = [
  ["tokens_per_call", "Context tokens per tool call", "A run may make context size ÷ this many tool calls (64K ÷ 512 = 128 calls).", 16, undefined, 16],
  ["cmd_timeout", "Command timeout (s)", "Seconds a command may run before it is stopped.", 1, 3600, 10],
  ["result_chars", "Tool result size (chars)", "Longer tool results are cut with a marker. The model reads roughly 400 characters a second.", 1000, undefined, 1000],
  ["cache_days", "Tool cache (days)", "How long a chat reuses identical searches and pages before refetching.", 0, 365, 1],
  ["slots_keep", "Prompt-cache files kept", "Saved prompt caches (~700 MB each) kept on disk for fast chat switching.", 1, 50, 1],
] as const;
type Spec = typeof MODEL[number] | typeof SEARCH[number] | typeof ADVANCED[number];
type Meta = { at: string; chat?: string; title?: string };
type Grant = { allow: string[]; trust?: boolean; meta?: Record<string, Meta> };  // "*" = machine-wide prefixes
// "granted 17 Nov, 15:04 · title", the full time and chat id as tooltip; nothing for old grants
const Prov = ({ m }: { m?: Meta }) => m && <span className="muted" title={`${m.at}${m.chat ? " · chat " + m.chat : ""}`}>
  granted {new Date(m.at).toLocaleString("en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" })}{m.title && " · " + m.title}</span>;
type Data = { memory: string[]; permissions: Record<string, Grant>; agent: Agent; defaults: Agent; paths: Record<string, string> };

function Modal({ title, small, onClose, children }: { title: string; small?: boolean; onClose: () => void; children: ReactNode }) {
  return <Dialog label={title} head className={small ? "small" : ""} onClose={onClose}><div className="mbody">{children}</div></Dialog>;
}

// title, grey description, the control on the right; "Reset" shows only when given; id: the control's id, which names it (title) and is described by desc
function Row({ id, title, desc, err, reset, children }: { id?: string; title: string; desc: string; err?: string; reset?: () => void; children: ReactNode }) {
  return (
    <div className="item">
      <div><b>{id ? <label htmlFor={id}>{title}</label> : title}</b>{reset && <button type="button" className="reset" onClick={reset}>Reset</button>}
        <div className="muted" id={id && id + "-d"}>{desc}</div><div className="error">{err}</div></div>
      <div className="ctl">{children}</div>
    </div>
  );
}

function Sec({ name, children }: { name: string; children: ReactNode }) {
  return <fieldset className="fset"><legend>{name}</legend>{children}</fieldset>;
}

function Add({ ph, onAdd, list }: { ph: string; onAdd: (v: string) => void; list?: string }) {
  const [v, setV] = useState("");
  const add = () => { if (v.trim()) { onAdd(v.trim()); setV(""); } };
  return (
    <div className="row"><input aria-label={ph} value={v} placeholder={ph} list={list} onChange={e => setV(e.target.value)} onKeyDown={e => e.key === "Enter" && add()} />
      <button onClick={add}>Add</button></div>
  );
}

// editable list of strings: edit inline, X removes, the last row adds
function List({ items, set, ph, note }: { items: string[]; set: (a: string[]) => void; ph: string; note?: (x: string) => ReactNode }) {
  return (
    <div className="list">
      {items.map((x, i) => (
        <div className="row" key={i}>
          <input aria-label={ph} value={x} onChange={e => set(items.map((y, j) => j === i ? e.target.value : y))} />
          {note?.(x)}
          <IconButton label="Revoke" onClick={() => set(items.filter((_, j) => j !== i))}><X /></IconButton>
        </div>
      ))}
      <Add ph={ph} onAdd={v => set([...items, v])} />
    </div>
  );
}

export default function Settings({ projects, onClose }: { projects: Status["projects"]; onClose: () => void }) {
  const [d, setD] = useState<Data>();
  const [err, setErr] = useState({ k: "", m: "" });  // the last error and the control (key) that caused it
  const [sub, setSub] = useState<"memory" | "import" | "perms" | "prompt">();
  const [list, setList] = useState<string[]>([]);  // facts being edited in the memory modal
  const [perms, setPerms] = useState<Data["permissions"]>({});
  const [text, setText] = useState("");
  const [tests, setTests] = useState<Record<string, { busy?: boolean; text: string; bad?: boolean }>>({});  // Test buttons: model, search
  const load = () => get("/api/settings").then((x: Data) => setD(x));
  useEffect(() => { load(); }, []);
  if (!d) return null;
  const { agent: a, defaults: df } = d;
  const e = (k: string) => err.k === k ? err.m : undefined;
  const save = async (k: string, body: object) => {  // the server answers {ok} or {error}; true when saved
    const r = await post("/api/settings", body).catch((x: Error) => ({ ok: false, error: x.message }));  // a refused value (400) shows inline
    setErr({ k, m: r.error ?? "" });
    if (r.ok) await load();
    return !!r.ok;
  };
  const sa = (k: keyof Agent, v: unknown) => save(k, { agent: { [k]: v } });
  const reset = (k: keyof Agent) => JSON.stringify(a[k]) !== JSON.stringify(df[k]) ? () => sa(k, df[k]) : undefined;
  const open = (s: typeof sub, l: string[] = [], t = "") => { setSub(s); setList(l); setText(t); setErr({ k: "", m: "" }); };
  const toggle = (k: "use_memory" | "generate_memory") => <input type="checkbox" role="switch" id={k} aria-describedby={k + "-d"} className="switch" checked={a[k]} onChange={ev => sa(k, ev.target.checked)} />;
  const field = ([k, label, help, min, max, step]: Spec) => <div className="nf" key={k}>
    <div><b><label htmlFor={k}>{label}</label></b>{reset(k) && <button type="button" className="reset" onClick={reset(k)}>Reset</button>}</div>
    <input type="number" id={k} aria-describedby={k + "-d"} min={min} max={max} step={step} key={a[k]} defaultValue={a[k]} onBlur={ev => ev.target.valueAsNumber === a[k] ? setErr({ k: "", m: "" }) : sa(k, ev.target.valueAsNumber)} />
    <div className="muted" id={k + "-d"}>{help}</div><div className="error">{e(k)}</div></div>;
  const test = async (what: string) => {
    setTests(t => ({ ...t, [what]: { busy: true, text: "" } }));
    const r = await post("/api/test", { what }).then(x => ({ text: x.text }), (x: Error) => ({ text: x.message, bad: true }));
    setTests(t => ({ ...t, [what]: r }));
  };
  const testRow = (what: string, title: string, desc: string) => <Row title={title} desc={desc}>
    <button disabled={tests[what]?.busy} onClick={() => test(what)}>{tests[what]?.busy ? "Testing…" : "Test"}</button>
    <div role="status" className={tests[what]?.bad ? "error" : "muted"}>{tests[what]?.text}</div></Row>;
  const done = async (k: string, body: object) => (await save(k, body)) && setSub(undefined);
  const closePerms = () => (JSON.stringify(perms) === JSON.stringify(d.permissions) || confirm("Discard changes?")) && setSub(undefined);  // Esc, X and Cancel
  return (
    <>
      <Modal title="Settings" onClose={onClose}>
        <Sec name="Instructions">
          <div className="muted">The agent keeps these in mind in every chat.</div>
          <textarea aria-label="Instructions" rows={4} key={a.instructions} defaultValue={a.instructions} placeholder="e.g. Answer briefly. I prefer Python."
            onBlur={ev => ev.target.value !== a.instructions && sa("instructions", ev.target.value)} />
          <div className="error">{e("instructions")}</div>
        </Sec>

        <Sec name="Memory">
          <Row id="use_memory" title="Use memory" desc="Give the agent what it remembers about you in every chat." err={e("use_memory")}>{toggle("use_memory")}</Row>
          <Row id="generate_memory" title="Generate memory from chats" desc="Let the agent save facts about you while you talk." err={e("generate_memory")}>{toggle("generate_memory")}</Row>
          <Row title="Your memory" desc="See, add to, edit, or delete what's in memory."><button onClick={() => open("memory", d.memory)}>Manage</button></Row>
          <Row title="Import memory" desc="Paste facts, one per line, to add them to memory."><button onClick={() => open("import")}>Import</button></Row>
          <Row title="Export memory" desc="Download your memory as a Markdown file.">
            <a className="btn" href="/out/memory.md" download aria-disabled={!d.memory.length}>Export</a></Row>
        </Sec>

        <Sec name="Model">
          <div className="grid2">{MODEL.map(field)}</div>
          {testRow("model", "Test connection", "Send a tiny message to the running model and measure its speed.")}
        </Sec>

        <Sec name="Web search">
          <div className="grid2">{SEARCH.map(field)}</div>
          {testRow("search", "Test search", "Run one query against the local SearXNG.")}
        </Sec>

        <Sec name="Permissions">
          <Row title="Projects & commands" desc="Folders the agent may write to, and commands it may run there without asking.">
            <button onClick={() => (open("perms"), setPerms(d.permissions))}>Manage</button></Row>
        </Sec>

        <Sec name="Advanced">
          <Row title="Approval required for" desc="Tools that always ask before running." err={e("confirm_tools")} reset={reset("confirm_tools")}>
            <div className="chips">{a.confirm_tools.map(t => <span key={t} className="chip">{t}
              <IconButton label={"Remove " + t} title="Remove" onClick={() => sa("confirm_tools", a.confirm_tools.filter(x => x !== t))}><X /></IconButton></span>)}</div>
            <Add ph="Tool name" onAdd={t => sa("confirm_tools", [...a.confirm_tools, t])} />
          </Row>
          <div className="grid2">{ADVANCED.map(field)}</div>
          <Row title="System prompt" desc="The base instructions the agent starts every chat with." err={e("system_prompt")} reset={reset("system_prompt")}>
            <button onClick={() => open("prompt", [], a.system_prompt)}>Edit</button></Row>
        </Sec>

        <div className="paths">{Object.entries(d.paths).map(([l, p]) => <div className="muted" key={l}>{l}: <span className="mono">{p}</span></div>)}</div>
      </Modal>

      {sub === "memory" && <Modal title="Your memory" small onClose={() => setSub(undefined)}>
        <List items={list} set={setList} ph="New fact" />
        <div className="error">{e("memory")}</div>
        <div className="row"><button className="primary" onClick={() => done("memory", { memory: list })}>Save</button></div>
      </Modal>}

      {sub === "import" && <Modal title="Import memory" small onClose={() => setSub(undefined)}>
        <textarea aria-label="Facts to import" rows={8} autoFocus value={text} onChange={ev => setText(ev.target.value)} placeholder="One fact per line" />
        <div className="error">{e("memory")}</div>
        <div className="row"><button className="primary" onClick={() => done("memory", { memory: [...d.memory, ...text.split("\n").map(l => l.trim()).filter(Boolean)] })}>Add</button></div>
      </Modal>}

      {sub === "perms" && <Modal title="Projects & commands" small onClose={closePerms}>
        {Object.entries({ "*": { allow: [] }, ...perms } as Record<string, Grant>).map(([p, { allow, trust, meta }]) => (
          <div key={p} className="field">
            <div className="row"><b style={{ flex: 1, minWidth: 0, overflowWrap: "anywhere" }}>{p === "*" ? "All projects" : p}</b><Prov m={meta?.write} />
              {p !== "*" && <button className="rm" onClick={() => setPerms(Object.fromEntries(Object.entries(perms).filter(([k]) => k !== p)))}>Remove project</button>}</div>
            {p !== "*" && <Row title="Trust" desc="Commands run without asking in this project until the chat has browsed the web. A git checkpoint is taken before the first change of each run.">
              <input type="checkbox" role="switch" aria-label={"Trust " + p} className="switch" checked={!!trust} onChange={ev => setPerms({ ...perms, [p]: { ...perms[p], trust: ev.target.checked } })} />
              <Prov m={meta?.trust} /></Row>}
            <List items={allow} set={x => setPerms({ ...perms, [p]: { ...perms[p], allow: x } })} ph="Allowed command prefix" note={x => <Prov m={meta?.["cmd:" + x]} />} />
          </div>
        ))}
        <datalist id="projects">{projects.filter(p => p.path !== "*").map(p => <option key={p.path} value={p.path} />)}</datalist>
        <Add ph="Add project, e.g. C:/Projects/name" list="projects" onAdd={p => p !== "*" && setPerms({ ...perms, [p]: { allow: [] } })} />
        <div className="error">{e("permissions")}</div>
        <div className="row foot"><button className="primary" onClick={() => done("permissions", { permissions: perms })}>Save</button>
          <button onClick={closePerms}>Cancel</button></div>
      </Modal>}

      {sub === "prompt" && <Modal title="System prompt" onClose={() => setSub(undefined)}>
        <textarea aria-label="System prompt" rows={14} value={text} onChange={ev => setText(ev.target.value)} />
        <div className="error">{e("system_prompt")}</div>
        <div className="row"><button className="primary" onClick={() => done("system_prompt", { agent: { system_prompt: text } })}>Save</button>
          <button onClick={() => setText(df.system_prompt)}>Reset to default</button></div>
      </Modal>}
    </>
  );
}
