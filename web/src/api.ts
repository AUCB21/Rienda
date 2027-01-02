import { useEffect, useState, useSyncExternalStore } from "react";
import { createLaunch, view } from "./launch.ts";

// a non-2xx answer rejects (a refused assert: {"error"}, 400), so an error body never reaches code that expects data
export const httpError = async (r: Response) => new Error((await r.json().catch(() => null))?.error ?? `HTTP ${r.status}`);  // the body's {error} or the status
const json = async (r: Response) => r.ok ? r.json() : Promise.reject(await httpError(r));
export const get = (url: string, params?: Record<string, string>) => fetch(params ? url + "?" + new URLSearchParams(params) : url).then(json);
export function useGet<T>(url: string): [T | undefined, string] {  // [data, error]: one fetch per url
  const [d, setD] = useState<T>(), [err, setErr] = useState("");
  useEffect(() => { get(url).then(setD, (e: Error) => setErr(e.message)); }, [url]);
  return [d, err];
}
export const toast = (msg: string) => dispatchEvent(new CustomEvent("msg", { detail: msg }));  // a line in the footer (App listens)
export const post = (url: string, body = {}) =>
  fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }).then(json);
// the chat menus' Fork (opens the copy) and Rename (an unchanged title is not posted, so the default title does not get frozen in as a custom one)
export const forkChat = (id: string, refresh: () => unknown, open: (id: string) => void) => post("/api/chat/fork", { id }).then(async r => { await refresh(); open(r.chat); });
export const renameChat = (id: string, title: string, v: string | null, refresh: () => unknown) => { const t = v?.trim(); if (t !== undefined && t !== title) post("/api/chat/meta", { id, title: t }).then(refresh); };


// one step of a run: tool call, thinking, narration/content, approval card, ...
export type Kind = "" | "quota" | "overloaded" | "key" | "model" | "network";  // what an error asks of the user, from the HTTP status (llm.kind)
export type Item = { type: string; text: string; kind?: Kind; error?: boolean; question?: boolean; out?: string; open?: boolean; id?: string; options?: Record<string, string>; chosen?: string; step?: number; choice?: string; label?: string; at?: string; draft?: string };  // draft: live text of a write_file/edit_file call still being written
// one SSE event of a run: backend/config.py EVENTS lists the same names (emit refuses any other)
export type Ev =
  | { type: "meta"; model: string; n_ctx: number; steps: number | null }
  | { type: "step" }
  | { type: "stopped"; unread?: string[] }  // unread: messages sent mid-run that the model never read
  | { type: "reasoning" | "content" | "nar" | "diff" | "inject" | "warn"; text: string }  // nar, diff, inject, warn are kept as trace Items
  | { type: "tool"; text: string; step?: number }  // a notice ("compacting context…") has no step
  | { type: "confirm"; id: string; text: string; options: Record<string, string>; question?: boolean }
  | { type: "approval"; id: string; label: string; question?: boolean }
  | { type: "result" | "draft"; step: number; text: string }
  | { type: "progress"; phase: "prompt"; ctx: number; n_ctx: number; frac: number }
  | { type: "progress"; phase: "gen"; ctx: number; n_ctx: number; gen: number; tps: number }
  | { type: "stats"; model: string; prompt_tps: number | null; gen_tps: number }  // prompt_tps: null outside Local
  | ({ type: "budget" } & Budget)
  | ({ type: "signals" } & Signals)
  | { type: "error"; error: string; kind?: Kind; unread?: string[] }
  | { type: "done"; turn: number; answer: string; trace: Item[]; chat: string; stats: Stats; unread?: string[] };
