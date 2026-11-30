# Product — Rienda

What the product is, how it works, and how to work on it ("Working on it", at the end).

<!-- impeccable:product-schema 1 -->

## Platform

web

## What this is

Rienda: a single-user autonomous coding+research agent, open source (MIT, github.com/AUCB21/Rienda). FastAPI backend
(`backend/main.py`, uvicorn on `127.0.0.1:8000`) serves a React/Vite UI (`web/`, built to `web/dist`). The model runs in
one of three modes, one at a time, with no fallback between them (`settings.json` `mode`, `backend/llm.py`):
- **Local:** a `llama-server` this PC starts (`llama/run_*.sh`, OpenAI-compatible API at `127.0.0.1:9931`).
- **LAN:** an OpenAI-format server on your network (llama-server, Ollama, vLLM or LM Studio) at `LAN_URL`.
- **Remote:** a cloud provider called directly: Gemini now, Anthropic and OpenAI in later versions.

The reference setup is text-only Qwen3.5-4B, up to 64K ctx, on a 6 GB GTX 1660 Super. One model, one slot, one run per chat.
SearXNG in Docker (`localhost:8888`, one shared `ollama-searxng` container) for web search; Playwright MCP
(`npx @playwright/mcp@0.0.86 --headless --isolated`, pinned, spawned per run) for the browser. Windows only (Git Bash, `taskkill`).

## Users

