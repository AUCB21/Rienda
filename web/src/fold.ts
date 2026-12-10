// The rules that turn a run's events into what the thread draws. Pure: no input is mutated, so React sees new objects. React-free so node --test runs it.
import type { Budget, Ev, Item, Signals } from "./api.ts";

export type Outcome = "done" | "error" | "stopped";
// th, text: indices in items of the current step's thinking block and text (-1: none); the text is the answer unless a tool call follows it
export type Fold = { chat: string; task: string; items: Item[]; budget?: Budget; signals?: Signals; st: string; th: number; text: number; got: boolean; out?: Outcome };

export const init = (chat: string, task: string): Fold => ({ chat, task, items: [], st: "", th: -1, text: -1, got: false });

export const edit = (items: Item[], i: number, f: Partial<Item> | ((it: Item) => Partial<Item>)): Item[] => {
  const out = items.slice(), it = items[i];
  out[i] = { ...it, ...(typeof f === "function" ? f(it) : f) };
  return out;
};

const findTool = (items: Item[], step: number): number => {
  for (let i = items.length - 1; i >= 0; i--) if (items[i].type === "tool" && items[i].step === step) return i;
  return -1;
};
const findConfirm = (items: Item[], id: string): number => {
  for (let i = items.length - 1; i >= 0; i--) if (items[i].type === "confirm" && items[i].id === id) return i;
  return -1;
};

export function fold(s: Fold, e: Ev): Fold {
  let { items, th, text, st, budget, signals, out } = s;
  const push = (it: Item) => { const n = items.slice(); n.push(it); items = n; return n.length - 1; };
  const call = (ev: Extract<Ev, { step: number }>) => {  // the tool item a result or draft belongs to: its call is listed first
    const i = findTool(items, ev.step);
    if (i < 0) throw new Error(`${ev.type} for missing step ${ev.step}`);
    return i;
  };
  if (th >= 0 && e.type !== "reasoning" && e.type !== "progress" && e.type !== "stats" && e.type !== "meta") { items = edit(items, th, { open: false }); th = -1; }  // background metric events must not split one thinking stream into many blocks
  switch (e.type) {
    case "step": text = -1; break;
    case "meta": case "progress": break;  // the run header and token progress feed nothing in the UI: the thread shows the work itself
    case "reasoning": if (th < 0) th = push({ type: "reasoning", text: "", open: true }); items = edit(items, th, it => ({ text: it.text + e.text })); break;
    case "content": if (text < 0) text = push({ type: "content", text: "" }); items = edit(items, text, it => ({ text: it.text + e.text })); break;
    case "tool": if (text >= 0) items = edit(items, text, { type: "nar" }); text = -1; push(e); break;
    case "confirm": push({ type: "confirm", id: e.id, text: e.text, options: e.options }); break;
    case "approval": { const i = findConfirm(items, e.id); if (i >= 0) items = edit(items, i, { chosen: e.label }); break; }  // also replayed after a reload: the card shows answered
    case "result": items = edit(items, call(e), { out: e.text }); break;  // under its call
    case "draft": items = edit(items, call(e), { draft: e.text }); break;
    case "nar": case "diff": case "inject": case "warn": push(e); break;  // checkpoint line, what a write changed, a message sent mid-run, a warning about the answer
    case "budget": budget = e; break;
    case "signals": signals = e; break;
    case "stats": st = ` · ${e.model}${e.prompt_tps != null ? ` · prompt ${e.prompt_tps} t/s` : ""} · gen ${e.gen_tps} t/s`; break;  // no prompt speed outside Local
    case "error": push({ type: "error", text: e.error, kind: e.kind }); out = "error"; break;
    case "stopped": push({ type: "stopped", text: "" }); out = "stopped"; break;
    case "done": out = "done"; break;  // the saved answer replaces the live one
    default: { const x: never = e; throw new Error(`unknown event ${(x as any).type}`); }
  }
  return { ...s, items, th, text, st, budget, signals, out, got: true };
}

// Copy-on-write batch folder for a live SSE session: O(1) per event between animation frames while never mutating any array or item already published via snapshot().
export function createFoldDraft(chat: string, task: string) {
  let items: Item[] = [], shared = true, th = -1, text = -1, st = "", budget: Budget | undefined, signals: Signals | undefined, got = false, out: Outcome | undefined;
  const owned = new Set<number>(), stepIdx = new Map<number, number>(), confirmIdx = new Map<string, number>();
  const ensureList = () => { if (shared) { items = items.slice(); shared = false; } };
  const own = (i: number): Item => {
    ensureList();
    if (!owned.has(i)) { items[i] = { ...items[i] }; owned.add(i); }
    return items[i];
  };
  const push = (it: Item, fresh = true) => {
    ensureList();
    const i = items.length;
    items.push(it);
    if (fresh) owned.add(i);
    return i;
  };
  return {
    get got() { return got; },
    get out() { return out; },
    get st() { return st; },
    apply(e: Ev) {
      got = true;  // before folding: a throw on the first replayed event must keep the live answer
      if (th >= 0 && e.type !== "reasoning" && e.type !== "progress" && e.type !== "stats" && e.type !== "meta") { own(th).open = false; th = -1; }
      switch (e.type) {
        case "step": text = -1; break;
        case "meta": case "progress": break;
        case "reasoning": if (th < 0) th = push({ type: "reasoning", text: e.text, open: true }); else own(th).text += e.text; break;
        case "content": if (text < 0) text = push({ type: "content", text: e.text }); else own(text).text += e.text; break;
        case "tool": {
          if (text >= 0) own(text).type = "nar";
          text = -1;
          const i = push(e, false);
          if (e.step != null && !stepIdx.has(e.step)) stepIdx.set(e.step, i);
          break;
        }
        case "confirm": {
          const i = push({ type: "confirm", id: e.id, text: e.text, options: e.options });
          if (!confirmIdx.has(e.id)) confirmIdx.set(e.id, i);
          break;
        }
        case "approval": { const i = confirmIdx.get(e.id); if (i !== undefined) own(i).chosen = e.label; break; }
        case "result": {
          const i = stepIdx.get(e.step);
          if (i === undefined) throw new Error(`result for missing step ${e.step}`);
          own(i).out = e.text;
          break;
        }
        case "draft": {
          const i = stepIdx.get(e.step);
          if (i === undefined) throw new Error(`draft for missing step ${e.step}`);
          own(i).draft = e.text;
          break;
        }
        case "nar": case "diff": case "inject": case "warn": push(e, false); break;
        case "budget": budget = e; break;
        case "signals": signals = e; break;
        case "stats": st = ` · ${e.model}${e.prompt_tps != null ? ` · prompt ${e.prompt_tps} t/s` : ""} · gen ${e.gen_tps} t/s`; break;
        case "error": push({ type: "error", text: e.error, kind: e.kind }); out = "error"; break;
        case "stopped": push({ type: "stopped", text: "" }); out = "stopped"; break;
        case "done": out = "done"; break;
        default: { const x: never = e; throw new Error(`unknown event ${(x as any).type}`); }
      }
    },
    choose(id: string, chosen: string): boolean {
      const i = confirmIdx.get(id);
      if (i === undefined) return false;
      own(i).chosen = chosen;
      return true;
    },
    snapshot() {
      shared = true;
      owned.clear();
      return { chat, task, items, budget, signals };
    },
  };
}
export type FoldDraft = ReturnType<typeof createFoldDraft>;
