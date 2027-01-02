import { CSSProperties, PointerEvent as RPointerEvent, KeyboardEvent as RKeyboardEvent, TouchEvent as RTouchEvent, lazy, Suspense, useCallback, useEffect, useLayoutEffect, useMemo, useReducer, useRef, useState, useSyncExternalStore } from "react";
import { flushSync } from "react-dom";
import { get, httpError, FileItem, post, toast, Item, Live, ModelList, Pair, Queued, RouteDecision, Status } from "./api";
import { createRunSession } from "./runSession";
import Sidebar from "./Sidebar";
import Chat from "./Chat";
import RightPanel from "./RightPanel";
import { chatHash, chatRoute, closePage, onPage, openSettings, projectRoute, settingsRoute, useHash } from "./route";
import type { PaneTab } from "./FilePane";
import { Tip, useStable, vt } from "./ui";

const Settings = lazy(() => import("./settings/Settings"));
const Project = lazy(() => import("./Project"));
const Preview = lazy(() => import("./Preview"));
const Palette = lazy(() => import("./Palette"));

const REM = () => parseFloat(getComputedStyle(document.documentElement).fontSize);
const bound = (w: number, min: number, vw = 0.2) => Math.max(min, Math.min(w, innerWidth * vw / REM()));  // rem; a panel never takes more than 20% of the window (a file pane: 60%)
const saved = (k: string, min: number, vw?: number) => { const v = parseFloat(localStorage.getItem(k) ?? ""); return Number.isFinite(v) ? bound(v, min, vw) : null; };
const NONE: PaneTab[] = [];
const EMPTY_QUEUE: Queued[] = [];

const NARROW = matchMedia("(max-width:68em)"), PHONE = matchMedia("(max-width:40em)");  // keep in sync with style.css
const useMq = (m: MediaQueryList) => useSyncExternalStore(useCallback((f: () => void) => (m.addEventListener("change", f), () => m.removeEventListener("change", f)), [m]), () => m.matches);  // a stable subscribe: an inline one re-subscribes on every render
const pref = (): boolean => JSON.parse(localStorage.getItem("sidebar") ?? "false");  // the wide-screen sidebar choice

// the new status with every part that has the same content swapped for the old object, so memoized children (chat rows, the rail) see an equal prop and skip
const share = (o: any, n: any): any => {
  if (o === n || !o || !n || typeof o !== "object" || typeof n !== "object") return n;
  const arr = Array.isArray(n);
  if (Array.isArray(o) !== arr) return n;
  if (arr) {
    let same = o.length === n.length;
    const out = new Array(n.length);
    for (let i = 0; i < n.length; i++) {
      const v = share(o[i], n[i]);
      out[i] = v;
      if (same && v !== o[i]) same = false;
    }
    return same ? o : out;
  }
  const ks = Object.keys(n), out: any = {};
  let same = ks.length === Object.keys(o).length;
  for (let i = 0; i < ks.length; i++) {
    const k = ks[i], v = share(o[k], n[k]);
    out[k] = v;
    if (same && v !== o[k]) same = false;
  }
  return same ? o : out;
};

const base = document.title;
const notify = (pre: string, body: string) => {  // only for a tab nobody is looking at; the title prefix works without permission
  if (!document.hidden) return;
  document.title = pre + base;
  if (Notification.permission === "granted") new Notification(base, { body });
};

