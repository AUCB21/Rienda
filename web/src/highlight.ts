const ESC_RE = /[&<>"]/g;
const ESC_TEST = /[&<>"]/;
const escChar = (c: string) => c === "&" ? "&amp;" : c === "<" ? "&lt;" : c === ">" ? "&gt;" : "&quot;";
export const esc = (s: string) => ESC_TEST.test(s) ? s.replace(ESC_RE, escChar) : s;

// Syntax colors for a fenced code block (--code-* tokens), no library. The code arrives raw and every piece leaves through esc(), so nothing is ever markup;
// only fenced blocks come here, inline `code` never does. An unknown or missing language stays plain.
const LANGS = /^(js|jsx|ts|tsx|javascript|typescript|json|jsonc|py|python|sh|bash|shell|zsh|go|rust|rs|java|c|cpp|cs|csharp|sql|css|yaml|yml|toml|ps1|powershell|rb|ruby)$/i;
const HASH = /^(py|python|sh|bash|shell|zsh|yaml|yml|toml|ps1|powershell|rb|ruby)$/i;
const IS_JSON = /^json/i;
const COLON_AT = /\s*:/y;
const CTL = new Set("if else elif for while do switch case break continue return try catch finally throw raise except match yield await import from export".split(" "));
const KW = new Set("const let var function class def fn func struct enum interface type extends implements new this self true false null undefined void async static public private protected default as in of is not and or with lambda pass del global package namespace using typeof instanceof delete None True False".split(" "));
const SQL = new Set("select from where insert into values update set delete join on group by order limit create table and or not null as in is".split(" "));
const TAIL = "|(\"(?:[^\"\\\\\\n]|\\\\.)*\"|'(?:[^'\\\\\\n]|\\\\.)*'|`(?:[^`\\\\]|\\\\.)*`)"  // 2 string
  + "|(\\b0[xX][\\da-fA-F]+\\b|\\b\\d[\\d_]*(?:\\.\\d+)?(?:[eE][+-]?\\d+)?\\b)"  // 3 number
  + "|([A-Za-z_$][\\w$]*)";  // 4 word
const RE_HASH = new RegExp(`(#[^\\n]*)${TAIL}`, "g");
const RE_SQL = new RegExp(`(--[^\\n]*)${TAIL}`, "g");
const RE_C = new RegExp(`(\\/\\/[^\\n]*|\\/\\*[\\s\\S]*?\\*\\/)${TAIL}`, "g");
const rxFor = (lang: string) => HASH.test(lang) ? RE_HASH : lang === "sql" ? RE_SQL : RE_C;

const isJsonKey = (code: string, at: number): boolean => {
  const len = code.length;
  let p = at;
  while (p < len) {
    const ch = code.charCodeAt(p);
    if (ch === 32 || ch === 9 || ch === 10 || ch === 13) p++;
    else if (ch > 127) { COLON_AT.lastIndex = p; return COLON_AT.test(code); }
    else return ch === 58;  // ':'
  }
  return false;
};

function highlight(code: string, lang: string, splitMultiLine: boolean): string {
  const rx = rxFor(lang), isJson = IS_JSON.test(lang), isSql = lang === "sql";
  const kwSet = isSql ? SQL : KW;
  rx.lastIndex = 0;
  let out = "", at = 0, m: RegExpExecArray | null;
  while ((m = rx.exec(code)) !== null) {
    const t = m[0], i = m.index;
    if (i > at) out += esc(code.slice(at, i));
    at = i + t.length;
    if (m[4]) {  // word (most common token; never contains HTML-special chars or newlines)
      const w = isSql ? t.toLowerCase() : t;
      if (!isSql && CTL.has(w)) out += `<span class="code-ctl">${t}</span>`;
      else if (kwSet.has(w)) out += `<span class="code-kw">${t}</span>`;
      else if (code.charCodeAt(at) === 40) out += `<span class="code-fn">${t}</span>`;
      else if (i > 0 && code.charCodeAt(i - 1) === 46) out += `<span class="code-var">${t}</span>`;
      else { const c0 = t.charCodeAt(0); out += c0 >= 65 && c0 <= 90 ? `<span class="code-type">${t}</span>` : t; }
    } else if (m[3]) {  // number (never contains HTML-special chars or newlines)
      out += `<span class="code-num">${t}</span>`;
    } else {
      const cls = m[1] ? "code-com" : (isJson && isJsonKey(code, at) ? "code-var" : "code-str");
      if (!splitMultiLine || !t.includes("\n")) {
        out += `<span class="${cls}">${esc(t)}</span>`;
      } else {
        const parts = t.split("\n");
        for (let k = 0; k < parts.length; k++) {
          if (k > 0) out += "\n";
          out += `<span class="${cls}">${esc(parts[k])}</span>`;
        }
      }
    }
  }
  return at < code.length ? out + esc(code.slice(at)) : out;
}

export function hl(code: string, lang: string): string {
  return LANGS.test(lang) ? highlight(code, lang, false) : esc(code);
}

// hl() cut into lines for a numbered view: a comment or string that runs over a line break closes at the end of its line and reopens on the next (the spans are flat, never nested)
export function hlLines(code: string, lang: string): string[] {
  return (LANGS.test(lang) ? highlight(code, lang, true) : esc(code)).split("\n");
}
