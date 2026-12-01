// A forced answer (cap, failure score, Answer now) ends with "Verified:" and "Not verified:" lists (backend/loop.py asks for them).
// The card shows them in two columns: the answer text before and after them stays prose, and no heading means no card.
export type Ending = { head: string; verified: string[]; notVerified: string[]; tail: string };

const HEAD = /^[\s#>*_]*(not verified|verified)[\s*_]*:[\s*_]*(.*)$/i;
const ITEM = /^\s*(?:[-*•]|\d+[.)])\s+(.*\S)\s*$/;

export function parseEnding(text: string): Ending | null {
  const lines = text.split("\n"), at = lines.findIndex(l => HEAD.test(l));
  if (at < 0) return null;
  const out: Record<string, string[]> = { verified: [], "not verified": [] };
  const tail: string[] = [];  // prose after the lists
  let cur: string[] | null = null, started = false;  // started: the current section already has an item (a plain line then ends it)
  for (const l of lines.slice(at)) {
    const h = HEAD.exec(l);
    if (h) { cur = out[h[1].toLowerCase()]; started = false; if (h[2].trim()) (cur.push(h[2].trim()), started = true); continue; }
    if (!cur) { tail.push(l); continue; }
    if (!l.trim()) continue;
    const m = ITEM.exec(l);
    if (m) (cur.push(m[1]), started = true);
    else if (started) (cur = null, tail.push(l));  // prose after the lists
    else (cur.push(l.trim()), started = true);  // "Verified:" then one plain line
  }
  const head = lines.slice(0, at).join("\n").trim();
  return out.verified.length + out["not verified"].length ? { head, verified: out.verified, notVerified: out["not verified"], tail: tail.join("\n").trim() } : null;
}

// the forced reason, from the turn's trace ("answered after cap of 128 tool calls reached: ..." or the note before it)
export const forcedReason = (trace: { text?: string }[] = []) =>
  trace.map(i => /cap of \d+ tool calls reached|too many tool calls failed|answer requested/.exec(i.text ?? "")?.[0]).find(Boolean);
