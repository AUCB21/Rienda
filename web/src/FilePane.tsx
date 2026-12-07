import { memo, useEffect, useRef, useState, type KeyboardEvent } from "react";
import { base, openOS, readText } from "./api";
import { CopyBtn, OpenOut, X } from "./Dialog";
import { Button, IconButton, useSlidingPill } from "./ui";
import { FileBody, needsText } from "./FileView";

export type PaneTab = { name: string; url: string };  // name: the path shown (relative to the project); url: where it is served

// the strip over the right column: Activity, then one closeable tab per open file. tab "" = Activity. A close button sits beside its tab, not inside it (a button in a tab is nested-interactive)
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
  const tabBtn = (id: string, label: string, title?: string) =>
    <button type="button" role="tab" aria-selected={tab === id} tabIndex={tab === id ? 0 : -1} className="tab" title={title} onClick={() => onTab(id)}>{label}</button>;
  return <div ref={ref} className="tabs ftabs" role="tablist" aria-label="Right panel" onKeyDown={keys}>
    {tabBtn("", "Activity")}
    {tabs.map(t => <span key={t.url} className="ftab">
      {tabBtn(t.url, base(t.name), t.name)}
      <IconButton label={`Close ${base(t.name)}`} onClick={() => onClose(t.url)}><X className="ic-s" /></IconButton>
    </span>)}
  </div>;
}

// a file open in the right column. It reads its text again whenever rev changes (the chat's file list is refetched on a run's start, end and each write), so it follows what the agent edits
export default memo(function FilePane({ name, url, rev }: PaneTab & { rev: unknown }) {
  const [text, setText] = useState<string | null>();  // undefined: loading
  const [seen, setSeen] = useState({ rev, ver: 0 });
  if (seen.rev !== rev) setSeen({ rev, ver: seen.ver + 1 });
  useEffect(() => {
    let on = true;  // a slower reply for a tab switched away from must not land here
    if (needsText(name)) readText(url).then(t => on && setText(t), () => on && setText(null));
    return () => { on = false; };
  }, [name, url, rev]);
  const dir = name.slice(0, name.lastIndexOf("/") + 1), file = name.slice(dir.length);
  return <section className="code fp" aria-label={name}>
    <div className="hbar">
      <h2 className="path" title={name}><bdi><span className="path-dir">{dir}</span>{file}</bdi></h2>
      {text != null && <CopyBtn text={text} label="Copy file" />}
      <IconButton label="Open with the default app" onClick={() => openOS(url)}><OpenOut /></IconButton>
      <Button size="s" href={url} download={file}>Download</Button>
    </div>
    <FileBody name={name} url={url} text={text} ver={seen.ver} />
  </section>;
});
