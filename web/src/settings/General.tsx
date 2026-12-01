import { useState } from "react";
import { Button, tip } from "../ui";
import Dialog, { Download, Upload } from "../Dialog";
import { P, Row, Sec, Toggle } from "./ui";

export default function General({ p }: { p: P }) {
  const { d, a } = p;
  const [sub, setSub] = useState<"import">();
  const [text, setText] = useState("");
  const open = (s: typeof sub) => { setSub(s); setText(""); p.clear(); };
  const done = async (body: object) => (await p.save("memory", body)) && setSub(undefined);
  return <>
    <Sec name="Instructions">
      <div className="muted">The agent keeps these in mind in every chat.</div>
      <textarea aria-label="Instructions" rows={4} key={a.instructions} defaultValue={a.instructions} placeholder="e.g. Answer briefly. I prefer Python."
        onBlur={ev => ev.target.value !== a.instructions && p.sa("instructions", ev.target.value)} />
      {p.e("instructions") && <div className="tone-bad" role="alert">{p.e("instructions")}</div>}
    </Sec>

    <Sec name="Memory">
      <Toggle p={p} k="use_memory" title="Use memory" desc="Give the agent what it remembers about you in every chat." />
      <Toggle p={p} k="generate_memory" title="Generate memory from chats" desc="Let the agent save facts about you while you talk." />
      <div className="muted">What the agent remembers, and what each fact costs every prompt, is in the Run tab of any chat.</div>
      <Row title="Import memory" desc="Paste facts, one per line, to add them to memory."><Button icon={Upload} onClick={() => open("import")}>Import</Button></Row>
      <Row title="Export memory" desc="Download your memory as a Markdown file.">
        <Button icon={Download} href="/out/memory.md" download="memory.md" onClick={e => d.memory.length || e.preventDefault()} aria-disabled={!d.memory.length} {...tip(d.memory.length ? undefined : "Nothing in memory to export")}>Export</Button></Row>
    </Sec>

    {sub === "import" && <Dialog label="Import memory" head className="small" onClose={() => setSub(undefined)}
      foot={close => <><Button type="button" onClick={close}>Cancel</Button>
        <Button variant="primary" onClick={() => done({ memory: [...d.memory, ...text.split("\n").map(l => l.trim()).filter(Boolean)] })}>Add</Button></>}>
      <textarea aria-label="Facts to import" rows={8} autoFocus value={text} onChange={ev => setText(ev.target.value)} placeholder="One fact per line" />
      {p.e("memory") && <div className="tone-bad" role="alert">{p.e("memory")}</div>}
    </Dialog>}
  </>;
}
