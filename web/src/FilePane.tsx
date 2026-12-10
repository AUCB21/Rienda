import { memo, useEffect, useMemo, useRef, useState, type Dispatch, type KeyboardEvent, type SetStateAction } from "react";
import { base, get, openOS, post, readText, revealOS, Status } from "./api";
import { CopyBtn, More, OpenOut, Sidebar, X } from "./Dialog";
import { DiffNums, IconButton, items, Menu, Switch, useSlidingPill } from "./ui";
import { FileBody, LINE_CAP, isMd, needsText } from "./FileView";

export type PaneTab = { name: string; url: string };  // name: the path shown (relative to the project); url: where it is served

// the strip over the right column: Activity, then one closeable tab per open file. tab "" = Activity. A tablist may hold only tabs, so the × is a glyph inside its tab (a click on it, Delete on the focused tab or a middle click closes)
export function PaneTabs({ tabs, tab, onTab, onClose }: { tabs: PaneTab[]; tab: string; onTab: (url: string) => void; onClose: (url: string) => void }) {
  const ref = useRef<HTMLDivElement>(null);
  useSlidingPill(ref, tab);
  const ids = ["", ...tabs.map(t => t.url)];
  const keys = (e: KeyboardEvent<HTMLDivElement>) => {
    const d = ({ ArrowRight: 1, ArrowLeft: -1 } as Record<string, number>)[e.key];
    if (!d) return;
    e.preventDefault();
    onTab(ids[(ids.indexOf(tab) + d + ids.length) % ids.length]);
    requestAnimationFrame(() => ref.current?.querySelector<HTMLElement>("[aria-selected=true]")?.focus());
  };
  const del = (e: KeyboardEvent<HTMLDivElement>) => {
    if (e.key !== "Delete" || !tab) return;
    e.preventDefault(); onClose(tab);  // the focused tab is the selected one
    requestAnimationFrame(() => ref.current?.querySelector<HTMLElement>("[aria-selected=true]")?.focus());
  };
  const tabBtn = (id: string, label: string, title?: string) =>
    <button type="button" role="tab" aria-selected={tab === id} tabIndex={tab === id ? 0 : -1} className="tab" title={title} onClick={() => onTab(id)}>{label}</button>;
  return <div ref={ref} className="tabs ftabs" role="tablist" aria-label="Right panel" onKeyDown={e => { keys(e); del(e); }}>
    {tabBtn("", "Activity")}
    {tabs.map(t => <button key={t.url} type="button" role="tab" aria-selected={tab === t.url} tabIndex={tab === t.url ? 0 : -1} className="tab ftab" title={`${t.name} (Delete closes it)`}
      onClick={() => onTab(t.url)} onAuxClick={e => { if (e.button === 1) { e.preventDefault(); onClose(t.url); } }}>
      <span className="ftab-t">{base(t.name)}</span>
      <span className="ftab-x" aria-hidden onClick={e => { e.stopPropagation(); onClose(t.url); }}><X className="ic-s" /></span>
    </button>)}
  </div>;
}

