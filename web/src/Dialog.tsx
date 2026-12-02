import { IconButton, IconSwap, tip } from "./ui";
import { ReactNode, useEffect, useRef, useState } from "react";

const icon = (...d: string[]) => Object.assign(({ className = "" }: { className?: string }) => (
  <svg className={"ic " + className} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
    {d.map(p => <path key={p} d={p} />)}
  </svg>
), { d });  // .d: the paths, for md.tsx, which draws the same icons as strings
// stroke icons, one size (--ic) and weight (--ic-stroke) everywhere. Paths are from Tabler Icons (MIT license, tabler.io/icons); the few Tabler lacks (More, Pencil, Trash, Lightbulb, Copy, ThumbUp/Down, ArrowDown, Undo, RotateCcw, RefreshCw, OpenOut) keep their earlier outline paths
export const X = icon("M18 6l-12 12", "M6 6l12 12");
export const Plus = icon("M12 5l0 14", "M5 12l14 0");
export const Sidebar = icon("M4 4m0 2a2 2 0 0 1 2 -2h12a2 2 0 0 1 2 2v12a2 2 0 0 1 -2 2h-12a2 2 0 0 1 -2 -2z", "M9 4l0 16");
export const Search = icon("M10 10m-7 0a7 7 0 1 0 14 0a7 7 0 1 0 -14 0", "M21 21l-6 -6");
export const Folder = icon("M5 4h4l3 3h7a2 2 0 0 1 2 2v8a2 2 0 0 1 -2 2h-14a2 2 0 0 1 -2 -2v-11a2 2 0 0 1 2 -2");
export const Check = icon("M5 12l5 5l10 -10");
export const More = icon("M5 12h.01", "M12 12h.01", "M19 12h.01");
export const Pencil = icon("M12 20h9", "M16.5 3.5a2.12 2.12 0 0 1 3 3L7 19l-4 1 1-4z");
export const Trash =icon("M4 7h16", "M10 11v6", "M14 11v6", "M6 7l1 13h10l1-13", "M9 7V4h6v3");
export const Sliders = icon("M14 6m-2 0a2 2 0 1 0 4 0a2 2 0 1 0 -4 0", "M4 6l8 0", "M16 6l4 0", "M8 12m-2 0a2 2 0 1 0 4 0a2 2 0 1 0 -4 0", "M4 12l2 0", "M10 12l10 0", "M17 18m-2 0a2 2 0 1 0 4 0a2 2 0 1 0 -4 0", "M4 18l11 0", "M19 18l1 0");
export const Gear = icon("M10.325 4.317c.426 -1.756 2.924 -1.756 3.35 0a1.724 1.724 0 0 0 2.573 1.066c1.543 -.94 3.31 .826 2.37 2.37a1.724 1.724 0 0 0 1.065 2.572c1.756 .426 1.756 2.924 0 3.35a1.724 1.724 0 0 0 -1.066 2.573c.94 1.543 -.826 3.31 -2.37 2.37a1.724 1.724 0 0 0 -2.572 1.065c-.426 1.756 -2.924 1.756 -3.35 0a1.724 1.724 0 0 0 -2.573 -1.066c-1.543 .94 -3.31 -.826 -2.37 -2.37a1.724 1.724 0 0 0 -1.065 -2.572c-1.756 -.426 -1.756 -2.924 0 -3.35a1.724 1.724 0 0 0 1.066 -2.573c-.94 -1.543 .826 -3.31 2.37 -2.37c1 .608 2.296 .07 2.572 -1.065z", "M9 12a3 3 0 1 0 6 0a3 3 0 0 0 -6 0");
export const Globe = icon("M3 12a9 9 0 1 0 18 0a9 9 0 0 0 -18 0", "M3.6 9h16.8", "M3.6 15h16.8", "M11.5 3a17 17 0 0 0 0 18", "M12.5 3a17 17 0 0 1 0 18");
export const Lock = icon("M5 13a2 2 0 0 1 2 -2h10a2 2 0 0 1 2 2v6a2 2 0 0 1 -2 2h-10a2 2 0 0 1 -2 -2v-6z", "M11 16a1 1 0 1 0 2 0a1 1 0 0 0 -2 0", "M8 11v-4a4 4 0 1 1 8 0v4");
export const Terminal = icon("M8 9l3 3l-3 3", "M13 15l3 0", "M3 4m0 2a2 2 0 0 1 2 -2h14a2 2 0 0 1 2 2v12a2 2 0 0 1 -2 2h-14a2 2 0 0 1 -2 -2z");
export const File = icon("M14 3v4a1 1 0 0 0 1 1h4", "M17 21h-10a2 2 0 0 1 -2 -2v-14a2 2 0 0 1 2 -2h7l5 5v11a2 2 0 0 1 -2 2z");
// filled in the .mark (style.css); the outline is only the fallback
export const Lightbulb = icon("M15 14c.2-1 .7-1.7 1.5-2.5 1-.9 1.5-2.2 1.5-3.5A6 6 0 0 0 6 8c0 1 .2 2.2 1.5 3.5.7.7 1.3 1.5 1.5 2.5", "M9 18h6", "M10 22h4");
export const Bolt = icon("M13 3l0 7l6 0l-8 11l0 -7l-6 0l8 -11");
export const Chevron = icon("M6 9l6 6l6 -6");
export const Copy = icon("M11 9h7a2 2 0 0 1 2 2v7a2 2 0 0 1-2 2h-7a2 2 0 0 1-2-2v-7a2 2 0 0 1 2-2z", "M5 15V6a2 2 0 0 1 2-2h9");
export const ThumbUp = icon("M7 10v12", "M15 5.88 14 10h5.83a2 2 0 0 1 1.92 2.56l-2.33 8A2 2 0 0 1 17.5 22H4a2 2 0 0 1-2-2v-8a2 2 0 0 1 2-2h2.76a2 2 0 0 0 1.79-1.11L12 2a3.13 3.13 0 0 1 3 3.88Z");
export const ThumbDown = icon("M17 14V2", "M9 18.12 10 14H4.17a2 2 0 0 1-1.92-2.56l2.33-8A2 2 0 0 1 6.5 2H20a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2h-2.76a2 2 0 0 0-1.79 1.11L12 22a3.13 3.13 0 0 1-3-3.88Z");
export const ArrowDown =icon("M12 5v14", "m19 12-7 7-7-7");
export const Enter = icon("M18 6v6a3 3 0 0 1 -3 3h-11", "M8 11l-4 4l4 4");
export const ArrowLeft = icon("M5 12l14 0", "M5 12l6 6", "M5 12l6 -6");
export const Warn = icon("M12 9v4", "M10.363 3.591l-8.106 13.534a1.914 1.914 0 0 0 1.636 2.871h16.214a1.914 1.914 0 0 0 1.636 -2.87l-8.106 -13.536a1.914 1.914 0 0 0 -3.274 0z", "M12 16h.01");
export const Cloud = icon("M6.657 18c-2.572 0 -4.657 -2.007 -4.657 -4.483c0 -2.475 2.085 -4.482 4.657 -4.482c.393 -1.762 1.794 -3.2 3.675 -3.773c1.88 -.572 3.956 -.193 5.444 1c1.488 1.19 2.162 3.007 1.77 4.769h.99c1.913 0 3.464 1.56 3.464 3.486c0 1.927 -1.551 3.487 -3.465 3.487h-11.878");
export const Undo = icon("M9 14 4 9l5-5", "M4 9h10.5a5.5 5.5 0 0 1 0 11H11");
export const Play = icon("M7 4v16l13 -8z");
export const Stop = icon("M5 5m0 2a2 2 0 0 1 2 -2h10a2 2 0 0 1 2 2v10a2 2 0 0 1 -2 2h-10a2 2 0 0 1 -2 -2z");
export const ListCheck = icon("M3.5 5.5l1.5 1.5l2.5 -2.5", "M3.5 11.5l1.5 1.5l2.5 -2.5", "M3.5 17.5l1.5 1.5l2.5 -2.5", "M11 6l9 0", "M11 12l9 0", "M11 18l9 0");
export const Paperclip = icon("M15 7l-6.5 6.5a1.5 1.5 0 0 0 3 3l6.5 -6.5a3 3 0 0 0 -6 -6l-6.5 6.5a4.5 4.5 0 0 0 9 9l6.5 -6.5");
export const RotateCcw = icon("M3 12a9 9 0 1 0 9-9 9.75 9.75 0 0 0-6.74 2.74L3 8", "M3 3v5h5");
export const RefreshCw = icon("M3 12a9 9 0 0 1 9-9 9.75 9.75 0 0 1 6.74 2.74L21 8", "M21 3v5h-5", "M21 12a9 9 0 0 1-9 9 9.75 9.75 0 0 1-6.74-2.74L3 16", "M8 16H3v5");
export const Upload = icon("M4 17v2a2 2 0 0 0 2 2h12a2 2 0 0 0 2 -2v-2", "M7 9l5 -5l5 5", "M12 4l0 12");
export const Shield = icon("M11.46 20.846a12 12 0 0 1 -7.96 -14.846a12 12 0 0 0 8.5 -3a12 12 0 0 0 8.5 3a12 12 0 0 1 -.09 7.06", "M15 19l2 2l4 -4");
export const Sun = icon("M12 12m-4 0a4 4 0 1 0 8 0a4 4 0 1 0 -8 0", "M3 12h1m8 -9v1m8 8h1m-9 8v1m-6.4 -15.4l.7 .7m12.1 -.7l-.7 .7m0 11.4l.7 .7m-12.1 -.7l-.7 .7");
export const Moon = icon("M12 3c.132 0 .263 0 .393 0a7.5 7.5 0 0 0 7.92 12.446a9 9 0 1 1 -8.313 -12.454z");
export const OpenOut = icon("M15 3h6v6", "M10 14 21 3", "M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6");

