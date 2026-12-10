import { memo, useCallback, useEffect, useMemo, useRef, useState, type Dispatch, type SetStateAction } from "react";
import { get, openOS, post, readText, revealOS, Status } from "./api";
import { CopyBtn, More, OpenOut, Sidebar, X } from "./Dialog";
import { DiffNums, IconButton, items, Menu, Switch } from "./ui";
import { FileBody, LINE_CAP, isMd, needsText } from "./FileView";

export type PaneTab = { name: string; url: string };  // name: the path shown (relative to the project); url: where it is served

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
  const lowerLines = useMemo(() => find != null && canFind ? text!.split(/\r?\n/, LINE_CAP).map(l => l.toLowerCase()) : null, [text, find != null && canFind]);
  const hits = useMemo(() => {
    const q = (canFind && find || "").toLowerCase();
    if (!q || !lowerLines) return [];
    const out: number[] = [];
    for (let i = 0; i < lowerLines.length; i++) if (lowerLines[i].includes(q)) out.push(i);
    return out;
  }, [lowerLines, canFind, find]);
  const onComment = useCallback((line: number, expect: string, comment: string) =>
    post("/api/comment", { project: project ?? "", path: disk, line, expect, comment, chat }).then(onWrote), [project, disk, chat, onWrote]);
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
    <FileBody name={name} url={url} text={text} ver={seen.ver} onComment={canComment && !diff && !isMd(name) ? onComment : undefined} patch={diff && typeof d === "object" && d.patch ? d.patch : undefined} hits={find != null && canFind ? hits : undefined} cur={hits.length ? hits[cur] : undefined} />
  </section>;
});
