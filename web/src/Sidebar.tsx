import { Button, IconButton, IconSwap, RenameInput, SwapText, tip, vt } from "./ui";
import { CSSProperties, ReactNode, useEffect, useLayoutEffect, useRef, useState } from "react";
import { base, get, post, Queued, SearchHit, Status } from "./api";
import Dialog, { Check, Chevron, Folder, ListCheck, Moon, More, Plus, Search, Sidebar as SidebarIcon, Gear, Sliders, Sun, Terminal, X } from "./Dialog";

type Chat = Status["chats"][0];

type Props = {
  s: Status; chat: string; drafts: Record<string, string>; queue: Queued[]; liveChat?: string; collapsed: boolean; phone: boolean;
  onToggle: () => void; onOpen: (id: string | null) => void; onDelete: (id: string) => void;
  onSettings: () => void; settingsOpen: boolean; onRuns: () => void; runsOpen: boolean; onProject: (name: string) => void; refresh: () => void;
  projectOf: (id: string) => string | null; onNewIn: (path: string | null) => void;
};

type Project = Status["projects"][0];
const tagOf = (i?: Project) => i?.trusted ? "trusted" : i?.writable ? "writable" : "";

// a collapsible sidebar section: a label button over an .acc body that is inert while closed; state (right: the label's readout) comes from the parent
// follows the OS light/dark setting until the user picks one (kept in localStorage.theme); index.html sets the first paint
function ThemeBtn() {
  const [light, setLight] = useState(() => document.documentElement.dataset.theme === "light");
  const apply = (l: boolean) => vt(() => { document.documentElement.dataset.theme = l ? "light" : "dark"; setLight(l); });
  useEffect(() => {
    const q = matchMedia("(prefers-color-scheme: light)"), f = () => localStorage.theme || apply(q.matches);
    q.addEventListener("change", f);
    return () => q.removeEventListener("change", f);
  }, []);
  const label = light ? "Switch to dark theme" : "Switch to light theme";
  return <IconButton label={label} onClick={() => { localStorage.theme = light ? "dark" : "light"; apply(!light); }}><IconSwap on={light} a={<Sun />} b={<Moon />} /></IconButton>;
}

function Section({ title, open, onToggle, children }: { title: string; open: boolean; onToggle: () => void; children: ReactNode }) {
  const chev = <Chevron className="chev" />;
  return <div className={"sec hc" + (open ? " is-open" : "")}>
    <button className="label" aria-expanded={open} onClick={onToggle}><span>{title}</span>{chev}</button>
    <div className="acc"><div className="acc-in" inert={!open}>{children}</div></div>
  </div>;
}

// the first match of the search query gets a <mark>
function Hit({ text, q }: { text: string; q: string }) {
  const i = q ? text.toLowerCase().indexOf(q.toLowerCase()) : -1;
  return i < 0 ? <>{text}</> : <>{text.slice(0, i)}<mark>{text.slice(i, i + q.length)}</mark>{text.slice(i + q.length)}</>;
}

function ChatRow({ i, c, q, hit, active, answering, renaming, menuOpen, meta, onOpen, onMenu, onRename }: { i: number; c: Chat; q: string; hit: boolean; active: boolean; answering: boolean; renaming: boolean; menuOpen: boolean; meta: ReactNode; onOpen: () => void; onMenu?: (x: number, y: number) => void; onRename: (v: string | null) => void }) {
  return (
    <div style={{ "--vtn": "c-" + CSS.escape(c.id) } as CSSProperties} className={"chat" + (answering ? " is-wait" : "") + (menuOpen ? " is-menu" : "")}
      onContextMenu={onMenu && (e => {
        e.preventDefault();
        (e.currentTarget.querySelector(".chat-pick") as HTMLElement | null)?.focus({ preventScroll: true });  // the menu returns focus here
        onMenu(e.clientX, e.clientY);
      })}>
      {renaming ? <RenameInput title={c.title} onDone={onRename} /> : <button className={"ri chat-pick" + (hit ? " is-hit" : "")} title={c.title} aria-current={active || undefined} onClick={onOpen}>
        {c.unread && <i className="unread-dot" role="img" aria-label="unread" />}
        <span className="chat-title"><Hit text={c.title} q={q} /></span>
        <span className={"chat-meta muted" + (answering ? " shine" : "") + (hit ? " is-hit" : "")}>{meta}</span>
      </button>}
      {onMenu && !renaming && <button className="iconbtn chat-more" aria-label={"Actions for " + c.title} {...tip("Chat actions")} aria-haspopup="menu" aria-expanded={menuOpen}
        onClick={e => { const r = e.currentTarget.getBoundingClientRect(); onMenu(r.right, r.bottom); }}><More className="ic-s" /></button>}
    </div>
  );
}