// the brand mark: an ink R (--t-hi) with accent swooshes, dot and leg, no tile. Hand-drawn from the logo; the tiled teal icon is only for the OS. Decorative: "Rienda" follows it
export const Logo = ({ className = "" }: { className?: string }) => (
  <svg className={"logo " + className} viewBox="0 0 24 24" fill="none" aria-hidden="true">
    <g stroke="currentColor" strokeWidth="3.2"><path d="M7.2 1.3V9M7.2 17.6V22.7" /><path d="M7.2 2.9H15.1A6 6 0 0 1 15.1 14.8Q11.9 14.8 10.4 18.1" /></g>
    <g className="logo-a" stroke="currentColor" strokeWidth="1.8"><path d="M.5 14.5C5.4 14.1 8.5 11 11.6 8.3M.5 18.8C5.4 18.5 8.8 14.5 12.5 11.2" /><circle cx="15" cy="8.9" r="1.9" fill="currentColor" stroke="none" /><path d="M16.3 17.7L19.3 16.7L23.5 22.7H19.8z" fill="currentColor" stroke="none" /></g>
  </svg>
);

// native modal <dialog>: focus moves in, the page behind is inert, Escape closes only the top one; focus returns on close.
// head = the one shell: a title bar with a close button, a scrolling body (the children) and an optional foot (end-aligned actions, Secondary then Primary);
// scroll makes the body itself a focusable, named scroll region (a long read-only body); a click on the backdrop closes too. children and foot may be functions of close(), which runs the exit transition. [data-focus] takes the focus on open.
type Slot = ReactNode | ((close: () => void) => ReactNode);
export default function Dialog({ label, head, scroll, foot, className = "", onClose, children }: { label: string; head?: boolean; scroll?: boolean; foot?: Slot; className?: string; onClose: () => void; children: Slot }) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const back = document.activeElement as HTMLElement;
    ref.current!.showModal();
    ref.current!.querySelector<HTMLElement>("[data-focus]")?.focus();
    return () => back.focus();
  }, []);
  // close() starts the exit transition; unmount only once it has finished
  const shut = () => { const d = ref.current!; d.close(); Promise.allSettled(d.getAnimations({ subtree: true }).map(a => a.finished)).then(onClose); };
  const fill = (s: Slot) => typeof s === "function" ? s(shut) : s;
  const body = fill(children);
  return (
    <dialog ref={ref} className={"modal " + className} aria-label={label}
      onCancel={e => (e.preventDefault(), shut())} onClick={e => e.target === e.currentTarget && shut()}>
      {head && <div className="hbar lg"><h1>{label}</h1><IconButton label="Close" onClick={shut}><X /></IconButton></div>}
      {head ? <div className="mbody" {...scroll && { role: "region", "aria-label": label, tabIndex: 0 }}>{body}</div> : body}
      {foot && <div className="foot">{fill(foot)}</div>}
    </dialog>
  );
}

// copies text; the icon turns into a check for a moment
export function CopyBtn({ text, label }: { text: string; label: string }) {
  const [ok, setOk] = useState(false);
  return <button className="iconbtn" type="button" aria-label={ok ? "Copied" : label} {...tip(label)}
    onClick={() => { navigator.clipboard.writeText(text); setOk(true); setTimeout(() => setOk(false), 1200); }}>
    <IconSwap on={ok} a={<Copy />} b={<Check className="copied" />} />
  </button>;
}
