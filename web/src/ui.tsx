import { useEffect, useRef, type ButtonHTMLAttributes, type Ref } from "react";
import { flushSync } from "react-dom";

// runs a change inside a view transition. cls goes on <html> for the transition's length, so CSS can name elements or restyle the snapshots only then. Without support: just runs it
export const vtRaw = (f: () => void | Promise<void>, cls?: string) => {
  if (!document.startViewTransition) return void f();
  const h = document.documentElement;
  if (cls) h.classList.add(cls);
  document.startViewTransition(f).finished.finally(() => cls && h.classList.remove(cls));
};
export const vt = (f: () => void, cls?: string) => vtRaw(() => flushSync(f), cls);  // flushSync commits before the new snapshot

// styled tooltips: Chromium's interest invokers (a button with interestfor shows the shared #tip popover on hover/focus, after a delay); elsewhere the native title
const HAS_INTEREST = "interestForElement" in HTMLButtonElement.prototype;
// returned as a loose record because React's types don't know interestfor; the button keeps its aria-label or visible text as its name, so the tip adds nothing for screen readers
// off = the button is disabled: interest invokers don't fire on disabled buttons, so they keep the native title
export const tip = (text?: string, off?: boolean): Record<string, string> => text == null ? {} : HAS_INTEREST && !off ? { interestfor: "tip", "data-tip": text } : { title: text };
// the one tooltip element (mounted once, in App); the interest event says which button asked, its data-tip is the text
export function Tip() {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const f = (e: Event) => { el.textContent = (e as Event & { source: HTMLElement }).source.dataset.tip ?? ""; };
    el.addEventListener("interest", f);
    return () => el.removeEventListener("interest", f);
  }, []);
  return HAS_INTEREST ? <div ref={ref} id="tip" role="tooltip" {...{ popover: "hint" }} /> : null;
}

// icon-only button: label doubles as aria-label and tooltip unless a separate title is given
export const IconButton = ({ label, title = label, className = "", ...p }: { label: string; title?: string; ref?: Ref<HTMLButtonElement> } & ButtonHTMLAttributes<HTMLButtonElement>) =>
  <button {...p} {...tip(title, p.disabled)} className={"iconbtn" + (className && " " + className)} aria-label={label} />;