type MenuProps = { c: Chat; x: number; y: number; canDelete: boolean; canMove: boolean; project: string | null; projects: string[]; onClose: () => void;
  onMeta: (body: Record<string, unknown>) => void; onRename: () => void; onFork: () => void; onDelete: () => void };

// the chat's context menu (right-click or the "..." button); letters are shortcuts, arrows move between items
function ChatMenu({ c, x, y, canDelete, canMove, project, projects, onClose, onMeta, onRename, onFork, onDelete }: MenuProps) {
  const ref = useRef<HTMLDivElement>(null);
  const [moving, setMoving] = useState(false);  // the menu shows the project targets instead
  const [pos, setPos] = useState({ x, y });
  const [armed, setArmed] = useState(false);  // Delete: the first activation arms it, the second deletes
  useLayoutEffect(() => ref.current!.showPopover(), []);  // popover="auto": the top layer, and an outside click or Escape closes it natively (onToggle)
  useLayoutEffect(() => {  // clamp inside the viewport
    const { offsetWidth: w, offsetHeight: h } = ref.current!;  // not getBoundingClientRect: the entry animation scales it
    setPos({ x: Math.max(4, Math.min(x, innerWidth - w - 4)), y: Math.max(4, Math.min(y, innerHeight - h - 4)) });
  }, [x, y]);
  useEffect(() => {
    const back = document.activeElement as HTMLElement | null;  // the "..." or row button that had focus when the menu opened
    ref.current!.querySelector<HTMLElement>("[role=menuitem]")?.focus({ preventScroll: true });
    // give focus back unless something else took it (a click elsewhere, the rename input); cleanup can run before the menu leaves the DOM
    const menu = ref.current!;
    return () => { const a = document.activeElement; if (!a || a === document.body || menu.contains(a)) back?.focus({ preventScroll: true }); };
  }, []);
  useEffect(() => { if (moving) ref.current!.querySelector<HTMLElement>("[role=menuitem]")?.focus({ preventScroll: true }); }, [moving]);
  useEffect(() => {
    // only scrolling of the sidebar itself closes the menu, not the chat pane following a stream
    const scroll = (e: Event) => { if ((e.target as Element).closest?.(".side")) onClose(); };
    const key = (e: KeyboardEvent) => {
      if ((e.target as Element).tagName === "INPUT") return;
      const items = [...ref.current!.querySelectorAll<HTMLElement>("[role=menuitem]")];
      const cur = items.indexOf(document.activeElement as HTMLElement);
      if (e.key === "ArrowDown" || e.key === "ArrowUp") {
        e.preventDefault();
        const next = e.key === "ArrowDown" ? cur + 1 : cur <= 0 ? items.length - 1 : cur - 1;
        items[next % items.length].focus();
      } else if (e.key.length === 1 && !e.ctrlKey && !e.metaKey && !e.altKey) items.find(b => b.dataset.key === e.key.toUpperCase())?.click();
    };
    document.addEventListener("keydown", key);
    document.addEventListener("scroll", scroll, true);
    window.addEventListener("resize", onClose);
    return () => {
      document.removeEventListener("keydown", key);
      document.removeEventListener("scroll", scroll, true);
      window.removeEventListener("resize", onClose);
    };
  }, [onClose]);
  const act = (f: () => void) => () => { f(); onClose(); };
  const item = (label: string, key: string, onClick: () => void) =>
    <button role="menuitem" className="ri" data-key={key} onClick={onClick}><span>{label}</span>{key && <kbd>{key}</kbd>}</button>;
  const pop = { ref, role: "menu", className: "menu", popover: "auto" as const, style: { left: pos.x, top: pos.y },  // closed natively (outside click, Escape): the chat menu goes; skipped if it was unmounted meanwhile
    onToggle: (e: React.ToggleEvent<HTMLDivElement>) => {
      const el = e.currentTarget;
      if (e.newState === "closed" && el.isConnected) Promise.allSettled(el.getAnimations().map(a => a.finished)).then(() => el.isConnected && onClose());  // let the exit transition finish first
    } };
  if (moving) return (
    <div {...pop} aria-label="Move to project">
      {[null, ...projects].map(p => <button key={p ?? ""} role="menuitem" className="ri" title={p ?? undefined}
        onClick={act(() => p !== project && onMeta({ project: p ?? "" }))}><span className={p ? "mono" : ""}>{p ? base(p) : "No project"}</span>{p === project && <Check className="ic-s" />}</button>)}
    </div>
  );
  return (
    <div {...pop} aria-label="Chat actions">
      {item(c.pinned ? "Unpin" : "Pin", "P", act(() => onMeta({ pinned: !c.pinned })))}
      {item(c.unread ? "Mark as read" : "Mark as unread", "U", act(() => onMeta({ unread: !c.unread })))}
      {item("Rename", "R", act(onRename))}
      {item("Fork", "F", act(onFork))}
      {canMove && item("Move to project", "M", () => setMoving(true))}
      <hr className="cm-sep" />
      {item(c.archived ? "Unarchive" : "Archive", "A", act(() => onMeta({ archived: !c.archived })))}
      {canDelete && <button role="menuitem" className="ri danger" data-key="D"
        onClick={() => armed ? act(onDelete)() : setArmed(true)}><SwapText text={armed ? "Click again to delete" : "Delete"} /><kbd>D</kbd></button>}
    </div>
  );
}

