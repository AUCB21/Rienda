"""CLI bridge for external agents to drive Rienda's own tools and record lossless traces in agent.db.

usage:
  .venv/Scripts/python backend/trace_cli.py tools
  .venv/Scripts/python backend/trace_cli.py begin --task "..." [--project PATH] [--chat ID] --model NAME [--db PATH] [--trust]
  .venv/Scripts/python backend/trace_cli.py call SESSION TOOL [--args JSON | --args-file PATH] [--thought TEXT] [--narration TEXT] [--reply TEXT | --reply-file PATH]
  .venv/Scripts/python backend/trace_cli.py finish SESSION (--answer TEXT | --answer-file PATH) [--thought TEXT] [--outcome done|forced]
  .venv/Scripts/python backend/trace_cli.py export [--db PATH] [--out PATH] [--model SUBSTR] [--min-rating N] [--per-turn]   (claude rows only with --model claude)
  .venv/Scripts/python backend/trace_cli.py rate TURN -1|0|1 [--db PATH]
"""

import argparse, asyncio, json, secrets, sys, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import config as C
import dispatch, history, loop
from tools import TOOLS, guard

SESSIONS = C.ETC / "trace_sessions"


def _use_db(db_path):
    if not db_path:
        return
    target = Path(db_path).resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    if history.conn is not None and Path(C.DB).resolve() != target:
        history.conn.close()
        history.conn = None
    C.DB = target


def _session_path(sid):
    return SESSIONS / f"{sid}.json"


def _load(sid):
    p = _session_path(sid)
    assert p.is_file(), f"unknown session: {sid}"
    return json.loads(p.read_text("utf-8"))


def _save(sid, data):
    SESSIONS.mkdir(parents=True, exist_ok=True)
    _session_path(sid).write_text(json.dumps(data, ensure_ascii=False, indent=2), "utf-8")


def cmd_tools(_args):
    out = [f.schema for f in TOOLS.values()]
    print(json.dumps(out, ensure_ascii=False, indent=2))


def cmd_begin(args):
    _use_db(args.db)
    project = str(Path(args.project).resolve()) if args.project else None
    assert project is None or Path(project).is_dir(), f"no such project folder: {args.project}"
    chat = args.chat or history.next_chat()
    sid = secrets.token_hex(6)
    data = {
        "id": sid,
        "chat": chat,
        "project": project,
        "task": args.task,
        "model": args.model,
        "db": str(Path(args.db).resolve()) if args.db else None,
        "trust": bool(args.trust),
        "started": time.time(),
        "step": 0,
        "web": False,
        "checkpointed": [],
        "msgs": [],
        "trace": [],
    }
    _save(sid, data)
    print(json.dumps({"session": sid, "chat": chat, "project": project, "model": args.model, "db": data["db"] or str(C.DB)}, ensure_ascii=False))


