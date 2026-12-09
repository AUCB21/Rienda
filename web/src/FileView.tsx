import { Fragment, memo, useEffect, useMemo, useRef, useState, type PointerEvent, type ReactNode } from "react";
import { Md } from "./md";
import { esc, hlLines } from "./highlight";
import { Button, useStable } from "./ui";

export const IMG = /\.(png|jpe?g|gif|webp|svg|ico|bmp|avif)$/i;  // shown as <img>: their text is never read
export const needsText = (name: string) => !IMG.test(name) && !/\.html?$/i.test(name);  // html runs in an iframe from its url
export const LINE_CAP = 5000;  // lines drawn; the rest is one click away in the default app

// one numbered line of code (kind add/del: a diff line; hit: a search match, cur the one in view; hot: the line the "+" is on, onAdd its click); html is hlLines() output, so every piece of the file went through esc(). memo: a hover moves `hot` and only two of thousands of rows draw again
export const Line = memo(({ n, html, kind, hit, hot, onAdd }: { n: number | ""; html: string; kind?: "add" | "del"; hit?: "hit" | "cur"; hot?: boolean; onAdd?: (n: number) => void }) =>
  <div className={"diff-line" + (kind ? " " + kind : "") + (hit ? " is-" + hit : "") + (hot ? " is-hot" : "")} data-n={n}>
    <span className="diff-num">{n}</span>
    {hot && onAdd && typeof n === "number" && <button type="button" className="line-add" tabIndex={-1} aria-label={"Comment on line " + n} onClick={() => onAdd(n)}>+</button>}
    <span className="diff-text" dangerouslySetInnerHTML={{ __html: html }} />
  </div>);

// the comment box under a line: Enter adds it, Escape or Cancel closes. onSubmit rejects with the server's reason (stale line, no comment syntax in this file type, ...), shown here
function CommentForm({ line, onSubmit, onDone }: { line: number; onSubmit: (comment: string) => Promise<unknown>; onDone: () => void }) {
  const [v, setV] = useState(""), [err, setErr] = useState(""), [busy, setBusy] = useState(false);
  return <form className="line-form" onSubmit={e => { e.preventDefault(); setBusy(true); onSubmit(v).then(onDone, (x: Error) => { setErr(x.message); setBusy(false); }); }}>
    <input autoFocus aria-label={"Comment on line " + line} placeholder="Comment" autoComplete="off" value={v} onChange={e => setV(e.target.value)}
      onKeyDown={e => { if (e.key === "Escape") { e.preventDefault(); onDone(); } }} />
    <Button size="s" type="submit" disabled={!v.trim() || busy}>Add</Button>
    <Button size="s" type="button" onClick={onDone}>Cancel</Button>
    {err && <p className="diff-del line-err" role="alert">{err}</p>}
  </form>;
}

// hits: the indexes (0-based) of the lines a search matched; cur: the one in view, scrolled to when it changes
// onComment: given, a "+" shows on the line the pointer is over (or the arrow keys chose; Enter opens the box) and a comment box opens under it
export function CodeLines({ name, text, hits, cur, onComment }: { name: string; text: string; hits?: number[]; cur?: number; onComment?: (line: number, expect: string, comment: string) => Promise<unknown> }) {
  const ref = useRef<HTMLDivElement>(null);
  const [hot, setHot] = useState<number | null>(null), [at, setAt] = useState<number | null>(null);  // 0-based: the line the "+" is on, the line whose box is open
  const lines = useMemo(() => { const l = text.split(/\r?\n/); if (l[l.length - 1] === "") l.pop(); return l; }, [text]);  // a closing newline is not a line
  const html = useMemo(() => hlLines(lines.slice(0, LINE_CAP).join("\n"), name.split(".").pop()!.toLowerCase()), [lines, name]);
  const set = useMemo(() => new Set(hits), [hits]);
  useEffect(() => { if (cur != null) ref.current?.querySelector(".is-cur")?.scrollIntoView({ block: "center" }); }, [cur, hits]);
  const add = useStable((n: number) => setAt(n - 1));
  const done = () => { setAt(null); ref.current?.parentElement?.focus(); };  // back to the scroller, so the keys keep working
  const shown = Math.min(lines.length, LINE_CAP);
  useEffect(() => {  // the keys live on the scroller (FileBody's region), which has the focus: up and down choose a line, Enter comments on it
    const r = ref.current?.parentElement;
    if (!onComment || !r) return;
    const key = (e: KeyboardEvent) => {
      if (e.target !== r) return;
      if (e.key === "Enter" && hot != null) { e.preventDefault(); setAt(hot); }
      else if (e.key === "ArrowDown" || e.key === "ArrowUp") { e.preventDefault(); setHot(h => Math.max(0, Math.min(shown - 1, (h ?? (e.key === "ArrowDown" ? -1 : shown)) + (e.key === "ArrowDown" ? 1 : -1)))); }
    };
    r.addEventListener("keydown", key);
    return () => r.removeEventListener("keydown", key);
  }, [onComment, hot, shown]);
  useEffect(() => { if (hot != null) ref.current?.querySelector(".is-hot")?.scrollIntoView({ block: "nearest" }); }, [hot]);
  const pick = onComment && ((e: PointerEvent<HTMLElement>) => { const n = (e.target as HTMLElement).closest<HTMLElement>(".diff-line")?.dataset.n; if (n && +n - 1 !== hot) setHot(+n - 1); });  // a pointer over a line, or a tap on it (touch has no hover)
  return <div className="lines" ref={ref} onPointerMove={pick} onPointerDown={pick}>
    {html.map((h, i) => <Fragment key={i}>
      <Line n={i + 1} html={h} hit={i === cur ? "cur" : set.has(i) ? "hit" : undefined} hot={onComment && i === hot} onAdd={onComment && add} />
      {at === i && onComment && <CommentForm line={i + 1} onSubmit={c => onComment(i + 1, lines[i], c)} onDone={done} />}
    </Fragment>)}
    {lines.length > LINE_CAP && <p className="muted lines-more">Showing the first {LINE_CAP} of {lines.length} lines. Open the file with the default app to see the rest.</p>}
  </div>;
}

