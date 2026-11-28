import { CSSProperties, PointerEvent as RPointerEvent, KeyboardEvent as RKeyboardEvent, ViewTransition, startTransition, useEffect, useReducer, useRef, useState, useSyncExternalStore } from "react";
import { get, Budget, FileItem, post, Ev, Item, Live, Metrics, ModelList, Pair, Queued, Status } from "./api";
import Sidebar from "./Sidebar";
import Chat from "./Chat";
import RightPanel from "./RightPanel";
import Settings from "./settings/Settings";
import { closeSettings, openSettings, settingsRoute, useHash } from "./settings/route";
import Preview, { IMG } from "./Preview";
import { Tip, vt } from "./ui";

const REM = () => parseFloat(getComputedStyle(document.documentElement).fontSize);
const bound = (w: number, min: number) => Math.max(min, Math.min(w, innerWidth * 0.2 / REM()));  // rem; a panel never takes more than 20% of the window
const saved = (k: string, min: number) => { const v = parseFloat(localStorage.getItem(k) ?? ""); return Number.isFinite(v) ? bound(v, min) : null; };

const NARROW = matchMedia("(max-width:68em)"), PHONE = matchMedia("(max-width:40em)");  // keep in sync with style.css
const useMq = (m: MediaQueryList) => useSyncExternalStore(f => (m.addEventListener("change", f), () => m.removeEventListener("change", f)), () => m.matches);
const pref = (): boolean => JSON.parse(localStorage.getItem("sidebar") ?? "false");  // the wide-screen sidebar choice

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
  const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState<string | null>(null);  // /compact in progress: its status line
  const [metrics, setMetrics] = useState<Metrics | null>(null);
  const route = settingsRoute(useHash());  // #settings/<page>: Settings replaces the chat column
  const [tick, setTick] = useState(0);  // bumped when Settings saves: the model list and the LAN host are read again
  const [ml, setMl] = useState<ModelList>();  // the active mode's models outside Local (/api/models is a network call in LAN, so not on the 2 s poll)
  const [preview, setPreview] = useState<{ name: string; url: string; text: string | null } | null>(null);
  const [collapsed, setCollapsed] = useState<boolean>(() => NARROW.matches || pref());
  const [rail, setRail] = useState(false);  // activity drawer (narrow windows)
  const narrow = useMq(NARROW), phone = useMq(PHONE);
  const [sideW, setSideW] = useState<number | null>(() => saved("sideW", 14));  // rem; null = the CSS default
  const [railW, setRailW] = useState<number | null>(() => saved("railW", 16));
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
  }, [chat, project, running, wrote]);
  const L = useRef({ chat, think, queue, running, projectOf });
  L.current = { chat, think, queue, running, projectOf };
  const setQueue = (q: Queued[]) => { L.current.queue = q; setQ(q); };

  const streaming = useRef(new Set<string>());  // chats whose event stream this page is consuming
  const refresh = () => get("/api/status").then((r: Status) => {
    setS(r);
    const free = r.active?.filter(a => !streaming.current.has(a.chat));
    const a = free?.find(a => a.chat === L.current.chat) ?? free?.[0];  // the chat on screen first: a run started in another window shows live here
    if (a && !L.current.running) ask(a.task, a.chat, true);  // a run survived a reload: re-attach (one at a time; the next poll takes the rest)
    return r;
  });
  // project: the pending one for a new chat (none by default); the server may hand back the id of a running unsaved chat, which keeps its own
  async function openChat(id: string | null, project: string | null = null) {
    disarm();
    const r = await post("/api/chat", { id });
    if (id === null && !streaming.current.has(r.chat)) project ? localStorage.setItem("project:" + r.chat, project) : localStorage.removeItem("project:" + r.chat);
    startTransition(() => { setChat(r.chat); setPairs(r.pairs); });  // a transition: the <ViewTransition> around Chat crossfades the switch (streaming updates stay outside)
    if (!L.current.running) setLive(null);
    refresh();
    return r.chat as string;
  }
  useEffect(() => {
    refresh().then(r => openChat(r.chats.some(c => c.id === r.chat) ? r.chat : null, localStorage.getItem("project:" + r.chat)));
    let flying = false;  // skip a tick while the previous poll is still in flight
    const down = "can't reach the agent server";  // a failed poll says so (cleared by the next good one) instead of leaving stale state looking live
    const t = setInterval(() => { if (!flying) { flying = true; refresh().then(() => setMsg(m => m === down ? "" : m), () => setMsg(down)).finally(() => flying = false); } }, 2000);
    return () => clearInterval(t);
  }, []);

  // projects used to live in localStorage only: a saved chat without one on the server takes its local one (the key goes once saved);
  // keys of chats that are neither saved, open nor running are dropped
  useEffect(() => {
    if (!s || !L.current.chat) return;
    for (const k of Object.keys(localStorage).filter(k => k.startsWith("project:"))) {
      const id = k.slice("project:".length), c = s.chats.find(c => c.id === id);
      if (c?.project) localStorage.removeItem(k);
      else if (c) post("/api/chat/meta", { id, project: localStorage.getItem(k) }).then(() => { localStorage.removeItem(k); return refresh(); });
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
  const [lanHost, setLanHost] = useState("");  // the LAN server's host:port, for the mode indicator (only /api/settings has the URL)
  useEffect(() => {
    if (mode === "lan") get("/api/settings").then(r => { try { setLanHost(new URL(r.lan_url).host); } catch { setLanHost(""); } });
  }, [mode, tick]);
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
  const commitW = (key: "side" | "rail", w: number | null) => {
    key === "side" ? setSideW(w) : setRailW(w);
    w == null ? (localStorage.removeItem(key + "W"), app.current!.style.removeProperty("--" + key)) : localStorage.setItem(key + "W", String(w));
  };
  const resizer = (key: "side" | "rail", min: number, dir: 1 | -1) => {
    const el = () => app.current!.querySelector<HTMLElement>(":scope > ." + key)!;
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
      onPointerDown: (e: RPointerEvent<HTMLButtonElement>) => {
        if (e.button) return;
        e.preventDefault(); e.currentTarget.setPointerCapture(e.pointerId);
        drag.current = { x: e.clientX, w: el().getBoundingClientRect().width, rem: REM(), last: null };
        app.current!.classList.add("is-resizing"); e.currentTarget.classList.add("is-drag");  // light only the handle being dragged
      },
      onPointerMove: (e: RPointerEvent<HTMLButtonElement>) => {
        const d = drag.current;
        if (!d) return;
        d.last = bound((d.w + dir * (e.clientX - d.x)) / d.rem, min);
        app.current!.style.setProperty("--" + key, d.last + "rem");
      },
      onPointerUp,  // pointerup, pointercancel and lostpointercapture all land here; the later calls find no drag
      onPointerCancel: onPointerUp,
      onLostPointerCapture: onPointerUp,
      onDoubleClick: () => commitW(key, null),
      onKeyDown: (e: RKeyboardEvent<HTMLButtonElement>) => {
        if (e.key !== "ArrowLeft" && e.key !== "ArrowRight") return;
        e.preventDefault();
        const rem = REM();
        commitW(key, bound(el().getBoundingClientRect().width / rem + dir * (e.key === "ArrowRight" ? 1 : -1), min));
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
  const pick = <F extends (...a: any[]) => any>(f: F) => (...a: Parameters<F>) => { if (phone) setCollapsed(true); if (route) closeSettings(); return f(...a); };  // a sidebar action on a chat also leaves Settings
  const armed = useRef(0);  // typed /clear: the first Enter arms it (timer id), a second within 3 s clears; any edit disarms
  const disarm = () => { clearTimeout(armed.current); armed.current = 0; };
  const setDraft = (v: string) => { disarm(); setDrafts(d => ({ ...d, [chat]: v })); };
  const del = async (id: string) => {
    await post("/api/chat/delete", { id });
    setQueue(queue.filter(q => q.chat !== id));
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
  const choose = (it: Item, v: string) => {  // a choice on a tool call that waits for approval
    post("/api/confirm", { id: it.id, choice: v });
    it.chosen = it.options![v];
    setLive(l => l && { ...l });
  };
  const startModel = () => {  // expand the sidebar and Models section, focus the first Start button
    if (!narrow) localStorage.setItem("sidebar", "false");
    setCollapsed(false);
    setTimeout(() => {
      const sec = document.getElementById("models")!, label = sec.querySelector<HTMLElement>(".label")!;
      if (label.getAttribute("aria-expanded") === "false") label.click();
      setTimeout(() => {  // after the section un-inerts; focusVisible so a mouse click still shows the ring
        sec.scrollIntoView({ block: "nearest" });
        const list = sec.querySelector(".list")!, tip = document.getElementById("model-tip")!;
        const off = () => { list.classList.remove("is-spot"); tip.hidePopover(); removeEventListener("pointerdown", off, true); };
        list.classList.add("is-spot"); tip.showPopover(); addEventListener("pointerdown", off, true); setTimeout(off, 8000);  // spotlight until the next click
        sec.querySelector<HTMLElement>(".btn-s:not(:disabled)")?.focus({ focusVisible: true } as FocusOptions);
      });
    });
  };
  // text only for small non-binary files (content-type is unreliable: .ts maps to video/mp2t); images and html render from the url
  const openFile = async (name: string, url: string) => {
    let text: string | null = null;
    if (!IMG.test(name) && !/\.html?$/i.test(name)) {
      const r = await fetch(url);
      if (+(r.headers.get("content-length") ?? 0) > 2e6) r.body?.cancel();
      else { const b = new Uint8Array(await r.arrayBuffer()); if (b.length <= 2e6 && !b.subarray(0, 8192).includes(0)) text = new TextDecoder().decode(b); }
    }
    setPreview({ name, url, text });
  };

  async function ask(task: string, forChat: string, resume = false) {  // forChat: the chat the question belongs to, maybe not the one on screen (queued). resume: attach to its running run
    streaming.current.add(forChat);
    setRunning(true); L.current.running = true;
    let got = false, fin = false;  // fin: the run sent its end (done, stopped or error)
    const items: Item[] = [];
    const push = (it: Item) => (items.push(it), it);
    let th: Item | undefined, text: Item | undefined, st = "", bud: Budget | undefined;  // current step's thinking block and text: the text is the answer unless a tool call follows it
    const upd = () => setLive({ chat: forChat, task, items: [...items], budget: bud });
    upd();
    const t0 = Date.now(), secs = () => Math.round((Date.now() - t0) / 1000);
    const timer = setInterval(() => setMsg(`working… ${secs()} s${st}`), 1000);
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
        case "meta": setMetrics({ model: e.model, n_ctx: e.n_ctx, steps: e.steps, step: 0, gen: 0, phase: "Starting", t0: Date.now() }); break;
        case "reasoning": th ??= push({ type: "reasoning", text: "", open: true }); th.text += e.text; setMetrics(m => m && { ...m, phase: "Thinking" }); break;
        case "content": text ??= push({ type: "content", text: "" }); text.text += e.text; setMetrics(m => m && { ...m, phase: "Responding" }); break;
        case "tool": { const { step } = e; if (text) text.type = "nar"; text = undefined; push(e); if (step != null) setMetrics(m => m && { ...m, step, phase: e.text.split(" ")[0] }); break; }  // a notice ("compacting context…") has no step
        case "confirm": push({ type: "confirm", id: e.id, text: e.text, options: e.options }); notify("● ", "Approval waiting: " + e.text.split("\n")[0]); break;
        case "approval": { const c = items.find(i => i.type === "confirm" && i.id === e.id); if (c) c.chosen = e.label; break; }  // also replayed after a reload: the card shows answered
        case "result": {  // under its call; the next listed call (if any) runs now
          call(e).out = e.text;
          const next = items.find(i => i.type === "tool" && i.step != null && i.out == null);
          setMetrics(m => m && { ...m, phase: next ? next.text.split(" ")[0] : "Thinking" });
          break;
        }
        case "nar": case "diff": case "inject": case "warn": push(e); if (e.type === "diff") setWrote(w => w + 1); break;  // checkpoint line, what a write changed, a message sent mid-run, a warning about the answer
        case "progress": setMetrics(m => m && (e.phase === "prompt"
          ? { ...m, ctx: e.ctx, n_ctx: e.n_ctx, frac: e.frac, phase: `Reading prompt ${Math.round(e.frac * 100)}%` }
          : { ...m, ctx: e.ctx, n_ctx: e.n_ctx, gen: e.gen, tps: e.tps, frac: undefined })); break;
        case "draft": call(e).draft = e.text; break;
        case "budget": bud = e; break;
        case "stats": st = ` · ${e.model}${e.prompt_tps != null ? ` · prompt ${e.prompt_tps} t/s` : ""} · gen ${e.gen_tps} t/s`; break;  // no prompt speed outside Local
        case "error": push({ type: "error", text: e.error }); setMsg("failed"); notify("✗ ", "Run failed: " + e.error); break;
        case "stopped": push({ type: "stopped", text: "" }); setMsg("stopped"); notify("", "Run stopped"); break;
        case "done":  // the saved answer replaces the live one
          if (e.chat === L.current.chat) setPairs(p => [...p, { id: e.turn, question: task, answer: e.answer, rating: 0, trace: e.trace, stats: e.stats }]);
          setLive(null); notify("✓ ", "Run finished");
          return setMsg(`done in ${secs()} s${st}`);
        default: { const x: never = e; throw new Error(`unknown event ${(x as any).type}`); }
      }
      upd();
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
      if (got && !fin) setMsg("connection lost: the server closed the stream before the run finished");  // e.g. the backend restarted mid-run
      if (!got && !resume) handle({ type: "error", error: "the run ended without a response (see etc/agent.log)" });
    } catch (err) {
      setMsg("connection lost: " + err);
    } finally {
      clearInterval(timer);
      streaming.current.delete(forChat);
      if (resume && !got) setLive(null);  // nothing to attach to: the run already finished and saved
      setRunning(false); L.current.running = false;
      const [q, ...rest] = L.current.queue;
      if (q) { setQueue(rest); ask(q.text, q.chat); } else refresh();
    }
  }

  const here = running && live?.chat === chat;  // the chat on screen is the one running: Stop, steer, Esc; other chats keep Run (queued)
  const submit = () => {  // Run / Stop button
    if (here) { setQueue([]); return post("/api/cancel", { chat }); }  // this chat's run; its handler then gets the "stopped" event
    const task = (drafts[chat] ?? "").trim();
    if (!task || (s?.health !== "ready" && task !== "/clear")) return;  // no model: no run (Enter lands here too)
    if (task === "/clear" && !armed.current) {
      const armMsg = "Press Enter again to clear this chat";
      armed.current = window.setTimeout(() => { disarm(); setMsg(m => m === armMsg ? "" : m); }, 3000);  // blank only our own prompt
      return setMsg(armMsg);
    }
    setDraft("");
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
  // global shortcuts: Ctrl+K search, Ctrl+L composer, Esc in the composer stops the run (unless Esc belongs to a popup, menu or dialog)
  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      const ta = document.querySelector<HTMLElement>(".box textarea");
      if (e.ctrlKey && e.key === "k") {
        e.preventDefault();
        if (collapsed) toggle();
        setTimeout(() => document.querySelector<HTMLElement>(".nav-search input")?.focus());
      } else if (e.ctrlKey && e.key === "l") { e.preventDefault(); ta?.focus(); }
      else if (e.key === "Escape" && here && !e.defaultPrevented && document.activeElement === ta && !document.querySelector("dialog[open],.menu:popover-open")) submit();
    };
    document.addEventListener("keydown", key);
    return () => document.removeEventListener("keydown", key);
  });
  const enter = () => {  // Enter during this chat's run steers it (lands at its next tool call); otherwise submit (which queues behind another chat's run)
    const text = (drafts[chat] ?? "").trim();
    if ((text === "/compact" || text === "/clear") && running) { setDraft(""); return setMsg("a run is active; stop it first"); }
    if (!here) return submit();
    if (!text) return;
    setDraft("");
    post("/api/steer", { chat, message: text });
  };

  if (!s) return <div className="app" role="status" style={{ alignItems: "center", justifyContent: "center", gap: ".625rem" }}><span className="spin" aria-hidden /><span className="muted">Connecting to the agent…</span></div>;
  return (
    <div className="app" ref={app} onPointerMove={onMove} onPointerLeave={onLeave}
      style={{ "--side": sideW && sideW + "rem", "--rail": railW && railW + "rem" } as CSSProperties}>
      <div className="glow" ref={glow} aria-hidden />
      <Sidebar s={s} chat={chat} drafts={drafts} queue={queue} liveChat={running ? live?.chat : undefined} collapsed={collapsed}
        onToggle={toggle} onOpen={pick(openChat)} onDelete={del} onSettings={() => { if (phone) setCollapsed(true); route ? closeSettings() : openSettings(); }} settingsOpen={!!route} refresh={refresh}
        projectOf={projectOf} onNewIn={pick(newChatIn)} ml={ml} onSaved={onSaved} />
      {!collapsed && <button className="resizer" type="button" aria-label="Resize sidebar" title="Drag to resize, double-click to reset" {...resizer("side", 14, 1)} />}
      {route && <Settings s={s} ml={ml} onSaved={onSaved} onSide={flip} sideOpen={!collapsed} />}
      <ViewTransition default="vt-swap"><Chat ml={ml} onSaved={onSaved} s={s} hidden={!!route} lanHost={lanHost} files={files} chat={chat} project={project} onProject={p => setProject(chat, p)} pairs={pairs} live={live?.chat === chat ? live : null} running={here} msg={running && !here ? "" : msg} think={think} onThink={setThink}
          draft={drafts[chat] ?? ""} onDraft={setDraft} onSubmit={submit} onEnter={enter} onAnswerNow={() => live && post("/api/steer", { chat: live.chat, answer_now: true })} choose={choose}
          queue={queue.filter(q => q.chat === chat)} onUnqueue={q => setQueue(queue.filter(x => x !== q))} onRetry={() => live && ask(live.task, live.chat)} onStartModel={startModel} onFile={openFile}
          metrics={running && live?.chat === chat ? metrics : null} onClear={clear} busy={busy}
          onUndo={(project, ref) => post("/api/undo", { chat, project, ref }).then(r => setMsg(r.text), (e: Error) => setMsg("undo failed: " + e.message))}
          sideOpen={!collapsed} onSide={flip} railOpen={rail} onRail={() => setRail(!rail)} /></ViewTransition>
      <button className="resizer" type="button" aria-label="Resize activity panel" title="Drag to resize, double-click to reset" {...resizer("rail", 16, -1)} />
      <RightPanel open={rail} idle={narrow && !rail} s={s} files={files} pairs={pairs} live={live?.chat === chat ? live : null} onFile={openFile} refresh={refresh} />
      <Tip />
      {open && <div className="scrim" onClick={close} />}
      {preview && <Preview {...preview} onClose={() => setPreview(null)} />}
    </div>
  );
}
