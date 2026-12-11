"""Tests for backend/trace_cli.py: session lifecycle, lossless tool recording, and JSONL export."""

import io, json, sys, tempfile
from contextlib import redirect_stdout
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import config as C
import history, trace_cli


def run_cli(*argv):
    buf = io.StringIO()
    orig = sys.stdout
    try:
        with redirect_stdout(buf):
            trace_cli.main(list(argv))
    finally:
        sys.stdout = orig
    return buf.getvalue()


with tempfile.TemporaryDirectory() as td:
    tmp = Path(td)
    proj = tmp / "proj"
    proj.mkdir()
    (proj / "hello.txt").write_text("line1\n" + "z" * 3000 + "\nline3\n", "utf-8")

    # Point DB, sessions, projects, and permissions at scratch temp dir so real agent.db is untouched
    old_db, old_conn, old_sess, old_perms, old_projs = C.DB, history.conn, trace_cli.SESSIONS, C.PERMS, C.PROJECTS
    old_idx = history.index_new
    C.DB = tmp / "agent.db"
    C.PROJECTS = tmp / "projects.json"
    C.PROJECTS.write_text(json.dumps([proj.resolve().as_posix()]), "utf-8")
    C.PERMS = tmp / "perms.json"
    C.PERMS.write_text(json.dumps({proj.resolve().as_posix(): {"trust": True}}), "utf-8")
    history.conn = None
    history.index_new = lambda: None
    trace_cli.SESSIONS = tmp / "sessions"
    try:
        # 1. tools lists Rienda's local tool schemas
        tools = json.loads(run_cli("tools"))
        names = {t["function"]["name"] for t in tools}
        assert {"read_file", "write_file", "edit_file", "run_command", "find_files", "ask_question"} <= names

        # 2. begin -> call (large read + large write) -> finish
        beg = json.loads(run_cli("begin", "--task", "Inspect and edit hello", "--project", str(proj), "--model", "gemini-4-neon", "--trust"))
        sid, chat = beg["session"], beg["chat"]

        # call writes raw output to sys.stdout.buffer, so test _run_call directly or via main
        trace_cli.main(["call", sid, "read_file", "--args", json.dumps({"path": "hello.txt"}), "--thought", "check hello.txt first", "--narration", "Reading hello.txt"])
        big_body = "x" * 1200 + "\n"
        trace_cli.main(["call", sid, "write_file", "--args", json.dumps({"path": "out.txt", "content": big_body}), "--thought", "write a long file"])
        assert (proj / "out.txt").read_text("utf-8") == big_body

        fin = json.loads(run_cli("finish", sid, "--answer", "Done editing.", "--thought", "verified"))
        assert fin["chat"] == chat and fin["steps"] == 2 and fin["model"] == "gemini-4-neon"
        assert not (trace_cli.SESSIONS / f"{sid}.json").exists()

        # 3. Saved turn in agent.db is 100% lossless (no truncation of args, results, or reasoning)
        saved_turns = history.turns(chat)
        assert len(saved_turns) == 1
        msgs = saved_turns[0]["msgs"]
        assert len(msgs) == 4
        assert msgs[0]["reasoning_content"] == "check hello.txt first"
        assert msgs[0]["content"] == "Reading hello.txt"
        assert "z" * 3000 in msgs[1]["content"] and "[CUT:" not in msgs[1]["content"]
        assert json.loads(msgs[2]["tool_calls"][0]["function"]["arguments"])["content"] == big_body

        # 4. export produces valid OpenAI chat-with-tools JSONL
        out_jsonl = tmp / "train.jsonl"
        exp = json.loads(run_cli("export", "--out", str(out_jsonl), "--model", "gemini-4-neon"))
        assert exp["exported"] == 1
        row = json.loads(out_jsonl.read_text("utf-8").strip())
        assert row["metadata"]["model"] == "gemini-4-neon"
        assert row["messages"][0]["role"] == "system"
        assert row["messages"][1] == {"role": "user", "content": "Inspect and edit hello"}
        assert row["messages"][-1] == {"role": "assistant", "content": "Done editing."}
        assert len(row["messages"]) == 7  # system + user + 4 tool msgs + final assistant
        assert len(row["tools"]) == len(tools)
        # 5. --db writes to a completely separate SQLite DB without touching default C.DB
        alt_db = tmp / "gemini_trace.db"
        beg2 = json.loads(run_cli("begin", "--task", "Alt DB task", "--project", str(proj), "--model", "gemini-4-neon", "--db", str(alt_db), "--trust"))
        trace_cli.main(["call", beg2["session"], "read_file", "--args", json.dumps({"path": "hello.txt"}), "--thought", "read in alt db"])
        fin2 = json.loads(run_cli("finish", beg2["session"], "--answer", "Saved in alt db."))
        assert Path(fin2["db"]).resolve() == alt_db.resolve() and alt_db.is_file()
        exp2 = json.loads(run_cli("export", "--db", str(alt_db), "--out", str(tmp / "alt.jsonl")))
        assert exp2["exported"] == 1
        # 6. ask_question via --reply on a 2nd turn in the same chat + multi-turn export (grouped vs --per-turn)
        beg3 = json.loads(run_cli("begin", "--task", "Follow-up choice", "--project", str(proj), "--chat", chat, "--model", "gemini-4-neon", "--db", str(tmp / "agent.db"), "--trust"))
        trace_cli.main(["call", beg3["session"], "ask_question", "--args", json.dumps({"question": "Which file?", "options": ["a.py", "b.py"]}), "--reply", "Use a.py", "--thought", "need user choice"])
        fin3 = json.loads(run_cli("finish", beg3["session"], "--answer", "Using a.py."))
        t2_msgs = history.turns(chat)[1]["msgs"]
        assert t2_msgs[0]["reasoning_content"] == "need user choice" and t2_msgs[0]["tool_calls"][0]["function"]["name"] == "ask_question" and t2_msgs[1]["content"] == "Use a.py"
        mt_jsonl = tmp / "multi.jsonl"
        exp_mt = json.loads(run_cli("export", "--db", str(tmp / "agent.db"), "--out", str(mt_jsonl), "--model", "gemini-4-neon"))
        assert exp_mt["exported"] == 1
        mt_row = json.loads(mt_jsonl.read_text("utf-8").strip())
        assert len(mt_row["metadata"]["turn_ids"]) == 2 and mt_row["messages"][-1] == {"role": "assistant", "content": "Using a.py."}
        assert [m["content"] for m in mt_row["messages"] if m["role"] == "user"] == ["Inspect and edit hello", "Follow-up choice"]
        exp_pt = json.loads(run_cli("export", "--db", str(tmp / "agent.db"), "--out", str(tmp / "per_turn.jsonl"), "--model", "gemini-4-neon", "--per-turn"))
        assert exp_pt["exported"] == 2
        print("ok")
    finally:
        if history.conn is not None:
            history.conn.close()
        C.DB, history.conn, trace_cli.SESSIONS, C.PERMS, C.PROJECTS, history.index_new = old_db, old_conn, old_sess, old_perms, old_projs, old_idx
