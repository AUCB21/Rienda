"""One task: the model call loop, its tool dispatch and the working context."""

import asyncio, contextlib, copy, datetime, itertools, json, os, re, sys, time
from pathlib import Path
import config as C
import dispatch
import history
import llm
import runs
from llm import post, tokens
from config import RUN, WORKDIR, cfg, local_path
from referee import CALL, Referee
from tools import TOOLS, guard, shell
from config import is_web

TRACE_CHARS = 4000  # of each tool result, shown under its call in the page and kept in the chat's trace
# Context knobs. Prompt size is counted exactly by llama-server (/apply-template + /tokenize); the prompt may use n_ctx - cfg()['answer_tokens'].
# Over that: old tool results are elided first, then the older middle of the chat is summarized.
KEEP_TAIL = 6  # recent messages kept verbatim by compaction
HOT = {}  # chat id -> (turns saved after its last run, project, model, that run's final msgs as sent, its last prompt tokens): the next turn continues from them, an exact prefix of what the server cached. Newest slots_keep chats only: older ones are out of its cache


def system_prompt(
    project=None,
    c=None,
):  # memory and AGENT.md are read per run, so hand edits apply to the next question
    c = cfg() if c is None else c
    today = datetime.date.today()  # a date, not a time: changes the cached prompt prefix once a day, like memory edits
    parts = [c["system_prompt"], f"\n\nToday is {today} ({today:%A})."]
    if c["instructions"].strip():
        parts.append(f"\n\nThe user's instructions:\n{c['instructions']}")
    if c["use_memory"]:
        try:
            mem = C.MEMORY.read_text("utf-8")
        except FileNotFoundError:
            mem = ""
        if mem.strip():
            parts.append(f"\n\nWhat you remember about the user (from earlier chats):\n{mem}")
        try:
            if C.MEMORY_NOTES.stat().st_size:
                parts.append("\nYou also have longer notes searchable via recall.")
        except OSError:
            pass
    if project:
        notes = Path(project) / "AGENT.md"
        try:
            agent_md = notes.read_text("utf-8")
        except FileNotFoundError:
            agent_md = None
        parts.append(
            f"\n\nCurrent project: {project} (your workspace: relative paths and run_command's default cwd). A line `check: <command>` in AGENT.md (e.g. check: npx tsc --noEmit) runs after each step that edits files and shows you its output: add one when you write AGENT.md. "
            + (
                f"Its AGENT.md (your notes, keep them current):\n{agent_md}"
                if agent_md is not None
                else "It has no AGENT.md yet: once you know how to run and test it, write one with those notes."
            )
        )
    return "".join(parts)


def _msg_len(m):
    return len(json.dumps(m, ensure_ascii=False))


def cut_trace(out):  # a tool result as shown under its call and kept in the trace
    return out if len(out) <= TRACE_CHARS else out[:TRACE_CHARS] + f"\n[{len(out) - TRACE_CHARS} more chars]"


def budget_parts(msgs, start, tools, n, *, _lens=None, _tools_len=None):  # n split by each part's share of characters; start: where this turn's messages begin (after its task)
    lens = _lens if _lens is not None else [_msg_len(m) for m in msgs]
    tools_len = _tools_len if _tools_len is not None else len(json.dumps(tools))
    sys_sz = (lens[0] if lens else 0) + tools_len
    earlier = sum(lens[1 : start - 1])
    user_sz = tool_sz = asst_sz = 0
    for i in range(max(start - 1, 0), len(msgs)):
        role = msgs[i]["role"]
        sz = lens[i]
        if role == "user":
            user_sz += sz
        elif role == "tool":
            tool_sz += sz
        elif role == "assistant":
            asst_sz += sz
    raw = {"System & tools": sys_sz, "Earlier turns": earlier, "Task": user_sz, "Tool results": tool_sz, "Agent": asst_sz}
    total = sum(raw.values())
    parts = {k: round(n * v / total) for k, v in raw.items()}
    parts["System & tools"] += n - sum(parts.values())  # rounding remainder
    return parts


NOTES_TOKENS = 2048
NOTES_ASK = "Your context is getting full: the tool outputs above are about to be removed. Reply now with text only, no tool call: notes of the facts in them that the task still needs. Exact values, names, paths, line numbers and code, the files you changed and what the runs showed, and which files or pages you already read. Only what the outputs above show: never write a value you have not seen; name what is still unread as unread. The user's messages stay: do not restate, interpret or plan the task."


