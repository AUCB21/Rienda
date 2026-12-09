// One app-wide state for start/stop of the local model and SearXNG: a click shows at once (pend) in every place that
// shows it, and holds until the polled status catches up, or 200 s (a cold Docker start is slow). React-free so node --test runs it.
export type Pend = { key: string; at: number };
export type LaunchState = { pend: Pend | null; err: { key: string; m: string } };
export type Polled = { health: string; searxng: string };

const GIVE_UP = 200_000;

// A SearXNG launch (keys "sx:") must not disable a model button or show as the model menu's alert, nor the reverse
export const view = ({ pend, err }: LaunchState) => {
  const sx = (k = "") => k.startsWith("sx:");
  return {
    pend: pend && !sx(pend.key) ? pend.key : undefined, err: sx(err.key) ? "" : err.m, errKey: err.key,
    sxPend: pend && sx(pend.key) ? pend.key : undefined, sxErr: sx(err.key) ? err.m : "",
  };
};

export function createLaunch(post: (url: string, body?: object) => Promise<{ error?: string; output?: string }>) {
  let state: LaunchState = { pend: null, err: { key: "", m: "" } }, timer: ReturnType<typeof setTimeout> | undefined;
  const subs = new Set<() => void>();
  const set = (next: Partial<LaunchState>) => {
    state = { ...state, ...next };
    clearTimeout(timer);
    if (state.pend) timer = setTimeout(() => set({ pend: null }), Math.max(0, state.pend.at + GIVE_UP - Date.now()));  // an unchanged status poll doesn't render, so a render can't notice the give-up
    subs.forEach(f => f());
  };
  return {
    subscribe: (f: () => void) => (subs.add(f), () => { subs.delete(f); }),
    get: () => state,
    // clears pend once the status caught up; idempotent, every mounted caller calls it
    settle: (s: Polled) => {
      const k = state.pend?.key;
      if (k && ({ stop: s.health === "stopped", "sx:up": s.searxng === "up", "sx:down": s.searxng === "down" }[k] ?? s.health !== "stopped")) set({ pend: null });
    },
    // resolves to the failure message, "" on success; refresh re-reads /api/status
    act: async (refresh: () => void, key: string, url: string, body?: object) => {
      set({ pend: { key, at: Date.now() }, err: { key: "", m: "" } });
      const r = await post(url, body).catch((e: Error) => ({ error: e.message, output: "" }));
      const m = r.error || (/ERROR/.test(r.output ?? "") ? r.output! : "");  // taskkill's SUCCESS lines are noise; only a failure is worth showing
      if (m) set({ pend: null, err: { key, m } });
      refresh();
      return m;
    },
  };
}
