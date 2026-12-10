import { memo, useEffect, useRef, useState, type CSSProperties, type KeyboardEvent } from "react";
import { base, get } from "./api";
import { Chevron, File, Folder } from "./Dialog";

type Entry = { name: string; dir: boolean; url?: string; more?: number };  // name: relative to the workspace (/api/tree); more: the last entry of a cut folder, how many it left out

// the workspace as a tree that loads a folder when it is opened (/api/tree, one level a call). Folders are disclosure buttons (aria-expanded), not role=tree, but the rows are ONE tab stop (the last focused, else the open file's, else the first): Up/Down/Home/End move, Right opens a folder, Left closes it or goes to the parent. The open file's row is aria-current.
// rev: the chat's file list, refetched on a run's writes: the opened folders are read again with it. Keyed by project by the parent, so another chat starts closed.
export default memo(function FileTree({ project, rev, current, onFile }: { project: string; rev: unknown; current: string; onFile: (name: string, url: string) => void }) {
  const [open, setOpen] = useState<ReadonlySet<string>>(new Set([""]));  // "" = the workspace itself
  const [lists, setLists] = useState<Record<string, Entry[] | string>>({});  // a folder's entries, or why they could not be read
  const mounted = useRef(true);
  useEffect(() => { mounted.current = true; return () => { mounted.current = false; }; }, []);
  const load = (dir: string) => get(`/api/tree?project=${encodeURIComponent(project)}&dir=${encodeURIComponent(dir)}`).then(
    (r: Entry[]) => mounted.current && setLists(l => ({ ...l, [dir]: r })), (e: Error) => mounted.current && setLists(l => ({ ...l, [dir]: String(e.message ?? e) })));
  useEffect(() => { open.forEach(load); }, [project, rev]);  // eslint-disable-line react-hooks/exhaustive-deps -- a folder opened later loads itself in toggle
  const toggle = (dir: string) => {
    const o = new Set(open);
    if (o.delete(dir)) return setOpen(o);
    setOpen(o.add(dir));
    load(dir);  // every time: a folder collapsed while the agent wrote in it holds an old list (the cached rows show until the reply lands)
  };
  const nav = useRef<HTMLElement>(null), stop = useRef<Element | null>(null);  // stop: the row that was focused last
  const btns = () => [...nav.current!.querySelectorAll<HTMLButtonElement>("button.ri")];
  useEffect(() => {  // every render: exactly one row is a tab stop (React does not manage tabIndex here)
    const b = btns(), t = b.find(x => x === stop.current) ?? b.find(x => x.hasAttribute("aria-current")) ?? b[0];
    b.forEach(x => { x.tabIndex = x === t ? 0 : -1; });
  });
  const keys = (e: KeyboardEvent<HTMLElement>) => {
    const b = btns(), i = b.indexOf(e.target as HTMLButtonElement), t = e.target as HTMLButtonElement, ex = t.getAttribute("aria-expanded");
    const to = ({ ArrowDown: b[i + 1], ArrowUp: b[i - 1], Home: b[0], End: b[b.length - 1] } as Record<string, HTMLButtonElement | undefined>)[e.key];
    if (i < 0) return;
    if (e.key in { ArrowDown: 1, ArrowUp: 1, Home: 1, End: 1 }) { e.preventDefault(); to?.focus(); }
    else if (e.key === "ArrowRight" && ex === "false") { e.preventDefault(); t.click(); }
    else if (e.key === "ArrowLeft") { e.preventDefault(); if (ex === "true") t.click(); else t.closest("li")?.parentElement?.closest("li")?.querySelector<HTMLElement>(":scope > button")?.focus(); }
  };
  const rows = (dir: string, lvl: number) => {  // a function, not a component: a new component type every render would remount the rows and drop the focus
    const l = lists[dir];
    if (l === undefined) return <p className="muted tree-note" style={{ "--lvl": lvl } as CSSProperties}>Loading</p>;
    if (typeof l === "string") return <p className="tone-bad tree-note" style={{ "--lvl": lvl } as CSSProperties} role="alert">{l}</p>;
    return <ul>{l.map(e => <li key={e.name} style={{ "--lvl": lvl } as CSSProperties}>
      {e.more ? <p className="muted tree-note">{e.more} more not shown</p> : e.dir ? <>
        <button type="button" className="ri mono" aria-expanded={open.has(e.name)} title={e.name} onClick={() => toggle(e.name)}><Chevron className="chev" /><Folder className="ic-s" /><span className="file-n">{base(e.name)}</span></button>
        {open.has(e.name) && rows(e.name, lvl + 1)}
      </> : <button type="button" className="ri mono" title={e.name} aria-current={e.url === current || undefined} onClick={() => onFile(e.name, e.url!)}><File className="ic-s" /><span className="file-n">{base(e.name)}</span></button>}
    </li>)}{!l.length && <li className="muted tree-note" style={{ "--lvl": lvl } as CSSProperties}>Empty</li>}</ul>;
  };
  return <nav ref={nav} id="pane-tree" className="tree" aria-label="Project files" onKeyDown={keys} onFocus={e => { stop.current = e.target; }}>{rows("", 0)}</nav>;
});