def trim_history(msgs, over, tokens=tokens):  # oldest tool results get replaced by a marker until `over` tokens are saved (tokens: how a text is counted)
    if over <= 0:
        return
    tools = [m for m in msgs if m["role"] == "tool"][:-1]  # never elide the newest result
    if not tools:
        return
    calls = {
        c["id"]: c["function"] for m in msgs for c in m.get("tool_calls", ())
    }  # the marker names the call whose output goes
    generic_marker = "[ELIDED: old tool output removed to fit context]"
    generic_tok = None
    for m in tools:
        if over <= 0:
            break
        f = calls.get(m.get("tool_call_id"))
        if f:
            marker = f"[ELIDED: output of {f['name']} {f['arguments'][:100]} removed to fit context; call it again if needed]"
            if m["content"] == marker:
                continue  # already elided on an earlier step: skip redundant token calls
            over -= tokens(m["content"]) - tokens(marker)
        else:
            marker = generic_marker
            if m["content"] == marker:
                continue
            if generic_tok is None:
                generic_tok = tokens(generic_marker)
            over -= tokens(m["content"]) - generic_tok
        m["content"] = marker


_SALVAGE_PATH = re.compile(r'"path"\s*:\s*("(?:[^"\\]|\\.)*")')
_SALVAGE_APPEND = re.compile(r'"append"\s*:\s*(true|false)\b')


def salvage(raw):  # write_file kwargs from a cut-off call: whole lines of content only, needs a complete path; None if no line is left
    if not (m := _SALVAGE_PATH.search(raw)) or (content := llm.partial_str(raw, "content")) is None:
        return None
    content = content[: content.rfind("\n") + 1]
    if not content:
        return None
    pos = raw.find('"content"')
    a = _SALVAGE_APPEND.search(raw, 0, pos) if pos >= 0 else None  # before content only: one inside the text isn't the flag
    return {"path": json.loads(m[1]), "content": content, "append": bool(a) and a[1] == "true"}


def replay(
    past,
    keep_reasoning=True,
):  # earlier Q&A of a chat as messages: question, the turn's saved tool messages (if any), answer
    def clean(m):
        return m if keep_reasoning or "reasoning_content" not in m else {k: v for k, v in m.items() if k != "reasoning_content"}

    return [
        m
        for qa in past
        for m in [
            {"role": "user", "content": qa["question"]},
            *(clean(x) for x in qa.get("msgs", [])),
            {"role": "assistant", "content": qa["answer"]},
        ]
    ]


def first_msgs(project, past, c=None, keep_reasoning=True):  # what a run starts from, before its task: the system prompt and the earlier turns with their saved tool calls and results
    return [{"role": "system", "content": system_prompt(project, c)}] + replay(past, keep_reasoning=keep_reasoning)


NO_RUN = frozenset(("run_command", "stop_command", "command_output"))  # a research subagent only reads


def offered(n, f, lim, sub, worker):  # does this local tool reach the model? A subagent has no browser session, never nests, never remembers or asks the user; a research one never writes or runs
    if n in ("spawn_subagent", "kill_subagent"):
        return not sub and lim["subagents"] > 0
    if n == "remember":
        return not sub and lim["generate_memory"]
    if n == "ask_question":
        return not sub
    return not sub or (n != "read_page" and (worker or not (f.writes or n in NO_RUN)))


def tool_list(lim, sub=None, worker=False):  # the schemas a model call carries: the browser tools it may see (a subagent: none), then ours
    tools = [] if sub else [t for t in dispatch.MCP_TOOLS if lim["all_browser_tools"] or t["function"]["name"] in dispatch.BROWSER_TOOLS]
    assert sub or tools, "MCP server exposed no tools"
    return tools + [f.schema for n, f in TOOLS.items() if offered(n, f, lim, sub, worker)]


