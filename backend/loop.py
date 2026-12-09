"""One task: the model call loop, its tool dispatch and the working context."""

import asyncio, base64, datetime, inspect, json, re, sys, tempfile, time
from pathlib import Path
from urllib.parse import urlparse
from urllib.request import url2pathname
from mcp import ClientSession, MCPError, StdioServerParameters
from mcp.client.stdio import stdio_client
import config as C
import history
import llm
from llm import post, tokens
from config import RUN, WORKDIR, cfg, clip, local_path
from tools import TOOLS, guard, shell
from config import is_web, tainted

# The agent's browser must not open this app's own page or API: from there it could approve itself (POST /api/settings).
# ponytail: a blocklist, and Playwright says it's no security boundary. 5199 = this UI's own dev server (web/vite.config.ts), so Vite's default 5173 stays free for the agent's projects;
# TrustedHostMiddleware below refuses other names for 127.0.0.1. Upgrade: a token the page gets out of band.
BLOCKED = ";".join(
    f"http://{h}:{p}" for h in ("127.0.0.1", "localhost") for p in (C.PORT, 5199)
)
# Each run spawns its own Playwright MCP over stdio; --isolated = in-memory profile, so runs never lock each other.
MCP = StdioServerParameters(
    command="npx",
    args=[
        "-y",
        "@playwright/mcp@0.0.86",  # pinned: the version in the npx cache (2026-11-19); bump deliberately
        "--headless",
        "--isolated",
        "--blocked-origins",
        BLOCKED,
        "--allow-unrestricted-file-access",  # file:// pages; file_outside() limits navigation to C.LOCAL
        "--output-dir",
        str(Path(tempfile.gettempdir()) / "agent-playwright"),
    ],
)  # screenshots stay out of the project
# The model sees only these; the other Playwright tools cost context and don't help (it can't see screenshots;
# update_live calls browser_take_screenshot through the session directly).
BROWSER_TOOLS = {"browser_navigate", "browser_snapshot", "browser_click", "browser_type", "browser_evaluate", "browser_console_messages"}
BROWSER_ACTIONS = {"browser_click", "browser_type", "browser_navigate"}  # change the page: after one that worked, looking again is no repeat
BROWSER_LOOKS = {"browser_snapshot", "browser_console_messages", "browser_evaluate"}
LIVE = {
    "v": 0,
    "url": "",
    "img": b"",
    "mime": "",
}  # latest screenshot of the agent's browser, shown in the UI


def file_outside(url):  # the browser reads file:// only where read_file can (C.LOCAL); returns the refusal, or None
    # ponytail: checks browser_navigate only; a file:// page could still script its way to another file. Upgrade: a Playwright route filter
    if not url.lower().startswith("file:"):
        return None
    p = Path(url2pathname(urlparse(url).path)).resolve()
    return None if p.is_relative_to(C.LOCAL) and not guard.SECRET.fullmatch(p.name) else f"ERROR: file:// can only open non-secret files under {C.LOCAL.as_posix()}: {url}"


TRACE_CHARS = 4000  # of each tool result, shown under its call in the page and kept in the chat's trace
PAST_ARG_CHARS = 500  # a finished turn keeps string arguments cut to this (tool results: cfg()["past_result_chars"])
# Context knobs. Prompt size is counted exactly by llama-server (/apply-template + /tokenize); the prompt may use n_ctx - cfg()['answer_tokens'].
# Over that: old tool results are elided first, then the older middle of the chat is summarized.
KEEP_TAIL = 6  # recent messages kept verbatim by compaction


def system_prompt(
    project=None,
):  # memory and AGENT.md are read per run, so hand edits apply to the next question
    c = cfg()
    today = datetime.date.today()  # a date, not a time: changes the cached prompt prefix once a day, like memory edits
    s = c["system_prompt"] + f"\n\nToday is {today} ({today:%A})." + (
        f"\n\nThe user's instructions:\n{c['instructions']}"
        if c["instructions"].strip()
        else ""
    )
    s += (
        f"\n\nWhat you remember about the user (from earlier chats):\n{C.MEMORY.read_text('utf-8')}"
        if c["use_memory"] and C.MEMORY.exists() and C.MEMORY.read_text("utf-8").strip()
        else ""
    )
    if c["use_memory"] and C.MEMORY_NOTES.exists() and C.MEMORY_NOTES.stat().st_size:
        s += "\nYou also have longer notes searchable via recall."
    if project:
        notes = Path(project) / "AGENT.md"
        s += (
            f"\n\nCurrent project: {project} (your workspace: relative paths and run_command's default cwd). A line `check: <command>` in AGENT.md (e.g. check: npx tsc --noEmit) runs after each step that edits files and shows you its output: add one when you write AGENT.md. "
            + (
                f"Its AGENT.md (your notes, keep them current):\n{notes.read_text('utf-8')}"
                if notes.exists()
                else "It has no AGENT.md yet: once you know how to run and test it, write one with those notes."
            )
        )
    return s


