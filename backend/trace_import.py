"""Import Claude Code turns into a Rienda trace db, for comparing Claude against Qwen/Neon on the same table (never training: export skips claude rows).

usage:
  Stop hook (stdin = hook JSON with transcript_path, cwd):  .venv/Scripts/python backend/trace_import.py
  backfill:  .venv/Scripts/python backend/trace_import.py FILE.jsonl [...]
  local model runs:  .venv/Scripts/python backend/trace_import.py --rienda OTHER/agent.db  (another Rienda's chats, e.g. the Qwen runs)
  [--db PATH] defaults to etc/gemini_trace.db. Idempotent: turns already imported are skipped.
"""

import json, os, re, subprocess, sys, time
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import config as C
import history

SECRET = re.compile(
    r"(sk-[A-Za-z0-9_\-]{16,}|gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|AKIA[0-9A-Z]{16}|xox[baprs]-[A-Za-z0-9\-]{10,}"
    r"|AIza[0-9A-Za-z_\-]{30,}|-----BEGIN [A-Z ]*PRIVATE KEY-----|(?i:bearer)\s+[A-Za-z0-9._\-]{20,}"
    r"|(?i:(?:password|passwd|secret|api_?key|token)[\"']?\s*[:=]\s*[\"']?)(?=[^\s\"',;\\]*\d)[^\s\"',;\\]{8,})"
)
BOOKKEEPING = {"mcp__ccd_turn__update_plan", "mcp__ccd_turn__wrap_up", "advisor", "ToolSearch", "Skill", "SubagentHandback"}  # harness calls Qwen has no match for: traced, not counted as steps
CHECK = re.compile(r"\b(test|pytest|tsc|lint|build|vitest|jest|cargo check|go vet)\b")


def redact(obj):  # a secret never reaches the db; matches stay inside JSON strings (no quotes or backslashes in the classes)
    return json.loads(SECRET.sub("[REDACTED]", json.dumps(obj, ensure_ascii=False)))


def text_of(content):
    if isinstance(content, str):
        return content
    return "\n".join(b.get("text", "") if b.get("type") == "text" else f"[{b.get('type')}]" for b in content or [])


def turns_of(records, sub=False):  # a turn starts at a human prompt or an app event (task notification, subagent hand-back); tool results stay in it
    if sub:  # a subagent's transcript is one turn: its brief, then its run
        recs = [r for r in records if r.get("type") in ("user", "assistant") and not r.get("isMeta")]
        i = next((i for i, r in enumerate(recs) if r["type"] == "user" and "<fork-boilerplate>" in json.dumps(r["message"]["content"])), 0)  # a fork replays its parent's history first: its run starts at its directive
        return [{"start": recs[i], "recs": recs[i + 1:]}] if recs else []
    turns = []
    for r in records:
        if r.get("isSidechain") or r.get("isMeta") or r.get("type") not in ("user", "assistant"):
            continue
        c = r["message"]["content"]
        if r["type"] == "user" and not (isinstance(c, list) and any(b.get("type") == "tool_result" for b in c)):
            if r.get("origin") or r.get("turnOrigin"):
                turns.append({"start": r, "recs": []})
                continue
        if turns:
            turns[-1]["recs"].append(r)
    return turns


def git(cwd, *a):
    p = subprocess.run(["git", "-C", cwd, *a], capture_output=True, text=True, encoding="utf-8", errors="replace")
    return p.stdout if p.returncode == 0 else None


