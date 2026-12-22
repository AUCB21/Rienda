import { Button, DiffNums, IconButton, Tabs, useSlidingPill } from "./ui";
import { lazy, memo, Suspense, useEffect, useMemo, useRef, useState, type KeyboardEvent } from "react";
import { base, FileItem, get, Live, openOS, Pair, post, rootUrl, spillMsg, Status, searxState, useLaunch } from "./api";
import { LaunchBtn } from "./settings/ui";
import { esc } from "./highlight";
import { DiffView } from "./Chat";
import RunTab from "./RunTab";
import { scanChatFiles, turnItems } from "./thread";
import type { PaneTab } from "./FilePane";
import Dialog, { Bolt, Chevron, File, Globe, Lock, OpenOut, Terminal, Trash, X } from "./Dialog";

const FilePane = lazy(() => import("./FilePane"));
const FileTree = lazy(() => import("./FileTree"));

// the strip over the right column: Activity, then one closeable tab per open file (kept eager so RightPanel doesn't pull FilePane/FileView into the initial bundle)
function PaneTabs({ tabs, tab, onTab, onClose }: { tabs: PaneTab[]; tab: string; onTab: (url: string) => void; onClose: (url: string) => void }) {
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
  const del = (e: KeyboardEvent<HTMLDivElement>) => {
    if (e.key !== "Delete" || !tab) return;
    e.preventDefault(); onClose(tab);  // the focused tab is the selected one
    requestAnimationFrame(() => ref.current?.querySelector<HTMLElement>("[aria-selected=true]")?.focus());
  };
  return <div ref={ref} className="tabs ftabs" role="tablist" aria-label="Right panel" onKeyDown={e => { keys(e); del(e); }}>
    <button type="button" role="tab" aria-selected={tab === ""} tabIndex={tab === "" ? 0 : -1} className="tab" onClick={() => onTab("")}>Activity</button>
    {tabs.map(t => <button key={t.url} type="button" role="tab" aria-selected={tab === t.url} tabIndex={tab === t.url ? 0 : -1} className="tab ftab" title={`${t.name} (Delete closes it)`}
      onClick={() => onTab(t.url)} onAuxClick={e => { if (e.button === 1) { e.preventDefault(); onClose(t.url); } }}>
      <span className="ftab-t">{base(t.name)}</span>
      <span className="ftab-x" aria-hidden onClick={e => { e.stopPropagation(); onClose(t.url); }}><X className="ic-s" /></span>
    </button>)}
  </div>;
}

// llama.cpp tags lines with a level letter: " E " = error, " W " = warning
const paint = (l: string) => / E |error|failed/i.test(l) ? `<span class="tone-bad">${esc(l)}</span>` : / W /.test(l) ? `<span class="tone-warn">${esc(l)}</span>` : esc(l);

const TABS = ["Run", "Files", "Machine"] as const;
const TAB_ITEMS = TABS.map(t => [t, t] as const);
const gb = (mb: number) => (mb / 1024).toFixed(1);

