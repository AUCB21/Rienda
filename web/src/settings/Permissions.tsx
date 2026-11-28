import { useEffect, useState } from "react";
import { setUnsaved } from "./route";
import { IconButton } from "../ui";
import { X } from "../Dialog";
import { Add, Grant, P, provText, Row, Sec } from "./ui";

// the project list is edited here and saved as a whole; Cancel puts the saved one back
export default function Permissions({ p }: { p: P }) {
  const [perms, setPerms] = useState<Record<string, Grant>>(p.d.permissions);
  const dirty = JSON.stringify(perms) !== JSON.stringify(p.d.permissions);
  useEffect(() => { setUnsaved(dirty); return () => setUnsaved(false); }, [dirty]);  // leaving with edits asks "Discard changes?"
  return <Sec name="Projects and commands">
    <div className="muted">Folders the agent may write to, and commands it may run there without asking.</div>
    {Object.entries({ "*": { allow: [] }, ...perms } as Record<string, Grant>).map(([path, { allow, trust, meta }]) => (
      <div key={path} className="field">
        <div className="row"><b className="rule-path" title={provText(meta?.write) || undefined}>{path === "*" ? "All projects" : path}</b>
          {path !== "*" && <button className="rm" onClick={() => setPerms(Object.fromEntries(Object.entries(perms).filter(([k]) => k !== path)))}>Remove project</button>}</div>
        {path !== "*" && <Row title="Trust" desc="Commands run without asking in this project until the chat has browsed the web. A git checkpoint is taken before the first change of each run.">
          <input type="checkbox" role="switch" aria-label={"Trust " + path} className="switch" title={provText(meta?.trust) || undefined} checked={!!trust} onChange={ev => setPerms({ ...perms, [path]: { ...perms[path], trust: ev.target.checked } })} /></Row>}
        <div className="rules">{allow.map((x, i) => (
          <div className="rule" key={i}><code title={[x, provText(meta?.["cmd:" + x])].filter(Boolean).join("\n")}>{x}</code>
            <IconButton label={"Revoke " + x} className="iconbtn-s" onClick={() => setPerms({ ...perms, [path]: { ...perms[path], allow: allow.filter((_, j) => j !== i) } })}><X /></IconButton></div>))}</div>
        <Add ph="Add command prefix" onAdd={x => !allow.includes(x) && setPerms({ ...perms, [path]: { ...perms[path], allow: [...allow, x] } })} />
      </div>
    ))}
    <datalist id="projects">{p.s.projects.filter(x => x.path !== "*").map(x => <option key={x.path} value={x.path} />)}</datalist>
    <Add ph="Add project, e.g. C:/Projects/name" list="projects" onAdd={x => x !== "*" && setPerms({ ...perms, [x]: { allow: [] } })} />
    {p.e("permissions") && <div className="error" role="alert">{p.e("permissions")}</div>}
    <div className="row"><button className="primary" disabled={!dirty} onClick={() => p.save("permissions", { permissions: perms })}>Save</button>
      <button disabled={!dirty} onClick={() => { setPerms(p.d.permissions); p.clear(); }}>Cancel</button></div>
  </Sec>;
}
