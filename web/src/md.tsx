import { memo, type MouseEvent } from "react";
import { post } from "./api";
import { Check, Copy } from "./Dialog";
import { esc, hl } from "./highlight";

export { esc };

// minimal markdown: fenced code, headings, bold, italics, code, links, list bullets, tables, quotes, hr (input is escaped first)
const RE_HEADING = /^(#{1,6}) (.*)$/gm;
const RE_BOLD = /\*\*(.+?)\*\*/g;
const RE_CODE = /`([^`]+)`/g;
const RE_WEB_LINK = /\[([^\]\n]{1,200})\]\((https?:[^)\s[]+)\)/g;
const RE_FILE_LINK = /(<code>[^\n]*?<\/code>)|\[([^\]\n]{1,200})\]\(([^)\s[<]+)\)/g;
const RE_BARE_URL = /(^|[\s(])(https?:\/\/[^\s<)]+)/g;
const RE_BULLET = /^(\s*)[-*] /gm;
const RE_ITALIC_START = /(?:^|[\s(>])[*_]/;
const RE_ITALIC = /(<code>[^\n]*?<\/code>|<a [^>]*>)|(^|[\s(>])([*_])(?=\S)(?!\3)((?:[^\n<]|<(?!a |code>)){1,200}?)(?<!\3)\3(?!\w)/g;
const RE_HEAD_NL = /\n*(<h\d[^>]*>.*?<\/h\d>)\n*/g;
const RE_HEAD_END = /<\/h\d>$/;
const RE_HEAD_START = /^<h\d/;
const RE_FENCE = /^```([^\n]*)\n([\s\S]*?)\n?^```[ \t]*\n?/gm;
const RE_TABLE_ROW = /^\s*\|/;
const RE_QUOTE = /^>( |$)/;
const RE_HR = /^(---|\*\*\*)$/;
const RE_HEAD_LVL = /<h(\d)/g;
const RE_HEAD_SHIFT = /<(\/?)h(\d)/g;
const RE_CODE_SPAN = /<code>([^<\n]+)<\/code>/g;
const RE_DATA_F = /<a class="mlink" data-f="([^"]*)">(.*?)<\/a>/g;

const inlineNoBr = (s: string) => {
  let r = s;
  if (r.includes("# ")) r = r.replace(RE_HEADING, (_m, h, t) => `<h${Math.min(h.length + 1, 6)} class="md-heading">${t}</h${Math.min(h.length + 1, 6)}>`);  // # -> h2 under the page's h1 (md() lifts the top level to h2); sizes in chat.css .md-heading
  if (r.includes("**")) r = r.replace(RE_BOLD, "<b>$1</b>");
  if (r.includes("`")) r = r.replace(RE_CODE, "<code>$1</code>");
  if (r.includes("](")) {
    r = r.replace(RE_WEB_LINK, '<a class="mlink" href="$2" target="_blank">$1</a>')
      .replace(RE_FILE_LINK, (m, code, t, f) => code ? m : `<a class="mlink" data-f="${f}">${t}</a>`);  // [text](file): linkFiles below opens it like an inline-code file, or keeps just the text
  }
  if (r.includes("://")) r = r.replace(RE_BARE_URL, '$1<a class="mlink" href="$2" target="_blank">$2</a>');
  if (r.includes("- ") || r.includes("* ")) r = r.replace(RE_BULLET, "$1• ");
  // italics: skip code spans and <a> tags whole; body may not cross either; opener must follow a boundary, cannot repeat its delimiter (__init__ stays literal)
  if ((r.includes("*") || r.includes("_")) && RE_ITALIC_START.test(r)) r = r.replace(RE_ITALIC, (_m, skip, pre, _d, body) => skip ?? `${pre}<em>${body}</em>`);
  return r;
};
const inline = (s: string) => {
  let r = inlineNoBr(s);
  if (r.includes("<h")) r = r.replace(RE_HEAD_NL, "$1");  // headings carry their own margins: blank lines around them add no <br>
  return r.includes("\n") ? r.replace(/\n/g, "<br>") : r;
};
const hasUnclosedTick = (s: string) => s.includes("`") && s.replace(RE_CODE, "").includes("`");
const inlineBody = (body: string, cacheCompleted: boolean): string => {
  if (!cacheCompleted || !body.includes("\n\n")) return inline(esc(body));
  const raw = body.split("\n\n");
  const chunks: string[] = [];
  for (let i = 0; i < raw.length; i++) {
    let cur = raw[i];
    while (i + 1 < raw.length && hasUnclosedTick(cur)) cur += "\n\n" + raw[++i];
    chunks.push(cur);
  }
  let out = "", prev = "";
  for (let i = 0; i < chunks.length; i++) {
    const c = chunks[i];
    const h = i + 1 < chunks.length ? keep("p" + c, () => inline(esc(c))) : inline(esc(c));
    if (i > 0) out += (RE_HEAD_END.test(prev) || RE_HEAD_START.test(h)) ? h : "<br><br>" + h;
    else out = h;
    prev = h;
  }
  return out;
};
const SEP = /^\|(\s*:?-+:?\s*\|)+$/;
// split on unescaped pipes outside backtick code spans; \| becomes a literal |
const cells = (l: string) => {
  const s = esc(l).trim().replace(/^\||(?<!\\)\|$/g, "");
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
  `<div class="mtable-wrap" role="region" aria-label="Table" tabindex="0"><table class="panel mtable"><thead><tr>${head.map(c => `<th>${c}</th>`).join("")}</tr></thead><tbody>${rows.map(r => `<tr>${r.map(c => `<td>${c}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`;
// block pass over one raw (unescaped) text part: tables, quotes and hr become block HTML; everything else is escaped and goes through inline() with <br>
const text = (t: string, open = false) => {
  const lines = t.split("\n");
  let out = "", run: string[] = [];
  const flush = (closed: boolean) => {
    if (!run.length) return;
    const body = run.join("\n").replace(/^\n+|\n+$/g, "").replace(/\n{3,}/g, "\n\n");
    run = [];
    if (!body) return;
    out += closed ? keep("b" + body, () => inline(esc(body))) : inlineBody(body, open);
  };
  for (let i = 0; i < lines.length; i++) {
    const l = lines[i];
    if (RE_TABLE_ROW.test(l) && SEP.test((lines[i + 1] ?? "").trim())) {
      flush(open);
      let j = i + 2;
      for (; j < lines.length && RE_TABLE_ROW.test(lines[j]); j++);
      const build = () => {
        const rows: string[][] = [];
        for (let k = i + 2; k < j; k++) rows.push(cells(lines[k]));
        return table(cells(l), rows);
      };
      out += open && j < lines.length ? keep("tb" + lines.slice(i, j).join("\n"), build) : build();
      i = j - 1;
    } else if (RE_QUOTE.test(l)) {
      flush(open);
      let j = i;
      for (; j < lines.length && RE_QUOTE.test(lines[j]); j++);
      const build = () => {
        const q: string[] = [];
        for (let k = i; k < j; k++) q.push(lines[k].slice(2));
        return `<blockquote class="panel md-quote">${inline(esc(q.join("\n")))}</blockquote>`;
      };
      out += open && j < lines.length ? keep("q" + lines.slice(i, j).join("\n"), build) : build();
      i = j - 1;
    } else if (RE_HR.test(l.trim())) {
      flush(open);
      out += "<hr>";
    } else run.push(l);
  }
  flush(false);
  return out;
};
// the same icons as Dialog.tsx (Copy, Check), as strings: answers render through innerHTML
const svg = (cls: string, I: { d: string[] }) => `<svg class="ic${cls}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${I.d.map(p => `<path d="${p}"/>`).join("")}</svg>`;
const COPY = svg("", Copy), DONE = svg(" copied", Check);
const SWAP = `<span class="swap" data-on="false" aria-hidden="true"><span>${COPY}</span><span>${DONE}</span></span>`;  // the same stacked pair as IconSwap in ui.tsx; copyCode flips data-on
const codeBlock = (lang: string, code: string) =>
  `<div class="code"><div class="hbar mono"><span>${esc(lang) || "code"}</span><button class="copy iconbtn" aria-label="Copy code" title="Copy code">${SWAP}</button></div><pre><code>${hl(code, lang)}</code></pre></div>`;
// split with capture groups: every fenced block comes out as a raw (lang, code) pair after its preceding text; text parts are escaped on miss, code by hl()
// finished parts (a closed code block, a text part with a part after it, and completed paragraphs/blocks inside an open tail) keep their HTML by content: a streaming answer re-renders only its open tail
const done = new Map<string, string>();
const keep = (k: string, f: () => string) => {
  let h = done.get(k);
  if (h === undefined) { h = f(); done.set(k, h); if (done.size > 1000) done.delete(done.keys().next().value!); }
  return h;
};
const md = (s: string) => {
  let out = "";
  if (!s.includes("```")) {
    out = text(s, true);
  } else {
    const parts = s.split(RE_FENCE);
    for (let i = 0; i < parts.length; i += 3) {
      const open = i + 1 >= parts.length;
      out += open ? text(parts[i], true) : keep("t" + parts[i], () => text(parts[i], false)) + keep("c" + parts[i + 1] + "\n" + parts[i + 2], () => codeBlock(parts[i + 1].trim(), parts[i + 2]));
    }
  }
  if (out.includes("<h")) {
    let min = 9;
    RE_HEAD_LVL.lastIndex = 0;
    let m: RegExpExecArray | null;
    while ((m = RE_HEAD_LVL.exec(out)) !== null) {
      const lv = m[1].charCodeAt(0) - 48;
      if (lv < min) min = lv;
    }
    const d = min - 2;  // the text's top heading becomes h2 under the page's h1: an answer starting at ## skips no level (code is escaped, so these are all headings)
    if (d > 0) out = out.replace(RE_HEAD_SHIFT, (_m, c, n) => `<${c}h${+n - d}`);
  }
  return out;
};

const copyCode = (e: MouseEvent<HTMLElement>) => {
  const b = (e.target as HTMLElement).closest<HTMLElement>(".code .copy");  // the click lands on the icon inside
  if (!b) return;
  navigator.clipboard.writeText(b.closest(".code")!.querySelector("code")!.textContent!);
  const sw = b.querySelector<HTMLElement>(".swap")!;
  sw.dataset.on = "true"; b.ariaLabel = "Copied";
  setTimeout(() => { sw.dataset.on = "false"; b.ariaLabel = "Copy code"; }, 1200);
};

// file: maps an inline-code span (escaped text) to the URL of a file the agent can serve, if it is one; it opens in a new tab
const noFile = () => undefined;
const linkFiles = (html: string, file: (c: string) => string | undefined) => {
  if (file === noFile) return html.includes('data-f="') ? html.replace(RE_DATA_F, "$2") : html;
  let out = html;
  if (out.includes("<code>")) {
    out = out.replace(RE_CODE_SPAN, (m, c) => { const u = file(c); return u ? `<a class="mlink" href="${u}" target="_blank" rel="noopener" data-open>${m}</a>` : m; });
  }
  if (out.includes('data-f="')) {
    out = out.replace(RE_DATA_F, (_m, f, t) => { const u = file(f); return u ? `<a class="mlink" href="${u}" target="_blank" rel="noopener" data-open>${t}</a>` : t; });
  }
  return out;
};
// file links open with the OS default app, web links in the default browser; a refusal shows in the footer
export const openLink = (e: MouseEvent<HTMLElement>) => {
  const a = (e.target as HTMLElement).closest<HTMLAnchorElement>("a[data-open], a.mlink[href^='http']");
  if (!a) return copyCode(e);
  e.preventDefault();
  const href = a.getAttribute("href")!;
  post("/api/open", { url: href }).catch((e: Error) => dispatchEvent(new CustomEvent("msg", { detail: "open failed: " + e.message })));
};
export const Md = memo(({ text, file = noFile }: { text: string; file?: (c: string) => string | undefined }) =>  // memo: saved answers don't re-parse on every stream event or keystroke
  <div onClick={openLink} dangerouslySetInnerHTML={{ __html: linkFiles(md(text), file) }} />);