async def _run_call(data, tool_name, tool_args, thought, narration, reply=None):
    chat = data["chat"]
    project = data["project"]
    if not project:
        C.chat_dir(chat).mkdir(parents=True, exist_ok=True)
    C.WORKDIR.set(Path(project).resolve() if project else C.chat_dir(chat))

    past = history.turns(chat)
    title = (history.chat_title(chat) if past else None) or data["task"]
    live = dispatch.new_live()
    run_state = {
        "web": bool(data["web"]) or history.web(chat),
        "checkpointed": set(data["checkpointed"]),
        "chat": chat,
        "title": title[:80],
        "subs": {},
        "control": {"inject": [], "answer_now": False},
        "think": True,
        "project": project,
        "live": live,
    }
    C.RUN.set(run_state)

    step = data["step"] + 1
    call_id = f"cli_{data['id']}_{step}"
    args_json = json.dumps(tool_args, ensure_ascii=False)
    trace = data["trace"]

    if thought:
        trace.append({"type": "reasoning", "text": thought})
    if narration:
        trace.append({"type": "content", "text": narration})

    item = {"type": "tool", "step": step, "text": f"{tool_name} {args_json[:200]}"}
    trace.append(item)

    def note(e):
        if e["type"] == "confirm":
            fut, opts = guard.PENDING[e["id"]]
            if e.get("question"):
                ans = (reply if reply is not None else (input(f"\n[ask_question] {e['text']}\nReply: ") if sys.stdin.isatty() else "")).strip()
                assert ans, "pass --reply or --reply-file when calling ask_question"
                if not fut.done():
                    fut.set_result(ans)
                return
            choice = ("once" if "once" in opts else next(iter(opts))) if data["trust"] else "deny"
            if not fut.done():
                fut.set_result(choice)
            return
        if e["type"] != "draft":  # live output: the result has it whole
            trace.append(e)

    page_chars = C.cfg()["page_chars"]
    confirm_tools = () if data["trust"] else C.cfg()["confirm_tools"]
    async with dispatch.Browser(live, page_chars, lazy=True) as browser:
        dispatcher = dispatch.Dispatcher(note, browser, confirm_tools=confirm_tools)
        outcome = await dispatcher.call(tool_name, tool_args, step)

    item["out"] = loop.cut_trace(outcome.text)

    asst_msg = {
        "role": "assistant",
        "content": narration or None,
        "tool_calls": [{"id": call_id, "type": "function", "function": {"name": tool_name, "arguments": args_json}}],
    }
    if thought:
        asst_msg["reasoning_content"] = thought
    data["msgs"].append(asst_msg)
    data["msgs"].append({"role": "tool", "tool_call_id": call_id, "content": outcome.text})
    data["step"] = step
    data["web"] = bool(run_state["web"]) or C.is_web(tool_name)
    data["checkpointed"] = sorted(run_state["checkpointed"])
    return outcome


def cmd_call(args):
    assert args.tool not in ("spawn_subagent", "kill_subagent"), f"{args.tool} does not work here: each call is its own process, and a subagent dies with it"
    data = _load(args.session)
    _use_db(data.get("db"))
    if args.args_file:
        raw = Path(args.args_file).read_text("utf-8")
    else:
        raw = args.args or "{}"
    tool_args = json.loads(raw)
    assert isinstance(tool_args, dict), "tool arguments must be a JSON object"
    reply = Path(args.reply_file).read_text("utf-8") if args.reply_file else args.reply
    outcome = asyncio.run(_run_call(data, args.tool, tool_args, args.thought, args.narration, reply=reply))
    _save(args.session, data)
    sys.stdout.buffer.write((outcome.text + "\n").encode("utf-8", errors="replace"))
    if not outcome.ok:
        sys.exit(2)


def cmd_finish(args):
    data = _load(args.session)
    _use_db(data.get("db"))
    answer = Path(args.answer_file).read_text("utf-8") if args.answer_file else args.answer
    assert answer is not None, "provide --answer or --answer-file"
    if args.thought:
        data["trace"].append({"type": "reasoning", "text": args.thought})
    chat = data["chat"]
    first = not history.turns(chat)
    stats = {
        "model": data["model"],
        "forced": None if args.outcome == "done" else args.outcome,
        "seconds": round(time.time() - data["started"]),
        "budget": {"n": None, "exact": False},
    }
    turn_id = history._insert(
        chat,
        data["task"],
        answer,
        data["trace"],
        stats,
        data["msgs"],
        web=int(bool(data["web"])),
        outcome=args.outcome,
    )
    if first and data["project"]:
        history.set_meta(chat, project=data["project"])
    history.index_new()
    _session_path(args.session).unlink(missing_ok=True)
    print(json.dumps({"chat": chat, "turn": turn_id, "steps": data["step"], "model": data["model"], "db": data.get("db") or str(C.DB)}, ensure_ascii=False))