def signals(fails, fail_limit, calls, max_calls, seen):  # what ends a run early, for the Run tab; repeat names the tool only (its arguments may be file text), the guard refuses the 3rd
    rep = max(((k[0], v) for k, v in seen.items() if k[0] != "command_output"), key=lambda x: x[1], default=None)
    return {"type": "signals", "fails": fails, "fail_limit": fail_limit, "calls": calls, "max_calls": max_calls, "repeat": rep and {"name": rep[0], "n": rep[1]}}


def complete(raw):  # arguments that already parse as JSON
    try:
        json.loads(raw)
        return True
    except json.JSONDecodeError:
        return False


def budget_parts(msgs, start, tools, n):  # n split by each part's share of characters; start: where this turn's messages begin (after its task)
    size = lambda ms: sum(len(json.dumps(m, ensure_ascii=False)) for m in ms)
    mine = msgs[start - 1 :]  # the task, then everything this turn added
    of = lambda role: size([m for m in mine if m["role"] == role])
    raw = {"System & tools": size(msgs[:1]) + len(json.dumps(tools)), "Earlier turns": size(msgs[1 : start - 1]), "Task": of("user"), "Tool results": of("tool"), "Agent": of("assistant")}
    parts = {k: round(n * v / sum(raw.values())) for k, v in raw.items()}
    parts["System & tools"] += n - sum(parts.values())  # rounding remainder
    return parts


def trim_history(msgs, over, tokens=tokens):  # oldest tool results get replaced by a marker until `over` tokens are saved (tokens: how a text is counted)
    calls = {
        c["id"]: c["function"] for m in msgs for c in m.get("tool_calls", [])
    }  # the marker names the call whose output goes
    for m in [m for m in msgs if m["role"] == "tool"][:-1]:  # never elide the newest result
        if over <= 0:
            break
        f = calls.get(m.get("tool_call_id"))
        marker = (
            f"[ELIDED: output of {f['name']} {f['arguments'][:100]} removed to fit context; call it again if needed]"
            if f
            else "[ELIDED: old tool output removed to fit context]"
        )
        over -= tokens(m["content"]) - tokens(marker)
        m["content"] = marker


DRAFT_KEYS = {"write_file": "content", "edit_file": "new"}  # the argument shown live while the model writes it


def partial_str(args, key):  # a string value from still-streaming JSON arguments, up to its last complete char; None until the value starts
    if not (m := re.search(rf'"{key}"\s*:\s*"', args)):
        return None
    body = re.match(r'(?:[^"\\]|\\u[0-9a-fA-F]{4}|\\["\\/bfnrt])*', args[m.end():])[0]  # stops at the closing quote or a partial escape (\ or \u12)
    return json.loads(f'"{body}"', strict=False)  # strict=False: raw newlines a model may emit


def salvage(raw):  # write_file kwargs from a cut-off call: whole lines of content only, needs a complete path; None if no line is left
    if not (m := re.search(r'"path"\s*:\s*("(?:[^"\\]|\\.)*")', raw)) or (content := partial_str(raw, "content")) is None:
        return None
    content = content[: content.rfind("\n") + 1]
    a = re.search(r'"append"\s*:\s*(true|false)\b', raw[: raw.find('"content"')])  # before content only: one inside the text isn't the flag
    return {"path": json.loads(m[1]), "content": content, "append": bool(a) and a[1] == "true"} if content else None


def short_args(
    args,
):  # a tool call's JSON arguments with long strings replaced; unparseable ones stay as they are
    try:
        d = json.loads(args)
    except ValueError:
        return args
    return (
        json.dumps(
            {
                k: f"[{len(v)} chars omitted]"
                if isinstance(v, str) and len(v) > PAST_ARG_CHARS
                else v
                for k, v in d.items()
            },
            ensure_ascii=False,
        )
        if isinstance(d, dict)
        else args
    )


