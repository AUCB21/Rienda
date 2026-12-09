import { ComponentType, KeyboardEvent, useRef, useState } from "react";
import { base, FileItem, searxState, Status, useLaunch } from "./api";
import Dialog, { Gear, Play, Plus, Search, Stop } from "./Dialog";
import { chatHash, openPage, projectHash, settingsTo } from "./route";
import { INDEX } from "./settings/Find";

type Row = { group: string; label: string; meta?: string; desc?: string; icon?: ComponentType<{ className?: string }>; run: () => void };

// the matched letter positions of q in t (a substring: letters in order matched nearly every long chat title); null = no match
const hit = (q: string, t: string): number[] | null => {
  const i = t.toLowerCase().indexOf(q);
  return i < 0 ? null : [...Array(q.length).keys()].map(k => i + k);
};
const marked = (t: string, at: number[]) => t.split("").map((c, k) => at.includes(k) ? <b key={k}>{c}</b> : c);

const PREFIX: Record<string, string> = { ">": "Actions", "@": "Files", "#": "Settings" };

// Ctrl+K: actions (what the state allows), chats, Settings rows and the chat's files in one list. A leading > @ or # narrows it to one group.
// Reuses Dialog, the .ri rows and the Settings INDEX; a chosen row runs once the dialog has closed (the page behind is inert while it is open)
export default function Palette({ s, files, refresh, onChat, onFile, onClose }: { s: Status; files: FileItem[]; refresh: () => void; onChat: (id: string | null) => void; onFile: (name: string, url: string) => void; onClose: (run?: () => void) => void }) {
  const launch = useLaunch(s, refresh), sx = searxState(s, launch), [q, setQ] = useState(""), [i, setI] = useState(0), chosen = useRef<() => void>(undefined);
  const scope = PREFIX[q[0]], term = (scope ? q.slice(1) : q).trim().toLowerCase();
  // a chosen action runs after this dialog is gone, so a failure goes to the footer: no row is left to show it
  const fail = (what: string) => (m: string) => { if (m) dispatchEvent(new CustomEvent("msg", { detail: what + " failed: " + m })); };
  const local = s.mode === "local", model = s.models.includes(localStorage.lastModel) ? localStorage.lastModel : s.models[0];
  const actions: Row[] = [
    { group: "Actions", label: "New chat", icon: Plus, run: () => onChat(null) },
    ...(local && s.health === "stopped" && model ? [{ group: "Actions", label: "Start " + base(model).replace(/^run_|\.sh$/g, ""), icon: Play, run: () => launch.start(model).then(fail("start")) }] : []),
    ...(local && s.health !== "stopped" ? [{ group: "Actions", label: "Stop model", icon: Stop, run: () => launch.stop().then(fail("stop")) }] : []),
    { group: "Actions", label: sx.busy ? "Search engine is " + sx.word : sx.label, icon: sx.up ? Stop : Play, run: () => sx.busy || sx.toggle().then(fail(sx.up ? "stop" : "start")) },
    { group: "Actions", label: "Open Settings", icon: Gear, run: () => settingsTo("general") },
  ];
  const chats: Row[] = s.chats.filter(c => !c.archived).map(c => ({ group: "Chats", label: c.title.replace(/\s+/g, " "), meta: c.project && base(c.project), run: () => onChat(c.id) }));
  const rows: Row[] = (INDEX.filter(([pg, , , only]) => (!only || only === s.mode) && !(s.mode === "remote" && pg === "limits"))
    .map(([pg, t, d]) => ({ group: "Settings", label: t, meta: pg[0].toUpperCase() + pg.slice(1), desc: d, run: () => settingsTo(pg + "/" + encodeURIComponent(t)) })));
  const projects: Row[] = s.projects.map(p => ({ group: "Projects", label: base(p.path), meta: "Project page", run: () => openPage(projectHash(base(p.path))) }));  // typed only: too many to list unasked
  const fl: Row[] = files.map(f => ({ group: "Files", label: f.name, run: () => onFile(f.name, f.url) }));
  const all = [...actions, ...chats, ...rows, ...projects, ...fl].filter(r => !scope || r.group === scope);
  // no query: the recent chats and every action the state allows; no settings (too many to list)
  const found = (term ? all.flatMap(r => { const at = hit(term, r.label) ?? (r.desc?.toLowerCase().includes(term) ? [] : null); return at ? [{ r, at }] : []; })
    .sort((a, b) => +(b.at.length > 0) - +(a.at.length > 0)) : (scope ? all : [...actions, ...chats.slice(0, 5)]).map(r => ({ r, at: [] as number[] })))
    .filter(({ r }, k, a) => scope || !term ? true : a.slice(0, k).filter(x => x.r.group === r.group).length < 6);  // an unscoped query shows 6 per group
  const sel = Math.min(i, found.length - 1);
  const pick = (r: Row) => { chosen.current = r.run; return true; };
  const key = (e: KeyboardEvent, close: () => void) => {
    if (e.key === "ArrowDown" || e.key === "ArrowUp") { e.preventDefault(); if (found.length) setI((sel + (e.key === "ArrowDown" ? 1 : found.length - 1)) % found.length); }
    else if (e.key === "Enter" && found[sel]) { e.preventDefault(); pick(found[sel].r) && close(); }
  };
  return <Dialog label="Command palette" className="small" onClose={() => onClose(chosen.current)}>{close => <div className="mbody">
    <div className="sfind"><Search className="ic-s" />
      <input data-focus role="combobox" aria-label="Command palette" aria-autocomplete="list" aria-expanded aria-controls="pal-list" aria-activedescendant={found.length ? "pal-" + sel : undefined}
        autoComplete="off" placeholder="Search chats, actions, settings, files" value={q} onChange={e => { setQ(e.target.value); setI(0); }} onKeyDown={e => key(e, close)} /></div>
    <div id="pal-list" role="listbox" aria-label="Results" className="find-results">
      {found.length ? found.map(({ r, at }, k) => <div key={r.group + r.label + k} role="presentation">
        {(k === 0 || found[k - 1].r.group !== r.group) && <div className="muted" role="presentation">{r.group}</div>}
        <div id={"pal-" + k} role="option" aria-selected={k === sel} className="ri" onMouseDown={e => e.preventDefault()} onClick={() => pick(r) && close()}>
          {r.icon && <r.icon />}<span className="chat-title">{marked(r.label, at)}</span>{r.meta && <span className="chat-meta muted">{r.meta}</span>}</div>
      </div>) : <div className="muted" role="status">Nothing matches</div>}
    </div>
    <p className="muted"><kbd>&gt;</kbd> actions · <kbd>@</kbd> files · <kbd>#</kbd> settings · <kbd>esc</kbd> closes</p>
  </div>}</Dialog>;
}
