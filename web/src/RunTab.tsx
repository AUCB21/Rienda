import { memo, useCallback, useEffect, useMemo, useState } from "react";
import { base, get, nearStop, rootUrl, Budget, Live, Pair, Status } from "./api";
import { Bolt, File, Globe } from "./Dialog";
import { openLink } from "./md";
import { DiffNums } from "./ui";
import Memory from "./Memory";
import { hostsOf, touched, turnItems } from "./thread.ts";

// what the chat on screen has done so far: its saved turns plus the live run
type Next = Omit<Budget, "limit" | "n_ctx"> & { limit: number | null; n_ctx: number | null };  // /api/budget: what the next run starts with; null: the window isn't known without asking a provider
type Props = { s: Status; chat: string; think: boolean; pairs: Pair[]; live: Live | null; project: string | null; onFile: (name: string, url: string) => void };
const SERIES: Record<string, string> = { "Tool results": "var(--sand)", Agent: "var(--rose)" };
const tone = (k: string, i: number) => SERIES[k] ? { background: SERIES[k] } : { background: "var(--t-2)", opacity: 1 - i * .15 };  // neutral steps, sand for tool results and rose for the agent: never the accent

const sameProps = (a: Props, b: Props) =>
  a.chat === b.chat && a.think === b.think && a.pairs === b.pairs && a.live === b.live && a.project === b.project && a.onFile === b.onFile &&
  a.s.mode === b.s.mode && a.s.model === b.s.model && (a.s.health === "ready") === (b.s.health === "ready") && a.s.roots === b.s.roots && a.s.projects === b.s.projects;

export default memo(function RunTab({ s, chat, think, pairs, live, project, onFile }: Props) {
  // Saved turns' hosts/files are memoized independently so live SSE stream frames only scan live.items instead of re-scanning all past turns.
  const saved = useMemo(() => {
    const it = pairs.flatMap(turnItems);
    return { hosts: hostsOf(it), files: touched(it) };
  }, [pairs]);
  const liveItems = live?.items;
  const { hosts, files } = useMemo(() => {
    if (!liveItems || !liveItems.length) return saved;
    const lh = hostsOf(liveItems), lf = touched(liveItems);
    let hosts = saved.hosts;
    if (lh.size) {
      hosts = new Map(saved.hosts);
      for (const [k, v] of lh) if (!hosts.has(k)) hosts.set(k, v);
    }
    let files = saved.files;
    if (lf.size) {
      files = new Map(saved.files);
      for (const [p, f] of lf) {
        const prev = files.get(p);
        files.set(p, prev ? { adds: prev.adds + f.adds, dels: prev.dels + f.dels, gone: f.gone } : f);
      }
    }
    return { hosts, files };
  }, [saved, liveItems]);
  const [next, setNext] = useState<Next>(), [bErr, setBErr] = useState(""), [facts, setFacts] = useState(0);  // facts: bumped when the Memory card adds or removes one
  const onMemChange = useCallback(() => setFacts(n => n + 1), []);
  useEffect(() => {  // refetched when the chat, its project, Think, the mode or model, the saved turns (a run ended, /compact, /clear) or a fact changes
    let stale = false;
    get("/api/budget", { chat, project: project ?? "", think: String(think) }).then(b => stale || (setNext(b), setBErr("")), (e: Error) => stale || (setNext(undefined), setBErr(e.message)));
    return () => { stale = true; };
  }, [chat, project, think, s.mode, s.model, s.health === "ready", pairs.length, facts]);
  const lastSavedBudget = useMemo(() => {
    for (let i = pairs.length - 1; i >= 0; i--) if (pairs[i].stats?.budget) return pairs[i].stats!.budget;
    return undefined;
  }, [pairs]);
  const b: Next | undefined = live?.budget ?? next ?? lastSavedBudget, ahead = !live?.budget && b === next;  // ahead: before a run
  const g = live?.signals;
  const est = b?.exact === false ? "≈" : "";  // the turn was measured by an estimate (outside Local), whatever the mode is now
  const frac = b?.limit ? b.n / b.limit : 0, level = frac >= .9 ? " is-bad" : frac >= .7 ? " is-warn" : "";  // reddens as auto-compact (and a failing run) nears
  return <>
    {g && <section className={"panel ctx" + (nearStop(g) ? " is-bad" : "")}>
      <div className="hbar"><Bolt />Stop signals</div>
      <div className="kv"><span>Failure score</span><b>{g.fails} / {g.fail_limit}</b></div>
      <div className="meter" role="meter" aria-label="Failure score" aria-valuemin={0} aria-valuemax={g.fail_limit} aria-valuenow={g.fails}><i style={{ width: `${100 * g.fails / g.fail_limit}%` }} /></div>
      {g.max_calls != null && <div className="kv"><span>Tool calls</span><b>{g.calls} / {g.max_calls}</b></div>}
      {g.repeat && g.repeat.n >= 2 && <div className="kv"><span>Repeat guard</span><b>{g.repeat.name} · {g.repeat.n} of 3</b></div>}
    </section>}
    {bErr && <p className="tone-bad" role="alert">Could not read the context size: {bErr}</p>}
    {b && <section className={"panel ctx" + level}>
      <div className="hbar"><Bolt />Context{b.limit != null && <span className="push-end">{est}{Math.round(100 * frac)}%</span>}</div>
      {b.limit != null && <div className="meter" role="meter" aria-label="Context used before auto-compact" aria-valuemin={0} aria-valuemax={b.limit} aria-valuenow={b.n}>
        {Object.entries(b.parts).map(([k, v], i) => <i key={k} style={{ width: `${100 * v / b.limit!}%`, ...tone(k, i) }} />)}
      </div>}
      <ul className="legend">{Object.entries(b.parts).map(([k, v], i) => v > 0 && <li key={k} className="kv"><i style={tone(k, i)} />{k}<b>{v.toLocaleString()}</b></li>)}</ul>
      <p className="muted">{ahead && "Next run starts at "}{est}{b.n.toLocaleString()}{b.limit != null && ` / ${b.limit.toLocaleString()}`} tokens{b.limit != null && " · auto-compacts at 100%"}</p>
    </section>}
    {!!hosts.size && <section className="panel">
      <div className="hbar"><Globe />Sources</div>
      <ul className="rail-list" onClick={openLink}>
        {[...hosts].map(([h, u]) => <li key={h}><a className="mlink" href={u} target="_blank" rel="noopener noreferrer">{h}</a></li>)}
      </ul>
    </section>}
    {!!files.size && <section className="panel">
      <div className="hbar"><File />Files touched</div>
      <div className="files">{[...files].map(([p, f]) => {
        const r = f.gone ? undefined : rootUrl(p, s);
        const openName = r && (project && p.toLowerCase().startsWith(project.toLowerCase() + "/") ? p.slice(project.length + 1) : r[0]);
        return <div key={p} className="frow">
          {r ? <button className="ri mono file" title={p} onClick={() => onFile(openName!, r[1])}><File /><span className="file-n">{base(p)}</span></button>
            : <span className="ri mono file" title={p}><File /><span className="file-n">{base(p)}</span></span>}
          {f.gone ? <span className="diff-del">deleted</span> : (f.adds || f.dels) ? <DiffNums adds={f.adds} dels={f.dels} /> : <span className="muted">edited</span>}
        </div>;
      })}</div>
    </section>}
    <Memory project={project} fresh={live === null} onChange={onMemChange} />
  </>;
}, sameProps);
