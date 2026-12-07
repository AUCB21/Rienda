import { useMemo } from "react";
import { Md } from "./md";
import { hlLines } from "./highlight";

export const IMG = /\.(png|jpe?g|gif|webp|svg|ico|bmp|avif)$/i;  // shown as <img>: their text is never read
export const needsText = (name: string) => !IMG.test(name) && !/\.html?$/i.test(name);  // html runs in an iframe from its url
export const LINE_CAP = 5000;  // lines drawn; the rest is one click away in the default app

// one numbered line of code (kind add/del: a diff line); html is hlLines() output, so every piece of the file went through esc()
export const Line = ({ n, html, kind }: { n: number | ""; html: string; kind?: "add" | "del" }) =>
  <div className={"diff-line" + (kind ? " " + kind : "")}><span className="diff-num">{n}</span><span className="diff-text" dangerouslySetInnerHTML={{ __html: html }} /></div>;

export function CodeLines({ name, text }: { name: string; text: string }) {
  const lines = useMemo(() => { const l = text.split(/\r?\n/); if (l[l.length - 1] === "") l.pop(); return l; }, [text]);  // a closing newline is not a line
  const html = useMemo(() => hlLines(lines.slice(0, LINE_CAP).join("\n"), name.split(".").pop()!.toLowerCase()), [lines, name]);
  return <div className="lines">
    {html.map((h, i) => <Line key={i} n={i + 1} html={h} />)}
    {lines.length > LINE_CAP && <p className="muted lines-more">Showing the first {LINE_CAP} of {lines.length} lines. Open the file with the default app to see the rest.</p>}
  </div>;
}

// the body of a file view, in the pane and in the dialog: html runs sandboxed (no access to this page or its API), md is rendered, an image is an image, anything else is numbered lines.
// text: undefined while it loads, null when there is none to show. ver: bumped when the file may have changed, so an html page reloads
export function FileBody({ name, url, text, ver = 0 }: { name: string; url: string; text?: string | null; ver?: number }) {
  return <div className="pvbody" aria-busy={text === undefined && needsText(name)}>
    {/\.html?$/i.test(name) ? <iframe key={ver} sandbox="allow-scripts" src={url} title={name} />
      : IMG.test(name) ? <img src={url} alt={name} />
      : text === undefined ? null
      : text == null ? <p className="muted">No preview for this file (binary or over 2 MB).</p>
      : /\.md$/i.test(name) ? <div className="md"><Md text={text} /></div>
      : <CodeLines name={name} text={text} />}
  </div>;
}
