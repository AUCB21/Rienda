import type { ButtonHTMLAttributes, Ref } from "react";
import { flushSync } from "react-dom";

// runs a state change inside a view transition (crossfade of the old and new page); flushSync commits it before the new snapshot. Without support: just runs it
export const vt = (f: () => void) => document.startViewTransition ? void document.startViewTransition(() => flushSync(f)) : f();

// icon-only button: label doubles as aria-label and tooltip unless a separate title is given
export const IconButton = ({ label, title = label, className = "", ...p }: { label: string; title?: string; ref?: Ref<HTMLButtonElement> } & ButtonHTMLAttributes<HTMLButtonElement>) =>
  <button {...p} className={"iconbtn" + (className && " " + className)} aria-label={label} title={title} />;