async def next_budget(chat, project, think, ready):  # the budget event the next run would start with, from this chat's saved turns and no provider call. ready: Local's server is up
    assert project is None or local_path(project).is_dir(), f"no such project folder: {project}"  # as run() checks: first_msgs reads its AGENT.md
    await dispatch.cached_schemas()
    c = cfg()
    a = llm.known(c, ready)
    exact = a["format"] == "llama" and ready
    if c["mode"] == "local":
        c["subagents"] = llm.slots() - 1 if ready else 0
    msgs, tools = first_msgs(project, history.turns(chat), c), tool_list(c)
    msg_lens = [_msg_len(m) for m in msgs]
    tools_len = len(json.dumps(tools))
    if exact:
        probe = msgs if any(m["role"] == "user" for m in msgs) else msgs + [{"role": "user", "content": ""}]  # an empty chat has only the system prompt, and Qwen's template raises "No user query found"
        n = await asyncio.to_thread(llm.count, a, probe, tools, think)
    else:
        n = llm.estimate(a, sum(msg_lens) + tools_len)
    limit = a["context"] and a["context"] - c["answer_tokens"]
    return {"n": n, "limit": limit, "n_ctx": a["context"], "exact": exact, "parts": budget_parts(msgs, len(msgs) + 1, tools, n, _lens=msg_lens, _tools_len=tools_len)}


def compaction_span(msgs, lo, keep_tail):  # (lo, hi) of msgs to summarize, before the kept tail; None if nothing
    hi = len(msgs) - keep_tail
    while hi > lo and msgs[hi]["role"] == "tool":  # don't cut inside an assistant(tool_calls) + results group
        hi -= 1
    return (lo, hi) if hi > lo else None


SUMMARIZE_PROMPT = "Summarize the assistant's work so far: what was searched/read/run, key findings WITH source URLs, decisions, current state, and what is left. Keep the list of steps already done and the files written so far (with paths). Be concise and factual; no preamble."


async def summarize(cl, a, text, **kw):  # one non-streaming summary call through the run's client (the SDK's 600 s timeout covers a long one: generation ~38 t/s)
    return await llm.complete(cl, a, [{"role": "system", "content": SUMMARIZE_PROMPT}, {"role": "user", "content": text}], **kw)


async def compact_context(cl, a, msgs, emit, lo, answer_tokens=None):  # summarize msgs[lo:hi] (this turn's older work) into one message, like auto-compact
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
            "content": "[Earlier work was compacted to save context]\n" + await summarize(cl, a, text, max_tokens=cfg()["answer_tokens"] if answer_tokens is None else answer_tokens),
        }
    ]
    return msgs


@contextlib.asynccontextmanager
async def reaping(chat):  # the subagents of a run end with it (answer, error or Stop)
    try:
        yield
    finally:
        for t in (ts := sub_tasks(chat)):
            t.cancel()
        await asyncio.gather(*ts, return_exceptions=True)


def sub_tasks(chat):
    return [s["t"] for s in runs.SUBS.values() if s["chat"] == chat]


@guard.tool(
    "Run a subagent in the background with its own fresh context; returns at once and its report arrives later as a message. Without files it only reads and researches (web_search, fetch_page, files); with files it may change only those, and nobody else may until it ends. It sees only `task`, so make it self-contained.",
    {"task": guard.STR, "files": {"type": "array", "items": guard.STR, "description": "files or folders it must CHANGE; omit for reading and research"}},
    ["task"],
)
async def spawn_subagent(task, emit, files=()):
    s = RUN.get()
    cap = s["cap"]
    assert len(sub_tasks(s["chat"])) < cap, f"{cap} subagents are already running: wait for a report"
    assert cfg()["mode"] != "local" or max(len(runs.RUNS), 1) + len(runs.SUBS) <= cap, "no free model slot: other chats are using them"
    paths = [local_path(f) for f in files]
    taken = [g for o in runs.SUBS.values() for g in o["files"]]
    for f in paths:
        assert not any(f.is_relative_to(g) or g.is_relative_to(f) for g in taken), f"subagents share same file simultaneously: {f.as_posix()}"
    n = next(i for i in itertools.count(1) if i not in runs.SUBS)
    names = lambda ps: ", ".join(p.as_posix() for p in ps)
    brief = task + (f"\n\nYou may only change: {names(paths)}" if paths else "") + (f"\n\nOther subagents are changing these, leave them alone: {names(taken)}" if taken else "")
    forward = lambda e: e["type"] in ("confirm", "approval") and emit(e)  # only the user's decisions reach the page: an approval nobody sees would hang the subagent

    async def go():
        try:
            msg = f"[subagent {n} report]\n{(await run(brief, s['think'], project=s['project'], chat=s['chat'], sub=n, files=paths or None, emit=forward, live=s['live']))[0][:8000]}"
        except Exception as e:  # not a kill: that is a CancelledError
            msg = f"[subagent {n} failed: {e}]"
        s["control"]["inject"].append(msg)

    t = asyncio.create_task(go())
    runs.SUBS[n] = {"chat": s["chat"], "task": task, "files": paths, "control": s["control"], "t": t}
    t.add_done_callback(lambda _: runs.SUBS.pop(n))  # killed before its first step too
    return f"started subagent {n}. Do your own part now; when you answer, its report is awaited and shown to you first: never call tools just to wait."


