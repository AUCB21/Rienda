import { useState } from "react";
import { Add, Num, P, Row, Sec, Spec } from "./ui";
import { Button, IconButton } from "../ui";
import Dialog, { Pencil, RotateCcw, X } from "../Dialog";

const NUMS: Spec[] = [
  ["cmd_timeout", "Command timeout (s)", "Seconds a command may run before it is stopped.", 1, 3600, 10],
  ["cache_days", "Tool cache (days)", "How long a chat reuses identical searches and pages before refetching.", 0, 365, 1],
  ["slots_keep", "Prompt-cache files kept", "Saved prompt caches (~700 MB each) kept on disk for fast chat switching.", 1, 50, 1],
];

export default function Advanced({ p }: { p: P }) {
  const { a, d, df } = p;
  const [prompt, setPrompt] = useState<string>();  // the system prompt being edited (modal open)
  return <>
    <Sec name="Advanced">
      <Row title="Approval required for" desc="Tools that always ask before running." err={p.e("confirm_tools")} reset={p.reset("confirm_tools")}>
        <div className="chips">{a.confirm_tools.map(t => <span key={t} className="pill mono"><span>{t}</span>
          <IconButton label={"Remove " + t} title="Remove" tone="danger" onClick={() => p.sa("confirm_tools", a.confirm_tools.filter(x => x !== t))}><X /></IconButton></span>)}</div>
        <Add ph="Tool name" onAdd={t => p.sa("confirm_tools", [...a.confirm_tools, t])} />
      </Row>
      <div className="grid2">{NUMS.map(sp => <Num key={sp[0]} p={p} spec={sp} />)}</div>
      <Row title="System prompt" desc="The base instructions the agent starts every chat with." err={p.e("system_prompt")} reset={p.reset("system_prompt")}>
        <Button icon={Pencil} onClick={() => { setPrompt(a.system_prompt); p.clear(); }}>Edit</Button></Row>
    </Sec>
    <div className="paths">{Object.entries(d.paths).map(([l, x]) => <div className="muted" key={l}>{l}: <span className="mono">{x}</span></div>)}</div>
    {prompt != null && <Dialog label="System prompt" head onClose={() => setPrompt(undefined)}
      foot={<><Button icon={RotateCcw} onClick={() => setPrompt(df.system_prompt)}>Reset to default</Button>
        <Button variant="primary" onClick={async () => (await p.sa("system_prompt", prompt)) && setPrompt(undefined)}>Save</Button></>}>
      <textarea aria-label="System prompt" rows={14} value={prompt} onChange={ev => setPrompt(ev.target.value)} />
      {p.e("system_prompt") && <div className="tone-bad" role="alert">{p.e("system_prompt")}</div>}
    </Dialog>}
  </>;
}
