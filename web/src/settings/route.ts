import { useSyncExternalStore } from "react";
import { vt, vtRaw } from "../ui";

// the hash is the route: #settings/<page>[/<anchor>]. Opening pushes one history entry (marked s), so Back returns to the chat;
// moving between pages replaces it
const fire = () => dispatchEvent(new HashChangeEvent("hashchange"));  // pushState and replaceState don't fire it
export const useHash = () => useSyncExternalStore(f => (addEventListener("hashchange", f), () => removeEventListener("hashchange", f)), () => location.hash);
export const settingsRoute = (hash: string) => hash.startsWith("#settings") ? hash.split("/").slice(1) : null;  // [page, anchor?], null: the chat
// a page with unsaved edits sets this: leaving by go() or closeSettings() asks first (the browser's own Back can't be stopped)
let unsaved = false;
export const setUnsaved = (v: boolean) => { unsaved = v; };
const leave = () => !unsaved || confirm("Discard changes?");
export const openSettings = (to = "general") => vt(() => { history.pushState({ s: 1 }, "", "#settings/" + to); fire(); }, "vt-swap");
export const go = (to: string) => { const ok = leave(); if (ok) vt(() => { history.replaceState(history.state, "", "#settings/" + to); fire(); }, "vt-swap"); return ok; };  // false: the user kept their edits
export const closeSettings = () => {
  if (!leave()) return;
  if (history.state?.s) back();  // we pushed it
  else vt(() => { history.replaceState(null, "", location.pathname + location.search); fire(); }, "vt-swap");  // opened by a reload or a typed hash: nothing to go back to
};
// Back is async: the new view is captured once hashchange has fired and React (which listens first) has re-rendered; the timeout keeps a missing event from freezing the page
const back = () => vtRaw(() => new Promise<void>(r => { addEventListener("hashchange", () => r(), { once: true }); setTimeout(r, 500); history.back(); }), "vt-swap");
