import { CSSProperties, PointerEvent as RPointerEvent, KeyboardEvent as RKeyboardEvent, useCallback, useEffect, useReducer, useRef, useState, useSyncExternalStore } from "react";
import { dur, get, readText, Budget, Kind, Signals, FileItem, post, Ev, Item, Live, ModelList, Pair, Queued, Status } from "./api";
import Sidebar from "./Sidebar";
import Chat from "./Chat";
import RightPanel from "./RightPanel";
import Settings from "./settings/Settings";
import Project from "./Project";
import { chatHash, chatRoute, closePage, onPage, openSettings, projectRoute, settingsRoute, useHash } from "./route";
import Preview from "./Preview";
import { needsText } from "./FileView";
import { PaneTab } from "./FilePane";
import Palette from "./Palette";
import { Tip, useStable, vt } from "./ui";

const REM = () => parseFloat(getComputedStyle(document.documentElement).fontSize);
const bound = (w: number, min: number, vw = 0.2) => Math.max(min, Math.min(w, innerWidth * vw / REM()));  // rem; a panel never takes more than 20% of the window (a file pane: 60%)
const saved = (k: string, min: number, vw?: number) => { const v = parseFloat(localStorage.getItem(k) ?? ""); return Number.isFinite(v) ? bound(v, min, vw) : null; };
const NONE: PaneTab[] = [];

const NARROW = matchMedia("(max-width:68em)"), PHONE = matchMedia("(max-width:40em)");  // keep in sync with style.css
const useMq = (m: MediaQueryList) => useSyncExternalStore(useCallback((f: () => void) => (m.addEventListener("change", f), () => m.removeEventListener("change", f)), [m]), () => m.matches);  // a stable subscribe: an inline one re-subscribes on every render
const pref = (): boolean => JSON.parse(localStorage.getItem("sidebar") ?? "false");  // the wide-screen sidebar choice

