import { useEffect, useState } from "react";
import { get, openOS } from "../api";
import { OpenOut } from "../Dialog";
import { IconButton } from "../ui";
import { Row, Sec } from "./ui";

type Page = { url: string; chats: number; last: string };
const ago = (iso: string) => { const d = Math.floor((Date.now() - Date.parse(iso)) / 864e5); return d < 1 ? "today" : d === 1 ? "yesterday" : `${d} d ago`; };
const host = (u: string) => URL.canParse(u) ? new URL(u).host : u;
const path = (u: string) => URL.canParse(u) ? new URL(u).href.slice(new URL(u).origin.length) || "/" : u;
const n = (k: number, w: string) => `${k} ${w}${k === 1 ? "" : "s"}`;

// S11 (R-D24): the pages the agent has read before, from fetch_page's cache across chats, grouped by site: addresses and dates only, never the text. Open shows one in the default browser (/api/open)
export default function Sources() {
  const [d, setD] = useState<{ days: number; pages: Page[] }>(), [err, setErr] = useState("");
  useEffect(() => { get("/api/sources").then(setD, (e: Error) => setErr(e.message)); }, []);
  const sites = new Map<string, Page[]>();
  for (const p of d?.pages ?? []) sites.set(host(p.url), [...sites.get(host(p.url)) ?? [], p]);  // newest read first, so the sites are too
  return <Sec name="Sources">
    <div className="muted">Pages the agent has read before, kept for {d?.days ?? "…"} days. Only the address and when it was read are listed here, never the page text.</div>
    {err && <div className="tone-bad" role="alert">Could not load the sources: {err}</div>}
    {d && !d.pages.length && <div className="muted">No pages read yet.</div>}
    {[...sites].map(([h, ps]) => <div key={h} className="field">
      <b className="rule-path mono">{h}</b>
      <div className="muted">{n(ps.length, "page")} · read {ago(ps[0].last)}</div>
      <div className="rules">{ps.map(p => <Row key={p.url} title={<span className="rule-path mono">{path(p.url)}</span>} desc={`${n(p.chats, "chat")} · ${ago(p.last)}`}>
        <IconButton label={"Open " + p.url} title="Open in your browser" onClick={() => openOS(p.url)}><OpenOut /></IconButton></Row>)}</div>
    </div>)}
  </Sec>;
}
