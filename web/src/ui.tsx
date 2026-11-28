import type { ButtonHTMLAttributes, Ref } from "react";
import { flushSync } from "react-dom";

// runs a change inside a view transition. cls goes on <html> for the transition's length, so CSS can name elements or restyle the snapshots only then. Without support: just runs it
export const vtRaw = (f: () => void | Promise<void>, cls?: string) => {
  if (!document.startViewTransition) return void f();
  const h = document.documentElement;
  if (cls) h.classList.add(cls);
  document.startViewTransition(f).finished.finally(() => cls && h.classList.remove(cls));
};
export const vt = (f: () => void, cls?: string) => vtRaw(() => flushSync(f), cls);  // flushSync commits before the new snapshot

// icon-only button: label doubles as aria-label and tooltip unless a separate title is given
export const IconButton = ({ label, title = label, className = "", ...p }: { label: string; title?: string; ref?: Ref<HTMLButtonElement> } & ButtonHTMLAttributes<HTMLButtonElement>) =>
  <button {...p} className={"iconbtn" + (className && " " + className)} aria-label={label} title={title} />;