// the file's path on this PC, from the url it is served at (/local/<drive>/<path> for a project, /out/… under Rienda's)
const diskPath = (url: string, roots: Status["roots"]) => {
  const m = /^\/(out|local)\/(.*)$/.exec(url), d = m && decodeURIComponent(m[2]);
  return m ? (m[1] === "out" ? roots.out + "/" + d : d![0] + ":" + d!.slice(1)).replace(/\//g, "\\") : url;
};

// a file open in the right column. It reads its text again whenever rev changes (the chat's file list is refetched on a run's start, end and each write), so it follows what the agent edits
export default memo(function FilePane({ name, url, rev, roots, project, chat, tree, onTree, canComment, onWrote }: PaneTab & { rev: unknown; roots: Status["roots"]; project: string | null; chat: string; tree: boolean; onTree: Dispatch<SetStateAction<boolean>>; canComment: boolean; onWrote: () => void }) {
  const [text, setText] = useState<string | null>();  // undefined: loading
  const [seen, setSeen] = useState({ rev, ver: 0 });
  if (seen.rev !== rev) setSeen({ rev, ver: seen.ver + 1 });
  const [find, setFind] = useState<string | null>(null), [at, setAt] = useState(0);  // find: the search text (null: the bar is closed); at: which match is in view
  const disk = diskPath(url, roots);
  const [diff, setDiff] = useState(false), [d, setD] = useState<{ adds?: number; dels?: number; patch?: string } | string>();  // diff: showing the chat's changes to this file; d: undefined while loading, {} when there are none, a string when the request failed
  const menu = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!diff || !project) return;
    let on = true;
    get(`/api/diff?project=${encodeURIComponent(project)}&chat=${encodeURIComponent(chat)}&path=${encodeURIComponent(disk)}`).then(r => on && setD(r), e => on && setD(String(e.message ?? e)));
    return () => { on = false; };
  }, [diff, project, chat, disk, rev]);
  useEffect(() => {
    let on = true;  // a slower reply for a tab switched away from must not land here
    if (needsText(name)) readText(url).then(t => on && setText(t), () => on && setText(null));
    return () => { on = false; };
  }, [name, url, rev]);
  const shown = url.startsWith(`/out/${chat}/`) ? name.slice(chat.length + 1) : name;  // a no-project chat's file: no chat folder in front
  const dir = shown.slice(0, shown.lastIndexOf("/") + 1), file = shown.slice(dir.length);
  const canFind = text != null && needsText(name) && !diff && !isMd(name);  // only the numbered lines are searched (a rendered page is the browser's Ctrl+F)
  const hits = useMemo(() => {
    const q = (canFind && find || "").toLowerCase();
    return q ? text!.split(/\r?\n/).slice(0, LINE_CAP).flatMap((l, i) => l.toLowerCase().includes(q) ? [i] : []) : [];
  }, [text, canFind, find]);
  const cur = hits.length ? at % hits.length : 0;
  const go = (f: () => void) => () => { menu.current!.hidePopover(); f(); };
  return <section className="code fp" aria-label={name}>
    <div className="hbar">
      <IconButton label="File tree" aria-expanded={tree} aria-controls="pane-tree" onClick={() => onTree(t => !t)}><Sidebar /></IconButton>
      <h2 className="path" title={shown}><bdi><span className="path-dir">{dir}</span>{file}</bdi></h2>
      {project && needsText(name) && <label className="sw-l"><Switch checked={diff} onChange={on => { setDiff(on); setD(undefined); }} />Diff</label>}
      {text != null && <CopyBtn text={text} label="Copy file" />}
      <IconButton label="Open with the default app" onClick={() => openOS(url)}><OpenOut /></IconButton>
      <IconButton label="File actions" className="fp-more" popoverTarget="fp-menu" aria-haspopup="menu"><More /></IconButton>
      <Menu ref={menu} id="fp-menu" anchor="--fp-more" label="File actions" onToggle={e => { if (e.newState === "open") items(e.currentTarget)[0]?.focus(); }}>
        <a role="menuitem" className="ri" href={url} download={file} onClick={() => menu.current!.hidePopover()}><span>Download</span></a>
        <button type="button" role="menuitem" className="ri" onClick={go(() => navigator.clipboard.writeText(diskPath(url, roots)))}><span>Copy path</span></button>
        {canFind && <button type="button" role="menuitem" className="ri" onClick={go(() => { setFind(f => f ?? ""); setAt(0); })}><span>Search</span></button>}
        <button type="button" role="menuitem" className="ri" onClick={go(() => revealOS(url))}><span>Show in File Explorer</span></button>
      </Menu>
    </div>
    {find != null && canFind && <div className="hbar fp-find">
      <input type="search" aria-label="Search in this file" placeholder="Find in file" autoComplete="off" autoFocus value={find}
        onChange={e => { setFind(e.target.value); setAt(0); }}
        onKeyDown={e => {
          if (e.key === "Escape") { e.preventDefault(); setFind(null); }
          else if (e.key === "Enter" && hits.length) { e.preventDefault(); setAt((cur + (e.shiftKey ? hits.length - 1 : 1)) % hits.length); }  // Enter: next match, Shift+Enter: the one before
        }} />
      <span className="fp-count" role="status">{find ? (hits.length ? `${cur + 1} of ${hits.length}` : "No matches") : ""}</span>
      <IconButton label="Close search" onClick={() => setFind(null)}><X className="ic-s" /></IconButton>
    </div>}
    {diff && <div className="hbar fp-find" role="status">
      {d === undefined ? <span className="muted">Loading changes</span> : typeof d === "string" ? <span className="diff-del">{d}</span>
        : d.patch ? <><span className="muted">Changes since this chat started</span><DiffNums adds={d.adds} dels={d.dels} /></> : <span className="muted">This chat has not changed this file</span>}
    </div>}
    <FileBody name={name} url={url} text={text} ver={seen.ver} onComment={canComment && !diff && !isMd(name) ? (line, expect, comment) => post("/api/comment", { project: project ?? "", path: disk, line, expect, comment, chat }).then(onWrote) : undefined} patch={diff && typeof d === "object" && d.patch ? d.patch : undefined} hits={find != null && canFind ? hits : undefined} cur={hits.length ? hits[cur] : undefined} />
  </section>;
});