@guard.tool("Stop a subagent you started. Its work so far stays, it sends no report.", {"id": {"type": "integer"}}, ["id"])
async def kill_subagent(id):
    assert id in runs.SUBS and runs.SUBS[id]["chat"] == RUN.get()["chat"], f"no subagent {id}"
    t = runs.SUBS[id]["t"]
    runs.kill_sub(id)
    await asyncio.wait([t])  # its files are free when this returns
    return f"subagent {id} killed"


def slot(action, model, chat, log, keep=None):  # llama-server's prompt cache <-> C.SLOTS, so a restart doesn't re-read the chat; a miss only costs speed
    name = f"{model}__{chat}.bin"
    if action == "restore" and not (C.SLOTS / name).exists():
        return
    try:
        post(f"/slots/0?action={action}", {"filename": name})
        if action == "save":
            keep = cfg()["slots_keep"] if keep is None else keep
            with os.scandir(C.SLOTS) as it:
                bins = [(e.stat().st_mtime, e.path) for e in it if e.name.endswith(".bin")]
            if len(bins) > keep:
                bins.sort()
                for _, path in bins[:-keep]:
                    os.unlink(path)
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
    live=None,  # the dict this run's browser puts its latest screenshot in (the chat's, see runs.live)
    control=None,  # {"inject": [user messages to add mid-run], "answer_now": stop tool-calling and answer}; see /api/steer
    sub=None,  # None = the chat's own run; a subagent's id (1..3): no browser, shares the parent's RUN
    files=None,  # a worker subagent's files; None = research only
):
    control = control if control is not None else {"inject": [], "answer_now": False}
    live = live if live is not None else dispatch.new_live()
    t0, tm, trace = (
        time.monotonic(),
        dict.fromkeys(("prompt_n", "prompt_ms", "predicted_n", "predicted_ms"), 0),
        [],
    )
    lim = cfg()  # per run: the limits (settings of the active mode)
    a = llm.active(lim)  # per run too: the provider, the model and its context window (Local: asks llama-server)
    local = a["format"] == "llama"  # slots, /props and exact counting are Local's
    if local:
        lim["subagents"] = llm.slots() - 1  # the launcher decides; one slot = the model never sees the subagent tools
    slots = local and not a["strata"]  # Strata has no slots
    n_ctx, model = a["context"], a["model"]
    answer_tokens = lim["answer_tokens"]  # the cap on one reply and the room kept free in n_ctx for it
    assert n_ctx > answer_tokens, f"n_ctx {n_ctx} leaves no room for a prompt (need > {answer_tokens})"
    used = dict.fromkeys(("prompt_tokens", "completion_tokens", "cached_tokens"), 0)  # outside Local: what the provider's usage reported, summed over the run
    budget = None  # the newest context-budget event, saved in stats
    stats = lambda: {
        "model": model,
        "forced": ref.why,  # what forced the answer (cap, failures, Answer now): the turn's outcome is "forced" when set
        "prompt_tps": round(1000 * tm["prompt_n"] / (tm["prompt_ms"] or 1), 1) if local else None,  # None: a provider doesn't report it, not 0
        "gen_tps": round(1000 * tm["predicted_n"] / (tm["predicted_ms"] or 1), 1),
        "seconds": round(time.monotonic() - t0),
        "budget": budget,
    } | ({} if local else used)
    assert task.strip(), "empty task"
    assert project is None or local_path(project).is_dir(), (
        f"no such project folder: {project}"
    )
    # client per run: closed with the run. Playwright MCP starts lazily when MCP_TOOLS is already known (0ms on non-browser runs)
    async with (
        llm.client(a) as cl,
        (contextlib.nullcontext(dispatch.Browser(live, 0)) if sub else dispatch.Browser(live, lim["page_chars"], lazy=bool(dispatch.MCP_TOOLS))) as browser,
        contextlib.nullcontext() if sub else reaping(chat),
    ):
        if chat and slots and not sub:
            await asyncio.to_thread(slot, "restore", model, chat, log)
        hot = HOT.get(chat) if chat is not None and not sub else None
        # ponytail: full earlier turns only while under 3/4 of the limit; past that, trimming would soon break the cached prefix anyway, so the compacted replay costs nothing extra
        msgs = copy.deepcopy(hot[3]) if hot and hot[:3] == (len(past), project, model) and hot[4] <= (n_ctx - answer_tokens) * 3 // 4 else first_msgs(project, past, lim, keep_reasoning=local)  # deep copy: run mutates messages in place (trim_history), a failed run must leave HOT intact
        msgs.append({"role": "user", "content": task})
        ref = Referee(lim, n_ctx // lim["tokens_per_call"] if lim["tokens_per_call"] else None, msgs, bool(project) and shell.green(project))  # None = no cap on tool calls
        if not sub:  # a subagent shares its parent's (undo snapshots, web taint, approval count)
            title = (history.chat_title(chat) if chat is not None else None) or task  # grants record which chat made them
            past_asks = sum(1 for t in past for e in t.get("trace", []) if e.get("type") == "approval" and not e.get("question"))
            RUN.set({"web": history.web(chat), "checkpointed": set(), "chat": chat, "title": title[:80], "cap": lim["subagents"], "control": control, "think": think, "project": project, "live": live, "asks": past_asks})
        if not project:
            C.chat_dir(chat).mkdir(parents=True, exist_ok=True)
        WORKDIR.set(Path(project).resolve() if project else C.chat_dir(chat))
        emit({"type": "meta", "model": model, "n_ctx": n_ctx, "steps": ref.max_calls})  # metrics bar: model, context size, tool-call cap

        def note(
            e,
        ):  # what a tool shows while it works (checkpoint, diff, the user's approval decision) stays in the trace; the open card and live drafts don't
            if e["type"] not in ("confirm", "draft"):
                trace.append(e)
            emit(e)

        def result(item, out):  # a call's output under it on the page (a repeat replaces the text) and in the trace, cut
            item["out"] = cut_trace(out)
            emit({"type": "result", "step": item["step"], "text": item["out"]})

        dispatcher = dispatch.Dispatcher(note, browser, files, lim["confirm_tools"])
        step_tools = tool_list(lim, sub, bool(files))  # invariant for the run: computed and measured once
        tools_len = len(json.dumps(step_tools))
        limit = n_ctx - answer_tokens
        msg_lens = [_msg_len(m) for m in msgs]

        def add_msg(m):
            msgs.append(m)
            msg_lens.append(_msg_len(m))

        async def measure():
            return await asyncio.to_thread(llm.count, a, msgs, step_tools, think, ref.capped) if local else llm.estimate(a, sum(msg_lens) + tools_len)

        full = limit // 2 if local else limit  # a small model gets lost in a full context: clean it from half
        clean_at = full
        start = len(msgs)  # where this turn's own messages begin
        while True:
            while control["inject"]:  # messages the user sent mid-run via /api/steer
                batch = list(control["inject"])
                control["inject"].clear()
                ref.moved()
                for m in batch:
                    add_msg({"role": "user", "content": m})
                    note({"type": "inject", "text": m})
            if forcing := ref.force(control["answer_now"]):  # cap reached, too many failures or answer-now: one last turn without tools, so the run ends with an answer
                why, ask = forcing
                log(f"> {why}, asking for a final answer")
                if not (ref.stuck or ref.fakes):
                    note({"type": "tool", "text": f"{why}, asking for a final answer"})
                add_msg({"role": "user", "content": ask})
            n = await measure()
            if n > (limit if ref.capped else clean_at):  # the final answer keeps all that fits
                notes = ""
                if local and n <= limit and not ref.capped and any(not m["content"].startswith("[ELIDED") for m in [m for m in msgs if m["role"] == "tool"][:-1]):  # there is output to remove: the model writes down what it needs while it still sees everything; asked at the end, so the server's cached prompt holds
                    note({"type": "tool", "text": "context half full: noting what is needed from the old outputs before removing them"})
                    msgs.append({"role": "user", "content": NOTES_ASK})
                    n = await asyncio.to_thread(llm.count, a, msgs, step_tools, False, True)
                    ds = llm.stream(cl, a, msgs, step_tools, False, NOTES_TOKENS, True, c=lim)  # tools off, and no thinking: it would eat the notes' tokens
                    st = await llm.step(ds, a, n, tm, used, lambda e: e["type"] == "progress" and emit(e), lambda: 0, lambda: control["answer_now"])
                    msgs.pop()
                    if st.cut:  # Answer now: straight to the answer, nothing removed
                        continue
                    notes = CALL.split(st.content)[0].strip()  # a call written as text did not run: it is no note
                    log(f"> notes before cleaning: {notes or 'none, so less is removed'}")
                await asyncio.to_thread(trim_history, msgs, n - (full // 3 if notes else limit * 3 // 4), lambda t: llm.text_tokens(a, t))  # only with notes can most of it go; without, down to 3/4. Not just under: a trim rewrites the prompt's middle (the server re-reads what follows), so leave room for many steps
                if notes:
                    msgs.append({"role": "user", "content": f"[Old tool outputs were removed to free context. The facts you noted from them]\n{notes}\n[Go on with the user's last request, exactly as they wrote it. Do not read again what the notes already answer.]"})
                msg_lens[:] = [_msg_len(m) for m in msgs]
                before, n = n, await measure()
                clean_at = min(limit, max(full, n + full // 3))  # what is left may be over it (no tool output to remove): never clean again on every step
                if local and n < before:
                    ref.cleaned()
            if n > limit:
                msgs[:] = await compact_context(cl, a, msgs, emit, start, answer_tokens)
                msg_lens[:] = [_msg_len(m) for m in msgs]
                n = await measure()
            assert n <= limit, f"prompt is {n} tokens, over the {limit}-token limit (n_ctx {n_ctx}) even after eliding old tool results and compacting"
            emit(budget := {"type": "budget", "n": n, "limit": limit, "n_ctx": n_ctx, "exact": local, "parts": budget_parts(msgs, start, step_tools, n, _lens=msg_lens, _tools_len=tools_len)})  # n/limit: how close to auto-compact; the last one is saved with the turn's stats
            emit({"type": "step"})
            req_chars = sum(msg_lens) + (tools_len if local or not ref.capped else 2)
            deltas = llm.stream(cl, a, msgs, step_tools, think, answer_tokens, ref.capped, c=lim, chars=req_chars)  # sampling per mode: LAN and Remote send Settings' values; Local sends none (the launcher's server decides)
            st = await llm.step(deltas, a, n, tm, used, emit, ref.number, lambda: control["answer_now"] and not ref.capped)
            if st.cut:  # the next step answers
                for item in st.shown.values():  # calls already listed on the page never ran
                    result(item, "skipped: answer requested")
                trace += st.items + list(st.shown.values())
                continue
            content, items, parts, shown, finish = st.content, st.items, st.parts, st.shown, st.finish
            emit({"type": "stats", **stats()})
            asst_idx = len(msgs)
            add_msg(st.msg)
            subs = [] if sub else sub_tasks(chat)
            if not parts and (subs or control["inject"]):  # a report is due, or came in during this step: read it before answering
                if subs:
                    note({"type": "tool", "text": f"waiting for {len(subs)} subagents"})
                    await asyncio.wait(subs)
                continue
            if not parts and ref.fake(content):
                del msgs[-2:], msg_lens[-2:]  # and the request, asked again above: with its reply in sight the model repeats it
                log("> the answer was a tool call as text, asking again")
                continue
            if not parts:
                trace += [i for i in items if i["type"] != "content"]  # the answer itself is returned, not traced
                unread, retry = ref.answer(content, msgs[-1])
                if retry:  # one corrective turn
                    note({"type": "tool", "text": f"the answer cites URLs not read in this chat, asking again: {unread}"})
                    add_msg({"role": "user", "content": f"These URLs were not read in this chat: {unread}. Remove them or fetch them."})
                    continue
                if back := ref.unverified():
                    note({"type": "tool", "text": f"{back[0]}, asking again"})
                    add_msg({"role": "user", "content": back[1]})
                    continue
                if ref.red and lim["verified_ending"] and not ref.capped:
                    note({"type": "warn", "text": "answered with the project's check failing"})
                elif ref.unrun and lim["verified_ending"]:
                    note({"type": "warn", "text": "answered without running the code after the last edit"})
                if unread:
                    note({"type": "warn", "text": f"unverified source: {unread}"})
                if ref.late:
                    note({"type": "warn", "text": f"answered after {ref.why}: claims may be unverified"})
                if chat is not None and not sub:
                    HOT.pop(chat, None)  # re-inserted last = newest
                    HOT[chat] = (len(past) + 1, project, model, msgs, budget["n"])  # model: a switched provider never saw these messages
                    while len(HOT) > lim["slots_keep"]:
                        del HOT[next(iter(HOT))]
                if chat and slots and not sub:
                    await asyncio.to_thread(slot, "save", model, chat, log, lim["slots_keep"])
                return (
                    content,
                    trace,
                    stats(),
                    [copy.deepcopy(m) for m in msgs[start:-1] if m["role"] != "user" and m is not ref.rejected],
                )
            assert not ref.capped, "model called a tool after the cap"
            st.show(list(parts))
            trace += items  # content next to tool calls is narration
            wrote = []  # this step's file changes: (path, its trace item, index of its tool message)
            mutated_asst = False
            for i, c in parts.items():
                item = shown[i]
                name = c["function"]["name"]
                RUN.get()["web"] |= is_web(name)
                item["text"] = f"{name} {c['function']['arguments'][:200]}"  # show() may have listed it with partial arguments
                log(f"> [{item['step']}/{ref.max_calls or '-'}] {item['text']}")
                trace.append(item)
                raw = c["function"]["arguments"]
                salvaged = False  # a cut-off write_file whose whole lines are saved
                try:
                    args, bad = json.loads(raw), None
                except json.JSONDecodeError as e:  # a call cut off or malformed is the model's error to see, not the end of the run
                    c["function"]["arguments"] = "{}"  # in msgs and the replayed history: /apply-template 500s on broken JSON
                    mutated_asst = True
                    args, bad = {}, (
                        f"ERROR: your {name} call was cut off at the {answer_tokens}-token output limit, so nothing ran. Make it smaller: for a big file, write_file a short skeleton with one <!-- SECTION: name --> marker per section, then fill each section with edit_file replacing its marker."
                        if finish == "length"
                        else f"ERROR: your {name} arguments are not valid JSON ({e}); nothing ran. Call it again with valid JSON."
                    )
                    if finish == "length" and name == "write_file" and (saved := salvage(raw)):
                        args, bad, salvaged = saved, None, True
                o = ref.refuse(name, raw, bad, control["answer_now"]) or await dispatcher.call(name, args, item["step"])  # a refusal still needs its tool message
                out = o.text
                if salvaged and o.wrote:
                    tail = "\n".join(args["content"].splitlines()[-15:])
                    out = f'CUT OFF at the {answer_tokens}-token output limit, but saved: {out}. Its last lines are:\n{tail}\nDo not re-read the file: its last lines are above. Continue exactly after the last line: write_file(path="{args["path"]}", append=true, content=<the rest>), at most about 400 lines per call.'
                ref.scored(name, o)
                ref.ran(name, args, o)
                if o.wrote:
                    wrote.append((local_path(args["path"]), item, len(msgs)))  # the tool message below lands at len(msgs); scored after the step's check
                result(item, out)  # the page puts it under the call with that step
                add_msg({"role": "tool", "tool_call_id": c["id"], "content": out})
            if mutated_asst:
                msg_lens[asst_idx] = _msg_len(msgs[asst_idx])
            ref.learned(msgs[-1 - len(parts):])  # this step's assistant message and its results
            hit = [w for w in wrote if project and w[0].is_relative_to(WORKDIR.get()) and not w[0].is_relative_to(WORKDIR.get() / ".rienda")]  # .rienda/out is scratch, not the project
            if checked := hit and await shell.check(WORKDIR.get(), [w[0] for w in hit], note):
                _, item, k = hit[-1]  # once per step, not per edit: the result rides on its last write
                msgs[k]["content"] += "\n" + checked
                msg_lens[k] = _msg_len(msgs[k])
                result(item, msgs[k]["content"])
            ref.edited([w[0] for w in hit], checked, hit and shell.check_command(WORKDIR.get()))
            ref.checked(checked, len(wrote))
            emit(ref.signals())
            if not control["answer_now"] and (steer := ref.redirect()):
                log(f"> redirected: {steer}")
                add_msg({"role": "user", "content": steer})
