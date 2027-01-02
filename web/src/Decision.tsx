// The card a run waits on (a question or an approval) and the one line it leaves behind.
import { KeyboardEvent, memo, useEffect, useId, useRef, useState } from "react";
import { Chevron, Enter, Shield, ShieldAlert, Warn } from "./Dialog";
import { Md } from "./md";
import { askMeta, askOptions, askParts } from "./thread.ts";
import type { Item } from "./api";
import { Button } from "./ui";

export const allowed = (label: string) => label.replace(/^(Always a|A)llow\b/, "$1llowed");  // past tense: "Allow once" -> "Allowed once"
// the one-line outcome, live or saved: what was decided and the command or question (struck through when denied)
export const Done = memo(function Done({ text, label, deny, at, question }: { text: string; label: string; deny: boolean; at?: string; question?: boolean }) {
  const { head, body } = askParts(text);
  const verb = question ? `Answered: ${label}` : deny ? "Denied" : allowed(label);
  return <div className={"decision" + (deny ? " is-deny" : "")}>{!question && <Shield className="ic-s" />}<span>{verb}</span>
    <span className="decision-text mono">{question ? head : body.replaceAll("\n", " ") || head}</span>{at && <span className="muted" title={at}>{at.slice(11, 16)}</span>}</div>;
});

// The focused row is the selection, so keys act only while the focus is in the card: nothing outside it can answer.
// The field is the way out of the listed options: another answer to a question, a denial (with an instruction for the agent) on an approval.
export const Ask = memo(function Ask({ it, choose }: { it: Item; choose: (it: Item, v: string, feedback?: string) => void }) {
  const card = useRef<HTMLDivElement>(null), id = useId();
  const [reply, setReply] = useState(""), [more, setMore] = useState(false);
  // a new card comes into view and takes the focus, unless the user is typing (then the role=alert text only announces it)
  useEffect(() => {
    card.current?.scrollIntoView({ block: "nearest" });
    if (!document.activeElement?.matches("input,textarea")) card.current?.querySelector<HTMLElement>(".ri, input")!.focus({ preventScroll: true });
  }, []);
  if (it.chosen) return <Done text={it.text} label={it.chosen} deny={!it.question && it.chosen === it.options!.deny} question={it.question} />;
  const m = it.question ? null : askMeta(it.text), opts = askOptions(it.options!, it.question), text = reply.trim();
  const near = opts.filter(o => !o.broad), broad = opts.filter(o => o.broad), shown = more ? opts : near;
  const row = (o: typeof opts[number]) => <button key={o.id} type="button" className="ri" title={it.options![o.id]} onClick={() => choose(it, o.id)}>
    <kbd aria-hidden>{shown.indexOf(o) + 1}</kbd><span className="ask-l"><span>{o.label}</span>{o.hint && <small>{o.hint}</small>}</span><Enter />
  </button>;
  const keys = (e: KeyboardEvent<HTMLDivElement>) => {
    if (e.ctrlKey || e.metaKey || e.altKey || e.nativeEvent.isComposing) return;
    const all = [...e.currentTarget.querySelectorAll<HTMLElement>(".ri, input")], field = e.target instanceof HTMLInputElement;
    const step = e.key === "ArrowDown" || !field && e.key === "j" ? 1 : e.key === "ArrowUp" || !field && e.key === "k" ? -1 : 0;
    if (step) { e.preventDefault(); all.at((all.indexOf(e.target as HTMLElement) + step) % all.length)!.focus(); }
    else if (e.key === "Escape" && (field || m)) { e.preventDefault(); if (field) all[0].focus(); else choose(it, "deny"); }
    else if (field) return;
    else if (e.repeat && e.key === "Enter") e.preventDefault();  // a held Enter must not answer the next card too
    else if (!e.repeat && /^[1-9]$/.test(e.key) && shown[+e.key - 1]) { e.preventDefault(); choose(it, shown[+e.key - 1].id); }
  };
  return <div ref={card} className="panel ask" role="group" aria-labelledby={id} onKeyDown={keys}>
    <span className="sr" role="alert">{m ? `Approval needed: ${m.title}` : `Question: ${it.text.split("\n")[0]}`}</span>
    <div className="ask-head">
      <div className="ask-t">{m && <ShieldAlert />}<span id={id}>{m ? m.title : "Question"}</span>{m?.cwd && <span className="ask-cwd mono" title={m.cwd}>{m.cwd}</span>}</div>
      {!m && <div className="md ask-q"><Md text={it.text} /></div>}
    </div>
    {m && <div className="ask-cmd mono">{m.shell && <span aria-hidden>$</span>}<code>{m.command}</code></div>}
    {m?.why && <div className="ask-why"><Warn />{m.why}</div>}
    {!!opts.length && <div className="ask-list">
      {near.map(row)}
      {!!broad.length && <button type="button" className="ri" aria-expanded={more} onClick={() => setMore(!more)}><kbd /><span className="ask-l">More ways to allow</span><Chevron className="chev" /></button>}
      {more && broad.map(row)}
    </div>}
    <form className="ask-a" onSubmit={e => { e.preventDefault(); if (m) choose(it, "deny", text || undefined); else choose(it, text); }}>
      <input type="text" value={reply} onChange={e => setReply(e.target.value)} {...(l => ({ placeholder: l, "aria-label": l }))(m ? "Tell the agent what to do instead" : opts.length ? "Type another answer" : "Type a reply")} />
      <Button type="submit" variant={text ? "primary" : "text"} disabled={!m && !text}>{!m ? "Reply" : text ? "Deny and steer" : <>Deny<kbd aria-hidden>Esc</kbd></>}</Button>
    </form>
  </div>;
});
