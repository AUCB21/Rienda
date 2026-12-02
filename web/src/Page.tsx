import { ReactNode, useEffect, useRef } from "react";
import { ArrowLeft, Sidebar as SidebarIcon } from "./Dialog";
import { closePage, restoreFocus } from "./route";
import { Button, IconButton } from "./ui";

// a full page that replaces the chat column (#runs, #project/<name>), the frame Settings has: Back to chat and Esc leave it (Esc not from a field, dialog, menu or drawer),
// focus moves to the title on open and returns to where it was on close. Settings keeps its own header: its nav and Find sit in it
export default function Page({ title, onSide, sideOpen, children }: { title: string; onSide: () => void; sideOpen: boolean; children: ReactNode }) {
  const h1 = useRef<HTMLHeadingElement>(null);
  useEffect(() => {
    const was = document.activeElement as HTMLElement;
    h1.current!.focus();
    const esc = (e: KeyboardEvent) => {
      if (e.key === "Escape" && !e.defaultPrevented && !(e.target as Element).closest("input,textarea,select") && !document.querySelector("dialog[open],.menu:popover-open,.scrim:not([hidden])")) closePage();
    };
    addEventListener("keydown", esc);
    return () => { removeEventListener("keydown", esc); restoreFocus(was); };
  }, []);
  return (
    <main className="main spage">
      <header className="top">
        <IconButton label="Menu" className="top-menu" aria-expanded={sideOpen} onClick={onSide}><SidebarIcon /></IconButton>
        <Button icon={ArrowLeft} size="s" onClick={() => closePage()}>Back to chat</Button>
        <h1 ref={h1} tabIndex={-1} className="page-title">{title}</h1>
      </header>
      <div className="sbody"><div className="spane"><div className="spane-in">{children}</div></div></div>
    </main>
  );
}