export default memo(function RightPanel({ open, hidden, idle, tabs, fileTab, onTab, onClose, s, chat, think, files, pairs, live, project, onFile, refresh, onWrote }: { open: boolean; hidden: boolean; idle: boolean; tabs: PaneTab[]; fileTab: string; onTab: (url: string) => void; onClose: (url: string) => void; s: Status; chat: string; think: boolean; files: FileItem[]; pairs: Pair[]; live: Live | null; project: string | null; onFile: (name: string, url: string) => void; refresh: () => void; onWrote: () => void }) {
  const chatTitle = (id: string) => s.chats.find(c => c.id === id)?.title ?? "New chat";
  const [tab, setTab] = useState<typeof TABS[number]>(() => TABS.find(t => t === localStorage.getItem("railTab")) ?? "Run");
  const pick = (t: typeof TABS[number]) => { setTab(t); localStorage.setItem("railTab", t); };
  const panel = (t: typeof TABS[number]) => ({ role: "tabpanel", id: "rail-panel-" + t, "aria-labelledby": "rail-tab-" + t, className: "rail-panel", hidden: tab !== t });
  const g = s.gpu, local = s.mode === "local";  // the GPU card and the model terminal are llama-server's: Local only
  const sx = searxState(s, useLaunch(s, refresh));
  const [tree, setTree] = useState(() => localStorage.tree === "on");  // the pane's file tree
  useEffect(() => { localStorage.tree = tree ? "on" : "off"; }, [tree]);
  const [zoom, setZoom] = useState(false), [size, setSize] = useState(""), [shown, setShown] = useState<string>();  // shown: the file whose changes are open
  const [seenDiffs, setSeenDiffs] = useState<ReadonlySet<string>>(() => new Set());
  useEffect(() => { setShown(undefined); setSeenDiffs(new Set()); setZoom(false); }, [chat]);
  const ws = project ?? (s.roots.out + "/" + chat);
  const savedActivity = useMemo(() => scanChatFiles(pairs.flatMap(turnItems), ws), [pairs, ws]);
  const rawActivity = useMemo(() => [...(live?.items.length ? scanChatFiles(live.items, ws, savedActivity) : savedActivity).values()].reverse(), [savedActivity, live?.items, ws]);
  const secret = useMemo(() => new RegExp(`^(?:${s.secret})$`, "i"), [s.secret]);
  const byPath = useMemo(() => new Map(files.map(f => [f.path.toLowerCase(), f])), [files]);
  const activity = useMemo(() => {
    const wsLow = ws.toLowerCase() + "/", projLow = project ? project.toLowerCase() + "/" : "";
    return rawActivity.map(cf => {
      const key = cf.path.toLowerCase(), hit = byPath.get(key), path = hit?.path ?? cf.path;
      const r = rootUrl(path, s);
      const name = hit ? hit.name : path.toLowerCase().startsWith(wsLow) ? path.slice(wsLow.length) : r ? r[0] : path;
      const url = !cf.gone ? (hit ? hit.url : (!secret.test(base(path)) ? r?.[1] : undefined)) : undefined;
      const openName = hit ? hit.name : projLow && path.toLowerCase().startsWith(projLow) ? path.slice(projLow.length) : r?.[0] ?? name;
      return { ...cf, key, path, name, openName, url };
    });
  }, [rawActivity, byPath, ws, project, s.roots, s.projects, secret]);
  const [totAdds, totDels] = useMemo(() => activity.reduce(([a, d], f) => [a + f.adds, d + f.dels], [0, 0]), [activity]);
  const term = useRef<HTMLPreElement>(null), next = useRef(0);
  // model terminal: fetch only the bytes added to llama.log since last poll; follows the bottom unless you scrolled up
  useEffect(() => {
    if (!local) { next.current = 0; return; }  // no terminal outside Local; a fresh one reads the log from the start
    let dead = false, flying = false;
    const poll = async () => {
      if (dead || flying || document.hidden || idle || tab !== "Machine") return;  // nobody can see it; the next visible tick (or reopening the drawer or the tab) catches up
      flying = true;
      try {
        const r = await get("/api/log", { from: String(next.current) }), t = term.current;
        if (dead || !t) return;  // unmounted or mode left Local while the request was in flight
        const atBottom = t.scrollTop + t.clientHeight >= t.scrollHeight - 5;
        if (r.reset) t.innerHTML = "";
        if (r.text) t.insertAdjacentHTML("beforeend", r.text.split("\n").map(paint).join("\n"));
        next.current = r.next;
        if (atBottom) t.scrollTop = t.scrollHeight;
      } finally { flying = false; }
    };
    poll();
    const t = setInterval(poll, 1000);
    return () => { dead = true; clearInterval(t); };
  }, [idle, tab, local]);
  const sh = s.shots[chat], shot = `/api/shot?chat=${encodeURIComponent(chat)}&v=${sh?.v}`;  // the open chat's own browser
  const state = s.health.split(" ")[0];
  const cur = tabs.find(t => t.url === fileTab);  // the open file the column shows instead of the activity cards (they stay mounted, hidden)
  const [termState, termDot] = state === "ready" ? ["serving", "is-running"] : state === "loading" ? ["loading", "is-loading"] : ["idle", ""];
  return (
    <aside id="rail" aria-label="Activity" className={"rail" + (open ? " is-open" : "") + (cur ? " pane" : "")} hidden={hidden} tabIndex={-1} onAnimationEnd={e => e.target instanceof HTMLElement && e.target.matches("section.panel") && (e.target.dataset.seen = "")}>
      {tabs.length > 0 && <PaneTabs tabs={tabs} tab={fileTab} onTab={onTab} onClose={onClose} />}
      <div hidden={!!cur} style={{ display: "contents" }}>
      <Tabs id="rail" label="Activity" items={TAB_ITEMS} value={tab} onChange={pick} />

      <div {...panel("Run")}><RunTab s={s} chat={chat} think={think} pairs={pairs} live={live} project={project} onFile={onFile} /></div>

      <div {...panel("Machine")}>
      {local && <section className="panel">
        <div className="hbar"><Bolt />GPU{g.util != null && <span className="push-end">{g.util}%</span>}</div>
        {g.error && <p className="muted tone-bad" role="status">{g.error}</p>}
        {g.vram_total != null && <>
          <div className="kv"><span>VRAM</span><b>{gb(g.vram_used!)} / {gb(g.vram_total)} GB</b></div>
          <div className="meter" role="meter" aria-label="VRAM used" aria-valuemin={0} aria-valuemax={g.vram_total} aria-valuenow={g.vram_used!}><i style={{ width: `${100 * g.vram_used! / g.vram_total}%` }} /></div>
          <p className="muted">{g.model_vram == null ? "Model not running" : `Model in VRAM: ${gb(g.model_vram)} GB · in system RAM: ${gb(g.model_ram!)} GB`}</p>
          {g.spill && <p className="muted tone-warn">{spillMsg(s)}</p>}
        </>}
      </section>}

      {local && <section className="panel">
        <div className="hbar"><Terminal />Model terminal
          <span className="live push-end"><span className={termDot}><span className="dot" /></span>{termState}</span>
          <IconButton label="Clear terminal" onClick={() => term.current!.innerHTML = ""}><Trash className="ic-s" /></IconButton>
        </div>
        <pre className="code io inset term" ref={term} role="region" aria-label="Model terminal output" tabIndex={0} />
      </section>}

      <section className="panel">
        <div className="hbar"><Globe />Search engine
          <span className="live push-end"><span className={sx.busy ? "is-loading" : sx.up ? "is-running" : ""}><span className="dot" /></span>{sx.word}</span>
          <LaunchBtn label={sx.label} stop={sx.up} busy={sx.busy} onClick={sx.toggle} />
        </div>
        <p className={"muted" + (sx.err ? " tone-bad" : "")} role="status">{sx.err ? sx.err : sx.up ? "SearXNG answers web_search on this PC." : "SearXNG is stopped: web_search finds nothing until it starts."}</p>
      </section>

      <section className="panel">
        <div className="hbar"><Globe />Browser
          {!!sh?.v && <span className="live push-end"><span className="is-running"><span className="dot" /></span>Playwright</span>}
        </div>
        {sh?.v ? <div className="panel inset bframe">
          <div className="urlbar"><Lock /><a href={sh.url} target="_blank" rel="noopener noreferrer">{sh.url}</a></div>
          <button type="button" className="shot-btn" aria-label="Enlarge agent browser" onClick={() => setZoom(true)}><img className="shot" src={shot} alt="" /></button>
        </div> : <div className="empty">
          <span className="ring"><Globe /></span><div><b>No browsing yet</b><span>A live preview opens here when the agent visits a page.</span></div>
        </div>}
        {!sh?.v && sh?.url && <p className="empty mono" style={{ overflowWrap: "anywhere" }}><a href={sh.url} target="_blank" rel="noopener noreferrer">{sh.url}</a></p>}
      </section>

      {s.servers.length + s.subagents.length > 0 && <section className="panel">
        <div className="hbar"><Bolt />Processes</div>
        <div className="files">
          {s.subagents.map(a => (
            <div key={"a" + a.id} className="model is-running" title={[a.task, ...a.files].join("\n")}>
              <span className="dot" aria-hidden="true" />
              <span className="model-name">{a.task.split("\n")[0]}<span className="muted" style={{ display: "block" }}>{chatTitle(a.chat)} · subagent {a.id}</span></span>
              <Button size="s" variant="danger" aria-label={`Stop subagent ${a.id}`} onClick={async () => { await post("/api/subagent/stop", { id: a.id }); refresh(); }}>Stop</Button>
            </div>
          ))}
          {s.servers.map(v => (
            <div key={v.id} className={"model" + (v.running ? " is-running" : "")} title={`${v.command}\n${v.cwd}`}>
              <span className="dot" aria-hidden="true" />
              <span className="model-name">{v.command}<span className="muted" style={{ display: "block" }}>{chatTitle(v.chat)} · {v.running ? "running" : "exited"}</span></span>
              <Button size="s" variant="danger" aria-label={`Stop ${v.command}`} onClick={async () => { await post("/api/server/stop", { id: v.id }); refresh(); }}>Stop</Button>
            </div>
          ))}
        </div>
      </section>}
      </div>

      <div {...panel("Files")}>
      <section className="panel">
        <div className="hbar"><File />Files in this chat{!!activity.length && <span className="push-end">{activity.length}</span>}{(totAdds > 0 || totDels > 0) && <DiffNums adds={totAdds} dels={totDels} />}</div>
        <div className="files">
          {activity.map(f => {
            const hasDiff = f.diffs.length > 0, o = hasDiff && shown === f.key;
            const label = <><File /><span className="file-n">{base(f.name)}{f.name.includes("/") && <span className="file-d"> {f.name.slice(0, f.name.lastIndexOf("/"))}</span>}</span></>;
            return <div key={f.key} className={o ? "is-open" : ""}>
              <div className="frow">
                {f.url ? <button className="ri mono file" title={f.path} onClick={() => onFile(f.openName, f.url!)}>{label}</button>
                  : <span className="ri mono file" title={f.path}>{label}</span>}
                {f.gone ? <span className="diff-del">deleted</span>
                  : f.edited ? ((f.adds || f.dels) ? <DiffNums adds={f.adds} dels={f.dels} /> : <span className="muted">edited</span>)
                  : <span className="muted">read</span>}
                {f.url && <IconButton label={`Open ${f.name} with the default app`} onClick={() => openOS(f.url!)}><OpenOut className="ic-s" /></IconButton>}
                {hasDiff && <IconButton label={`Show changes in ${f.name}`} aria-expanded={o} onClick={() => { if (!o && !seenDiffs.has(f.key)) setSeenDiffs(s => new Set(s).add(f.key)); setShown(o ? undefined : f.key); }}><Chevron className="chev" /></IconButton>}
              </div>
              {hasDiff && <div className="acc"><div className="acc-in" inert={!o}>{(o || seenDiffs.has(f.key)) && f.diffs.map((d, i) => <DiffView key={i} text={d} path={f.name} />)}</div></div>}
            </div>;
          })}
          {!activity.length && <p className="empty">No file activity in this chat yet.</p>}
        </div>
      </section>
      </div>
      </div>
      {!!tabs.length && <div className="pane-body" hidden={!cur}>
        <Suspense fallback={null}>
          {tree && <FileTree key={chat + ":" + (project ?? "")} project={project ?? ""} rev={files} current={fileTab} onFile={onFile} />}
          {cur && <FilePane key={cur.url} {...cur} rev={files} roots={s.roots} project={project} chat={chat} tree={tree} onTree={setTree} canComment={project == null || s.projects.some(p => p.path === project && p.writable)} onWrote={onWrote} />}
        </Suspense>
      </div>}

      {zoom && sh?.v && <Dialog label="Agent browser" className="lightbox" onClose={() => setZoom(false)}>{close => <>
        <img src={shot} alt="Agent browser" onClick={close} onLoad={e => setSize(`${e.currentTarget.naturalWidth}×${e.currentTarget.naturalHeight}`)} />
        <p className="lb-cap">Agent browser{size && ` · ${size}`}</p>
        <IconButton floating label="Close" onClick={close}><X /></IconButton>
      </>}</Dialog>}
    </aside>
  );
});
