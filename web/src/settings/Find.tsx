import { KeyboardEvent, ReactNode, useState } from "react";
import { Mode } from "../api";
import { Search } from "../Dialog";
import { closePage } from "../route";

// every searchable setting: [page, title, description, only]. Picking one finds its row on that page by the exact title (a <b> or <legend>), so a renamed or removed row
// logs "no row titled" instead of silently going stale (Settings.tsx, show). only: the mode that shows it. A new row has to be added here by hand
export const INDEX: [page: string, title: string, desc: string, only?: Mode][] = [
  ["general", "Instructions", "The agent keeps these in mind in every chat."],
  ["general", "Use memory", "Give the agent what it remembers about you in every chat."],
  ["general", "Generate memory from chats", "Let the agent save facts about you while you talk."],
  ["general", "Import memory", "Paste facts, one per line, to add them to memory."],
  ["model", "Mode", "Local, LAN or Remote: where the model runs."],
  ["model", "Running model", "Start or stop a local model with its launch script.", "local"],
  ["model", "Server models", "Pick the model to run on your LAN server.", "lan"],
  ["model", "Models", "Pick the model to run.", "remote"],
  ["model", "Smart Router", "Auto-switch models on new chats and suggest a 1-click session handoff mid-chat when the task shifts."],
  ["model", "Temperature", "Sampling randomness when Think is off. Lower keeps code and tool calls deterministic."],
  ["model", "Temperature (Think)", "The same when Think is on."],
  ["model", "Top-p", "Only the likeliest words that add up to this share are considered when Think is off."],
  ["model", "Top-p (Think)", "The same when Think is on."],
  ["model", "Reasoning effort", "Low, high or max. Each model keeps its own."],
  ["model", "Answer token cap", "Longest single reply, and the room kept free in the context for it."],
  ["model", "Test", "Send a tiny message to the model and measure its speed."],
  ["providers", "Gemini key", "Used in Remote mode."],
  ["providers", "OpenAI key", "Used in Remote mode."],
  ["providers", "Models", "Add or remove a provider's models, and set their context window."],
  ["providers", "Add a provider", "Any OpenAI-compatible API."],
  ["providers", "Server URL", "Where the LAN server listens, as http://host:port/v1."],
  ["providers", "Server key", "Optional: only if the LAN server asks for one."],
  ["search", "Results per search", "How many hits a web search gives the agent."],
  ["search", "Search engine", "Start or stop the local SearXNG."],
  ["search", "Sources", "Pages the agent has read before, by site: the address, how many chats read it and when. Open one in your browser."],
  ["search", "Test search", "Run one query against the local SearXNG."],
  ["permissions", "Auto mode", "Run commands and file edits without asking in every chat (keeps Undo checkpoints; reading secrets still asks)."],
  ["permissions", "Projects and commands", "Folders the agent may write to, commands it may run there without asking, and which projects are trusted."],
  ["limits", "Context tokens per tool call", "A run may make context size ÷ this many tool calls."],
  ["limits", "Failure limit", "Failed tool calls add up; at this score the agent must write its final answer."],
  ["limits", "Searches per run", "Web searches allowed in one run."],
  ["limits", "Searches without reading", "Web searches in a row before the agent must read a page."],
  ["limits", "Tool result size (chars)", "Longer tool results are cut with a marker."],
  ["limits", "Page text size (chars)", "Page text the browser gives the model per visit."],
  ["limits", "All browser tools", "Give the model every browser tool, not only the few it needs."],
  ["limits", "Verified ending", "A forced final answer ends with Verified and Not verified lists."],
  ["limits", "Suggested values", "The suggested value of each limit. Opens its dialog."],  // no row title: Settings clicks the button (data-suggested)
  ["permissions", "Approval required for", "Tools that always ask before running."],
  ["advanced", "Command timeout (s)", "Seconds a command may run before it is stopped."],
  ["advanced", "Tool cache (days)", "How long a chat reuses identical searches and pages before refetching."],
  ["advanced", "Prompt-cache files kept", "Saved prompt caches kept on disk for fast chat switching."],
  ["runs", "Runs", "Every run, newest first, with how it ended. A row opens its chat at that turn."],
  ["advanced", "System prompt", "The base instructions the agent starts every chat with."],
];

// the "Search settings" combobox; while it has text its results replace the page list (children). pages: the visible [key, label]
export default function Find({ pages, mode, onPick, children }: { pages: readonly (readonly [string, string])[]; mode: Mode; onPick: (page: string, title: string) => void; children: ReactNode }) {
  const [q, setQ] = useState(""), [i, setI] = useState(0);
  const n = q.trim().toLowerCase(), label = Object.fromEntries(pages);
  const res = n ? INDEX.filter(([pg, t, d, only]) => pg in label && (!only || only === mode) && (t + " " + d).toLowerCase().includes(n))
    .sort((a, b) => +!a[1].toLowerCase().includes(n) - +!b[1].toLowerCase().includes(n)) : [];  // title matches first
  const pick = (r: (typeof res)[number]) => { setQ(""); onPick(r[0], r[1]); };
  const key = (e: KeyboardEvent) => {
    if (e.key === "ArrowDown" || e.key === "ArrowUp") { e.preventDefault(); if (res.length) setI((i + (e.key === "ArrowDown" ? 1 : res.length - 1)) % res.length); }
    else if (e.key === "Enter" && res[i]) { e.preventDefault(); pick(res[i]); }
    else if (e.key === "Escape") { e.preventDefault(); if (q) setQ(""); else closePage(); }  // the page's own Esc ignores fields: the second Esc closes from here
  };
  return <>
    <div className="sfind"><Search className="ic-s" />
      <input role="combobox" aria-label="Search settings" aria-autocomplete="list" aria-expanded={res.length > 0} aria-controls="sf-list" aria-activedescendant={res.length ? "sf-" + i : undefined}
        autoComplete="off" placeholder="Search in settings" value={q} onChange={e => { setQ(e.target.value); setI(0); }} onKeyDown={key} /></div>
    {!n ? children : res.length ? <div id="sf-list" role="listbox" aria-label="Matching settings" className="find-results">
      {res.map((r, j) => <div key={r[0] + r[1]} id={"sf-" + j} role="option" aria-selected={j === i} className="ri find-opt" onMouseDown={e => e.preventDefault()} onClick={() => pick(r)}>
        <span>{r[1]}</span><span className="muted">{label[r[0]]}</span></div>)}</div>
      : <div className="muted" role="status">No settings match</div>}
  </>;
}