// "New project": names a folder in the projects root, then a new chat opens in it; a taken or bad name shows the server's refusal here
function NewProject({ root, onDone, onClose }: { root: string; onDone: (path: string) => void; onClose: () => void }) {
  const [name, setName] = useState(""), [err, setErr] = useState("");
  return <Dialog label="New project" head className="small" onClose={onClose}>
    <form onSubmit={e => { e.preventDefault(); post("/api/project", { name: name.trim() }).then(r => onDone(r.path), (x: Error) => setErr(x.message)); }}>
      <div className="muted">A folder in {root}</div>
      <div className="row"><input data-focus aria-label="Project name" placeholder="e.g. my-app" value={name} onChange={e => { setName(e.target.value); setErr(""); }} />
        <Button variant="primary" disabled={!name.trim()}>Create</Button></div>
      <div className="tone-bad" role="alert">{err}</div>
    </form>
  </Dialog>;
}

export default function Sidebar({ s, chat, drafts, queue, liveChat, collapsed, phone, onToggle, onOpen, onDelete, onSettings, settingsOpen, onRuns, runsOpen, onProject, refresh, projectOf, onNewIn }: Props) {
  const [newProj, setNewProj] = useState(false);  // the "New project" modal is open
  const [q, setQ] = useState("");
  const [folded, setFolded] = useState<string[]>(() => JSON.parse(localStorage.getItem("folded") ?? "[]"));  // project paths ("" = No project) collapsed by the user
  const [secs, setSecs] = useState<Record<string, boolean>>({});  // open Section flags; kept here so a section that comes and goes (archived) keeps its state
  const sec = (k: string, force = false) => ({ open: force || !!secs[k], onToggle: () => setSecs({ ...secs, [k]: !secs[k] }) });  // force: open regardless (searching)
  const [menu, setMenu] = useState<{ id: string; x: number; y: number } | null>(null);  // only one chat menu open at a time
  const [renaming, setRenaming] = useState<string | null>(null);
  const search = useRef<HTMLInputElement>(null);
  // the open chat is highlighted (an unsaved new one gets its own row)
  // unsaved chats (no answer yet) aren't on the server's list: show the open one and a running one, so a run you switched away from stays reachable
  const unsaved = [...new Set([chat, liveChat])].filter((id): id is string => !!id && !s.chats.some(c => c.id === id));
  const rows: Chat[] = [...unsaved.map(id => ({ id, title: "New chat", count: 0 })), ...s.chats];
  const [hits, setHits] = useState<SearchHit[]>([]);  // full-text matches inside the chats, not just their titles
  useEffect(() => {
    if (!q.trim()) return setHits([]);
    let dead = false;
    const t = setTimeout(() => get("/api/search?q=" + encodeURIComponent(q)).then(h => { if (!dead) setHits(h); }, () => { if (!dead) setHits([]); }), 250);
    return () => { dead = true; clearTimeout(t); };
  }, [q]);
  const hitOf = (id: string) => hits.find(h => h.chat === id);
  const shown = rows.filter(c => c.title.toLowerCase().includes(q.toLowerCase()) || hitOf(c.id));
  // project groups that hold chats, ordered by their newest chat (rows is newest first), then "No project" (null) last; projects without chats
  // fold into "Other projects". Archived chats stay in their own group at the bottom.
  const projs = [...new Set([...s.projects.map(p => p.path), ...rows.map(c => projectOf(c.id)).filter((p): p is string => !!p)])];
  const members = (p: string | null) => shown.filter(c => !c.archived && projectOf(c.id) === p);
  const newest = (p: string | null) => rows.findIndex(c => !c.archived && projectOf(c.id) === p);
  const groups = [null, ...projs].filter(p => newest(p) >= 0).sort((a, b) => +(a === null) - +(b === null) || newest(a) - newest(b))
    .map(p => ({ key: p, cs: members(p) })).filter(g => !q || g.cs.length);  // searching hides groups with no match
  const empty = q ? [] : projs.filter(p => newest(p) < 0).sort((a, b) => a.localeCompare(b));
  const archived = shown.filter(c => c.archived);
  const menuChat = menu && s.chats.find(c => c.id === menu.id);
  const patch = (body: Record<string, unknown>) => post("/api/chat/meta", body).then(() => refresh());
  const fork = (id: string) => post("/api/chat/fork", { id }).then(async r => { await refresh(); onOpen(r.chat); });
  const open = (c: Chat) => { if (c.unread) patch({ id: c.id, unread: false }); onOpen(c.id); };
  // an unchanged title is not posted, so the default title does not get frozen in as a custom one
  const rename = (c: Chat, v: string | null) => {
    setRenaming(null);
    const t = v?.trim();
    if (t !== undefined && t !== c.title) patch({ id: c.id, title: t });
  };
  const openMenu = (id: string, x: number, y: number) => setMenu(m => m?.id === id && m.x === x && m.y === y ? null : { id, x, y });
  const toggleFold = (k: string) => {
    const f = folded.includes(k) ? folded.filter(x => x !== k) : [...folded, k];
    localStorage.setItem("folded", JSON.stringify(f));
    setFolded(f);
  };
  const rowOf = (c: Chat, i: number) => {
    const nq = queue.filter(x => x.chat === c.id).length, answering = c.id === liveChat;
    const draft = c.id !== chat && drafts[c.id]?.trim();
    const meta = [c.pinned && "pinned", answering && "answering", nq > 0 && `${nq} queued`, draft && "draft"].filter(Boolean).join(" · ");
    const h = q && hitOf(c.id);  // a content match shows where it matched; the search marks it with [ ]
    const saved = s.chats.some(x => x.id === c.id);  // the unsaved "New chat" row has no menu
    return <ChatRow key={c.id} i={i} c={c} q={q} hit={!!h} active={c.id === chat} answering={answering} renaming={renaming === c.id} menuOpen={menu?.id === c.id}
      meta={h ? <>{h.snippet.split(/\[(.*?)\]/).map((p, i) => i % 2 ? <mark key={i}>{p}</mark> : p)}</> : meta}
      onOpen={() => open(c)} onMenu={saved ? (x, y) => openMenu(c.id, x, y) : undefined} onRename={v => rename(c, v)} />;
  };
  const state = s.health.split(" ")[0];
  const icons = collapsed && !phone;  // the 64-wide icon column; on the phone a collapsed sidebar is a closed drawer, never icons
  const flag = !icons ? "" : liveChat && liveChat !== chat ? " is-live" : s.chats.some(c => c.unread) ? " is-unread" : "";  // collapsed: a dot on the toggle says there is something to see (a run in another chat, unread chats)
  const openSearch = () => { onToggle(); setTimeout(() => search.current?.focus()); };

  return (
    <aside className={"side" + (icons ? " collapsed" : collapsed ? " is-closed" : "")} aria-label="Sidebar" tabIndex={-1}>
      <div className="brand">
        <IconButton label={collapsed ? "Expand sidebar" : phone ? "Close sidebar" : "Collapse sidebar"} className={"side-tog" + flag} aria-expanded={!collapsed} onClick={onToggle}>{phone && !collapsed ? <X /> : <SidebarIcon />}</IconButton>
        <span className="mark hc"><Terminal /></span>
        <span className="brand-name hc">Rienda</span>
      </div>

      <nav className="nav">
        <button className="ri nav-new" aria-label="New chat" {...tip(icons ? "New chat" : undefined)} onClick={() => onOpen(null)}><Plus /><span className="nav-l hc">New chat</span></button>
        <button className="ri" aria-label="New project" {...tip(icons ? "New project" : "New project: a folder in " + s.roots.local)} onClick={() => setNewProj(true)}><Folder /><span className="nav-l hc">New project</span></button>
        {icons && <>
          <button className="ri" aria-label="Search chats" {...tip("Search chats (/)")} onClick={openSearch}><Search /></button>
        </>}
        <div className="sfind nav-search hc">
          <Search className="ic-s" />
          <input ref={search} type="search" placeholder="Search" aria-keyshortcuts="/" title="Search (/)" aria-label="Search chats" autoComplete="off" value={q}
            onChange={e => setQ(e.target.value)} onKeyDown={e => {
              const first = () => document.querySelector<HTMLElement>(".side-mid .chat-pick");  // ArrowDown goes into the results, Enter opens the first
              if (e.key === "Escape") setQ("");
              else if (e.key === "ArrowDown") { e.preventDefault(); first()?.focus(); }
              else if (e.key === "Enter") first()?.click();
            }} />
          {q ? <IconButton label="Clear search" onClick={() => setQ("")}><X className="ic-s" /></IconButton> : <kbd aria-hidden="true"><span>/</span><span>Ctrl K</span></kbd>}
        </div>
      </nav>

      {icons && <span className={"side-dot " + (s.health === "ready" ? "is-running" : state === "loading" ? "is-loading" : "")} title={"model " + s.health}><span className="dot" /></span>}

      <div className="side-mid">
      {groups.map(({ key, cs }) => {
        const k = key ?? "", name = key ? base(key) : "No project", info = key ? s.projects.find(p => p.path === key) : undefined;
        const tag = tagOf(info);
        const fixed = !!q;  // open for good while searching (no toggle, no chevron); otherwise every group folds, the open chat's too
        const open = fixed || !folded.includes(k);
        const pinned = cs.filter(c => c.pinned), others = cs.filter(c => !c.pinned);  // pinned rows lead their group
        return <div key={k} className={"sec hc pg" + (open ? " is-open" : "")}>
          <div className="pg-h">
            <button className="ri pg-t"aria-expanded={open} title={[key ?? "Chats without a project", tag].filter(Boolean).join(" · ")} onClick={fixed ? undefined : () => toggleFold(k)}>
              <Folder /><span className="pg-n">{name}</span>
              <span className="pg-c">{cs.length}</span>
            </button>
            {info && <IconButton label={`Project page: ${name}`} className="pg-new" onClick={() => onProject(name)}><Sliders className="ic-s" /></IconButton>}
            <IconButton label={key ? `New chat in ${name}` : "New chat without a project"} className="pg-new" onClick={() => onNewIn(key)}><Plus className="ic-s" /></IconButton>
            {!fixed && <Chevron className="chev" />}{/* after the +, outside the button; the row's ::after makes the whole row the toggle */}
          </div>
          <div className="acc"><div className="acc-in" inert={!open}><div className="list pg-list">{[...pinned, ...others].map(rowOf)}</div></div></div>
        </div>;
      })}
      {!shown.length && <p className="empty">{q ? <>No chat mentions <b>{q}</b>. Titles and messages were both searched.</> : "No chats yet"}</p>}

      {empty.length > 0 && <Section title={`Other projects (${empty.length})`} {...sec("other")}>
        <div className="list">{empty.map(p => {
          const tag = tagOf(s.projects.find(x => x.path === p));
          return <button key={p} className="ri" title={[p, tag].filter(Boolean).join(" · ")} aria-label={`New chat in ${base(p)}`} onClick={() => onNewIn(p)}><span className="mono">{base(p)}</span></button>;
        })}</div>
      </Section>}

      {archived.length > 0 && <Section title={`Archived (${archived.length})`} {...sec("arch", !!q)}>
        <div className="list">{archived.map(rowOf)}</div>
      </Section>}

      </div>

      {newProj && <NewProject root={s.roots.local} onClose={() => setNewProj(false)} onDone={p => { setNewProj(false); onNewIn(p); }} />}
      {menuChat && menu && <ChatMenu key={menu.id} c={menuChat} x={menu.x} y={menu.y} canDelete={!!menuChat.count && menuChat.id !== liveChat}
        canMove={menuChat.id !== liveChat} project={projectOf(menuChat.id)} projects={projs}
        onClose={() => setMenu(null)} onMeta={b => patch({ id: menuChat.id, ...b })} onRename={() => setRenaming(menuChat.id)}
        onFork={() => fork(menuChat.id)} onDelete={() => onDelete(menuChat.id)} />}

      <div className="side-foot">
        <button className="ri" aria-current={runsOpen ? "page" : undefined} aria-label="Runs" {...tip(icons ? "Runs" : undefined)} onClick={onRuns}><ListCheck /><span className="nav-l hc">Runs</span></button>
        <button className="ri" aria-current={settingsOpen ? "page" : undefined} aria-label="Settings" {...tip(icons ? "Settings" : undefined)} onClick={onSettings}><Gear /><span className="nav-l hc">Settings</span></button>
        <ThemeBtn />
      </div>
    </aside>
  );
}
