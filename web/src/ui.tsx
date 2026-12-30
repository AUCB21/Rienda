import { type FocusEvent, useCallback, useEffect, useLayoutEffect, useRef, useState, type AnchorHTMLAttributes, type ButtonHTMLAttributes, type ComponentType, type CSSProperties, type HTMLAttributes, type KeyboardEvent, type ReactNode, type Ref, type RefObject } from "react";
import { flushSync } from "react-dom";

// a callback whose identity never changes and that always runs the latest render's f: handlers for memoized children
export const useStable = <A extends unknown[], R>(f: (...a: A) => R) => { const r = useRef(f); r.current = f; return useCallback((...a: A) => r.current(...a), []); };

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
const HAS_INTEREST = typeof HTMLButtonElement !== "undefined" && "interestForElement" in HTMLButtonElement.prototype;
export const REDUCED_MOTION = typeof matchMedia !== "undefined" ? matchMedia("(prefers-reduced-motion: reduce)") : null;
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
      const was = el.matches(":popover-open") && !REDUCED_MOTION?.matches ? el.getBoundingClientRect() : null;
      el.textContent = (e as Event & { source: HTMLElement }).source.dataset.tip ?? "";
      if (was) requestAnimationFrame(() => {
        const now = el.getBoundingClientRect();
        const css = getComputedStyle(document.documentElement);
        el.animate({ translate: [`${was.left - now.left}px ${was.top - now.top}px`, "0 0"] }, { duration: parseFloat(css.getPropertyValue("--d-hover")) * 1000, easing: css.getPropertyValue("--eo") });
      });
    };
    el.addEventListener("interest", f);
    return () => el.removeEventListener("interest", f);
  }, []);
  return HAS_INTEREST ? <div ref={ref} id="tip" role="tooltip" {...{ popover: "hint" }} /> : null;
}

// two icons stacked in one box: `on` shows b, else a; the other fades out (.swap in style.css, opacity only). Decorative: the button's name carries the meaning
export const IconSwap = ({ on, a, b }: { on: boolean; a: ReactNode; b: ReactNode }) =>
  <span className="swap" data-on={on} aria-hidden="true"><span>{a}</span><span>{b}</span></span>;

// a label that changes in place: the old text fades out while the new one fades in, 100ms (.swt in style.css). The full text sits once in a visually hidden span, the two layers are decorative. Not for body or streaming text
export function SwapText({ text, className }: { text: string; className?: string }) {  // className: for the text itself, inside the fading layers, so its own animation does not replace theirs
  const last = useRef(text), prev = useRef<string>(undefined);
  if (last.current !== text) { prev.current = last.current; last.current = text; }
  return <span className="swt"><span className="sr">{text}</span>
    {prev.current != null && <span className="swt-out" key={"o" + prev.current} aria-hidden="true"><span className={className}>{prev.current}</span></span>}
    <span className={"swt-in" + (prev.current != null ? " is-entering" : "")} key={"i" + text} aria-hidden="true"><span className={className}>{text}</span></span></span>;
}

