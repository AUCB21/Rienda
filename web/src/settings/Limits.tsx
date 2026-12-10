import { useState } from "react";
import Dialog from "../Dialog";
import { Button } from "../ui";
import Tuning from "./Tuning";
import { Num, P, Sec, Spec, Toggle } from "./ui";

// the small-model limits (Local and LAN): 0 turns each one off, there is no maximum; a * marks a setting with a suggested value (the dialog at the bottom)
const star = (t: string) => <>{t}<span aria-hidden="true"> *</span></>;
const LIMITS: Spec[] = [
  ["tokens_per_call", star("Context tokens per tool call"), "A run may make context size ÷ this many tool calls (64K ÷ 512 = 128 calls). 0 means no cap.", 0, undefined, 16],
  ["fail_limit", star("Failure limit"), "Failed tool calls add up; at this score the agent must write its final answer. 0 turns it off.", 0, undefined, 1],
  ["search_budget", star("Searches per run"), "Web searches allowed in one run. 0 turns it off.", 0, undefined, 1],
  ["search_unread", star("Searches without reading"), "Web searches in a row before the agent must read a page. 0 turns it off.", 0, undefined, 1],
  ["result_chars", star("Tool result size (chars)"), "Longer tool results are cut with a marker. The model reads roughly 400 characters a second. 0 turns it off.", 0, undefined, 1000],
  ["past_result_chars", star("Old tool result size (chars)"), "What a finished turn keeps of each tool result. 0 keeps them whole.", 0, undefined, 500],
  ["page_chars", star("Page text size (chars)"), "Page text the browser gives the model per visit. 0 turns it off.", 0, undefined, 1000],
  ["subagents", "Subagents", "Up to 3 at once. 0 turns it off.", 0, 3, 1],
];

export default function Limits({ p }: { p: P }) {
  const [tips, setTips] = useState(false);
  return <>
  <Sec name="Agent limits">
    <div className="muted">Small models loop, over-search and flood their context. These keep a run on track in Local and LAN mode; Remote models don't need them. 0 turns a limit off.</div>
    <div className="grid2">{LIMITS.map(sp => <Num key={sp[0]} p={p} spec={sp} />)}</div>
    <Toggle p={p} k="all_browser_tools" title={star("All browser tools")} desc="Give the model every browser tool, not only the few it needs. Off keeps its prompt small." />
    <Toggle p={p} k="verified_ending" title={star("Verified ending")} desc="A forced final answer ends with Verified and Not verified lists." />
    <div className="flush"><Button size="s" data-suggested onClick={() => setTips(true)}>* Suggested values</Button></div>
  </Sec>
  {tips && <Dialog label="Suggested values" head scroll onClose={() => setTips(false)}><Tuning p={p} /></Dialog>}
  </>;
}
