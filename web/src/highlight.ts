export const esc = (s: string) => s.replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]!));

// Syntax colors for a fenced code block (--code-* tokens), no library. The code arrives raw and every piece leaves through esc(), so nothing is ever markup;
// only fenced blocks come here, inline `code` never does. An unknown or missing language stays plain.
const LANGS = /^(js|jsx|ts|tsx|javascript|typescript|json|jsonc|py|python|sh|bash|shell|zsh|go|rust|rs|java|c|cpp|cs|csharp|sql|css|yaml|yml|toml|ps1|powershell|rb|ruby)$/i;
const HASH = /^(py|python|sh|bash|shell|zsh|yaml|yml|toml|ps1|powershell|rb|ruby)$/i;
const CTL = new Set("if else elif for while do switch case break continue return try catch finally throw raise except match yield await import from export".split(" "));
const KW = new Set("const let var function class def fn func struct enum interface type extends implements new this self true false null undefined void async static public private protected default as in of is not and or with lambda pass del global package namespace using typeof instanceof delete None True False".split(" "));
const SQL = new Set("select from where insert into values update set delete join on group by order limit create table and or not null as in is".split(" "));
const re = (lang: string) => new RegExp(
  `(${HASH.test(lang) ? "#[^\\n]*" : lang === "sql" ? "--[^\\n]*" : "\\/\\/[^\\n]*|\\/\\*[\\s\\S]*?\\*\\/"})`  // 1 comment
  + "|(\"(?:[^\"\\\\\\n]|\\\\.)*\"|'(?:[^'\\\\\\n]|\\\\.)*'|`(?:[^`\\\\]|\\\\.)*`)"  // 2 string
  + "|(\\b0x[\\da-f]+\\b|\\b\\d[\\d_]*(?:\\.\\d+)?(?:e[+-]?\\d+)?\\b)"  // 3 number
  + "|([A-Za-z_$][\\w$]*)", "gi");  // 4 word

export function hl(code: string, lang: string): string {
  if (!LANGS.test(lang)) return esc(code);
  let out = "", at = 0;
  const span = (c: string, s: string) => `<span class="${c}">${esc(s)}</span>`;
  for (const m of code.matchAll(re(lang))) {
    const [t, com, str, num, word] = m, i = m.index!;
    out += esc(code.slice(at, i));
    at = i + t.length;
    const sql = lang === "sql", w = sql ? t.toLowerCase() : t;
    out += com ? span("code-com", t)
      : str ? span(/^json/i.test(lang) && /^\s*:/.test(code.slice(at)) ? "code-var" : "code-str", t)  // a JSON key is a name, not a value
      : num ? span("code-num", t)
      : word && !sql && CTL.has(w) ? span("code-ctl", t)
      : word && (sql ? SQL : KW).has(w) ? span("code-kw", t)
      : word && code[at] === "(" ? span("code-fn", t)
      : word && code[i - 1] === "." ? span("code-var", t)
      : word && /^[A-Z]/.test(t) ? span("code-type", t)
      : esc(t);
  }
  return out + esc(code.slice(at));
}

// hl() cut into lines for a numbered view: a comment or string that runs over a line break closes at the end of its line and reopens on the next (the spans are flat, never nested)
export function hlLines(code: string, lang: string): string[] {
  let open = "";
  return hl(code, lang).split("\n").map(l => {
    const pre = open && `<span class="${open}">`;
    for (const m of l.matchAll(/<span class="([^"]+)">|<\/span>/g)) open = m[1] ?? "";
    return pre + l + (open ? "</span>" : "");
  });
}
