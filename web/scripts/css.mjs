// A tiny CSS reader shared by tokens.mjs and lint-css.mjs: every declaration with its line and the at-rule / selector chain around it.
import fs from "node:fs";

export const STYLES = ["style.css", "chat.css"].map(f => new URL(`../src/${f}`, import.meta.url));

export function declarations(file) {
  const src = fs.readFileSync(file, "utf8").replace(/\/\*[\s\S]*?\*\//g, m => m.replace(/[^\n]/g, " "));
  const out = [], stack = [];
  let buf = "", line = 1, start = 1, paren = 0, quote = null;
  const flush = () => {
    const i = buf.indexOf(":");
    if (i > 0 && buf.trim()) {
      const value = buf.slice(i + 1).replace(/!important/g, "").trim();
      const heads = stack.filter(h => !h.startsWith("@"));
      out.push({ line: start, prop: buf.slice(0, i).trim(), value, sel: heads[heads.length - 1] ?? "", at: stack.filter(h => h.startsWith("@")).join(" ") });
    }
    buf = "";
  };
  for (let i = 0; i < src.length; i++) {
    const c = src[i];
    if (c === "\n") line++;
    if (quote) { buf += c; if (c === quote && src[i - 1] !== "\\") quote = null; continue; }
    if (c === '"' || c === "'") { quote = c; buf += c; continue; }
    if (c === "(") paren++;
    if (c === ")") paren--;
    if (paren > 0) { buf += c; continue; }
    if (c === "{") { stack.push(buf.trim().replace(/\s+/g, " ")); buf = ""; }
    else if (c === ";" || c === "}") { flush(); if (c === "}") stack.pop(); }
    else { if (!buf.trim()) start = line; buf += c; }
  }
  return out;
}

// the token blocks: a custom property set on :root (any theme or media variant)
export const isToken = d => d.prop.startsWith("--") && d.sel.startsWith(":root");
