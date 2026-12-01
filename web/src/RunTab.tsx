import { useMemo } from "react";
import { base, Item, Live, Pair, Status } from "./api";
import { Bolt, Check, File, Globe, Terminal } from "./Dialog";
import { openLink } from "./md";
import { diffPath, diffStat, dur, isStep, readUrl, rootUrl, split, trace } from "./Chat";

const query = (t: Item) => {  // a call cut at 200 chars has no closing quote: skipped
  const q = t.type === "tool" ? /^web_search .*?"query":\s*("(?:[^"\\]|\\.)*")/s.exec(t.text)?.[1] : undefined;
  return q && (JSON.parse(q) as string);
};
const count = (xs: string[]) => [...xs.reduce((m, x) => m.set(x, (m.get(x) ?? 0) + 1), new Map<string, number>())].sort((a, b) => b[1] - a[1]);

// what the chat on screen has done so far: its saved turns plus the live run
export default function RunTab({ s, pairs, live, onFile }: { s: Status; pairs: Pair[]; live: Live | null; onFile: (name: string, url: string) => void }) {
  const items = useMemo(() => [...pairs.flatMap(trace), ...(live?.items ?? [])], [pairs, live]);
  const tools = count(items.filter(isStep).map(it => split(it.text)[0]));
  const urls = [...new Set(items.map(readUrl).filter(Boolean))] as string[], queries = [...new Set(items.map(query).filter(Boolean))] as string[];
  const files = new Map<string, { adds: number; dels: number; gone: boolean }>();  // path -> its changes over the chat
  for (const it of items) if (it.type === "diff") {
    const p = diffPath(it), [a, d] = diffStat(it.text), f = files.get(p);
    files.set(p, { adds: (f?.adds ?? 0) + a, dels: (f?.dels ?? 0) + d, gone: it.text.startsWith("deleted ") });
  }
  const done = pairs.filter(p => p.stats?.model), st = done[done.length - 1]?.stats, b = live?.budget ?? [...pairs].reverse().find(p => p.stats?.budget)?.stats?.budget;
  if (!b && !tools.length && !urls.length && !queries.length && !files.size && !st) return <p className="vempty">Nothing yet: context use, tools, sources and files show up here once the agent works in this chat.</p>;
  const est = b?.exact === false ? "≈" : "";  // the turn was measured by an estimate (outside Local), whatever the mode is now
  const frac = b ? b.n / b.limit : 0, level = frac >= .9 ? " is-bad" : frac >= .7 ? " is-warn" : "";  // reddens as auto-compact (and a failing run) nears
  const top = b ? Math.max(...Object.values(b.parts)) : 0, tone = (v: number, i: number) => v === top ? {} : { background: "var(--ink2)", opacity: 1 - i * .15 };  // the biggest part keeps the status color, the rest are grey steps
  const last = done.length ? trace(done[done.length - 1]).filter(isStep).length : 0;
  return <>
    {b && <section className={"card ctx" + level}>
      <div className="card-h"><Bolt />Context<span className="ml">{est}{Math.round(100 * frac)}%</span></div>
      <div className="meter" role="meter" aria-label="Context used before auto-compact" aria-valuemin={0} aria-valuemax={b.limit} aria-valuenow={b.n}>
        {Object.values(b.parts).map((v, i) => <i key={i} style={{ width: `${100 * v / b.limit}%`, ...tone(v, i) }} />)}
      </div>
      <ul className="legend">{Object.entries(b.parts).map(([k, v], i) => v > 0 && <li key={k}><i style={tone(v, i)} />{k}<b>{v.toLocaleString()}</b></li>)}</ul>
      <p className="rp-note">{est}{b.n.toLocaleString()} / {b.limit.toLocaleString()} tokens · auto-compacts at 100%</p>
    </section>}
    {!!tools.length && <section className="card">
      <div className="card-h"><Terminal />Tools used</div>
      <div className="kvs">{tools.map(([n, c]) => <div key={n} className="kv"><span className="mono">{n}</span><b>×{c}</b></div>)}</div>
    </section>}
    {!!(urls.length || queries.length) && <section className="card">
      <div className="card-h"><Globe />Sources</div>
      <ul className="rp-list" onClick={openLink}>
        {urls.map(u => <li key={u}><a className="mlink" href={u} target="_blank" rel="noopener noreferrer">{u}</a></li>)}
        {queries.map(q => <li key={q} className="muted">search: {q}</li>)}
      </ul>
    </section>}
    {!!files.size && <section className="card">
      <div className="card-h"><File />Files touched</div>
      <div className="files">{[...files].map(([p, f]) => {
        const r = !f.gone && rootUrl(p, s.roots);
        return <div key={p} className="frow">
          {r ? <button className="file" title={p} onClick={() => onFile(...r)}><File /><span className="file-n">{base(p)}</span></button>
            : <span className="file" title={p}><File /><span className="file-n">{base(p)}</span></span>}
          {f.gone ? <span className="n-del">deleted</span> : <>{!!f.adds && <span className="n-add">+{f.adds}</span>}{!!f.dels && <span className="n-del">-{f.dels}</span>}</>}
        </div>;
      })}</div>
    </section>}
    {st && <section className="card">
      <div className="card-h"><Check />Last turn</div>
      <div className="kvs">{([["Model", st.model], ["Tool calls", last], ["Prompt", st.prompt_tps != null && `${st.prompt_tps} t/s`], ["Generation", `${st.gen_tps} t/s`], ["Duration", dur(st.seconds)]] as const).filter(([, v]) => v !== false).map(([k, v]) =>  // no prompt speed outside Local
        <div key={k} className="kv"><span>{k}</span><b>{v}</b></div>)}</div>
    </section>}
  </>;
}
