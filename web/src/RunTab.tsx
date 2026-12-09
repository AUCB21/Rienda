import { useEffect, useMemo, useState } from "react";
import { base, get, nearStop, Budget, Item, Live, Pair, Status } from "./api";
import { Bolt, File, Globe } from "./Dialog";
import { openLink } from "./md";
import { DiffNums } from "./ui";
import Memory from "./Memory";
import { hostsOf, rootUrl, trace } from "./Chat";
import { isDelete, patchPath, patchStat } from "./patch.ts";

// what the chat on screen has done so far: its saved turns plus the live run
type Next = Omit<Budget, "limit" | "n_ctx"> & { limit: number | null; n_ctx: number | null };  // /api/budget: what the next run starts with; null: the window isn't known without asking a provider
export default function RunTab({ s, chat, think, pairs, live, project, onFile }: { s: Status; chat: string; think: boolean; pairs: Pair[]; live: Live | null; project: string | null; onFile: (name: string, url: string) => void }) {
  const items = useMemo(() => [...pairs.flatMap(trace), ...(live?.items ?? [])], [pairs, live]);
  const hosts = hostsOf(items);
  const files = new Map<string, { adds: number; dels: number; gone: boolean }>();  // path -> its changes over the chat
  for (const it of items) if (it.type === "diff") {
    const p = patchPath(it.text), [a, d] = patchStat(it.text), f = files.get(p);
    files.set(p, { adds: (f?.adds ?? 0) + a, dels: (f?.dels ?? 0) + d, gone: isDelete(it.text) });
  }
  const [next, setNext] = useState<Next>(), [facts, setFacts] = useState(0);  // facts: bumped when the Memory card adds or removes one
  useEffect(() => {  // refetched when the chat, its project, Think, the mode or model, the saved turns (a run ended, /compact, /clear) or a fact changes
    let stale = false;
    get(`/api/budget?chat=${encodeURIComponent(chat)}&project=${encodeURIComponent(project ?? "")}&think=${think}`).then(b => stale || setNext(b), () => stale || setNext(undefined));
    return () => { stale = true; };
  }, [chat, project, think, s.mode, s.model, s.health === "ready", pairs.length, facts]);
  const b: Next | undefined = live?.budget ?? next ?? [...pairs].reverse().find(p => p.stats?.budget)?.stats?.budget, ahead = !live?.budget && b === next;  // ahead: before a run
  const g = live?.signals;
  const est = b?.exact === false ? "≈" : "";  // the turn was measured by an estimate (outside Local), whatever the mode is now
  const frac = b?.limit ? b.n / b.limit : 0, level = frac >= .9 ? " is-bad" : frac >= .7 ? " is-warn" : "";  // reddens as auto-compact (and a failing run) nears
  const SERIES: Record<string, string> = { "Tool results": "var(--sand)", Agent: "var(--rose)" }, tone = (k: string, i: number) => SERIES[k] ? { background: SERIES[k] } : { background: "var(--t-2)", opacity: 1 - i * .15 };  // neutral steps, sand for tool results and rose for the agent: never the accent
  return <>
    {g && <section className={"panel ctx" + (nearStop(g) ? " is-bad" : "")}>
      <div className="hbar"><Bolt />Stop signals</div>
      <div className="kv"><span>Failure score</span><b>{g.fails} / {g.fail_limit}</b></div>
      <div className="meter" role="meter" aria-label="Failure score" aria-valuemin={0} aria-valuemax={g.fail_limit} aria-valuenow={g.fails}><i style={{ width: `${100 * g.fails / g.fail_limit}%` }} /></div>
      {g.max_calls != null && <div className="kv"><span>Tool calls</span><b>{g.calls} / {g.max_calls}</b></div>}
      {g.repeat && g.repeat.n >= 2 && <div className="kv"><span>Repeat guard</span><b>{g.repeat.name} · {g.repeat.n} of 3</b></div>}
    </section>}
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
        const r = !f.gone && rootUrl(p, s.roots);
        return <div key={p} className="frow">
          {r ? <button className="ri mono file" title={p} onClick={() => onFile(...r)}><File /><span className="file-n">{base(p)}</span></button>
            : <span className="ri mono file" title={p}><File /><span className="file-n">{base(p)}</span></span>}
          {f.gone ? <span className="diff-del">deleted</span> : <DiffNums adds={f.adds} dels={f.dels} />}
        </div>;
      })}</div>
    </section>}
    <Memory project={project} fresh={live === null} onChange={() => setFacts(n => n + 1)} />
  </>;
}