def compact(
    msgs,
):  # a turn's assistant/tool messages as kept in history: new dicts, no reasoning, long results and arguments cut
    out, cap = [], cfg()["past_result_chars"]  # 0 = keep whole
    for m in msgs:
        m = {k: v for k, v in m.items() if k != "reasoning_content"}
        if m["role"] == "tool" and cap and len(m["content"]) > cap:
            m["content"] = (
                m["content"][:cap]
                + f"\n[CUT: showing {cap} of {len(m['content'])} chars]"
            )
        if m.get("tool_calls"):
            m["tool_calls"] = [
                c
                | {
                    "function": c["function"]
                    | {"arguments": short_args(c["function"]["arguments"])}
                }
                for c in m["tool_calls"]
            ]
        out.append(m)
    return out


def replay(
    past,
):  # earlier Q&A of a chat as messages: question, the turn's saved tool messages (if any), answer
    return [
        m
        for qa in past
        for m in [
            {"role": "user", "content": qa["question"]},
            *qa.get("msgs", []),
            {"role": "assistant", "content": qa["answer"]},
        ]
    ]


def first_msgs(project, past):  # what a run starts from, before its task: the system prompt and the earlier turns with their (compacted) tool calls and results
    return [{"role": "system", "content": system_prompt(project)}] + replay(past)


MCP_TOOLS = []  # the Playwright MCP server's tool schemas, all of them: every run fills it from its session, /api/budget once if no run has


async def list_mcp(s):
    MCP_TOOLS[:] = [{"type": "function", "function": {"name": t.name, "description": t.description, "parameters": t.input_schema}} for t in (await s.list_tools()).tools]


async def mcp_cached():  # the list for a caller with no session of its own (/api/budget): one short stdio session if no run has filled it yet
    if not MCP_TOOLS:
        async with stdio_client(MCP) as (r, w), ClientSession(r, w) as s:
            await s.initialize()
            await list_mcp(s)


def tool_list(lim):  # the schemas a model call carries: the browser tools it may see, then ours
    tools = [t for t in MCP_TOOLS if lim["all_browser_tools"] or t["function"]["name"] in BROWSER_TOOLS]
    assert tools, "MCP server exposed no tools"
    return tools + [f.schema for n, f in TOOLS.items() if n != "remember" or cfg()["generate_memory"]]


async def next_budget(chat, project, think, ready):  # the budget event the next run would start with, from this chat's saved turns and no provider call. ready: Local's server is up
    assert project is None or local_path(project).is_dir(), f"no such project folder: {project}"  # as run() checks: first_msgs reads its AGENT.md
    await mcp_cached()
    c = cfg()
    a = llm.known(c, ready)
    msgs, tools = first_msgs(project, history.turns(chat)), tool_list(c)
    exact = a["format"] == "llama" and ready
    probe = msgs if any(m["role"] == "user" for m in msgs) else msgs + [{"role": "user", "content": ""}]  # an empty chat has only the system prompt, and Qwen's template raises "No user query found"
    n = await asyncio.to_thread(llm.count, a, probe, tools, think) if exact else llm.estimate(a, llm.size(msgs, tools))
    limit = a["context"] and a["context"] - c["answer_tokens"]
    return {"n": n, "limit": limit, "n_ctx": a["context"], "exact": exact, "parts": budget_parts(msgs, len(msgs) + 1, tools, n)}


URL = re.compile(r"https?://(?!localhost|127\.0\.0\.1)[^\s<>\"'`\]*]+")  # a link in an answer; not the local dev server, which is no source


def norm(u):  # a URL as the source ledger compares it: no #fragment, no trailing punctuation or slash
    return u.split("#")[0].rstrip(".,;:)/")


def read_urls(msgs):  # URLs of fetch_page and browser_navigate calls that succeeded: what was really read in this chat (search results don't count)
    ok = {m["tool_call_id"] for m in msgs if m["role"] == "tool" and not m["content"].startswith(("ERROR", "skipped")) and "### Error" not in m["content"]}
    return {norm(json.loads(c["function"]["arguments"])["url"]) for m in msgs for c in m.get("tool_calls", []) if c["function"]["name"] in ("fetch_page", "browser_navigate") and c["id"] in ok}


def add(
    items, kind, text
):  # consecutive deltas of one kind within a model call merge into one item
    if items and items[-1]["type"] == kind:
        items[-1]["text"] += text
    else:
        items.append({"type": kind, "text": text})


def compaction_span(msgs, lo, keep_tail):  # (lo, hi) of msgs to summarize, before the kept tail; None if nothing
    hi = len(msgs) - keep_tail
    while hi > lo and msgs[hi]["role"] == "tool":  # don't cut inside an assistant(tool_calls) + results group
        hi -= 1
    return (lo, hi) if hi > lo else None


