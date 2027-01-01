import { useEffect, useState } from "react";
import { setUnsaved } from "../route";
import { Button, IconButton, Switch } from "../ui";
import { X } from "../Dialog";
import { Add, Grant, P, provText, Row, Sec, Toggle } from "./ui";

// the project list is edited here and saved as a whole; Cancel puts the saved one back
export default function Permissions({ p }: { p: P }) {
  const [perms, setPerms] = useState<Record<string, Grant>>(p.d.permissions);
  const dirty = JSON.stringify(perms) !== JSON.stringify(p.d.permissions);
  useEffect(() => { setUnsaved(dirty); return () => setUnsaved(false); }, [dirty]);  // leaving with edits asks "Discard changes?"
  const { a } = p;
  return <>
  <Sec name="Auto mode">
    <Toggle p={p} k="auto_approve" title="Auto mode" desc="Run commands and file edits without asking in every chat (keeps Undo checkpoints; reading secrets still asks)." />
  </Sec>
  <Sec name="Projects and commands">
    <div className="muted">Folders the agent may write to, and commands it may run there without asking.</div>
    {Object.entries({ "*": { allow: [] }, ...perms } as Record<string, Grant>).map(([path, { allow, trust, meta }]) => (
      <div key={path} className="field">
        <div className="row"><b className={"rule-path" + (path === "*" ? "" : " mono")} title={provText(meta?.write) || undefined}>{path === "*" ? "All projects" : path}</b>
          {path !== "*" && <IconButton label="Remove project" tone="danger" onClick={() => setPerms(Object.fromEntries(Object.entries(perms).filter(([k]) => k !== path)))}><X /></IconButton>}</div>
        {path !== "*" && <Row title="Trust" desc="Commands run without asking in this project until the chat has browsed the web. A git checkpoint is taken before the first change of each run.">
          <Switch aria-label={"Trust " + path} title={provText(meta?.trust) || undefined} checked={!!trust} onChange={on => setPerms({ ...perms, [path]: { ...perms[path], trust: on } })} /></Row>}
        <div className="rules">{allow.map((x, i) => (
          <div className="item" key={i}><code title={[x, provText(meta?.["cmd:" + x])].filter(Boolean).join("\n")}>{x}</code>
            <IconButton label={"Revoke " + x} tone="danger" onClick={() => setPerms({ ...perms, [path]: { ...perms[path], allow: allow.filter((_, j) => j !== i) } })}><X /></IconButton></div>))}</div>
        <Add ph="Add command prefix" onAdd={x => !allow.includes(x) && setPerms({ ...perms, [path]: { ...perms[path], allow: [...allow, x] } })} />
      </div>
    ))}
    <datalist id="projects">{p.s.projects.filter(x => x.path !== "*").map(x => <option key={x.path} value={x.path} />)}</datalist>
    <Add ph="Add project, e.g. D:/work/app" list="projects" onAdd={x => x !== "*" && setPerms({ ...perms, [x]: { allow: [] } })} />
    {p.e("permissions") && <div className="tone-bad" role="alert">{p.e("permissions")}</div>}
    {dirty && <div className="row"><Button variant="primary" onClick={() => p.save("permissions", { permissions: perms })}>Save</Button>
      <Button onClick={() => { setPerms(p.d.permissions); p.clear(); }}>Cancel</Button></div>}
  </Sec>
  <Sec name="Tools that always ask">
    <Row title="Approval required for" desc="Tools that always ask before running." err={p.e("confirm_tools")} reset={p.reset("confirm_tools")}>
      <div className="chips">{a.confirm_tools.map(t => <span key={t} className="pill mono"><span>{t}</span>
        <IconButton label={"Remove " + t} title="Remove" tone="danger" onClick={() => p.sa("confirm_tools", a.confirm_tools.filter(x => x !== t))}><X /></IconButton></span>)}</div>
      <Add ph="Tool name" onAdd={t => p.sa("confirm_tools", [...a.confirm_tools, t])} />
    </Row>
  </Sec>
  </>;
}
