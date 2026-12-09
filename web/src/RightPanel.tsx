import { Button, DiffNums, IconButton, Tabs } from "./ui";
import { memo, useEffect, useRef, useState } from "react";
import { base, FileItem, get, Live, openOS, Pair, post, spillMsg, Status, useLaunch } from "./api";
import { LaunchBtn } from "./settings/ui";
import { esc } from "./md";
import { DiffView } from "./Chat";
import RunTab from "./RunTab";
import FilePane, { PaneTab, PaneTabs } from "./FilePane";
import FileTree from "./FileTree";
import Dialog, { Bolt, Chevron, File, Globe, Lock, OpenOut, Terminal, Trash, X } from "./Dialog";

// llama.cpp tags lines with a level letter: " E " = error, " W " = warning
const paint = (l: string) => / E |error|failed/i.test(l) ? `<span class="tone-bad">${esc(l)}</span>` : / W /.test(l) ? `<span class="tone-warn">${esc(l)}</span>` : esc(l);

const TABS = ["Run", "Files", "Machine"] as const;
const gb = (mb: number) => (mb / 1024).toFixed(1);

export default memo(function RightPanel({ open, hidden, idle, tabs, fileTab, onTab, onClose, s, chat, think, files, pairs, live, project, onFile, refresh, onWrote }: { open: boolean; hidden: boolean; idle: boolean; tabs: PaneTab[]; fileTab: string; onTab: (url: string) => void; onClose: (url: string) => void; s: Status; chat: string; think: boolean; files: FileItem[]; pairs: Pair[]; live: Live | null; project: string | null; onFile: (name: string, url: string) => void; refresh: () => void; onWrote: () => void }) {
  const [tab, setTab] = useState<typeof TABS[number]>(() => TABS.find(t => t === localStorage.getItem("railTab")) ?? "Run");
  const pick = (t: typeof TABS[number]) => { setTab(t); localStorage.setItem("railTab", t); };
  const panel = (t: typeof TABS[number]) => ({ role: "tabpanel", id: "rail-panel-" + t, "aria-labelledby": "rail-tab-" + t, className: "rail-panel", hidden: tab !== t });
  const g = s.gpu, local = s.mode === "local";  // the GPU card and the model terminal are llama-server's: Local only
  const launch = useLaunch(s, refresh), sx = { up: s.searxng === "up", busy: !!launch.pend?.startsWith("sx:") };
  const [tree, setTree] = useState(() => localStorage.tree === "on");  // the pane's file tree
  useEffect(() => { localStorage.tree = tree ? "on" : "off"; }, [tree]);
  const [zoom, setZoom] = useState(false), [size, setSize] = useState(""), [shown, setShown] = useState<string>();  // shown: the file whose changes are open
  const term = useRef<HTMLPreElement>(null), next = useRef(0);
  // model terminal: fetch only the bytes added to llama.log since last poll; follows the bottom unless you scrolled up
  useEffect(() => {
    const poll = async () => {
      if (document.hidden || idle || tab !== "Machine") return;  // nobody can see it; the next visible tick (or reopening the drawer or the tab) catches up
      const r = await get(`/api/log?from=${next.current}`), t = term.current;
      if (!t) return;  // the mode left Local while the request was in flight
      const atBottom = t.scrollTop + t.clientHeight >= t.scrollHeight - 5;
      if (r.reset) t.innerHTML = "";
      if (r.text) t.insertAdjacentHTML("beforeend", r.text.split("\n").map(paint).join("\n"));
      next.current = r.next;
      if (atBottom) t.scrollTop = t.scrollHeight;
    };
    if (!local) { next.current = 0; return; }  // no terminal outside Local; a fresh one reads the log from the start
    poll();
    const t = setInterval(poll, 1000);
    return () => clearInterval(t);
  }, [idle, tab, local]);
  const shot = `/api/shot?v=${s.shot}`;
  const state = s.health.split(" ")[0];
  const cur = tabs.find(t => t.url === fileTab);  // the open file the column shows instead of the activity cards (they stay mounted, hidden)
  const [termState, termDot] = state === "ready" ? ["serving", "is-running"] : state === "loading" ? ["loading", "is-loading"] : ["idle", ""];
  return (
    <aside id="rail" aria-label="Activity" className={"rail" + (open ? " is-open" : "") + (cur ? " pane" : "")} hidden={hidden} tabIndex={-1} onAnimationEnd={e => e.target instanceof HTMLElement && e.target.matches("section.panel") && (e.target.dataset.seen = "")}>
      {tabs.length > 0 && <PaneTabs tabs={tabs} tab={fileTab} onTab={onTab} onClose={onClose} />}
      <div hidden={!!cur} style={{ display: "contents" }}>
      <Tabs id="rail" label="Activity" items={TABS.map(t => [t, t] as const)} value={tab} onChange={pick} />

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
          <span className="live push-end"><span className={sx.busy ? "is-loading" : sx.up ? "is-running" : ""}><span className="dot" /></span>{sx.busy ? (sx.up ? "stopping" : "starting") : sx.up ? "up" : "stopped"}</span>
          <LaunchBtn label={sx.up ? "Stop search engine" : "Start search engine"} stop={sx.up} busy={sx.busy} onClick={() => launch.searx(!sx.up)} />
        </div>
        <p className={"muted" + (launch.errKey.startsWith("sx:") && launch.err ? " tone-bad" : "")} role="status">{launch.errKey.startsWith("sx:") && launch.err ? launch.err : sx.up ? "SearXNG answers web_search on this PC." : "SearXNG is stopped: web_search finds nothing until it starts."}</p>
      </section>

      <section className="panel">
        <div className="hbar"><Globe />Browser
          {!!s.shot && <span className="live push-end"><span className="is-running"><span className="dot" /></span>Playwright</span>}
        </div>
        {s.shot ? <div className="panel inset bframe">
          <div className="urlbar"><Lock /><a href={s.url} target="_blank" rel="noopener noreferrer">{s.url}</a></div>
          <button type="button" className="shot-btn" aria-label="Enlarge agent browser" onClick={() => setZoom(true)}><img className="shot" src={shot} alt="" /></button>
        </div> : <div className="empty">
          <span className="ring"><Globe /></span><div><b>No browsing yet</b><span>A live preview opens here when the agent visits a page.</span></div>
        </div>}
        {!s.shot && s.url && <p className="empty mono" style={{ overflowWrap: "anywhere" }}><a href={s.url} target="_blank" rel="noopener noreferrer">{s.url}</a></p>}
      </section>

      {s.servers.length > 0 && <section className="panel">
        <div className="hbar"><Bolt />Servers</div>
        <div className="files">
          {s.servers.map(v => (
            <div key={v.id} className={"model" + (v.running ? " is-running" : "")} title={`${v.cwd} · ${v.running ? "running" : "exited"}`}>
              <span className="dot" aria-hidden="true" />
              <span className="model-name">{v.command}<span className="muted" style={{ display: "block" }}>{base(v.cwd)} · {v.running ? "running" : "exited"}</span></span>
              <Button size="s" variant="danger" onClick={async () => { await post("/api/server/stop", { id: v.id }); refresh(); }}>Stop</Button>
            </div>
          ))}
        </div>
      </section>}
      </div>

      <div {...panel("Files")}>
      <section className="panel">
        <div className="hbar"><File />Recent files</div>
        <div className="files">
          {files.slice(0, 10).map(f => {
            const o = shown === f.path;
            return <div key={f.path} className={o ? "is-open" : ""}>
              <div className="frow">
                <button className="ri mono file" title={f.name} onClick={() => onFile(f.name, f.url)}><File /><span className="file-n">{base(f.name)}{f.name.includes("/") && <span className="file-d"> {f.name.slice(0, f.name.lastIndexOf("/"))}</span>}</span></button>
                <IconButton label={`Open ${f.name} with the default app`} onClick={() => openOS(f.url)}><OpenOut className="ic-s" /></IconButton>
                {f.diff != null && <>
                  <DiffNums adds={f.adds} dels={f.dels} />
                  <IconButton label={`Show changes in ${f.name}`} aria-expanded={o} onClick={() => setShown(o ? undefined : f.path)}><Chevron className="chev" /></IconButton>
                </>}
              </div>
              {f.diff != null && <div className="acc"><div className="acc-in" inert={!o}><DiffView text={f.diff} path={f.name} /></div></div>}
            </div>;
          })}
          {!files.length && <p className="empty">No files in this folder yet.</p>}
        </div>
      </section>
      </div>
      </div>
      {!!tabs.length && <div className="pane-body" hidden={!cur}>
        {tree && <FileTree key={project ?? ""} project={project ?? ""} rev={files} current={fileTab} onFile={onFile} />}
        {cur && <FilePane key={cur.url} {...cur} rev={files} roots={s.roots} project={project} chat={chat} tree={tree} onTree={setTree} canComment={project == null || s.projects.some(p => p.path === project && p.writable)} onWrote={onWrote} />}
      </div>}

      {zoom && <Dialog label="Agent browser" className="lightbox" onClose={() => setZoom(false)}>{close => <>
        <img src={shot} alt="Agent browser" onClick={close} onLoad={e => setSize(`${e.currentTarget.naturalWidth}×${e.currentTarget.naturalHeight}`)} />
        <p className="lb-cap">Agent browser{size && ` · ${size}`}</p>
        <IconButton floating label="Close" onClick={close}><X /></IconButton>
      </>}</Dialog>}
    </aside>
  );
});
