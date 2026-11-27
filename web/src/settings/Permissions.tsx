import { useEffect, useState } from "react";
import { setUnsaved } from "./route";
import { Add, Grant, List, P, Prov, Row, Sec } from "./ui";

// the project list is edited here and saved as a whole; Cancel puts the saved one back
export default function Permissions({ p }: { p: P }) {
  const [perms, setPerms] = useState<Record<string, Grant>>(p.d.permissions);
  const dirty = JSON.stringify(perms) !== JSON.stringify(p.d.permissions);
  useEffect(() => { setUnsaved(dirty); return () => setUnsaved(false); }, [dirty]);  // leaving with edits asks "Discard changes?"
  return <Sec name="Projects and commands">
    <div className="muted">Folders the agent may write to, and commands it may run there without asking.</div>
    {Object.entries({ "*": { allow: [] }, ...perms } as Record<string, Grant>).map(([path, { allow, trust, meta }]) => (
      <div key={path} className="field">
        <div className="row"><b style={{ flex: 1, minWidth: 0, overflowWrap: "anywhere" }}>{path === "*" ? "All projects" : path}</b><Prov m={meta?.write} />
          {path !== "*" && <button className="rm" onClick={() => setPerms(Object.fromEntries(Object.entries(perms).filter(([k]) => k !== path)))}>Remove project</button>}</div>
        {path !== "*" && <Row title="Trust" desc="Commands run without asking in this project until the chat has browsed the web. A git checkpoint is taken before the first change of each run.">
          <input type="checkbox" role="switch" aria-label={"Trust " + path} className="switch" checked={!!trust} onChange={ev => setPerms({ ...perms, [path]: { ...perms[path], trust: ev.target.checked } })} />
          <Prov m={meta?.trust} /></Row>}
        <List items={allow} set={x => setPerms({ ...perms, [path]: { ...perms[path], allow: x } })} ph="Allowed command prefix" note={x => <Prov m={meta?.["cmd:" + x]} />} />
      </div>
    ))}
    <datalist id="projects">{p.s.projects.filter(x => x.path !== "*").map(x => <option key={x.path} value={x.path} />)}</datalist>
    <Add ph="Add project, e.g. C:/Projects/name" list="projects" onAdd={x => x !== "*" && setPerms({ ...perms, [x]: { allow: [] } })} />
    {p.e("permissions") && <div className="error" role="alert">{p.e("permissions")}</div>}
    <div className="row"><button className="primary" disabled={!dirty} onClick={() => p.save("permissions", { permissions: perms })}>Save</button>
      <button disabled={!dirty} onClick={() => { setPerms(p.d.permissions); p.clear(); }}>Cancel</button></div>
  </Sec>;
}