// a unified patch as numbered lines (new-file numbers; a removed line has none), with each stretch the patch leaves out folded into "N unchanged lines"; total: the file's line count, for the fold after the last hunk. Plain text, no syntax colors: a wash under them fails contrast (as in the chat's diffs)
export function DiffLines({ patch, total }: { patch: string; total: number }) {
  const rows = useMemo(() => {
    const out: ReactNode[] = [];
    let n = 0, shown = 0, started = false;  // n: the new-side line the next row is; shown: lines up to this one are drawn or folded
    const fold = (to: number) => { if (to > shown) out.push(<div key={"f" + out.length} className="diff-fold">{to - shown} unchanged line{to - shown > 1 ? "s" : ""}</div>); shown = to; };
    for (const l of patch.split("\n")) {
      const h = /^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@/.exec(l);
      if (h) { shown = Math.max(shown, n - 1); started = true; n = +h[1] - (h[2] === "0" ? 0 : 1); fold(n); n++; continue; }  // "+N,0": the hunk sits after line N
      if (!started) continue;  // the file headers
      if (l[0] === "\\") continue;  // "\ No newline at end of file"
      if (l[0] === "-") out.push(<Line key={out.length} n="" html={esc(l.slice(1))} kind="del" />);
      else if (l !== "") out.push(<Line key={out.length} n={n++} html={esc(l.slice(1))} kind={l[0] === "+" ? "add" : undefined} />);
    }
    shown = Math.max(shown, n - 1);
    fold(total);
    return out;
  }, [patch, total]);
  return <div className="lines">{rows.slice(0, LINE_CAP)}{rows.length > LINE_CAP && <p className="muted lines-more">Showing the first {LINE_CAP} of {rows.length} rows of the diff. Open the file with the default app to see the rest.</p>}</div>;
}

// the body of a file view, in the pane and in the dialog: html runs sandboxed (no access to this page or its API), md is rendered, an image is an image, anything else is numbered lines.
// text: undefined while it loads, null when there is none to show. ver: bumped when the file may have changed, so an html page reloads. hits/cur: a search in the numbered lines
export function FileBody({ name, url, text, ver = 0, hits, cur, patch, onComment }: { name: string; url: string; text?: string | null; ver?: number; hits?: number[]; cur?: number; patch?: string; onComment?: (line: number, expect: string, comment: string) => Promise<unknown> }) {
  const lines = text != null && needsText(name) && (patch != null || !/\.md$/i.test(name));  // numbered lines: a scroller that holds text
  return <div className="pvbody" aria-busy={text === undefined && needsText(name)} {...(lines && { role: "region", "aria-label": "File contents", tabIndex: 0 })} {...(lines && onComment && !patch && { "aria-describedby": "cm-hint" })}>
    {lines && onComment && !patch && <span id="cm-hint" hidden>Up and Down choose a line, Enter adds a comment to it.</span>}
    {/\.html?$/i.test(name) ? <iframe key={ver} sandbox="allow-scripts" src={url} title={name} />
      : IMG.test(name) ? <img src={url} alt={name} />
      : text === undefined ? null
      : patch != null ? <DiffLines patch={patch} total={text ? text.split(/\r?\n/).length - +text.endsWith("\n") : 0} />
      : text == null ? <p className="muted">No preview for this file (binary or over 2 MB).</p>
      : /\.md$/i.test(name) ? <div className="md"><Md text={text} /></div>
      : <CodeLines name={name} text={text} hits={hits} cur={cur} onComment={onComment} />}
  </div>;
}