def build(turn):
    s = turn["start"]
    msgs, trace, answer, usage, files, checks = [], [], "", {}, set(), []
    stop, step, calls = None, 0, {}
    for r in turn["recs"]:
        m = r["message"]
        if r["type"] == "assistant":
            usage[m.get("id")] = m.get("usage") or {}  # insertion order: the last key is the turn's last call
            stop = m.get("stop_reason") or stop
            for b in m["content"]:
                t = b.get("type")
                if t == "thinking" and b.get("thinking"):
                    trace.append({"type": "reasoning", "text": b["thinking"]})
                    msgs.append({"role": "assistant", "content": None, "reasoning_content": b["thinking"]})
                elif t == "text" and b["text"].strip():
                    trace.append({"type": "content", "text": b["text"]})
                    msgs.append({"role": "assistant", "content": b["text"]})
                    answer = b["text"]
                elif t in ("tool_use", "server_tool_use"):
                    if b["name"] not in BOOKKEEPING:
                        step += 1
                    args = json.dumps(b.get("input") or {}, ensure_ascii=False)
                    item = {"type": "tool", "step": None if b["name"] in BOOKKEEPING else step, "text": f"{b['name']} {args}"}
                    calls[b["id"]] = item
                    trace.append(item)
                    msgs.append({"role": "assistant", "content": None, "tool_calls": [{"id": b["id"], "type": "function", "function": {"name": b["name"], "arguments": args}}]})
                    inp = b.get("input") or {}
                    for k in ("file_path", "path"):
                        if isinstance(inp.get(k), str):
                            files.add(inp[k])
                    if b["name"] in ("Bash", "PowerShell") and CHECK.search(inp.get("command", "")):
                        item["check"] = inp["command"]
                    answer = ""  # the answer is the text after the last tool call
                    if b["name"] == "SubagentHandback":  # a subagent's report is this call's input
                        answer = next((v for v in inp.values() if isinstance(v, str)), "")
        else:
            for b in m["content"] if isinstance(m["content"], list) else [{"type": "text", "text": m["content"]}]:
                if b.get("type") == "tool_result":
                    out = text_of(b.get("content"))
                    msgs.append({"role": "tool", "tool_call_id": b["tool_use_id"], "content": out})
                    item = calls.get(b["tool_use_id"])
                    if item is not None:
                        item["out"] = out
                        item["error"] = bool(b.get("is_error"))
                        if r.get("permissionDecision"):
                            item["permission"] = r["permissionDecision"]
                        if "check" in item:
                            checks.append({"command": item.pop("check"), "ok": not item["error"]})
                elif b.get("type") == "text":
                    msgs.append({"role": "user", "content": b["text"]})
                    if "[Request interrupted" in b["text"]:
                        stop = "interrupted"
    stamps = [x["timestamp"] for x in [s, *turn["recs"]] if x.get("timestamp")]
    secs = round((datetime.fromisoformat(stamps[-1].replace("Z", "+00:00")) - datetime.fromisoformat(stamps[0].replace("Z", "+00:00"))).total_seconds())
    tok_in = sum(u.get("input_tokens", 0) + u.get("cache_read_input_tokens", 0) + u.get("cache_creation_input_tokens", 0) for u in usage.values())
    tok_out = sum(u.get("output_tokens", 0) for u in usage.values())
    last = list(usage.values())[-1] if usage else {}
    ctx = last.get("input_tokens", 0) + last.get("cache_read_input_tokens", 0) + last.get("cache_creation_input_tokens", 0)  # like Rienda's budget.n: the last call's context
    model = next((r["message"].get("model") for r in turn["recs"] if r["type"] == "assistant"), None) or "claude"
    origin = (s.get("origin") or {}).get("kind") or s.get("turnOrigin")
    tags = sorted({Path(f).suffix.lstrip(".").lower() for f in files if Path(f).suffix})
    claude = {"session": s["sessionId"] + (f"/{s['agentId']}" if s.get("isSidechain") else ""), "agent": s.get("agentId"), "turn": s["uuid"], "origin": origin, "cwd": s.get("cwd"), "branch": s.get("gitBranch"),
              "tokens": {"in": tok_in, "out": tok_out}, "checks": checks, "tags": tags, "files": sorted(files)}
    stats = {"model": model, "forced": None, "seconds": secs, "budget": {"n": ctx, "exact": True}, "claude": claude}
    outcome = "done" if stop in ("end_turn", None) else "stopped"
    return text_of(s["message"]["content"]), answer, trace, stats, msgs, outcome


def chat_for(session):  # one chat per Claude Code session; None for a new one
    row = history.db().execute("SELECT chat FROM turns WHERE json_extract(data, '$.stats.claude.session') = ? LIMIT 1", (session,)).fetchone()
    return row[0] if row else new_chat()


def new_chat():
    return str(history.db().execute("SELECT coalesce(max(CAST(chat AS INTEGER)), 0) FROM turns").fetchone()[0] + 1)


