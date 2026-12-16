// The rules that turn a run's events into what the thread draws. React-free so node --test runs it.
import type { Budget, Ev, Item, Signals } from "./api.ts";

export type Outcome = "done" | "error" | "stopped";
// th, text: indices in items of the current step's thinking block and text (-1: none); the text is the answer unless a tool call follows it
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
          const i = push({ type: "confirm", id: e.id, text: e.text, options: e.options, ...e.question ? { question: true } : {} });
          confirmIdx.set(e.id, i);  // latest wins: the backend's ids are str(id(fut)), which Python reuses once a decided card's future is freed (FINDINGS R17)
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
