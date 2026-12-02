// npm run lint:css: the rules hold no literals. Fails on a colour literal, a font-size / line-height / spacing / radius that isn't a token, and a transition or animation with no --d-* duration. Token blocks (a custom property on :root) are exempt: they are where the literals live.
import { STYLES, declarations, isToken } from "./css.mjs";

const SPACING = /^(padding|margin|inset)(-(top|right|bottom|left|inline|block)(-(start|end))?)?$|^(gap|row-gap|column-gap|top|right|bottom|left)$/;
const RADIUS = /^border(-(top|bottom|start|end)-(left|right|start|end))?-radius$/;
const COLOR = /#[0-9a-f]{3,8}\b|\b(rgba?|hsla?|oklch|oklab|lab|lch|hwb)\(|\b(white|black|red|green|blue|yellow|orange|purple|gray|grey)\b/i;
const LEN = /-?(\d*\.?\d+)(px|rem|em|vw|vh|dvh|dvw|ch|lh|cap)\b/g;
const TIME = /(?<![\w.-])(\d*\.?\d+)(ms|s)\b/g;
const HAIRLINE = new Set([".0625rem", "0.0625rem", "1px"]);
const NUDGE = new Set([".0625rem", "0.0625rem", ".125rem", "0.125rem", ".1875rem", "0.1875rem", "1px", "2px", "3px"]);  // 1, 2, 3px

// Every exception, with its reason. An entry that matches nothing fails the run, so the list can't go stale.
const ALLOW = [
  { rule: "color", prop: "mask-image", why: "#000 in a fade mask is an alpha stop, not a colour" },
  { rule: "color", sel: ".pvbody iframe", why: "an HTML preview is a page of its own: it needs the white paper a browser would give it, whatever our theme" },
  { rule: "spacing", sel: /^\.glow$/, why: "the pointer halo (owner: stays): its box is centred on the cursor by a raw offset" },
  { rule: "spacing", sel: /^\.spane-in$/, why: "Settings is centred on the window, not the pane: the offset is the page's own 44rem and half the viewport" },
  { rule: "spacing", sel: /^\.welcome$/, why: "the landing sits a viewport fraction down: a fluid hero offset, not a rhythm step" },
  { rule: "duration", value: /^fade-[xy] linear both$/, why: "a scroll-driven animation has no time: the scroll position is its clock" },
];
const used = new Set();
const allowed = (rule, d) => {
  const i = ALLOW.findIndex(a => a.rule === rule && (!a.prop || a.prop === d.prop) && (!a.sel || (a.sel instanceof RegExp ? a.sel.test(d.sel) : a.sel === d.sel)) && (!a.value || a.value.test(d.value)));
  if (i >= 0) used.add(i);
  return i >= 0;
};

// lengths left in a value once the tokens are taken out; nudges (1-3px) and em/lh (they follow the text) are fine for spacing, only the 1px hairline for a radius
const lengths = (v, { em = false, nudge = NUDGE } = {}) => [...v.replace(/var\([^)]*\)/g, "").matchAll(LEN)]
  .filter(m => +m[1] !== 0 && !nudge.has(m[0].replace(/^-/, "")) && !(em && /^(em|lh|cap)$/.test(m[2]))).map(m => m[0]);

const bad = [];
const fail = (d, file, rule, msg) => allowed(rule, d) || bad.push(`${file}:${d.line}  ${d.sel} { ${d.prop}: ${d.value} }  <- ${msg}`);

for (const url of STYLES) {
  const file = url.pathname.split("/").pop();
  for (const d of declarations(url)) {
    if (isToken(d) || d.prop === "src" || d.prop === "unicode-range") continue;
    if (d.prop !== "content" && d.prop !== "font-family" && COLOR.test(d.value)) fail(d, file, "color", "a colour literal: use a token");
    if (d.prop === "font-size" && !/^(var\(--(fs-(xs|sm|md|title)|read)\)|inherit)$/.test(d.value)) fail(d, file, "font", "font-size must be --fs-xs/sm/md/title or --read");
    if ((d.prop === "line-height" && !/^(var\(--lh-[a-z]+\)|inherit|normal)$/.test(d.value)) || (d.prop === "font" && /\/\s*[\d.]/.test(d.value))) fail(d, file, "line-height", "a raw line-height: use a --lh-* token");
    if (d.prop === "font" && lengths(d.value.replace(/\/[\d.]+/g, "")).length) fail(d, file, "font", "a font size in the shorthand: use a --fs-* token");
    if (SPACING.test(d.prop) && lengths(d.value, { em: true }).length) fail(d, file, "spacing", `off the --s-* scale: ${lengths(d.value, { em: true })}`);
    if (RADIUS.test(d.prop) && lengths(d.value, { nudge: HAIRLINE }).length) fail(d, file, "radius", `not a --r-* token: ${lengths(d.value, { nudge: HAIRLINE })}`);
    if (/^(transition|animation)(-duration|-delay)?$|^interest-delay(-start|-end)?$/.test(d.prop)) {
      const lit = [...d.value.replace(/var\([^)]*\)/g, "").matchAll(TIME)].filter(m => +m[1] !== 0).map(m => m[0]);
      const segs = d.value.split(/,(?![^(]*\))/).map(s => s.trim());
      const timed = d.prop.endsWith("-delay") || d.prop.endsWith("-duration") || d.prop.startsWith("interest") ? true : segs.every(s => /^(none|initial|inherit)$/.test(s) || /var\(--(d-|rel\b)/.test(s));
      if (lit.length) fail(d, file, "duration", `a duration literal ${lit}: use a --d-* token`);
      else if (!timed) fail(d, file, "duration", "no --d-* duration (or --rel)");
    }
  }
}
ALLOW.forEach((a, i) => used.has(i) || bad.push(`allow-list entry never matched (${a.rule}: ${a.why})`));
if (bad.length) { console.error(bad.join("\n") + `\n${bad.length} problem(s)`); process.exit(1); }
console.log(`lint:css ok (${used.size} allow-listed exceptions in use)`);
