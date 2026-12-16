# Product — Rienda

What the product is, how it works, and how to work on it ("Working on it", at the end).

**Details vs contract (owner, 2026-12-10).** Exact error and refusal texts, marker strings (`[N more chars]`, `[TRUNCATED…]`), internal character caps and timeouts quoted here are **details**: a test checks that the error, cap or timeout exists and behaves, not its wording or number. These stay exact: request and response shapes of every route and event (the UI depends on them), Settings defaults and ranges, `recall` 5 hits and 100 search hits, the referee's numbers (search budget 8, unread-search limit 3, the 3rd identical call refused, forced answer at failure score 6), and the "String contracts" list under "Limits and implicit contracts".

<!-- impeccable:product-schema 1 -->

## Platform

web

## What this is

Rienda: a single-user autonomous coding+research agent, open source (MIT, github.com/AUCB21/Rienda). FastAPI backend
(`backend/main.py`, uvicorn on `127.0.0.1:8000`) serves a React/Vite UI (`web/`, built to `web/dist`). The model runs in
one of three modes, one at a time, with no fallback between them (`settings.json` `mode`, `backend/llm.py`):
- **Local:** a model server this PC starts from a launcher (any `llama/*.sh`, OpenAI-compatible API at `127.0.0.1:9931`): llama-server, or Strata.
- **LAN:** an OpenAI-format server on your network (llama-server, Ollama, vLLM or LM Studio) at `LAN_URL`.
- **Remote:** a cloud provider called directly. Only Gemini works. OpenAI is not implemented yet and fails loud: an OpenAI model fails at run start with "no context-window source for openai yet".

The reference setup (owner, since 2026-12-10) is Qwen4-35B-A3B on Strata (`llama/run_qwen-35b.sh`, state in `strata/` at the repo root, 1 slot), on a 6 GB GTX 1660 Super. The earlier reference, text-only Qwen3.5-4B at up to 64K ctx on llama-server, is the one the benchmark and "Model servers" below measured. One model, one slot, one run per chat.
SearXNG in Docker (`localhost:8888`, one shared `rienda-searxng` container) for web search; Playwright MCP
(`@playwright/mcp@0.0.86`, pinned, spawned per run: the cached `cli.js` run with node when present, else `npx -y`; flags `--headless --isolated --blocked-origins <this app's 127.0.0.1/localhost origins on the app port and 5199> --allow-unrestricted-file-access --output-dir %TEMP%/agent-playwright`) for the browser. Windows only (PowerShell 7 runs commands and the `check:` line, Git Bash still runs `run.sh` and the model launch scripts, `taskkill`).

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
- **No middlemen:** each provider is called directly, with no proxy or gateway, through the `openai` client library. Keys live in
  `%APPDATA%\Rienda\.env` and never reach the shell environment, logs, events or the UI.