Each install serves one person on their own Windows PC. Two kinds of user:
- someone with a small GPU (4-8 GB) who wants a private agent that runs entirely on their machine;
- someone with a provider API key (Gemini's free tier first) or a stronger model on a LAN server.

The owner's setup above is the reference and the benchmark.

## Positioning

- **Privacy, stated per mode:**
  - Local: nothing leaves the PC.
  - LAN: prompts, code and files go to the server on your network, nowhere else.
  - Remote: what you send goes to the provider. On Gemini's free tier, Google may use it to improve its products and
    human reviewers may read it.
  - Search (SearXNG), the browser and memory stay on the PC in every mode.
- **Small models first:** every choice serves prompt-token economy for a 4B-9B model reading prompts at ~250 t/s (exact
  token counting, compaction, cache slots). The small-model limits are tunable in Local and LAN and off in Remote.
- **No middlemen:** each provider is called directly, with no proxy, gateway or extra package. Keys live in
  `%APPDATA%\Rienda\.env` and never reach the shell environment, logs, events or the UI.
- **Free to run locally:** no per-token cost, so long research runs and retries cost only time. Remote costs what the
  provider charges (Gemini's free tier: nothing, within its limits).

## Operating Context

Daily driver in the Edge `--app` window. Use split: ~70% agentic coding in `C:/Projects/<name>`, ~25% deep web
research, ~5% misc. English UI.

## Evidence on Hand

- Model selection (13 behaviour checks + `tsc --strict`): "Model servers" below.
- Raw logs: `etc/agent.db`, `etc/agent.log`, `etc/llama.log`.
- Benchmark (2026-11-26): results summarized below.

### Benchmark, 2026-11-26 (`main` vs `v2`, Qwen3.5-4B Q6 64K)
The harness ran `loop.run` in-process with approvals auto-"once", a 30-min cap per run, and checkout order alternating
per round. Prompt tokens are the ones llama-server actually processed.

Tasks:
- **py-bugfix:** LeetCode #3 and #33 (Medium), one subtle bug each. 5 checks, including exhaustive hidden tests and an
  O(log n) read counter.
- **research:** llama.cpp facts. 6 checks, including "every cited URL was read".
- **react-table:** `tsc --strict` plus 13 Playwright behaviour checks.

| Task (score per run) | `main` before | `v2` before | `main` after | `v2` after |
|---|---|---|---|---|
| react-table /14 | 6, 3 | 3, 4 (one hit the 128-call cap) | 0, 4 (hung), 14, 4 · mean 5.5 | 10, 10, 9, 10, 2, 10 · mean 8.5 |
| py-bugfix /5 | 5, 2 | 5, 2 (one looped 30 min) | 3, 5 | 5, 2 |
| research /6 | 4, 6 | 6, 6 | 5, 6 | 6, 6 |

- **"Before"** is phases 1, 2 and 4.
- **"After"** adds the stop-signal fixes, the Verified / Not verified forced answers and the `shell()` hang fix on `v2`.
  `main` got the hang fix too.
- The last 2 React runs and the after-rows for py-bugfix and research also include 3.1.
- **Q8 28K, React, before the fixes:** `main` 3 and 8, `v2` 4 and 4.

What it showed:
- The 4B model's run-to-run variance dominates single runs.
- `v2`'s gain is consistency. React passes everything except sorting in 5 of 6 runs, and research cites only pages it
  read.
- Sorting with aria-sort is the sub-feature the model can't land reliably; it broke differently in each run.
- A text-only reply ends the run, even mid-reasoning: one py-bugfix run stopped after "Still failing. Let me trace…".
- 3.1 cut the fixed prompt prefix from 4,712 to 3,892 tokens, with no regression attributable to it.

## Product Principles

- Measure before changing: removals, caps and model choices rest on usage data and the benchmark set, not taste.
- Every token earns its place: prompt reading is the bottleneck, so a feature that adds prompt tokens must pay for itself.
- The user stays in control: approvals, web-taint pausing trust, checkpoints and undo; the agent never acts beyond what
  was granted.

## Modules

All Python lives in `backend/` and runs as `python backend/main.py`, which puts `backend/` on the import path:
imports stay flat (`import config as C`, `from tools import ...`). `config.HOME` is the repo root, so `etc/`, `out/`,
`checkpoints/` and `web/` stay there.

| File | Lines | What it does |
|---|---|---|
| `main.py` | 587 | FastAPI routes, SSE streaming, run orchestration (`RUNS`, `STEER`, `TASKS`), startup, `undo` CLI |
| `config.py` | 388 | Paths (`C.NAME`), knobs, settings keyed by mode, `.env` keys (`ENV`, never `os.environ`), permissions, web taint, memory facts/notes |
| `llm.py` | 220 | The model call: `PROVIDERS`, `active()` (provider, model, context, resolved once per run), `window()` (a Remote model's context window read from its provider, cached per process), `verbatim()` (the provider's error message, Gemini's list-shaped body unwrapped), `client()`, `stream()` (normalized deltas), `complete()`, token counts (Local exact, others estimated and calibrated from usage), `get_models()` |
| `loop.py` | 629 | `run()`, system prompt, context budget (`budget` events), compaction, MCP spawn, tool dispatch, prompt-cache slots (Local) |
| `history.py` | 251 | SQLite chat store, FTS5 search, vector search, hybrid recall, cache, rating, chat meta |
| `services.py` | 190 | SearXNG start/stop, llama-server start/stop, embedding server, GPU sampler (`GPU`, see "GPU and spill") |
| `tools/__init__.py` | | Imports all tool modules; exports `TOOLS` dict |
| `tools/guard.py` | 40 | `@guard.tool(desc, props, required)` decorator, approval flow, `TOOLS` registry |
| `tools/recall.py` | 19 | `recall(query)`: hybrid search of past chats, web-taint propagation |
| `tools/read.py` | 99 | `list_dir`, `read_file` (char offset or line range), `outline` (tree-sitter symbols) |
| `tools/write.py` | 156 | `remember`, `write_file`, `edit_file`, `delete_file`, write sandbox |
| `tools/search.py` | 102 | `search` (regex), `find_files` (glob); `walk(path, glob, skip)` is shared with `/api/files` |
| `tools/shell.py` | 176 | `run_command`, `command_output`, `stop_command`, background dev servers, AGENT.md `check:` |
| `tools/web.py` | 99 | `web_search` (SearXNG, cached per chat), `fetch_page` (HTTP + trafilatura + BM25 passages, cached per chat), `read_page` (Playwright MCP) |
| `tools/checkpoint.py` | 148 | Git snapshots before writes (a failed one refuses the write), undo; `ignored()` (what git ignores there) and `changes()` (+N −M and the patch of files against the newest checkpoint, via a temp index) for the Files tab |
| `test_agent.py` | 1520 | Single-file test suite; must print `ok` (~25 s) |

Shared paths/knobs: `import config as C`, tests repoint them (`config.OUT = ...`). Patch a name on the module that owns it.

## How a run works

1. `POST /api/run` (`main.api_run`): 409 if the chat already runs. Creates `RUNS[chat]`, starts `work()` as a task,
   streams events to the caller over SSE. Other tabs/reloads join with `POST /api/attach` (replays the run's events).
2. `loop.run()`: resolves the model once (`llm.active()`: Local reads `/props`; LAN takes the model and its context
   window from settings; Remote takes the model from settings and its window from the provider, `llm.window()`), spawns Playwright MCP, restores the chat's prompt-cache slot (Local), builds the
   system prompt (memory facts, project, tools), emits `meta` (`steps` is null when there's no tool-call cap).
   Outside Local a provider error ends the run with the provider's own message: no retry, no fallback.
3. Each step: drain steering messages (`inject`), check the tool-call cap / answer-now, compact if needed, trim old tool
   results to the budget, stream the model call (`reasoning`, `content`, `progress` throttled to 0.25 s).
4. Tool calls: loop guard (same call 3 times; see "Stop signals" below), direct tools from `TOOLS`, approval via `guard.approve` (emits `confirm`,
   waits for `/api/confirm`, emits `approval`), else MCP `call_tool`. Emits `tool` then `result`. After a step that
   changed files in the selected project, its AGENT.md `check: <command>` runs once (run_command's approvals); the
   result (`CHECK <cmd>: exit 0`, or the output with the changed files' lines first, ≤3000 chars) is appended to the
   step's last write result and `result` is emitted again. Research guards: 3 `web_search`es without a good
   `fetch_page`/`read_page`/navigate are refused (`search_unread`, 3), and `search_budget` = 8 searches per run; both are
   per-mode settings, 0 = off (Remote's default).
5. No tool calls → source ledger check: answer URLs (not localhost) that no successful `fetch_page`/`browser_navigate`
   in this chat read get one corrective user message and the loop goes on; still there on the next answer → a `warn`
   event (in the trace, "unverified source"). The ledger comes from the chat's messages (`loop.read_urls`), no table.
   Then save the slot, return. `main` saves the turn (`history.add_to_history`, then embeds it), emits `done`
   (or `error` / `stopped`).

Event types: `meta`, `step`, `progress`, `reasoning`, `content`, `tool`, `result`, `stats`, `confirm`, `approval`,
`inject`, `diff`, `draft`, `budget` (context use per model call), `nar` (checkpoint note), `warn` (unverified sources), `done`, `error`, `stopped`. `progress`/`stats` are coalesced in the replay buffer.
The list is a checked contract: `config.EVENTS` (`main.emit` asserts each type) and `web/src/api.ts` `Ev` (App's `handle`
is an exhaustive `switch`; an unknown type throws, a `result`/`draft` for a missing step throws naming it).

### Context management (adapts to the server's n_ctx)

- Exact counts, no estimates: before each model call the prompt (messages + tool schemas) is rendered with
  llama-server's `/apply-template` and counted with `/tokenize` (`loop.prompt_tokens`, ~80 ms at 52K tokens; matches the
  server's own `prompt_tokens`). Limit: `n_ctx − answer_tokens` (setting, default 6144, left for the reply).
- Over the limit: the oldest tool results are elided first (never the newest), each counted exactly. Still over: the
  older middle of the turn is summarized by the model (the last 6 messages stay). Still over: the run fails loudly.
  Manual: `/api/compact` (reports exact before/after tokens).
- Each model call emits `budget` `{n, limit, n_ctx, parts}` (`parts`: n split by each part's share of characters).
  The last one is saved in the turn's stats. The Run tab draws it as the context bar: amber at ≥70% of the limit,
  red at ≥90%, because auto-compact (and often a failing run) is near.
- Tool-call cap: `n_ctx // tokens_per_call` (setting, 512). At the cap, after 6 failed calls, or on answer-now:
  one final turn without tools.
- Stop signals (v2 extra, from the 2026-11-26 benchmark traces, where two runs looped 30 min / to the cap unnoticed):
  - Failure score: +1 per failed result, −1 per success, forced answer at 6. Failed = `ERROR…`, denied, or a
    `browser_*` result containing `### Error` (Playwright reports errors as results).
  - A step's writes are scored after its AGENT.md check: a failing (or denied) check makes the step +1 however many
    edits it had; otherwise each write −1.
  - A write that changes nothing is an `ERROR` (`write_any` "no change", `edit_file` old == new), so it neither scores
    as progress nor resets the repeat guard.
  - Repeat guard: the 3rd identical (tool, args) call is refused. A real file change clears it; a successful
    `BROWSER_ACTIONS` call (click/type/navigate) clears only the `BROWSER_LOOKS` entries
    (snapshot/console/evaluate), so re-looking after a page change is allowed but the same action 3× is not.
  - Forced final answers: the capped turn tells the model to end with "Verified:" (only what a tool result showed)
    and "Not verified:" lists; when the cap or the failure score (not answer-now) ended the run, a `warn` "answered
    after …: claims may be unverified" goes to the page and the trace.
- Saved turns keep tool results cut to 2000 chars, args to 500. One result is capped at 24,000 chars.

## Tools and permissions

| Tool | Approval |
|---|---|
| `remember` | none (hidden when memory generation is off) |
| `list_dir`, `read_file` | none; secret-looking file names ask once/deny |
| `search`, `find_files`, `outline`, `web_search`, `fetch_page`, `read_page`, `recall` | none (`fetch_page`: http(s) only) |
| `write_file`, `edit_file`, `delete_file` | once/always/deny unless the project is granted; checkpoint first (a failed checkpoint refuses the call; a new folder has nothing to snapshot); a write that changes nothing is an error |
| `run_command`, `command_output`, `stop_command` | once/always/everywhere/trust/deny unless an allowed prefix matches |
| Playwright `browser_*` | none, except `browser_run_code_unsafe` and `browser_file_upload` (once/deny, every time). Only six are offered to the model (`BROWSER_TOOLS`: navigate, snapshot, click, type, evaluate, console_messages); back/press_key/wait_for/resize/emulate_media were dropped (plan 3.1, about 800 schema tokens per cache miss) |

- `etc/permissions.json`: `C:/Projects/<name>` → `{allow: [command prefixes], trust?, meta?}`. The `"*"` key holds
  machine-wide prefixes (never trust).
- Chained or redirected commands always ask.
- **Web taint**: a chat that used a web tool (or recalled a web turn) is tainted; trust no longer skips command prompts.
- Write sandbox (`write.py`): only under `C:/Projects`. The agent may edit this repo's `web/` but never its own top-level
  `backend/`, `.venv`, `checkpoints/`, `run.sh`, permissions, settings, DB or memory.

## API endpoints

| Method | Path | What |
|---|---|---|
| GET | `/api/status` | Health, mode, `last_error` (the newest provider error, until the next success), models, chats list, active runs, servers (model and SearXNG probed concurrently: ~2 s when both are down), the latest GPU reading; each call keeps the GPU sampler awake. Health per mode: Local probes llama-server, LAN `GET {LAN_URL}/models`, Remote never touches the network (`ready` when the key is set, else `not set up`) |
| GET | `/api/models` | The active mode's models: Local the launch scripts, LAN the server's ids with their context from settings (null until set), Remote the saved list with `key_missing` and `context` (the window a Test or run has read, else null; no network call) |
| GET | `/api/files?project=` | The chat's workspace (its project folder, or `out/`): newest 300 of the first 5000 files, gitignored and secret-looking ones left out. In a project the top 10 carry `adds`/`dels`/`diff` against the newest checkpoint |
| GET | `/api/search?q=` | FTS5 keyword search over past turns |
| GET | `/api/shot` | Latest screenshot |
| GET | `/api/log` | Background command logs |
| GET | `/api/settings` | Memory, permissions, agent config (the active mode's), its defaults, and each `.env` key as set or not (never its value) |
| GET | `/local/{path}` | Serve project files (sandboxed) |
| POST | `/api/run` | Start a run (SSE stream) |
| POST | `/api/attach` | Attach to an active run's stream |
| POST | `/api/steer` | Inject a message or answer-now into a running chat |
| POST | `/api/compact` | Summarize old turns (uses the model) |
| POST | `/api/clear` | Delete all turns + cache + slot file for a chat, reset to new |
| POST | `/api/undo` | Restore a project to a checkpoint (`{chat, project, ref}`); refused while that chat runs |
| POST | `/api/rate` | Rate a turn (-1/0/1) |
| POST | `/api/chat` | Select or create a chat |
| POST | `/api/chat/delete` | Delete a chat (and its slot file) |
| POST | `/api/chat/meta` | Set a chat's sidebar flags: pinned, title, unread, archived, project |
| POST | `/api/chat/fork` | Copy a chat's turns into a new chat (keeps its project) |
| POST | `/api/start` | Start a model (llama-server script) |
| POST | `/api/stop` | Stop the running model |
| POST | `/api/searxng/start` | Start Docker Desktop if it's closed (waits up to 180 s), then the SearXNG container |
| POST | `/api/searxng/stop` | Stop SearXNG container |
| POST | `/api/cancel` | Cancel one chat's run (`{chat}`) |
| POST | `/api/settings` | Save memory / permissions / agent config (unknown keys, wrong types and out-of-range numbers are refused) |
| POST | `/api/test` | Settings' Test buttons: `model` (a 16-token reply: model, context, latency and tok/s, or the provider's message; refused while a run is active) or `search` (results, ms, failing engines) |
| POST | `/api/keys` | Set, replace or remove one `.env` key (`{name, value}`; `""` removes it). Returns only `{name: set or not}` |
| POST | `/api/models/fetch` | "Fetch from provider": the ids one provider lists (`{provider}`). Never writes settings |
| POST | `/api/project` | Sidebar "New project": a new folder directly in `C:/Projects` |
| POST | `/api/server/stop` | Stop a background dev server |
| POST | `/api/upload` | Upload a text file attachment |
| POST | `/api/confirm` | Answer a tool approval prompt |
| POST | `/api/quit` | Graceful shutdown (SIGINT, atexit runs) |
| POST | `/api/open` | Open a servable file with its default app, a folder under `out/` or `C:/Projects` in Explorer (executables are only revealed), or an http(s) link in the default browser |

A route's `assert` becomes `400 {"error": msg}` (`main.refused`); `api.ts` `post()` rejects with that message.

## UI (`web/src`, React 19 + Vite, no UI library; `motion` for the few things CSS can't do)

| File | Lines | What it does |
|---|---|---|
| `App.tsx` | 386 | State hub: status poll, run loop (`ask()`), queue/steer, shortcuts, resizers, drawers; the `#settings/…` route (Settings takes the chat column; `Chat` stays mounted and hidden, so scroll and live state survive); the mode's model list (`/api/models`, outside Local) |
| `Chat.tsx` | 509 | Thread (trace, step folding, approval card), composer (gate: Start model in Local opens the header chip's menu, Set up a model elsewhere), mode chip in the header (a menu in every mode: LAN and Remote pick a model; Local lists the launchers with Start/Stop, v1.3.45), metrics line, scroll-stick, `@file` / `/command` popup, working-folder chip (full path + Open folder), spill warning (Local) |
| `Sidebar.tsx` | 293 | Chats grouped by project ("No project" always last), search, chat menu (fork/pin/unread/archive/rename/delete), a pinned footer (Settings, theme). The Models and SearXNG panels were removed in v1.3.44: model start/stop lives in the chat header menu and Settings > Model, SearXNG in Settings > Search |
| `settings/` | 13-129 each | Settings as a full page at `#settings/<page>`: `Settings.tsx` (route, nav, Esc, focus), `route.ts`, `ui.tsx` (`Row`, `Num`, `Toggle`, `TestRow`, `SLink`, `LaunchBtn`), one file per page: General, Model (mode switch, Local launcher rows with Start/Stop, per-mode models, sampling, Test), Providers (write-only keys, LAN URL), Search (SearXNG state + Start/Stop, Test), Permissions, Limits (Local and LAN), Tuning (guide, Local and LAN), Advanced. Numbers save on blur; range errors show under the field |
| `RightPanel.tsx` | 130 | Activity rail, tabs Run / Files / Machine. Files: the 10 newest files with +N −M, their diff and Open (OS default app). Machine: GPU and model terminal (Local only), browser, dev servers |
| `RunTab.tsx` | 66 | Run tab: context bar (`budget`, "≈" when `budget.exact` is false: the turn was estimated, not measured), tools used, sources, files touched, last turn stats, for the chat on screen |
| `md.tsx` | 102 | Regex markdown → HTML string (tables, code blocks with copy); the text's top heading becomes h2 |
| `Dialog.tsx` | 70 | Icons, native `<dialog>` wrapper, `CopyBtn` |
| `Preview.tsx`, `api.ts`, `ui.tsx` | 27, 75, 60 | File preview dialog (Open with the default app); `get`/`post`/`openOS` + shared types + `useLaunch` (model/SearXNG start/stop: pending until the poll catches up, inline errors); `IconButton`, `IconSwap`, `SwapText`, `Switch` |

Layout: sidebar | chat | activity rail, both side panels resizable (sidebar ≥14rem, rail ≥16rem, ≤20vw, widths in
localStorage). `NARROW` (≤68em): rail becomes a right drawer, sidebar starts collapsed. `PHONE` (≤40em): sidebar becomes a
left drawer. The JS and CSS breakpoints are kept in sync by hand. The collapsed sidebar shows icons only.

Data flow:
- `/api/status` polled every 2 s; it carries chats, active runs, models and servers.
- `ask()` posts `/api/run` (or `/api/attach` on 409 / resume) and reads SSE by hand. One live run is rendered at a time;
  the chat on screen owns the composer only when `live.chat === chat` (`here`). The poll prefers the on-screen chat's run.
- Keyed by chat: `streaming`, `queue`, `drafts`. Sending while another chat runs queues; Enter during your own run steers.
- localStorage: `sidebar`, `sideW`, `railW`, `railTab`, `theme`, `remoteNoticeOk` (the data-use note was confirmed), `project:<chat>` (pending project of an unsaved chat), `folded` groups.
- The Files tab refetches `/api/files` on chat switch and after each write in a run; a stale reply for another chat is dropped.
- Live answers render as markdown while streaming; runs of 4+ plain steps fold into "Steps" (newest 2 stay visible live).
- Checkpoint `nar` lines get an **Undo** button (two-click `Arm`, shared with Clear; hidden while the chat runs) that
  posts `/api/undo`; the result shows in the footer message.
- Saved answers show a "Sources" row: one link per host the turn read (from its trace's successful
  `fetch_page`/`browser_navigate` calls). `warn` items render as an amber `ai-nar` line.

After editing `web/src`, run `npm run build` in `web/`: the backend serves `web/dist`.

### UI design schema (set 2026-11-17, unslop pass)

> **Being replaced (UI run, 2026-11-28).** The source of truth is now `docs/ui-plan.md` (gitignored), with the approved specimen `docs/ui-specimen.html`. Phases 1-3 (primitives, Switch, type scale, sidebar, chat column; v1.3.40-v1.3.53) are on `main`, so where this section disagrees about buttons, type, the switch, key caps, the sidebar or the chat column, the plan wins. Phase 7 rewrites this section.

Direction: a private coding agent on your own GPU. Character: exact, quiet, a little mechanical. World: a workbench at
night (terminal logs, instrument readouts, a status LED). Chrome stays quiet; content and live state carry the color.

| Token (`style.css :root`) | Value | Use |
|---|---|---|
| `--bg` `--panel` `--surface` `--raised` | L `.155` `.173` `.191` `.213`, all `oklch(L C 267)` | Cool graphite ramp, page to raised rows/inputs |
| `--sunken` `--info-bg` | L `.137` `.173` | Recessed wells: code blocks, tool I/O, terminal / the folded "Steps" block |
| `--fill` `--fill-2` `--fill-3` | L `.209` `.235` `.261` | Control fills: base, hover, stronger hover / disabled Run |
| `--line` `--line2` `--line3` | `--ink` at 11% 9% 7% (light 8% 5% 2%) | Hairlines, strong to faint (`--line3` between steps and table rows) |
| `--line-ui` `--edge` `--edge-hi` | `oklch(.504 .033 267)` (opaque, 3:1); `--ink` at 14% and 25% (light 14%, 30%) | Control borders: inputs and composer box, buttons and cards, their hover |
| `--ink-hi` `--ink` `--ink-soft` `--ink2` `--ink3` `--muted` `--dim` | L `.968` `.932` `.896` `.825` `.755` `.670` `.525`, hue 267 | Text roles; icons take `--ink2`/`--muted`; `--ink-soft` answer body and code, `--dim` tool-call signature punctuation |
| `--link` `--link-hi` | `oklch(.819 .092 255)` `oklch(.91 .044 257)` | Links and their hover |
| `--accent` | `oklch(.776 .148 69)` amber | Primary action, selection, live LED, spinner, "Start model" tooltip. Only accent |
| `--on-accent` | `oklch(.189 .026 78)` | Text/icons on an amber fill (amber is light: never white on it) |
| `--accent-t` `--accent-s` | accent + 50% white / accent at 18% | Hover of amber buttons, focus outline / soft rings |
| `--ok` `--warn` `--bad` `--info` | `oklch(.824 .168 160)` `oklch(.708 .15 53)` orange `oklch(.712 .181 23)` `oklch(.762 .128 248)` | Meaning only; warn is orange so caution never reads as the accent; `--info` only tints the Steps block and step/group hovers |
| `--ok-t` `--warn-t` `--bad-t` | ok + 30% white, warn + 30% white, `oklch(.777 .13 20)` | Lighter text forms of the status colors (diff counts, errors, Stop, denied approvals) |
| `--scrim` `--shadow` | `rgba(3,4,7,.7)` `rgba(0,0,0,.6)` | Dialog backdrop; neutral black shadow of floating menus/dialogs |
| `--eo` `--eio` | `cubic-bezier(.22,1,.36,1)` `cubic-bezier(.65,0,.35,1)` | `--eo` is the one easing for UI motion; `--eio` only for the activity sweep and list spotlight (the sidebar no longer animates width: it collapses via a view transition) |
| `--d-press` `--d-hover` `--d-close` `--d-open` `--d-enter` | `.1s` `.15s` `.15s` `.25s` `.3s` | Press, hover feedback, closing, opening/expanding, entering content |
| `--spring` `--d-spring` | `linear(0, .025, … 1.038 … 1)` (damped spring, ζ .72, 3.8% overshoot) `.4s` | Toggle knobs, press release (via `--rel`: spring released, `--d-press` `--eo` while `:active`), dialog/menu/tip open (scale/translate only) |
| `--r-xs` `--r-sm` `--r-md` `--r-lg` `--r-xl` `--r-pill` | `4px` `6px` `8px` `12px` `16px` `999px`, each × `--sq` (1; 1.4 where `corner-shape: squircle` exists; pill not scaled) | xs: marks, legend swatches; sm: kbd, inline code, tooltips, small icon buttons; md: controls and rows (buttons, inputs, nav, chat rows); lg: menus, cards, dialogs, popups, code and quote blocks, tabs bar; xl: composer, drop zone, user bubble; pill: chips, switches, meters. Circles stay `50%` |
| `--pad` `--col` | `clamp(1rem,3vw,2.5rem)` `min(100%,56rem)` | Chat side gutter; thread/composer column width |
| `--sans` `--mono` | IBM Plex Sans (variable), IBM Plex Mono 400/500/600 (self-hosted woff2 in `web/public/fonts`) | Mono for labels, tool names, figures, logs |

Light theme (2026-11-27): `:root[data-theme="light"]` redefines every token above with the same roles (`--bg` `oklch(.974 .003 267)`,
white panels, `--ink` `oklch(.24 .02 267)`, `--link` `oklch(.498 .172 259)`) and `color-scheme:light`. It follows Windows until the sidebar's
Sun/Moon button picks one (`localStorage.theme`); an inline script in `index.html` sets it before first paint.

All colors are OKLCH. The neutrals share one hue (267) with evenly spaced lightness (listed values are L; chroma per token
in `style.css`); accents and status colors are exact conversions of the old hex. Hairlines and control borders are tints
of the text color (`color-mix(in oklch, var(--ink) N%, transparent)`) so they sit right on every surface; only
`--line-ui` stays opaque.

Rules:
- **Run arrow:** the composer Run arrow lifts 2px on hover (`--d-hover` `--eo`), not when disabled or in the Stop state.
- **Faded scroll edges:** the sidebar (`.side`), the right panel (`.rail`), the composer popup (`.pop`) and `pre.code`
  fade 24px (16px, horizontal for code) where more content is out of view: a mask whose `--fade-s` / `--fade-e` are
  driven by `animation-timeline: scroll(self)`, so a fade shows only on a side that can still scroll. Without support, no
  fade. Not on the chat thread. The fade stays under reduced motion (it is not motion).
- **Optical alignment:** single-line labels (plain buttons, `.btn-s`, `.ask-btn`, `.tab`, the Run label, chips, kbd in the
  nav, the mode chip's one-line label) use `text-box: trim-both cap alphabetic`, so they center by cap height. Height stays:
  min-height elements are unchanged, padding-sized ones add `var(--trim)` (= `(1lh - 1cap) / 2`, 0 without support) to
  their vertical padding. Never on multi-line text. Pill chips (`.chip`, `.wait-chip`) give the round end its room per
  child: `--edge` on the child at that end (label: `r * (1 - pi/4)`, icon: `py - px`, concentric), applied by
  `:first-child` / `:last-child` margins; gap `max(py, px - (1lh - 1cap)/2)`; `--pill` = half the height.
- **Nested corners are concentric:** inner = outer − inset (`max(var(--r-xs), calc(var(--r-lg) - inset))`, border
  included). Pairs: `.cm-i` in `.menu`, `.pop-i` in `.pop`, `.tab` in `.tabs`, `.chat-more` in `.chat`, `.term` /
  `.bframe` in `.card`, `.run` in the composer `.box`. Squircle corners (Chromium) apply to every box via one
  `@supports (corner-shape: squircle)` rule; circles and pills are listed there as `round`.
- **Display rule (owner's call, 2026-11-27):** what doesn't apply isn't rendered. There's no step count without a
  cap and no context count when it's unknown, never "0/x", "n/0" or "null". In Remote, Agent limits, Tuning guide and
  the GPU and model terminal panels disappear. A setting still to be made is a neutral note, never error red; red is
  for real failures (unreachable server, HTTP errors, provider messages).
- **Context meter:** the largest part takes the card's status color (`--c`: amber, warn from 70%, bad from 90%); the
  others are `--ink2` at stepped opacity, so the main consumer leads.
- **Key caps:** `kbd` in the empty state and the sidebar search is a small cap (mono, `--edge` border with a 2px
  bottom, `--raised` fill); the sidebar's is 11px `--muted`. Context-menu keys stay plain muted mono.
- **Mode indicator:** the chat header chip "Local · model", "LAN · host · model" or "Remote · Gemini · model". Remote
  adds the cloud icon and "Code and files you send leave this PC". It opens Settings › Model.
- **Signature: the status LED.** A steady 6px amber dot (`.is-running .dot`) means "live": model running, SearXNG up,
  Playwright active, a chat whose run is streaming. Never pulses, never glows. Loading / approval-waiting dots blink.
- **No glows, gradients or shimmer.** No accent box-shadows, gradient text, sparkles or radial washes. Depth comes
  from surface steps + hairlines; floating menus/dialogs keep a neutral black shadow.
- **Exception, kept on request: the pointer halo** (`.glow`, `App.tsx` `onMove`): a soft amber radial that follows the
  cursor so it's easy to find; off under `prefers-reduced-motion`.
- **Stop button stays red** (the composer's `.run.stop` shares the sidebar/panel `button.stop`): red text and border on
  `--fill`; hover only deepens the red tint and border. No lift, no glow. Amber hover is for Run only.
- **Type** (typeset pass 2026-11-27): one role scale. 11 meta, 12 mono labels (sentence case, no tracking, no
  uppercase: card headers, tabs, sidebar sections), 13 secondary, 15 body and row titles, 16/600 bar titles (chat
  header, dialog headers, the Preview file name), 18/600 Settings sections, 26/500 the empty-state heading (its glyph
  inline, so it stays on the first line when the heading wraps). Answer headings in em of the answer text: top level
  22.5, next 18, deeper 16, all 600, so every level sits above a 15/600 bold run-in label. Weights 400/500/600 only.
  Sidebar project names 13/500 sans (names, not labels); the drop overlay 18/500. `text-wrap: balance` on headings,
  `pretty` on answers, questions and empty notes. No negative letter-spacing on small text. ≥2000px screens get 16px
  answer text (`chat.css`); headings follow.
- **Motion:** color/background/border/opacity/transform only (plus `filter` blur ≤ 4px, only for icon and label swaps; `SwapText` in `ui.tsx` renders a label as per-letter spans: old
  letters blur/rise out in `--d-close`, new ones in over `--d-open`, 14 ms stagger, full text once in a hidden span, used by
  the Run/Stop and Answer now labels, the armed Clear/Delete labels and Test/Fetch busy labels, never on body or streamed
  text, reduced motion = instant swap; `IconSwap` in
  `ui.tsx` stacks the two icons, the hidden one is `opacity 0; scale .8; blur(4px)`, `--d-open` `--eo`; used by CopyBtn and
  the code-block copy, theme Sun/Moon, Run/Stop, SearXNG Start/Stop; reduced motion = plain swap), `--eo`, press = squash (x>1, y<1: `scale: 1.02 .94`), release springs, overshoot only through `--spring`, on toggles, press release and opens, no hover lifts, no
  looping animation on things that aren't live (spinner, caret, activity sweep are live). Entrances `--d-enter`
  with a 6px rise; rail cards stagger 40 ms via `sibling-index()` (Chromium); sidebar rows don't animate. View transitions
  (`vt(f, cls)` in `ui.tsx`, which puts `cls` on `<html>` for the transition's length; React `<ViewTransition>` around
  Chat) run in `--d-open`: the theme switch is a plain crossfade (same layout); Settings routes (`vt-swap`) and chat
  switches (`<ViewTransition default="vt-swap">`) fade through (old out over the first 40%, new in over the last 60%, no
  overlap, so two pages of text never show together); the sidebar collapse (`vt-side`) names `side`, `rail` and the
  visible `.main` only while it runs, snapshots pinned top-left/top-right/top-center so they don't stretch and the page
  shows only its new snapshot. No width transition; a drag-resize stays instant; the phone drawers keep their slide;
  streaming updates stay outside transitions; all off under `prefers-reduced-motion`.
- **Motion library (`motion`, `LazyMotion` + `domMax` loaded lazily from `motion-features.ts` (-32 kB gzip in the main chunk), `m.*`, `<MotionConfig reducedMotion="user">` in `main.tsx`):**
  only for what CSS can't do: the composer popup's exit (`AnimatePresence`), the sliding tab highlight (`TabHl`, one
  `layoutId` per control: rail tabs, Settings mode switch) and sidebar chat reordering (`layout="position"` with
  `layoutDependency` = the row's index, so only a reorder animates, never a resize, a collapse or the first load; off
  while searching). Its timings live in `motion.tsx` and mirror `--eo`, `--d-close`, `--d-open`. Everything else stays CSS.
- **Appearing blocks:** `interpolate-size: allow-keywords` on `:root`; the Test result line, inline setting errors
  (`.spane .error`) and the model list's setup note grow from `height:0` via `@starting-style` (Chromium; elsewhere they
  just show). The `.acc` accordions stay grid-row based. The composer textarea does not auto-grow (owner's call).
- **Tooltips:** where the browser has interest invokers (Chromium: `interestForElement` in `HTMLButtonElement`), buttons
  that used `title` as a tooltip get `interestfor="tip"` + `data-tip` (`tip()` in `ui.tsx`; `IconButton` does it) and one
  `#tip` popover (`<Tip />` in `App.tsx`) shows it above the button (`position-area: top`, flips below), `--raised` +
  `--line`, sans 12, fade + 2px rise at `--d-hover`, open delay .5 s / close .1 s (`interest-delay`); while a tip is open the start delay is 0 and the tip slides to the next button (`Tip` FLIPs its position on the `interest` event, `--d-open` `--eo`; first show keeps the fade). Elsewhere, and on disabled buttons (`tip(text, off)`), the native
  `title` stays; inputs, truncated-text and path titles keep `title`. Buttons keep their `aria-label` as the accessible name.
- **Exits:** dialogs, menus and the model tip fade/scale out on close (`--d-close`) and in on open (`--d-open`) via
  `@starting-style` + `allow-discrete`; `Dialog` and the sidebar menu wait for the exit before unmounting.
- **Icons:** one stroke set in `Dialog.tsx` (`icon(...)` helper), colored by text role. Logo = `Terminal` glyph on a
  quiet `--raised` tile; thinking = `Lightbulb`. No sparkles.
- **"Pick a model to start"** is a popover (`#model-tip`, `popover="manual"`) in the top layer, placed with CSS anchor
  positioning (`anchor-name:--models` on the model list) so the sidebar's overflow can't clip it. Chromium-only (the
  app runs in Edge). Shown/hidden by `App.tsx` `startModel` with the list spotlight (amber 1px ring).
- Tool-call rows and the thinking block are neutral greys; links inside answers stay blue (content, not chrome).


## Data

### SQLite (`etc/agent.db`, stdlib `sqlite3` + `sqlite-vec`)

**Table `turns`**: `id`, `chat`, `ord` (position), `question`, `answer`, `tools` (tool calls + results text for FTS),
`data` (JSON: trace, stats, msgs), `web` (turn used a web tool), `rating` (-1/0/1, default 0), `compacted`, `created`.

- **FTS5 index `turns_fts`** over question/answer/tools, synced by insert/delete triggers.
- **Vector table `turns_vec`** (sqlite-vec `vec0`, `float[768]`, cosine). One embedding per turn (question + answer),
  cut at `C.EMBED_CHARS` = 6000 chars. Turns under `MIN_VEC_CHARS` = 40 chars get no vector.
  `index_vectors()` backfills at startup in a thread; `index_new()` embeds after each save.
- **`compact`**: marks old turns `compacted=1` (hidden from the chat, still searchable by FTS and vectors).
  Summary turn is inserted before the kept ones (using `ord = min(kept) - 0.5`). Summary inherits `web` if any compacted turn was.
- **`search(q)`**: quoted terms (FTS5 syntax can't raise), ANDed, ranked by bm25. Returns rating.
- **`hybrid(q)`**: merges `search()` (bm25) with vector neighbours by reciprocal rank fusion (k=60).
  Vector hits farther than `MAX_DISTANCE` = 0.30 cosine are dropped. Rating boost: 1.2x for +1, 0.5x for -1 (secondary signal).
- **Import**: `history.json` imported once on first start, renamed `.bak`. Old turns without `msgs` count as `web`.

**Table `chat_meta`**: `chat`, `data` (JSON: `pinned`, `title`, `unread`, `archived`, `project`). `history.set_meta()` merges;
false/empty values unset. Merged into `/api/status` chats. A chat's `project` is set from its first run's project, or from the
composer's project chip; the sidebar groups chats by it. An unsaved new chat keeps its pending project in localStorage.

**Table `cache`**: `chat`, `tool`, `key`, `result`, `created` (PK: chat+tool+key).
`web_search` reuses a chat's identical query, `fetch_page` a chat's extracted page by URL, for the `cache_days` setting (14 days). Stale rows purged on DB open. Deleted with the chat.

### SearXNG engines (`searxng/settings.yml`)

Image defaults (brave, duckduckgo, google cse, wikipedia, wikidata) plus bing and yahoo. Tested 2026-11-17: google,
qwant, privacywall (access denied), seznam (timeout), gmx, yep (errors) and mwmbl (empty) don't work from here; yandex is
excluded on purpose. Bursts of agent searches get brave / google cse suspended and duckduckgo to CAPTCHA; an empty
`web_search` then names the failing engines (`unresponsive_engines`) and tells the model to stop searching.

### Memory (split)

- **Short facts**: `out/memory.md` (`- fact` per line), loaded into the system prompt.
- **Longer notes**: `out/memory_notes.md` (`## title` / body blocks), indexed as `turns` rows with `chat='_memory'`
  so FTS5, vectors and `recall` find them automatically. `remember` auto-routes facts >200 chars or with newlines to notes.
- `config.memory_facts()` / `save_memory()` for short facts. `config.memory_notes()` / `save_memory_note()` / `delete_memory_note()` for notes.

### Other files

- `etc/settings.json`, `etc/permissions.json`: small JSON, hand-editable.
- `etc/llama.log`, `etc/embed.log`, `etc/agent.log`: server logs. `agent.log` is appended across launches and has
  lifecycle lines (`<time> pid N: start` / `quit requested, K run(s) active` / `stopped serving, exiting`).
- `out/`: workspace for agent-generated files; `out/attachments/` for uploads.
- `checkpoints/`: bare git repos snapshotting non-git projects; git projects get `refs/agent/*` (20 kept).
- `llama/`: llama.cpp binaries, `models/` (GGUFs), `slots/` and the `run_*.sh` launchers (`config.LLAMA`); gitignored,
  never published, and the agent can't write there.
- `llama/slots/<model>__<chat>.bin`: saved prompt caches (see Model servers).
- `etc/searxng_secret`: SearXNG's secret, generated once per install and passed to the container as `SEARXNG_SECRET`
  (the tracked `searxng/settings.yml` holds only a placeholder).

## Embedding server

A second llama-server at `127.0.0.1:9932`, CPU only (`-ngl 0 --device none`, `CUDA_VISIBLE_DEVICES=-1`, 0 MB VRAM).
Model: `embeddinggemma-2-Q8_0.gguf` (310 MB, `ggml-org/embeddinggemma-2-GGUF`), 768 dims, 8192-token window, multilingual.
Prefixes (`services.PREFIX`): `task: search result | query: ` / `title: none | text: `.
`services.embed()` starts it on first use and restarts it if gone. `stop_model` kills all llama-servers (embedder too; it restarts in ~1 s).
Changing the model means re-measuring `MAX_DISTANCE` and deleting `turns_vec` rows so the backfill re-embeds.

## Model servers (`llama/run_*.sh`, chosen 2026-11-17)

Hardware: GTX 1660 Super, 6 GB, Turing without tensor cores. ~5.1 GB is free for a model once the desktop takes its share
(Chrome/Discord/Edge with hardware acceleration take more). Token generation speed tracks file size (memory-bandwidth bound).
llama.cpp b12318. The UI lists every `llama/*.sh`; one runs at a time on port 9931.

| Script | Model | Use | Ctx | VRAM projected / free |
|---|---|---|---|---|
| `run_qwen4b.sh` | Qwen3.5-4B Uncensored HauhauCS Aggressive Q6_K (3.3 GB) | agent default | 64K | 4813 / 5138 MiB |
| `run_qwen4b_q8.sh` | official Qwen3.5-4B Q8_0 (`unsloth/Qwen3.5-4B-GGUF`, 4.2 GB) | frontend coding | 24K | 4904 / 5138 MiB |

Shared flags and why:
- `-ngl 99`: every layer on the GPU. A layer on the CPU (or `--fit-target` choosing that for you) costs 30-45% speed.
- `--fit off`: `-ngl` and `-c` are set, so there's nothing for `--fit` to adjust; on, it only adds a misleading warning.
- `-fa on --cache-type-k q8_0 --cache-type-v q8_0`: halves the KV cache vs f16; quantized V needs flash attention.
- `--spec-type ngram-simple` (defaults n=12, m=48): drafts tokens by copying sequences already in context; the model
  verifies them in one pass, so output quality is unchanged. Editing a file: Q6 53.7 → 83.0 t/s, Q8 48.7 → 77.7 (+55-60%).
  Writing new code: -3-5%. No VRAM. Beat `ngram-mod` (+31-41% editing) and shorter lookups (n=8, n=6/m=32).
- `-np 1`: one slot; the agent runs one request at a time.
- `--temp`/`--top-p` are only defaults: `loop.py` sends its own per request (0.4 / top-p 0.8 without thinking).

Context sizes: Qwen3.5 is hybrid (Gated DeltaNet + some full-attention layers), so its KV cache is small, ~22 MiB per 1K
tokens at q8_0. Over budget, Windows silently backs VRAM with system RAM and generation collapses (to single-digit t/s).
Check the fit by starting the server with `--fit on -lv 4` and reading `projected to use N MiB of device memory vs. M MiB`.
- Q6 at 64K fits with 325 MiB spare. Generation: 57 t/s empty, 52 @8K, 39.6 @32K, 29.4 @64K. Prompt reading ~230-260 t/s.
- Q8 at 64K needs 5784 MiB (650 short); 32K leaves only 58 MiB; 28K leaves ~150; 24K leaves ~230. Measured @28K: 38 t/s
  generation, 132 t/s prompt. It runs at 24K for the extra headroom: py-bugfix 4/4 (2026-11-27), 4993 MiB dedicated +
  126 MiB shared (normal, no spill). The agent scales to `n_ctx` by itself (prompt limit `n_ctx − answer_tokens`,
  tool-call cap `n_ctx / 512` = 48 at 24K).
- Spill is measured with the driver's per-process counters (`\GPU Process Memory(*)\Shared Usage`, what Task Manager
  shows), never with llama.cpp's "failed to fit params" warning: that one fires whenever the fit leaves under `--fit`'s
  1 GiB margin, even with nothing spilled. Both scripts pass `--fit off`, so it no longer appears.

Tried and rejected:
- MTP (`--spec-type draft-mtp`): these GGUFs ship without the MTP layers; the server refuses to start.
- `-ub 1024/2048`: prompt reading only +1-4% (257 → 267 t/s at 2048) for more VRAM. Default 512 stays.

How the models were picked: one React + TypeScript task (searchable, sortable, paginated table), run on each model with the
same settings, scored by `tsc --strict` plus 13 behaviour checks run in a browser (search, category, sort, pagination,
aria), 4 rounds (2 at temp 0.7, 2 at 0.4). Results (13 checks, ✗ = didn't compile):
- official 4B Q8: ✗ / 9 / 9 / 10, steadiest at 0.4 → frontend pick.
- 4B Uncensored Q6: 8 / 7 / 6 / 10, always compiles, fastest → agent default.
9B models wrote better code but don't hold 30 t/s past ~32K context on 6 GB.

Prompt cache: after the first turn of a chat, each turn re-reads only the new ~1K tokens (LCP match in `etc/llama.log`).
Across server restarts it lives on disk: both scripts pass `--slot-save-path` pointing at `llama/slots` (`config.SLOTS`), and
`loop.slot` restores `<model>__<chat>.bin` before a run and saves it after (newest `slots_keep` = 5 files kept, ~22 MiB
per 1K tokens; deleting or clearing a chat deletes its file). Measured: a 31K-token prompt re-read 180 s → restore 0.5 s.
llama.cpp matches the restored tokens against the new prompt, so a stale or wrong file only costs speed; failures are logged.

## GPU and spill

`services.gpu_loop` samples every 3 s, only while a page polled `/api/status` in the last 10 s: `nvidia-smi` (utilisation,
VRAM used/total) and `typeperf` `\GPU Process Memory(pid_*)\Dedicated Usage` / `Shared Usage` summed over the
llama-server processes. Shared usage over `SPILL_MB` = 512 means the model spilled into system RAM (Windows backs VRAM
with RAM silently; generation collapses). Measured: 64K ctx → 166 MB shared, 128K → 1,560 MB. The Machine tab shows
the reading; a spill also puts one warning line (the only live region for it) above the composer. A failing counter
shows as the card's error, and the sampler keeps going.

## Launch

`./run.sh` (Git Bash): installs deps, builds the UI, starts the agent, opens an Edge app window (`msedge --app`, profile in `.edge-profile`) so it feels like a desktop app.
Desktop shortcut: `conhost --headless` runs `run.sh`, so no console window. Closing the app window
calls `/api/quit` → `signal.raise_signal(SIGINT)` → uvicorn graceful shutdown → atexit cleanup (dev servers, embedder; SearXNG keeps running).
Graceful shutdown is capped at 5 s (`timeout_graceful_shutdown`): an open run stream used to keep the process alive
forever after quit, and the next launch then started a second backend.
`backend/main.py undo <project> [ref]` restores a checkpoint.

## Limits and implicit contracts

- Timeouts: `run_command` 120 s, then `taskkill /T` and at most 5 s more for the output: a child it can't see (its
  parent exited, e.g. a dev server started without `background`) still holding the pipe makes it an `ERROR` that says
  to use `background=true`, not a hang (found by the 2026-11-26 benchmark; same fix on `main`). Dev-server warmup 6 s, search 15 s, SearXNG 15 s, embed 300 s, slot save/restore 60 s.
- Sizes: `read_file` 20 MB, search skips files over 1 MB, 100 search hits, 500 `find_files` results.
- String contracts that break silently if renamed (event type names are now checked, see "Event types"): approval options
  `once/always/everywhere/trust/deny` (`/api/confirm` validates), chat id `_memory` for notes, tool results starting
  `ERROR` count as failures, `browser_*`/`read_page`/`web_search`/`fetch_page` names mean web taint, slot files matched
  by `*__<chat>.bin`, the source ledger reads `fetch_page`/`browser_navigate` calls' `url` argument.

## Known rough edges

- `/api/upload` has no size limit; `/api/log` reads whole logs.
- `stop_command` stops background servers only, not a running foreground command.
- SearXNG Start: a non-zero exit of `docker desktop start` now aborts the start (shown in Settings > Search); untested live.

## Planned (not built)

- **Auto-recall**: inject top matches into the prompt automatically. Parked: `recall` covers it for now.
- Skipped on purpose: Postgres, settings/permissions in the DB.

## Working on it

- Memory files: the coding agent's own memory folder for this project (project intent, coding preferences, agent
  workflow). Opus plans and reviews; Sonnet subagents write code; Haiku subagents explore and read large files first.
- Python modules are **CRLF**: edit with the Edit tool, never `sed -i` (`test_agent.py` too).
- Verify: `.venv/Scripts/python backend/test_agent.py` must print `ok`. UI: `npm run build` in `web/`.
- The llama-server is usually **busy**: don't probe port 9931 from tests or agents.
- Commit only when asked. Work in a worktree, then `git merge --ff-only` into main. No remote repo.
- Adding a tool: a function with `@guard.tool(description, properties, required)` in `backend/tools/<module>.py`, imported
  in `backend/tools/__init__.py`. The dispatcher passes `emit`/`session` if the signature names them.
- Keep this file current when a change alters what it describes.
- **Key rule:** handle doubts with the user, never assume. If something is unclear, ask rather than redo.

UI run (2026-11-28/29, plan `docs/ui-plan.md` §4; the owner looks after at most 3 visual commits):
- Phase 0 specimen: approved. Phase 1 primitives + Switch C and phase 2 sidebar: merged and tagged (v1.3.40-v1.3.49), reviewed by Opus, looked at by the owner. Tested by build, before/after screenshots in both themes, `ui-inventory.js`, and the browser console. Agents faked the model and SearXNG start/stop states over CDP and never clicked them; the owner tried that build and OK'd it.
- Phase 3 chat column (v1.3.50-v1.3.51): merged and tagged, reviewed by Opus. The owner ran it with a real Remote model (Gemma 4 on Gemini) and OK'd the merge. A real approval click (Allow/Always/Deny) is still untried; the agents only faked it through a scratch proxy.
- v1.3.52-v1.3.53 (found in that run): Gemini sends Gemma's thinking as content flagged `extra_content.google.thought`, wrapped in `<thought>`…`</thought>`. It now shows as thinking. A stream that ends with no finish_reason (Gemini can cut one mid-reply) is an error beside the mode chip, and the turn isn't saved.
- Next: phase 4 rail, phase 5 Settings, phase 6 motion, phase 7 docs; the run closes as v1.4.0 on the owner's OK. Nothing pushed (v1.3.12+ are local).

Open items:
- `/api/status` takes ~2 s while the model is stopped (a closed local port costs the whole probe timeout on Windows);
  a lower timeout risks reading a busy model as stopped.
- A dev server whose parent exited survives `taskkill /T`; the agent errors instead of hanging, but the orphan keeps its
  port. A Windows job object would fix it.
- `run_command` in an `out/` run (no project) checkpoints this repo itself (`project_of(out/)` = the repo).
- Importing trafilatura prints a harmless urllib3 "SOCKS support" DependencyWarning at startup.
- Watch whether brave / google cse / duckduckgo recover in SearXNG; test others with `/search?q=...&format=json&engines=<name>`.
