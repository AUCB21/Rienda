import { Button, IconButton, IconSwap, RenameInput, SwapText, leave, tip, useStable, vt } from "./ui";
import { CSSProperties, memo, ReactNode, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { addProject, base, forkChat, get, post, renameChat, toast, Queued, SearchHit, Status } from "./api";
import Dialog, { Check, Chevron, Folder, Logo, Moon, More, Plus, Search, Sidebar as SidebarIcon, Gear, Sun, Trash, X } from "./Dialog";

type Chat = Status["chats"][0];

type Props = {
  s: Status; chat: string; drafts: Record<string, string>; queue: Queued[]; liveChat?: string; collapsed: boolean; phone: boolean;
  onToggle: () => void; onOpen: (id: string | null) => void; onDelete: (id: string) => void; onDeleteAll: (ids: string[], kept: number) => void;
  onSettings: () => void; settingsOpen: boolean; away: boolean; refresh: () => void;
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

// memoized: the handlers are stable and take the chat, so a poll or a stream frame renders only the rows whose own props changed
const ChatRow = memo(function ChatRow({ c, q, snippet, active, answering, renaming, menuOpen, meta, saved, depth = 0, last = true, onOpen, onMenu, onRename }: { c: Chat; q: string; snippet?: string; active: boolean; answering: boolean; renaming: boolean; menuOpen: boolean; meta: string; saved: boolean; depth?: number; last?: boolean; onOpen: (c: Chat) => void; onMenu: (id: string, x: number, y: number) => void; onRename: (c: Chat, v: string | null) => void }) {
  const hit = !!snippet;
  // when a handoff child is visibly nested under its parent, lead with the specialist model name instead of repeating the truncated parent title
  const displayTitle = depth > 0 && c.handoff_from && !q && c.title.includes(" · ") ? c.title.slice(c.title.lastIndexOf(" · ") + 3) : c.title;
  return (
    <div style={{ "--vtn": "c-" + CSS.escape(c.id), ...(depth > 0 ? { "--depth": depth } : {}) } as CSSProperties} className={"chat" + (depth > 0 ? " is-child" : "") + (depth > 0 && last ? " is-last" : "") + (answering ? " is-wait" : "") + (menuOpen ? " is-menu" : "")}
      onContextMenu={saved ? (e => {
        e.preventDefault();
        (e.currentTarget.querySelector(".chat-pick") as HTMLElement | null)?.focus({ preventScroll: true });  // the menu returns focus here
        onMenu(c.id, e.clientX, e.clientY);
      }) : undefined}>
      {renaming ? <RenameInput title={c.title} onDone={v => onRename(c, v)} /> : <button className={"ri chat-pick" + (hit ? " is-hit" : "")} title={c.title} aria-current={active || undefined} onClick={() => onOpen(c)}>
        {(answering || c.unread) && <i className={"row-dot" + (answering ? " is-live" : "")} role="img" aria-label={answering ? "running" : "unread"} />}
        <span className="chat-title"><Hit text={displayTitle} q={q} /></span>
        <span className={"chat-meta muted" + (answering ? " shine" : "") + (hit ? " is-hit" : "")}>{snippet ? snippet.split(/\[(.*?)\]/).map((p, i) => i % 2 ? <mark key={i}>{p}</mark> : p) : meta}</span>
      </button>}
      {saved && !renaming && <button className="iconbtn chat-more" aria-label={"Actions for " + c.title} {...tip("Chat actions")} aria-haspopup="menu" aria-expanded={menuOpen}
        onClick={e => { const r = e.currentTarget.getBoundingClientRect(); onMenu(c.id, r.right, r.bottom); }}><More className="ic-s" /></button>}
    </div>
  );
});

type MenuProps = { c: Chat; x: number; y: number; canDelete: boolean; canMove: boolean; running: boolean; project: string | null; projects: string[]; onClose: () => void;
  onMeta: (body: Record<string, unknown>) => void; onRename: () => void; onFork: () => void; onDelete: () => void };

// the chat's context menu (right-click or the "..." button); letters are shortcuts, arrows move between items
function ChatMenu({ c, x, y, canDelete, canMove, running, project, projects, onClose, onMeta, onRename, onFork, onDelete }: MenuProps) {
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
  const pop = { ref, role: "menu", className: "menu", popover: "auto" as const, style: { left: pos.x, top: pos.y }, onBlur: leave,  // closed natively (outside click, Escape): the chat menu goes; skipped if it was unmounted meanwhile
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
        onClick={() => armed ? act(onDelete)() : setArmed(true)}><SwapText text={armed ? (running ? "Click again to stop and delete" : "Click again to delete") : "Delete"} /><kbd>D</kbd></button>}
    </div>
  );
}

const EMPTY_SET: ReadonlySet<string> = new Set();
const EMPTY_HITS: ReadonlyMap<string, SearchHit> = new Map();
const EMPTY_COUNTS: ReadonlyMap<string, number> = new Map();

// order chats in a project group as a flat tree: forked/handoff children sit directly under their parent (capped at depth 3)
function flattenTree(cs: Chat[], running: ReadonlySet<string>): { c: Chat; depth: number; last: boolean }[] {
  const byId = new Set(cs.map(c => c.id));
  const kids = new Map<string, Chat[]>();
  const roots: Chat[] = [];
  for (const c of cs) {
    const p = c.handoff_from ?? c.forked_from;
    if (p && p !== c.id && byId.has(p)) {
      let arr = kids.get(p);
      if (!arr) { arr = []; kids.set(p, arr); }
      arr.push(c);
    } else roots.push(c);
  }
  const sort = (arr: Chat[]) => {
    let hasPinned = false;
    for (const x of arr) if (x.pinned) { hasPinned = true; break; }
    const byRun = [...arr].sort((a, b) => +running.has(b.id) - +running.has(a.id));
    return hasPinned ? [...byRun.filter(c => running.has(c.id)), ...byRun.filter(c => c.pinned && !running.has(c.id)), ...byRun.filter(c => !c.pinned && !running.has(c.id))] : byRun;
  };
  const out: { c: Chat; depth: number; last: boolean }[] = [];
  const seen = new Set<string>();
  const walk = (list: Chat[], depth: number) => {
    const ordered = sort(list);
    ordered.forEach((c, i) => {
      if (seen.has(c.id)) return;
      seen.add(c.id);
      out.push({ c, depth, last: i === ordered.length - 1 });
      const ch = kids.get(c.id);
      if (ch) walk(ch, Math.min(depth + 1, 3));
    });
  };
  walk(roots, 0);
  for (const c of cs) if (!seen.has(c.id)) out.push({ c, depth: 0, last: true });
  return out;
}

// Only compare drafts of OTHER chats (the current chat's keystrokes never show "draft" on its own row).
const sameOtherDrafts = (a: Record<string, string>, b: Record<string, string>, chat: string) => {
  if (a === b) return true;
  for (const k in a) if (k !== chat && Boolean(a[k]?.trim()) !== Boolean(b[k]?.trim())) return false;
  for (const k in b) if (k !== chat && !(k in a) && Boolean(b[k]?.trim())) return false;
  return true;
};

const runIds = (p: Props) => p.s.active.map(a => a.chat).join();  // s.active is a new array every poll: compare its ids
const sameSidebarProps = (a: Props, b: Props) =>
  a.s.chats === b.s.chats && a.s.projects === b.s.projects && a.s.health === b.s.health &&
  a.chat === b.chat && a.liveChat === b.liveChat && a.queue === b.queue &&
  a.collapsed === b.collapsed && a.phone === b.phone && a.settingsOpen === b.settingsOpen && a.away === b.away &&
  a.projectOf === b.projectOf && a.onToggle === b.onToggle && a.onOpen === b.onOpen && a.onDelete === b.onDelete && a.onDeleteAll === b.onDeleteAll && runIds(a) === runIds(b) &&
  a.onSettings === b.onSettings && a.refresh === b.refresh && a.onNewIn === b.onNewIn &&
  sameOtherDrafts(a.drafts, b.drafts, a.chat);

export default memo(function Sidebar({ s, chat, drafts, queue, liveChat, collapsed, phone, onToggle, onOpen, onDelete, onDeleteAll, onSettings, settingsOpen, away, refresh, projectOf, onNewIn }: Props) {
  const [q, setQ] = useState("");
  const [folded, setFolded] = useState<string[]>(() => JSON.parse(localStorage.getItem("folded") ?? "[]"));  // project paths ("" = No project) collapsed by the user
  const [secs, setSecs] = useState<Record<string, boolean>>({});  // open Section flags; kept here so a section that comes and goes (archived) keeps its state
  const sec = (k: string, force = false) => ({ open: force || !!secs[k], onToggle: () => setSecs({ ...secs, [k]: !secs[k] }) });  // force: open regardless (searching)
  const [menu, setMenu] = useState<{ id: string; x: number; y: number } | null>(null);  // only one chat menu open at a time
  const [renaming, setRenaming] = useState<string | null>(null);
  const search = useRef<HTMLInputElement>(null);
  const [hits, setHits] = useState<SearchHit[]>([]);  // full-text matches inside the chats, not just their titles
  useEffect(() => {
    if (!q.trim()) return setHits([]);
    let dead = false;
    const t = setTimeout(() => get("/api/search", { q }).then(h => { if (!dead) setHits(h); }, (e: Error) => { if (!dead) toast("search failed: " + e.message); }), 250);
    return () => { dead = true; clearTimeout(t); };
  }, [q]);
  const savedSet = useMemo(() => new Set(s.chats.map(c => c.id)), [s.chats]);
  const projMap = useMemo(() => s.projects.length ? new Map(s.projects.map(p => [p.path, p])) : null, [s.projects]);
  const hitMap = useMemo(() => { if (!hits.length) return EMPTY_HITS; const m = new Map<string, SearchHit>(); for (const h of hits) if (!m.has(h.chat)) m.set(h.chat, h); return m; }, [hits]);
  const qCount = useMemo(() => { if (!queue.length) return EMPTY_COUNTS; const m = new Map<string, number>(); for (const x of queue) m.set(x.chat, (m.get(x.chat) ?? 0) + 1); return m; }, [queue]);
  const foldedSet = useMemo(() => folded.length ? new Set(folded) : EMPTY_SET, [folded]);
  const running = useMemo(() => new Set([...s.active.map(a => a.chat), ...(liveChat ? [liveChat] : [])]), [s.active, liveChat]);  // running chats: kept on delete-all, first in their project, a pulsing LED
  // unsaved chats (no answer yet) aren't on the server's list: show the open one and every running one (also a run started elsewhere: another window, a script), so a run stays reachable
  const rows: Chat[] = useMemo(() => {
    const unsaved: Chat[] = [];
    if (chat && !savedSet.has(chat)) unsaved.push({ id: chat, title: "New chat", count: 0 });
    for (const id of running) if (id !== chat && !savedSet.has(id)) unsaved.push({ id, title: s.active.find(a => a.chat === id)?.task.slice(0, 80) || "New chat", count: 0 });
    return unsaved.length ? [...unsaved, ...s.chats] : s.chats;
  }, [chat, running, savedSet, s.chats, s.active]);
  const ql = q.toLowerCase();
  const { groups, archived, shownCount, projs } = useMemo(() => {
    const projSet = new Set(s.projects.map(p => p.path));
    const groupOrder: (string | null)[] = [];
    const byGroup = new Map<string | null, Chat[]>();
    let hasNull = false;
    const arch: Chat[] = [];
    let count = 0;
    for (let i = 0; i < rows.length; i++) {
      const c = rows[i];
      const p = projectOf(c.id) || null;
      if (p) projSet.add(p);
      if (!c.archived) {
        if (p === null) hasNull = true;
        else if (!byGroup.has(p)) { byGroup.set(p, []); groupOrder.push(p); }
      }
      if (ql && !c.title.toLowerCase().includes(ql) && !hitMap.has(c.id)) continue;
      count++;
      if (c.archived) arch.push(c);
      else {
        let bucket = byGroup.get(p);
        if (!bucket) { bucket = []; byGroup.set(p, bucket); }
        bucket.push(c);
      }
    }
    if (hasNull) groupOrder.push(null);
    const gs: { key: string | null; cs: Chat[] }[] = [];
    for (let i = 0; i < groupOrder.length; i++) {
      const k = groupOrder[i], cs = (byGroup.get(k) ?? []).sort((a, b) => +running.has(b.id) - +running.has(a.id));  // running first; sort is stable, so the rest keep their order
      if (!ql || cs.length) gs.push({ key: k, cs });
    }
    return { groups: gs, archived: arch, shownCount: count, projs: [...projSet] };
  }, [rows, s.projects, projectOf, ql, hitMap, running]);
  const [delAll, setDelAll] = useState<{ key: string | null } | null>(null);  // the "Delete all chats" confirm: the group it was opened from
  const delGroup = delAll && groups.find(g => g.key === delAll.key);
  const delIds = delGroup ? delGroup.cs.filter(c => savedSet.has(c.id)).map(c => c.id) : [];
  const kept = delIds.filter(id => running.has(id)).length;
  const menuChat = menu && s.chats.find(c => c.id === menu.id);
  const patch = (body: Record<string, unknown>) => post("/api/chat/meta", body).then(() => refresh());
  const open = (c: Chat) => { if (c.unread) patch({ id: c.id, unread: false }); onOpen(c.id); };
  const rename = (c: Chat, v: string | null) => { setRenaming(null); renameChat(c.id, c.title, v, refresh); };
  const openMenu = useStable((id: string, x: number, y: number) => setMenu(m => m?.id === id && m.x === x && m.y === y ? null : { id, x, y }));
  const onOpenRow = useStable(open), onRenameRow = useStable(rename), closeMenu = useStable(() => setMenu(null));  // closeMenu: a fixed onClose, so the menu's listeners are added once, not on every poll
  const toggleFold = (k: string) => {
    const f = foldedSet.has(k) ? folded.filter(x => x !== k) : [...folded, k];
    localStorage.setItem("folded", JSON.stringify(f));
    setFolded(f);
  };
  const rowOf = (c: Chat, depth = 0, last = true) => {
    const nq = qCount.get(c.id) ?? 0, answering = running.has(c.id);
    const draft = c.id !== chat && drafts[c.id]?.trim();
    const meta = [c.pinned && "pinned", answering && "answering", nq > 0 && `${nq} queued`, draft && "draft"].filter(Boolean).join(" · ");
    const h = q ? hitMap.get(c.id) : undefined;  // a content match shows where it matched; the search marks it with [ ]
    const saved = savedSet.has(c.id);  // the unsaved "New chat" row has no menu
    return <ChatRow key={c.id} c={c} q={q} snippet={h ? h.snippet : undefined} active={!away && c.id === chat} answering={answering} renaming={renaming === c.id} menuOpen={menu?.id === c.id}
      meta={meta} saved={saved} depth={depth} last={last} onOpen={onOpenRow} onMenu={openMenu} onRename={onRenameRow} />;
  };
  const state = s.health.split(" ")[0];
  const icons = collapsed && !phone;  // the 64-wide icon column; on the phone a collapsed sidebar is a closed drawer, never icons
  const flag = !icons ? "" : liveChat && liveChat !== chat ? " is-live" : s.chats.some(c => c.unread) ? " is-unread" : "";  // collapsed: a dot on the toggle says there is something to see (a run in another chat, unread chats)
  const openSearch = () => { onToggle(); setTimeout(() => search.current?.focus()); };

  return (
    <aside className={"side" + (icons ? " collapsed" : collapsed ? " is-closed" : "")} aria-label="Sidebar" tabIndex={-1} inert={phone && collapsed}>
      <div className="brand">
        <IconButton label={collapsed ? "Expand sidebar" : phone ? "Close sidebar" : "Collapse sidebar"} className={"side-tog" + flag} aria-expanded={!collapsed} onClick={onToggle}>{phone && !collapsed ? <X /> : <SidebarIcon />}</IconButton>
        <Logo className="mark hc" />
        <span className="brand-name hc">Rienda</span>
      </div>

      <nav className="nav">
        <button className="ri nav-new" aria-label="New chat" {...tip(icons ? "New chat" : undefined)} onClick={() => onOpen(null)}><Plus /><span className="nav-l hc">New chat</span></button>
        <button className="ri" aria-label="Add project" {...tip(icons ? "Add project" : undefined)} onClick={() => addProject(refresh).then(p => p && onNewIn(p))}><Folder /><span className="nav-l hc">Add project</span></button>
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
        const k = key ?? "", name = key ? base(key) : "No project", info = key ? projMap?.get(key) : undefined;
        const tag = tagOf(info);
        const fixed = !!q;  // open for good while searching (no toggle, no chevron); otherwise every group folds, the open chat's too
        const open = fixed || !foldedSet.has(k);
        const tree = flattenTree(cs, running);
        const live = open ? [] : tree.filter(n => running.has(n.c.id));  // a folded group still shows its running chats under its name
        return <div key={k} className={"sec hc pg" + (open ? " is-open" : "")}>
          <div className="pg-h">
            <button className="ri pg-t" aria-expanded={open} title={[key ?? "Chats without a project", tag].filter(Boolean).join(" · ")} onClick={fixed ? undefined : () => toggleFold(k)}>
              <span className="pg-n">{name}</span>{cs.some(c => running.has(c.id)) && <i className="row-dot is-live" role="img" aria-label="a chat is running" />}{!fixed && <Chevron className="chev" />}
            </button>
            <IconButton label={key ? `New chat in ${name}` : "New chat without a project"} className="pg-new" onClick={() => onNewIn(key)}><Plus className="ic-s" /></IconButton>
            {!q && cs.some(c => savedSet.has(c.id)) && <IconButton label={key ? `Delete all chats in ${name}` : "Delete all chats without a project"} className="pg-del" tone="danger" onClick={() => setDelAll({ key })}><Trash className="ic-s" /></IconButton>}
          </div>
          {live.length > 0 && <div className="list pg-list">{live.map(n => rowOf(n.c))}</div>}
          <div className="acc"><div className="acc-in" inert={!open}><div className="list pg-list">{(live.length ? tree.filter(n => !running.has(n.c.id)) : tree).map(n => rowOf(n.c, n.depth, n.last))}</div></div></div>
        </div>;
      })}
      {!shownCount && <p className="empty">{q ? <>No chat mentions <b>{q}</b>. Titles and messages were both searched.</> : "No chats yet"}</p>}

      {archived.length > 0 && <Section title={`Archived (${archived.length})`} {...sec("arch", !!q)}>
        <div className="list">{archived.map(c => rowOf(c))}</div>
      </Section>}

      </div>

      {delGroup && <Dialog label={`Delete ${delIds.length} chat${delIds.length > 1 ? "s" : ""}?`} head className="small" onClose={() => setDelAll(null)}
        foot={close => <><Button type="button" data-focus onClick={close}>Cancel</Button>
          <Button variant="danger" disabled={!(delIds.length - kept)} onClick={() => { onDeleteAll(delIds.filter(id => !running.has(id)), kept); close(); }}>Delete {delIds.length - kept}</Button></>}>
        <p>This can't be undone.</p>
        {kept > 0 && <p>{kept} running chat{kept > 1 ? "s" : ""} will be kept.</p>}
      </Dialog>}

      {menuChat && menu && <ChatMenu key={menu.id} c={menuChat} x={menu.x} y={menu.y} canDelete={!!menuChat.count}
        canMove={menuChat.id !== liveChat} running={menuChat.id === liveChat} project={projectOf(menuChat.id)} projects={projs}
        onClose={closeMenu} onMeta={b => patch({ id: menuChat.id, ...b })} onRename={() => setRenaming(menuChat.id)}
        onFork={() => forkChat(menuChat.id, refresh, onOpen)} onDelete={() => onDelete(menuChat.id)} />}

      <div className="side-foot">
        <button className="ri" aria-current={settingsOpen ? "page" : undefined} aria-label="Settings" {...tip(icons ? "Settings" : undefined)} onClick={onSettings}><Gear /><span className="nav-l hc">Settings</span></button>
        <ThemeBtn />
      </div>
    </aside>
  );
}, sameSidebarProps);
