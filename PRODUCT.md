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
| `main.py` | 629 | FastAPI routes, SSE streaming, run orchestration (`RUNS`, `STEER`, `TASKS`), startup, `undo` CLI |
| `config.py` | 402 | Paths (`C.NAME`), knobs, settings keyed by mode, `.env` keys (`ENV`, never `os.environ`), permissions, web taint, memory facts/notes |
| `llm.py` | 220 | The model call: `PROVIDERS`, `active()` (provider, model, context, resolved once per run), `window()` (a Remote model's context window read from its provider, cached per process), `verbatim()` (the provider's error message, Gemini's list-shaped body unwrapped), `client()`, `stream()` (normalized deltas), `complete()`, token counts (Local exact, others estimated and calibrated from usage), `get_models()` |
| `loop.py` | 635 | `run()`, system prompt, context budget (`budget` events), compaction, MCP spawn, tool dispatch, prompt-cache slots (Local) |
| `history.py` | 251 | SQLite chat store, FTS5 search, vector search, hybrid recall, cache, rating, chat meta, the runs ledger |
| `services.py` | 190 | SearXNG start/stop, llama-server start/stop, embedding server, GPU sampler (`GPU`, see "GPU and spill") |
| `tools/__init__.py` | | Imports all tool modules; exports `TOOLS` dict |
| `tools/guard.py` | 40 | `@guard.tool(desc, props, required)` decorator, approval flow, `TOOLS` registry |
| `tools/recall.py` | 19 | `recall(query)`: hybrid search of past chats, web-taint propagation |
| `tools/read.py` | 99 | `list_dir`, `read_file` (char offset or line range), `outline` (tree-sitter symbols) |
| `tools/write.py` | 156 | `remember`, `write_file`, `edit_file`, `delete_file`, write sandbox |
| `tools/search.py` | 102 | `search` (regex), `find_files` (glob); `walk(path, glob, skip)` is shared with `/api/files` |
| `tools/shell.py` | 176 | `run_command`, `command_output`, `stop_command`, background dev servers, AGENT.md `check:` |
| `tools/web.py` | 99 | `web_search` (SearXNG, cached per chat), `fetch_page` (HTTP + trafilatura + BM25 passages, cached per chat), `read_page` (Playwright MCP) |
| `tools/checkpoint.py` | 148 | Git snapshots before writes (a failed one refuses the write), undo; `ignored()` (what git ignores there) and `changes()` (+N −M and the patch of files against the newest checkpoint, via a temp index) for the Files tab; `listing()` (the project page: each checkpoint's JSON trailer `agent checkpoint {"chat", "title"}` in its commit subject, and what changed after it) |
| `test_agent.py` | 1592 | Single-file test suite; must print `ok` (~25 s) |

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
  - After each step the run emits `signals` `{fails, fail_limit, calls, max_calls, repeat}` (`repeat`: the worst
    repeated call, tool name and count only, since its arguments may be file text). Only the latest is buffered, so a
    reconnect replays the current score. The Run tab's Stop signals card shows it while the run lasts (the repeat row
    only at 2 of 3; the calls row only with a cap), and at a score of 5 of 6 the composer's Answer now becomes the primary.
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
| GET | `/api/status` | Health, mode, `last_error` (the newest provider error, until the next success), models, chats list (each with `web`: some turn used a web tool, so trust is paused there; the header shows a "Web content in this chat" pill whose popover says so and opens Settings > Permissions), active runs, servers (model and SearXNG probed concurrently: ~2 s when both are down), the latest GPU reading; each call keeps the GPU sampler awake. Health per mode: Local probes llama-server, LAN `GET {LAN_URL}/models`, Remote never touches the network (`ready` when the key is set, else `not set up`) |
| GET | `/api/models` | The active mode's models: Local the launch scripts, LAN the server's ids with their context from settings (null until set), Remote the saved list with `key_missing` and `context` (the window a Test or run has read, else null; no network call) |
| GET | `/api/files?project=` | The chat's workspace (its project folder, or `out/`): newest 300 of the first 5000 files, gitignored and secret-looking ones left out. In a project the top 10 carry `adds`/`dels`/`diff` against the newest checkpoint |
| GET | `/api/search?q=` | FTS5 keyword search over past turns |
| GET | `/api/sources` | Settings > Search > Sources: `{days, pages}`, the `fetch_page` rows of the cache across chats within `cache_days` (search results are not pages), one per URL: `{url, chats: how many chats read it, last: newest read}`, newest first, at most 500. Never the cached text |
| GET | `/api/runs` | The `#runs` ledger, newest 300 first: each saved turn with its `outcome` (`done`, `forced` with the reason in `detail`, or null for a turn saved before outcomes were stored), its place `turn` in the chat (the `/t/<n>` anchor; null once compacted), model, seconds, prompt tokens (`est`: an estimate), tool calls; and the runs that ended in `error` or `stopped` (no turn, so no `turn`) |
| GET | `/api/shot` | Latest screenshot |
| GET | `/api/log` | Background command logs |
| GET | `/api/settings` | Memory, permissions, agent config (the active mode's), its defaults, and each `.env` key as set or not (never its value) |
| GET | `/local/{path}` | Serve project files (sandboxed) |
| POST | `/api/run` | Start a run (SSE stream) |
| POST | `/api/attach` | Attach to an active run's stream |
| POST | `/api/steer` | Inject a message or answer-now into a running chat |
| POST | `/api/compact` | Summarize old turns (uses the model) |
| POST | `/api/clear` | Delete all turns + cache + slot file for a chat, reset to new |
| GET | `/api/checkpoints?project=` | The project page: `{checkpoints, check}`. `checkpoints`, newest first (at most 20): `ref`, `at` (local time), `chat` and `title` (from the checkpoint's JSON trailer; one made before it has none), `files` (the first 3), `n`, `adds`, `dels` (what changed after it, until the next one, the newest until now: what Restore to it would revert). `check`: `{cmd, last}`, the project's AGENT.md `check:` command and its newest result (`ok`, `head`, `at`; null once the command changed). Creates no snapshot repo |
| POST | `/api/undo` | Restore a project to a checkpoint (`{project, ref, chat?}`; `ref` must be a `refs/agent/` one). With `chat` it is refused while that chat runs (the Undo button); without it, while any run is active (Restore on the project page) |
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
| GET | `/api/memory` | The Memory card: `?project=` → the facts with their token cost per prompt (exact on Local while its server is up, else estimated: `exact` false), the note titles, and the project's AGENT.md cost |
| POST | `/api/memory/add` | `{text}`: as the agent's `remember` (a long or multi-line text becomes a note) |
| POST | `/api/memory/remove` | `{text}`: removes that fact (by text, so a change made meanwhile is not misapplied) |
| POST | `/api/memory/note` | `{text}`: Move to notes. The note is saved first, then the fact removed: if the save fails the fact stays; a title that belongs to another note gets a ` (2)` suffix |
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

## UI (`web/src`, React 19 + Vite, no UI library, no animation library: motion is CSS, view transitions and a few rAF/WAAPI lines)

| File | Lines | What it does |
|---|---|---|
| `Project.tsx` | 55 | `#project/<name>` (R-D27), from the sidebar group heading's "Project page" icon (it shows with the + on hover) or the palette (typed): `Page` with Settings-style sections. Project (folder with Open folder and New chat here, access), Checkpoints (the last 20: time, the files they changed after and +N −M, the chat that made it, Restore as an arm button `Restore files?`, off while a run is active), Grants (write access, trust, each command prefix, with when and by which chat; Revoke asks first. Revoking write access removes the whole entry, which the button's question says; the permission map is read again right before it is saved), Check (the `check:` command and its last result as a `.pill`). A load or action that fails shows its message in the page, never a blank app |
| `Page.tsx`, `Runs.tsx` | 29, 34 | `Page`: the frame of a full page that replaces the chat column (`#runs`, `#project/<name>`; Settings has its own header): the `.spage` header with Back to chat and a 20/600 title, Esc and focus as on Settings. `Runs`: the `#runs` ledger (R-D26), reached from the sidebar's Runs entry or the palette: Tabs All / Forced / Errors over one Settings-style section of `Row`s, each a run (chat title linking to `#chat/<id>/t/<n>`, then time · model · duration · prompt tokens (≈ if estimated) · tool calls, the forced reason or the error under it) with a `.pill` outcome (✓ Done, ⚠ Forced, × Error, ■ Stopped; "—" for a turn saved before outcomes were stored). There is no export: the harness writes no output files |
| `Memory.tsx` | 36 | The Run tab's Memory card: the user's facts with their token cost, Move to notes, Remove, Add, and the project's AGENT.md cost (`/api/memory*`) |
| `Palette.tsx` | 59 | The command palette (Ctrl+K, a `Dialog` of `.ri` rows over the Settings `INDEX`): actions the state allows (New chat, Start or Stop the model through `useLaunch`, Start or Stop the search engine, Runs, Open Settings), chats, Settings rows, a project's page (typed only) and the chat's files. A leading `>`, `@` or `#` narrows it to actions, files or settings; matched letters are bold; arrows, Enter and Esc work, and focus returns to what had it. A chosen row runs once the dialog has closed. `/` (outside a field) focuses the sidebar search, which Ctrl+K did before. A Settings result opens `#settings/<page>/<row title>` (`settingsTo` in `route.ts`); Settings scrolls to and flashes that row |
| `App.tsx` | 407 | State hub: status poll, run loop (`ask()`), queue/steer, shortcuts, resizers, drawers; the hash routes (`route.ts`: `#chat/<id>[/t/<n>]` is the open chat, a switch pushes an entry and Back/Forward reopen chats; `#settings/…`, `#runs` and `#project/<name>` take the chat column (from a page another page replaces its history entry, so Back still returns to the chat), `Chat` stays mounted and hidden, so scroll and live state survive; a `/t/<n>` anchor scrolls to turn n and flashes it); the mode's model list (`/api/models`, outside Local) |
| `Chat.tsx` | 547 | Thread (trace, step folding, approval card: a decision folds the card away (grid rows to 0 and opacity out over `--d-open`) and a one-line outcome (`Done`: "Allowed once" or "Denied", the command struck through when denied) fades in after it; under reduced motion it swaps at once), composer (gate: Start model in Local opens the picker's menu, Set up a model elsewhere), the model picker in the composer bar, right of Think and Answer now and before Run (a menu in every mode: LAN and Remote pick a model; Local lists the launchers with Start/Stop, v1.3.45; every mode ends with a "Search" row: SearXNG up/stopped + Start/Stop, the same `useLaunch` as Settings > Search), no stats line (v1.4.62: the composer has no metrics, busy, spill or last-status line: /compact's progress and a refused command or compact result are one muted narration line at the end of the thread, a failed or stopped run is its own error line in the trace, and the spill warning is the Machine card's),  the header ⋯ menu (Rename, Fork, Clear chat: the sidebar row menu's actions on the open chat; Clear is a press-twice danger row and is not shown while the chat runs or when it is empty; `/clear` still works), scroll-stick, `@file` / `/command` popup, working-folder chip (the folder name; the full path is its tooltip and aria-label; the menu has Open folder), spill warning in the Machine card (Local) |
| `Sidebar.tsx` | 283 | Chats grouped by project ("No project" always last), search, chat menu (fork/pin/unread/archive/rename/delete), a pinned footer (Runs, Settings, theme); a project group's heading has a Project page icon beside its +. The Models and SearXNG panels were removed in v1.3.44: model start/stop lives in the chat header menu and Settings > Model, SearXNG in Settings > Search |
| `settings/` | 12-174 each | Settings as a full page at `#settings/<page>`, centered on the window with the activity rail hidden: `Settings.tsx` (nav, Back to chat, Esc, focus; the hash route lives in `../route.ts`: Back to chat, the browser's Back and Esc return to the open chat; a chat picked from the sidebar replaces the Settings entry), `Find.tsx` (Search settings: a static `INDEX` of every row; a pick opens the page, scrolls, focuses and flashes the row), `ui.tsx` (`Row`, `Num`, `Toggle`, `TestRow`, `SLink`, `LaunchBtn`), one file per page: General, Model (mode switch, Local launcher rows with Start/Stop, per-mode models, sampling, Test), Providers (write-only keys, LAN URL), Search (SearXNG state + Start/Stop, Test, then the Sources section: `Sources.tsx` lists the pages the agent has read before, from `/api/sources`, grouped by site, each with how many chats read it and when, and Open in your browser through `/api/open`; addresses and dates only, never the page text), Permissions, Limits (Local and LAN), Tuning (guide, Local and LAN), Advanced. Numbers save on blur; range errors show under the field |
| `RightPanel.tsx` | 145 | Activity rail, tabs Run / Files / Machine. Files: the 10 newest files with +N −M, their diff and Open (OS default app). Machine: GPU and model terminal (Local only), the search engine (SearXNG state + Start/Stop), browser, dev servers |
| `RunTab.tsx` | 59 | Run tab: the Stop signals card of a live run (failure score, tool calls, repeat guard), context bar (`budget`, "≈" when `budget.exact` is false: the turn was estimated, not measured), sources (one link per host read, from the successful `fetch_page` / `browser_navigate` calls), files touched, for the chat on screen; a card that does not apply is not rendered. The three rail panels stay mounted |
| `md.tsx` | 104 | Regex markdown → HTML string (tables, code blocks with copy); the text's top heading becomes h2 |
| `verified.ts` | 25 | Parses the "Verified:" / "Not verified:" lists of a forced answer (no heading, no card; prose after the lists is kept as `tail`) and the forced reason from the trace |
| `highlight.ts` | 44 | `esc()` and `hl()`: the syntax tokenizer of fenced code blocks (comments, strings, numbers, keywords, calls, properties, types) |
| `Dialog.tsx` | 82 | Icons, the one native `<dialog>` shell (`head`, `foot`, function children), `CopyBtn` |
| `Preview.tsx`, `api.ts` | 28, 75 | File preview dialog: the head is `.hbar.lg` with the path in 12 mono (folder `--t-3`, name `--t-hi`, the folder clipped first), Copy, Open with the default app, Download (Text), a divider, ×; `get`/`post`/`openOS` + shared types + `useLaunch` (model/SearXNG start/stop: pending until the poll catches up, inline errors) |
| `ui.tsx` | 84 | `Button`, `IconButton`, `IconSwap`, `SwapText`, `Switch`, `RenameInput` (the sidebar row and the header title), `tip()` + `Tip` (tooltips), `vt()` (view transitions; one skipped by a newer one is expected, not an error) |
| `main.tsx` | 5 | Mounts `App` |
| `style.css`, `chat.css` | 547, 186 | All styling: tokens, controls, rows, motion, reduced motion (`style.css`); the chat column and composer (`chat.css`) |

Layout (rules in the design system below): sidebar | chat card | activity rail (the thread and composer column is `--col`, 56rem), both side panels resizable (sidebar ≥14rem, rail ≥16rem, ≤20vw, widths in
localStorage). `NARROW` (≤68em): rail becomes a right drawer, sidebar starts collapsed. `PHONE` (≤40em): sidebar becomes a
left drawer (width `min(18rem, 85vw)`, `--scrim` behind it; it slides in on `--d-open` and out on `--d-close` through `@starting-style` and `allow-discrete`, the scrim fades with it and stays mounted `hidden` so it can; the toggle turns into a × "Close sidebar"; Esc, the scrim, the × and picking a chat close it, and focus goes back to the Menu button that opened it; a collapsed sidebar on the phone is `.is-closed`, never the icon column). The JS and CSS breakpoints are kept in sync by hand. The collapsed sidebar is a 64-wide column of icon rows (44 square, one column: toggle, New chat, New project, Search, the model LED, then Settings and theme at the foot); every icon has a tooltip that names its hidden label, focus works as in the open sidebar, and a dot on the toggle (`.side-tog`: `--ok` = a run in another chat, `--t-hi` = unread chats) says there is something to see.

Data flow:
- `/api/status` polled every 2 s; it carries chats, active runs, models and servers.
- `ask()` posts `/api/run` (or `/api/attach` on 409 / resume) and reads SSE by hand. One live run is rendered at a time;
  the chat on screen owns the composer only when `live.chat === chat` (`here`). The poll prefers the on-screen chat's run.
- Keyed by chat: `streaming`, `queue`, `drafts`. Sending while another chat runs queues; Enter during your own run steers. The composer's main button says which: Stop, or Steer once text is typed (its click = Enter), Queue, Start <model> (the last started launcher, else the first), Run.
- localStorage: `sidebar`, `sideW`, `railW`, `railTab`, `theme`, `remoteNoticeOk` (the data-use note was confirmed), `project:<chat>` (pending project of an unsaved chat), `folded` groups.
- The Files tab refetches `/api/files` on chat switch and after each write in a run; a stale reply for another chat is dropped.
- Live answers render as markdown while streaming; runs of 4+ plain steps fold into "Steps" (newest 2 stay visible live).
- A forced answer (tool-call cap, failure score, Answer now; its trace holds the reason) whose text ends in Verified / Not verified lists renders them as a two-column card (`.verdict`: ok check on Verified, a `--t-3` dash on Not verified, never red; the text before and after the lists stays prose) with the reason (the trace's amber "answered after…" line is dropped then, the footer says it) and, on the last turn, a **Continue** that sends "continue from Not verified" through the normal submit path. Remote turns have no lists, so no card.
- Checkpoint `nar` lines get an **Undo** button (a two-click `Button arm`; hidden while the chat runs) that
  posts `/api/undo`; the result shows in the footer message.
- Saved answers show a "Sources" row: one link per host the turn read (from its trace's successful
  `fetch_page`/`browser_navigate` calls). `warn` items render as an amber `ai-nar` line.

After editing `web/src`, run `npm run build` in `web/`: the backend serves `web/dist`.

### UI design system (as built)

Direction: a private coding agent on your own GPU. Exact, quiet, a little mechanical; a workbench at night (terminal logs,
instrument readouts, a status LED). Chrome stays quiet: a control is text or an icon whose color does the work, and a
background is earned only by the one primary action, a selection, a field, or something floating over content. Content and
live state carry the color. The working plan and the approved specimen sheet are kept privately by the maintainer; this
section is the public record of the system and is checked against `style.css`, `chat.css` and `web/src`.

**Class names.** A class is named for what it is, in words you can grep: `.user-msg` (a question bubble), `.reply` (the assistant's column), `.reply-note`, `.reply-actions`, `.md-heading`, `.md-quote`, `.diff-body` / `.diff-line` / `.diff-num` / `.diff-text` and the counts `.diff-add` / `.diff-del`, `.call-sig` (a tool call's signature, with `.call-name`, `.call-args`, `.call-punct`), `.picker`, `.queue-row`, `.err-line`, `.io-label`, `.push-end` (`margin-left:auto`), `.page-title`, `.set-sec` (a Settings section, a `fieldset`), `.num-field`, `.row-control`, `.model-row` / `.model-cell` / `.model-id` / `.model-head` / `.model-act` / `.model-lab` / `.model-row-note` (the Settings model table), `.find-results` / `.find-opt` (Settings search), `.tool-group` / `.tool-group-head` / `.tool-group-count` (a run of tool calls and its header row), `.decision` / `.decision-text` (the one-line result an approval card collapses into), `.status-icon` (the Start/Stop icon button), `.path-dir` (the dimmed folder part of a path in a head), `.is-entering` (the new layer of a label swap, fading in). The short names that stay are shared building blocks, defined once and documented here: `.ri` (the row item), `.sw` (the switch), `.acc` / `.acc-in` (the collapse), `.shine` (shiny text on a live state), `.swap` / `.swt` (the icon and label swaps), `.pill` (a count or state capsule), `.hc` (hidden when the sidebar is collapsed), `.sr` (screen-reader only), `.lg` and `.mono` (modifiers that only ever sit beside `.hbar`: the 44 dialog head, the path or language head), `.kv` (a key-value row), `.ic` / `.ic-s` (an icon, its small size), `.is-*` (a state).

**Cascade layers.** Every rule of `style.css` and `chat.css` is in one of six layers, weakest first: `reset`, `tokens`, `base` (elements, the Text button, fields), `components`, `surfaces` (menus, popups, dialogs, tooltip), `state` (hover and touch media, reduced motion, the resize cursor). A later layer wins whatever the specificity, so a hover rule can't be outranked by a variant. `!important` remains only in `[hidden]` and the reduced-motion block.

**Spacing.** Every padding, margin, gap and inset is a token: `--s-1` 4 · `--s-2` 8 · `--s-3` 12 · `--s-4` 16 · `--s-5` 20 · `--s-6` 24 · `--s-8` 32 · `--s-12` 48 (rem), plus two named exceptions, `--s-1h` 6 (an icon and its label) and `--pad-row` 10 (row padding, the menu-row inset). `--pad` (the page gutter, a clamp) is separate. 1-3px nudges stay raw; a few centring offsets stay raw (comment at the top of the tokens).

**Icons.** Tabler outline (MIT, tabler.io/icons), 16px (`--ic`) with a 1.75 stroke (`--ic-stroke`), one `.ic` rule for every icon; the paths live in `Dialog.tsx` (`icon()`; `md.tsx` draws Copy and Check from the same paths as strings). Icons Tabler's set here lacks (More, Pencil, Trash, Lightbulb, Copy, thumbs, Undo, the refresh arrows) keep their earlier outline paths at the same size and stroke. Two exceptions at 24px: the prompt glyph in the empty-state heading and the drop-zone tile.

**Sizes.** Control heights `--h-s` 28 (S) and `--h-m` 32 (M); row heights 32 (one-line rows, sidebar chats too; 44 under `pointer: coarse`).

| Radius | Value (px) | Used by |
|---|---|---|
| `--r-xs` `--r-sm` | 3, 4.5 | marks and legend swatches; kbd, inline code, tooltips, S controls |
| `--r-md` | 6 | M controls and rows: buttons, inputs, nav, chat rows, code boxes |
| `--r-lg` `--r-xl` | 9, 12 | menus, cards, dialogs, tabs bar; composer, drop zone, user bubble |
| `--r-pill` | 999 | pills, switches, meters (circles stay 50%) |

`--sq` is .75 (the base radii 4, 6, 8, 12 and 16 are multiplied by it): plain round corners, no squircles; circles and pills stay round. Nested corners are concentric: inner = `max(var(--r-xs), outer - inset)`.
Touch: under `pointer: coarse` (one block in the `state` layer) every hit area is 44: `.iconbtn` (44 square), the rows `.ri`, buttons, pickers, tabs, section labels, fields and selects grow their real height; the switch keeps its 36x20 look and a `::before` makes its hit area 44; the resizer's hit area is 44 wide, laid over the chat's edge; a link inside text keeps its look and gets a 44-tall box laid over it (`::after`).

**Controls** (shared state rules: **disabled** = opacity .45 and `cursor:not-allowed`, Primary instead turns neutral
`--fill-3` / `--t-3`; **focus** = one rule, `:focus-visible { outline:2px solid var(--ring); outline-offset:2px }` (`--ring` is `--accent` in dark, `--accent-2` in light), for buttons, rows, fields and links alike; offset -2 inside the clipping scrollers (sidebar, Settings column, rail, thread); the exceptions are menu and listbox items (focus is the `--hover` fill), the composer field and the attach label (the ring goes on the container), and the resizer (the line turns the ring color); never removed without a replacement; **busy** = the label cross-fades
("Saving…"), plus disabled; spinners are neutral). Only Primary and the Stops have a fill; every other button is Text (no fill or border at rest, the `--hover` wash on hover, `--press` pressed).

| Variant | In code | Look | Used for |
|---|---|---|---|
| Primary | `Button variant="primary"` | accent fill, `--on-accent` text, M 32 (`size="s"` = 28); hover brightens 10% | Run (the composer's main button names what Enter does: Run, Steer with text typed during your own run, Start <model> with none running; Queue is Text, behind another chat's run; Stop is the danger one), Save (only when dirty), Create, Confirm, Allow once; one per view |
| Stop | `Button variant="danger"` | `--bad-t` on a `--bad-s` tint; hover 28% red | the composer's Stop; dev-server Stop |
| Text | `Button` (the default `variant="text"`; a bare `<button>` and `a.btn` look the same) | `--t-2` 14/500, no fill or border; hover the `--hover` wash + `--t-hi`; pressed `--press`; an `icon` leads the label in `--t-3` | Cancel, Back to chat, Always allow, Answer now, Deny, Remove, Retry, Reset, Add, Edit, Test, Manage, Import, Export, Fetch |
| Arm | `Button arm="Restore files?"` | Text; the first click swaps the label for the question and turns it `--bad-t` on `--bad-s` for 3 s, the second runs `onClick` | Undo; Delete and Clear are the same press-twice as a danger row (`.ri.danger`) in a menu |
| Icon | `IconButton` (`ui.tsx`), `.iconbtn` | one size, 28 (`--h-s`, `--r-sm`), 16px icon `--t-3`; hover the `--hover` wash + `--t-hi`, pressed `--press`; `aria-pressed` = `--t-hi`, not the accent | copy, rate, open, row ⋯, collapse, theme, attach |
| Icon danger | `IconButton tone="danger"` | × `--t-3`, always visible; hover `--bad-t` | revoke a rule, remove a queued message or model |
| Status icon | `.iconbtn.status-icon` (+ `.is-stop`), `LaunchBtn` | play `--ok` / stop `--bad`; busy: a neutral spinner | Start/Stop model and SearXNG |
| Picker | `.picker` (M), `.picker.picker-s` (S) | text + chevron, no box; open (`aria-expanded`) = the selected look (below) | composer model picker, working-folder chip |
| Switch | `Switch` (`ui.tsx`), `.sw` | flat 36×20 track (off `--fill-3`, on `--accent`: a switched-on option is live) and a flat 16px knob with a 1px `--edge` hairline: `--t-hi` off (`--raised` in light, where `--t-hi` is near-black), `--on-accent` on; no shadow, gradient, squash or check; the knob moves on `--spring` | Think, Trust, memory toggles |
| Tabs | `Tabs` (`ui.tsx`: `items`, `value`, `onChange`, `label`), `.tabs` `.tab` | `role=tablist` with `role=tab` buttons (`aria-selected`, Left/Right move and select), sans 12/500 `--t-3`, M, selected `--t-hi`; the selected tab is one `--fill-2` pill that slides inside a `--sunken` track (`useSlidingPill`: the container's `::before`, moved by `--pill-x/y/w/h` measured off the selected child, on the spring; no transition on first paint or when the hidden bar is shown again (a hidden bar disarms it); reduced motion jumps). The Settings page nav uses the same hook with an `--accent-s` pill | rail Run/Files/Machine, Settings Mode |
| Floating | `IconButton floating` | 32 round, `--raised` + `--edge` + shadow; its place comes from the parent (`.composer`, `.lightbox`) | Jump to latest (hidden while `inert`), the lightbox close |

Pressing a `Button`, an `.iconbtn` or a bare button scales it to .95 in `--d-press`; the rest transition is `--rel` (`--d-spring` on `--spring`), so the release springs back. Under reduced motion there is no scale.
Fields: inputs and selects are M 32 app-wide (the textarea keeps its own height); borders `--line-ui`.

**Rows**

Selected (R-D11), one rule: a row with `aria-current` (the open chat, the Settings entry), `aria-selected=true` (search results, the composer's @ and / list), an open picker (`.picker[aria-expanded]`) or an open diff row (`.frow` holding an expanded button) gets an `--accent-s` fill, a 2px `--accent` bar 6px in from the top and bottom, and a `--t-hi` label. Disclosure heads (thread steps and groups, project groups) also use `aria-expanded` but are not selections. Row hover everywhere is the `--hover` wash.

| Row | Class | Height / content |
|---|---|---|
| Row item (every row below: nav, project group, menu and composer-list items, Settings nav and search results, thread headers, file rows) | `.ri` | one box: 32 (44 under `pointer: coarse`), pad-x 10, `--r-md`, 16px icon `--t-3` 6px from its 14/400 `--t-2` label; `.mono` = 12 mono data; `.danger` = `--bad-t` text, no fill; hover = the `--hover` wash + `--t-hi`. Layout-only bits (the two-line search result `.opt`, `.pg-t`, `.file`) stay on their own class |
| Nav (sidebar top and footer, Settings page nav) | `.ri` | the New chat + is `--t-3` like every nav icon; the sidebar Settings entry is `aria-current="page"` and shows the selected look; the Settings page nav is the sliding pill (below) |
| Group (a project) | `.pg-h` `.pg-t` | 32; folder 16 (so the name starts where the nav labels do), name, count 12 mono, "+", chevron (the whole row toggles); "+" and chevron on hover/focus, always on touch |
| Section label | `.label` | 32; 12/500 sans `--t-3` + chevron |
| Chat | `.chat` | 32 (44 under `pointer: coarse`), one line: title 14 `--t-2` and, right-aligned, a state word only in 12 sans `--t-3` (pinned, answering, queued N, draft; nothing otherwise). Chats are indented under their project: titles start at x 52, the second text edge after the labels at 44; selected (`aria-current` on the pick button) = the selected look; the pick button is the `.ri` row and `.chat` wraps it with the ⋯; live LED / unread dot in the left gutter (unread: the title is 500 `--t-hi`); ⋯ on hover |
| Model (Local) | `.model` | LED + script name 12 mono + Status icon; running = green LED, a `--fill` row, title `--t-hi` (at least 32, taller when its second line shows) |
| Menu (panel + rows) | `Menu` (`ui.tsx`: `anchor`, `minWidth`, `label`), `.menu`, `.pop`; `.ri`; `.menu-t`; `.cm-sep` | one geometry for the header chat and model menus, the folder menu, the approval card's Always allow menu and the pointer-placed sidebar chat menu (the same `.menu` look and `.ri` items; the sidebar one keeps its own positioning). `Menu` is a popover that opens below its anchor, left edges aligned, and flips above or to the other edge when there is no room (CSS anchor-position fallbacks); arrows, Home and End move between items. A group label and a note are one class, 12/500 `--t-3`; panel pad 4, `--r-lg`, 1px `--line`, `--raised`; row = `.ri`, text 14 `--t-2`; hover and focus `--hover` + `--t-hi`; label and note 12 `--t-3` at the row text's inset; separator 1px `--line` bleeding to the panel edge; trailing slot: key hint 11 mono, check 16, status word (Start / Stop) 12; model ids and paths 12 mono; danger = `--bad-t` text, no fill, kept on hover; disabled = the one .45 rule |
| Dialog | `Dialog` (`Dialog.tsx`): `.hbar.lg`, `.mbody`, `.foot` | one shell, three shapes. Head `.hbar.lg` (44): title 16/600 `--t-hi`, × an `IconButton` 4px from the edge, hairline below. Body pad 20 and the only part that scrolls . Foot pad 12 16, end-aligned, gap 8, Text then Primary (Cancel, Save). **Standard** 800 (System prompt, Import); **small** 520 (New project: one field with Create inline, disabled until a name is typed; the Remote data-use notice: "Stay local" Text, focused, then "Use remote" Primary, shown on the first switch to Remote and remembered in `remoteNoticeOk`); **notice** = small with a foot. Deletes have no dialog: they keep the menu's press-twice. `[data-focus]` takes the focus on open |
| Lightbox | `dialog.lightbox` (`RightPanel.tsx`) | the agent-browser screenshot enlarged. A 44 pill × (`.lb-x`) fixed top right on a 70% `--bg` disc with a hairline edge, so it reads on any image; caption below the image, "Agent browser · 1280×800", 12 mono `--t-2`. × , Esc, a backdrop click and a click on the image (cursor `zoom-out`) all close through the dialog's `shut()`, so the exit transition runs |
| Bordered list row | `.item` (`Row`; `.item.model-row` a model row; a tuning note; a trusted command with `code` + Icon danger always visible) | a `--line2` hairline above, at least 60 tall with 10 of room; a Settings row is title 14/500 + description 14 `--t-3` with the control right; page title 20/600. Each Settings section (`Sec`) is a `.panel` card (padding-inline 16) under its 16/600 legend, and the first row of a card has no hairline. The tuning table's cells share the hairline |
| KV (Run tab: GPU, the context legend) | `.kv` | key 12 `--t-3` (a leading swatch for the legend), value 12 mono `--t` |
| File | `.file` `.frow` | 32; icon + name 12 mono + dir 12 mono + `+N −M` (a zero side isn't shown); open diff = 2px bar |
| Thread header (thinking, tool group, step) | `.tool-group-head` and kin | 32, inline padding 8; the group head is icon + "N tool calls" (a group of only diffs reads "N file changes") + `+N −M` + chevron, with no tool names, and takes the row's colour (`--t-2`, `--t-hi` on hover), not link blue. Expanded, `.steps` is a 1px `--line` guide rule 16 in, and each call is its own row: a `--ok` check when it finished, the spinner while live, the mono signature, its `+N −M` |
| Panel | `.panel` (+ `.hbar`) | the one bordered surface: `--surface`, `--line` border, `--r-lg`. Rail cards (hover `--edge-hi`; head 32 in 12/500 sans `--t-3`), the approval card (`.ask`), thinking text (`.think-b`), answer quotes and tables (`.mq`, `.mtable`); `.inset` sets one into a card (the browser frame). Layout stays on the second class |
| Code surface | `.code` (`.io`) | the one code box: VS Code colors (`--code-bg`, `--code-fg`), `--line` border, `--r-md`; with a `.hbar.mono` head for a diff view or an answer's code block (fenced blocks with a known language get syntax colors from `highlight.ts`: keyword, control, string, number, comment, type, function and property/key = `--code-kw`, `-ctl`, `-str`, `-num`, `-com`, `-type`, `-fn`, `-var`; no library, the code is escaped piece by piece, and inline `code` is never colored), bare for the approval card's command and file previews. `.code.io` = tool input/output and the model terminal: `--sunken`, `--t-2`, wrapped |
| Pill | `.pill` (+ `.tone-*`, `.mono`) | a small label on `--fill`, 12/500, `--r-pill`: the approval-required tool names in Settings (an `IconButton` trails each), "needs approval" on a waiting tool group (`.tone-warn`, a blinking `.dot`), the chosen approval option (`.tone-ok`) |
| Spinner, chevron | `.spin`, `.chev` | one spinner, sized `1em` (14 in a step header or a Status icon, 12 in a 12 line), neutral; one chevron, 14 `--t-3`, pointing down and turning by `--r` on `--d-open` (up when a disclosure, picker or diff row is open; a sidebar section points right when closed) |
| Muted, empty | `.muted`, `.empty` | `.muted` = `--t-3` 12, for any hint, meta or sub line (chat state word, the chat header's sub line (project, question count and where the data goes: "Nothing leaves this PC" in Local, "Goes to <host> only" on a LAN, "Goes to <provider>" in Remote; it wraps on the phone), a composer-list description, a search result's page, a card note); `.empty` = a quiet 14 `--t-3` line for "nothing here" (no chats, no files, the Run tab before work), with an optional ring + title + hint (the browser card) |
| Header bar | `.hbar` (`.lg`, `.mono`) | the one head: 32 (`.lg` 44, the dialog head), padding 12 (the dialog's left 20), 12/500 sans `--t-3`, icons `--t-2`; the trailing icon button sits 4px from the edge. `.mono` = a path or a code language, 12 mono `--t-2`, with the hairline below it. Used by rail cards, diff and code views (with a Copy button) and dialogs |

**Type.** Four sizes by role, all tokens (`--fs-xs/sm/md/title`; no 11, 13, 15, 18 or 22; `--read` is the message size, 14); weights 400/500/600 (`--fw-r/m/b`); line heights `--lh-ctl` 1, `--lh-row` 1.3, `--lh-body` 1.5, `--lh-read` 1.7.

| Size | Token | Role |
|---|---|---|
| 20 | `--fs-title` | chat header title, Settings page title, answer h1/h2, empty-state heading |
| 16 | `--fs-md` | dialog titles, brand, Settings section legends, answer h3 and below |
| 14 | `--fs-sm` (`--read` for answers and the user bubble) | body, answers (72ch measure; code blocks and tables keep the full column), composer, controls, buttons, rows, nav, menu items, inputs |
| 12 | `--fs-xs` | meta, rail panel data, mono data (paths, model ids, signatures, Settings tables, code blocks; tables inside answers are 14), counts, key hints (plain text, no key caps), chips |

Mono only for code, paths, counts, IDs and keycaps (a table or field header is a label: sans). Control heights are S 28 and M 32 only (`--h-row` 44 is the touch row, never a desktop size); the switch's 36x20 and the textarea are the only other control boxes. Fonts: IBM Plex Sans (variable) and Plex Mono, self-hosted in `web/public/fonts`.
`text-wrap: balance` on headings, `pretty` on answers. Single-line labels trim to cap height (`text-box`, with `--trim` giving the padding back).

**Palette: monotone, with an Arctic accent.** Two neutrals carry 90%: ink (`#0B0B0C`) and paper (`#F4F6F8`), flipped per theme. The
Arctic blue `#4DB6D6` is a 10% accent, and only on: the Primary fill, the focus ring, links, the selected row, the switch's on track
and the hover/press washes (`--hover`, `--press`); `--accent-t` is the accent as text (darker in light), and the
pointer halo (`.glow`) keeps it too. Nothing else is blue. Status is its own green/amber/red (`--ok`, `--warn`, `--bad`), also the
live LED (`--ok`); sand and rose are data series only (the context meter), never status. Links are underlined, with a color shift and
a 2px underline on hover, nothing else. Code blocks use VS Code Dark+ / Light+ (`--code-bg`, `--code-fg`) so they read as code, not as UI. `prefers-contrast: more` turns the hairlines into `--line-ui`, `--t-3` into `--t-2`, doubles the fills and thickens the focus ring to 3px; `forced-colors: active` gives the selected row, sliding pill, switch, meter and resizer an outline or border in system colors, and the marks that are only a fill (LEDs, unread and jump dots, caret, legend swatches, separators) `CanvasText`. A hint (`.muted`, `small`) inside a hovered or selected row steps up to `--t-2`: the wash under it lowers `--t-3` below 4.5:1 in dark.

**Color** (hex; every color lives in the two token blocks). Light theme redefines every token under `:root[data-theme="light"]`; it follows
Windows until the sidebar's Sun/Moon button picks one (`localStorage.theme`, set before first paint by `index.html`).

| Role | Tokens | Rule |
|---|---|---|
| Text, four roles | `--t-hi` (titles, active) · `--t` (body) · `--t-2` (controls at rest, secondary) · `--t-3` (meta, placeholders, icons) | the only text colours; `--t` is `--ink` |
| Surfaces | `--bg` `--panel` `--surface` `--raised`; `--sunken` for wells (code, tool I/O, terminal) | neutral ink and paper. Floating shell: the sidebar and rail sit on `--bg` with no separators, the chat and Settings are a stage card (`.main`: 8px top and bottom margin, 1px `--edge`, `--r-lg`, `0 1px 2px var(--shadow)`, fill `--stage` = `--surface` dark / `--raised` light); the user bubble is `--bubble` (= `--bg`), 1px `--edge`, `--r-lg` all round, no tail; on the phone (≤40em) the stage has no margin, border, radius or shadow; `--panel` is for dialogs; fills `--fill` `--fill-2` `--fill-3` for hover, selected, stronger hover |
| Borders | `--line` (separators, cards; `--line2` `--line3` fainter) · `--line-ui` (fields, composer; opaque: 3.3:1 on the dark bg, 3.4:1 on the light; 3.0 and 3.6 on the surfaces) | see-through tints of the lightest ink; Text buttons have none; `--edge` = the switch knob's hairline, `--edge-hi` = card hover |
| Arctic `--accent` | the Primary fill, the focus ring (`--ring`), links, the switch's on track, the text selection (`--accent-s`), the hover and press washes (`--hover` `--press`, being adopted by buttons and rows); the selected row (`--accent-s` fill + 2px `--accent` bar) | never borders, chrome text, spinners, checks, tags, status, data series |
| Semantic | `--ok` / `--ok-t` start, added lines, success, the live LED (green) · `--bad` / `--bad-t` / `--bad-s` stop, errors, deleted lines, danger · `--warn` / `--warn-t` warnings (amber); status text always takes the `-t` variant (`--ok`, `--warn` and `--bad` are fills, LEDs and icons: they miss 4.5:1 as text on the light theme), as `.tone-warn` / `.tone-bad` / `.tone-ok`, `.diff-add`, `.cm-ok`, `.cm-bad` (errors, provider messages, a pill) · `--sand` / `--rose` series only: the context meter's Tool results and Agent, the rest neutral steps · `--link` / `--link-hi` links, underlined | a warning is icon + text, never a tinted card; a setting still to be made is a neutral note, never error red |

**Token table** (generated by `npm run tokens` in `web/` from the `:root` blocks of `style.css`; edit the CSS, not this table). `·` = the dark value applies to both themes. `prefers-contrast: more` overrides `--line*`, `--edge*`, `--t-3` and the fills, described above.

<!-- tokens:start -->
| Token | Dark (or the only value) | Light |
|---|---|---|
| `--bg` | `#0B0B0C` | `#F4F6F8` |
| `--panel` | `#18181B` | `#E6E9ED` |
| `--surface` | `#141416` | `#FBFCFD` |
| `--raised` | `#222226` | `#FFFFFF` |
| `--sunken` | `#070708` | `#E8EBEF` |
| `--fill` | `rgba(236,238,242,.06)` | `rgba(11,11,12,.05)` |
| `--fill-2` | `rgba(236,238,242,.10)` | `rgba(11,11,12,.08)` |
| `--fill-3` | `rgba(236,238,242,.18)` | `rgba(11,11,12,.16)` |
| `--hover` | `rgba(77,182,214,.10)` | `rgba(30,126,160,.08)` |
| `--press` | `rgba(77,182,214,.16)` | `rgba(30,126,160,.14)` |
| `--line` | `rgba(236,238,242,.10)` | `rgba(11,11,12,.11)` |
| `--line2` | `rgba(236,238,242,.07)` | `rgba(11,11,12,.075)` |
| `--line3` | `rgba(236,238,242,.045)` | `rgba(11,11,12,.05)` |
| `--line-ui` | `#626269` | `#80868F` |
| `--edge` | `rgba(236,238,242,.12)` | `rgba(11,11,12,.12)` |
| `--edge-hi` | `rgba(236,238,242,.22)` | `rgba(11,11,12,.24)` |
| `--ink` | `#DCDCE0` | `#1C1D20` |
| `--t-hi` | `#ECECEF` | `#0B0B0C` |
| `--t-2` | `#B4B4BB` | `#3D3F45` |
| `--t-3` | `#8B8B93` | `#5F636B` |
| `--link` | `#4DB6D6` | `#156A89` |
| `--link-hi` | `#A9E4F7` | `#104E6F` |
| `--accent` | `#4DB6D6` | `#4DB6D6` |
| `--on-accent` | `#0B0B0C` | `#0B0B0C` |
| `--accent-t` | `#4DB6D6` | `#156A89` |
| `--accent-2` | `#1E7EA0` | `#1E7EA0` |
| `--accent-s` | `rgba(77,182,214,.16)` | `rgba(77,182,214,.22)` |
| `--ring` | `var(--accent)` | `var(--accent-2)` |
| `--bubble` | `var(--bg)` | `var(--bg)` |
| `--stage` | `var(--surface)` | `var(--raised)` |
| `--ok` | `#5DB87E` | `#2E8A57` |
| `--warn` | `#D9A441` | `#B07410` |
| `--bad` | `#E06666` | `#C83E3E` |
| `--sand` | `#D5BE4D` | `#A08A1F` |
| `--rose` | `#D54D7B` | `#A01F4A` |
| `--ok-t` | `#8ED3A6` | `#1F6B41` |
| `--warn-t` | `#EAC27A` | `#85560B` |
| `--bad-t` | `#F29C9C` | `#A12F2F` |
| `--ok-s` | `rgba(93,184,126,.14)` | `rgba(46,138,87,.12)` |
| `--bad-s` | `rgba(224,102,102,.15)` | `rgba(200,62,62,.10)` |
| `--code-bg` | `#1E1E1E` | `#FFFFFF` |
| `--code-fg` | `#D4D4D4` | `#000000` |
| `--code-kw` | `#569CD6` | `#0000FF` |
| `--code-ctl` | `#C586C0` | `#AF00DB` |
| `--code-str` | `#CE9178` | `#A31515` |
| `--code-num` | `#B5CEA8` | `#098658` |
| `--code-com` | `#6A9955` | `#008000` |
| `--code-type` | `#4EC9B0` | `#267F99` |
| `--code-fn` | `#DCDCAA` | `#795E26` |
| `--code-var` | `#9CDCFE` | `#001080` |
| `--scrim` | `rgba(0,0,0,.62)` | `rgba(11,11,12,.32)` |
| `--shadow` | `rgba(0,0,0,.5)` | `rgba(16,18,22,.10)` |
| `--eo` | `cubic-bezier(.22,1,.36,1)` | · |
| `--fs-xs` | `.75rem` | · |
| `--fs-sm` | `.875rem` | · |
| `--fs-md` | `1rem` | · |
| `--fs-title` | `1.25rem` | · |
| `--read` | `var(--fs-sm)` | · |
| `--fw-r` | `400` | · |
| `--fw-m` | `500` | · |
| `--fw-b` | `600` | · |
| `--lh-ctl` | `1` | · |
| `--lh-row` | `1.3` | · |
| `--lh-body` | `1.5` | · |
| `--lh-read` | `1.7` | · |
| `--d-press` | `.1s` | · |
| `--d-close` | `.1s` | · |
| `--d-hover` | `.15s` | · |
| `--d-menu` | `.15s` | · |
| `--d-open` | `.25s` | · |
| `--d-enter` | `.3s` | · |
| `--d-spring` | `.5s` | · |
| `--d-flash` | `1.4s` | · |
| `--d-shine` | `2.2s` | · |
| `--d-blink` | `1s` | · |
| `--d-spin` | `.8s` | · |
| `--d-pulse` | `2s` | · |
| `--d-stagger` | `40ms` | · |
| `--d-tip` | `.5s` | · |
| `--spring` | `linear(0, .076 5%, .244 10%, .438 15%, .619 20%, .769 25%, .88 30%, 1.004 40%, 1.037 50%, 1.032 60%, 1.018 70%, 1.006 80%, 1)` | · |
| `--rel` | `var(--d-spring) var(--spring)` | · |
| `--ic` | `1rem` | · |
| `--ic-stroke` | `1.75` | · |
| `--h-s` | `28px` | · |
| `--h-m` | `32px` | · |
| `--h-row` | `2.75rem` | · |
| `--t` | `var(--ink)` | · |
| `--sq` | `.75` | · |
| `--r-xs` | `calc(4px * var(--sq))` | · |
| `--r-sm` | `calc(6px * var(--sq))` | · |
| `--r-md` | `calc(8px * var(--sq))` | · |
| `--r-lg` | `calc(12px * var(--sq))` | · |
| `--r-xl` | `calc(16px * var(--sq))` | · |
| `--r-pill` | `999px` | · |
| `--s-1` | `.25rem` | · |
| `--s-1h` | `.375rem` | · |
| `--s-2` | `.5rem` | · |
| `--pad-row` | `.625rem` | · |
| `--s-3` | `.75rem` | · |
| `--s-4` | `1rem` | · |
| `--s-5` | `1.25rem` | · |
| `--s-6` | `1.5rem` | · |
| `--s-8` | `2rem` | · |
| `--s-12` | `3rem` | · |
| `--pad` | `clamp(1rem,3vw,2.5rem)` | · |
| `--col` | `min(100%,56rem)` | · |
| `--sans` | `'IBM Plex Sans',system-ui,sans-serif` | · |
| `--mono` | `'IBM Plex Mono',ui-monospace,monospace` | · |
| `--trim` | `0px` | · |
<!-- tokens:end -->

No glows: depth comes from surface steps and hairlines; floating menus and dialogs keep a neutral
black shadow (`--shadow`), dialogs a `--scrim` backdrop. Exception, kept: the pointer halo (`.glow`, `App.tsx`), off under
reduced motion. The status LED (`.is-running .dot`, a steady 6px `--ok` dot) means "live": model running, SearXNG up, a chat
streaming; it never pulses. Loading and approval-waiting dots blink. What doesn't apply isn't rendered: no "0/x", "n/0" or
"null"; in Remote, Agent limits, Tuning guide and the GPU/terminal panels disappear.

**Motion.** `--eo` `cubic-bezier(.22,1,.36,1)` is the one easing.
`--spring` is the Animate UI spring (stiffness 300, damping 25; about 4% overshoot, settles in .5s). One spring serves the switch (knob move and press-stretch), the sliding pill, every collapse and the press release. The dialog scales on `--eo`.

| Token | Value | For |
|---|---|---|
| `--d-press` | .1s | press, label swaps, every close (`--d-close`, same value) |
| `--d-hover` | .15s | hover color/background, tooltip fade |
| `--d-menu` | .15s | menu and popover open |
| `--d-open` | .25s | dialog open (opacity and scale on `--eo`), accordions, tab pill, icon swaps, view transitions, the rail and phone sidebar drawers and the scrim |
| `--d-enter` | .3s | entering content (6px rise) |
| `--d-spring` | .5s | the spring: switch knob, sliding pill, collapse, press release (on `--spring`; `--rel` is the pair) |
| `--d-shine` | 2.2s | the shiny-text sweep |
| `--d-flash` | 1.4s | the highlight on a picked Settings search result |
| `--d-blink` | 1s | the blink of a wait dot and the caret (steps) |
| `--d-spin` | .8s | the spinner |
| `--d-pulse` | 2s | reduced motion: the slow opacity pulse that replaces every live loop |
| `--d-stagger` | 40ms | the step between new rail cards (a card's delay is its index, up to 6, times this) |
| `--d-tip` | .5s | the tooltip's open delay (`interest-delay`; its close delay is `--d-close`) |

What moves: hover = color/background; menu = opacity + scale .97→1 (open `--d-menu`, close `--d-close`); dialog = the same on
`--d-spring`; collapse = grid rows on the spring + chevron turn; tab and Settings page change = the pill slides on the spring (`useSlidingPill`); the Settings page body fades in (no view transition between pages, it would hide the pill); label change = the whole
label cross-fades (`SwapText`); icon change = cross-fade (`IconSwap`); both are opacity only; tooltip = .5s delay, fade + 2px
rise, slides between neighbours; new rail cards rise with a 40ms stagger, once each (`data-seen` is set when the rise ends: `display:none` on a tab restarts an animation, so a mounted-but-hidden panel would replay it on every visit); Settings page change = fade-through view transition;
sidebar collapse = a snapshot view transition; a reordered chat list = a view transition with one name per row (`html.vt-order`); the composer popup is always mounted and fades out (`@starting-style`, `allow-discrete`); the switch knob stretches 16 to 19 while pressed; diff counts (`+n -n`) count up when they change (`useCount`, `DiffNums`). **A chat switch is instant.** Live only: shiny text (`.shine`: a `--t-3`/`--t-hi` band sweeps the thinking label, the running tool row and a sidebar row's "answering"), the step spinners, caret, dot blink (three "working" signals plus the chat-row LED: no header sweep, no tool-group spinner).
Never: hover lifts, glows, loops on things that aren't live, blur or scale in a swap, motion on streamed text.
**Reduced motion** is one rule set at the end of `style.css`: no animations, view transitions or transforms; transitions shrink
to 100ms opacity/color fades; the live loops, shiny text included, become a slow opacity pulse so "busy" stays visible; counts jump; the scroll-edge fade stays (it
isn't motion). Tooltips use Chromium's interest invokers (`tip()` in `ui.tsx`, one `#tip` popover); elsewhere the native `title`.

**Lint.** `npm run lint:css` (in `web/`, plain Node: `scripts/lint-css.mjs`) fails on: a colour literal outside the token blocks; a `font-size` or the size in a `font` shorthand that is not `--fs-*` / `--read`; a padding, margin, gap or inset with a length off `--s-*` (1-3px nudges and `em`/`lh` stay); a `border-radius` that is not `--r-*` (50% circles and a 1px hairline in a concentric `calc` stay); a transition or animation with no `--d-*` (or `--rel`) duration, or with a time literal, and an `interest-delay` with one. The few exceptions sit in the script's `ALLOW` list, each with its reason (the `.glow` halo, a mask's `#000` alpha stop, the HTML preview's white paper, the window-centred Settings offset, the landing's fluid offset, the switch's px geometry, scroll-driven animations that have no time); an entry that matches nothing fails the run. `npm run tokens` rewrites the token table above from the `:root` blocks (dev time only: the app never writes files).

**Layout rules**
- Sidebar | chat | activity rail; the side panels resize (sidebar ≥14rem, rail ≥16rem, ≤20vw each, widths in localStorage).
  Dragging is instant. The handle (`.resizer`, `role=separator` with `aria-valuenow/min/max` in px) has four states: rest = the
  panel's border only; hover = a 2px `--line-ui` line after 100ms; drag = a `--t-3` line and a live width readout (12 mono, px);
  focus-visible = the line turns the ring colour (`--ring`), ← → move 16px, Home (or a double-click) resets to the default width.
  Under `pointer: coarse` the hit area is 44 wide (`--h-row`), laid over the chat's edge, not the sidebar's buttons; the line stays 2px. Edges that scroll fade 24px (`.side-mid`, `.rail`, `.pop`; code blocks 16px sideways).
- A scroller that holds text (the model terminal, a wide answer table) is a labelled `role=region` with `tabindex=0`, so the keyboard can scroll it (axe: `scrollable-region-focusable`).
- **Settings** replaces the chat column at `#settings/<page>`; the rail is hidden there (kept mounted, so the chat's scroll and
  live state survive). The nav starts at the page margin, next to the app sidebar; the page is at most 44rem wide and centered on the window (not the pane),
  starting right beside the nav when the window is too narrow for that. **Back to chat** (a size-s Text button beside the 20/600 title, hairlined below) returns to the open chat (history Back, or home if Settings was opened by a
  reload). Esc does the same unless it belongs to a field, dialog or menu. **Search settings** (`settings/Find.tsx`) is a field (on `--sunken`, 1px `--line2`) above
  the page list; picking a result opens its page, scrolls to the row, focuses its control and flashes it.
- `NARROW` (≤68em): the rail is a right drawer and the sidebar starts collapsed. `PHONE` (≤40em): the sidebar is a left drawer,
  the Settings nav becomes a select, a provider error takes its own row and the model picker takes a row of the composer bar, with Run ending the next. JS and CSS breakpoints are kept in sync by hand.
- A tooltip, menu or dialog opens above its trigger in the top layer (popover/`<dialog>`), so overflow can't clip it.

**Known gaps**
- The base button rule and the layout of `h1`, `input`, `textarea` and `select` sit at zero specificity via `:where()`, so class specificity is what separates variants.
- The Search settings index is a static list (`INDEX` in `Find.tsx`): a new Settings row isn't searchable until added there, and a renamed row logs "Settings search: no row titled …" when picked.
- Sidebar search results: groups stay open with no chevrons; the match is marked (`--fill-3` + `--t-hi`, `--r-xs`) in the title or the snippet; a content hit (`.chat-pick.is-hit`) puts its snippet on a second line under the title, 12 sans `--t-2` (prose, not data), so that row is taller than 32; ArrowDown in the field goes to the first result, Enter opens it, Esc clears; no result says "No chat mentions <query>. Titles and messages were both searched."
- The SearXNG controls in the model menu, the Machine card and Settings each hold their own pending state (the polled status settles all three).


## Data

### SQLite (`etc/agent.db`, stdlib `sqlite3` + `sqlite-vec`)

**Table `turns`**: `id`, `chat`, `ord` (position), `question`, `answer`, `tools` (tool calls + results text for FTS),
`data` (JSON: trace, stats, msgs, `outcome`: `done` or `forced`; the reason a run was forced is `stats.forced`), `web` (turn used a web tool), `rating` (-1/0/1, default 0), `compacted`, `created`.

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

**Table `failed_runs`**: `chat`, `question`, `outcome` (`error` or `stopped`), `detail` (the error text, cut to 300), `seconds`, `created`. A run that fails or is stopped saves no turn, so the `#runs` ledger reads its row here; deleting the chat deletes its rows.

**Table `cache`**: `chat`, `tool`, `key`, `result`, `created` (PK: chat+tool+key). Settings > Search > Sources reads its `fetch_page` rows across chats (url, how many chats, newest read) and never the `result`.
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
- The Run tab's **Memory card** (`Memory.tsx`, R-D25) lists the facts with their token cost (≈ off Local), Move to notes, Remove (asks first: it can't be undone) and Add; the project's AGENT.md cost is read-only. Settings › General only keeps Use memory, Generate memory, Import and Export.
- `config.memory_facts()` / `save_memory()` for short facts. `config.memory_notes()` / `save_memory_note()` / `delete_memory_note()` for notes.

### Other files

- `etc/settings.json`, `etc/permissions.json`: small JSON, hand-editable. `etc/checks.json`: the newest result of each project's AGENT.md check (`{cmd, ok, head, at}`), written after every check run, read by the project page.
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
the reading; a spill also puts one warning line in the rail's Machine card. A failing counter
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
- Commit only when asked. Work in a worktree, then `git merge --ff-only` into main. Push to GitHub only when asked, after checking the history for personal data.
- Adding a tool: a function with `@guard.tool(description, properties, required)` in `backend/tools/<module>.py`, imported
  in `backend/tools/__init__.py`. The dispatcher passes `emit`/`session` if the signature names them.
- Keep this file current when a change alters what it describes.
- **Key rule:** handle doubts with the user, never assume. If something is unclear, ask rather than redo.

UI run (2026-11-28 to 11-30): a redesign of the web UI around one catalog of controls and rows (see the design system above).
- Phases 1-6 are merged on `main` as v1.3.40-v1.3.62: primitives and the Switch, the sidebar, the chat column, the activity rail, Settings (one centered block, rail hidden, Search settings, icon + text actions), and the motion map. Phase 7, the docs pass, is v1.3.63-v1.3.66.
- Closed as v1.4.0 on the maintainer's OK (2026-11-30). An outside UI audit came next; its fixes land as v1.4.N.
- Tested by build, before/after screenshots in both themes, and the browser console. Model and SearXNG start/stop states and the approval card (Allow once / Always allow / Deny) were exercised against fakes only; a real approval click is still untried.
- The working plan and the specimen sheet are kept privately by the maintainer, not in this repo.
- v1.3.52-v1.3.53: Gemini sends Gemma's thinking as content flagged `extra_content.google.thought`, wrapped in `<thought>`…`</thought>`; it now shows as thinking. A stream that ends with no finish_reason is an error beside the mode chip, and the turn isn't saved.

Open items:
- `/api/status` takes ~2 s while the model is stopped (a closed local port costs the whole probe timeout on Windows);
  a lower timeout risks reading a busy model as stopped.
- A dev server whose parent exited survives `taskkill /T`; the agent errors instead of hanging, but the orphan keeps its
  port. A Windows job object would fix it.
- `run_command` in an `out/` run (no project) checkpoints this repo itself (`project_of(out/)` = the repo).
- Importing trafilatura prints a harmless urllib3 "SOCKS support" DependencyWarning at startup.
- Watch whether brave / google cse / duckduckgo recover in SearXNG; test others with `/search?q=...&format=json&engines=<name>`.