- **Free to run locally:** no per-token cost, so long research runs and retries cost only time. Remote costs what the
  provider charges (Gemini's free tier: nothing, within its limits).

## Operating Context

Daily driver in the Edge `--app` window. Use split: ~70% agentic coding in a project folder (any folder added as a project), ~25% deep web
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
imports stay flat (`import config as C`, `from tools import ...`). `config.HOME` is the repo root, so `etc/` and `web/`
stay there (`out/` is gone since v1.6.27; chat files live in `%TEMP%\Rienda\<chat id>`, `config.TMP`).

| File |
|---|---|
| `main.py` | FastAPI routes, SSE streaming, run orchestration (`work()`), startup, `undo` CLI |
| `runs.py` | The live runs: one handle per chat (replay buffer, subscribers, steering, task), the one busy rule, `stop`, each chat's last browser shot |
| `config.py` | Paths (`C.NAME`), knobs, settings keyed by mode, `.env` keys (`ENV`, never `os.environ`), permissions, web taint, memory facts/notes |
| `llm.py` | The model call: `PROVIDERS`, `active()` (provider, model, context, resolved once per run), `window()` (a Remote model's context window read from its provider, cached per process), `verbatim()` (the provider's error message, Gemini's list-shaped body unwrapped), `client()`, `stream()` (normalized deltas), `complete()`, token counts (Local exact: llama-server by `/apply-template` + `/tokenize`, Strata by `/v1/messages/count_tokens` through `anthropic()`; others estimated and calibrated from usage), `get_models()` |
| `loop.py` | `run()`, system prompt, context budget (`budget` events), compaction, prompt-cache slots (llama-server only, skipped on Strata), the hot follow-up continuation (`HOT`), the `delegate` tool (subagents) |
| `dispatch.py` | The agent's tools at run time: `Browser` (the Playwright MCP session, its schemas `MCP_TOOLS`, `cached_schemas()`, a call's result and screenshot) and `Dispatcher` (approval, the loop guard, local tools, an `Outcome` per call) |
| `referee.py` | The forced answers and the source ledger: `Referee.force` (cap, failure score, Answer now), `read_urls()` |
| `history.py` | SQLite chat store, FTS5 search, vector search, hybrid recall, cache, rating, chat meta, the runs ledger |
| `lifetime.py`, `waiter.py` | Process lifetime (see "Process lifetime"): `bind()` puts the agent in a kill-on-close Job Object and starts the SearXNG waiter first |
| `trace_cli.py`, `trace_import.py` | Traces of outside agents in `agent.db`, for comparison (never training): `trace_cli` lets an outside agent drive Rienda's tools (`tools`, `begin` with a required `--model`, `call` with `--reply` to answer an `ask_question`, `finish`, `export`, `rate`); `trace_import` imports Claude Code transcripts or another Rienda's `agent.db`, one import at a time (a lock; gives up after 6 tries of ~10 s) |
| `services.py` | SearXNG start/stop, llama-server start/stop (with the Start guard), embedding server, GPU sampler (`GPU`, see "GPU and spill") |
| `tools/__init__.py` | Imports all tool modules; exports `TOOLS` dict |
| `tools/guard.py` | `@guard.tool(desc, props, required)` decorator, approval flow, `TOOLS` registry |
| `tools/ask.py` | `ask_question(question, options?)`: pauses the run via `guard.PENDING` for a preset choice or free-text reply |
| `tools/recall.py` | `recall(query)`: hybrid search of past chats, web-taint propagation |
| `tools/read.py` | `list_dir`, `read_file` (char offset or line range), `outline` (tree-sitter symbols) |
| `tools/write.py` | `remember`, `write_file` (`append`), `edit_file`, `delete_file`, write sandbox, `add_comment` (the file pane's inline comment) |
| `loop.py` `delegate` | Subagents, see "Subagents" below |
| `tools/search.py` | `search` (regex), `find_files` (glob); `walk_files(root, skip)` is shared with `/api/files` |
| `tools/shell.py` | `run_command`, `command_output`, `stop_command`, background dev servers, AGENT.md `check:` |
| `tools/web.py` | `web_search` (SearXNG, cached per chat), `fetch_page` (HTTP + trafilatura + BM25 passages, cached per chat), `read_page` (Playwright MCP) |
| `lifetime.py` also | `spawn()`: every command runs in its own Job Object, `kill(job)` ends the whole tree |
| `tools/checkpoint.py` | Git snapshots before the first write or command of a project in a run (a failed one refuses it), undo; `ignored()` (what git ignores there), `changes()` (+N −M and the patch of files against a checkpoint, the newest by default, via a temp index) for the Files tab and `chat_base()` (the oldest checkpoint a chat made) for `/api/diff`; `listing()` (the project page: each checkpoint's JSON trailer `agent checkpoint {"chat", "title"}` in its commit subject, and what changed after it) |
| `test_agent.py` | Single-file test suite; must print `ok` |

Shared paths/knobs: `import config as C`, tests repoint them (`config.OUT = ...`). Patch a name on the module that owns it.

## How a run works

1. `POST /api/run` (`main.api_run`, body `{task, think, chat, project?}`): 409 `{active: true}` if the chat already runs; an empty task becomes an `error` event "empty task". Creates the run (`runs.start`), starts `work()` as a task,
   streams events to the caller over SSE. Other tabs/reloads join with `POST /api/attach` (replays the run's events).
2. `loop.run()`: resolves the model once (`llm.active()`: Local reads `/props`; LAN takes the model and its context
   window from settings; Remote takes the model from settings and its window from the provider, `llm.window()`), opens Playwright MCP (`dispatch.Browser`: on the first browser call once the tool schemas are cached, at start otherwise), restores the chat's prompt-cache slot (llama-server only: slots are saved and restored only where the server supports them, Strata has none), builds the
   system prompt (memory facts, project, tools), emits `meta` (`steps` is null when there's no tool-call cap).
   Outside Local a provider error ends the run with the provider's own message: no retry, no fallback. The `error` event also carries a `kind` from the HTTP status (`llm.kind`: 429 `quota`; 503/529 `overloaded`; 401/403 `key`; 404 `model`; a connection or timeout error `network`; anything else `""`), and the page adds one muted line under the message (`Cause.tsx`: what to do; `key` links to Settings > Providers). The message is never changed.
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
   event (in the trace, "unverified source"). The ledger comes from the chat's messages (`referee.read_urls`), no table.
   Then save the slot, return. `main` saves the turn (`history._insert`, then embeds it in a thread), emits `done`
   (or `error` / `stopped`).

Event types: `meta`, `step`, `progress`, `reasoning`, `content`, `tool`, `result`, `stats`, `signals`, `confirm`, `approval`,
`inject`, `diff`, `draft`, `budget` (context use per model call), `nar` (checkpoint note), `warn` (unverified sources), `done`, `error`, `stopped`. `progress`, `stats`, `signals` and `draft` are coalesced in the replay buffer (only the latest is replayed).
`done` is `{type, turn (the turn id, for /api/rate), answer, trace, chat, stats}`; `error` is `{type, error, kind}`. An `ask_question` emits `confirm` `{id, question: true, text, options}` (options `{label: label}`, empty when it offers none) and, once answered, `approval` `{id, question: true, text, choice, label, at}` with the reply as `choice`. A trace keeps each tool result cut to 4000 chars (`loop.TRACE_CHARS`, detail) with a `[N more chars]` marker. `meta.steps` is null when `tokens_per_call` is 0.
The list is a checked contract: `config.EVENTS` (`runs.emit` asserts each type) and `web/src/api.ts` `Ev` (App's `handle`
is an exhaustive `switch`; an unknown type throws, a `result`/`draft` for a missing step throws naming it).

### Context management (adapts to the server's n_ctx)

- Exact counts, no estimates: before each model call the prompt (messages + tool schemas) is rendered with
  llama-server's `/apply-template` and counted with `/tokenize` (`llm.prompt_tokens`, ~80 ms at 52K tokens; matches the
  server's own `prompt_tokens`). A Strata server (`/props` `build_info` starts with "Strata") has neither: it is counted
  through `POST /v1/messages/count_tokens` (v1.6.28; the same count for a text on its own). Limit: `n_ctx − answer_tokens` (setting, default 6144, left for the reply).
- Over the limit: the oldest tool results are elided first (never the newest), each counted exactly, until the prompt is
  at most 3/4 of the limit (one trim rewrites the prompt's middle, so the server re-reads it; trimming only to the limit
  re-read the whole prompt on every step near the cap: ~24 min a step at 126K on Strata, 2026-12-16). Still over the limit: the
  older middle of the turn is summarized by the model (the last 6 messages stay). Still over: the run fails loudly.
  Manual: `/api/compact` (reports before/after tokens, exact in Local).
- Follow-up turns: a chat's own run continues from the exact message list of its previous run (reasoning and uncut tool results included, `loop.HOT`) when the saved turn count, the project and the model are unchanged and that run's last prompt (`budget.n`) was at most 3/4 of `n_ctx − answer_tokens`; otherwise the replay of the saved turns (`first_msgs`, stripping `reasoning_content` outside Local). Kept in memory for the newest `slots_keep` chats only (a restart starts cold). A forced answer (tool-call cap, failure score, Answer now) only ends that run: the next turn continues like after any other answer (owner, 2026-12-10). Deleting or clearing a chat drops it. Saved history keeps full tool calls, tool results, and reasoning verbatim. Subagents never use it.
- Each model call emits `budget` `{n, limit, n_ctx, exact, parts}` (`parts`: n split by each part's share of characters).
  The last one is saved in the turn's stats. The Run tab draws it as the context bar: amber at ≥70% of the limit,
  red at ≥90%, because auto-compact (and often a failing run) is near. The Context card always shows: before a run it
  uses `GET /api/budget` (the live budget wins, then the fetched one, then the last saved turn's), refetched when the chat,
  project, Think, mode, model, saved turns or a Memory fact change, and its footer reads "Next run starts at ≈n / limit
  tokens · auto-compacts at 100%". With an unknown window (`limit` null: Remote before its window is cached) there is no
  meter and no percentage, only "Next run starts at ≈n tokens".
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
- Saved turns keep tool calls, tool results, and reasoning verbatim (no end-of-turn truncation). One live tool result is capped at 24,000 chars (`result_chars`, `[TRUNCATED: showing 24000 of N chars]`).
- Refusal texts (details, the rules are not): a 3rd identical call "ERROR: you already made this exact call N times with no file changed in between…"; the 4th search over the budget "ERROR: search budget used up (8): answer from what you have read"; the unread-search guard "ERROR: you searched 3 times without reading a page…". Only successful `web_search`es count against the budget; any read page (`fetch_page`, or `browser_*` text with "### Page text") resets the unread count. `command_output` is exempt from the repeat guard (polling).
- A tool call whose arguments are not valid JSON, or cut off at the `answer_tokens` limit, runs nothing and returns an `ERROR` naming the cause. A `write_file` cut off at the limit keeps its whole lines (written, then the model is told to continue with `append=true`).

## Tools and permissions

| Tool | Approval |
|---|---|
| `remember` | none (hidden when memory generation is off, and from subagents) |
| `delegate` | none; offered only when the `subagents` setting is above 0 and never to a subagent (see "Subagents") |
| `ask_question` | pauses for the user's reply (preset quick-reply options or free text) via `/api/confirm`; never offered to subagents |
| `list_dir`, `read_file` | none; `read_file` of a secret-looking name asks once/deny (`list_dir` does not ask) |
| `search`, `find_files`, `outline`, `web_search`, `fetch_page`, `read_page`, `recall` | none (`fetch_page`: http(s) only) |
| `write_file`, `edit_file`, `delete_file` | once/always/deny unless the project is in `permissions.json`; checkpoint first (a failed checkpoint refuses the call; a new folder has nothing to snapshot); a write that changes nothing is an error. No approval and no checkpoint for the chat's temp folder or `<project>/.rienda/out` |
| `run_command`, `command_output`, `stop_command` | once/always/everywhere/trust/deny unless an allowed prefix matches; commands run in PowerShell 7 with Git's `usr/bin` tools off its PATH, no `WindowsApps` aliases on it (packaged apps start outside the job) and Rienda's own interpreter first for `python`/`pip` (no shell option; the `check:` line too); `run_command` also checkpoints the project before its first run in a run (not in a no-project chat) |
| Playwright `browser_*` | none, except the tools listed in Settings > Permissions > Tools that always ask (default `browser_run_code_unsafe` and `browser_file_upload`: once/deny, every time). Only six are offered to the model unless Settings > Agent limits > All browser tools is on (`BROWSER_TOOLS`: navigate, snapshot, click, type, evaluate, console_messages); the other tools cost about 800 schema tokens per cache miss |

- `etc/permissions.json`: project path (posix, absolute) → `{allow: [command prefixes], trust?, meta?}`. The `"*"` key holds
  machine-wide prefixes (never trust). `POST /api/settings` refuses: a key that is not `"*"` or a normalized absolute path, a path inside a chat's temp folder, a path inside a registered project other than the project itself, an entry with keys other than `allow`/`trust`/`meta`, a non-boolean `trust`, a non-string or blank prefix, `trust` on `"*"`. A grant for a folder that is not (or no longer) a registered project is allowed on purpose (v1.6.44), so Revoke keeps working after a project is removed from the list.
- Command approval: a prefix is the first two words (`npm test`); a command whose second word starts with `-` has none, so it offers neither always nor everywhere. Chaining means any of `; & | < > ( `` ` ``, newline, `$(`. Options offered: once and deny always; always (this project) only with a prefix in a project; everywhere only with a prefix; trust only when the project is not trusted yet and the chat has a project. A no-project chat offers once, everywhere (with a prefix) and deny.
- Chained or redirected commands always ask, except in a trusted project while the chat has read no web content.
- **Web taint**: a chat that used a web tool (or recalled a web turn, or ran `curl`/`wget`/`iwr`/`irm`/`Invoke-WebRequest`/`Invoke-RestMethod`/`Net.WebClient`/`DownloadString`/`DownloadFile` through `run_command`) is tainted; trust no longer skips command prompts.
- Write sandbox (`write.py`): inside a registered project, the chat's temp folder (`%TEMP%\Rienda\<chat id>`) or `<project>/.rienda/out`. The agent may edit this repo's `web/` but never, when Rienda's own repo is the project: `backend/`, `.venv`, `checkpoints/`, `llama/`, `run.sh`, `etc/permissions.json`, `etc/projects.json`, settings, DB or memory. In every project it may not change `<project>/.rienda/` except its `out/`, or a name with `:` or a trailing dot or space.
- Browser: `browser_navigate` to `file://` is refused unless the file is non-secret and inside a project or the chat's folder. The agent's browser blocks the app's own origins (`127.0.0.1` and `localhost` on the app port and 5199).

Tool arguments: before a local tool runs, the model's arguments are validated against that tool's JSON schema (`dispatch.Dispatcher.local`, `jsonschema`): required keys present, no unknown keys, JSON types right. A mismatch returns `ERROR: <message>` to the model and the tool does not run. Inside a tool, only `AssertionError`, `OSError` and `ValueError` become an `ERROR: <message>` result; any other exception (a `TypeError` included) is not turned into a result and fails the run loudly.

`edit_file` counts overlapping matches: `old` = "aa" in "aaa" occurs 2 times and is refused ("old occurs 2 times in <path>, it must occur exactly once…").

### Subagents (`delegate`, v1.6.30)

`delegate(task, files?)` runs a background helper with a fresh context and returns at once ("started subagent N…"); its report arrives later as the user message `[subagent N report]` (cut to 8000 chars, detail) or `[subagent N failed: <error>]`. Setting `subagents` = how many may run at once (0-3, default 0 in every mode); beyond it the call fails "N subagents are already running: wait for a report". A subagent has no browser, no `read_page`, no `remember`, no `delegate`, no `ask_question`. Without `files` it is research-only: no write tools and no `run_command`/`command_output`/`stop_command`. With `files` (files to change) the write tools (`write_file`, `edit_file`, `delete_file`) are limited to exactly those paths ("you may only change these files: …"); `run_command` stays available with its normal approvals (owner ruling), so `files` does not limit what a command writes. Only `confirm` and `approval` events of a subagent reach the page. When the parent has no tool calls left to make and subagents run, it emits a `tool` "waiting for N subagents", waits for them and reads their reports before answering. Subagents end with the run (answer, error or Stop).

## API endpoints

| Method | Path | What |
|---|---|---|
| GET | `/api/status` | Health, mode, models, chats list (each with `web`: some turn used a web tool, so trust is paused there; the header shows a "Web content in this chat" pill whose popover says so and opens Settings > Permissions), active runs, servers (model and SearXNG probed concurrently: ~2 s when both are down), the latest GPU reading; each call keeps the GPU sampler awake. Other keys: `models` (launcher paths), `running` (Local: the launcher running, else null), `health` (`stopped`, `loading`, `ready`, `error N`, `not set up`), `mode`, `n_ctx` (Local with a model up, else null), `model` and `provider` (outside Local), `searxng` (`up`/`down`), `chat` (the selected chat id), `shots` (`{chat: {v, url}}` of chats that browsed), `roots {out}` (the chat folders' root), `servers` (`[{id, command, cwd, running}]`), `projects` (`[{path, writable, trusted}]`, the registered folders that exist). Health per mode: Local probes llama-server, LAN `GET {LAN_URL}/models`, Remote never touches the network (`ready` when the key is set, else `not set up`) |
| GET | `/api/models` | `{mode, model (the selected id or null), models}`. The active mode's models: Local the launch scripts (`{id}`), LAN the server's ids with their context from settings (null until set), Remote the saved list with `key_missing` and `context` (the window a Test or run has read, else null; no network call) |
| GET | `/api/files?project=` | The chat's workspace (its project folder, or the chat's temp folder): newest 300 of the first 5000 files, gitignored and secret-looking ones left out; a project's `<project>/.rienda/out` files (up to 1000 more) are listed as `.rienda/out/<name>` and carry no diff. Each item `{name, path, url}`. In a project the top 10 carry `adds`/`dels`/`diff` against the newest checkpoint. A `project` that is not registered is refused |
| POST | `/api/comment` | The file pane's "+" on a line: `{project, path, line, expect, comment, chat}` appends `comment` to that line in the file's own comment syntax (`COMMENTS` in tools/write.py: `//`, `#`, `--`, `/* */`, `<!-- -->`, `%`, `REM`), no model involved. Refused: a chat that is running, a project not writable yet (this never grants access), the agent's own code, a secret-looking file, a type with no comment syntax, a multi-line comment or one holding the closing token, and a line whose text is no longer `expect` (the view was stale). A project is snapshotted first, under the chat, so Undo restores the file; a chat's temp folder is free. CRLF lines keep their ending |
| GET | `/api/tree?project=&dir=` | One folder of the workspace (the project, or the chat's temp folder; `.rienda/out` is listed first in a project's root and is the one part of `.rienda` that can be opened), folders first: `[{name (relative to the workspace), dir, url}]`, at most 500, then one `{more: N}` entry when it cut the folder. Pruned, gitignored and secret-looking entries are left out as in `/api/files`; a folder outside the workspace or one the tree hides (`node_modules`, an ignored folder) is refused. `url` is spelled as in `/api/files` (the `/local/{path}` form), because an open tab is matched by it |
| GET | `/api/diff?project=&chat=&path=` | One file of a project against the chat's first checkpoint (the project as it was before the chat's first change; `chat_base()` in checkpoint.py reads the JSON trailer): `{adds, dels, patch}`, or `{}` when the chat made no checkpoint (or its oldest was pruned) or did not change the file. `path` is the file's full path; a file outside the project, a secret-looking one and a gitignored one are refused |
| GET | `/api/search?q=` | FTS5 keyword search over past turns (every term quoted and ANDed, ranked by bm25, at most 20 hits) |
| GET | `/api/sources` | Settings > Search > Sources: `{days, pages}`, the `fetch_page` rows of the cache across chats within `cache_days` (search results are not pages), one per URL: `{url, chats: how many chats read it, last: newest read}`, newest first, at most 500. Never the cached text |
| GET | `/api/runs` | The Settings > Runs ledger, newest 300 first: each saved turn with its `outcome` (`done`, `forced` with the reason in `detail`, or null for a turn saved before outcomes were stored), its place `turn` in the chat (the `/t/<n>` anchor; null once compacted), model, seconds, prompt tokens (`est`: an estimate), tool calls; and the runs that ended in `error` or `stopped` (no turn, so no `turn`; an error row has its `kind`). A title cut at 80 characters ends in `…` |
| GET | `/api/shot?chat=` | The chat's latest agent-browser screenshot (image body, its mime type); 400 "no screenshot yet" if it has none. `chat` is required |
| GET | `/api/log?from=` | The model server's log (`etc/llama.log`) from byte offset `from`, for the Machine tab's terminal: `{text, next, reset}`. `reset` is true when the log restarted (offset past the end, or a missing file) |
| GET | `/api/settings` | `{memory, permissions, agent (the active mode's merged settings), defaults, keys (each `.env` key as set or not, never its value), lan_url, paths {"Chats, settings and logs", "Files of chats without a project", "Prompt cache"}}` |
| GET | `/local/{path}` | Serve a non-secret file inside a registered project (sandboxed). `path` is the drive letter without the colon: `C/Users/x/f.txt` |
| GET | `/out/{path}` | Serve files under `%TEMP%\Rienda` (the no-project chats' folders: `/out/<chat id>/<file>`) |
| POST | `/api/run` | Start a run (SSE stream); body `{task, think, chat, project?}` |
| POST | `/api/attach` | Attach to an active run's stream; with no active run, an empty event stream |
| POST | `/api/steer` | `{chat, message?, answer_now?}`: inject a message or answer-now into a running chat; with no run for the chat, 200 `{ok: false, error: "no active run for this chat"}` |
| POST | `/api/compact` | Summarize older turns, keeping the last 2 (uses the model); needs at least 4 saved turns. 200 `{ok: true, pairs, before, after}` (tokens), or 200 `{ok: false, error}` for: "a run is active; stop it first", "not enough history to compact", the provider's message, "can't reach the model server…" |
| POST | `/api/clear` | `{chat}`: delete all turns + cache + slot file + the chat's temp folder for a chat, reset to new; 400 while the chat runs. Returns `{ok, chat}` (the selected chat) |
| GET | `/api/checkpoints?project=` | The project page: `{checkpoints, check}`. `checkpoints`, newest first (at most 20): `ref`, `at` (local time), `chat` and `title` (from the checkpoint's JSON trailer; one made before it has none), `files` (the first 3), `n`, `adds`, `dels` (what changed after it, until the next one, the newest until now: what Restore to it would revert). `check`: `{cmd, last}`, the project's AGENT.md `check:` command and its newest result (`ok`, `head`, `at`; null once the command changed). Creates no snapshot repo |
| POST | `/api/undo` | Restore a project to a checkpoint (`{project, ref, chat?}`; `ref` must be a `refs/agent/` one). With `chat` it is refused while that chat runs (the Undo button); without it, while any run is active (Restore on the project page). Returns `{ok, text}`; files created since are removed, ignored files stay |
| GET | `/api/budget` | What the next run would start with (`?chat=&project=&think=`): the run's budget event shape `{n, limit, n_ctx, exact, parts}` (Task, Tool results and Agent are 0). Never a provider call: Local with a running model counts exactly (its tokenizer) and reads n_ctx from `/props`; LAN uses the model's configured context; Remote uses only a window `llm.window()` already cached; otherwise `limit` and `n_ctx` are null and the count is estimated. The start of a run is shared code (`loop.first_msgs`, `loop.tool_list`; the MCP tool list is cached in `dispatch.MCP_TOOLS`, filled by every run and, if none has, once by a short stdio session here, `dispatch.cached_schemas`) |
| POST | `/api/rate` | `{turn, rating}`: rate a turn (-1/0/1); returns `{ok}` |
| POST | `/api/chat` | `{id}`: select a chat (`null` creates a new one, saved at its first answer; an unknown id is a 400 "unknown chat"). Returns `{chat, pairs}` |
| POST | `/api/chat/delete` | `{id}`: delete a chat (its turns, cache, slot file, temp folder, last shot); a running chat is stopped first; unknown id 400. Returns `{ok}` |
| POST | `/api/chat/meta` | `{id, pinned?, title?, unread?, archived?, project?}`: set a chat's sidebar flags; only the fields sent change; `project` is refused (400 "chat is running; stop it first") while the chat runs |
| POST | `/api/chat/fork` | `{id}`: copy a chat's turns into a new chat (keeps its project; allowed during a run). Returns `{chat}` |
| POST | `/api/start` | `{script}`: start a model launcher (`script` must be one of `/api/status` `models`; 400 if a server is running or still starting, within `START_TIMEOUT` 180 s). Returns `{ok}` |
| POST | `/api/stop` | Stop the running model (all llama-server and strata.exe processes and the started script's tree). Returns `{output}` |
| POST | `/api/searxng/start` | Start Docker Desktop if it's closed (waits up to 180 s), then the SearXNG container. Returns `{output}`; a failing docker command is a 400 with its output |
| POST | `/api/searxng/stop` | Stop SearXNG container. Returns `{output}` |
| POST | `/api/cancel` | `{chat}`: cancel one chat's run; returns `{cancelled: true}`, or `{cancelled: false}` when the run already finished |
| GET | `/api/memory` | The Memory card: `?project=` → `{use, exact, facts: [{text, tokens}], notes: [titles], agent}`: the facts with their token cost per prompt (exact on Local while its server is up, else estimated: `exact` false), the note titles, and the project's AGENT.md cost (`agent`, null with none). A `project` that is not registered is refused |
| POST | `/api/memory/add` | `{text}`: as the agent's `remember` (a long or multi-line text becomes a note). Returns `{text}` |
| POST | `/api/memory/remove` | `{text}`: removes that fact (by text, so a change made meanwhile is not misapplied); 400 "no such fact" |
| POST | `/api/memory/note` | `{text}`: Move to notes; returns `{title}`. The note is saved first, then the fact removed: if the save fails the fact stays; a title that belongs to another note gets a ` (2)` suffix (` (3)`, ...) |
| POST | `/api/settings` | Save memory / permissions / agent config, each part optional (unknown keys, wrong types and out-of-range numbers are refused: ranges under "Settings"). Returns `{ok}` |
| POST | `/api/test` | `{what}` (`model` or `search`): Settings' Test buttons: `model` (a 16-token reply: model, context, tok/s and, in LAN and Remote, latency, or the provider's message; Local needs a ready server, 400 "Model server isn't running: start a model first"; refused while any run is active) or `search` (results, ms, failing engines). Returns `{text}` |
| POST | `/api/keys` | Set, replace or remove one `.env` key (`{name, value}`; `""` removes it). Names: `GEMINI_API_KEY`, `OPENAI_API_KEY`, `LAN_URL`, `LAN_API_KEY`; the value is one line. Returns only `{name: set or not}` |
| POST | `/api/models/fetch` | "Fetch from provider": the ids one provider lists (`{provider}`, one of gemini, openai). Returns `{provider, ids}`. Never writes settings |
| POST | `/api/project/add` | "Add project": opens Windows' folder dialog (a process of its own, brought to the front; 400 "a folder dialog is already open" while one is open) and registers the chosen folder. Returns `{path}` (null when cancelled). The folder is not writable until its first "Always". Refused: not a folder on a drive, a drive root or the home folder, overlapping the chat folders, nested in or containing another project. Adding a registered folder again is a no-op |
| POST | `/api/project/remove` | `{path}`: remove a folder from the projects list (400 if it is not one). The folder, its chats and its permissions stay |
| POST | `/api/server/stop` | `{id}`: stop a background dev server and everything it started (its Job Object). Returns `{output}` |
| POST | `/api/upload` | `{name, content, project?}`: save a text file attachment as `<workspace>/attachments/<basename>` (a project: `<project>/.rienda/out/attachments/`). Returns `{path}` |
| POST | `/api/confirm` | `{id, choice}`: answer a tool approval prompt (choice must be one of its options) or an `ask_question` (any non-empty reply, preset or free text); 400 when it is no longer pending, the choice is not offered, or the reply is blank |
| POST | `/api/quit` | Graceful shutdown (SIGINT; ending the process ends everything it started, see "Process lifetime") |
| POST | `/api/open` | `{url, reveal?}`: open a servable file (`/out/…` or `/local/…`) with its default app, a folder under `%TEMP%\Rienda` or in a registered project in Explorer (scripts and executables, the `RUNS_ON_OPEN` extensions, are only revealed in Explorer; `reveal: true` does that for any file), or an http(s) link in the default browser. Returns `{ok}`; 400 "not a file link" / "not a servable file or folder" |

A route's `assert` becomes `400 {"error": msg}` (`main.refused`); `api.ts` `post()` rejects with that message. Three routes answer a refusal with 200 instead, on purpose (owner, 2026-12-10): `/api/steer` and `/api/compact` `{ok: false, error}`, `/api/cancel` `{cancelled: false}`. Only `127.0.0.1` and `localhost` Host headers are accepted (others are refused by the TrustedHost middleware), a non-GET request with an `Origin` other than `http://127.0.0.1` or `http://localhost` on the app port or 5199 is refused with 403 `{error: "cross-origin <method> refused from <origin>"}` (requests with no Origin, like curl, pass), and files served from `/out` and `/local` carry a sandbox Content-Security-Policy (`sandbox allow-scripts allow-forms allow-popups allow-modals allow-downloads`), so an agent-made page can't call `/api`.

## Settings

`etc/settings.json`: shared keys at the top level (`mode`, `instructions`, `use_memory`, `generate_memory`, `system_prompt`, `cmd_timeout`, `search_results`, `cache_days`, `slots_keep`, `confirm_tools`) and the mode's own keys (`model`, `models`, the sampling pair set, `answer_tokens`, the limits below) under `local`, `lan` or `remote`. At startup a flat file from before V3 is moved under `local`, the old file is kept as `settings.json.bak`, and a saved Remote model's `context` is dropped. Missing keys take the defaults. `POST /api/settings` refuses an unknown key ("unknown setting: k"), a wrong type ("k must be a <type>"), an empty `system_prompt`, a non-string or empty `confirm_tools` item, and a number out of range ("must be between lo and hi" / "must be at least lo"). A bool is not a number. Models: LAN entries `{id, context}` (context a whole number ≥ 1), Remote entries `{id, provider}` (provider gemini or openai); ids unique and non-empty.

| Setting | Default Local / LAN | Default Remote | Range (inclusive) |
|---|---|---|---|
| `mode` | `local` | | `local`, `lan`, `remote` |
| `cmd_timeout` (s) | 120 | 120 | 1 to 3600 |
| `answer_tokens` | 6144 | 6144 | 256 to 32768 |
| `search_results` | 10 | 10 | 1 to 20 |
| `cache_days` | 14 | 14 | 0 to 365 |
| `slots_keep` | 5 | 5 | 1 to 50 |
| `use_memory`, `generate_memory` | true | true | bool |
| `tokens_per_call` | 512 | 0 | at least 0 |
| `fail_limit` | 6 | 0 | at least 0 |
| `search_budget` | 8 | 0 | at least 0 |
| `search_unread` | 3 | 0 | at least 0 |
| `result_chars` | 24000 | 0 | at least 0 |
| `page_chars` | 8000 | 0 | at least 0 |
| `all_browser_tools` | false | true | bool |
| `verified_ending` | true | false | bool |
| `subagents` | 0 | 0 | 0 to 3 |
| `temperature`, `temperature_think` | LAN 0.4, 0.5; Local null | null | 0 to 2, or null |
| `top_p`, `top_p_think` | LAN 0.8, 0.95; Local null | null | 0.01 to 1, or null |
| `confirm_tools` | `browser_run_code_unsafe`, `browser_file_upload` | same | list of tool names |
| `model`, `models` | Local: unused. LAN: none | `gemini-3.8-flash`; list `gemini-3.8-flash`, `gemini-3.6-flash`, `gemini-4-hydrogen` | |

0 is "off" for every limit. A null sampling value is not sent (the provider's default); Local never sends sampling, whatever is saved (v1.6.34). A missing `LAN_URL` fails a LAN run "LAN_URL is not set"; a LAN model without a context fails "no context window for '<id>': set it in Settings › Model".

## UI (`web/src`, React 19 + Vite, no UI library, no animation library: motion is CSS, view transitions and a few rAF/WAAPI lines)

| File | What it does |
|---|---|
| `Project.tsx` | `#project/<name>`, from the palette (typed): `Page` with Settings-style sections. Project (folder with Open folder and New chat here, access), Checkpoints (the last 20: time, the files they changed after and +N −M, the chat that made it, Restore as an arm button `Restore files?`, off while a run is active), Grants (write access, trust, each command prefix, with when and by which chat; Revoke asks first. Revoking write access removes the whole entry, which the button's question says; the permission map is read again right before it is saved), Check (the `check:` command and its last result as a `.pill`). A load or action that fails shows its message in the page, never a blank app |
| `Page.tsx`, `Runs.tsx` | `Page`: the frame of a full page that replaces the chat column (`#project/<name>`; Settings has its own header): the header with Back to chat and the title, Esc and focus as on Settings. `Runs`: the body of Settings > Runs (`#settings/runs`, last in the nav in every mode; the palette's Runs action and Find open it), with no frame of its own: Tabs All / Forced / Errors over one Settings-style section of `Row`s, each a run (chat title linking to `#chat/<id>/t/<n>`, then time · model · duration · prompt tokens (≈ if estimated) · tool calls, the forced reason or the error under it: an error is capped at two lines with Show more / Show less, followed by its cause line; consecutive errors of the same task with the same text are one row, the newest, with "N times, last <time>" in place of the date) with a `.pill` outcome (✓ Done, ⚠ Forced, × Error, ■ Stopped; "—" for a turn saved before outcomes were stored). There is no export: the harness writes no output files |
| `route.ts` | The hash routes and their history rules: `openPage`, `closePage`, `go`, the "Discard changes?" guard (`setUnsaved`) and `restoreFocus` (leaving a page for a chat puts focus in the composer unless it is on a live sidebar row; Back to chat and Esc return it to the opener) |
| `Memory.tsx` | The Run tab's Memory card: the user's facts with their token cost, Move to notes, Remove, Add, and the project's AGENT.md cost (`/api/memory*`) |
| `Palette.tsx` | The command palette (Ctrl+K, a `Dialog` of `.ri` rows over the Settings `INDEX`): actions the state allows (New chat, Start or Stop the model through `useLaunch`, Start or Stop the search engine, Open Settings; Runs is a Settings row), chats, Settings rows, a project's page (typed only) and the chat's files. A leading `>`, `@` or `#` narrows it to actions, files or settings; matched letters are bold; arrows, Enter and Esc work, and focus returns to what had it. A chosen row runs once the dialog has closed. A Settings result opens `#settings/<page>/<row title>` (`settingsTo` in `route.ts`); Settings scrolls to and flashes that row |
| `App.tsx` | State hub: status poll, the run client lives in `runSession.ts`, queue/steer, shortcuts (Ctrl+K the palette, `/` outside a field the sidebar search, Ctrl+L the composer, Esc in the composer stops the run), resizers, drawers; the hash routes (`route.ts`: `#chat/<id>[/t/<n>]` is the open chat, a switch pushes an entry and Back/Forward reopen chats; `#settings/…`, `#runs` and `#project/<name>` take the chat column (from a page another page replaces its history entry, so Back still returns to the chat), `Chat` stays mounted and hidden, so scroll and live state survive; a `/t/<n>` anchor scrolls to turn n and flashes it); the mode's model list (`/api/models`, outside Local) |
| `Chat.tsx` | Thread (trace, step folding, approval card: a decision folds the card into a one-line outcome, "Allowed once" or "Denied" with the command struck through; under reduced motion it swaps at once), composer (attach text files with the paperclip or by dropping them; the main button is an icon-only ↵ and never starts a model: with no model ready it is greyed (`aria-disabled`, so its tip still shows: "Start a model to send the prompt"); "Set up a model" in the bar opens Settings > Model elsewhere), the model picker in the composer bar, right of Think and Answer now and before Run (a menu in every mode: LAN and Remote pick a model; Local lists the launchers with Start/Stop; no mode header and no search-engine row (the trigger shows the mode; SearXNG is in the Machine card and Settings > Search); every mode ends with a Model settings link), no metrics, busy, spill or last-status line in the composer (/compact's progress and a refused command or compact result are one muted narration line at the end of the thread, a failed or stopped run is its own error line in the trace, and the spill warning is the Machine card's), the header ⋯ menu (Rename, Fork, Clear chat: the sidebar row menu's actions on the open chat; Clear is a press-twice danger row, shown only when the chat has turns and isn't running; `/clear` still works), scroll-stick, `@file` / `/command` (`/compact`, `/clear`) popup, working-folder chip (the folder name; the full path is its tooltip and aria-label; its menu lists No project, each project, tagged trusted or writable, Add project and Open in Explorer), spill warning in the Machine card (Local) |
| `Sidebar.tsx` | The chat area is only projects and their chats: one flat list of the projects that have chats (derived from the chats), each a small muted header (the name, then its chevron; the full path is its tooltip) with its chats flush under it. Order: by each project's newest chat, then "No project" (only when it has chats); a project without chats is not listed, but the composer's project chip and Ctrl K reach it; pinned chats lead a group. A header's + (New chat in that project; on "No project" a chat without one) and a trash button show on hover or keyboard focus, always on touch (the trash only on a group with a saved chat, never while searching: "Delete all chats in <name>" opens a small dialog "Delete N chats?" with "This can't be undone." and, when some of them run, "K running chats will be kept."; Delete N−K removes the rest one by one through `/api/chat/delete`, stops at a failure with a toast, then refreshes once (a new chat opens if the open one went) and toasts "Deleted N chats · K running, kept"; archived chats are not included), search (titles and message text; the row shows its keys as "/  Ctrl K"), chat rows are 28px (44 under touch), a project row hovers as text plus an underline, chat menu (pin, mark unread, rename, fork, move to project, archive, delete: each row shows its key), New chat and Add project (Windows' folder dialog, `/api/project/add`), an Archived section, a pinned footer (Settings, theme). The project page has no sidebar button: it opens from the palette. Model start/stop lives in the composer's model picker and Settings > Model, SearXNG in the Machine card and Settings > Search |
| `settings/` | Settings as a full page at `#settings/<page>`, centered on the window with the activity rail hidden: `Settings.tsx` (nav, Back to chat, Esc, focus; the hash route lives in `../route.ts`: Back to chat, the browser's Back and Esc return to the open chat; a chat picked from the sidebar replaces the Settings entry), `Find.tsx` (Search settings: a static `INDEX` of every row; a pick opens the page, scrolls, focuses and flashes the row), `ui.tsx` (`Row`, `Sec`, `Num`, `Toggle`, `TestRow`, `SLink`, `LaunchBtn`), one file per page: General (instructions, memory switches, Import memory), Model (mode switch, Local running-model row with Start/Stop, LAN server models, Remote model list, sampling, Test), Providers (write-only keys, LAN URL), Search (results per search, SearXNG state + Start/Stop, Test, then the Sources section: `Sources.tsx` lists the pages the agent has read before, from `/api/sources`, grouped by site, each with how many chats read it and when, and Open in your browser through `/api/open`; addresses and dates only, never the page text), Permissions (projects, trust and command prefixes, saved as a whole; then the Tools that always ask section, the `confirm_tools` list), Limits (Agent limits, Local and LAN: a setting with a suggested value carries a plain " *" after its title, and one "* Suggested values" button at the bottom opens a `Dialog` holding `Tuning.tsx`: each limit's suggested value, What fits, The rule, then a closing note; Find's "What fits", "The rule" and "Suggested values" entries land on this page), Advanced (command timeout, tool cache days, prompt-cache files kept, system prompt, data paths), Runs (the runs ledger, every mode; a row opens its chat at the turn and focus goes to the composer). Numbers save on blur; range errors show under the field |
| `RightPanel.tsx` | Activity rail, tabs Run / Files / Machine. Files: every file the agent read, outlined, wrote, edited or deleted in the open chat (newest activity first), with this chat's +N −M and expandable diff (or `read` / `deleted` tag) and Open (OS default app). Opening a file (any `onFile`: Files, Run, chat links, Ctrl+K) puts it in a per-chat tab over the rail (Activity first; each file's tab has a ×, and Delete on it or a middle click closes it), which widens into the file pane; a window of 68em or less keeps the dialog. Machine: GPU and model terminal (Local only), the search engine (SearXNG state + Start/Stop), browser, dev servers |
| `RunTab.tsx` | Run tab: the Stop signals card of a live run (failure score, tool calls, repeat guard), context bar (`budget`, "≈" when `budget.exact` is false: the turn was estimated, not measured), sources (one link per host read, from the successful `fetch_page` / `browser_navigate` calls), files touched, then the Memory card, for the chat on screen; a card that does not apply is not rendered. The three rail panels stay mounted |
| `md.tsx` | Regex markdown → HTML string (tables, code blocks with copy); the text's top heading becomes h2; a `[text](file)` link opens the file like an inline-code file link, and an unresolved target shows as plain text |
| `runSession.ts`, `fold.ts` | The run client: `runSession.ts` posts `/api/run` (or `/api/attach`), reads the SSE, keeps the queue, the one status line and the re-attach rule, one state for the app; `fold.ts` is the pure rule that turns each event into the live items and the run's outcome |
| `thread.ts` | The rules that turn a turn's items into what Chat draws, the turn's facts and the chat's file activity (`chatFiles` / `scanChatFiles`); parses the "Verified:" / "Not verified:" lists of a forced answer (no heading, no card; prose after the lists is kept as `tail`) and the forced reason from the trace |
| `patch.ts` | The one parser of unified patch text (a chat write event, a delete event, a git patch): numbered rows, folds, `patchStat` |
| `launch.ts` | One app-wide state for start/stop of the local model and SearXNG (`view` splits the model's pend and error from SearXNG's) |
| `highlight.ts` | `esc()`, `hl()` (the syntax tokenizer of fenced code blocks: comments, strings, numbers, keywords, calls, properties, types) and `hlLines()` (the same cut into lines, a span over a line break closes and reopens) |
| `Dialog.tsx` | Icons, the one native `<dialog>` shell (`head`, `foot`, function children), `CopyBtn` |
| `FilePane.tsx`, `FileTree.tsx`, `FileView.tsx`, `Preview.tsx`, `api.ts` | `FilePane`: a file in the rail's column. Head: the file-tree button, the path, a Diff switch (text files in a project), Copy, Open with the default app and a ⋯ menu (Download, Copy path, Search, Show in File Explorer). It is read again when the chat's file list is refetched. Search is a find bar over the numbered lines (a match is a left bar and a bright number, never a tint; Enter / Shift+Enter move, Esc closes). Diff swaps the lines for the chat's changes to the file since it started (`/api/diff`), the stretches between hunks folded into "N unchanged lines" (search is off meanwhile). Inline comments: in a writable project (or a no-project chat's folder) a "+" shows on the line under the pointer (the arrow keys choose a line, Enter opens the box, announced by the region's description; on touch a tap on a line shows the +, a second tap opens the box) and a one-line box under it posts to `/api/comment`; the Files tab and the open file are read again (`onWrote`). `PaneTabs`: its tab strip (Activity, then a closeable tab per file). `FileTree`: the project beside the file (`localStorage.tree`), a folder loads from `/api/tree` when opened and the opened ones are read again with the chat's file list, folders are disclosure buttons (no role=tree) and the rows are one tab stop (Up/Down/Home/End move, Right opens a folder, Left closes it or goes to its parent), the open file's row is `aria-current`, a click opens a tab or switches to the one open. `FileView` (`DiffLines` draws a patch as plain text): the body both views share (HTML runs sandboxed, images show as images, `.md` is rendered, anything else is highlighted numbered lines, the first 5000). `Preview`: the same body in a dialog, for narrow windows. `api.ts`: `get`/`post`/`openOS`/`readText` + shared types + `useLaunch` (model/SearXNG start/stop: pending until the poll catches up, inline errors) |
| `ui.tsx` | `Button`, `IconButton`, `IconSwap`, `SwapText`, `Switch`, `Menu`, `Tabs` (with `useSlidingPill`), `DiffNums`, `RenameInput` (the sidebar row and the header title), `tip()` + `Tip` (tooltips), `vt()` (view transitions; one skipped by a newer one is expected, not an error) |
| `main.tsx` | Mounts `App` |
| `style.css`, `chat.css` | All styling: tokens, controls (an icon button never gets a fill: hover and press change its color only), rows, motion, reduced motion (`style.css`); the chat column and composer (`chat.css`) |

Layout (looks in `DESIGN.md`): sidebar | chat card | activity rail; both side panels resize (sidebar ≥14rem, rail ≥16rem, each ≤20vw) and so does the file pane that the rail widens into (`paneW`, min 20rem, max 60vw); the three widths are in localStorage (`sideW`, `railW`, `paneW`). `NARROW` (≤68em): rail becomes a right drawer, sidebar starts collapsed. `PHONE` (≤40em): sidebar becomes a left drawer over a scrim; the toggle turns into a × "Close sidebar"; Esc, the scrim, the × and picking a chat close it, and focus goes back to the Menu button that opened it; a collapsed sidebar on the phone is closed, never the icon column. The JS (`App.tsx`) and CSS breakpoints are kept in sync by hand. The collapsed sidebar is a column of icon rows (toggle, New chat, Add project, Search, the model LED, then Runs, Settings and theme at the foot); every icon has a tooltip that names its hidden label, focus works as in the open sidebar, and a dot on the toggle (`--ok` = a run in another chat, `--t-hi` = unread chats) says there is something to see.

Data flow:
- `/api/status` polled every 2 s; it carries chats, active runs, models and servers.
- `runSession.ts`'s `ask()` posts `/api/run` (or `/api/attach` on 409 / resume) and reads SSE by hand; `fold()` applies each event. One live run is rendered at a time;
  the chat on screen owns the composer only when `live.chat === chat` (`here`). The poll prefers the on-screen chat's run.
- Keyed by chat: `streaming`, `queue`, `drafts`, `panes` (open file tabs in the right column, dropped if the chat moves to another project or is cleared/deleted). Sending while another chat runs queues; Enter during your own run steers. The composer's main button is an icon (↵) whose tip and name say which: Send (Enter), Send to the running task (Enter) once text is typed during your own run (its click = Enter), Queue (Enter), Stop (Esc) with nothing typed, or "Start a model to send the prompt" (greyed) with no model ready.
- localStorage: `sidebar`, `sideW`, `railW`, `paneW`, `tree`, `railTab`, `theme`, `lastModel` (the last started launcher), `remoteNoticeOk` (the data-use note was confirmed), `folded` groups.
- The workspace file list (`/api/files`, used by `@` tagging, Ctrl+K, markdown file links and open-tab refreshes) refetches on chat switch, once per burst of writes (a run's, or a file-pane comment's), 1 s after the last, after an Undo and when a page (Restore) is closed; a stale reply for another chat is dropped. An open file tab is read again with it, while the Files tab itself shows only the open chat's own file activity.
- A project picked for a chat not yet answered is kept in memory only (lost on reload; the server stores it with the first answer). A failed `/api/files` keeps the current list and shows `files failed: <error>` in the footer. A failed sidebar search shows `search failed: <error>` in the footer (not "no hits"). A failed rating reverts the thumb and shows `rating failed: <error>`. A failed `/api/budget` read shows an alert line in the Run tab, "Could not read the context size: <error>".
- Live answers render as markdown while streaming; every run of thoughts, tool calls, file changes and notices folds into one line, however short (newest 2 stay visible while it runs; a waiting approval, a warning, an error and the answer stay out of it, so a normal turn is one fold plus the answer). A tool group's head (and a fold's) is a one-line summary of its calls in the order they first appear, like "Read 2 files, listed a folder, ran a command" (a fold adds ", thought 3 times" and the +N −M of its file changes; a running call is in the present tense, "Read 2 files, running a command"; unregistered tools are "used another tool"; a group of only diffs says "N file changes"). The phrase table is `SAY` in `Chat.tsx`.
- A forced answer (tool-call cap, failure score, Answer now; its trace holds the reason) whose text ends in Verified / Not verified lists renders them as a two-column card (`.verdict`: a check on Verified, a dash on Not verified, never red; the text before and after the lists stays prose) with the reason (the trace's amber "answered after…" line is dropped then, the footer says it) and, on the last turn, a **Continue** that sends "continue from Not verified" through the normal submit path. Remote turns have no lists, so no card.
- A saved answer whose trace holds checkpoint `nar` lines gets an **Undo changes** button per line (one per project touched) in its footer, next to Copy answer and Rate (a two-click `Button arm`; hidden while a run is active). It posts `/api/undo`; the result shows in the footer message. The note itself stays plain text.
- Saved answers show a "Sources" row: one link per host the turn read (from its trace's successful
  `fetch_page`/`browser_navigate` calls). `warn` items render as an amber `.reply-note` line.

After editing `web/src`, run `npm run build` in `web/`: the backend serves `web/dist`.

### UI rules

How the UI looks (colour, type, spacing, radius, motion tokens, each control and row) is in `DESIGN.md`; its token table is generated by `npm run tokens` (edit the CSS, not the table). This section keeps what the UI does.

**Code.** A class is named for what it is, in words you can grep (`.user-msg`, `.reply`, `.tool-group-head`). The short names that stay are shared building blocks, defined once: `.ri` (the row item), `.sw` (the switch), `.acc` / `.acc-in` (the collapse), `.shine` (shiny text on a live state), `.swap` / `.swt` (the icon and label swaps), `.pill`, `.hc` (hidden when the sidebar is collapsed), `.sr` (screen-reader only), `.kv` (a key-value row), `.ic` / `.ic-s` (an icon), `.is-*` (a state). Every rule of `style.css` and `chat.css` is in one of six cascade layers, weakest first: `reset`, `tokens`, `base`, `components`, `surfaces`, `state`; a later layer wins whatever the specificity, and `!important` remains only in `[hidden]` and the reduced-motion block.

**Controls.**
- Only Primary and Stop are filled; every other button is Text. One Primary per view.
- The composer's main button is icon-only (↵, a 32px square) and its tip names what Enter does: Send; send to the running task once text is typed during your own run; Queue behind another chat's run; Stop with nothing typed during your own run. With no model ready it is greyed and says "Start a model to send the prompt"; it never starts a model.
- Arm is press-twice: the first click swaps the label for the question for 3 s, the second runs the action (`Restore files?`, Revoke, and Delete or Clear as a danger row in a menu). Deletes have no dialog.
- A disabled control is dimmed (a disabled Primary goes neutral); busy cross-fades the label ("Saving…") and disables it.
- Focus is one 2px ring on everything focusable. Every icon-only control has an accessible name and a tooltip (Chromium's interest invokers through `tip()`; elsewhere the native `title`). Under `pointer: coarse` every hit area is 44.
- Selection is one pattern: a row with `aria-current` or `aria-selected`, an open picker or an open diff row. Disclosure heads (thread steps and groups, project groups) are not selections.
- A chat row is one line: the title and, right-aligned, a state word (pinned, answering, N queued, draft; nothing otherwise), with a live LED or an unread dot in the left gutter. The chat header's sub line is the folder icon and the project ("No project"), with the "Web content in this chat" pill when the chat has read the web; the composer's mode label is "Local · <model>", "LAN · <model>" or "Remote · <model>" (never the host or the provider), and a provider error is shown once, as the failed run's error line in the chat (with Retry), Test's own result in Settings > Providers, /compact's reply note, or the model picker's list error.
- Tabs are a `role=tablist`: Left and Right move and select. The sliding pill (`useSlidingPill`) serves the rail tabs, the Settings Mode switch and the Settings page nav.
- A `Menu` opens below its anchor and flips above or to the other edge when there is no room; arrows, Home and End move between items. A menu row's key hint (the sidebar chat menu shows one per row) is 12 mono.
- A `Dialog` closes with Esc, a backdrop click or ×, and the exit transition runs. `[data-focus]` takes the focus on open. The Remote data-use notice shows on the first switch to Remote ("Stay local" focused, then "Use remote") and is remembered in `remoteNoticeOk`.
- The lightbox shows the agent-browser screenshot enlarged; ×, Esc, a backdrop click and a click on the image close it. Its caption gives the image size.
- What doesn't apply isn't rendered: no "0/x", "n/0" or "null"; in Remote, Agent limits and the GPU/terminal panels disappear.

**Motion.** Hover and press change colour only; collapses, the sliding pill and the switch run on one spring. A chat switch is instant. Only live state loops (shiny text, step spinners, caret, dot blink); the status LED is a steady dot and never pulses. Never: hover lifts, glows (the pointer halo `.glow` in `App.tsx` is the kept exception), loops on things that aren't live, motion on streamed text. **Reduced motion** is one rule set at the end of `style.css`: no animations, view transitions or transforms; transitions shrink to 100ms opacity/colour fades; the live loops become a slow opacity pulse so "busy" stays visible; counts jump.

**Lint.** `npm run lint:css` (in `web/`, plain Node: `scripts/lint-css.mjs`) fails on: a colour literal outside the token blocks; a `font-size` or the size in a `font` shorthand that is not `--fs-*` / `--read`; a padding, margin, gap or inset with a length off `--s-*` (1-3px nudges and `em`/`lh` stay); a `border-radius` that is not `--r-*` (50% circles and a 1px hairline in a concentric `calc` stay); a transition or animation with no `--d-*` (or `--rel`) duration, or with a time literal, and an `interest-delay` with one. The few exceptions sit in the script's `ALLOW` list, each with its reason; an entry that matches nothing fails the run. `npm run tokens` rewrites the token table in `DESIGN.md` from the `:root` blocks (dev time only: the app never writes files).

**Layout rules**
- Sidebar | chat | activity rail; the side panels resize. Dragging is instant. The handle (`.resizer`, `role=separator` with `aria-valuenow/min/max` in px) shows a live width readout while dragging; with focus, ← → move 16px and Home (or a double-click) resets to the default width. Under `pointer: coarse` the sidebar handle's hit area is 44 wide, laid over the chat's edge, not the sidebar's buttons; the rail handle is a 24px strip (`--s-6`, WCAG 2.5.8's floor) reaching 16px into the chat, so it does not take taps on the file's line numbers and the +.
- A scroller that holds text (the model terminal, a wide answer table) is a labelled `role=region` with `tabindex=0`, so the keyboard can scroll it (axe: `scrollable-region-focusable`).
- **Settings** replaces the chat column at `#settings/<page>`; the rail is hidden there (kept mounted, so the chat's scroll and
  live state survive). The nav starts at the page margin, next to the app sidebar; the page is at most 44rem wide and centered on the window (not the pane),
  starting right beside the nav when the window is too narrow for that. **Back to chat** (a size-s Text button beside the title) returns to the open chat (history Back, or home if Settings was opened by a
  reload). Esc does the same unless it belongs to a field, dialog or menu. **Search settings** (`settings/Find.tsx`, placeholder "Search in settings") is a field above
  the page list; picking a result opens its page, scrolls to the row, focuses its control and flashes it.
- `NARROW` (≤68em): the rail is a right drawer and the sidebar starts collapsed. `PHONE` (≤40em): the sidebar is a left drawer,
  the Settings nav becomes a select, a provider error takes its own row and the model picker takes a row of the composer bar, with Run ending the next. JS and CSS breakpoints are kept in sync by hand. A drawer takes focus when it opens, Esc closes it and focus returns to the opener.
- A tooltip, menu or dialog opens above its trigger in the top layer (popover/`<dialog>`), so overflow can't clip it.

**Known gaps**
- The base button rule and the layout of `h1`, `input`, `textarea` and `select` sit at zero specificity via `:where()`, so class specificity is what separates variants.
- The Search settings index is a static list (`INDEX` in `Find.tsx`): a new Settings row isn't searchable until added there, and a renamed row logs "Settings search: no row titled …" when picked.
- Sidebar search results: groups stay open with no chevrons; the match is marked in the title or the snippet; a content hit puts its snippet on a second line under the title, so that row is taller than 32; ArrowDown in the field goes to the first result, Enter opens it, Esc clears; no result says "No chat mentions <query>. Titles and messages were both searched."
- The SearXNG controls in the Machine card and Settings each hold their own pending state (the polled status settles both).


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

**Table `chat_meta`**: `chat`, `data` (JSON: `pinned`, `title`, `unread`, `archived`, `project`). `history.set_meta()` merges;
false/empty values unset. Merged into `/api/status` chats. A chat's `project` is set from its first run's project, or from the
composer's project chip; the sidebar groups chats by it. An unsaved new chat keeps its pending project in localStorage.

**Table `failed_runs`**: `chat`, `question`, `outcome` (`error` or `stopped`), `detail` (the error text, cut to 300), `seconds`, `created`, `kind` (the error's `kind`, as above; null on rows from before it existed). A run that fails or is stopped saves no turn, so the Runs ledger reads its row here; deleting the chat deletes its rows.

**Table `cache`**: `chat`, `tool`, `key`, `result`, `created` (PK: chat+tool+key). Settings > Search > Sources reads its `fetch_page` rows across chats (url, how many chats, newest read) and never the `result`.
`web_search` reuses a chat's identical query, `fetch_page` a chat's extracted page by URL, for the `cache_days` setting (14 days). Stale rows purged on DB open. Deleted with the chat.

### SearXNG engines (`searxng/settings.yml`)

Image defaults (brave, duckduckgo, google cse, wikipedia, wikidata) plus bing and yahoo. Tested 2026-11-17: google,
qwant, privacywall (access denied), seznam (timeout), gmx, yep (errors) and mwmbl (empty) don't work from here; yandex is
excluded on purpose. Bursts of agent searches get brave / google cse suspended and duckduckgo to CAPTCHA; an empty
`web_search` then names the failing engines (`unresponsive_engines`) and tells the model to stop searching. A SearXNG answer without a `results` key fails loud ("SearXNG answered without results: <first 200 chars>" as an `ERROR`).

### Memory (split)

- **Short facts**: `etc/memory.md` (`- fact` per line, one line each), loaded into the system prompt. Moved from `out/` at startup (v1.6.20), never overwritten: with both present startup fails naming the conflict.
- **Longer notes**: `etc/memory_notes.md` (`## title` / body blocks), indexed as `turns` rows with `chat='_memory'`
  so FTS5, vectors and `recall` find them automatically. `remember` auto-routes facts >200 chars or with newlines to notes (title = first line, body = the rest) and answers `remembered`, `remembered (note: searchable via recall)` or `already remembered`.
- The Run tab's **Memory card** (`Memory.tsx`) lists the facts with their token cost (≈ off Local), Move to notes, Remove (an icon at rest; press twice, it asks "Remove fact?": it can't be undone) and Add; the project's AGENT.md cost is read-only. Settings › General keeps Instructions, Use memory, Generate memory, Import and Export.
- `config.memory_facts()` / `save_memory()` for short facts. `config.memory_notes()` / `save_memory_note()` / `delete_memory_note()` for notes.

### Other files

- `etc/settings.json`, `etc/permissions.json`, `etc/projects.json` (the registered project folders: any folder can be one; nothing is seeded): small JSON, hand-editable. `etc/checks.json`: the newest result of each project's AGENT.md check (`{cmd, ok, head, at}`), written after every check run, read by the project page.
- `etc/llama.log`, `etc/embed.log`, `etc/agent.log`: server logs. `agent.log` is appended across launches and has
  lifecycle lines (`<time> pid N: start` / `quit requested, K run(s) active` / `stopped serving, exiting`) and the waiter's `waiter: SearXNG not stopped: <reason>`.
- `%TEMP%\Rienda\<chat id>` (`config.TMP`): the workspace of a no-project chat, with `attachments/` for uploads; removed with the chat and, at startup, when its chat no longer exists. `<project>/.rienda/` (ignores itself): `out/` (agent outputs, `out/attachments/` for uploads, outside undo) and `checkpoints/`, a bare snapshot repo for a project with no `.git`; a git project gets `refs/agent/*` in its own repo. 20 checkpoints are kept per project.
- `etc/searxng.started`: written when Rienda starts SearXNG, read by the waiter (see "Process lifetime").
- `llama/`: llama.cpp binaries, `models/` (GGUFs), `slots/` and the launchers, any `*.sh` (`config.LLAMA`); gitignored,
  never published, and the agent can't write there.
- `llama/slots/<model>__<chat>.bin`: saved prompt caches (see Model servers).
- `etc/searxng_secret`: SearXNG's secret, generated once per install and passed to the container as `SEARXNG_SECRET`
  (the tracked `searxng/settings.yml` holds only a placeholder).

## Embedding server

A second llama-server at `127.0.0.1:9932`, CPU only (`-ngl 0 --device none`, `CUDA_VISIBLE_DEVICES=-1`, 0 MB VRAM).
Model: `embeddinggemma-2-Q8_0.gguf` (310 MB, `ggml-org/embeddinggemma-2-GGUF`), 768 dims, 8192-token window, multilingual.
Prefixes (`services.PREFIX`): `task: search result | query: ` / `title: none | text: `.
`services.embed()` starts it on first use and restarts it once when the connection fails (not running); a timeout (busy) or an error from an answering server raises without a restart. The start wait polls `/health` for up to 60 s: a 503 (loading) and a refused, reset or timed-out connection are retried; any other error (bad URL, TLS) raises at once; an exit of the process raises. `stop_model` kills all llama-servers (embedder too; it restarts in ~1 s).
Changing the model means re-measuring `MAX_DISTANCE` and deleting `turns_vec` rows so the backfill re-embeds.

## Model servers (llama.cpp launchers, chosen 2026-11-17 for Qwen3.5-4B)

This section records the llama-server setup the benchmark ran on. Its 4B launchers and models were deleted on 2026-12-10, when the reference setup moved to Qwen4-35B-A3B on Strata (one slot, `--vram-reserve-mib 512`, state in `strata/`; launcher `llama/run_qwen-35b.sh`, which runs Strata's `serve.server --engine strata` on port 9931). Strata answers `/props` like llama-server, counts tokens by `/v1/messages/count_tokens`, has no `/slots` save (no prompt-cache files), applies its own sampling (Qwen card), and is stopped with `strata.exe` and its script's tree. Rienda reaches either server the same way.

Hardware: GTX 1660 Super, 6 GB, Turing without tensor cores. ~5.1 GB is free for a model once the desktop takes its share
(Chrome/Discord/Edge with hardware acceleration take more). Token generation speed tracks file size (memory-bandwidth bound).
llama.cpp b12318. The UI lists every `llama/*.sh`; one runs at a time on port 9931 (a start is refused while any llama-server other than the embedder or a strata.exe runs).

| Script | Model | Use | Ctx | VRAM projected / free |
|---|---|---|---|---|
| `run_qwen4b.sh` (deleted) | Qwen3.5-4B Uncensored HauhauCS Aggressive Q6_K (3.3 GB) | agent default | 64K | 4813 / 5138 MiB |
| `run_qwen4b_q8.sh` (deleted) | official Qwen3.5-4B Q8_0 (`unsloth/Qwen3.5-4B-GGUF`, 4.2 GB) | frontend coding | 24K | 4904 / 5138 MiB |

Shared flags and why:
- `-ngl 99`: every layer on the GPU. A layer on the CPU (or `--fit-target` choosing that for you) costs 30-45% speed.
- `--fit off`: `-ngl` and `-c` are set, so there's nothing for `--fit` to adjust; on, it only adds a misleading warning.
- `-fa on --cache-type-k q8_0 --cache-type-v q8_0`: halves the KV cache vs f16; quantized V needs flash attention.
- `--spec-type ngram-simple` (defaults n=12, m=48): drafts tokens by copying sequences already in context; the model
  verifies them in one pass, so output quality is unchanged. Editing a file: Q6 53.7 → 83.0 t/s, Q8 48.7 → 77.7 (+55-60%).
  Writing new code: -3-5%. No VRAM. Beat `ngram-mod` (+31-41% editing) and shorter lookups (n=8, n=6/m=32).
- `-np 1`: one slot; the agent runs one request at a time.
- `--temp`/`--top-p` are the server's: since v1.6.34 Rienda sends no sampling to a Local server (LAN and Remote send the Settings values).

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

Prompt cache (llama-server only; Strata skips slot save and restore: no request is made): after the first turn of a chat, each turn re-reads only the new ~1K tokens (LCP match in `etc/llama.log`).
Across server restarts it lives on disk: both scripts pass `--slot-save-path` pointing at `llama/slots` (`config.SLOTS`), and
`loop.slot` restores `<model>__<chat>.bin` before a run and saves it after (newest `slots_keep` = 5 files kept, ~22 MiB
per 1K tokens; deleting or clearing a chat deletes its file). Measured: a 31K-token prompt re-read 180 s → restore 0.5 s.
llama.cpp matches the restored tokens against the new prompt, so a stale or wrong file only costs speed; failures are logged.

## GPU and spill

`services.gpu_loop` samples every 3 s, only while a page polled `/api/status` in the last 10 s: NVML (`nvml.dll`: utilisation,
VRAM used/total) and the PDH counters `\GPU Process Memory(pid_*)\Dedicated Usage` / `Shared Usage` summed over the
llama-server and strata.exe processes (the embedder included). Shared usage over `SPILL_MB` = 512 means the model spilled into system RAM (Windows backs VRAM
with RAM silently; generation collapses). Measured: 64K ctx → 166 MB shared, 128K → 1,560 MB. The Machine tab shows
the reading; a spill also puts one warning line in the rail's Machine card. A failing counter
shows as the card's error, and the sampler keeps going.

## Launch

`./run.sh` (Git Bash): installs deps, builds the UI, starts the agent, opens a maximized Edge app window (`msedge --app --start-maximized`, profile in `.edge-profile`) so it feels like a desktop app.
Desktop shortcut: `conhost --headless` runs `run.sh`, so no console window. Closing the app window
calls `/api/quit` → `signal.raise_signal(SIGINT)` → uvicorn graceful shutdown, then the process ends and everything it started goes with it (see "Process lifetime").
Graceful shutdown is capped at 5 s (`timeout_graceful_shutdown`): an open run stream used to keep the process alive
forever after quit, and the next launch then started a second backend.
`backend/main.py undo <project> [ref]` restores a checkpoint.

## Limits and implicit contracts

- Timeouts (details, except the `cmd_timeout` setting): `run_command` 120 s, then its whole Job Object is killed (every descendant, orphans included, v1.6.37) and the output is read for at most 5 s more; the result is `TIMED OUT after N s, killed`. Dev-server warmup 6 s, search 15 s (stops with a note after 15 s), SearXNG 15 s, `fetch_page` 15 s (at most 5,000,000 bytes read; under 300 characters of text is "no readable text (JS-rendered or blocked): use browser_navigate"), embed request 180 s, embedder start 60 s, slot save/restore 60 s, `window()` and `/props` 5 s, health probes 2 s. The `run_command` timeout is the `cmd_timeout` setting (default 120).
- Sizes: `read_file` 20 MB (larger: "too big for read_file: use run_command"), search skips files over 1 MB, 100 search hits ("[more than 100 matches…]"), 500 `find_files` results, `recall` 5 hits (never from the current chat; "Nothing found in past chats for: q"), `fetch_page` passages: ~600-char chunks, a page of up to 4 chunks whole, else the top 4 by BM25 (OR of the query terms) in page order plus "[N more chunks: call fetch_page with full=true for the whole text]".
- String contracts that break silently if renamed (event type names are now checked, see "Event types"): approval options
  `once/always/everywhere/trust/deny` (`/api/confirm` validates), chat id `_memory` for notes, tool results starting
  `ERROR` count as failures, `browser_*`/`read_page`/`web_search`/`fetch_page` names mean web taint, slot files matched
  by `*__<chat>.bin`, the source ledger reads `fetch_page`/`browser_navigate` calls' `url` argument.

## Process lifetime

Every process Rienda starts stops when Rienda ends, by any route (clean exit, Ctrl+C, `taskkill /F`, a crash): the model servers (bash and llama-server), the embedder, background commands from `tools/shell.py`, Playwright and the search engine. Files and links the user opens are out of scope.
- `lifetime.bind()` runs first in `main.py`: it creates a Job Object with kill-on-job-close (no breakaway, which Git Bash would use to move native children out) and assigns the agent to it; children inherit it. There is no `atexit` cleanup and no own process group any more.
- Docker owns the SearXNG container, which no job reaches. Before joining the job, `bind()` starts `waiter.py`, which stays outside it: it waits for the agent's PID to end, then runs `docker compose stop searxng` only if `etc/searxng.started` exists (written when `searxng_up` succeeds, removed at the next start); a failed stop is logged to `agent.log` and the waiter exits 1. `taskkill /T` on the agent would kill the waiter too; plain `/F`, Ctrl+C and a crash do not.
- Start guard: `start_model` refuses while a start is pending (`STARTING`, cleared when the server answers or by `stop_model`, and ignored after `START_TIMEOUT` 180 s) and while any `llama-server.exe` other than the embedder runs.
- `backend/test_lifetime.py` force-kills a scratch agent and checks that the stand-ins (embedder, model, dev server) die and the waiter fires, on a temp etc and a stub `docker.bat`.

## Known rough edges

- `/api/upload` has no size limit; `/api/log` reads whole logs.
- `stop_command` stops background servers only, not a running foreground command.
- A browser that was not running when Rienda opened a link for the user starts inside Rienda's job (Rienda is its parent), so it closes with Rienda. Run the browser first to avoid it.
- SearXNG Start: a non-zero exit of `docker desktop start` now aborts the start (shown in Settings > Search); untested live.

## Planned (not built)

- **Auto-recall**: inject top matches into the prompt automatically. Parked: `recall` covers it for now.
- **Subagent trace persistence**: save `delegate()` subagent `msgs`, `trace`, and `stats` to `agent.db` instead of discarding them after returning the text report (needed for full distillation trajectories when `subagents > 0`).
- **Rienda Study** (future idea): a study feature inspired by NotebookLM. The local agent reads a file the user uploads and offers ways to study it, such as exam flashcards and multiple choice. It gets its own interface and route in Rienda (e.g. `/study`) and reuses the llama-server and model Rienda already runs for agentic tasks. For ingestion, consider small PDF-extraction models that keep reading order and the source page. Long documents would go through the planned RAG in parts.
- Skipped on purpose: Postgres, settings/permissions in the DB.

## Working on it

- Python modules are LF in git (`core.autocrlf` true); working copies mix CRLF and LF: keep each file's own line endings.
- Verify: `.venv/Scripts/python backend/test_agent.py` must print `ok`. UI: `npm run build` in `web/`.
- Adding a tool: a function with `@guard.tool(description, properties, required)` in `backend/tools/<module>.py`, imported
  in `backend/tools/__init__.py`. The dispatcher passes `emit`/`session` if the signature names them.
- Keep this file current when a change alters what it describes.
- Gemini sends Gemma's thinking as content flagged `extra_content.google.thought`, wrapped in `<thought>`…`</thought>`; it now shows as thinking. A stream that ends with no finish_reason is an error line in the chat, and the turn isn't saved.

Open items:
- `/api/status` takes ~2 s while the model is stopped (a closed local port costs the whole probe timeout on Windows);
  a lower timeout risks reading a busy model as stopped.
- Importing trafilatura prints a harmless urllib3 "SOCKS support" DependencyWarning at startup.
- Watch whether brave / google cse / duckduckgo recover in SearXNG; test others with `/search?q=...&format=json&engines=<name>`.
