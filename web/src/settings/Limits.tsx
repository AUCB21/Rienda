import { Num, P, Sec, SLink, Spec, Toggle } from "./ui";

// the small-model limits (Local and LAN): 0 turns each one off, there is no maximum; each links to its line in the Tuning guide
const tune = (k: string, text: string): React.ReactNode => <>{text} <SLink to={"tuning/" + k}>Suggested values</SLink></>;
const LIMITS: Spec[] = [
  ["tokens_per_call", "Context tokens per tool call", tune("tokens_per_call", "A run may make context size ÷ this many tool calls (64K ÷ 512 = 128 calls). 0 means no cap."), 0, undefined, 16],
  ["fail_limit", "Failure limit", tune("fail_limit", "Failed tool calls add up; at this score the agent must write its final answer. 0 turns it off."), 0, undefined, 1],
  ["search_budget", "Searches per run", tune("search_budget", "Web searches allowed in one run. 0 turns it off."), 0, undefined, 1],
  ["search_unread", "Searches without reading", tune("search_unread", "Web searches in a row before the agent must read a page. 0 turns it off."), 0, undefined, 1],
  ["result_chars", "Tool result size (chars)", tune("result_chars", "Longer tool results are cut with a marker. The model reads roughly 400 characters a second. 0 turns it off."), 0, undefined, 1000],
  ["past_result_chars", "Old tool result size (chars)", tune("past_result_chars", "What a finished turn keeps of each tool result. 0 keeps them whole."), 0, undefined, 500],
  ["page_chars", "Page text size (chars)", tune("page_chars", "Page text the browser gives the model per visit. 0 turns it off."), 0, undefined, 1000],
];

export default function Limits({ p }: { p: P }) {
  return <Sec name="Agent limits">
    <div className="muted">Small models loop, over-search and flood their context. These keep a run on track in Local and LAN mode; Remote models don't need them. 0 turns a limit off.</div>
    <div className="grid2">{LIMITS.map(sp => <Num key={sp[0]} p={p} spec={sp} />)}</div>
    <Toggle p={p} k="all_browser_tools" title="All browser tools" desc={tune("all_browser_tools", "Give the model every browser tool, not only the few it needs. Off keeps its prompt small.")} />
    <Toggle p={p} k="verified_ending" title="Verified ending" desc={tune("verified_ending", "A forced final answer ends with Verified and Not verified lists.")} />
  </Sec>;
}
