// The rules that turn a run's events into what the thread draws. Pure: no input is mutated, so React sees new objects. React-free so node --test runs it.
import type { Budget, Ev, Item, Kind, Signals } from "./api.ts";

export type Outcome =
  | { kind: "done"; ev: Extract<Ev, { type: "done" }> }
  | { kind: "error"; error: string; cause: Kind }
  | { kind: "stopped" };
// th, text: indices in items of the current step's thinking block and text (-1: none); the text is the answer unless a tool call follows it
export type Fold = { chat: string; task: string; items: Item[]; budget?: Budget; signals?: Signals; st: string; th: number; text: number; got: boolean; out?: Outcome };

export const init = (chat: string, task: string): Fold => ({ chat, task, items: [], st: "", th: -1, text: -1, got: false });

export const edit = (items: Item[], i: number, f: Partial<Item> | ((it: Item) => Partial<Item>)): Item[] =>
  items.map((it, j) => j === i ? { ...it, ...(typeof f === "function" ? f(it) : f) } : it);

export function fold(s: Fold, e: Ev): Fold {
  let { items, th, text, st, budget, signals, out } = s;
  const push = (it: Item) => { items = [...items, it]; return items.length - 1; };
  const call = (e: Extract<Ev, { step: number }>) => {  // the tool item a result or draft belongs to: its call is listed first
    const i = items.findIndex(it => it.type === "tool" && it.step === e.step);
    if (i < 0) throw new Error(`${e.type} for missing step ${e.step}`);
    return i;
  };
  if (!["reasoning", "progress", "stats", "meta"].includes(e.type) && th >= 0) { items = edit(items, th, { open: false }); th = -1; }  // background metric events must not split one thinking stream into many blocks
  switch (e.type) {
    case "step": text = -1; break;
    case "meta": case "progress": break;  // the run header and token progress feed nothing in the UI: the thread shows the work itself
    case "reasoning": if (th < 0) th = push({ type: "reasoning", text: "", open: true }); items = edit(items, th, it => ({ text: it.text + e.text })); break;
    case "content": if (text < 0) text = push({ type: "content", text: "" }); items = edit(items, text, it => ({ text: it.text + e.text })); break;
    case "tool": if (text >= 0) items = edit(items, text, { type: "nar" }); text = -1; push(e); break;
    case "confirm": push({ type: "confirm", id: e.id, text: e.text, options: e.options }); break;
    case "approval": { const i = items.findIndex(it => it.type === "confirm" && it.id === e.id); if (i >= 0) items = edit(items, i, { chosen: e.label }); break; }  // also replayed after a reload: the card shows answered
    case "result": items = edit(items, call(e), { out: e.text }); break;  // under its call
    case "draft": items = edit(items, call(e), { draft: e.text }); break;
    case "nar": case "diff": case "inject": case "warn": push(e); break;  // checkpoint line, what a write changed, a message sent mid-run, a warning about the answer
    case "budget": budget = e; break;
    case "signals": signals = e; break;
    case "stats": st = ` · ${e.model}${e.prompt_tps != null ? ` · prompt ${e.prompt_tps} t/s` : ""} · gen ${e.gen_tps} t/s`; break;  // no prompt speed outside Local
    case "error": push({ type: "error", text: e.error, kind: e.kind }); out = { kind: "error", error: e.error, cause: e.kind ?? "" }; break;
    case "stopped": push({ type: "stopped", text: "" }); out = { kind: "stopped" }; break;
    case "done": out = { kind: "done", ev: e }; break;  // the saved answer replaces the live one
    default: { const x: never = e; throw new Error(`unknown event ${(x as any).type}`); }
  }
  return { ...s, items, th, text, st, budget, signals, out, got: true };
}
