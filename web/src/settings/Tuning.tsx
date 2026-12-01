import { useEffect } from "react";
import { P, Sec } from "./ui";

const gb = (mb: number) => (mb / 1024).toFixed(1);
// the measured fits (PRODUCT.md, Model servers) and the suggested value of each limit (config.LIMITS and the usage data behind them)
const FITS = [["Qwen3.5-4B Q6_K", "64K", "4813 of 5138 MiB"], ["Qwen3.5-4B Q8_0", "24K", "4904 of 5138 MiB"]];
const TIPS: [id: string, name: string, text: string][] = [
  ["tokens_per_call", "Context tokens per tool call: 512", "A 64K context allows 128 tool calls, 24K allows 48. Lower it to stop loops sooner; 0 removes the cap."],
  ["fail_limit", "Failure limit: 6", "A run is forced to answer once its failed calls score 6. Lower it for a model that keeps retrying the same call."],
  ["search_budget", "Searches per run: 8", "In our usage data 12 of 25 searching turns went over 8, and the most was 28. Engines rate-limit a run that keeps searching."],
  ["search_unread", "Searches without reading: 3", "Three searches in a row without opening a page: the agent is told to read one first. Snippets are not research."],
  ["result_chars", "Tool result size: 24,000", "Each result costs about 60 seconds of prompt reading on a 6 GB card at full size. Raise it only with a long context and a fast GPU."],
  ["past_result_chars", "Old tool result size: 2,000", "A finished turn keeps this much of each result, so later turns start with a small prompt. 0 keeps everything."],
  ["page_chars", "Page text size: 8,000", "About 2,000 tokens a page, so 3 to 4 pages fit the Q8 context."],
  ["all_browser_tools", "All browser tools: off", "Each tool adds its schema to every prompt. Turn it on for a model with room to spare."],
  ["verified_ending", "Verified ending: on", "Costs a few tokens at the end of a forced answer and shows what was checked."],
];

export default function Tuning({ p, at }: { p: P; at?: string }) {
  const g = p.s.gpu, local = p.a.mode === "local";
  useEffect(() => { document.getElementById("tune-" + at)?.focus(); }, [at]);  // a link from Agent limits lands on its line
  return <>
    <Sec name="What fits">
      <p className="muted">Measured on a GTX 1660 Super with 6 GB, of which about 5.1 GB is free once the desktop takes its share.</p>
      <table className="ttab"><thead><tr><th scope="col">Model</th><th scope="col">Context</th><th scope="col">VRAM used</th></tr></thead>
        <tbody>{FITS.map(r => <tr key={r[0]}>{r.map((c, i) => i ? <td key={i}>{c}</td> : <th key={i} scope="row">{c}</th>)}</tr>)}</tbody></table>
      <p className="muted">Q8_0 at 28K leaves about 150 MiB spare, and at 64K it needs 5784 MiB, 650 too many.</p>
    </Sec>
    <Sec name="The rule">
      <p>Weights + KV cache (q8_0) + compute buffer ≤ free VRAM. Keep every layer on the GPU: one layer on the CPU costs 30-45% of the speed, and past the limit Windows backs the model with system RAM and generation collapses.</p>
      {local && g.model_vram != null && <p role="status">The running model uses {gb(g.model_vram)} GB VRAM, {gb(g.model_ram ?? 0)} GB system RAM.</p>}
      {!local && <p className="muted">The model runs on the server, so check its memory there and set its context window in Model.</p>}
    </Sec>
    <Sec name="Suggested values">
      <div className="muted">The defaults suit the 6 GB setup above. Each setting in Agent limits links to its line.</div>
      <div>
        <div className="item"><div><b>Context size</b><div className="muted">The largest that fits the table: 64K for Q6_K, 24K for Q8_0. It is set in the launch script.</div></div></div>
        <div className="item"><div><b>Answer token cap: 6,144</b><div className="muted">The room kept free in the context for one reply; the prompt may use the rest.</div></div></div>
        {TIPS.map(([k, name, text]) => <div key={k} id={"tune-" + k} tabIndex={-1} className="item"><div><b>{name}</b><div className="muted">{text}</div></div></div>)}
      </div>
    </Sec>
  </>;
}
