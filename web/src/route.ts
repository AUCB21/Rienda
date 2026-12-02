import { useSyncExternalStore } from "react";
import { vt, vtRaw } from "./ui";

// the hash is the route: #chat/<id>[/t/<n>], #settings/<page>[/<anchor>], #runs or #project/<name>. Opening a page pushes one history entry (marked s), so Back returns to the chat;
// moving between pages replaces it
const fire = () => dispatchEvent(new HashChangeEvent("hashchange"));  // pushState and replaceState don't fire it
export const useHash = () => useSyncExternalStore(f => (addEventListener("hashchange", f), () => removeEventListener("hashchange", f)), () => location.hash);
export const settingsRoute = (hash: string) => hash.startsWith("#settings") ? hash.split("/").slice(1) : null;  // [page, anchor?], null: the chat
export const chatRoute = (hash: string) => { const m = hash.match(/^#chat\/([^/]+)(?:\/t\/(\d+))?$/); return m && { id: decodeURIComponent(m[1]), turn: m[2] ? +m[2] : null }; };  // null: not a chat hash
export const chatHash = (id: string, turn?: number | null) => "#chat/" + encodeURIComponent(id) + (turn ? "/t/" + turn : "");
export const runsRoute = (hash: string) => hash === "#runs";
export const projectRoute = (hash: string) => hash.startsWith("#project/") ? decodeURIComponent(hash.slice(9)) : null;  // the folder's name under C:/Projects
export const projectHash = (name: string) => "#project/" + encodeURIComponent(name);
export const onPage = (hash: string) => !!settingsRoute(hash) || runsRoute(hash) || projectRoute(hash) != null;  // a page that replaces the chat column
// a row of Settings from outside it (the command palette): a page change inside Settings, else Settings itself
export const settingsTo = (to: string) => settingsRoute(location.hash) ? go(to) : openSettings(to);
// a page with unsaved edits sets this: leaving by go(), openPage() or closePage() asks first (the browser's own Back can't be stopped)
let unsaved = false;
export const setUnsaved = (v: boolean) => { unsaved = v; };
const leave = () => !unsaved || confirm("Discard changes?");
// from the chat a page pushes an entry; from another page it replaces that one (Back still leaves to the chat)
export const openPage = (hash: string) => {
  if (onPage(location.hash) && !leave()) return;
  vt(() => { onPage(location.hash) ? history.replaceState(history.state, "", hash) : history.pushState({ s: 1 }, "", hash); fire(); }, "vt-swap");
};
export const openSettings = (to = "general") => openPage("#settings/" + to);
// no view transition between pages: it freezes the page in snapshots, which would hide the nav pill sliding (.spane-in fades the new page in instead). false: the user kept their edits
export const go = (to: string) => { const ok = leave(); if (ok) { history.replaceState(history.state, "", "#settings/" + to); fire(); } return ok; };
// to: a chat picked from the sidebar (its id, or null for a new one; turn: an anchor in it) replaces the page's entry instead of going Back, so Back's popstate can't reopen the chat that was left
// where focus goes when a page unmounts (its DOM is gone by then, so closePage records it): "composer" after a Runs row opened a chat, "keep" after a sidebar pick (focus is on that row already), null: back to the opener
let after: "composer" | "keep" | null = null;
export const restoreFocus = (opener?: HTMLElement | null) => {
  const a = after; after = null;
  if (a === "composer") document.querySelector<HTMLElement>('textarea[aria-label="Message"]')?.focus({ preventScroll: true });  // preventScroll: keeps a #chat/<id>/t/<n> anchor in view
  else if (!a) opener?.focus();
};
export const closePage = (to?: string | null, turn?: number | null) => {
  if (!leave()) return;
  if (to !== undefined) after = turn === undefined ? "keep" : "composer";  // openTurn passes a turn (maybe null), the sidebar pick passes none
  if (to !== undefined) vt(() => { history.replaceState(null, "", location.pathname + location.search + (to ? chatHash(to, turn) : "")); fire(); }, "vt-swap");
  else if (history.state?.s) back();  // we pushed it
  else vt(() => { history.replaceState(null, "", location.pathname + location.search); fire(); }, "vt-swap");  // opened by a reload or a typed hash: nothing to go back to
};
// Back is async: the new view is captured once hashchange has fired and React (which listens first) has re-rendered; the timeout keeps a missing event from freezing the page
const back = () => vtRaw(() => new Promise<void>(r => { addEventListener("hashchange", () => r(), { once: true }); setTimeout(r, 500); history.back(); }), "vt-swap");
