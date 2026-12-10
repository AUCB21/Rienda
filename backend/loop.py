"""One task: the model call loop, its tool dispatch and the working context."""

import asyncio, contextlib, datetime, json, re, sys, time
from pathlib import Path
import config as C
import dispatch
import history
import llm
from llm import post, tokens
from config import RUN, WORKDIR, cfg, local_path
from referee import Referee
from tools import TOOLS, guard, shell
from config import is_web, tainted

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


def salvage(raw):  # write_file kwargs from a cut-off call: whole lines of content only, needs a complete path; None if no line is left
    if not (m := re.search(r'"path"\s*:\s*("(?:[^"\\]|\\.)*")', raw)) or (content := llm.partial_str(raw, "content")) is None:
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


NO_RUN = {"run_command", "stop_command", "command_output"}  # a research subagent only reads


def offered(n, f, lim, sub, worker):  # does this local tool reach the model? A subagent has no browser session, never nests, never remembers; a research one never writes or runs
    if n == "delegate":
        return not sub and lim["subagents"] > 0
    if n == "remember":
        return not sub and lim["generate_memory"]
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
    msgs, tools = first_msgs(project, history.turns(chat)), tool_list(c)
    exact = a["format"] == "llama" and ready
    probe = msgs if any(m["role"] == "user" for m in msgs) else msgs + [{"role": "user", "content": ""}]  # an empty chat has only the system prompt, and Qwen's template raises "No user query found"
    n = await asyncio.to_thread(llm.count, a, probe, tools, think) if exact else llm.estimate(a, llm.size(msgs, tools))
    limit = a["context"] and a["context"] - c["answer_tokens"]
    return {"n": n, "limit": limit, "n_ctx": a["context"], "exact": exact, "parts": budget_parts(msgs, len(msgs) + 1, tools, n)}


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


@contextlib.asynccontextmanager
async def reaping():  # the subagents of a run end with it (answer, error or Stop)
    subs = {}  # id -> its task
    try:
        yield subs
    finally:
        for t in subs.values():
            t.cancel()
        await asyncio.gather(*subs.values(), return_exceptions=True)


