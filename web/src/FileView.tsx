import { useEffect, useMemo, useRef, type ReactNode } from "react";
import { Md } from "./md";
import { esc, hlLines } from "./highlight";

export const IMG = /\.(png|jpe?g|gif|webp|svg|ico|bmp|avif)$/i;  // shown as <img>: their text is never read
export const needsText = (name: string) => !IMG.test(name) && !/\.html?$/i.test(name);  // html runs in an iframe from its url
export const LINE_CAP = 5000;  // lines drawn; the rest is one click away in the default app

// one numbered line of code (kind add/del: a diff line; hit: a search match, cur the one in view); html is hlLines() output, so every piece of the file went through esc()
export const Line = ({ n, html, kind, hit }: { n: number | ""; html: string; kind?: "add" | "del"; hit?: "hit" | "cur" }) =>
  <div className={"diff-line" + (kind ? " " + kind : "") + (hit ? " is-" + hit : "")}><span className="diff-num">{n}</span><span className="diff-text" dangerouslySetInnerHTML={{ __html: html }} /></div>;

// hits: the indexes (0-based) of the lines a search matched; cur: the one in view, scrolled to when it changes
export function CodeLines({ name, text, hits, cur }: { name: string; text: string; hits?: number[]; cur?: number }) {
  const ref = useRef<HTMLDivElement>(null);
  const lines = useMemo(() => { const l = text.split(/\r?\n/); if (l[l.length - 1] === "") l.pop(); return l; }, [text]);  // a closing newline is not a line
  const html = useMemo(() => hlLines(lines.slice(0, LINE_CAP).join("\n"), name.split(".").pop()!.toLowerCase()), [lines, name]);
  const set = useMemo(() => new Set(hits), [hits]);
  useEffect(() => { if (cur != null) ref.current?.querySelector(".is-cur")?.scrollIntoView({ block: "center" }); }, [cur, hits]);
  return <div className="lines" ref={ref}>
    {html.map((h, i) => <Line key={i} n={i + 1} html={h} hit={i === cur ? "cur" : set.has(i) ? "hit" : undefined} />)}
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
  return <div className="lines">{rows}</div>;
}

// the body of a file view, in the pane and in the dialog: html runs sandboxed (no access to this page or its API), md is rendered, an image is an image, anything else is numbered lines.
// text: undefined while it loads, null when there is none to show. ver: bumped when the file may have changed, so an html page reloads. hits/cur: a search in the numbered lines
export function FileBody({ name, url, text, ver = 0, hits, cur, patch }: { name: string; url: string; text?: string | null; ver?: number; hits?: number[]; cur?: number; patch?: string }) {
  const lines = text != null && needsText(name) && (patch != null || !/\.md$/i.test(name));  // numbered lines: a scroller that holds text
  return <div className="pvbody" aria-busy={text === undefined && needsText(name)} {...(lines && { role: "region", "aria-label": "File contents", tabIndex: 0 })}>
    {/\.html?$/i.test(name) ? <iframe key={ver} sandbox="allow-scripts" src={url} title={name} />
      : IMG.test(name) ? <img src={url} alt={name} />
      : text === undefined ? null
      : patch != null ? <DiffLines patch={patch} total={text ? text.split(/\r?\n/).length - +text.endsWith("\n") : 0} />
      : text == null ? <p className="muted">No preview for this file (binary or over 2 MB).</p>
      : /\.md$/i.test(name) ? <div className="md"><Md text={text} /></div>
      : <CodeLines name={name} text={text} hits={hits} cur={cur} />}
  </div>;
}