SUMMARIZE_PROMPT = "Summarize the assistant's work so far: what was searched/read/run, key findings WITH source URLs, decisions, current state, and what is left. Keep the list of steps already done and the files written so far (with paths). Be concise and factual; no preamble."


async def summarize(cl, a, text, **kw):  # one non-streaming summary call through the run's client (the SDK's 600 s timeout covers a long one: generation ~38 t/s)
    return await llm.complete(cl, a, [{"role": "system", "content": SUMMARIZE_PROMPT}, {"role": "user", "content": text}], **kw)


async def compact_context(cl, a, msgs, emit, lo):  # summarize msgs[lo:hi] (this turn's older work) into one message, like auto-compact
    if (span := compaction_span(msgs, lo, KEEP_TAIL)) is None:
        return msgs
    lo, hi = span
    emit({"type": "tool", "text": "compacting context…"})
    text = "\n".join(
        f"{m['role']}: {(m.get('content') or '')[:400]} "
        + " ".join(f"{c['function']['name']}({c['function']['arguments'][:200]})" for c in m.get("tool_calls", []))
        for m in msgs[lo:hi]
    )
    msgs[lo:hi] = [
        {
            "role": "user",
            "content": "[Earlier work was compacted to save context]\n" + await summarize(cl, a, text, max_tokens=cfg()["answer_tokens"]),
        }
    ]
    return msgs


def slot(action, model, chat, log):  # llama-server's prompt cache <-> C.SLOTS, so a restart doesn't re-read the chat; a miss only costs speed
    name = f"{model}__{chat}.bin"
    if action == "restore" and not (C.SLOTS / name).exists():
        return
    try:
        post(f"/slots/0?action={action}", {"filename": name})
        if action == "save":
            for f in sorted(C.SLOTS.glob("*.bin"), key=lambda f: f.stat().st_mtime)[: -cfg()["slots_keep"]]:
                f.unlink()
    except OSError as e:  # URLError, HTTPError: no --slot-save-path, n_ctx too small...
        log(f"slot {action} failed: {e}")


