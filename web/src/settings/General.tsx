import { useState } from "react";
import { tip } from "../ui";
import Dialog, { Download, Sliders, Upload } from "../Dialog";
import { Act, List, P, Row, Sec, Toggle } from "./ui";

export default function General({ p }: { p: P }) {
  const { d, a } = p;
  const [sub, setSub] = useState<"memory" | "import">();
  const [list, setList] = useState<string[]>([]);  // facts being edited in the memory modal
  const [text, setText] = useState("");
  const open = (s: typeof sub, l: string[] = []) => { setSub(s); setList(l); setText(""); p.clear(); };
  const done = async (body: object) => (await p.save("memory", body)) && setSub(undefined);
  return <>
    <Sec name="Instructions">
      <div className="muted">The agent keeps these in mind in every chat.</div>
      <textarea aria-label="Instructions" rows={4} key={a.instructions} defaultValue={a.instructions} placeholder="e.g. Answer briefly. I prefer Python."
        onBlur={ev => ev.target.value !== a.instructions && p.sa("instructions", ev.target.value)} />
      {p.e("instructions") && <div className="error" role="alert">{p.e("instructions")}</div>}
    </Sec>

    <Sec name="Memory">
      <Toggle p={p} k="use_memory" title="Use memory" desc="Give the agent what it remembers about you in every chat." />
      <Toggle p={p} k="generate_memory" title="Generate memory from chats" desc="Let the agent save facts about you while you talk." />
      <Row title="Your memory" desc="See, add to, edit, or delete what's in memory."><Act icon={Sliders} onClick={() => open("memory", d.memory)}>Manage</Act></Row>
      <Row title="Import memory" desc="Paste facts, one per line, to add them to memory."><Act icon={Upload} onClick={() => open("import")}>Import</Act></Row>
      <Row title="Export memory" desc="Download your memory as a Markdown file.">
        <a className="btn act" href="/out/memory.md" download onClick={e => d.memory.length || e.preventDefault()} aria-disabled={!d.memory.length} {...tip(d.memory.length ? undefined : "Nothing in memory to export")}><Download className="ic-s" />Export</a></Row>
    </Sec>

    {sub === "memory" && <Dialog label="Your memory" head className="small" onClose={() => setSub(undefined)}
      foot={close => <><button type="button" className="secondary" onClick={close}>Cancel</button><button className="primary" onClick={() => done({ memory: list })}>Save</button></>}>
      <List items={list} set={setList} ph="New fact" />
      {p.e("memory") && <div className="error" role="alert">{p.e("memory")}</div>}
    </Dialog>}

    {sub === "import" && <Dialog label="Import memory" head className="small" onClose={() => setSub(undefined)}
      foot={close => <><button type="button" className="secondary" onClick={close}>Cancel</button>
        <button className="primary" onClick={() => done({ memory: [...d.memory, ...text.split("\n").map(l => l.trim()).filter(Boolean)] })}>Add</button></>}>
      <textarea aria-label="Facts to import" rows={8} autoFocus value={text} onChange={ev => setText(ev.target.value)} placeholder="One fact per line" />
      {p.e("memory") && <div className="error" role="alert">{p.e("memory")}</div>}
    </Dialog>}
  </>;
}
