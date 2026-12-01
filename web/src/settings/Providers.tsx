import { ReactNode, useRef, useState } from "react";
import { post } from "../api";
import { Pencil, Plus } from "../Dialog";
import { P, Row, Sec } from "./ui";
import { Button } from "../ui";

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
      <Button onClick={() => confirm(`Remove the ${title} key?`) && put("")}>Remove</Button>
    </div>}
  </Row>;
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
    <Sec name="Anthropic and OpenAI">
      <Row title="Anthropic key" desc="Coming later."><Button icon={Plus} disabled>Add key</Button></Row>
      <Row title="OpenAI key" desc="Coming later."><Button icon={Plus} disabled>Add key</Button></Row>
    </Sec>
    <Sec name="LAN server">
      <Row id="LAN_URL" title="Server URL" desc="Where the server listens, as http://host:port/v1: the same form for llama-server, Ollama, vLLM and LM Studio." err={err}>
        <input id="LAN_URL" type="url" aria-describedby="LAN_URL-d" placeholder="http://192.168.1.20:8080/v1" key={p.d.lan_url} defaultValue={p.d.lan_url}
          onBlur={ev => url(ev.target.value.trim())} />
      </Row>
      <KeyRow p={p} name="LAN_API_KEY" title="Server key" desc="Optional: only if the server asks for one." />
    </Sec>
  </>;
}
