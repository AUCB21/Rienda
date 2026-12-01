import { useEffect, useRef, useState, type AnchorHTMLAttributes, type ButtonHTMLAttributes, type ComponentType, type CSSProperties, type HTMLAttributes, type KeyboardEvent, type ReactNode, type Ref } from "react";
import { flushSync } from "react-dom";
import { EASE, HOVER } from "./motion";

// runs a change inside a view transition. cls goes on <html> for the transition's length, so CSS can name elements or restyle the snapshots only then. Without support: just runs it
export const vtRaw = (f: () => void | Promise<void>, cls?: string) => {
  if (!document.startViewTransition) return void f();
  const h = document.documentElement;
  if (cls) h.classList.add(cls);
  const t = document.startViewTransition(f);
  t.ready.catch(e => { if (e.name !== "AbortError") throw e; });  // skipped because a newer transition started (a quick second click): expected; anything else still surfaces
  t.finished.finally(() => cls && h.classList.remove(cls));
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
    // already open when the pointer hops to a neighbour: FLIP the tip from where it was (measure, let it re-anchor and resize, animate the difference). First show keeps the CSS fade
    const f = (e: Event) => {
      const was = el.matches(":popover-open") && !matchMedia("(prefers-reduced-motion: reduce)").matches ? el.getBoundingClientRect() : null;
      el.textContent = (e as Event & { source: HTMLElement }).source.dataset.tip ?? "";
      if (was) requestAnimationFrame(() => {
        const now = el.getBoundingClientRect();
        el.animate({ translate: [`${was.left - now.left}px ${was.top - now.top}px`, "0 0"] }, { duration: HOVER.duration * 1000, easing: `cubic-bezier(${EASE})` });
      });
    };
    el.addEventListener("interest", f);
    return () => el.removeEventListener("interest", f);
  }, []);
  return HAS_INTEREST ? <div ref={ref} id="tip" role="tooltip" {...{ popover: "hint" }} /> : null;
}

// two icons stacked in one box: `on` shows b, else a; the other fades out with scale and blur (.swap in style.css). Decorative: the button's name carries the meaning
export const IconSwap = ({ on, a, b }: { on: boolean; a: ReactNode; b: ReactNode }) =>
  <span className="swap" data-on={on} aria-hidden="true"><span>{a}</span><span>{b}</span></span>;

// a label that changes in place: the old text blurs out while the new one blurs in, 100ms (.swt in style.css). The full text sits once in a visually hidden span, the two layers are decorative. Not for body or streaming text
export function SwapText({ text }: { text: string }) {
  const last = useRef(text), prev = useRef<string>(undefined);
  if (last.current !== text) { prev.current = last.current; last.current = text; }
  return <span className="swt"><span className="sr">{text}</span>
    {prev.current != null && <span className="swt-out" key={"o" + prev.current} aria-hidden="true">{prev.current}</span>}
    <span className={"swt-in" + (prev.current != null ? " go" : "")} key={"i" + text} aria-hidden="true">{text}</span></span>;
}

// the chat title as an input (the sidebar row and the chat header)
// inline rename; Enter or blur saves, Escape cancels (null). done stops the blur after Enter/Escape from saving twice
export function RenameInput({ title, onDone }: { title: string; onDone: (v: string | null) => void }) {
  const done = useRef(false);
  const finish = (v: string | null) => { if (!done.current) { done.current = true; onDone(v); } };
  return <input className="chat-rename" aria-label="Chat name" defaultValue={title} autoFocus onFocus={e => e.currentTarget.select()}
    onBlur={e => finish(e.currentTarget.value)}
    onKeyDown={e => { if (e.key === "Enter") finish(e.currentTarget.value); if (e.key === "Escape") finish(null); }} />;
}

// the one text button (.btn in style.css). variant: text (default: no fill, a hover wash), primary (the view's one accent fill), danger (the two Stops); size m 32 or s 28; icon leads the label.
// arm = the question shown after the first click (children is the resting label): a second click within 3 s runs onClick. href renders a link with the same look. type is left to the caller (a button in a form submits)
export function Button({ variant = "text", size = "m", icon: I, arm, href, children, onClick, onBlur, ...p }: {
  variant?: "text" | "primary" | "danger"; size?: "m" | "s"; icon?: ComponentType<{ className?: string }>; arm?: string; href?: string; download?: string; ref?: Ref<HTMLButtonElement>;
} & Omit<ButtonHTMLAttributes<HTMLButtonElement>, "className">) {
  const [armed, setArmed] = useState(false);
  const c = { className: "btn", "data-v": variant, "data-s": size };
  const body = <>{I && <I />}{arm ? <SwapText text={armed ? arm : children as string} /> : children}</>;
  if (href) return <a {...{ ...p, onClick } as unknown as AnchorHTMLAttributes<HTMLAnchorElement>} {...c} href={href}>{body}</a>;
  return <button {...p} {...c} data-armed={armed || undefined} onBlur={e => { setArmed(false); onBlur?.(e); }}
    onClick={e => { if (!arm || armed) { setArmed(false); onClick?.(e); } else { setArmed(true); setTimeout(() => setArmed(false), 3000); } }}>{body}</button>;
}

// icon-only button, one size (28; 44 on a touch screen): label doubles as aria-label and tooltip unless a separate title is given. className is only for a layout hook (top-menu, pg-new)
// tone danger turns red on hover; floating = the round edged button over content (Jump to latest, the lightbox close)
export const IconButton = ({ label, title = label, tone, floating, className = "", ...p }: { label: string; title?: string; tone?: "danger"; floating?: boolean; ref?: Ref<HTMLButtonElement> } & ButtonHTMLAttributes<HTMLButtonElement>) =>
  <button {...p} {...tip(title, p.disabled)} className={"iconbtn" + (className && " " + className)} data-tone={tone} data-floating={floating || undefined} aria-label={label} />;

// the one switch (design C "Signal", .sw in style.css): a button, so a <label> can point at it
export const Switch = ({ checked, onChange, ...p }: { checked: boolean; onChange: (on: boolean) => void } & Omit<ButtonHTMLAttributes<HTMLButtonElement>, "onChange">) =>
  <button type="button" role="switch" aria-checked={checked} className="sw" onClick={() => onChange(!checked)} {...p}><i /></button>;

// the one anchored menu panel (a popover: the top layer, Escape and an outside click close it). anchor = the trigger's anchor-name; it opens below it and flips above or to the other edge when there is no room (.anchored in style.css). Arrows, Home and End move between items; ref, id, onToggle and onBlur go to the panel. The pointer-placed ChatMenu in Sidebar.tsx is not one: it shares the .menu look only
export const items = (menu: HTMLElement) => [...menu.querySelectorAll<HTMLElement>("[role^=menuitem]:not(:disabled)")];
const menuKeys = (e: KeyboardEvent<HTMLElement>) => {
  const it = items(e.currentTarget), i = it.indexOf(document.activeElement as HTMLElement);
  const n = ({ ArrowDown: i + 1, ArrowUp: i - 1, Home: 0, End: it.length - 1 } as Record<string, number>)[e.key];
  if (n != null) { e.preventDefault(); it[(n + it.length) % it.length].focus(); }
};
export const Menu = ({ anchor, minWidth, label, ...p }: { anchor: string; minWidth?: string; label: string; ref?: Ref<HTMLDivElement> } & Omit<HTMLAttributes<HTMLDivElement>, "className" | "style">) =>
  <div popover="auto" role="menu" aria-label={label} onKeyDown={menuKeys} {...p} className="menu anchored" style={{ positionAnchor: anchor, minWidth } as CSSProperties} />;
