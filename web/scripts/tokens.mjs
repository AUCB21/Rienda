// npm run tokens: writes the token table (every custom property set on :root, dark and light) into DESIGN.md (Colors) between the markers. Run at dev time, never by the app.
import fs from "node:fs";
import { STYLES, declarations, isToken } from "./css.mjs";

const rows = new Map();  // token -> [dark / base, light]
for (const url of STYLES) for (const d of declarations(url)) {
  if (!isToken(d) || d.at.includes("@media") || d.at.includes("@supports")) continue;  // the contrast and trim variants are described in prose
  const r = rows.get(d.prop) ?? rows.set(d.prop, ["", ""]).get(d.prop);
  r[d.sel.includes("light") ? 1 : 0] = d.value.replace(/\s+/g, " ");
}
const cell = v => (v ? "`" + v.replace(/[\\|]/g, "\\$&") + "`" : "·");
const table = ["| Token | Dark (or the only value) | Light |", "|---|---|---|", ...[...rows].map(([k, [a, b]]) => `| \`${k}\` | ${cell(a)} | ${cell(b)} |`)];

const file = new URL("../../DESIGN.md", import.meta.url);
const src = fs.readFileSync(file, "utf8"), eol = src.includes("\r\n") ? "\r\n" : "\n";
const [A, B] = ["<!-- tokens:start -->", "<!-- tokens:end -->"];
const i = src.indexOf(A), j = src.indexOf(B);
if (i < 0 || j < i) throw new Error("DESIGN.md has no tokens:start / tokens:end markers");
fs.writeFileSync(file, src.slice(0, i + A.length) + eol + table.join(eol) + eol + src.slice(j));
console.log(`tokens: ${rows.size} rows`);