def cmd_export(args):
    _use_db(args.db)
    with history.DB_LOCK:
        rows = history.db().execute(
            "SELECT id, chat, ord, question, answer, data, rating, created FROM turns "
            "WHERE chat != '_memory' AND NOT compacted ORDER BY CAST(chat AS INTEGER), ord"
        ).fetchall()
    meta = {}
    with history.DB_LOCK:
        for ch, d in history.db().execute("SELECT chat, data FROM chat_meta"):
            meta[ch] = json.loads(d)
    tool_schemas = [f.schema for f in TOOLS.values()]
    groups = {}  # (chat, model) -> multi-turn record, or (tid,) with --per-turn
    for tid, chat, _ord, q, a, raw, rating, created in rows:
        d = json.loads(raw)
        if d.get("fork") or not d.get("stats"):
            continue
        model = d["stats"].get("model") or ""
        if args.model and args.model.lower() not in model.lower():
            continue
        if not args.model and "claude" in model.lower():  # Claude rows are for comparison only, never a training set: name the model to export them
            continue
        if args.min_rating is not None and (rating or 0) < args.min_rating:
            continue
        project = meta.get(chat, {}).get("project")
        key = (tid,) if args.per_turn else (chat, model)
        rec = groups.get(key)
        if rec is None:
            rec = groups[key] = {
                "messages": [{"role": "system", "content": loop.system_prompt(project)}],
                "tools": tool_schemas,
                "metadata": {"turn_id": tid, "turn_ids": [], "chat": chat, "project": project, "model": model, "rating": rating or 0, "outcome": d.get("outcome"), "created": created},
            }
        rec["messages"].extend([{"role": "user", "content": q}, *(d.get("msgs") or []), {"role": "assistant", "content": a}])
        m = rec["metadata"]
        m["turn_id"], m["outcome"] = tid, d.get("outcome")
        if m["turn_ids"]:
            m["rating"] = min(m["rating"], rating or 0)
        m["turn_ids"].append(tid)
    records = list(groups.values())
    lines = "\n".join(json.dumps(r, ensure_ascii=False) for r in records) + ("\n" if records else "")
    if args.out:
        Path(args.out).write_text(lines, "utf-8")
        print(json.dumps({"exported": len(records), "out": str(Path(args.out).resolve())}))
    else:
        sys.stdout.buffer.write(lines.encode("utf-8"))


def cmd_rate(args):
    _use_db(args.db)
    history.rate_turn(args.turn, args.rating)
    print(json.dumps({"turn": args.turn, "rating": args.rating}))


def main(argv=None):
    ap = argparse.ArgumentParser(prog="trace_cli")
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("tools")

    p_begin = sub.add_parser("begin")
    p_begin.add_argument("--task", required=True)
    p_begin.add_argument("--project", default=None)
    p_begin.add_argument("--chat", default=None)
    p_begin.add_argument("--model", required=True)
    p_begin.add_argument("--db", default=None)
    p_begin.add_argument("--trust", action="store_true")

    p_call = sub.add_parser("call")
    p_call.add_argument("session")
    p_call.add_argument("tool")
    p_call.add_argument("--args", default="{}")
    p_call.add_argument("--args-file", default=None)
    p_call.add_argument("--thought", default=None)
    p_call.add_argument("--narration", default=None)
    p_call.add_argument("--reply", default=None)
    p_call.add_argument("--reply-file", default=None)

    p_fin = sub.add_parser("finish")
    p_fin.add_argument("session")
    p_fin.add_argument("--answer", default=None)
    p_fin.add_argument("--answer-file", default=None)
    p_fin.add_argument("--thought", default=None)
    p_fin.add_argument("--outcome", default="done", choices=("done", "forced"))

    p_exp = sub.add_parser("export")
    p_exp.add_argument("--db", default=None)
    p_exp.add_argument("--out", default=None)
    p_exp.add_argument("--model", default=None)
    p_exp.add_argument("--min-rating", type=int, default=None)
    p_exp.add_argument("--per-turn", action="store_true")

    p_rate = sub.add_parser("rate")
    p_rate.add_argument("turn", type=int)
    p_rate.add_argument("rating", type=int, choices=(-1, 0, 1))
    p_rate.add_argument("--db", default=None)

    ns = ap.parse_args(argv)
    {"tools": cmd_tools, "begin": cmd_begin, "call": cmd_call, "finish": cmd_finish, "export": cmd_export, "rate": cmd_rate}[ns.cmd](ns)


if __name__ == "__main__":
    main()