def import_rienda(src):  # another Rienda's agent.db (the local model's runs): its chats become chats here, tagged stats.source so a rerun skips them
    import sqlite3
    key = Path(src).resolve().as_posix()
    s = sqlite3.connect(f"file:{key}?mode=ro", uri=True)
    q1 = "SELECT %s FROM turns WHERE json_extract(data, '$.stats.source.db') = ?"
    done = {r[0] for r in history.db().execute(q1 % "json_extract(data, '$.stats.source.id')", (key,))}
    meta = dict(s.execute("SELECT chat, data FROM chat_meta"))
    added = []
    for tid, chat, q, a, data in s.execute("SELECT id, chat, question, answer, data FROM turns WHERE NOT compacted ORDER BY CAST(chat AS INTEGER), ord").fetchall():
        if tid in done:
            continue
        d = json.loads(data)
        row = history.db().execute(q1 % "chat" + " AND json_extract(data, '$.stats.source.chat') = ? LIMIT 1", (key, chat)).fetchone()
        dst = row[0] if row else new_chat()
        stats = (d.get("stats") or {}) | {"source": {"db": key, "chat": chat, "id": tid}}
        added.append(history._insert(dst, q, a, d.get("trace") or [], stats, d.get("msgs"), outcome=d.get("outcome")))
        if not row and (proj := json.loads(meta.get(chat, "{}")).get("project")):
            history.set_meta(dst, project=proj)
    return added


def import_file(path, live_cwd=None):
    records = [json.loads(l) for l in open(path, encoding="utf-8") if l.strip()]
    added = []
    sub = Path(path).parent.name == "subagents"
    turns = turns_of(records, sub)
    s0 = turns[0]["start"] if turns else {}
    sid = s0.get("sessionId", "") + (f"/{s0['agentId']}" if sub else "")
    done = {r[0] for r in history.db().execute("SELECT json_extract(data, '$.stats.claude.turn') FROM turns WHERE json_extract(data, '$.stats.claude.session') = ?", (sid,))}
    if not live_cwd and not sub and time.time() - os.path.getmtime(path) < 600:  # a backfill of a running session leaves its open turn to the Stop hook
        turns = turns[:-1]
    for turn in turns:
        s = turn["start"]
        if s["uuid"] in done:
            continue
        q, a, trace, stats, msgs, outcome = build(turn)
        cwd = s.get("cwd") or live_cwd
        chat = chat_for(sid)
        new = not history.turns(chat)
        if live_cwd and turn is turns[-1] and git(cwd, "rev-parse", "--git-dir"):  # live hook, last turn only: the repo is in its end state
            head = (git(cwd, "rev-parse", "HEAD") or "").strip()
            prev = history.db().execute("SELECT json_extract(data, '$.stats.claude.head') FROM turns WHERE chat = ? ORDER BY ord DESC LIMIT 1", (chat,)).fetchone()
            base = prev[0] if prev and prev[0] else None
            diff = (git(cwd, "diff", base, head) if base and base != head else "") + (git(cwd, "diff", "HEAD") or "")
            stats["claude"] |= {"head": head, "base": base, "diff": diff[:200000]}
        q, a, trace, stats, msgs = redact([q, a, trace, stats, msgs])
        added.append(history._insert(chat, q, a, trace, stats, msgs, outcome=outcome))
        if new and cwd:
            history.set_meta(chat, project=cwd)
    return added


def locked(fn):  # async Stop hooks overlap: one import at a time, or two runs insert the same turn
    import msvcrt
    with open(C.DB.with_suffix(".import.lock"), "a+b") as f:
        while True:
            try:
                msvcrt.locking(f.fileno(), msvcrt.LK_LOCK, 1)  # LK_LOCK retries for ~10 s, then raises
                break
            except OSError:
                pass
        try:
            return fn()
        finally:
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)


def main(argv):
    db = C.ETC / "gemini_trace.db"
    if "--db" in argv:
        i = argv.index("--db")
        db = Path(argv[i + 1])
        argv = argv[:i] + argv[i + 2:]
    C.DB = db.resolve()
    if argv[:1] == ["--rienda"]:
        print(len(locked(lambda: import_rienda(argv[1]))))
        return
    if argv:
        for f in argv:
            print(f, len(locked(lambda: import_file(f))))
        return
    hook = json.load(sys.stdin)  # SubagentStop also gives agent_transcript_path: that run is the one to import
    path = hook.get("agent_transcript_path") or hook["transcript_path"]
    locked(lambda: import_file(path, live_cwd=None if hook.get("agent_transcript_path") else hook.get("cwd")))


if __name__ == "__main__":
    main(sys.argv[1:])