// a number that counts to its target (expo-out, 800ms) when the target changes after mount; the first render and reduced motion show it at once. One rAF per instance
function useCount(target: number) {
  const [n, setN] = useState(target), cur = useRef(target);
  useEffect(() => {
    if (cur.current === target) return;
    if (REDUCED_MOTION?.matches) { cur.current = target; return setN(target); }
    const from = cur.current, t0 = performance.now();
    let id = 0;
    const step = (now: number) => {
      const t = Math.min(1, (now - t0) / 800);
      const next = t === 1 ? target : Math.round(from + (target - from) * (1 - 2 ** (-10 * t)));
      if (next !== cur.current) setN(cur.current = next);
      if (t < 1) id = requestAnimationFrame(step);
    };
    id = requestAnimationFrame(step);
    return () => cancelAnimationFrame(id);
  }, [target]);
  return n;
}
const Num = ({ n, sign }: { n: number; sign: string }) => <span className={sign === "+" ? "diff-add" : "diff-del"}>{sign}{useCount(n)}</span>;
// a diff's +adds -dels, each hidden at 0 and counting when it changes
export const DiffNums = ({ adds, dels }: { adds?: number; dels?: number }) => !!(adds || dels) && <span className="diff-nums">{!!adds && <Num n={adds} sign="+" />}{!!dels && <Num n={dels} sign="-" />}</span>;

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
// arm = the question shown after the first click (children is the resting label; none = an icon-only button at rest, red on hover, that expands to the question when armed): a second click within 3 s runs onClick. href renders a link with the same look. type is left to the caller (a button in a form submits)
export function Button({ variant = "text", size = "m", icon: I, arm, href, children, onClick, onBlur, ...p }: {
  variant?: "text" | "primary" | "danger"; size?: "m" | "s"; icon?: ComponentType<{ className?: string }>; arm?: string; href?: string; download?: string; ref?: Ref<HTMLButtonElement>;
} & Omit<ButtonHTMLAttributes<HTMLButtonElement>, "className">) {
  const [armed, setArmed] = useState(false);
  const armTimer = useRef(0);
  const disarm = () => { if (armTimer.current) { clearTimeout(armTimer.current); armTimer.current = 0; } setArmed(false); };
  useEffect(() => () => { if (armTimer.current) clearTimeout(armTimer.current); }, []);
  const bare = arm && !children && !armed;  // an icon-only arm button rests as the icon button (same node, so the flip keeps focus) and shows its question when armed
  const c = bare ? { className: "iconbtn", "data-tone": "danger" } : { className: "btn", "data-v": variant, "data-s": size };
  const body = <>{I && <I />}{arm ? (children || armed) && <SwapText text={armed ? arm : children as string} /> : children}</>;
  if (href) return <a {...{ ...p, onClick } as unknown as AnchorHTMLAttributes<HTMLAnchorElement>} {...c} href={href}>{body}</a>;
  return <button {...p} {...c} data-armed={armed || undefined} onBlur={e => { disarm(); onBlur?.(e); }}
    onClick={e => { if (!arm || armed) { disarm(); onClick?.(e); } else { setArmed(true); armTimer.current = window.setTimeout(disarm, 3000); } }}>{body}</button>;
}

// icon-only button, one size (28; 44 on a touch screen): label doubles as aria-label and tooltip unless a separate title is given. className is only for a layout hook (top-menu, pg-new)
// tone danger turns red on hover; floating = the round edged button over content (Jump to latest, the lightbox close)
export const IconButton = ({ label, title = label, tone, floating, className = "", ...p }: { label: string; title?: string; tone?: "danger"; floating?: boolean; ref?: Ref<HTMLButtonElement> } & ButtonHTMLAttributes<HTMLButtonElement>) =>
  <button {...p} {...tip(title, p.disabled)} className={"iconbtn" + (className && " " + className)} data-tone={tone} data-floating={floating || undefined} aria-label={label} />;

// the one switch (design C "Signal", .sw in style.css): a button, so a <label> can point at it
export const Switch = ({ checked, onChange, ...p }: { checked: boolean; onChange: (on: boolean) => void } & Omit<ButtonHTMLAttributes<HTMLButtonElement>, "onChange">) =>
  <button type="button" role="switch" aria-checked={checked} className="sw" onClick={() => onChange(!checked)} {...p}><i /></button>;