export default function App() {
  const [s, setS] = useState<Status>();
  const [chat, setChat] = useState("");
  const [pairs, setPairs] = useState<Pair[]>([]);
  const [failed, setFailed] = useState<Live | null>(null);  // the open chat's last question, when its run failed or was stopped: it saves no turn
  const [drafts, setDrafts] = useState<Record<string, string>>(() => JSON.parse(sessionStorage.getItem("drafts") ?? "{}"));  // unsent text per chat, the open chat's included; kept over a reload
  const [think, setThink] = useState(false);
  const [autos, setAutos] = useState<Record<string, boolean>>({});  // per-chat Auto mode (approves commands & writes in that chat even after web content)
  const [palette, setPalette] = useState(false);  // Ctrl+K
  const [busy, setBusy] = useState<{ chat: string; text: string; cmd?: string } | null>(null);  // /compact or router switch/handoff in progress
  const [handoff, setHandoff] = useState<{ chat: string; task: string; decision: RouteDecision } | null>(null);  // pending mid-chat handoff suggestion
  const hash = useHash(), route = settingsRoute(hash), proj = projectRoute(hash), away = onPage(hash);  // #settings/<page> or #project/<name>: the page replaces the chat column
  const [tick, setTick] = useState(0);  // bumped when Settings saves: the model list and the LAN host are read again
  const [ml, setMl] = useState<ModelList>();  // the active mode's models outside Local (/api/models is a network call in LAN, so not on the 2 s poll)
  const [preview, setPreview] = useState<{ name: string; url: string } | null>(null);
  const [collapsed, setCollapsed] = useState<boolean>(() => NARROW.matches || pref());
  const [rail, setRail] = useState(false);  // activity drawer (narrow windows)
  const [railOff, setRailOff] = useState(() => localStorage.getItem("rail") === "off");  // the wide-screen rail choice, remembered
  const [panes, setPanes] = useState<Record<string, { project: string | null; tabs: PaneTab[]; tab: string }>>({});  // files open in the right column and the one shown ("" = the activity cards), per chat
  const narrow = useMq(NARROW), phone = useMq(PHONE);
  // keep mobile app height synced with visualViewport so the composer rides smoothly with the iOS virtual keyboard in one unified motion
  useEffect(() => {
    const vv = window.visualViewport;
    if (!phone || !vv) return;
    const sync = () => {
      document.documentElement.style.setProperty("--vvh", vv.height + "px");
      if (vv.offsetTop) window.scrollTo(0, 0);
    };
    sync();
    vv.addEventListener("resize", sync);
    vv.addEventListener("scroll", sync);
    return () => {
      vv.removeEventListener("resize", sync);
      vv.removeEventListener("scroll", sync);
      document.documentElement.style.removeProperty("--vvh");
    };
  }, [phone]);
  const railHidden = !narrow && railOff;
  const [sideW, setSideW] = useState<number | null>(() => saved("sideW", 14));  // rem; null = the CSS default
  const [railW, setRailW] = useState<number | null>(() => saved("railW", 16));
  const [paneW, setPaneW] = useState<number | null>(() => saved("paneW", 20, 0.6));
  const app = useRef<HTMLDivElement>(null), glow = useRef<HTMLDivElement>(null), glowRaf = useRef(0), pt = useRef({ x: 0, y: 0 });
  const drag = useRef<{ x: number; w: number; rem: number; last: number | null } | null>(null);
  const sideResRef = useRef<HTMLButtonElement>(null), rightResRef = useRef<HTMLButtonElement>(null);
  const [projRev, bump] = useReducer(x => x + 1, 0), pend = useRef(new Map<string, string>());  // pend: the project of an unsaved chat until its first answer (the server stores it then)
  // latest values for the async run loop, which outlives the render that started it
  // a chat's project: the server's once the chat is saved, else the pending one set before its first answer, else its live run's (started on another device)
  const chats = s?.chats, active = s?.active;
  const projectOf = useCallback((id: string) => chats?.find(c => c.id === id)?.project ?? pend.current.get(id) ?? active?.find(a => a.chat === id)?.project ?? null, [chats, active, projRev]);
  const [files, setFiles] = useState<FileItem[]>([]), [wrote, setWrote] = useState(0);  // the chat's workspace: its project folder, or out/; wrote: bumped by each write a run reports, so the list refetches mid-run
  const project = projectOf(chat);
  const chatPane = panes[chat]?.project === project ? panes[chat] : undefined;
  const ptabs = chatPane?.tabs ?? NONE, ptab = chatPane?.tab ?? "";
  const paneOn = !railHidden && !narrow && ptabs.some(t => t.url === ptab);  // a file is showing: the column is the wide pane
  const L = useRef({ chat, think, autos, projectOf, busy });  // latest values for the run session, which outlives the render that started a run
  L.current = { chat, think, autos, projectOf, busy };
  const [session] = useState(() => createRunSession({
    fetch: (...a) => fetch(...a), post, notify, now: Date.now,
    frame: f => { const h = requestAnimationFrame(f); return () => cancelAnimationFrame(h); },
    chat: () => L.current.chat, think: () => L.current.think, auto: () => !!L.current.autos[L.current.chat], projectOf: id => L.current.projectOf(id),
    onDone: (c, p) => { if (c === L.current.chat) flushSync(() => { setPairs(ps => [...ps, p]); setFailed(null); }); },  // flushSync: the pair commits before the session's live: null (sync priority)
    onWrote: () => onWrote(), refresh: () => refresh(), clear: id => clearChat(id),
    locked: id => L.current.busy?.chat === id,
    restore: (id, text) => setDrafts(d => ({ ...d, [id]: d[id]?.trim() ? text + "\n" + d[id] : text })),
  }));
  const { live, running, queue, slot } = useSyncExternalStore(session.subscribe, session.get);
  const setQueue = session.setQueue;
  useState(() => setQueue(JSON.parse(sessionStorage.getItem("queue") ?? "[]")));  // before the first save below
  useEffect(() => sessionStorage.setItem("queue", JSON.stringify(queue)), [queue]);
  useEffect(() => sessionStorage.setItem("drafts", JSON.stringify(drafts)), [drafts]);
  useEffect(() => {
    let live = true;  // a slower reply for the chat switched away from must not overwrite this one's list
    get("/api/files", { project: project ?? "" }).then(f => live && setFiles(f), (e: Error) => live && toast("files failed: " + e.message));
    return () => { live = false; };
  }, [chat, project, running, wrote, away]);  // away: a page (Restore on the project page) can have changed the files

  const order = useRef<string[]>([]), raw = useRef(""), lastS = useRef<Status | undefined>(undefined);  // raw: the last status response text; an unchanged poll skips JSON.parse, JSON.stringify and setState
  const follow = (r: Status) => { session.attach(r.active); if (r.health === "ready") session.kick(); };  // a run survived a reload (or started in another window): re-attach; then the messages still waiting
  const refresh = useStable(async () => {
    const res = await fetch("/api/status");
    if (!res.ok) throw await httpError(res);
    const text = await res.text();
    if (text === raw.current && lastS.current) {
      follow(lastS.current);
      return lastS.current;
    }
    const r = JSON.parse(text) as Status;
    const ids = r.chats.map(c => c.id), was = order.current;
    order.current = ids;
    raw.current = text;
    const n = share(lastS.current, r) as Status;
    lastS.current = n;
    ids.length === was.length && ids.some((id, i) => id !== was[i]) ? vt(() => setS(n), "vt-order") : setS(n);  // a reordered chat list glides (view transition, one name per row)
    follow(r);
    return n;
  });
  // project: the pending one for a new chat (none by default); the server may hand back the id of a running unsaved chat, which keeps its own
  async function openChat(id: string | null, project: string | null = null) {
    disarm();
    setHandoff(null);
    const r = await post("/api/chat", { id });
    if (id === null && !session.streaming(r.chat)) project ? pend.current.set(r.chat, project) : pend.current.delete(r.chat);
    const left = session.get().live;
    if (left && !session.get().running && left.chat === r.chat && !r.pairs.length) setDrafts(d => d[r.chat]?.trim() ? d : { ...d, [r.chat]: left.task });  // a new chat reuses the id of one never answered: its question goes back to the composer
    setChat(r.chat); setPairs(r.pairs);  // a chat switch is instant: no transition
    setFailed(r.failed && { chat: r.chat, task: r.failed.question, items: [{ type: r.failed.outcome, text: r.failed.detail, kind: r.failed.kind ?? "" }] });
    session.drop();
    refresh();
    return r.chat as string;
  }
  useEffect(() => {
    const want = chatRoute(location.hash)?.id;  // a reload on #chat/<id> reopens that chat when it is saved
    refresh().then(r => { const id = r.chats.some(c => c.id === want) ? want! : r.chats.some(c => c.id === r.chat) ? r.chat : null; return openChat(id); });
    let flying = false;  // skip a tick while the previous poll is still in flight
    const down = "can't reach the agent server: check that it is running";  // a failed poll says so (cleared by the next good one) instead of leaving stale state looking live
    const poll = () => { if (!flying && !document.hidden) { flying = true; refresh().then(() => session.unnote(down), () => session.note(down)).finally(() => flying = false); } };
    const t = setInterval(poll, 2000);
    const onVis = () => { if (!document.hidden) poll(); };
    document.addEventListener("visibilitychange", onVis);
    return () => { clearInterval(t); document.removeEventListener("visibilitychange", onVis); };
  }, []);

  // the open chat is the hash: a switch pushes an entry (an empty hash, the first load or a Settings exit is replaced); Back and Forward between chats reopen them
  useEffect(() => {
    if (!chat || away) return;
    if (chatRoute(hash)?.id !== chat) { history[hash ? "pushState" : "replaceState"](null, "", chatHash(chat)); dispatchEvent(new HashChangeEvent("hashchange")); }
  }, [chat, away]);
  useEffect(() => {
    const f = () => { const at = chatRoute(location.hash); if (at && at.id !== L.current.chat) openChat(at.id).catch(() => history.replaceState(null, "", chatHash(L.current.chat))); };  // an unknown id typed in the URL: back to the open chat
    addEventListener("popstate", f);
    return () => removeEventListener("popstate", f);
  }, []);

  // outside Local: the mode's models (reloaded when the mode, the selected model or the server's health changes, and after Settings saves)
  const mode = s?.mode;
  useEffect(() => {
    if (!mode || mode === "local") return setMl(undefined);
    let live = true;
    get("/api/models").then((r: ModelList) => live && setMl(r.error ? { mode, model: null, models: [], error: r.error } : r), (e: Error) => live && setMl({ mode, model: null, models: [], error: e.message }));  // a refusal (URL not set, unreachable) is {"error"}
    return () => { live = false; };
  }, [mode, s?.model, s?.health, tick]);
  const onSaved = () => { refresh(); setTick(t => t + 1); };

  const setProject = (id: string, path: string | null) => {  // saved chats store it on the server; an unsaved one keeps it locally until its first answer
    if (s?.chats.some(c => c.id === id)) return post("/api/chat/meta", { id, project: path ?? "" }).then(refresh);
    path ? pend.current.set(id, path) : pend.current.delete(id);
    bump();
  };
  const newChatIn = (path: string | null) => openChat(null, path);  // the new chat's project is pending until its first answer

  useEffect(() => {
    const f = () => { if (!document.hidden) document.title = base; };
    document.addEventListener("visibilitychange", f);
    return () => document.removeEventListener("visibilitychange", f);
  }, []);
  useEffect(() => {  // md.tsx's openLink reports a refused open here
    const f = (e: Event) => session.note((e as CustomEvent<string>).detail);
    addEventListener("msg", f);
    return () => removeEventListener("msg", f);
  }, []);

  // resizer for one panel: drag (pointer capture; the width is only written to the DOM until release), arrow keys, double-click resets
  const commitW = (key: "side" | "rail" | "pane", w: number | null) => {
    key === "side" ? setSideW(w) : key === "rail" ? setRailW(w) : setPaneW(w);
    w == null ? (localStorage.removeItem(key + "W"), app.current!.style.removeProperty("--" + key)) : localStorage.setItem(key + "W", String(w));
  };
  // sync separator ARIA/readout only on layout changes, resize, or active drag (never in an inline ref callback on every render, which forced synchronous reflows at 60 fps)
  const syncResizer = (b: HTMLElement | null, key: "side" | "rail" | "pane", min: number, vw: number) => {
    if (!b || !app.current) return;
    const panel = app.current.querySelector<HTMLElement>("." + key);
    if (!panel) return;
    const w = Math.round(panel.getBoundingClientRect().width), rem = REM();
    b.setAttribute("aria-valuenow", String(w));
    b.setAttribute("aria-valuemin", String(Math.round(min * rem)));
    b.setAttribute("aria-valuemax", String(Math.round(innerWidth * vw)));
    b.dataset.w = w + "px";
  };
  useLayoutEffect(() => {
    if (!s) return;
    const run = () => {
      if (!collapsed) syncResizer(sideResRef.current, "side", 14, 0.2);
      if (!railHidden && !away) paneOn ? syncResizer(rightResRef.current, "pane", 20, 0.6) : syncResizer(rightResRef.current, "rail", 16, 0.2);
    };
    run();
    addEventListener("resize", run);
    return () => removeEventListener("resize", run);
  }, [!!s, collapsed, railHidden, paneOn, away, sideW, railW, paneW]);
  const resizer = (key: "side" | "rail" | "pane", min: number, dir: 1 | -1, vw = 0.2) => {
    const el = () => app.current!.querySelector<HTMLElement>("." + key)!;
    const onPointerUp = () => {
      const d = drag.current;
      if (!d) return;
      drag.current = null;
      app.current!.classList.remove("is-resizing");
      app.current!.querySelector(".is-drag")?.classList.remove("is-drag");
      if (d.last != null) commitW(key, d.last);
    };
    return {
      role: "separator", "aria-orientation": "vertical" as const,
      ref: key === "side" ? sideResRef : rightResRef,
      onPointerDown: (e: RPointerEvent<HTMLButtonElement>) => {
        if (e.button) return;
        e.preventDefault(); e.currentTarget.setPointerCapture(e.pointerId);
        drag.current = { x: e.clientX, w: el().getBoundingClientRect().width, rem: REM(), last: null };
        app.current!.classList.add("is-resizing"); e.currentTarget.classList.add("is-drag");  // light only the handle being dragged
      },
      onPointerMove: (e: RPointerEvent<HTMLButtonElement>) => {
        const d = drag.current;
        if (!d) return;
        d.last = bound((d.w + dir * (e.clientX - d.x)) / d.rem, min, vw);
        app.current!.style.setProperty("--" + key, d.last + "rem");
        syncResizer(e.currentTarget, key, min, vw);
      },
      onPointerUp,  // pointerup, pointercancel and lostpointercapture all land here; the later calls find no drag
      onPointerCancel: onPointerUp,
      onLostPointerCapture: onPointerUp,
      onDoubleClick: () => commitW(key, null),
      onKeyDown: (e: RKeyboardEvent<HTMLButtonElement>) => {
        if (e.key === "Home") return e.preventDefault(), commitW(key, null);
        if (e.key !== "ArrowLeft" && e.key !== "ArrowRight") return;
        e.preventDefault();
        const rem = REM();
        commitW(key, bound(el().getBoundingClientRect().width / rem + dir * (e.key === "ArrowRight" ? 1 : -1), min, vw));
      },
    };
  };
  // cursor glow: one transform per frame, straight on the element, no React state
  const onMove = (e: RPointerEvent<HTMLDivElement>) => {
    pt.current = { x: e.clientX, y: e.clientY };
    if (glowRaf.current) return;
    glowRaf.current = requestAnimationFrame(() => {
      glowRaf.current = 0;
      glow.current!.style.transform = `translate(${pt.current.x}px,${pt.current.y}px)`;
      glow.current!.style.opacity = "1";
    });
  };
  const onLeave = () => { cancelAnimationFrame(glowRaf.current); glowRaf.current = 0; glow.current!.style.opacity = "0"; };

  const flip = () => phone ? setCollapsed(!collapsed) : vt(() => setCollapsed(!collapsed), "vt-side");  // collapse = view transition; the phone drawer keeps its own slide
  const toggle = () => { if (!narrow) localStorage.setItem("sidebar", String(!collapsed)); flip(); };  // narrow: not remembered
  const flipRail = () => narrow ? setRail(!rail) : vt(() => { localStorage.setItem("rail", railOff ? "on" : "off"); setRailOff(!railOff); }, "vt-side");  // narrow: the drawer; wide: collapse, remembered
  // narrow windows start collapsed without touching the stored choice; wide ones restore it
  useEffect(() => { setCollapsed(narrow || pref()); setRail(false); }, [narrow]);
  // overlay drawers (rail <= 68em, sidebar <= 40em): focus moves in, Esc closes, focus returns to the opener
  const open = (phone && !collapsed) || (narrow && rail);
  const close = () => { setRail(false); if (phone) setCollapsed(true); };
  useEffect(() => {
    if (!open) return;
    const back = document.activeElement as HTMLElement;
    document.querySelector<HTMLElement>(narrow && rail ? "#rail" : ".side")!.focus({ preventScroll: true });
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape" && !document.querySelector("dialog[open],.menu:popover-open")) close(); };
    addEventListener("keydown", esc);
    return () => { removeEventListener("keydown", esc); back.focus(); };
  }, [open]);
  const pick = <F extends (...a: any[]) => any>(f: F) => (...a: Parameters<F>) => { if (phone) setCollapsed(true); if (away) closePage((f === openChat && a[0]) || null); return f(...a); };  // a sidebar action on a chat also leaves a page: its entry becomes the picked chat's (a new chat's hash comes with its id)
  const openTurn = async (id: string, turn: number | null) => { if (id !== chat) await openChat(id); closePage(id, turn); };  // a Settings > Runs row: the chat opens first, so the hash sync finds it open and keeps the /t/<n> anchor
  const armed = useRef(0);  // typed /clear: the first Enter arms it (timer id), a second within 3 s clears; any edit disarms
  const disarm = () => { clearTimeout(armed.current); armed.current = 0; };
  const setDraft = (v: string) => { disarm(); setDrafts(d => ({ ...d, [chat]: v })); };
  const unqueue = (id: string) => setQueue(session.get().queue.filter(q => q.chat !== id));  // setQueue takes an array, not an updater; read now: a question queued during an await stays
  const forget = (id: string) => { setDrafts(({ [id]: _, ...d }) => d); setPanes(({ [id]: _, ...p }) => p); pend.current.delete(id); if (id === L.current.chat) { session.drop(); setHandoff(null); } };  // a chat that is gone or cleared: its draft, open tabs and pending project go
  const del = async (id: string) => {
    unqueue(id);  // first: the run's "stopped" arrives before this returns, and the session's ask then starts the next queued question
    await post("/api/chat/delete", { id });
    forget(id);
    return id === chat ? openChat(null) : refresh();
  };
  const delAll = async (ids: string[], kept: number) => {  // sequential, stops at the first failure; one refresh (or one reset of the open chat) at the end
    let d = 0, err = "";
    for (const id of ids) {
      unqueue(id);
      try { await post("/api/chat/delete", { id }); } catch (e) { err = (e as Error).message; break; }
      forget(id);
      d++;
    }
    if (err) toast("delete failed: " + err);
    else toast(`Deleted ${d} chat${d === 1 ? "" : "s"}` + (kept ? ` · ${kept} running, kept` : ""));
    return ids.slice(0, d).includes(chat) ? openChat(null) : refresh();
  };
  const clear = async (id = chat): Promise<void> => {  // the backend deletes the chat's turns (refused while it runs); on screen, a fresh chat takes its place, in the same project. id: a queued /clear may be for a chat no longer open
    const p = projectOf(id);
    const err = await post("/api/clear", { chat: id }).then(() => "", (e: Error) => e.message);
    if (err) return session.note("clear failed: " + err);
    unqueue(id);
    forget(id);
    id === L.current.chat ? openChat(null, p) : refresh();
  };
  const clearChat = useStable(clear);  // for the run session, which is built once
  const choose = useStable((it: Item, v: string, feedback?: string) => {
    if (v === "auto") setAutos(a => ({ ...a, [chat]: true }));
    session.choose(it, v, feedback);
  });
  const editTurn = useStable(async (turnId: number, text: string) => {
    const trimmed = text.trim();
    if (!trimmed || running || busy?.chat === chat || s?.health !== "ready") return;
    const p = projectOf(chat);
    if (p) pend.current.set(chat, p);  // editing the 1st turn empties turns() temporarily: keep the project binding
    try {
      const r = await post("/api/chat/truncate", { chat, turn: turnId });
      setPairs(r.pairs);
      setFailed(null);
      session.drop();
      refresh();
      session.ask(trimmed, chat);
    } catch (e) { toast("edit failed: " + (e as Error).message); }
  });
  // text only for small non-binary files (content-type is unreliable: .ts maps to video/mp2t); images and html render from the url
  // the one way to a file view (Files tab, Run tab, chat links, Ctrl+K): a wide window opens (or shows) a tab in the right column, which un-collapses without touching the remembered rail choice; a narrow one has no room for it and keeps the dialog
  const setPtab = useStable((tab: string) => setPanes(p => p[chat]?.project === project ? { ...p, [chat]: { ...p[chat], tab } } : p));
  const openFile = useStable(async (name: string, url: string) => {
    if (narrow) return setPreview({ name, url });
    setPanes(p => {
      const cur = p[chat]?.project === project ? p[chat].tabs : NONE;
      return { ...p, [chat]: { project, tabs: cur.some(x => x.url === url) ? cur : [...cur, { name, url }], tab: url } };
    });
    setRailOff(false);
  });
  const wroteT = useRef(0);
  const onWrote = useStable(() => { clearTimeout(wroteT.current); wroteT.current = window.setTimeout(() => setWrote(w => w + 1), 1000); });  // a run's writes and the file pane's comments: the Files tab, the tree and the open tabs read again once, 1 s after the last
  useEffect(() => { setRailOff(ptabs.length ? false : localStorage.getItem("rail") === "off"); }, [chat, project]);  // another chat or project: show its own open tabs, or restore the remembered rail state
  const closeTab = useStable((url: string) => {
    const i = ptabs.findIndex(t => t.url === url), rest = ptabs.filter(t => t.url !== url);
    const nextTab = ptab === url ? (rest[Math.max(0, i - 1)]?.url ?? "") : ptab;
    setPanes(p => {
      if (!rest.length) { const { [chat]: _, ...r } = p; return r; }
      return { ...p, [chat]: { project, tabs: rest, tab: nextTab } };
    });
    if (!rest.length) setRailOff(localStorage.getItem("rail") === "off");  // the last file closed: the rail is as the user left it
  });

  const shown = live?.chat === chat ? live : failed;
  const here = running && live?.chat === chat;  // the chat on screen is the one running: Stop, steer, Esc; other chats keep Run (queued)
  const submit = (text?: string) => {  // Run / Stop button; a text (the Verified card's Continue) is sent in place of the draft, which stays
    if (here) return session.stop(chat);  // this chat's run; its handler then gets the "stopped" event
    const task = (text ?? drafts[chat] ?? "").trim();
    const canRouteStart = s?.mode === "local" && !!s?.router?.enabled;
    if (!task || (s?.health !== "ready" && !canRouteStart && task !== "/clear")) return;  // no model: no run (Enter lands here too)
    if (busy?.chat === chat && task === "/compact") return;
    if (task === "/clear" && !armed.current) {
      const armMsg = "Press Enter again to clear this chat";
      armed.current = window.setTimeout(() => { disarm(); session.unnote(armMsg); }, 3000);  // blank only our own prompt
      return session.note(armMsg);
    }
    if (text === undefined) setDraft("");
    setHandoff(null);
    if (task === "/clear") return clear();
    if (task === "/compact") {  // manual compaction: summarize older turns (or all turns if <= 3), no run
      const k = (n: number) => n >= 1000 ? `${(n / 1000).toFixed(1)}k` : `${n}`;
      const n = pairs.length > 3 ? pairs.length - 2 : pairs.length;
      setBusy({ chat, text: n > 0 ? `Compacting ${n} turn${n === 1 ? "" : "s"}…` : "Compacting…", cmd: "/compact" }); session.note("");
      return post("/api/compact", { chat }).then(
        r => {
          setBusy(null);
          if (r.ok && L.current.chat === chat) { setPairs(r.pairs); refresh(); }
          session.note(r.ok ? `Compacted: ~${k(r.before)} → ~${k(r.after)} tokens` : r.error);
        },
        (e: Error) => { setBusy(null); session.note("Compact failed: " + e.message); });
    }
    if (Notification.permission === "default") Notification.requestPermission();
    if (running || busy?.chat === chat) return setQueue([...queue, { chat, text: task }]);  // this window follows another chat's run: start after it
    if (s?.router?.enabled) {
      setBusy({ chat, text: "Routing…" }); session.note("");
      void (async () => {
        try {
          const d = await post("/api/route", { task, chat }) as RouteDecision;
          if (d.action === "auto_switch" && d.target) {
            const lbl = d.target_label ?? d.target;
            setBusy({ chat, text: `Switching to ${lbl}…` });
            await post("/api/router/switch", { target: d.target });
            await refresh();
            setBusy(null);
            session.note(`Routed → ${lbl}` + (d.confidence ? ` (${Math.round(d.confidence * 100)}%)` : ""));
            session.ask(task, chat);
          } else if (d.action === "suggest_handoff" && d.target) {
            setBusy(null);
            setHandoff({ chat, task, decision: d });
          } else {
            setBusy(null);
            session.ask(task, chat);
          }
        } catch (e) {
          setBusy(null);
          setDrafts(dr => ({ ...dr, [chat]: dr[chat]?.trim() ? task + "\n" + dr[chat] : task }));
          session.note("Router failed: " + (e as Error).message);
        }
      })();
      return;
    }
    session.ask(task, chat);
  };
  const acceptHandoff = useStable(async () => {
    const h = handoff;
    if (!h) return;
    setHandoff(null);
    const lbl = h.decision.target_label ?? h.decision.target!;
    const srcProj = projectOf(h.chat);
    setBusy({ chat: h.chat, text: `Preparing handoff to ${lbl}…` }); session.note("");
    if (h.decision.route) post("/api/router/feedback", { task: h.task, predicted: h.decision.route, chosen: h.decision.route, accepted: true }).catch(() => {});
    let targetChat = h.chat;
    try {
      // 1. Create the forked child chat first (before stopping/loading the new model) so it opens immediately in the sidebar
      const r = await post("/api/chat/handoff", { from_chat: h.chat, target: h.decision.target, project: srcProj, switch: false });
      targetChat = r.chat;
      const proj = r.project ?? srcProj;
      if (proj) pend.current.set(r.chat, proj);  // keep project bound synchronously before next status poll so /api/run never falls back to scratch TMP
      if (autos[h.chat]) setAutos(a => ({ ...a, [r.chat]: true }));
      setChat(r.chat);
      setPairs(r.pairs);
      setFailed(null);
      session.drop();
      // 2. Show the loading spinner inside the newly forked chat while switching/booting the target model
      setBusy({ chat: r.chat, text: `Loading ${lbl}…` });
      void refresh();
      await post("/api/router/switch", { target: h.decision.target });
      setBusy(null);
      await refresh();
      session.note(`Handoff → ${lbl}`);
      session.ask(h.task, r.chat);
    } catch (e) {
      setBusy(null);
      setDrafts(dr => ({ ...dr, [targetChat]: dr[targetChat]?.trim() ? h.task + "\n" + dr[targetChat] : h.task }));
      session.note("Handoff failed: " + (e as Error).message);
    }
  });
  const stayHandoff = useStable(() => {
    const h = handoff;
    if (!h) return;
    setHandoff(null);
    if (h.decision.route) post("/api/router/feedback", { task: h.task, predicted: h.decision.route, chosen: h.decision.current_route ?? "stay", accepted: false }).catch(() => {});
    session.ask(h.task, h.chat);
  });
  // global shortcuts: Ctrl+K the command palette, / the sidebar search (outside a field), Ctrl+L composer, Esc in the composer stops the run; with no run, Esc opens a new chat (unless Esc belongs to a page, field, popup, menu, drawer or dialog)
  const ended = useRef(0);  // when this chat's run ended: an Esc meant to stop it must not leave the chat
  useEffect(() => { if (here) return () => { ended.current = Date.now(); }; }, [here]);
  const key = useStable((e: KeyboardEvent) => {  // one listener for good; the handler always sees the latest render
    const ta = document.querySelector<HTMLElement>(".box textarea");
    if (e.ctrlKey && e.key === "k") { e.preventDefault(); setPalette(true); }
    else if (e.key === "/" && !e.ctrlKey && !e.metaKey && !e.altKey && !(e.target as Element).closest("input,textarea,select,[contenteditable],dialog[open]")) {
      e.preventDefault();
      if (collapsed) toggle();
      setTimeout(() => document.querySelector<HTMLElement>(".nav-search input")?.focus());
    } else if (e.ctrlKey && e.key === "l") { e.preventDefault(); ta?.focus(); }
    else if (e.key === "Escape" && !e.defaultPrevented && !away && !document.querySelector("dialog[open],.menu:popover-open,.scrim:not([hidden])")) {
      if (here) { if (document.activeElement === ta) submit(); }
      else if (!e.repeat && Date.now() - ended.current > 1000 && (pairs.length || shown) && (e.target === ta || !(e.target as Element).closest("input,textarea,select,[contenteditable]"))) openChat(null);
    }
  });
  useEffect(() => {
    document.addEventListener("keydown", key);
    return () => document.removeEventListener("keydown", key);
  }, []);
  const onSubmit = useStable(submit), onUndo = useStable((project: string, ref: string) => post("/api/undo", { chat, project, ref }).then(r => session.note(r.text), (e: Error) => session.note("undo failed: " + e.message)).finally(() => setWrote(w => w + 1)));
  const enter = () => {  // Enter during this chat's run steers it (lands at its next tool call); otherwise submit (which queues behind another chat's run)
    const text = (drafts[chat] ?? "").trim();
    if (running && (text === "/compact" || text === "/clear")) {  // a command can't run beside a run: /clear waits in the queue (the session clears it when the run ends), /compact is refused
      setDraft("");
      return text === "/clear" ? setQueue([...queue, { chat, text }]) : session.note("a run is active; stop it first");
    }
    if (!here) return submit();
    if (!text) return;
    setDraft("");
    session.steer(chat, text);
  };

  const onSavedStable = useStable(onSaved);
  const onToggleSide = useStable(toggle);
  const onOpenChat = useStable(pick(openChat));
  const onDeleteChat = useStable(del), onDeleteAll = useStable(delAll);
  const onSettingsToggle = useStable(() => { if (phone) setCollapsed(true); route ? closePage() : openSettings(); });
  const onNewInStable = useStable(pick(newChatIn));
  const onProjectStable = useStable((p: string | null) => setProject(chat, p));
  const onDraftStable = useStable(setDraft);
  const onEnterStable = useStable(enter);
  const onAnswerNowStable = useStable(() => live && session.answerNow(live.chat));
  const onUnqueueStable = useStable((q: Queued) => setQueue(queue.filter(x => x !== q)));
  const onRetryStable = useStable(() => shown && session.ask(shown.task, shown.chat));
  const onClearStable = useStable(() => clear());
  const onSideStable = useStable(flip);
  const onRailStable = useStable(flipRail);
  const chatQueue = useMemo(() => { const q = queue.filter(x => x.chat === chat); return q.length ? q : EMPTY_QUEUE; }, [queue, chat]);

  // mobile horizontal swipe gestures: open/close left sidebar (<=40em) and right rail (<=68em) without colliding with iOS edge back-swipe or horizontal scrollers
  const swipe = useRef<{ x: number; y: number; dx: number; t: number; lock: "h" | "v" | null } | null>(null);
  const canHScroll = (el: HTMLElement | null) => {
    for (let cur = el; cur && cur !== app.current; cur = cur.parentElement) {
      if (cur.scrollWidth > cur.clientWidth + 4 && /^(auto|scroll)$/.test(getComputedStyle(cur).overflowX)) return true;
    }
    return false;
  };
  const onTouchStart = (e: RTouchEvent<HTMLDivElement>) => {
    if (!narrow || e.touches.length !== 1) return void (swipe.current = null);
    if (document.querySelector("dialog[open], .menu:popover-open")) return void (swipe.current = null);
    const t = e.touches[0], el = e.target as HTMLElement | null;
    if (!open && (t.clientX < 22 || t.clientX > window.innerWidth - 22)) return void (swipe.current = null);  // preserve iOS Safari edge navigation
    if (el?.closest("input, textarea, select, [role=switch]") || canHScroll(el)) return void (swipe.current = null);
    swipe.current = { x: t.clientX, y: t.clientY, dx: 0, t: Date.now(), lock: null };
  };
  const onTouchMove = (e: RTouchEvent<HTMLDivElement>) => {
    const s0 = swipe.current;
    if (!s0 || e.touches.length !== 1) return;
    const dx = e.touches[0].clientX - s0.x, dy = e.touches[0].clientY - s0.y;
    s0.dx = dx;
    if (!s0.lock && Math.hypot(dx, dy) > 12) s0.lock = Math.abs(dx) > Math.abs(dy) * 1.4 ? "h" : "v";
  };
  const onTouchEnd = () => {
    const s0 = swipe.current;
    swipe.current = null;
    if (!s0 || s0.lock !== "h") return;
    const fast = Date.now() - s0.t < 240, dist = Math.abs(s0.dx);
    if (dist < (fast ? 34 : 56)) return;
    if (phone && !collapsed) { if (s0.dx < 0) setCollapsed(true); return; }
    if (narrow && rail) { if (s0.dx > 0) setRail(false); return; }
    if (s0.dx > 0 && phone) setCollapsed(false);
    else if (s0.dx < 0 && narrow && !away) setRail(true);
  };

  if (!s) return <div className="app" role="status" style={{ alignItems: "center", justifyContent: "center", gap: "var(--pad-row)" }}><span className="spin" aria-hidden /><span className="muted">Connecting to the agent…</span></div>;
  return (
    <div className="app" ref={app} onPointerMove={onMove} onPointerLeave={onLeave} onTouchStart={onTouchStart} onTouchMove={onTouchMove} onTouchEnd={onTouchEnd}
      style={{ "--side": sideW && sideW + "rem", "--rail": railW && railW + "rem", "--pane": paneW && paneW + "rem" } as CSSProperties}>
      <div className="glow" ref={glow} aria-hidden />
      <Sidebar s={s} chat={chat} drafts={drafts} queue={queue} liveChat={running ? live?.chat : undefined} collapsed={collapsed} phone={phone}
        onToggle={onToggleSide} onOpen={onOpenChat} onDelete={onDeleteChat} onDeleteAll={onDeleteAll} onSettings={onSettingsToggle} settingsOpen={!!route} away={away}
        refresh={refresh}
        projectOf={projectOf} onNewIn={onNewInStable} />
      {!collapsed && <button className="resizer" type="button" aria-label="Resize sidebar" title="Drag or press ← → to resize; double-click or Home resets" {...resizer("side", 14, 1)} />}
      <Suspense fallback={null}>
        {route && <Settings s={s} ml={ml} onSaved={onSavedStable} refresh={refresh} onTurn={openTurn} onSide={onSideStable} sideOpen={!collapsed} />}
        {proj != null && <Project path={proj} s={s} refresh={refresh} onNewIn={onNewInStable} onSide={onSideStable} sideOpen={!collapsed} />}
      </Suspense>
      <Chat since={live ? active?.find(a => a.chat === chat && a.task === live.task)?.started : undefined} ml={ml} onSaved={onSavedStable} refresh={refresh} onOpen={onOpenChat} s={s} hidden={away} files={files} chat={chat} project={project} onProject={onProjectStable} pairs={pairs} live={shown} running={here} elsewhere={(running && !here) || busy?.chat === chat} slot={running && !here ? null : slot} think={think} onThink={setThink}
          draft={drafts[chat] ?? ""} onDraft={onDraftStable} onSubmit={onSubmit} onEnter={onEnterStable} onAnswerNow={onAnswerNowStable} choose={choose}
          queue={chatQueue} onUnqueue={onUnqueueStable} onRetry={onRetryStable} onFile={openFile}
          onClear={onClearStable} busy={busy?.chat === chat ? busy : null}
          handoff={handoff?.chat === chat ? handoff : null} onHandoffAccept={acceptHandoff} onHandoffStay={stayHandoff}
          onUndo={onUndo} onEdit={editTurn}
          sideOpen={!collapsed} onSide={onSideStable} railOpen={narrow ? rail : !railOff} onRail={onRailStable} />
      <div hidden={away} style={{ display: "contents" }}>{/* the activity rail shows chat data: hidden on a page, kept mounted */}
      {!railHidden && <button className="resizer" type="button" aria-label={paneOn ? "Resize file panel" : "Resize activity panel"} title="Drag or press ← → to resize; double-click or Home resets" {...(paneOn ? resizer("pane", 20, -1, 0.6) : resizer("rail", 16, -1))} />}
      <RightPanel open={rail} hidden={railHidden} idle={railHidden || paneOn || (narrow && !rail)} tabs={narrow ? NONE : ptabs} fileTab={ptab} onTab={setPtab} onClose={closeTab} s={s} chat={chat} think={think} files={files} project={project} pairs={pairs} live={live?.chat === chat ? live : null} onFile={openFile} refresh={refresh} onWrote={onWrote} />
      </div>
      <Tip />
      <div className={"scrim" + (open ? " is-open" : "")} aria-hidden={!open} onClick={close} />{/* stays mounted so it fades in and out */}
      <Suspense fallback={null}>
        {palette && <Palette s={s} files={files} refresh={refresh} onChat={onOpenChat} onFile={openFile} onClose={run => { setPalette(false); run && setTimeout(run); }} />}
        {preview && <Preview key={preview.url} {...preview} rev={files} onClose={() => setPreview(null)} />}
      </Suspense>
    </div>
  );
}
