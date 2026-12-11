import { ReactNode, useEffect, useRef, useState } from "react";
import { base, get, localUrl, openOS, post, Status, when } from "./api";
import { ArrowLeft, Sidebar as SidebarIcon } from "./Dialog";
import { closePage, restoreFocus } from "./route";
import { Grant, provText, Row, Sec } from "./settings/ui";
import { Button, DiffNums, IconButton } from "./ui";

// a full page that replaces the chat column (#project/<name>), the frame Settings has: Back to chat and Esc leave it (Esc not from a field, dialog, menu or drawer),
// focus moves to the title on open and returns to where it was on close. Settings keeps its own header: its nav and Find sit in it
function Page({ title, onSide, sideOpen, children }: { title: string; onSide: () => void; sideOpen: boolean; children: ReactNode }) {
  const h1 = useRef<HTMLHeadingElement>(null);
  useEffect(() => {
    const was = document.activeElement as HTMLElement;
    h1.current!.focus();
    const esc = (e: KeyboardEvent) => {
      if (e.key === "Escape" && !e.defaultPrevented && !(e.target as Element).closest("input,textarea,select") && !document.querySelector("dialog[open],.menu:popover-open,.scrim:not([hidden])")) closePage();
    };
    addEventListener("keydown", esc);
    return () => { removeEventListener("keydown", esc); restoreFocus(was); };
  }, []);
  return (
    <main className="main spage">
      <header className="top">
        <IconButton label="Menu" className="top-menu" aria-expanded={sideOpen} onClick={onSide}><SidebarIcon /></IconButton>
        <Button icon={ArrowLeft} size="s" onClick={() => closePage()}>Back to chat</Button>
        <h1 ref={h1} tabIndex={-1} className="page-title">{title}</h1>
      </header>
      <div className="sbody"><div className="spane"><div className="spane-in">{children}</div></div></div>
    </main>
  );
}

type Checkpoint = { ref: string; at: string; chat: string | null; title: string; files: string[]; n: number; adds: number; dels: number };
type Check = { cmd: string | null; last: { ok: boolean; head: string; at: string } | null };

// #project/<path> (R-D27): a project in one place. Its folder and trust, the checkpoints with Restore, the grants with Revoke and the AGENT.md check with its last result.
// Restore and Revoke ask first (Button arm); Restore is also off while any run is active, and the server refuses it then too
export default function Project({ path, s, refresh, onNewIn, onSide, sideOpen }: { path: string; s: Status; refresh: () => Promise<unknown>; onNewIn: (path: string) => void; onSide: () => void; sideOpen: boolean }) {
  const info = s.projects.find(p => p.path === path), running = !!s.active?.length;
  const [cps, setCps] = useState<Checkpoint[]>(), [check, setCheck] = useState<Check>(), [grant, setGrant] = useState<Grant>(), [err, setErr] = useState(""), [note, setNote] = useState("");
  const load = () => Promise.all([get("/api/checkpoints", { project: path }), get("/api/settings")]).then(([c, d]) => {
    setCps(c.checkpoints); setCheck(c.check); setGrant(d.permissions[path]);
  }, (e: Error) => setErr(e.message));
  useEffect(() => { if (info) load(); }, [path, !!info, running]);  // a run that ends may have made a checkpoint or run the check
  const act = (p: Promise<unknown>) => p.then(() => (setErr(""), load()), (e: Error) => setErr(e.message));
  const restore = (c: Checkpoint) => act(post("/api/undo", { project: path, ref: c.ref }).then(r => setNote(r.text)));
  // the permission map is read again right before it is saved whole, so a grant made meanwhile is not lost
  const revoke = (edit: (all: Record<string, Grant>) => void) => act(get("/api/settings").then(d => { const all = structuredClone(d.permissions); edit(all); return post("/api/settings", { permissions: all }); }));
  const g = grant, more = (c: Checkpoint) => c.n > c.files.length ? ` and ${c.n - c.files.length} more` : "";
  return <Page title={base(path)} onSide={onSide} sideOpen={sideOpen}>
    {!info ? <p className="empty">Not in your projects.</p> : <>
      <div role="status" className="muted">{note}</div>
      {err && <div className="tone-bad" role="alert">{err}</div>}
      <Sec name="Project">
        <Row title="Folder" desc={<span className="mono">{path}</span>}>
          <Button size="s" onClick={() => openOS(localUrl(path))}>Open folder</Button><Button size="s" onClick={() => onNewIn(path)}>New chat here</Button>
          <Button size="s" onClick={() => post("/api/project/remove", { path }).then(async () => { await refresh(); closePage(); }, (e: Error) => setErr(e.message))}>Remove from list</Button></Row>
        <Row title="Access" desc={info.trusted ? "Trusted: commands run without asking until a chat has browsed the web." : info.writable ? "The agent may write here; each new command asks." : "The agent may not write here until you allow it."} />
      </Sec>
      <Sec name="Checkpoints">
        <div className="muted">Taken before the agent's first change of a run. Restore puts the files back as they were then; files created since are removed. The counts are what changed after it.</div>
        {cps && !cps.length && <div className="muted">None yet.</div>}
        {cps?.map(c => <Row key={c.ref} title={when(c.at)} desc={<>{c.n ? <>{c.files.join(", ")}{more(c)} <DiffNums adds={c.adds} dels={c.dels} /></> : "no changes since"}{c.title && ` · before a write in “${c.title}”`}</>}>
          <Button size="s" arm="Restore files?" disabled={running} title={running ? "A run is active: stop it first" : undefined} onClick={() => restore(c)}>Restore</Button></Row>)}
      </Sec>
      {cps && <>  {/* Grants and Check wait for the checkpoints: they sit below the list, so it never pushes them down when it arrives */}
      <Sec name="Grants">
        {!g && <div className="muted">Nothing granted: the agent asks before it writes here.</div>}
        {g && <Row title="Write access" desc={(provText(g.meta?.write) || "The agent may write in this folder") + ". Revoking it removes this project's trust and command grants too."}>
          <Button size="s" arm="Remove all access?" onClick={() => revoke(all => { delete all[path]; })}>Revoke</Button></Row>}
        {g?.trust && <Row title="Trust" desc={provText(g.meta?.trust) || "Commands run without asking until a chat has browsed the web."}>
          <Button size="s" arm="Revoke trust?" onClick={() => revoke(all => { all[path].trust = false; })}>Revoke</Button></Row>}
        {g?.allow.map(x => <Row key={x} title={<span className="mono">{x}</span>} desc={provText(g.meta?.["cmd:" + x]) || "Runs without asking."}>
          <Button size="s" arm="Revoke command?" onClick={() => revoke(all => { all[path].allow = all[path].allow.filter(a => a !== x); })}>Revoke</Button></Row>)}
      </Sec>
      <Sec name="Check">
        {check?.cmd ? <Row title={<span className="mono">{check.cmd}</span>} desc={check.last ? `${check.last.ok ? "Passed" : "Failed"} · ${when(check.last.at)}` : "Not run yet: it runs after each step that edits files."}>
          {check.last && <span className={"pill " + (check.last.ok ? "tone-ok" : "tone-bad")}>{check.last.ok ? "exit 0" : check.last.head}</span>}</Row>
          : check && <div className="muted">No check line in this project's AGENT.md. Add <span className="mono">check: &lt;command&gt;</span> and the agent runs it after each step that edits files.</div>}
      </Sec>
      </>}
    </>}
  </Page>;
}