// the one anchored menu panel (a popover: the top layer, Escape and an outside click close it). anchor = the trigger's anchor-name; it opens below it and flips above or to the other edge when there is no room (.anchored in style.css). Arrows, Home and End move between items; ref, id and onToggle go to the panel; Tab out of it closes it. The pointer-placed ChatMenu in Sidebar.tsx is not one: it shares the .menu look only
export const items = (menu: HTMLElement) => [...menu.querySelectorAll<HTMLElement>("[role^=menuitem]:not(:disabled)")];
const menuKeys = (e: KeyboardEvent<HTMLElement>) => {
  const it = items(e.currentTarget), i = it.indexOf(document.activeElement as HTMLElement);
  const n = ({ ArrowDown: i + 1, ArrowUp: i - 1, Home: 0, End: it.length - 1 } as Record<string, number>)[e.key];
  if (n != null) { e.preventDefault(); it[(n + it.length) % it.length].focus(); }
};
// focus moving out of a menu (Tab) closes it, so the focused element never sits under the open panel; the trigger and a null relatedTarget (window blur, a click on nothing) leave it open
export const leave = (e: FocusEvent<HTMLElement>) => {
  const to = e.relatedTarget as HTMLElement | null, m = e.currentTarget;
  if (to && !m.contains(to) && to.getAttribute("popovertarget") !== m.id) m.hidePopover();
};
export const Menu = ({ anchor, minWidth, label, up, ...p }: { anchor: string; minWidth?: string; label: string; up?: boolean; ref?: Ref<HTMLDivElement> } & Omit<HTMLAttributes<HTMLDivElement>, "className" | "style">) =>
  <div popover="auto" role="menu" aria-label={label} onKeyDown={menuKeys} {...p} onBlur={leave} className={"menu " + (up ? "anchored-up" : "anchored")} style={{ positionAnchor: anchor, minWidth } as CSSProperties} />;

// the sliding highlight (R-D8): the container's ::before is one persistent pill (.tabs and .snav in style.css). This measures the selected child ([aria-selected=true] or [aria-current=page]) into --pill-x/y/w/h on every value change and on every resize of the container; the first measure that has a size arms data-pill, which turns the spring transition on a frame later, so the first paint does not slide. Reduced motion jumps (the global transition kill switch)
export function useSlidingPill(ref: RefObject<HTMLElement | null>, value: unknown) {
  useLayoutEffect(() => {
    const el = ref.current!;
    const put = () => {
      if (!el.offsetWidth) return void delete el.dataset.pill;  // hidden (a mounted page behind another): disarm, so the pill doesn't grow from 0 when it is shown again
      const s =el.querySelector<HTMLElement>("[aria-selected=true], [aria-current=page]");
      for (const [k, v] of [["x", s?.offsetLeft], ["y", s?.offsetTop], ["w", s?.offsetWidth], ["h", s?.offsetHeight]]) el.style.setProperty("--pill-" + k, (v ?? 0) + "px");
      if (s?.offsetWidth && !("pill" in el.dataset)) requestAnimationFrame(() => el.dataset.pill = "");
    };
    put();
    const ro = new ResizeObserver(put);
    ro.observe(el);
    return () => ro.disconnect();
  }, [value]);
}

// the one tab bar: role=tablist with role=tab buttons, the selected one marked by the sliding pill. items = [value, label]; Left/Right move and select (wrapping). id, when given, names the tabs and their panels (`${id}-tab-${v}`, `${id}-panel-${v}`) for aria-controls
export function Tabs<T extends string>({ items, value, onChange, label, id }: { items: readonly (readonly [T, string])[]; value: T; onChange: (v: T) => void; label: string; id?: string }) {
  const ref = useRef<HTMLDivElement>(null);
  useSlidingPill(ref, value);
  const keys = (e: KeyboardEvent<HTMLDivElement>) => {
    const d = { ArrowRight: 1, ArrowLeft: -1 }[e.key];
    if (!d) return;
    e.preventDefault();
    const i = (items.findIndex(t => t[0] === value) + d + items.length) % items.length;
    onChange(items[i][0]); (e.currentTarget.children[i] as HTMLElement).focus();
  };
  return <div ref={ref} className="tabs" role="tablist" aria-label={label} onKeyDown={keys}>
    {items.map(([v, l]) => <button key={v} type="button" role="tab" {...(id && { id: `${id}-tab-${v}`, "aria-controls": `${id}-panel-${v}` })} aria-selected={v === value} tabIndex={v === value ? 0 : -1} className="tab" onClick={() => onChange(v)}>{l}</button>)}
  </div>;
}
