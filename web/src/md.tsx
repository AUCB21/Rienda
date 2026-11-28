import { memo, type MouseEvent } from "react";
import { post } from "./api";

export const esc = (s: string) => s.replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]!));

// minimal markdown: fenced code, headings, bold, italics, code, links, list bullets, tables, quotes, hr (input is escaped first)
const inlineNoBr = (s: string) => s
  .replace(/^(#{1,6}) (.*)$/gm, (_m, h, t) => `<h${Math.min(h.length + 1, 6)} class="mh">${t}</h${Math.min(h.length + 1, 6)}>`)  // # -> h2 under the page's h1 (md() lifts the top level to h2); sizes in chat.css .mh
  .replace(/\*\*(.+?)\*\*/g, "<b>$1</b>")
  .replace(/`([^`]+)`/g, "<code>$1</code>")
  .replace(/\[([^\]\n]{1,200})\]\((https?:[^)\s[]+)\)/g, '<a class="mlink" href="$2" target="_blank">$1</a>')
  .replace(/(^|[\s(])(https?:\/\/[^\s<)]+)/g, '$1<a class="mlink" href="$2" target="_blank">$2</a>')
  .replace(/^(\s*)[-*] /gm, "$1• ")
  // italics: skip code spans and <a> tags whole; body may not cross either; opener must follow a boundary, cannot repeat its delimiter (__init__ stays literal)
  .replace(/(<code>[^\n]*?<\/code>|<a [^>]*>)|(^|[\s(>])([*_])(?=\S)(?!\3)((?:[^\n<]|<(?!a |code>)){1,200}?)(?<!\3)\3(?!\w)/g, (_m, skip, pre, _d, body) => skip ?? `${pre}<em>${body}</em>`);
const inline = (s: string) => inlineNoBr(s).replace(/\n*(<h\d[^>]*>.*?<\/h\d>)\n*/g, "$1").replace(/\n/g, "<br>");  // headings carry their own margins: blank lines around them add no <br>
const SEP = /^\|(\s*:?-+:?\s*\|)+$/;
// split on unescaped pipes outside backtick code spans; \| becomes a literal |
const cells = (l: string) => {
  const s = l.trim().replace(/^\||(?<!\\)\|$/g, "");
  const out: string[] = [];
  let cur = "";
  for (let i = 0; i < s.length; i++) {
    const e = s[i] === "`" ? s.indexOf("`", i + 1) : -1;
    if (e > 0) { cur += s.slice(i, e + 1).replace(/\\\|/g, "|"); i = e; }
    else if (s[i] === "\\" && s[i + 1] === "|") { cur += "|"; i++; }
    else if (s[i] === "|") { out.push(cur); cur = ""; }
    else cur += s[i];
  }
  out.push(cur);
  return out.map(c => inlineNoBr(c.trim()));
};
const table = (head: string[], rows: string[][]) =>
  `<div class="mtable-wrap"><table class="mtable"><thead><tr>${head.map(c => `<th>${c}</th>`).join("")}</tr></thead><tbody>${rows.map(r => `<tr>${r.map(c => `<td>${c}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`;
// block pass over one text part: tables, quotes and hr become block HTML; everything else goes through inline() with <br>
const text = (t: string) => {
  const lines = t.split("\n");
  let out = "", run: string[] = [];
  const flush = () => {
    const body = run.join("\n").replace(/^\n+|\n+$/g, "").replace(/\n{3,}/g, "\n\n");
    if (body) out += inline(body);
    run = [];
  };
  for (let i = 0; i < lines.length; i++) {
    const l = lines[i];
    if (/^\s*\|/.test(l) && SEP.test((lines[i + 1] ?? "").trim())) {
      flush();
      const rows: string[][] = [];
      let j = i + 2;
      for (; j < lines.length && /^\s*\|/.test(lines[j]); j++) rows.push(cells(lines[j]));
      out += table(cells(l), rows);
      i = j - 1;
    } else if (/^&gt;( |$)/.test(l)) {
      flush();
      const q: string[] = [];
      let j = i;
      for (; j < lines.length && /^&gt;( |$)/.test(lines[j]); j++) q.push(lines[j].slice(5));
      out += `<blockquote class="mq">${inline(q.join("\n"))}</blockquote>`;
      i = j - 1;
    } else if (/^(---|\*\*\*)$/.test(l.trim())) {
      flush();
      out += "<hr>";
    } else run.push(l);
  }
  flush();
  return out;
};
// same stroke icons as Dialog.tsx (Copy, Check), as strings: answers render through innerHTML
const svg = (cls: string, ...d: string[]) => `<svg class="ic${cls}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${d.map(p => `<path d="${p}"/>`).join("")}</svg>`;
const COPY = svg("", "M11 9h7a2 2 0 0 1 2 2v7a2 2 0 0 1-2 2h-7a2 2 0 0 1-2-2v-7a2 2 0 0 1 2-2z", "M5 15V6a2 2 0 0 1 2-2h9"), DONE = svg(" copied", "M5 12l5 5 9-10");
const SWAP = `<span class="swap" data-on="false" aria-hidden="true"><span>${COPY}</span><span>${DONE}</span></span>`;  // the same stacked pair as IconSwap in ui.tsx; copyCode flips data-on
const codeBlock = (lang: string, code: string) =>
  `<div class="mcode"><div class="mcode-h"><span>${lang || "code"}</span><button class="copy iconbtn iconbtn-s" aria-label="Copy code" title="Copy code">${SWAP}</button></div><pre><code>${code}</code></pre></div>`;
// split with capture groups: every fenced block comes out as a (lang, code) pair after its preceding text
const md = (s: string) => {
  const parts = esc(s).split(/^```([^\n]*)\n([\s\S]*?)\n?^```[ \t]*\n?/gm);
  let out = "";
  for (let i = 0; i < parts.length; i += 3) out += text(parts[i]) + (i + 1 < parts.length ? codeBlock(parts[i + 1].trim(), parts[i + 2]) : "");
  const d = Math.min(...[...out.matchAll(/<h(\d)/g)].map(m => +m[1])) - 2;  // the text's top heading becomes h2 under the page's h1: an answer starting at ## skips no level (code is escaped, so these are all headings)
  return d > 0 ? out.replace(/<(\/?)h(\d)/g, (_m, c, n) => `<${c}h${n - d}`) : out;
};

const copyCode = (e: MouseEvent<HTMLElement>) => {
  const b = (e.target as HTMLElement).closest<HTMLElement>(".mcode .copy");  // the click lands on the icon inside
  if (!b) return;
  navigator.clipboard.writeText(b.closest(".mcode")!.querySelector("code")!.textContent!);
  const sw = b.querySelector<HTMLElement>(".swap")!;
  sw.dataset.on = "true"; b.ariaLabel = "Copied";
  setTimeout(() => { sw.dataset.on = "false"; b.ariaLabel = "Copy code"; }, 1200);
};

// file: maps an inline-code span (escaped text) to the URL of a file the agent can serve, if it is one; it opens in a new tab
const linkFiles = (html: string, file: (c: string) => string | undefined) =>
  html.replace(/<code>([^<\n]+)<\/code>/g, (m, c) => { const u = file(c); return u ? `<a class="mlink" href="${u}" target="_blank" rel="noopener" data-open>${m}</a>` : m; });
// file links open with the OS default app, web links in the default browser; a refusal shows in the footer
export const openLink = (e: MouseEvent<HTMLElement>) => {
  const a = (e.target as HTMLElement).closest<HTMLAnchorElement>("a[data-open], a.mlink[href^='http']");
  if (!a) return copyCode(e);
  e.preventDefault();
  const href = a.getAttribute("href")!;
  post("/api/open", { url: href }).catch((e: Error) => dispatchEvent(new CustomEvent("msg", { detail: "open failed: " + e.message })));
};
export const Md = memo(({ text, file }: { text: string; file?: (c: string) => string | undefined }) =>  // memo: saved answers don't re-parse on every stream event or keystroke
  <div onClick={openLink} dangerouslySetInnerHTML={{ __html: file ? linkFiles(md(text), file) : md(text) }} />);
