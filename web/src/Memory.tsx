import { FormEvent, memo, useEffect, useState } from "react";
import { get, post } from "./api";
import { File, Lightbulb, Plus, Trash } from "./Dialog";
import { Button, IconButton } from "./ui";

type Mem = { use: boolean; exact: boolean; facts: { text: string; tokens: number }[]; notes: string[]; agent: number | null };

// the Run tab's Memory card (R-D25): the user's facts with what each costs every prompt (≈ when estimated), Move to notes (out of the prompt, still found by recall), Remove and Add;
// the project's AGENT.md cost is read-only. fresh: changes when a run ends or the chat changes, so facts the agent saved show up
export default memo(function Memory({ project, fresh, onChange }: { project: string | null; fresh: unknown; onChange: () => void }) {
  const [m, setM] = useState<Mem>(), [err, setErr] = useState(""), [text, setText] = useState("");
  const load = () => get("/api/memory?project=" + encodeURIComponent(project ?? "")).then(setM, (e: Error) => setErr(e.message));
  useEffect(() => { load(); }, [project, fresh]);
  const act = (url: string, body: object) => post(url, body).then(() => (setErr(""), load(), onChange()), (e: Error) => setErr(e.message));  // a refused change (a fact the agent just removed) shows here
  const add = (e: FormEvent) => { e.preventDefault(); if (text.trim()) act("/api/memory/add", { text: text.trim() }).then(() => setText("")); };
  if (!m) return null;
  const est = m.exact ? "" : "≈", total = m.facts.reduce((n, f) => n + f.tokens, 0);
  return <section className="panel">
    <div className="hbar"><Lightbulb />Memory<span className="push-end">{m.use ? `${est}${total.toLocaleString()} tokens per prompt` : "off"}</span></div>
    {!m.use && <p className="muted">Memory is off in Settings: none of this is sent.</p>}
    <div className="files">{m.facts.map(f => <div key={f.text} className="frow">
      <span className="ri file" title={f.text}><span className="file-n">{f.text}</span></span>
      <span className="muted">{est}{f.tokens}</span>
      <IconButton label={"Move to notes: " + f.text} title="Move to notes: out of every prompt, still found by recall" onClick={() => act("/api/memory/note", { text: f.text })}><File /></IconButton>
      <Button size="s" icon={Trash} arm="Remove fact?" title={"Remove: " + f.text} onClick={() => act("/api/memory/remove", { text: f.text })} />
    </div>)}</div>
    {!m.facts.length && <p className="muted">Nothing remembered yet.</p>}
    <form className="kv" onSubmit={add}>
      <input aria-label="New fact" placeholder="Add a fact" value={text} onChange={e => setText(e.target.value)} />
      <Button type="submit" icon={Plus} disabled={!text.trim()}>Add</Button>
    </form>
    {m.agent != null && <div className="kv"><span>AGENT.md (this project)</span><b>{est}{m.agent.toLocaleString()}</b></div>}
    {!!m.notes.length && <p className="muted">{m.notes.length} note{m.notes.length === 1 ? "" : "s"}: free until the agent recalls one</p>}
    {err && <p className="muted tone-bad" role="alert">{/^not a folder/.test(err) ? "This chat's project folder no longer exists." : err}</p>}
  </section>;
});
