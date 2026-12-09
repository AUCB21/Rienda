import { useEffect, useRef, useState } from "react";
import { get, ModelList, post, Status, useLaunch } from "../api";
import { Button, IconButton, useSlidingPill } from "../ui";
import { ArrowLeft, Sidebar as SidebarIcon } from "../Dialog";
import { closePage, go, restoreFocus, settingsRoute, useHash } from "../route";
import { Data, P } from "./ui";
import Advanced from "./Advanced";
import Find from "./Find";
import General from "./General";
import Limits from "./Limits";
import Model from "./Model";
import Permissions from "./Permissions";
import Providers from "./Providers";
import Runs from "../Runs";
import Search from "./Search";

const PAGES = [["general", "General"], ["model", "Model"], ["providers", "Providers"], ["search", "Search"], ["permissions", "Permissions"], ["limits", "Agent limits"], ["advanced", "Advanced"], ["runs", "Runs"]] as const;

// the full page that replaces the chat column at #settings/<page>[/<anchor>]; the sidebar stays
// the page links; a component of its own because Find swaps them out while a search shows results, and the sliding pill needs the nav mounted to measure
function PageNav({ pages, cur }: { pages: readonly (readonly string[])[]; cur: string }) {
  const ref = useRef<HTMLElement>(null);
  useSlidingPill(ref, cur);
  return <nav ref={ref} className="snav" aria-label="Settings pages">
    {pages.map(([k, label]) => <a key={k} className="ri" href={"#settings/" + k} aria-current={k === cur ? "page" : undefined} onClick={e => { e.preventDefault(); go(k); }}>{label}</a>)}
  </nav>;
}

export default function Settings({ s, ml, onSaved, refresh, onTurn, onSide, sideOpen }: { s: Status; ml?: ModelList; onSaved: () => void; refresh: () => void; onTurn: (chat: string, turn: number | null) => void; onSide: () => void; sideOpen: boolean }) {
  const route = settingsRoute(useHash());
  const [id, at] = route ?? [];
  const [d, setD] = useState<Data>();
  const [err, setErr] = useState({ k: "", m: "" });  // the last error and the control (key) that caused it
  const [note, setNote] = useState("");  // "Saved", for screen readers
  const [target, setTarget] = useState<{ page: string; title: string }>();  // a search result to show once its page is up
  const launch = useLaunch(s, refresh);
  const h1 = useRef<HTMLHeadingElement>(null);
  const load = () => get("/api/settings").then((x: Data) => setD(x));
  useEffect(() => {  // focus moves to the heading on open and back to the Settings button on close; Esc closes unless it belongs to a field, dialog, menu or drawer
    load();
    h1.current!.focus();
    const esc = (e: KeyboardEvent) => {
      if (e.key === "Escape" && !e.defaultPrevented && !(e.target as Element).closest("input,textarea,select") && !document.querySelector("dialog[open],.menu:popover-open,.scrim:not([hidden])")) closePage();
    };
    addEventListener("keydown", esc);
    return () => { removeEventListener("keydown", esc); restoreFocus(document.querySelector<HTMLElement>('.side button[aria-label="Settings"]')); };
  }, []);
  const mode = d?.agent.mode ?? s.mode;
  const pages = PAGES.filter(([k]) => mode !== "remote" || k !== "limits");  // the small-model limits don't apply to Remote
  const cur = pages.find(([k]) => k === id)?.[0] ?? pages[0][0];
  useEffect(() => { if (route && cur !== id) go(cur); }, [cur, id]);  // an unknown or hidden page (reload in Remote at #settings/limits). Not once the hash has left Settings: this component renders once more with the new hash before it unmounts, and go() would write #settings/general back

  useEffect(() => { if (at) setTarget({ page: cur, title: decodeURIComponent(at) }); }, [cur, at]);  // #settings/<page>/<row title>: a palette result or a typed link
  const pick = (page: string, title: string) => { if (page === cur || go(page)) setTarget({ page, title }); };

  const save = async (k: string, body: object) => {  // the server answers {ok} or {error}; true when saved
    const r = await post("/api/settings", body).catch((x: Error) => ({ ok: false, error: x.message }));  // a refused value (400) shows inline
    setErr({ k, m: r.error ?? "" });
    if (r.ok) { await load(); onSaved(); setNote(n => n === "Saved" ? "Saved." : "Saved"); }
    return !!r.ok;
  };
  const sa = (k: string, v: unknown) => save(k, { agent: { [k]: v } });
  const p: P | undefined = d && {
    d, a: d.agent, df: d.defaults, s, ml, launch, save, sa,
    e: k => err.k === k ? err.m || undefined : undefined,
    reset: k => JSON.stringify(d.agent[k]) !== JSON.stringify(d.defaults[k]) ? () => sa(k, d.defaults[k]) : undefined,
    clear: () => setErr({ k: "", m: "" }),
    reload: async () => { await load(); onSaved(); },
  };
  const page = p && { general: <General p={p} />, model: <Model p={p} />, providers: <Providers p={p} />, search: <Search p={p} />, permissions: <Permissions p={p} />,
    limits: <Limits p={p} />, advanced: <Advanced p={p} />, runs: <Runs s={s} onTurn={onTurn} /> }[cur];
  useEffect(() => {  // a picked search result: scroll to its row, focus its control, flash it
    if (!target || !p || target.page !== cur) return;
    setTarget(undefined);
    const sug = target.title === "Suggested values" && document.querySelector<HTMLElement>(".spane [data-suggested]");  // a dialog, not a row: open it
    if (sug) return sug.click();  // not on the page (Remote hides Limits): logged below like any missing row
    const b = [...document.querySelectorAll<HTMLElement>(".spane b, .spane legend")].find(x => x.textContent?.replace(/ \*$/, "") === target.title);
    const row = b?.closest<HTMLElement>(".item, .num-field, fieldset");
    if (!b || !row) return console.error("Settings search: no row titled " + target.title);
    const mark = b.tagName === "LEGEND" ? b : row, ctl = row.querySelector<HTMLElement>("input, textarea, select, button:not(.reset), [role=radio]");
    mark.scrollIntoView({ block: "center" });
    if (!ctl) b.tabIndex = -1;
    (ctl ?? b).focus({ preventScroll: true });
    mark.classList.add("flash");
    mark.addEventListener("animationend", () => mark.classList.remove("flash"), { once: true });
  }, [target, cur, !p]);
  return (
    <main className="main spage">
      <header className="top">
        <IconButton label="Menu" className="top-menu" aria-expanded={sideOpen} onClick={onSide}><SidebarIcon /></IconButton>
        <Button icon={ArrowLeft} size="s" onClick={() => closePage()}>Back to chat</Button>
        <h1 ref={h1} tabIndex={-1} className="page-title">Settings</h1>
      </header>
      <div className="sbody">
        <div className="scol"><Find pages={pages} mode={mode} onPick={pick}>
          <PageNav pages={pages} cur={cur} />
          <select className="snav-sel" aria-label="Settings page" value={cur} onChange={e => go(e.target.value)}>
            {pages.map(([k, label]) => <option key={k} value={k}>{label}</option>)}
          </select>
        </Find></div>
        <div className="spane" key={cur}><div className="spane-in">{page}</div></div>
      </div>
      <span className="sr" role="status">{note}</span>
    </main>
  );
}
