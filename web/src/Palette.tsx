import { ComponentType, KeyboardEvent, useMemo, useRef, useState } from "react";
import { base, FileItem, searxState, Status, useLaunch } from "./api";
import Dialog, { Gear, Play, Plus, Search, Stop } from "./Dialog";
import { openPage, projectHash, settingsTo } from "./route";
import { INDEX } from "./settings/Find";

type Row = { group: string; label: string; meta?: string; desc?: string; icon?: ComponentType<{ className?: string }>; run: () => void };

// the matched substring [start, end) of q in t; null = no match
const hit = (q: string, t: string): [number, number] | null => {
  const i = t.toLowerCase().indexOf(q);
  return i < 0 ? null : [i, i + q.length];
};
const marked = (t: string, at: [number, number] | null) =>
  at ? <>{t.slice(0, at[0])}<b>{t.slice(at[0], at[1])}</b>{t.slice(at[1])}</> : t;

const PREFIX: Record<string, string> = { ">": "Actions", "@": "Files", "#": "Settings" };

// Ctrl+K: actions (what the state allows), chats, Settings rows and the chat's files in one list. A leading > @ or # narrows it to one group.
// Reuses Dialog, the .ri rows and the Settings INDEX; a chosen row runs once the dialog has closed (the page behind is inert while it is open)
export default function Palette({ s, files, refresh, onChat, onFile, onClose }: { s: Status; files: FileItem[]; refresh: () => void; onChat: (id: string | null) => void; onFile: (name: string, url: string) => void; onClose: (run?: () => void) => void }) {
  const launch = useLaunch(s, refresh), sx = searxState(s, launch), [q, setQ] = useState(""), [i, setI] = useState(0), chosen = useRef<() => void>(undefined);
  const actRef = useRef({ launch, sx, onChat }); actRef.current = { launch, sx, onChat };
  const scope = PREFIX[q[0]], term = (scope ? q.slice(1) : q).trim().toLowerCase();
  // a chosen action runs after this dialog is gone, so a failure goes to the footer: no row is left to show it
  const fail = (what: string) => (m: string) => { if (m) dispatchEvent(new CustomEvent("msg", { detail: what + " failed: " + m })); };
  const local = s.mode === "local", model = s.models.includes(localStorage.lastModel) ? localStorage.lastModel : s.models[0];
  const actions = useMemo<Row[]>(() => [
    { group: "Actions", label: "New chat", icon: Plus, run: () => actRef.current.onChat(null) },
    ...(local && s.health === "stopped" && model ? [{ group: "Actions", label: "Start " + base(model).replace(/^run_|\.sh$/g, ""), icon: Play, run: () => actRef.current.launch.start(model).then(fail("start")) }] : []),
    ...(local && s.health !== "stopped" ? [{ group: "Actions", label: "Stop model", icon: Stop, run: () => actRef.current.launch.stop().then(fail("stop")) }] : []),
    { group: "Actions", label: sx.busy ? "Search engine is " + sx.word : sx.label, icon: sx.up ? Stop : Play, run: () => actRef.current.sx.busy || actRef.current.sx.toggle().then(fail(actRef.current.sx.up ? "stop" : "start")) },
    { group: "Actions", label: "Open Settings", icon: Gear, run: () => settingsTo("general") },
  ], [local, s.health, model, sx.busy, sx.word, sx.label, sx.up]);
  const active = !!term || !!scope;
  const chats = useMemo<Row[]>(() => {
    const out: Row[] = [];
    for (let k = 0; k < s.chats.length; k++) {
      const c = s.chats[k];
      if (c.archived) continue;
      out.push({ group: "Chats", label: c.title.replace(/\s+/g, " "), meta: c.project && base(c.project), run: () => onChat(c.id) });
      if (!active && out.length >= 5) break;
    }
    return out;
  }, [s.chats, onChat, active]);
  const rows = useMemo<Row[]>(() => !active || (scope && scope !== "Settings") ? [] : INDEX.filter(([pg, , , only]) => (!only || only === s.mode) && !(s.mode === "remote" && pg === "limits"))
    .map(([pg, t, d]) => ({ group: "Settings", label: t, meta: pg[0].toUpperCase() + pg.slice(1), desc: d, run: () => settingsTo(pg + "/" + encodeURIComponent(t)) })), [s.mode, active, scope]);
  const projects = useMemo<Row[]>(() => !active || scope ? [] : s.projects.map(p => ({ group: "Projects", label: base(p.path), meta: "Project page", run: () => openPage(projectHash(p.path)) })), [s.projects, active, scope]);  // typed only: too many to list unasked
  const fl = useMemo<Row[]>(() => !active || (scope && scope !== "Files") ? [] : files.map(f => ({ group: "Files", label: f.name, run: () => onFile(f.name, f.url) })), [files, onFile, active, scope]);
  // no query: the recent chats and every action the state allows; no settings (too many to list)
  const found = useMemo(() => {
    const all = (scope === "Actions" ? actions : scope === "Files" ? fl : scope === "Settings" ? rows : [...actions, ...chats, ...rows, ...projects, ...fl]);
    if (!term) return (scope ? all : [...actions, ...chats]).map(r => ({ r, at: null as [number, number] | null }));
    const labelHits: { r: Row; at: [number, number] | null }[] = [];
    const descHits: { r: Row; at: [number, number] | null }[] = [];
    for (let k = 0; k < all.length; k++) {
      const r = all[k], at = hit(term, r.label);
      if (at) labelHits.push({ r, at });
      else if (r.desc?.toLowerCase().includes(term)) descHits.push({ r, at: null });
    }
    const merged = descHits.length ? [...labelHits, ...descHits] : labelHits;
    if (scope) return merged;
    const counts: Record<string, number> = {};  // an unscoped query shows 6 per group
    const capped: typeof merged = [];
    for (let k = 0; k < merged.length; k++) {
      const g = merged[k].r.group, c = (counts[g] ?? 0) + 1;
      if (c <= 6) { counts[g] = c; capped.push(merged[k]); }
    }
    return capped;
  }, [term, scope, actions, chats, rows, projects, fl]);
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