// the new status with every part that has the same content swapped for the old object, so memoized children (chat rows, the rail) see an equal prop and skip
const share = (o: any, n: any): any => {
  if (o === n || !o || !n || typeof o !== "object" || typeof n !== "object" || Array.isArray(o) !== Array.isArray(n)) return n;
  const ks = Object.keys(n), out: any = Array.isArray(n) ? [] : {};
  let same = ks.length === Object.keys(o).length;
  for (const k of ks) { out[k] = share(o[k], n[k]); same &&= out[k] === o[k]; }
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
  const [drafts, setDrafts] = useState<Record<string, string>>({});  // unsent text per chat, the open chat's included
  const [queue, setQ] = useState<Queued[]>([]);
  const [live, setLive] = useState<Live | null>(null);  // the answer being streamed, kept when another chat is opened
  const [running, setRunning] = useState(false);
  const [think, setThink] = useState(false);
  const [msg, setMsg] = useState(""), [failKind, setFailKind] = useState<Kind>("");  // failKind: the cause line of the "run failed" note
  const [palette, setPalette] = useState(false);  // Ctrl+K
  const [busy, setBusy] = useState<string | null>(null);  // /compact in progress: its status line
  const hash = useHash(), route = settingsRoute(hash), proj = projectRoute(hash), away = onPage(hash);  // #settings/<page> or #project/<name>: the page replaces the chat column
  const [tick, setTick] = useState(0);  // bumped when Settings saves: the model list and the LAN host are read again
  const [ml, setMl] = useState<ModelList>();  // the active mode's models outside Local (/api/models is a network call in LAN, so not on the 2 s poll)
  const [preview, setPreview] = useState<{ name: string; url: string; text: string | null } | null>(null);
  const [collapsed, setCollapsed] = useState<boolean>(() => NARROW.matches || pref());
  const [rail, setRail] = useState(false);  // activity drawer (narrow windows)
  const [railOff, setRailOff] = useState(() => localStorage.getItem("rail") === "off");  // the wide-screen rail choice, remembered
  const [ptabs, setPtabs] = useState<PaneTab[]>([]), [ptab, setPtab] = useState("");  // files open in the right column and the one shown ("" = the activity cards)
  const narrow = useMq(NARROW), phone = useMq(PHONE);
  const railHidden = !narrow && railOff;
  const paneOn = !railHidden && !narrow && ptabs.some(t => t.url === ptab);  // a file is showing: the column is the wide pane
  const [sideW, setSideW] = useState<number | null>(() => saved("sideW", 14));  // rem; null = the CSS default
  const [railW, setRailW] = useState<number | null>(() => saved("railW", 16));
  const [paneW, setPaneW] = useState<number | null>(() => saved("paneW", 20, 0.6));
  const app = useRef<HTMLDivElement>(null), glow = useRef<HTMLDivElement>(null), glowRaf = useRef(0), pt = useRef({ x: 0, y: 0 });
  const drag = useRef<{ x: number; w: number; rem: number; last: number | null } | null>(null);
  const [, bump] = useReducer(x => x + 1, 0);
  // latest values for the async run loop, which outlives the render that started it
  // a chat's project: the server's once the chat is saved, else the pending one set before its first answer
  const projectOf = (id: string) => s?.chats.find(c => c.id === id)?.project ?? localStorage.getItem("project:" + id);
  const [files, setFiles] = useState<FileItem[]>([]), [wrote, setWrote] = useState(0);  // the chat's workspace: its project folder, or out/; wrote: bumped by each write a run reports, so the list refetches mid-run
  const project = projectOf(chat);
  useEffect(() => {
    let live = true;  // a slower reply for the chat switched away from must not overwrite this one's list
    get("/api/files?project=" + encodeURIComponent(project ?? "")).then(f => live && setFiles(f), () => live && setFiles([]));
    return () => { live = false; };
  }, [chat, project, running, wrote, away]);  // away: a page (Restore on the project page) can have changed the files
  const L = useRef({ chat, think, queue, running, projectOf });
  L.current = { chat, think, queue, running, projectOf };
  const setQueue = (q: Queued[]) => { L.current.queue = q; setQ(q); };

  const streaming = useRef(new Set<string>());  // chats whose event stream this page is consuming
  const order = useRef<string[]>([]), raw = useRef("");  // raw: the last status as text; an unchanged poll sets no state, so nothing re-renders
  const refresh = useStable(() => get("/api/status").then((r: Status) => {
    const ids = r.chats.map(c => c.id), was = order.current;
    order.current = ids;
    const j = JSON.stringify(r);
    if (j !== raw.current) { raw.current = j; const n = share(s, r); ids.length === was.length && ids.some((id, i) => id !== was[i]) ? vt(() => setS(n), "vt-order") : setS(n); }  // a reordered chat list glides (view transition, one name per row)
    const free = r.active?.filter(a => !streaming.current.has(a.chat));
    const a = free?.find(a => a.chat === L.current.chat) ?? free?.[0];  // the chat on screen first: a run started in another window shows live here
    if (a && !L.current.running) ask(a.task, a.chat, true);  // a run survived a reload: re-attach (one at a time; the next poll takes the rest)
    return r;
  }));
  // project: the pending one for a new chat (none by default); the server may hand back the id of a running unsaved chat, which keeps its own
  async function openChat(id: string | null, project: string | null = null) {
    disarm();
    const r = await post("/api/chat", { id });
    if (id === null && !streaming.current.has(r.chat)) project ? localStorage.setItem("project:" + r.chat, project) : localStorage.removeItem("project:" + r.chat);
    setChat(r.chat); setPairs(r.pairs);  // a chat switch is instant: no transition
    if (!L.current.running) setLive(null);
    refresh();
    return r.chat as string;
  }
  useEffect(() => {
    const want = chatRoute(location.hash)?.id;  // a reload on #chat/<id> reopens that chat when it is saved
    refresh().then(r => { const id = r.chats.some(c => c.id === want) ? want! : r.chats.some(c => c.id === r.chat) ? r.chat : null; return openChat(id, localStorage.getItem("project:" + (id ?? r.chat))); });
    let flying = false;  // skip a tick while the previous poll is still in flight
    const down = "can't reach the agent server: check that it is running";  // a failed poll says so (cleared by the next good one) instead of leaving stale state looking live
    const t = setInterval(() => { if (!flying) { flying = true; refresh().then(() => setMsg(m => m === down ? "" : m), () => setMsg(down)).finally(() => flying = false); } }, 2000);
    return () => clearInterval(t);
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

  // projects used to live in localStorage only: a saved chat without one on the server takes its local one (the key goes once saved);
  // keys of chats that are neither saved, open nor running are dropped
  useEffect(() => {
    if (!s || !L.current.chat) return;
    for (const k of Object.keys(localStorage).filter(k => k.startsWith("project:"))) {
      const id = k.slice("project:".length), c = s.chats.find(c => c.id === id);
      if (c?.project) localStorage.removeItem(k);
      else if (c && !streaming.current.has(id)) post("/api/chat/meta", { id, project: localStorage.getItem(k) }).then(() => { localStorage.removeItem(k); return refresh(); });
      else if (id !== L.current.chat && !streaming.current.has(id)) localStorage.removeItem(k);  // a running unsaved chat keeps its project
    }
  }, [s]);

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
    path ? localStorage.setItem("project:" + id, path) : localStorage.removeItem("project:" + id);
    bump();
  };
  const newChatIn = (path: string | null) => openChat(null, path);  // the new chat's project is pending until its first answer

  useEffect(() => {
    const f = () => { if (!document.hidden) document.title = base; };
    document.addEventListener("visibilitychange", f);
    return () => document.removeEventListener("visibilitychange", f);
  }, []);
  useEffect(() => {  // md.tsx's openLink reports a refused open here
    const f = (e: Event) => setMsg((e as CustomEvent<string>).detail);
    addEventListener("msg", f);
    return () => removeEventListener("msg", f);
  }, []);

  // resizer for one panel: drag (pointer capture; the width is only written to the DOM until release), arrow keys, double-click resets
  const commitW = (key: "side" | "rail" | "pane", w: number | null) => {
    key === "side" ? setSideW(w) : key === "rail" ? setRailW(w) : setPaneW(w);
    w == null ? (localStorage.removeItem(key + "W"), app.current!.style.removeProperty("--" + key)) : localStorage.setItem(key + "W", String(w));
  };
  const resizer = (key: "side" | "rail" | "pane", min: number, dir: 1 | -1, vw = 0.2) => {
    const el = () => app.current!.querySelector<HTMLElement>("." + key)!;
    // the separator's value in px (aria-valuenow, and data-w for the drag readout); run on every render and while dragging, since a drag writes the width straight to the DOM
    const sync = (b: HTMLElement) => {
      const w = Math.round(b.closest(".app")!.querySelector("." + key)!.getBoundingClientRect().width);
      b.setAttribute("aria-valuenow", String(w)); b.setAttribute("aria-valuemin", String(Math.round(min * REM()))); b.setAttribute("aria-valuemax", String(Math.round(innerWidth * vw)));
      b.dataset.w = w + "px";
    };
    const onPointerUp = () => {
      const d = drag.current;
      if (!d) return;
      drag.current = null;
      app.current!.classList.remove("is-resizing");
      app.current!.querySelector(".is-drag")?.classList.remove("is-drag");
      if (d.last != null) commitW(key, d.last);
    };
    return {
      role: "separator", "aria-orientation": "vertical" as const, ref: (b: HTMLButtonElement | null) => { b && sync(b); },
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
        sync(e.currentTarget);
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
  const del = async (id: string) => {
    setQueue(queue.filter(q => q.chat !== id));  // first: the run's "stopped" arrives before this returns, and ask() then starts the next queued question
    await post("/api/chat/delete", { id });
    setDrafts(({ [id]: _, ...d }) => d);
    localStorage.removeItem("project:" + id);
    return id === chat ? openChat(null) : refresh();
  };
  const clear = async () => {  // the backend deletes the chat's turns (refused while it runs); a fresh chat takes its place, in the same project
    const p = projectOf(chat);
    const err = await post("/api/clear", { chat }).then(() => "", (e: Error) => e.message);
    if (err) return setMsg("clear failed: " + err);
    setQueue(queue.filter(q => q.chat !== chat));  // setQueue takes an array, not an updater; same as del
    setDrafts(({ [chat]: _, ...d }) => d);
    localStorage.removeItem("project:" + chat);
    openChat(null, p);
  };
  const choose = useStable((it: Item, v: string) => {  // a choice on a tool call that waits for approval
    post("/api/confirm", { id: it.id, choice: v });
    it.chosen = it.options![v];
    setLive(l => l && { ...l });
  });
  // text only for small non-binary files (content-type is unreliable: .ts maps to video/mp2t); images and html render from the url
  // the one way to a file view (Files tab, Run tab, chat links, Ctrl+K): a wide window opens (or shows) a tab in the right column, which un-collapses without touching the remembered rail choice; a narrow one has no room for it and keeps the dialog
  const openFile = useStable(async (name: string, url: string) => {
    if (narrow) return setPreview({ name, url, text: needsText(name) ? await readText(url).catch(() => null) : null });
    setPtabs(t => t.some(x => x.url === url) ? t : [...t, { name, url }]);
    setPtab(url); setRailOff(false);
  });
  const onWrote = useStable(() => setWrote(w => w + 1));  // the file pane wrote a comment: the Files tab and the open tabs read again
  useEffect(() => { setPtabs(NONE); setPtab(""); setRailOff(localStorage.getItem("rail") === "off"); }, [project]);  // another project: its files are not these tabs' (the tree, Diff and the + would act on the wrong project)
  const closeTab = useStable((url: string) => {
    const i = ptabs.findIndex(t => t.url === url), rest = ptabs.filter(t => t.url !== url);
    setPtabs(rest);
    if (ptab === url) setPtab(rest[Math.max(0, i - 1)]?.url ?? "");  // the tab to the left, else the one that slid into its place
    if (!rest.length) setRailOff(localStorage.getItem("rail") === "off");  // the last file closed: the rail is as the user left it
  });

  async function ask(task: string, forChat: string, resume = false) {  // forChat: the chat the question belongs to, maybe not the one on screen (queued). resume: attach to its running run
    streaming.current.add(forChat);
    setRunning(true); L.current.running = true;
    let got = false, fin = false;  // fin: the run sent its end (done, stopped or error)
    const items: Item[] = [];
    const push = (it: Item) => (items.push(it), it);
    let th: Item | undefined, text: Item | undefined, st = "", bud: Budget | undefined, sig: Signals | undefined;  // current step's thinking block and text: the text is the answer unless a tool call follows it
    let raf = 0;  // one setLive per frame: a burst of events is one update; the end of a run flushes at once
    const flush = () => { cancelAnimationFrame(raf); raf = 0; setLive({ chat: forChat, task, items: [...items], budget: bud, signals: sig }); };
    const upd = () => { raf ||= requestAnimationFrame(flush); };
    flush();
    const t0 = Date.now(), secs = () => Math.round((Date.now() - t0) / 1000);
    const timer = setInterval(() => setMsg(`working… ${dur(secs())}${st}`), 1000);
    const call = (e: Extract<Ev, { step: number }>) => {  // the tool item a result or draft belongs to: its call is listed first
      const it = items.find(i => i.type === "tool" && i.step === e.step);
      if (!it) throw new Error(`${e.type} for missing step ${e.step}`);
      return it;
    };
    const handle = (e: Ev) => {
      got = true; fin ||= ["done", "stopped", "error"].includes(e.type);
      if (!["reasoning", "progress", "stats", "meta"].includes(e.type) && th) { th.open = false; th = undefined; }  // background metric events must not split one thinking stream into many blocks
      switch (e.type) {
        case "step": text = undefined; break;
        case "meta": case "progress": break;  // the run header and token progress feed nothing in the UI: the thread shows the work itself
        case "reasoning": th ??= push({ type: "reasoning", text: "", open: true }); th.text += e.text; break;
        case "content": text ??= push({ type: "content", text: "" }); text.text += e.text; break;
        case "tool": if (text) text.type = "nar"; text = undefined; push(e); break;
        case "confirm": push({ type: "confirm", id: e.id, text: e.text, options: e.options }); notify("● ", "Approval waiting: " + e.text.split("\n")[0]); break;
        case "approval": { const c = items.find(i => i.type === "confirm" && i.id === e.id); if (c) c.chosen = e.label; break; }  // also replayed after a reload: the card shows answered
        case "result": call(e).out = e.text; break;  // under its call
        case "nar": case "diff": case "inject": case "warn": push(e); if (e.type === "diff") setWrote(w => w + 1); break;  // checkpoint line, what a write changed, a message sent mid-run, a warning about the answer
        case "draft": call(e).draft = e.text; break;
        case "budget": bud = e; break;
        case "signals": sig = e; break;
        case "stats": st = ` · ${e.model}${e.prompt_tps != null ? ` · prompt ${e.prompt_tps} t/s` : ""} · gen ${e.gen_tps} t/s`; break;  // no prompt speed outside Local
        case "error": push({ type: "error", text: e.error, kind: e.kind }); setFailKind(e.kind ?? ""); setMsg(`run failed: ${e.error.split("\n")[0]}. Retry from the thread`); notify("✗ ", "Run failed: " + e.error); break;
        case "stopped": push({ type: "stopped", text: "" }); setMsg("stopped"); notify("", "Run stopped"); break;
        case "done":  // the saved answer replaces the live one
          if (e.chat === L.current.chat) setPairs(p => [...p, { id: e.turn, question: task, answer: e.answer, rating: 0, trace: e.trace, stats: e.stats, created: new Date().toISOString() }]);  // created: the server's is set at save, a moment earlier
          cancelAnimationFrame(raf); raf = 0; setLive(null); notify("✓ ", "Run finished");
          return setMsg(`done in ${dur(secs())}${st}`);
        default: { const x: never = e; throw new Error(`unknown event ${(x as any).type}`); }
      }
      e.type === "error" || e.type === "stopped" ? flush() : upd();
    };
    try {
      const go = (url: string) => fetch(url, { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ task, think: L.current.think, chat: forChat, project: L.current.projectOf(forChat) || null }) });
      let res = await go(resume ? "/api/attach" : "/api/run");
      if (res.status === 409) res = await go("/api/attach");  // this chat already has a live run
      if (!res.ok) return handle({ type: "error", error: (await res.json()).error });  // e.g. 400 from a failed route assert
      const reader = res.body!.getReader(), dec = new TextDecoder();
      let buf = "";
      for (let r; !(r = await reader.read()).done;) {
        buf += dec.decode(r.value, { stream: true });
        const events = buf.split("\n\n");
        buf = events.pop()!;  // incomplete tail: wait for the next chunk
        events.forEach(l => handle(JSON.parse(l.slice(6))));  // "data: " prefix
      }
      if (got && !fin) setMsg("connection lost: the server closed the stream before the run finished. Check that it is running, then Retry");  // e.g. the backend restarted mid-run
      if (!got && !resume) handle({ type: "error", error: "the run ended without a response (see etc/agent.log)" });
    } catch (err) {
      setMsg("connection lost: " + err + ". Check that the server is running, then Retry");
    } finally {
      clearInterval(timer);
      streaming.current.delete(forChat);
      if (raf) flush();  // a lost connection: show what arrived
      if (resume && !got) setLive(null);  // nothing to attach to: the run already finished and saved
      setRunning(false); L.current.running = false;
      const [q, ...rest] = L.current.queue;
      if (q) { setQueue(rest); ask(q.text, q.chat); } else refresh();
    }
  }

  const here = running && live?.chat === chat;  // the chat on screen is the one running: Stop, steer, Esc; other chats keep Run (queued)
  const submit = (text?: string) => {  // Run / Stop button; a text (the Verified card's Continue) is sent in place of the draft, which stays
    if (here) { setQueue([]); return post("/api/cancel", { chat }); }  // this chat's run; its handler then gets the "stopped" event
    const task = (text ?? drafts[chat] ?? "").trim();
    if (!task || (s?.health !== "ready" && task !== "/clear")) return;  // no model: no run (Enter lands here too)
    if (task === "/clear" && !armed.current) {
      const armMsg = "Press Enter again to clear this chat";
      armed.current = window.setTimeout(() => { disarm(); setMsg(m => m === armMsg ? "" : m); }, 3000);  // blank only our own prompt
      return setMsg(armMsg);
    }
    if (text === undefined) setDraft("");
    if (task === "/clear") return clear();
    if (task === "/compact") {  // manual compaction: summarize older turns (all but the last 2), no run
      const k = (n: number) => n >= 1000 ? `${(n / 1000).toFixed(1)}k` : `${n}`;
      const n = Math.max(pairs.length - 2, 0);
      setBusy(`Compacting ${n} older turn${n === 1 ? "" : "s"}`); setMsg("");
      return post("/api/compact", { chat }).then(
        r => setMsg(r.ok ? `compacted: ~${k(r.before)} → ~${k(r.after)} tokens` : r.error),
        (e: Error) => setMsg("compact failed: " + e.message)).finally(() => { setBusy(null); openChat(chat); });
    }
    if (Notification.permission === "default") Notification.requestPermission();
    if (running) return setQueue([...queue, { chat, text: task }]);  // this window follows another chat's run: start after it
    ask(task, chat);
  };
  // global shortcuts: Ctrl+K the command palette, / the sidebar search (outside a field), Ctrl+L composer, Esc in the composer stops the run (unless Esc belongs to a popup, menu or dialog)
  const key = useStable((e: KeyboardEvent) => {  // one listener for good; the handler always sees the latest render
    const ta = document.querySelector<HTMLElement>(".box textarea");
    if (e.ctrlKey && e.key === "k") { e.preventDefault(); setPalette(true); }
    else if (e.key === "/" && !e.ctrlKey && !e.metaKey && !e.altKey && !(e.target as Element).closest("input,textarea,select,[contenteditable],dialog[open]")) {
      e.preventDefault();
      if (collapsed) toggle();
      setTimeout(() => document.querySelector<HTMLElement>(".nav-search input")?.focus());
    } else if (e.ctrlKey && e.key === "l") { e.preventDefault(); ta?.focus(); }
    else if (e.key === "Escape" && here && !e.defaultPrevented && document.activeElement === ta && !document.querySelector("dialog[open],.menu:popover-open")) submit();
  });
  useEffect(() => {
    document.addEventListener("keydown", key);
    return () => document.removeEventListener("keydown", key);
  }, []);
  const onSubmit = useStable(submit), onUndo = useStable((project: string, ref: string) => post("/api/undo", { chat, project, ref }).then(r => setMsg(r.text), (e: Error) => setMsg("undo failed: " + e.message)).finally(() => setWrote(w => w + 1)));
  const enter = () => {  // Enter during this chat's run steers it (lands at its next tool call); otherwise submit (which queues behind another chat's run)
    const text = (drafts[chat] ?? "").trim();
    if ((text === "/compact" || text === "/clear") && running) { setDraft(""); return setMsg("a run is active; stop it first"); }
    if (!here) return submit();
    if (!text) return;
    setDraft("");
    post("/api/steer", { chat, message: text });
  };

  if (!s) return <div className="app" role="status" style={{ alignItems: "center", justifyContent: "center", gap: "var(--pad-row)" }}><span className="spin" aria-hidden /><span className="muted">Connecting to the agent…</span></div>;
  return (
    <div className="app" ref={app} onPointerMove={onMove} onPointerLeave={onLeave}
      style={{ "--side": sideW && sideW + "rem", "--rail": railW && railW + "rem", "--pane": paneW && paneW + "rem" } as CSSProperties}>
      <div className="glow" ref={glow} aria-hidden />
      <Sidebar s={s} chat={chat} drafts={drafts} queue={queue} liveChat={running ? live?.chat : undefined} collapsed={collapsed} phone={phone}
        onToggle={toggle} onOpen={pick(openChat)} onDelete={del} onSettings={() => { if (phone) setCollapsed(true); route ? closePage() : openSettings(); }} settingsOpen={!!route} away={away}
        refresh={refresh}
        projectOf={projectOf} onNewIn={pick(newChatIn)} />
      {!collapsed && <button className="resizer" type="button" aria-label="Resize sidebar" title="Drag or press ← → to resize; double-click or Home resets" {...resizer("side", 14, 1)} />}
      {route && <Settings s={s} ml={ml} onSaved={onSaved} refresh={refresh} onTurn={openTurn} onSide={flip} sideOpen={!collapsed} />}
      {proj != null && <Project name={proj} s={s} onNewIn={pick(newChatIn)} onSide={flip} sideOpen={!collapsed} />}
      <Chat ml={ml} onSaved={onSaved} refresh={refresh} onOpen={pick(openChat)} s={s} hidden={away} files={files} chat={chat} project={project} onProject={p => setProject(chat, p)} pairs={pairs} live={live?.chat === chat ? live : null} running={here} elsewhere={running && !here} msg={running && !here ? "" : msg} failKind={failKind} think={think} onThink={setThink}
          draft={drafts[chat] ?? ""} onDraft={setDraft} onSubmit={onSubmit} onEnter={enter} onAnswerNow={() => live && post("/api/steer", { chat: live.chat, answer_now: true })} choose={choose}
          queue={queue.filter(q => q.chat === chat)} onUnqueue={q => setQueue(queue.filter(x => x !== q))} onRetry={() => live && ask(live.task, live.chat)} onFile={openFile}
          onClear={clear} busy={busy}
          onUndo={onUndo}
          sideOpen={!collapsed} onSide={flip} railOpen={narrow ? rail : !railOff} onRail={flipRail} />
      <div hidden={away} style={{ display: "contents" }}>{/* the activity rail shows chat data: hidden on a page, kept mounted */}
      {!railHidden && <button className="resizer" type="button" aria-label={paneOn ? "Resize file panel" : "Resize activity panel"} title="Drag or press ← → to resize; double-click or Home resets" {...(paneOn ? resizer("pane", 20, -1, 0.6) : resizer("rail", 16, -1))} />}
      <RightPanel open={rail} hidden={railHidden} idle={railHidden || paneOn || (narrow && !rail)} tabs={narrow ? NONE : ptabs} fileTab={ptab} onTab={setPtab} onClose={closeTab} s={s} chat={chat} think={think} files={files} project={project} pairs={pairs} live={live?.chat === chat ? live : null} onFile={openFile} refresh={refresh} onWrote={onWrote} />
      </div>
      <Tip />
      <div className="scrim" hidden={!open} onClick={close} />{/* stays mounted so it can fade out */}
      {palette && <Palette s={s} files={files} refresh={refresh} onChat={pick(openChat)} onFile={openFile} onClose={run => { setPalette(false); run && setTimeout(run); }} />}
      {preview && <Preview {...preview} onClose={() => setPreview(null)} />}
    </div>
  );
}