// the prompt of one step against the auto-compact limit (n_ctx - answer tokens); parts: tokens by source, summing to n
export type Budget = { n: number; limit: number; n_ctx: number; exact?: boolean; parts: Record<string, number> };  // exact: counted by llama-server; false: an estimate; old saved turns have none (exact)
type Stats = { model: string; prompt_tps: number | null; gen_tps: number; seconds: number; budget?: Budget };  // the turn's last budget is saved with it
export type Pair = { id?: number; question: string; answer: string; rating?: number; trace: Item[]; stats?: Stats; created?: string | null };  // id: the turn, for /api/rate; created: ISO UTC, null on old rows
export type SearchHit = { chat: string; snippet: string };  // /api/search
export const base = (p: string) => p.split(/[\\/]/).pop()!;  // last path segment
export const modelName = (p: string) => p.split(/[\\/]/).slice(-2, -1)[0] ?? p;  // a launcher strata/modelos/<model>/start.sh is named by its folder
// an absolute path under a served root -> [its name relative to the root, its URL]
// a path shown without the no-project chat folder it is in ("index.html", not "C:/…/Temp/Rienda/31/index.html")
export const tidy = (p: string, scratch: string) => p.startsWith(scratch) ? p.slice(scratch.length) : p;
const enc = (p: string) => p.split("/").map(encodeURIComponent).join("/");
export const localUrl = (p: string) => "/local/" + enc(p.replace(":", ""));  // a file of a project: its absolute path without the drive colon
export const rootUrl = (p: string, s: Pick<Status, "roots" | "projects">): [string, string] | undefined => {
  if (p.startsWith(s.roots.out + "/")) { const n = p.slice(s.roots.out.length + 1); return [n, "/out/" + enc(n)]; }
  const d = s.projects.find(x => p.startsWith(x.path + "/"));
  return d && [base(d.path) + p.slice(d.path.length), localUrl(p)];
};
const WHEN_FMT = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
const AGO_FMT = new Intl.RelativeTimeFormat("en", { numeric: "auto" });
export const when = (iso: string) => WHEN_FMT.format(new Date(iso));  // "1 Dec, 15:42"
export const dur = (s: number) => s >= 3600 ? `${Math.floor(s / 3600)}h ${Math.floor(s / 60) % 60}m` : s >= 60 ? `${Math.floor(s / 60)}m ${s % 60}s` : `${s}s`;  // "42s", "6m 25s", "1h 4m"
export const ago = (iso: string) => {  // "just now", "3 minutes ago": the largest whole unit
  const s = (Date.now() - Date.parse(iso)) / 1000;
  return s < 60 ? "just now" : s < 3600 ? AGO_FMT.format(-Math.floor(s / 60), "minute") : s < 86400 ? AGO_FMT.format(-Math.floor(s / 3600), "hour") : AGO_FMT.format(-Math.floor(s / 86400), "day");
};
export type FileItem = { name: string; path: string; url: string; adds?: number; dels?: number; diff?: string };  // a file of the chat's workspace (/api/files); the newest 10 changed since the last checkpoint carry their counts and patch
// what ends a run early (the loop's latest step): the failure score against its limit (forces the answer), tool calls against the cap (null: none), the worst repeated call (the guard refuses the 3rd)
export type Signals = { fails: number; fail_limit: number; calls: number; max_calls: number | null; repeat: { name: string; n: number } | null };
export const nearStop = (g?: Signals) => !!g && g.fail_limit > 0 && g.fails >= g.fail_limit - 1;  // score 5 of 6: the next failure forces the answer
export type Live = { chat: string; task: string; items: Item[]; budget?: Budget; signals?: Signals };
export type Queued = { chat: string; text: string };
export type Mode = "local" | "lan" | "remote";
export type RouteDecision = {
  action: "stay" | "auto_switch" | "suggest_handoff";
  route?: string;
  target?: string;
  target_label?: string;
  current?: string | null;
  current_label?: string | null;
  current_route?: string | null;
  confidence?: number;
  margin?: number;
  reason?: string;
  trained?: boolean;
};
// /api/models: Local lists the scripts in status; LAN {id, context|null} from the server; Remote {id, provider, context, key_missing}. error: the server refused (URL not set, unreachable...)
type ModelEntry = { id: string; context?: number | null; provider?: string; key_missing?: boolean };
export type ModelList = { mode: Mode; model: string | null; models: ModelEntry[]; error?: string };
export type Status = {
  models: string[]; running: string | null; health: string; mode: Mode; router?: { enabled: boolean }; n_ctx: number | null; model: string | null; provider: string | null; effort?: string | null; searxng: string; chat: string; shots: Record<string, { v: number; url: string }>;
  chats: { id: string; title: string; count: number; web?: boolean; pinned?: boolean; unread?: boolean; archived?: boolean; project?: string; handoff_from?: string; forked_from?: string }[];
  servers: { id: string; command: string; cwd: string; running: boolean; chat: string }[];  // background commands of the chats' agents
  subagents: { id: number; chat: string; task: string; files: string[] }[];
  projects: { path: string; writable: boolean; trusted: boolean }[];
  roots: { out: string };
  secret: string;  // tools/guard.py SECRET: a file name it matches whole (case-insensitive) is never served
  active: { chat: string; task: string; project: string | null; started: number }[];
  gpu: { util: number | null; vram_used: number | null; vram_total: number | null; model_vram: number | null; model_ram: number | null; spill: boolean; error: string | null };  // MiB / MB; the model_* are null while no llama-server runs
};
export const spillMsg = (s: Status) => `${(s.gpu.model_ram! / 1024).toFixed(1)} GB of the model is in system RAM: generation slows down. Lower the context size or use a smaller quant.`;
// the folder dialog; the chosen folder joins the projects (null: cancelled or refused, the footer says why)
export const addProject = (refresh: () => unknown) => post("/api/project/add").then(async r => { await refresh(); return r.path as string | null; }, (e: Error) => { toast("add project failed: " + e.message); return null; });
// open a served file or web link with the OS default app; a refusal shows in the footer
export const openOS = (url: string, reveal?: boolean) => post("/api/open", { url, reveal }).catch((e: Error) => toast("open failed: " + e.message));
// the same file or folder shown in Explorer (selected) instead of opened
// a served file's text; null when it is over 2 MB, binary (a NUL in its first 8 KB) or refused. no-cache: a file the agent just changed is read again, not taken from the browser's copy
const UTF8 = new TextDecoder();
export async function readText(url: string): Promise<string | null> {
  const r = await fetch(url, { cache: "no-cache" });
  if (!r.ok || +(r.headers.get("content-length") ?? 0) > 2e6) { r.body?.cancel(); return null; }
  const b = new Uint8Array(await r.arrayBuffer());
  return b.length <= 2e6 && !b.subarray(0, 8192).includes(0) ? UTF8.decode(b) : null;
}

