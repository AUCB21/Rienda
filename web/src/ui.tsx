import type { ButtonHTMLAttributes, Ref } from "react";

// icon-only button: label doubles as aria-label and tooltip unless a separate title is given
export const IconButton = ({ label, title = label, className = "", ...p }: { label: string; title?: string; ref?: Ref<HTMLButtonElement> } & ButtonHTMLAttributes<HTMLButtonElement>) =>
  <button {...p} className={"iconbtn" + (className && " " + className)} aria-label={label} title={title} />;