async def run(
    task,
    think=False,
    past=(),
    emit=lambda e: None,
    project=None,
    log=lambda s: print(s, file=sys.stderr),
    chat=None,  # this chat's id: recall skips its own turns
    control=None,  # {"inject": [user messages to add mid-run], "answer_now": stop tool-calling and answer}; see /api/steer
):
    control = control if control is not None else {"inject": [], "answer_now": False}
    t0, tm, trace = (
        time.monotonic(),
        dict.fromkeys(("prompt_n", "prompt_ms", "predicted_n", "predicted_ms"), 0),
        [],
    )
    lim = cfg()  # per run: the limits (settings of the active mode)
    a = llm.active(lim)  # per run too: the provider, the model and its context window (Local: asks llama-server)
    local = a["format"] == "llama"  # slots, /props and exact counting are Local's
    n_ctx, model = a["context"], a["model"]
    answer_tokens = lim["answer_tokens"]  # the cap on one reply and the room kept free in n_ctx for it
    assert n_ctx > answer_tokens, f"n_ctx {n_ctx} leaves no room for a prompt (need > {answer_tokens})"
    max_calls = n_ctx // lim["tokens_per_call"] if lim["tokens_per_call"] else None  # None = no cap on tool calls
    used = dict.fromkeys(("prompt_tokens", "completion_tokens", "cached_tokens"), 0)  # outside Local: what the provider's usage reported, summed over the run
    budget = None  # the newest context-budget event, saved in stats
    why = None  # what forced the answer (cap, failures, Answer now), saved in stats: the turn's outcome is "forced" when set
    stats = lambda: {
        "model": model,
        "forced": why,
        "prompt_tps": round(1000 * tm["prompt_n"] / (tm["prompt_ms"] or 1), 1) if local else None,  # None: a provider doesn't report it, not 0
        "gen_tps": round(1000 * tm["predicted_n"] / (tm["predicted_ms"] or 1), 1),
        "seconds": round(time.monotonic() - t0),
        "budget": budget,
    } | ({} if local else used)
    assert task.strip(), "empty task"
    assert project is None or local_path(project).is_dir(), (
        f"no such project folder: {project}"
    )
    # client per run: closed with the run
    async with (
        llm.client(a) as cl,
        stdio_client(MCP) as (r, w),
        ClientSession(r, w) as s,
    ):
        await s.initialize()
        if chat and local:
            await asyncio.to_thread(slot, "restore", model, chat, log)
        await list_mcp(s)
        msgs = first_msgs(project, past)
        msgs.append({"role": "user", "content": task})
        title = next((c["title"] for c in history.chats() if c["id"] == chat), task)  # grants record which chat made them
        RUN.set({"web": tainted(past), "checkpointed": set(), "chat": chat, "title": title[:80]})
        WORKDIR.set(Path(project).resolve() if project else C.OUT)
        emit({"type": "meta", "model": model, "n_ctx": n_ctx, "steps": max_calls})  # metrics bar: model, context size, tool-call cap

        def note(
            e,
        ):  # what a tool shows while it works (checkpoint, diff, the user's approval decision) stays in the trace; the open card doesn't
            if e["type"] != "confirm":
                trace.append(e)
            emit(e)

        def result(item, out):  # a call's output under it on the page (a repeat replaces the text) and in the trace, cut
            item["out"] = out if len(out) <= TRACE_CHARS else out[:TRACE_CHARS] + f"\n[{len(out) - TRACE_CHARS} more chars]"
            emit({"type": "result", "step": item["step"], "text": item["out"]})

        start, calls, seen, fails, forced, searches, searched = (
            len(msgs),
            0,
            {},
            0,
            False,
            0,
            0,
        )  # start: where this turn's own messages begin; seen: call -> times made; fails: recent failure score; searches: web_search calls since the last good read_page or fetch_page; searched: web_searches that ran this run
        read, rejected = read_urls(msgs), None  # read: the source ledger, URLs read in this chat (a set: compaction drops old messages); rejected: the answer sent back once for citing URLs not in it
        while True:
            while control["inject"]:  # messages the user sent mid-run via /api/steer
                m = control["inject"].pop(0)
                msgs.append({"role": "user", "content": m})
                note({"type": "inject", "text": m})
            asked = control["answer_now"]
            capped = (
                (max_calls is not None and max_calls <= calls) or forced or asked
            )  # cap reached, too many failures or answer-now: one last turn without tools, so the run ends with an answer
            if capped:
                why = "answer requested" if asked else "too many tool calls failed" if forced else f"cap of {max_calls} tool calls reached"
                log(f"> {why}, asking for a final answer")
                emit(
                    e := {
                        "type": "tool",
                        "text": f"{why}, asking for a final answer",
                    }
                )
                trace.append(e)
                msgs.append(
                    {
                        "role": "user",
                        "content": ("You were asked to answer now" if asked else "Too many tool calls failed in a row" if forced else "Tool call limit reached") + ": you cannot call tools anymore. Write your final answer now in plain text." + (" End it with two short lists: 'Verified:' (only what a tool result in this run showed working) and 'Not verified:' (everything else you did or claim)." if lim["verified_ending"] else ""),
                    }
                )
            step_tools = tool_list(lim)
            limit = n_ctx - answer_tokens
            n = await asyncio.to_thread(llm.count, a, msgs, step_tools, think)
            if n > limit:
                await asyncio.to_thread(trim_history, msgs, n - limit, lambda t: llm.text_tokens(a, t))
                n = await asyncio.to_thread(llm.count, a, msgs, step_tools, think)
            if n > limit:
                msgs[:] = await compact_context(cl, a, msgs, emit, start)
                n = await asyncio.to_thread(llm.count, a, msgs, step_tools, think)
            assert n <= limit, f"prompt is {n} tokens, over the {limit}-token limit (n_ctx {n_ctx}) even after eliding old tool results and compacting"
            emit(budget := {"type": "budget", "n": n, "limit": limit, "n_ctx": n_ctx, "exact": a["format"] == "llama", "parts": budget_parts(msgs, start, step_tools, n)})  # n/limit: how close to auto-compact; the last one is saved with the turn's stats
            emit({"type": "step"})
            deltas = llm.stream(cl, a, msgs, step_tools, think, answer_tokens, capped)  # sampling per mode, overrides the launch script's --temp (lower than Qwen3's recommended for coding: deterministic code, reliable tool-call JSON)
            t_call, last_tg, usage = time.monotonic(), None, None  # last_tg: llama-server's timings of its last chunk; usage: what other providers report
            content, reasoning, items, parts = (
                "",
                "",
                [],
                {},
            )  # parts: our own call number -> call being assembled from deltas
            cur = {}  # the provider's index -> the number of its latest call (Gemini sends parallel calls under one index)
            last_prog = 0.0  # throttles the live progress events to ~4/s
            last_draft = 0.0  # its own throttle for the live write_file/edit_file text
            shown = {}  # tool call index -> its trace item, listed on the page once the model has finished writing it (a write_file/edit_file at its first draft)

            def show(done, text=None):  # done: indexes of calls to list now (complete, or drafting: then text is the header)
                nonlocal calls
                for i in done:
                    if i not in shown:
                        calls += 1
                        f = parts[i]["function"]
                        emit(shown.setdefault(i, {"type": "tool", "step": calls, "text": text or f"{f['name']} {f['arguments'][:200]}"}))

            finish = None  # the step's finish_reason: "length" = stopped by the answer_tokens cap
            cut = False  # Answer now stopped this step mid-generation (a step that finished on its own is kept)
            async for d in deltas:
                if control["answer_now"] and not capped:  # pressed mid-step: stop generating at once
                    cut = True
                    break
                now = time.monotonic()
                last_tg = d.get("timings")
                usage = d.get("usage") or usage
                if pp := d.get("progress"):  # still reading the prompt
                    if now - last_prog > 0.25:
                        last_prog = now
                        emit({"type": "progress", "phase": "prompt", "ctx": pp["total"], "frac": pp["processed"] / pp["total"], "n_ctx": n_ctx})
                if "tools" not in d:  # a chunk without choices: progress, usage
                    continue
                finish = d["finish"] or finish
                if text := d["reasoning"]:
                    reasoning += text
                    add(items, "reasoning", text)
                    emit({"type": "reasoning", "text": text})
                if d["content"]:
                    content += d["content"]
                    add(items, "content", d["content"])
                    emit({"type": "content", "text": d["content"]})
                for t in d["tools"]:
                    k = cur.get(t["index"])
                    if k is None or (t["name"] and (g := parts[k]["function"])["name"] and complete(g["arguments"])):  # a new index, or a named piece after a finished call (a repeated name on every piece of one call has unfinished arguments or none yet)
                        show(list(parts))  # a new call starts: the earlier ones are complete
                        k = cur[t["index"]] = len(parts)
                        parts[k] = {"id": "", "type": "function", "function": {"name": "", "arguments": ""}}
                    f = parts[k]
                    f["id"] += t["id"]
                    f["function"]["name"] += t["name"]
                    f["function"]["arguments"] += t["args"]
                    f |= t["extra"]  # the provider's opaque fields (Gemini's extra_content: a thought signature) ride on the call: saved, replayed unchanged
                if parts and now - last_draft > 0.25:  # live text of the call being written (the newest)
                    i = max(parts)
                    f = parts[i]["function"]
                    if (key := DRAFT_KEYS.get(f["name"])) and (text := partial_str(f["arguments"], key)) is not None:
                        last_draft = now
                        show([i], f"{f['name']} {partial_str(f['arguments'], 'path') or ''}")  # listed early: gets its step number now; header "write_file x.html" (the arguments are still partial)
                        emit({"type": "draft", "step": shown[i]["step"], "text": text})
                if (tg := last_tg) and now - last_prog > 0.25:  # generating: live context use and speed
                    last_prog = now
                    emit({"type": "progress", "phase": "gen", "n_ctx": n_ctx,
                          "ctx": tg["cache_n"] + tg["prompt_n"] + tg["predicted_n"],
                          "gen": tm["predicted_n"] + tg["predicted_n"],  # tokens generated so far this run (cumulative)
                          "tps": round(1000 * tg["predicted_n"] / (tg["predicted_ms"] or 1), 1)})
                elif not local and now - last_prog > 0.25:  # no timings: the estimate of what has been written so far
                    last_prog = now
                    g = llm.estimate(a, len(content) + len(reasoning) + sum(len(p["function"]["arguments"]) for p in parts.values()))
                    emit({"type": "progress", "phase": "gen", "n_ctx": n_ctx, "ctx": n + g, "gen": tm["predicted_n"] + g, "tps": round(g / (now - t_call or 1), 1)})
            if cut:  # drop the half-written step (closing frees llama-server's slot); the next step answers
                await deltas.aclose()
                for item in shown.values():  # calls already listed on the page never ran
                    result(item, "skipped: answer requested")
                trace += items + list(shown.values())
                continue
            if last_tg is not None:
                for k in tm:
                    tm[k] += last_tg[k]  # llama-server's last chunk
            if usage:  # the provider's count; tok/s from the wall time of the call (it includes reading the prompt)
                used["prompt_tokens"] += usage["prompt"]
                used["completion_tokens"] += usage["completion"]
                used["cached_tokens"] += usage["cached"]
                tm["predicted_n"] += usage["completion"]
                tm["predicted_ms"] += 1000 * (time.monotonic() - t_call)
            emit({"type": "stats", **stats()})
            tool_calls = list(parts.values())
            msgs.append(
                {
                    "role": "assistant",
                    "content": content or None,
                    **({"tool_calls": tool_calls} if tool_calls else {}),
                    **({"reasoning_content": reasoning} if reasoning and local else {}),
                }
            )  # llama's template keeps reasoning; other servers may reject the field
            if not tool_calls:
                trace += [i for i in items if i["type"] != "content"]  # the answer itself is returned, not traced
                unread = ", ".join(sorted({norm(u) for u in URL.findall(content)} - read))  # a small model invents plausible URLs
                if unread and not (rejected or capped):  # one corrective turn (a capped one has no tools to read with)
                    rejected = msgs[-1]
                    note({"type": "tool", "text": f"the answer cites URLs not read in this chat, asking again: {unread}"})
                    msgs.append({"role": "user", "content": f"These URLs were not read in this chat: {unread}. Remove them or fetch them."})
                    continue
                if unread:
                    note({"type": "warn", "text": f"unverified source: {unread}"})
                if capped and not asked:  # the cap or the failure score ended the run, not the user
                    note({"type": "warn", "text": f"answered after {why}: claims may be unverified"})
                if chat and local:
                    await asyncio.to_thread(slot, "save", model, chat, log)
                return (
                    content,
                    trace,
                    stats(),
                    compact([m for m in msgs[start:-1] if m["role"] != "user" and m is not rejected]),
                )
            assert not capped, "model called a tool after the cap"
            show(list(parts))
            trace += items  # content next to tool calls is narration
            wrote = []  # this step's file changes: (path, its trace item, index of its tool message)
            for i, c in parts.items():
                item = shown[i]
                name = c["function"]["name"]
                RUN.get()["web"] |= is_web(name)
                step_note = lambda e, s=item["step"]: note(e | {"step": s})  # events of this call, for the page to attach to it
                item["text"] = f"{name} {c['function']['arguments'][:200]}"  # show() may have listed it with partial arguments
                log(f"> [{item['step']}/{max_calls or '-'}] {item['text']}")
                trace.append(item)
                raw = c["function"]["arguments"]
                salvaged = False  # a cut-off write_file whose whole lines are saved
                try:
                    args, bad = json.loads(raw), None
                except json.JSONDecodeError as e:  # a call cut off or malformed is the model's error to see, not the end of the run
                    c["function"]["arguments"] = "{}"  # in msgs and the replayed history: /apply-template 500s on broken JSON
                    args, bad = {}, (
                        f"ERROR: your {name} call was cut off at the {answer_tokens}-token output limit, so nothing ran. Make it smaller: for a big file, write_file a short skeleton with one <!-- SECTION: name --> marker per section, then fill each section with edit_file replacing its marker."
                        if finish == "length"
                        else f"ERROR: your {name} arguments are not valid JSON ({e}); nothing ran. Call it again with valid JSON."
                    )
                    if finish == "length" and name == "write_file" and (saved := salvage(raw)):
                        args, bad, salvaged = saved, None, True
                key = name, raw  # the original string, so repeated broken calls still count as repeats
                seen[key] = seen.get(key, 0) + 1  # loop guard: total count, however calls interleave
                if control["answer_now"]:  # pressed during this step's calls: the rest don't run, but each still needs its tool message
                    out = "skipped: answer requested"
                elif bad:
                    out = bad
                elif name == "web_search" and (sb := lim["search_budget"]) and searched >= sb:  # engines rate-limit a run that keeps searching
                    out = f"ERROR: search budget used up ({sb}): answer from what you have read"
                elif name == "web_search" and (su := lim["search_unread"]) and searches >= su:
                    out = f"ERROR: you searched {su} times without reading a page. Open 2-3 of the results you already have with fetch_page before searching again."
                elif (
                    seen[key] >= 3 and name != "command_output"
                ):  # not executed, but it still needs its tool message (polling a server is fine)
                    out = f"ERROR: you already made this exact call {seen[key]} times with no file changed in between. Do something different (for a failed edit: read the file fresh and copy an exact UNIQUE snippet), or write your final answer now."
                elif f := TOOLS.get(name):  # each tool bounds its own output (a clip here would cut read_file's paging hint)
                    wants = inspect.signature(f).parameters  # tools that may ask the user get emit; read_page gets the browser
                    kw = args | ({"emit": step_note} if "emit" in wants else {}) | ({"session": s} if "session" in wants else {})
                    try:  # sync tools (a search over all of C:/Projects) run in a thread: the page and Stop keep working
                        out = await (f(**kw) if inspect.iscoroutinefunction(f) else asyncio.to_thread(f, **kw))
                    except (AssertionError, OSError, TypeError, ValueError) as e:
                        out = f"ERROR: {e}"
                elif name == "browser_navigate" and (bad := file_outside(args.get("url", ""))):
                    out = bad
                elif (
                    name in cfg()["confirm_tools"]
                    and await guard.approve(
                        step_note,
                        f"{name}\n{json.dumps(args, indent=1, ensure_ascii=False)}",
                        {"once": "Allow", "deny": "Deny"},
                    )
                    == "deny"
                ):
                    out = guard.DENIED
                else:
                    try:  # a protocol error or request timeout is the model's to see; a dead process still raises
                        res = await s.call_tool(name, args)
                    except MCPError as e:
                        out = f"ERROR: {e.message}"
                    else:
                        out = clip(
                            "\n".join(
                                x.text if x.type == "text" else f"[{x.type} omitted]"
                                for x in res.content
                            )
                        )
                        if name.startswith("browser_") and name not in (
                            "browser_take_screenshot",
                            "browser_close",
                        ):
                            await update_live(s, out)
                        if name == "browser_navigate" and "### Error" not in out:  # navigate alone returns no content: the model would never read
                            out += "\n### Page text\n" + await TOOLS["read_page"](s, size=lim["page_chars"])
                if salvaged and out.startswith(("wrote", "appended")):
                    tail = "\n".join(args["content"].splitlines()[-15:])
                    out = f'CUT OFF at the {answer_tokens}-token output limit, but saved: {out}. Its last lines are:\n{tail}\nDo not re-read the file: its last lines are above. Continue exactly after the last line: write_file(path="{args["path"]}", append=true, content=<the rest>), at most about 400 lines per call.'
                failed = out.startswith("ERROR") or out == guard.DENIED or (name.startswith("browser_") and "### Error" in out)  # Playwright reports its errors as results
                searches = 0 if (name in ("read_page", "fetch_page") or "### Page text" in out) and not out.startswith("ERROR") else searches + (name == "web_search")
                searched += name == "web_search" and not out.startswith("ERROR")
                if name in ("write_file", "edit_file", "delete_file") and out.startswith(("wrote", "appended", "edited", "deleted", "CUT OFF")):
                    seen.clear()  # files changed: re-reading, re-running or re-opening the same thing is a fresh check, not a loop
                    wrote.append((local_path(args["path"]), item, len(msgs)))  # the tool message below lands at len(msgs); scored after the step's check
                else:
                    fails = fails + 1 if failed else max(fails - 1, 0)
                    forced |= 0 < lim["fail_limit"] <= fails
                if name in BROWSER_ACTIONS and not failed:
                    seen = {k: v for k, v in seen.items() if k[0] not in BROWSER_LOOKS}
                result(item, out)  # the page puts it under the call with that step
                msgs.append({"role": "tool", "tool_call_id": c["id"], "content": out})
            read |= read_urls(msgs[-1 - len(parts):])  # this step's assistant message and its results
            hit = [w for w in wrote if project and w[0].is_relative_to(WORKDIR.get())]
            if checked := hit and await shell.check(WORKDIR.get(), [w[0] for w in hit], note):
                _, item, k = hit[-1]  # once per step, not per edit: the result rides on its last write
                msgs[k]["content"] += "\n" + checked
                result(item, msgs[k]["content"])
            # writes are scored only now: a step whose check fails made no progress however many edits it had (+1 once), and undoing their -1s afterwards would break on the floor at 0
            fails = fails + 1 if checked and not checked.endswith(": exit 0") else max(fails - len(wrote), 0)
            forced |= 0 < lim["fail_limit"] <= fails
            emit(signals(fails, lim["fail_limit"], calls, max_calls, seen))


async def update_live(
    s, out
):  # screenshot for the UI only: never added to the model's messages
    if m := re.search(r"- Page URL: (\S+)", out):
        LIVE["url"] = m[1]
    # ponytail: Playwright also saves each shot to .playwright-mcp/ (a `filename` makes it return no image at all)
    res = await s.call_tool("browser_take_screenshot", {"type": "jpeg"})
    if img := next(
        (x for x in res.content if x.type == "image"), None
    ):  # none after a blocked or failed navigation: keep the last shot
        LIVE.update(v=LIVE["v"] + 1, img=base64.b64decode(img.data), mime=img.mime_type)