const launches = createLaunch(post);
// start/stop of the local model and SearXNG, one state for the whole app (launch.ts). refresh: re-reads /api/status.
// err/errKey: the failure and the pend key it belongs to. start/stop/searx resolve to the failure message ("" on success)
export function useLaunch(s: Status, refresh: () => void) {
  const state = useSyncExternalStore(launches.subscribe, launches.get);
  useEffect(() => launches.settle(s), [s.health, s.searxng, state.pend]);
  const act = (key: string, url: string, body?: object) => launches.act(refresh, key, url, body);
  return {
    ...view(state),
    start: (m: string) => act("start:" + m, "/api/start", { script: m }), stop: () => act("stop", "/api/stop"),
    searx: (up: boolean) => act(up ? "sx:up" : "sx:down", up ? "/api/searxng/start" : "/api/searxng/stop"),
    stray: s.health !== "stopped" && !s.running,  // a model is up that isn't from the launcher list: only Stop applies
  };
}
export type Launch = ReturnType<typeof useLaunch>;
// the search-engine control, derived once for the card, the Settings row and the palette
export const searxState = (s: Status, l: Launch) => {
  const up = s.searxng === "up", busy = !!l.sxPend;
  return { up, busy, word: busy ? (l.sxPend === "sx:up" ? "starting" : "stopping") : up ? "up" : "stopped", err: l.sxErr, label: (up ? "Stop" : "Start") + " search engine", toggle: () => l.searx(!up) };
};
