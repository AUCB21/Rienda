import { useSyncExternalStore } from "react";
import { vt, vtRaw } from "./ui";

// the hash is the route: #chat/<id>[/t/<n>] or #settings/<page>[/<anchor>]. Opening Settings pushes one history entry (marked s), so Back returns to the chat;
// moving between pages replaces it
const fire = () => dispatchEvent(new HashChangeEvent("hashchange"));  // pushState and replaceState don't fire it
export const useHash = () => useSyncExternalStore(f => (addEventListener("hashchange", f), () => removeEventListener("hashchange", f)), () => location.hash);
export const settingsRoute = (hash: string) => hash.startsWith("#settings") ? hash.split("/").slice(1) : null;  // [page, anchor?], null: the chat
export const chatRoute = (hash: string) => { const m = hash.match(/^#chat\/([^/]+)(?:\/t\/(\d+))?$/); return m && { id: decodeURIComponent(m[1]), turn: m[2] ? +m[2] : null }; };  // null: not a chat hash
export const chatHash = (id: string) => "#chat/" + encodeURIComponent(id);
// a row of Settings from outside it (the command palette): a page change inside Settings, else Settings itself
export const settingsTo = (to: string) => settingsRoute(location.hash) ? go(to) : openSettings(to);
// a page with unsaved edits sets this: leaving by go() or closeSettings() asks first (the browser's own Back can't be stopped)
let unsaved = false;
export const setUnsaved = (v: boolean) => { unsaved = v; };
const leave = () => !unsaved || confirm("Discard changes?");
export const openSettings = (to = "general") => vt(() => { history.pushState({ s: 1 }, "", "#settings/" + to); fire(); }, "vt-swap");
// no view transition between pages: it freezes the page in snapshots, which would hide the nav pill sliding (.spane-in fades the new page in instead). false: the user kept their edits
export const go = (to: string) => { const ok = leave(); if (ok) { history.replaceState(history.state, "", "#settings/" + to); fire(); } return ok; };
// to: a chat picked from the sidebar (its id, or null for a new one) replaces the Settings entry instead of going Back, so Back's popstate can't reopen the chat that was left
export const closeSettings = (to?: string | null) => {
  if (!leave()) return;
  if (to !== undefined) vt(() => { history.replaceState(null, "", location.pathname + location.search + (to ? chatHash(to) : "")); fire(); }, "vt-swap");
  else if (history.state?.s) back();  // we pushed it
  else vt(() => { history.replaceState(null, "", location.pathname + location.search); fire(); }, "vt-swap");  // opened by a reload or a typed hash: nothing to go back to
};
// Back is async: the new view is captured once hashchange has fired and React (which listens first) has re-rendered; the timeout keeps a missing event from freezing the page
const back = () => vtRaw(() => new Promise<void>(r => { addEventListener("hashchange", () => r(), { once: true }); setTimeout(r, 500); history.back(); }), "vt-swap");
