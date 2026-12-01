import { IconButton, IconSwap, tip } from "./ui";
import { ReactNode, useEffect, useRef, useState } from "react";

const icon = (...d: string[]) => ({ className = "" }: { className?: string }) => (
  <svg className={"ic " + className} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
    {d.map(p => <path key={p} d={p} />)}
  </svg>
);
// stroke icons (paths after Lucide, ISC license), one size and weight everywhere
export const X = icon("M18 6 6 18", "m6 6 12 12");
export const Plus = icon("M12 5v14", "M5 12h14");
export const Sidebar = icon("M6 4h12a3 3 0 0 1 3 3v10a3 3 0 0 1-3 3H6a3 3 0 0 1-3-3V7a3 3 0 0 1 3-3z", "M9 4v16");
export const Search = icon("M18 11a7 7 0 1 1-14 0a7 7 0 1 1 14 0", "M20 20l-3.5-3.5");
export const Folder = icon("M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z");
export const Check = icon("M5 12l5 5 9-10");
export const More = icon("M5 12h.01", "M12 12h.01", "M19 12h.01");
export const Pencil = icon("M12 20h9", "M16.5 3.5a2.12 2.12 0 0 1 3 3L7 19l-4 1 1-4z");
export const Trash =icon("M4 7h16", "M10 11v6", "M14 11v6", "M6 7l1 13h10l1-13", "M9 7V4h6v3");
export const Sliders = icon("M4 7h9", "M17 7h3", "M4 17h3", "M11 17h9", "M17 7a2 2 0 1 1-4 0a2 2 0 1 1 4 0", "M11 17a2 2 0 1 1-4 0a2 2 0 1 1 4 0");
export const Globe = icon("M21 12a9 9 0 1 1-18 0a9 9 0 1 1 18 0", "M3 12h18", "M12 3a14 14 0 0 1 0 18", "M12 3a14 14 0 0 0 0 18");
export const Lock = icon("M7 11h10a2 2 0 0 1 2 2v5a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2v-5a2 2 0 0 1 2-2z", "M8 11V8a4 4 0 0 1 8 0v3");
export const Terminal = icon("M5 8l4 4-4 4M12 16h7");
export const File = icon("M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z", "M14 3v5h5");
// filled in the .mark (style.css); the outline is only the fallback
export const Lightbulb = icon("M15 14c.2-1 .7-1.7 1.5-2.5 1-.9 1.5-2.2 1.5-3.5A6 6 0 0 0 6 8c0 1 .2 2.2 1.5 3.5.7.7 1.3 1.5 1.5 2.5", "M9 18h6", "M10 22h4");
export const Bolt = icon("M13 2 3 14h9l-1 8 10-12h-9l1-8z");
export const Chevron = icon("M6 9l6 6 6-6");
export const Copy = icon("M11 9h7a2 2 0 0 1 2 2v7a2 2 0 0 1-2 2h-7a2 2 0 0 1-2-2v-7a2 2 0 0 1 2-2z", "M5 15V6a2 2 0 0 1 2-2h9");
export const ThumbUp = icon("M7 10v12", "M15 5.88 14 10h5.83a2 2 0 0 1 1.92 2.56l-2.33 8A2 2 0 0 1 17.5 22H4a2 2 0 0 1-2-2v-8a2 2 0 0 1 2-2h2.76a2 2 0 0 0 1.79-1.11L12 2a3.13 3.13 0 0 1 3 3.88Z");
export const ThumbDown = icon("M17 14V2", "M9 18.12 10 14H4.17a2 2 0 0 1-1.92-2.56l2.33-8A2 2 0 0 1 6.5 2H20a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2h-2.76a2 2 0 0 0-1.79 1.11L12 22a3.13 3.13 0 0 1-3-3.88Z");
export const ArrowDown =icon("M12 5v14", "m19 12-7 7-7-7");
export const ArrowUp = icon("M12 19V5", "m5 12 7-7 7 7");
export const ArrowLeft = icon("M19 12H5", "m12 19-7-7 7-7");
export const Warn = icon("m21.73 18-8-14a2 2 0 0 0-3.48 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.73-3", "M12 9v4", "M12 17h.01");
export const Cloud = icon("M17.5 19H9a7 7 0 1 1 6.71-9h1.79a4.5 4.5 0 1 1 0 9Z");
export const Undo = icon("M9 14 4 9l5-5", "M4 9h10.5a5.5 5.5 0 0 1 0 11H11");
export const Play = icon("M6 3l14 9-14 9z");
export const Stop = icon("M8 6h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2z");
export const Paperclip = icon("M21 11l-8.5 8.5a5 5 0 0 1-7-7L14 4a3.5 3.5 0 0 1 5 5l-8.5 8.5a2 2 0 0 1-3-3L15 7");
export const Download = icon("M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4", "M7 10l5 5 5-5", "M12 15V3");
export const RotateCcw = icon("M3 12a9 9 0 1 0 9-9 9.75 9.75 0 0 0-6.74 2.74L3 8", "M3 3v5h5");
export const RefreshCw = icon("M3 12a9 9 0 0 1 9-9 9.75 9.75 0 0 1 6.74 2.74L21 8", "M21 3v5h-5", "M21 12a9 9 0 0 1-9 9 9.75 9.75 0 0 1-6.74-2.74L3 16", "M8 16H3v5");
export const Upload = icon("M12 15V4M7 9l5-5 5 5", "M4 15v4a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-4");
export const Shield = icon("M12 3l8 3v6c0 4.5-3.4 8.2-8 9-4.6-.8-8-4.5-8-9V6z", "M9 12l2 2 4-4");
export const Sun = icon("M16 12a4 4 0 1 1-8 0a4 4 0 1 1 8 0", "M12 2v2", "M12 20v2", "m4.93 4.93 1.41 1.41", "m17.66 17.66 1.41 1.41", "M2 12h2", "M20 12h2", "m6.34 17.66-1.41 1.41", "m19.07 4.93-1.41 1.41");
export const Moon = icon("M12 3a6 6 0 0 0 9 9 9 9 0 1 1-9-9z");
export const OpenOut = icon("M15 3h6v6", "M10 14 21 3", "M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6");

// native modal <dialog>: focus moves in, the page behind is inert, Escape closes only the top one; focus returns on close.
// head = the one shell: a title bar with a close button, a scrolling body (the children) and an optional foot (end-aligned actions, Secondary then Primary);
// a click on the backdrop closes too. children and foot may be functions of close(), which runs the exit transition. [data-focus] takes the focus on open.
type Slot = ReactNode | ((close: () => void) => ReactNode);
export default function Dialog({ label, head, foot, className = "", onClose, children }: { label: string; head?: boolean; foot?: Slot; className?: string; onClose: () => void; children: Slot }) {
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
      {head && <div className="row mhead"><h1>{label}</h1><IconButton label="Close" onClick={shut}><X /></IconButton></div>}
      {head ? <div className="mbody">{body}</div> : body}
      {foot && <div className="foot">{fill(foot)}</div>}
    </dialog>
  );
}

// copies text; the icon turns into a check for a moment
export function CopyBtn({ text, label }: { text: string; label: string }) {
  const [ok, setOk] = useState(false);
  return <button className="iconbtn iconbtn-s" type="button" aria-label={ok ? "Copied" : label} {...tip(label)}
    onClick={() => { navigator.clipboard.writeText(text); setOk(true); setTimeout(() => setOk(false), 1200); }}>
    <IconSwap on={ok} a={<Copy />} b={<Check className="copied" />} />
  </button>;
}