@guard.tool(
    "Run a subagent in the background with its own fresh context; returns at once and its report arrives later as a message. Without files it only reads and researches (web_search, fetch_page, files); with files it may edit only those, so give subagents disjoint files. It sees only `task`, so make it self-contained.",
    {"task": guard.STR, "files": {"type": "array", "items": guard.STR, "description": "only files it must CHANGE; omit for reading and research"}},
    ["task"],
)
async def delegate(task, emit, files=()):
    s = RUN.get()
    assert len(s["subs"]) < cfg()["subagents"], f"{cfg()['subagents']} subagents are already running: wait for a report"
    paths = [local_path(f) for f in files]
    n = min(set(range(1, 4)) - s["subs"].keys())
    forward = lambda e: e["type"] in ("confirm", "approval") and emit(e)  # only the user's decisions reach the page: an approval nobody sees would hang the subagent

    async def go():
        try:
            msg = f"[subagent {n} report]\n{(await run(task, s['think'], project=s['project'], chat=s['chat'], sub=n, files=paths or None, emit=forward, live=s['live']))[0][:8000]}"
        except Exception as e:  # not Stop's cancel: that ends the whole run
            msg = f"[subagent {n} failed: {e}]"
        s["control"]["inject"].append(msg)
        del s["subs"][n]

    s["subs"][n] = asyncio.create_task(go())
    return f"started subagent {n}. Do your own part now; when you answer, its report is awaited and shown to you first: never call tools just to wait."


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
    # client per run: closed with the run
    async with (
        llm.client(a) as cl,
        (contextlib.nullcontext(dispatch.Browser(live, 0)) if sub else dispatch.Browser(live, lim["page_chars"])) as browser,
        reaping() as subs,
    ):
        if chat and local and not sub:
            await asyncio.to_thread(slot, "restore", model, chat, log)
        msgs = first_msgs(project, past)
        msgs.append({"role": "user", "content": task})
        ref = Referee(lim, n_ctx // lim["tokens_per_call"] if lim["tokens_per_call"] else None, msgs, bool(project) and shell.green(project))  # None = no cap on tool calls
        title = next((c["title"] for c in history.chats() if c["id"] == chat), task)  # grants record which chat made them
        if not sub:  # a subagent shares its parent's (undo snapshots, web taint)
            RUN.set({"web": tainted(past), "checkpointed": set(), "chat": chat, "title": title[:80], "subs": subs, "control": control, "think": think, "project": project, "live": live})
        if not project:
            C.chat_dir(chat).mkdir(parents=True, exist_ok=True)
        WORKDIR.set(Path(project).resolve() if project else C.chat_dir(chat))
        emit({"type": "meta", "model": model, "n_ctx": n_ctx, "steps": ref.max_calls})  # metrics bar: model, context size, tool-call cap

        def note(
            e,
        ):  # what a tool shows while it works (checkpoint, diff, the user's approval decision) stays in the trace; the open card doesn't
            if e["type"] != "confirm":
                trace.append(e)
            emit(e)

        def result(item, out):  # a call's output under it on the page (a repeat replaces the text) and in the trace, cut
            item["out"] = out if len(out) <= TRACE_CHARS else out[:TRACE_CHARS] + f"\n[{len(out) - TRACE_CHARS} more chars]"
            emit({"type": "result", "step": item["step"], "text": item["out"]})

        dispatcher = dispatch.Dispatcher(note, browser, files)
        start = len(msgs)  # where this turn's own messages begin
        while True:
            while control["inject"]:  # messages the user sent mid-run via /api/steer
                m = control["inject"].pop(0)
                msgs.append({"role": "user", "content": m})
                note({"type": "inject", "text": m})
            if forcing := ref.force(control["answer_now"]):  # cap reached, too many failures or answer-now: one last turn without tools, so the run ends with an answer
                why, ask = forcing
                log(f"> {why}, asking for a final answer")
                emit(e := {"type": "tool", "text": f"{why}, asking for a final answer"})
                trace.append(e)
                msgs.append({"role": "user", "content": ask})
            step_tools = tool_list(lim, sub, bool(files))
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
            deltas = llm.stream(cl, a, msgs, step_tools, think, answer_tokens, ref.capped)  # sampling per mode: LAN and Remote send Settings' values; Local sends none (the launcher's server decides)
            st = await llm.step(deltas, a, n, tm, used, emit, ref.number, lambda: control["answer_now"] and not ref.capped)
            if st.cut:  # the next step answers
                for item in st.shown.values():  # calls already listed on the page never ran
                    result(item, "skipped: answer requested")
                trace += st.items + list(st.shown.values())
                continue
            content, items, parts, shown, finish = st.content, st.items, st.parts, st.shown, st.finish
            emit({"type": "stats", **stats()})
            msgs.append(st.msg)
            if not parts and (subs or control["inject"]):  # a report is due, or came in during this step: read it before answering
                if subs:
                    note({"type": "tool", "text": f"waiting for {len(subs)} subagents"})
                    await asyncio.wait(subs.values())
                continue
            if not parts:
                trace += [i for i in items if i["type"] != "content"]  # the answer itself is returned, not traced
                unread, retry = ref.answer(content, msgs[-1])
                if retry:  # one corrective turn
                    note({"type": "tool", "text": f"the answer cites URLs not read in this chat, asking again: {unread}"})
                    msgs.append({"role": "user", "content": f"These URLs were not read in this chat: {unread}. Remove them or fetch them."})
                    continue
                if unread:
                    note({"type": "warn", "text": f"unverified source: {unread}"})
                if ref.late:
                    note({"type": "warn", "text": f"answered after {ref.why}: claims may be unverified"})
                if chat and local and not sub:
                    await asyncio.to_thread(slot, "save", model, chat, log)
                return (
                    content,
                    trace,
                    stats(),
                    compact([m for m in msgs[start:-1] if m["role"] != "user" and m is not ref.rejected]),
                )
            assert not ref.capped, "model called a tool after the cap"
            st.show(list(parts))
            trace += items  # content next to tool calls is narration
            wrote = []  # this step's file changes: (path, its trace item, index of its tool message)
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
                if o.wrote:
                    wrote.append((local_path(args["path"]), item, len(msgs)))  # the tool message below lands at len(msgs); scored after the step's check
                result(item, out)  # the page puts it under the call with that step
                msgs.append({"role": "tool", "tool_call_id": c["id"], "content": out})
            ref.learned(msgs[-1 - len(parts):])  # this step's assistant message and its results
            hit = [w for w in wrote if project and w[0].is_relative_to(WORKDIR.get()) and not w[0].is_relative_to(WORKDIR.get() / ".rienda")]  # .rienda/out is scratch, not the project
            if checked := hit and await shell.check(WORKDIR.get(), [w[0] for w in hit], note):
                _, item, k = hit[-1]  # once per step, not per edit: the result rides on its last write
                msgs[k]["content"] += "\n" + checked
                result(item, msgs[k]["content"])
            ref.checked(checked, len(wrote))
            emit(ref.signals())
