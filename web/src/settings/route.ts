import { useSyncExternalStore } from "react";

// the hash is the route: #settings/<page>[/<anchor>]. Opening pushes one history entry (marked s), so Back returns to the chat;
// moving between pages replaces it
const fire = () => dispatchEvent(new HashChangeEvent("hashchange"));  // pushState and replaceState don't fire it
export const useHash = () => useSyncExternalStore(f => (addEventListener("hashchange", f), () => removeEventListener("hashchange", f)), () => location.hash);
export const settingsRoute = (hash: string) => hash.startsWith("#settings") ? hash.split("/").slice(1) : null;  // [page, anchor?], null: the chat
// a page with unsaved edits sets this: leaving by go() or closeSettings() asks first (the browser's own Back can't be stopped)
let unsaved = false;
export const setUnsaved = (v: boolean) => { unsaved = v; };
const leave = () => !unsaved || confirm("Discard changes?");
export const openSettings = (to = "general") => { history.pushState({ s: 1 }, "", "#settings/" + to); fire(); };
export const go = (to: string) => { if (leave()) { history.replaceState(history.state, "", "#settings/" + to); fire(); } };
export const closeSettings = () => {
  if (!leave()) return;
  if (history.state?.s) history.back();  // we pushed it
  else { history.replaceState(null, "", location.pathname + location.search); fire(); }  // opened by a reload or a typed hash: nothing to go back to
};
