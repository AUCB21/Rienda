import shutil, socket, subprocess, tempfile, types
def _tripwire(real):  # a stub that stops applying after a refactor must fail loud, never reach the real model server (9931) or SearXNG (8888)
    def guard(self, addr):
        assert not (isinstance(addr, tuple) and addr[1] in (9931, 8888)), f"test reached real port {addr[1]}: a fake no longer applies"
        return real(self, addr)
    return guard
socket.socket.connect, socket.socket.connect_ex = _tripwire(socket.socket.connect), _tripwire(socket.socket.connect_ex)
from pathlib import Path
from urllib.error import URLError
import config, dispatch, history, llm, loop, main, referee, runs, services, tools
import tools.checkpoint, tools.guard, tools.read, tools.search, tools.shell, tools.web, tools.write

def seed(chat):  # a live run's handle with no task: the busy rule only asks whether it exists
    runs.RUNS[chat] = h = runs.Run("t")
    return h
base = Path(tempfile.mkdtemp()).resolve()  # scratch root of the tests: every folder of it is a project once set below
config.PROJECTS = base / "projects.json"  # never the real etc/projects.json
config.TMP = Path(tempfile.mkdtemp()).resolve() / "Rienda"  # no-project chat folders
real_chat_dir = config.chat_dir
shim_chat_dir = lambda chat: real_chat_dir(chat if str(chat).isdigit() else "1")  # the tests' chat ids are words, or None: they share chat 1's folder
config.chat_dir = shim_chat_dir
config.WORKDIR.set(base)  # outside run() there is no workspace: these tests' relative paths are in base (as the projects below are)
config.SETTINGS = base / "settings.json"  # never the real settings.json: defaults apply until a test saves some
p = base / "sub/r.md"; p.parent.mkdir(parents=True, exist_ok=True); p.write_text("hi"); assert p.read_text() == "hi"

setrc = lambda n: config.save_json(config.SETTINGS, (s := config.read_json(config.SETTINGS)) | {"local": s.get("local", {}) | {"result_chars": n}})  # below the validated range: written directly (a mode-scoped key lives under its mode)
setrc(10)
assert config.clip("a" * 5) == "a" * 5 and "TRUNCATED: showing 10 of 30" in config.clip("a" * 30)
msgs = [{"role": "user", "content": "q"}] + [{"role": "tool", "content": "x" * 100} for _ in range(4)]
import datetime, io, json
pad = [0]  # chars the fake chat template adds to every prompt
def fake_llm(req, **kw):  # the model server: props, /apply-template = message contents joined, /tokenize = 1 token per 4 chars
    u = getattr(req, "full_url", req)
    if u.endswith("/props"): out = {"model_path": "m.gguf", "default_generation_settings": {"n_ctx": 65536}}
    elif u.endswith("/apply-template"):
        ms = json.loads(req.data)["messages"]
        for m in ms:
            for c in m.get("tool_calls", []): json.loads(c["function"]["arguments"])  # the real server answers 500 on broken arguments
        out = {"prompt": "".join(m["content"] or "" for m in ms) + "x" * pad[0]}
    elif "/slots/" in u: out = {}
    else: out = {"tokens": [0] * (len(json.loads(req.data)["content"]) // 4)}
    return io.BytesIO(json.dumps(out).encode())
llm.urlopen = fake_llm
real_urlopen = services.urlopen
def probe_urlopen(req, **kw):  # status() probes the model server and SearXNG: never the real ones; the embedder (recall) stays real, its process is reaped at exit
    if getattr(req, "full_url", req).startswith((config.LLM_URL.removesuffix("/v1"), config.SEARX)): raise URLError("test")
    return real_urlopen(req, **kw)
services.urlopen = probe_urlopen
import atexit
started, real_embed_up = [], services.embed_up
def embed_up():  # record only embedders this test starts (an app's own on 9932 is never touched); finally: a failed readiness wait still leaves the process
    try: return real_embed_up()
    finally: started.append(services.EMBEDDER)
services.embed_up = embed_up
atexit.register(lambda: [(p.kill(), p.wait()) for p in started if p])
real_listening, services.listening = services.listening, lambda url: True  # the tests stub urlopen; the real socket probe would connect to 9931
assert loop.tokens("a" * 40) == 10 and llm.prompt_tokens([{"role": "user", "content": "a" * 40}], [], False) == 10
loop.trim_history(msgs, 20, llm.tokens)  # each elision saves 13 tokens: two oldest go, then under
assert [m["content"].startswith("[ELIDED") for m in msgs[1:]] == [True, True, False, False], msgs
raw = '### Result\n"' + "a\\nb" * 10 + '"\n### Ran Playwright code\n```js\n```'  # page text "a\nb" x10 = 30 chars
assert tools.web.page_slice(raw, 0) == "a\nb" * 3 + "a\n[showing chars 0-10 of 30; call read_page with start=10 for more]"
assert tools.web.page_slice(raw, 25) == "\nba\nb\n[end of page: 30 chars]"  # last chunk: end marker, not "more"
EOF2, EOF1 = "\n[end of file: 2 chars, 1 lines]", "\n[end of file: 1 chars, 1 lines]"
tf = "a\nb\nc\n"  # read_file: whole file in one chunk, several chunks, start past the end
assert config.text_slice(tf, 0, "read_file") == tf + "\n[end of file: 6 chars, 3 lines]"
assert config.text_slice(tf, 0, "read_file", 4) == "a\nb\n\n[showing chars 0-4 of 6; call read_file with start=4 for more]"
assert config.text_slice(tf, 4, "read_file", 4) == "c\n\n[end of file: 6 chars, 3 lines]"
assert config.text_slice(tf, 99, "read_file") == "\n[end of file: 6 chars, 3 lines]"
assert tools.web.page_slice("### Error\nno page", 0) == "### Error\nno page"
config.DB = base / "agent.db"  # chats: new ids, saving, reopening, unknown id
assert history.select_chat(None)["chat"] == "1" and history.select_chat(None)["chat"] == "1"  # empty chat isn't saved
i1, i2 = history.add_to_history("1", "q1", "a1", [{"type": "tool", "text": "t"}], {"gen_tps": 1.5}), history.add_to_history("1", "q2", "a2", [], {})  # -> turn ids, for rating
assert history.select_chat(None) == {"chat": "2", "pairs": []}
pairs = history.select_chat("1")["pairs"]
assert all(isinstance(p.pop("created"), str) for p in pairs)  # a runtime timestamp: checked, then dropped from the exact comparison
assert pairs == [{"id": i1, "question": "q1", "answer": "a1", "rating": 0, "trace": [{"type": "tool", "text": "t"}], "stats": {"gen_tps": 1.5}}, {"id": i2, "question": "q2", "answer": "a2", "rating": 0, "trace": [], "stats": {}}]
assert [c["title"] for c in main.status()["chats"]] == ["q1"] and main.status()["chats"][0]["count"] == 2
assert (main.status()["health"], main.status()["searxng"]) == ("stopped", "down")  # probe_urlopen refuses both
import socket, time  # Local health on a closed port answers "stopped" fast (a Windows connect to one takes ~2 s); never 9931
with socket.socket() as sk: sk.bind(("127.0.0.1", 0)); closed = sk.getsockname()[1]
real_url, config.LLM_URL, services.listening = config.LLM_URL, f"http://127.0.0.1:{closed}/v1", real_listening
t0 = time.perf_counter(); assert services.health() == "stopped" and time.perf_counter() - t0 < 0.6
config.LLM_URL = real_url
real_searx, config.SEARX = config.SEARX, f"http://127.0.0.1:{closed}"  # the same for the SearXNG probe; never 8888
t0 = time.perf_counter(); assert services.searxng_health() == "down" and time.perf_counter() - t0 < 0.6
config.SEARX, services.listening = real_searx, lambda url: True
def bad_probe(*a, **kw): raise ValueError("probe bug")
services.urlopen = bad_probe  # only OSError reads as "down": a bug in the probe raises
try:
    services.searxng_health()
    raise SystemExit("probe bug read as down")
except ValueError:
    services.urlopen = probe_urlopen
real_run = services.subprocess.run  # docker(): a failure raises with its output (or the exit code), success returns the output
fake = lambda code, out, err: lambda a, **kw: services.subprocess.CompletedProcess(a, code, out, err)
for services.subprocess.run, msg in [(fake(1, "", "boom"), "boom"), (fake(2, "", ""), "docker x exit code 2")]:
    try:
        services.docker("x")
        raise SystemExit("failed docker not caught")
    except AssertionError as e:
        assert msg in str(e), e
services.subprocess.run = fake(0, "up\n", "")
assert services.docker("x") == "up"
services.subprocess.run = real_run
history.add_to_history("2", "q3", "a3", [], {}), history.delete_chat("2")  # deleting removes only that chat
assert [c["id"] for c in history.chats()] == ["1"] and history.search("q3") == []  # and from the search index
try:
    history.select_chat("99")
    raise SystemExit("unknown chat not caught")
except AssertionError:
    pass
sh = [base / "a.sh", base / "b.sh", base / "c.sh"]  # -m matched by file name; quotes, backslashes and -hf handled
for f, text in zip(sh, ['llama-server -m "C:/m/Qwen-Q6.gguf" -c 1\n', "llama-server -hf org/x:Q4\n", "llama-server --port 1 -m C:\\m\\other.gguf\n"]):
    f.write_text(text)
assert services.script_for("D:\\x\\Qwen-Q6.gguf", map(str, sh)) == str(sh[0]) and services.script_for("C:/m/other.gguf", map(str, sh)) == str(sh[2])
assert services.script_for("C:/m/none.gguf", map(str, sh)) is None
assert config.MEMORY == config.ETC / "memory.md" and config.MEMORY_NOTES == config.ETC / "memory_notes.md"  # memory lives in etc/, not out/
etc = Path(tempfile.mkdtemp()).resolve()
config.MEMORY, config.MEMORY_NOTES = etc / "memory.md", etc / "memory_notes.md"
config.save_memory(["x"]); assert config.MEMORY.read_text("utf-8") == "- x\n"  # saves land beside MEMORY
config.MEMORY.unlink()
config.MEMORY = base / "memory.md"  # global memory: appended facts end up in the system prompt
config.MEMORY_NOTES = base / "memory_notes.md"
today = datetime.date.today()
dated = config.SYSTEM + f"\n\nToday is {today} ({today:%A})."
assert loop.system_prompt() == dated
config.MEMORY.write_text(" \n", "utf-8")  # an empty memory file adds no heading
assert "What you remember" not in loop.system_prompt() and loop.system_prompt() == dated
config.MEMORY.unlink()
tools.write.remember(" likes green "), tools.write.remember("lives in BA")
assert "What you remember" in loop.system_prompt()
assert loop.system_prompt().endswith("from earlier chats):\n- likes green\n- lives in BA\n")
assert tools.write.remember("a\nb") == "remembered (note: searchable via recall)"  # multi-line: saved as a note
config.MEMORY_NOTES.unlink(), history.index_memory([])  # clean up
# memory notes: long facts go to memory_notes.md and are searchable; short facts stay in memory.md
assert tools.write.remember("short fact") == "remembered"
long_body = "A longer note body that exceeds 200 characters " + "x" * 200
assert tools.write.remember("title\n" + long_body) == "remembered (note: searchable via recall)"
assert "short fact" in config.memory_facts() and not any("title" in f or "longer note" in f for f in config.memory_facts())
assert config.memory_notes() == [{"title": "title", "body": long_body}]
assert any(h["question"] == "title" for h in history.search("title"))
config.MEMORY_NOTES.unlink(), history.index_memory([])
assert config.memory_notes() == [] and history.search("title") == []
# a >200 char single-line fact also goes to notes
assert tools.write.remember("z" * 201) == "remembered (note: searchable via recall)"
assert config.memory_notes()[0]["title"] == "z" * 201
config.MEMORY_NOTES.unlink(), history.index_memory([])
# system prompt mentions notes only when the file is non-empty
config.MEMORY_NOTES.write_text("## note\nbody\n", "utf-8")
assert "searchable via recall" in loop.system_prompt()
config.MEMORY_NOTES.write_text("", "utf-8")
assert "searchable via recall" not in loop.system_prompt()
config.MEMORY_NOTES.unlink(missing_ok=True)
assert "searchable via recall" not in loop.system_prompt()
real_projects, real_in_project = config.projects, config.in_project; config.projects = lambda: [d.as_posix() for d in base.iterdir() if d.is_dir()]; config.in_project = lambda p: (base / p.relative_to(base).parts[0]).as_posix() if p.is_relative_to(base) and p != base else None; setrc(1000)  # every folder of base is a project, even one made later (the real list is tested at the end)  # read-only local files: listing, paging, no escape, absolute paths inside are fine
assert "memory.md  (" in tools.read.list_dir("") and "sub/" in tools.read.list_dir(".")
assert tools.read.read_file(str(base / "sub/r.md")) == "hi" + EOF2 and tools.read.read_file("memory.md", 5).startswith("es green")
for bad in ["..", "C:/Windows/win.ini"]:
    try:
        tools.read.read_file(bad)
        raise SystemExit(f"escape not caught: {bad}")
    except AssertionError:
        pass
(base / "sub/l.md").write_text("a\nb\nc\nd\n")  # read_file lines: middle, end clamped, then rejected: past the end, with start, malformed
assert tools.read.read_file("sub/l.md", lines="2-3") == "[lines 2-3 of 4]\nb\nc\n" and tools.read.read_file("sub/l.md", lines="3-99") == "[lines 3-4 of 4]\nc\nd\n"
for kw, msg in [({"lines": "5-6"}, "file has 4 lines"), ({"lines": "2-3", "start": 1}, "not both"), ({"lines": "3-2"}, "like 120-180"), ({"lines": "x"}, "like 120-180")]:
    try:
        tools.read.read_file("sub/l.md", **kw)
        raise SystemExit(f"bad lines not caught: {kw}")
    except AssertionError as e:
        assert msg in str(e), e
o = base / "sub/o"; o.mkdir()  # outline: symbols with line numbers (methods indented, signature on one line), folder mode, other extensions rejected
(o / "a.py").write_text("def f(a, b=1):\n    pass\n\nclass C:\n    def m(self,\n          x): pass\n"); (o / "b.tsx").write_text("interface P { a: number }\nfunction F({ a }: P) { return <b>{a}</b> }\nexport const g = (x: number,\n y = 2) => x\nclass K { m(a) {} }\n"); (o / "c.md").write_text("# x")
PY, TSX = "1: def f(a, b=1)\n4: class C\n  5: def m(self, x)", "1: interface P\n2: function F({ a }: P)\n3: function g(x: number, y = 2)\n5: class K\n  5: method m(a)"
assert tools.read.outline("sub/o/a.py") == PY and tools.read.outline("sub/o/b.tsx") == TSX and tools.read.outline("sub/o") == f"a.py\n{PY}\nb.tsx\n{TSX}"
try:
    tools.read.outline("sub/o/c.md")
    raise SystemExit("outline of .md not caught")
except AssertionError as e:
    assert ".py .ts .tsx .js .jsx" in str(e), e
import asyncio  # projects: writes and commands ask unless permissions.json allows them; "always" grants
config.PERMS, config.CMD_TIMEOUT, asked = base / "permissions.json", 2, []
config.CHECKS = base / "checks.json"  # never the real etc's
real_approve = tools.guard.approve
answer = lambda choice: lambda emit, text, options: asked.append(options) or asyncio.sleep(0, choice)
w = lambda path, choice: asyncio.run((setattr(tools.guard, "approve", answer(choice)), tools.write.write_any(path, "x", None))[1])
cmd = lambda c, choice="deny": asyncio.run((setattr(tools.guard, "approve", answer(choice)), tools.shell.run_command(c, str(base / "app"), None))[1])
c7, c8 = config.chat_dir("7"), config.chat_dir("8")  # a no-project run: its folder in TMP is the workspace, writes are free there
for c in (c7, c8): c.mkdir(parents=True)
(c8 / "s.txt").write_text("s")
config.WORKDIR.set(c7)
assert w("rel.md", "deny").startswith("wrote") and w(str(c7 / "abs.md"), "deny").startswith("wrote") and not asked and (c7 / "rel.md").exists() and (c7 / "abs.md").exists()  # relative or absolute: never asks
try:
    w(str(c7), "always")  # the folder itself is not a file
    raise SystemExit("a chat folder written as a file")
except AssertionError:
    pass
for bad in [str(c8 / "s.txt"), str(config.TMP / "x.txt"), str(config.TMP.parent / "x.txt")]:  # another chat's folder, the TMP root, the rest of %TEMP%: refused to write and read
    for f in (lambda: w(bad, "always"), lambda: tools.read.read_file(bad)):
        try:
            f()
            raise SystemExit(f"outside the chat folder not caught: {bad}")
        except AssertionError:
            pass
assert not asked and list(config.load_perms()) == []
config.WORKDIR.set(base)
assert w(str(base / "app/a.py"), "deny") == tools.guard.DENIED and not (base / "app/a.py").exists()
assert w(str(base / "app/a.py"), "always").startswith("wrote") and list(config.load_perms()) == [(base / "app").as_posix()]
asked.clear()
assert w(str(base / "app/b.py"), "deny").startswith("wrote") and not asked
for bad in [str(config.PERMS), str(base)]:  # permissions.json itself, and the root (no project)
    try:
        w(bad, "always")
        raise SystemExit(f"bad write not caught: {bad}")
    except AssertionError:
        pass
assert cmd("echo hi") == tools.guard.DENIED and "always" in asked[-1]
assert cmd("echo hi", "always") == "exit code 0\nhi\n" and config.load_perms()[(base / "app").as_posix()]["allow"] == ["echo hi"]
asked.clear()
assert cmd("echo hi there").startswith("exit code 0") and not asked  # allowed prefix: runs without asking
assert cmd("echo hi && echo x") == tools.guard.DENIED and "always" not in asked[-1]  # chained: asks, can't be remembered
assert cmd("echo hix") == tools.guard.DENIED  # prefix matches whole words only
assert cmd("echo hi \necho x") == tools.guard.DENIED and "always" not in asked[-1]  # a newline chains too
assert cmd("echo -n hi") == tools.guard.DENIED and "always" not in asked[-1]  # a flag is no prefix to remember ("python -c")
# per-chat Auto mode: hidden on prompts 1 & 2, appears inside Always allow on prompt 3+, and picking "auto" enables it for the rest of the run (even web-tainted)
_ctrl_auto = {"inject": [], "answer_now": False}
_tok_auto = config.RUN.set({"web": True, "checkpointed": set(), "chat": "auto-test", "title": "", "control": _ctrl_auto, "asks": 0})
_asked_saved = list(asked)
try:
    asked.clear()
    assert cmd("echo a && echo b", "deny") == tools.guard.DENIED and "auto" not in asked[-1]  # prompt 1: hidden
    assert cmd("echo a && echo b", "deny") == tools.guard.DENIED and "auto" not in asked[-1]  # prompt 2: hidden
    assert cmd("echo a && echo b", "auto").startswith("exit code 0") and "auto" in asked[-1] and _ctrl_auto.get("auto") is True  # prompt 3: offered & activated
    asked.clear()
    assert cmd("echo c && echo d", "deny").startswith("exit code 0") and not asked  # auto stays active even with web=True
finally:
    asked[:] = _asked_saved
    config.RUN.reset(_tok_auto)
before = config.load_perms()  # "trust" from the card: the project runs every command without asking, chained ones too
assert "trust" in asked[-1] and cmd("echo a && echo b", "trust").startswith("exit code 0") and config.load_perms()[(base / "app").as_posix()]["trust"] is True
asked.clear()
assert cmd("echo c && echo d").startswith("exit code 0") and not asked
config.save_perms(before)
try:  # memory.md is only written by remember
    w("memory.md", "deny")
    raise SystemExit("memory.md overwrite not caught")
except AssertionError:
    pass
# delete_file: same gate as write (via guard_local); removes a file, never a directory or missing path
dl = lambda path, choice="deny": asyncio.run((setattr(tools.guard, "approve", answer(choice)), tools.write.delete_file(path, None))[1])
(c7 / "del.md").write_text("x")
asked.clear()
config.WORKDIR.set(c7)
assert dl("del.md").startswith("deleted") and not (c7 / "del.md").exists() and not asked  # free in the chat folder: no ask
config.WORKDIR.set(base)
(base / "app/d.py").write_text("x")  # app/ was granted ("always") above, so no ask
assert dl(str(base / "app/d.py")).startswith("deleted") and not (base / "app/d.py").exists()
for bad in ["sub", "nope.md"]:  # a directory, and a missing path: both rejected, not silently ok
    try:
        dl(bad)
        raise SystemExit(f"bad delete not caught: {bad}")
    except AssertionError:
        pass
(base / "app/.env").write_text("KEY=1")  # secret-looking names ask before a read; others don't
rd = lambda path, choice: asyncio.run((setattr(tools.guard, "approve", answer(choice)), tools.read.read_any(path, None))[1])
asked.clear()
assert rd("app/b.py", "deny") == "x" + EOF1 and not asked
assert rd("app/.env", "deny") == tools.guard.DENIED and rd("app/.env", "once") == "KEY=1\n[end of file: 5 chars, 1 lines]" and len(asked) == 2
assert all(tools.guard.SECRET.fullmatch(n) for n in [".env.local", "server.pem", "id_ed25519", ".npmrc", "client_secret.json"])
assert not any(tools.guard.SECRET.fullmatch(n) for n in ["main.py", "tokenizer.json", "environment.yml", "keys.md"])
tools.read.MAX_READ_BYTES = 1  # huge files are refused instead of loaded
try:
    tools.read.read_file("app/.env")
    raise SystemExit("big file not caught")
except AssertionError:
    tools.read.MAX_READ_BYTES = 20_000_000
config.HOME = base / "home"  # the agent's own folder, and names Windows would rewrite onto another file
for bad in [config.HOME / "backend/main.py", config.HOME / "backend/test_agent.py", config.HOME / "Backend/Main.PY", config.HOME / "backend/tools/x.py", config.HOME / "run.sh", config.HOME / ".venv/x.py", base / "app/n.py.", base / "app/n.py::$DATA", base / "app/sub /a.py"]:
    try:
        w(str(bad), "always")
        raise SystemExit(f"bad write not caught: {bad}")
    except AssertionError:
        pass
assert w(str(config.HOME / "web/src/App.tsx"), "always").startswith("wrote")  # the agent may edit its UI, just not its own code/state
assert cmd("sleep 5", "once").startswith("TIMED OUT")
assert cmd("bash -c 'ping -n 64 127.0.0.4 >/dev/null &'; sleep 60", "once").startswith("TIMED OUT")  # a timeout ends the orphaned ping too: its parent bash is gone, taskkill /T couldn't reach it
config.save_memory(["likes green", "lives in BA"]) or None
assert config.memory_facts() == ["likes green", "lives in BA"]
# the Memory card: /api/memory costs each fact (exact on Local, 1 token per 4 chars here), lists notes and reads the project's AGENT.md
mp = base / "memp"; mp.mkdir(exist_ok=True); (mp / "AGENT.md").write_text("x" * 40, "utf-8")
m = main.api_memory(mp.as_posix())
assert m == {"use": True, "exact": True, "facts": [{"text": "likes green", "tokens": 3}, {"text": "lives in BA", "tokens": 3}], "notes": [], "agent": 10}, m
assert main.api_memory()["agent"] is None
np = base / "memnone"; np.mkdir(exist_ok=True); assert main.api_memory(np.as_posix())["agent"] is None  # a project without AGENT.md is a card without that line, not a 500
real_tokens = llm.tokens
def no_server(t, strata=False): raise OSError("down")
llm.tokens = no_server
m = main.api_memory()
llm.tokens = real_tokens
assert m["exact"] is False and all(f["tokens"] > 0 for f in m["facts"])  # no model server: estimates, flagged
for bad in [lambda: main.api_memory("C:/Windows")]:
    try: bad(); raise SystemExit("outside folder not caught")
    except AssertionError: pass
# add (a short fact, or a long one as a note) and remove (by text)
assert main.api_memory_add("likes tea") == {"text": "remembered"} and config.memory_facts()[-1] == "likes tea"
assert main.api_memory_add("t" * 201)["text"].startswith("remembered (note") and main.api_memory()["notes"] == ["t" * 201]
assert main.api_memory_remove("likes tea") == {"ok": True} and config.memory_facts() == ["likes green", "lives in BA"]
try: main.api_memory_remove("likes tea"); raise SystemExit("removing a missing fact not caught")
except AssertionError: pass
# Move to notes saves the note FIRST: when the save fails the fact is still there; when only the removal fails a retry reuses the note
config.MEMORY_NOTES.unlink(), history.index_memory([])
real_note, real_save = config.save_memory_note, config.save_memory
def seen_note(t, b): assert config.memory_facts() == ["likes green", "lives in BA"], "fact removed before its note was saved"; return real_note(t, b)
config.save_memory_note = seen_note
assert main.api_memory_note("likes green") == {"title": "likes green"} and config.memory_facts() == ["lives in BA"] and config.memory_notes() == [{"title": "likes green", "body": "likes green"}]
config.save_memory(["likes green", "lives in BA"])
def broken(t, b): raise OSError("embedder down")
config.save_memory_note, config.MEMORY_NOTES = broken, base / "memory_notes2.md"
try: main.api_memory_note("lives in BA"); raise SystemExit("failed note save not caught")
except OSError: pass
assert config.memory_facts() == ["likes green", "lives in BA"]  # nothing lost
config.save_memory_note, config.MEMORY_NOTES = real_note, base / "memory_notes.md"
def no_remove(f): raise OSError("disk full")
config.save_memory = no_remove
try: main.api_memory_note("lives in BA"); raise SystemExit("failed removal not caught")
except OSError: pass
config.save_memory = real_save
assert config.memory_facts() == ["likes green", "lives in BA"] and [n["title"] for n in config.memory_notes()] == ["likes green", "lives in BA"]  # note saved, fact kept
assert main.api_memory_note("lives in BA") == {"title": "lives in BA"} and [n["title"] for n in config.memory_notes()] == ["likes green", "lives in BA"]  # the retry reuses the note
config.save_memory(["same", "other"]); config.save_memory_note("same", "different body")
assert main.api_memory_note("same") == {"title": "same (2)"} and [n["body"] for n in config.memory_notes()][-2:] == ["different body", "same"]  # never replaces another note
config.MEMORY_NOTES.unlink(), history.index_memory([])
config.save_memory(["likes green", "lives in BA"])
config.save_settings({"cmd_timeout": 3}), config.save_settings({"cmd_timeout": 2})
assert config.cfg()["cmd_timeout"] == 2 and config.cfg()["system_prompt"] == config.SYSTEM
config.save_settings({"instructions": "be brief", "use_memory": False})  # merged: cmd_timeout kept
assert config.cfg()["cmd_timeout"] == 2 and loop.system_prompt() == dated + "\n\nThe user's instructions:\nbe brief"
config.save_settings({"instructions": "", "use_memory": True})
assert loop.system_prompt().endswith("- likes green\n- lives in BA\n")
config.save_settings({"temperature": 1}); assert config.cfg()["temperature"] == 1  # an int is fine for a float setting
config.save_settings({"result_chars": 1000}); assert config.clip("a" * 1001).endswith("showing 1000 of 1001 chars]")
config.save_settings({"page_chars": 10**9}); assert config.cfg()["page_chars"] == 10**9; config.save_settings({"page_chars": 8000})  # the limits have no max
for bad in [lambda: config.save_settings({"page_chars": -1}), lambda: config.save_settings({"temperature": 3}), lambda: config.save_settings({"search_results": 0}), lambda: config.save_settings({"top_p": True}), lambda: config.save_settings({"cache_days": 1.5}),
            lambda: config.save_settings({"cmd_timeout": 0}), lambda: config.save_settings({"use_memory": 1}), lambda: config.save_settings({"nope": 1}), lambda: config.save_memory(["a\nb"]),
            lambda: config.save_perms({(base / "app/sub").as_posix(): {"allow": []}}), lambda: config.save_perms({(base / "app").as_posix(): {"allow": [""]}})]:
    try:
        bad()
        raise SystemExit("bad settings not caught")
    except AssertionError:
        pass
tools.shell.SERVER_WARMUP = 1  # background commands: start (asks like any command), output while running, stop kills it
srv = lambda c: asyncio.run((setattr(tools.guard, "approve", answer("once")), tools.shell.run_command(c, str(base / "app"), None, True))[1])
out = srv("echo up; sleep 30")
sid = out.split()[2]
assert out.startswith("background id ") and "running;" in out and "up" in out, out
proc = tools.shell.SERVERS[sid]["proc"]
assert tools.shell.stop_command(sid) == f"background command {sid} stopped" and proc.wait(5) is not None and sid not in tools.shell.SERVERS
alive = lambda m: subprocess.run(["powershell", "-NoProfile", "-c", f"(Get-CimInstance Win32_Process | ? CommandLine -like '*{m[:-1]}[{m[-1]}]*' | measure).Count"], capture_output=True, text=True).stdout.strip() != "0"
sid = srv("bash -c 'ping -n 63 127.0.0.3 >/dev/null &'; sleep 60").split()[2]  # an orphan: the inner bash exits, so ping's parent is gone and taskkill /T couldn't reach it
assert alive("127.0.0.3")
tools.shell.stop_command(sid)
time.sleep(1)
assert not alive("127.0.0.3") and not alive("127.0.0.4"), "stop_command/timeout left a ping running"
assert "exited with code 3" in tools.shell.command_output(srv("exit 3").split()[2])
try:
    tools.shell.command_output("nope")
    raise SystemExit("unknown server not caught")
except AssertionError:
    pass
ed = lambda path, old, new, choice="deny": asyncio.run((setattr(tools.guard, "approve", answer(choice)), tools.write.edit_file(path, old, new, None))[1])
f = str(base / "app/e.py")  # edit_file: exactly-once replace in a writable project, through write_any's guards
(base / "app/e.py").write_text("a = 1\nb = 2\nb = 2\n")
assert ed(f, "a = 1", "a = 10") == f"edited {f}: replaced 5 chars with 6" and (base / "app/e.py").read_text() == "a = 10\nb = 2\nb = 2\n"
for old, msg in [("zzz", "not found"), ("b = 2", "occurs 2 times"), ("", "empty")]:
    try:
        ed(f, old, "x")
        raise SystemExit(f"bad edit not caught: {old!r}")
    except AssertionError as e:
        assert msg in str(e), e
for nl in ("\r\n", "\n"):  # line endings survive an edit, whichever the file has; the model always matches on \n
    (base / "app/nl.py").write_bytes(f"x = 1{nl}y = 2{nl}".encode())
    assert ed(str(base / "app/nl.py"), "x = 1\ny", "x = 3\nz").startswith("edited") and (base / "app/nl.py").read_bytes() == f"x = 3{nl}z = 2{nl}".encode()
(base / "fresh").mkdir()  # not yet writable: denied, file untouched
(base / "fresh/n.py").write_text("n = 1")
assert ed(str(base / "fresh/n.py"), "n = 1", "n = 2") == tools.guard.DENIED and (base / "fresh/n.py").read_text() == "n = 1"
(base / "app/ap.txt").write_text("a\nb\n")  # write_file append=true: adds to the end, reports the total; a missing file fails
assert asyncio.run(tools.write.write_any(str(base / "app/ap.txt"), "c\nd\n", None, append=True)) == f"appended 2 lines: {(base / 'app/ap.txt').as_posix()} now has 4 lines" and (base / "app/ap.txt").read_text() == "a\nb\nc\nd\n"
try:
    asyncio.run(tools.write.write_any(str(base / "app/none.txt"), "x", None, append=True))
    raise SystemExit("append to a missing file not caught")
except AssertionError as e:
    assert "append needs an existing file" in str(e), e
for run, msg in [(lambda: tools.write.write_any(f, (base / "app/e.py").read_text(newline=""), None), "no change"), (lambda: tools.write.write_any(f, "", None, append=True), "no change"), (lambda: tools.write.edit_file(f, "a = 10", "a = 10", None), "identical")]:  # a write that changes nothing is an ERROR, not a success
    try:
        asyncio.run(run())
        raise SystemExit(f"no-op write not caught: {msg}")
    except AssertionError as e:
        assert msg in str(e), e
(base / "app/node_modules").mkdir()  # search / find_files: path:line, pruning, secrets, bad regex
(base / "app/node_modules/dep.py").write_text("b = 2\n")
assert tools.search.search("b = 2", "app") == "e.py:2: b = 2\ne.py:3: b = 2", tools.search.search("b = 2", "app")  # .env and node_modules left out
assert tools.search.search("KEY", "app") == "no matches" and tools.search.search("b = 2", "app", "*.md") == "no matches"
assert tools.search.find_files("*.py", "app").splitlines() == ["a.py", "b.py", "e.py", "nl.py"] and tools.search.find_files("*.nope") == "no files"
try:
    tools.search.search("(")
    raise SystemExit("bad regex not caught")
except AssertionError:
    pass
assert "Current project: C:/p" in loop.system_prompt("C:/p") and "no AGENT.md yet" in loop.system_prompt("C:/p") and "`check: <command>`" in loop.system_prompt("C:/p")
import json  # working context: replay, named elision, msgs in history
call = lambda i, n, a: {"id": i, "type": "function", "function": {"name": n, "arguments": a}}
turn = [{"role": "assistant", "content": None, "reasoning_content": "hmm", "tool_calls": [call("c1", "write_file", json.dumps({"path": "a.py", "content": "x" * 600})), call("c2", "read_file", "{bad json")]},
        {"role": "tool", "tool_call_id": "c1", "content": "y" * 2500}, {"role": "tool", "tool_call_id": "c2", "content": "short"}]
pair = {"question": "q", "answer": "a"}
assert loop.replay([pair]) == [{"role": "user", "content": "q"}, {"role": "assistant", "content": "a"}]
assert loop.replay([pair | {"msgs": turn}, pair]) == [{"role": "user", "content": "q"}, *turn, {"role": "assistant", "content": "a"}] + loop.replay([pair])
assert "reasoning_content" not in loop.replay([pair | {"msgs": turn}], keep_reasoning=False)[1] and "reasoning_content" in turn[0]  # non-llama replay strips reasoning without mutating saved turn
cm = turn
tm = [{"role": "assistant", "content": None, "tool_calls": [call("c1", "read_file", '{"path": "' + "p" * 200 + '"}')]}, {"role": "tool", "tool_call_id": "c1", "content": "x" * 100},
      {"role": "tool", "tool_call_id": "zz", "content": "x" * 100}, {"role": "tool", "tool_call_id": "c3", "content": "x" * 100}]
loop.trim_history(tm, 1000, llm.tokens)
assert tm[1]["content"] == '[ELIDED: output of read_file {"path": "' + "p" * 90 + ' removed to fit context; call it again if needed]', tm[1]
assert tm[2]["content"] == "[ELIDED: old tool output removed to fit context]" and tm[3]["content"] == "x" * 100  # unmatched: generic; newest kept
history.add_to_history("7", "q", "a", [], {}), history.add_to_history("7", "q", "a", [], {}, cm)
assert "msgs" not in history.turns("7")[0] and history.turns("7")[1]["msgs"] == cm
assert history.search("read_file")[0]["chat"] == "7" and not history.search("read_file")[0]["web"]  # tool calls and results are indexed
history.add_to_history("7", "q", "a", [], {}, [{"role": "assistant", "content": None, "tool_calls": [call("c9", "web_search", "{}")]}])
assert history.search("web_search")[0]["web"]
for t in ['"', "*", "(", "-", "NEAR", "a:b", 'x" OR "y', "NEAR(a b)"]:  # FTS syntax in the query is plain text
    history.search(t)
try:
    history.search("  ")
    raise SystemExit("empty query not caught")
except AssertionError:
    pass
history.add_to_history("8", "first zebra", "a", [], {}), [history.add_to_history("8", f"k{i}", "a", [], {}) for i in range(3)]  # compact: hidden but searchable
history.compact_chat("8", "SUMMARY", 2)
assert [t["question"] for t in history.turns("8")] == ["first zebra", "k1", "k2"] and history.turns("8")[0]["answer"] == "SUMMARY"
assert [c for c in history.chats() if c["id"] == "8"] == [{"id": "8", "title": "first zebra", "count": 3, "web": False}] and history.search("k0")[0]["chat"] == "8"
history.add_to_history("8", "w", "a", [], {}, [{"role": "assistant", "tool_calls": [{"function": {"name": "web_search", "arguments": "{}"}}]}])
assert [c["web"] for c in history.chats() if c["id"] == "8"] == [True]  # one web turn marks the chat
history.compact_chat("8", "ALL_SUMMARY", 0)  # keep=0 compacts every turn into one summary, preserving title and web flag
assert [t["question"] for t in history.turns("8")] == ["first zebra"] and history.turns("8")[0]["answer"] == "ALL_SUMMARY"
assert [c for c in history.chats() if c["id"] == "8"] == [{"id": "8", "title": "first zebra", "count": 1, "web": True}]
t2 = history.add_to_history("8", "second msg", "a2", [], {})
history.add_to_history("8", "third msg", "a3", [], {})
assert [t["question"] for t in history.truncate_from("8", t2)] == ["first zebra"]
history.delete_chat("8")
assert history.search("zebra") == [] and history.search("SUMMARY") == []
history.add_to_history("r1", "quokka habitat", "plain answer", [], {}), history.add_to_history("r2", "quokka diet", "web answer", [], {}, [{"role": "assistant", "content": None, "tool_calls": [call("c8", "read_page", "{}")]}])
config.RUN.set({"web": False, "checkpointed": set(), "chat": "r2"})  # recall: finds by keyword, skips the current chat, taints only on web turns
r = tools.recall.recall("quokka")
assert "chat r1: quokka habitat" in r and "r2" not in r and not config.RUN.get()["web"] and tools.recall.recall("nonexistentword").startswith("Nothing found")
config.RUN.set({"web": False, "checkpointed": set(), "chat": "r1"})
assert "chat r2: quokka diet" in tools.recall.recall("quokka") and config.RUN.get()["web"]
history.add_to_history("v1", "my bike chain snapped, how do I fix it", "Push out the broken link's pin with a chain tool.", [], {}, [{"role": "assistant", "content": None, "tool_calls": [call("c9", "read_page", "{}")]}])
config.RUN.set({"web": False, "checkpointed": set(), "chat": "v2"})  # vector side: a paraphrase with no shared keyword, and its web turn still taints
assert history.search("repairing a broken bicycle") == [] and "chat v1: my bike chain" in tools.recall.recall("repairing a broken bicycle") and config.RUN.get()["web"]
import subprocess  # trust mode: save_perms, taint, trusted projects skip command approval; checkpoint before the first change
pa, tr, gp = [(base / n).as_posix() for n in ("app", "tr", "gp")]
for n in ("tr", "gp"):
    (base / n).mkdir()
config.save_perms({tr: {"allow": [], "trust": True}, pa: {"allow": []}})
assert config.load_perms()[tr] == {"allow": [], "trust": True}
config.grant(tr, "echo hi")
assert {k: v for k, v in config.load_perms()[tr].items() if k != "meta"} == {"allow": ["echo hi"], "trust": True} and "trust" not in config.load_perms()[pa]
assert {p["path"]: p["trusted"] for p in main.status()["projects"] if p["path"] in (pa, tr)} == {pa: False, tr: True}
for bad in [{"allow": [], "trust": "yes"}, {"allow": [], "trust": 1}, {"allow": [], "x": 1}, {"trust": True}]:
    try:
        config.save_perms({tr: bad})
        raise SystemExit(f"bad perms not caught: {bad}")
    except AssertionError:
        pass
config.RUN.set({"web": False, "checkpointed": set()})
ran = lambda c, d: asyncio.run((setattr(tools.guard, "approve", answer("deny")), tools.shell.run_command(c, d, None))[1])
asked.clear()
assert ran("echo free", str(base / "tr")).startswith("exit code 0") and ran("echo a && echo b", str(base / "tr")).startswith("exit code 0") and not asked  # trusted
assert ran("echo free", str(base / "app")) == tools.guard.DENIED and len(asked) == 1 and "trust is paused" not in str(asked)  # untrusted: asks as before
# grant() records who/when; save_perms takes the new shapes, prunes meta of removed items, refuses bad ones; "*" = prefixes for every project
config.RUN.set({"web": False, "checkpointed": set(), "chat": "c1", "title": "hello"})
perms0 = config.load_perms()
config.grant(pa, "echo m")
config.grant(pa, trust=True)
m = config.load_perms()[pa]["meta"]
def sans_at(meta):  # each grant stamps its own second, so check the format per entry and compare the rest
    assert all(len(e["at"]) == 19 for e in meta.values())
    return {k: {f: v for f, v in e.items() if f != "at"} for k, e in meta.items()}
who = {"chat": "c1", "title": "hello"}
assert sans_at(m) == {"cmd:echo m": who, "trust": who}  # pa was writable already: no "write" mark
config.grant(gp)
assert sans_at(config.load_perms()[gp]["meta"]) == {"write": who}
M = {"at": "t", "chat": None, "title": ""}
good = {"*": {"allow": ["echo a"], "meta": {"cmd:echo a": M}}, pa: {"allow": ["x"], "trust": True, "meta": {"write": M, "trust": M, "cmd:x": M}}}
config.save_perms(good)
assert config.load_perms() == good
config.save_perms({pa: {"allow": [], "meta": {"cmd:gone": M, "trust": M, "write": M}}, "*": {"allow": [], "meta": {"write": M}}})
assert config.load_perms() == {pa: {"allow": [], "meta": {"write": M}}, "*": {"allow": [], "meta": {}}}  # stale meta pruned
for bad in [{"*": {"allow": [], "trust": True}}, {"*": {"allow": [], "x": 1}}, {pa: {"allow": [], "meta": []}}, {pa: {"allow": [], "meta": {"write": {"at": 1, "chat": None, "title": ""}}}},
            {pa: {"allow": [], "meta": {"write": {"at": "t", "chat": None}}}}, {pa: {"allow": [], "meta": {"write": {**M, "extra": 1}}}}, {pa: {"meta": {}}}]:
    try:
        config.save_perms(bad)
        raise SystemExit(f"bad perms not caught: {bad}")
    except AssertionError:
        pass
config.save_perms(perms0)
(base / "ev").mkdir()
ev_dir, ask = str(base / "ev"), lambda c, choice: asyncio.run((setattr(tools.guard, "approve", answer(choice)), tools.shell.run_command(c, ev_dir, None))[1])
asked.clear()
assert ask("echo q2", "everywhere").startswith("exit code 0") and list(asked[-1])[:3] == ["once", "always", "everywhere"] and "every project" in asked[-1]["everywhere"]
assert config.load_perms()["*"]["allow"] == ["echo q2"] and (base / "ev").as_posix() not in config.load_perms()  # granted for all, nothing for the project
meta = config.load_perms()["*"]["meta"]["cmd:echo q2"]
assert meta == {"at": meta["at"], "chat": "c1", "title": "hello"}
asked.clear()
assert ask("echo q2 again", "deny").startswith("exit code 0") and ask("echo q2", "deny").startswith("exit code 0") and not asked  # runs in another project, no ask
assert ask("echo q2 && echo y", "deny") == tools.guard.DENIED and asked and "everywhere" not in asked[-1]  # chained still asks
assert "*" not in [p["path"] for p in main.status()["projects"]] and all(p["path"].startswith(base.as_posix()) for p in main.status()["projects"])
config.save_perms(perms0)
config.WORKDIR.set(c7); asked.clear()  # no cwd: a command runs in the chat folder
assert asyncio.run((setattr(tools.guard, "approve", answer("once")), tools.shell.run_command("$PWD.Path", emit=None))[1]).endswith("\\7\n") and list(asked[-1]) == ["once", "everywhere", "deny"]  # no "Always" on a folder deleted with its chat (and "auto" stays hidden until the 3rd prompt)
config.WORKDIR.set(base)
assert config.project_of(c7 / "a/b.txt") == c7.as_posix()  # a chat folder is its own project
for bad in [lambda: config.project_of(config.TMP.parent / "x"), lambda: config.project_of(config.TMP), lambda: config.grant(c7.as_posix()), lambda: config.save_perms({c7.as_posix(): {"allow": []}})]:  # outside both roots (AssertionError, not ValueError), the TMP root, no grants on a chat folder
    try:
        bad()
        raise SystemExit("chat folder rules not enforced")
    except AssertionError:
        pass
asyncio.run(tools.checkpoint.checkpoint_once(c7.as_posix(), None))
assert not (c7 / ".git").exists() and c7.as_posix() not in config.load_perms()  # no snapshot repo for a folder that is deleted
for c in (c7, c8): shutil.rmtree(c)
config.RUN.set({"web": True, "checkpointed": set()})  # tainted: asks, says why
texts = []
tools.guard.approve = lambda emit, text, options: texts.append(text) or asyncio.sleep(0, "deny")
assert asyncio.run(tools.shell.run_command("echo free", str(base / "tr"), None)) == tools.guard.DENIED and "trust is paused" in texts[-1] and "web content" in texts[-1]
subprocess.run(["git", "init", "-q"], cwd=gp, check=True)  # checkpoint: one ref per run and project, pre-write content, index untouched
(base / "gp/f.txt").write_text("before")
config.grant(gp)
config.RUN.set({"web": False, "checkpointed": set()})
lines = []
wg = lambda text: asyncio.run((setattr(tools.guard, "approve", answer("deny")), tools.write.write_any(f"{gp}/f.txt", text, lines.append))[1])
git = lambda *a: subprocess.run(["git", *a], cwd=gp, capture_output=True, text=True, check=True).stdout.strip()
assert wg("one").startswith("wrote") and wg("two").startswith("wrote") and (base / "gp/f.txt").read_text() == "two"
refs = git("for-each-ref", "--format=%(refname)", "refs/agent").splitlines()
assert len(refs) == 1 and refs[0].startswith("refs/agent/") and git("show", f"{refs[0]}:f.txt") == "before", refs
assert [l["type"] for l in lines] == ["nar", "diff", "diff"] and refs[0] in lines[0]["text"] and f"main.py undo {gp} {refs[0]}" in lines[0]["text"], lines
assert lines[1]["text"].splitlines()[-2:] == ["-before", "+one"] and f"+++ {gp}/f.txt" in lines[1]["text"]  # each write shows what changed
assert git("status", "--porcelain") == "?? f.txt"  # not staged: the index is as the user left it
asyncio.run(tools.write.write_any(f"{gp}/new/n.txt", "x", lines.append))  # undo: changes reverted, files created since removed, index still untouched
assert tools.checkpoint.undo(gp) == f"{gp} restored to {refs[0]}" and (base / "gp/f.txt").read_text() == "before" and not (base / "gp/new").exists()
assert git("status", "--porcelain") == "?? f.txt"
assert wg("three").startswith("wrote") and main.api_undo(chat="u", project=gp, ref=refs[0]) == {"ok": True, "text": f"{gp} restored to {refs[0]}"} and (base / "gp/f.txt").read_text() == "before"  # the Undo button's endpoint
import time  # only the newest KEEP checkpoints stay
tools.checkpoint.KEEP = 2
for _ in range(3):
    tools.checkpoint.checkpoint(gp)
assert len(git("for-each-ref", "refs/agent").splitlines()) == 2
config.RUN.set({"web": False, "checkpointed": set()})  # a fetching command taints the run: the next command asks again
asked.clear()
assert ran("curl --version", str(base / "tr")).startswith("exit code 0") and not asked and ran("echo free", str(base / "tr")) == tools.guard.DENIED and len(asked) == 1
config.RUN.set({"web": False, "checkpointed": set()})  # no .git: snapshot kept outside the project, once per run; undo works the same
lines.clear()
assert asyncio.run(tools.write.write_any(f"{tr}/f.txt", "x", lines.append)).startswith("wrote") and asyncio.run(tools.write.write_any(f"{tr}/g.txt", "x", lines.append)).startswith("wrote")
assert [l["type"] for l in lines] == ["nar", "diff", "diff"] and lines[0]["text"].startswith("checkpoint refs/agent/") and not (base / "tr/.git").exists() and (base / "tr/.rienda/checkpoints").is_dir(), lines
assert tools.checkpoint.undo(tr).startswith(f"{tr} restored") and not (base / "tr/f.txt").exists() and not (base / "tr/g.txt").exists()
# P4: .rienda ignores itself and is never snapshotted; an upload there survives checkpoint + undo; the old global repo moves in; Rienda's state is not writable
up = base / "up4"; up.mkdir(); (up / "a.txt").write_text("a\n"); (up / ".gitignore").write_text("*.log\n")
r = main.api_upload(name="n.txt", content="x", project=up.as_posix())  # first creator of .rienda: an upload
assert (up / ".rienda/.gitignore").read_text() == "*\n" and (up / ".gitignore").read_text() == "*.log\n"
config.RUN.set({"web": False, "checkpointed": set()}); tools.checkpoint.checkpoint(up.as_posix()); (up / "b.txt").write_text("b\n")
tools.checkpoint.checkpoint(up.as_posix())
refs4 = sorted(tools.checkpoint.git(up.as_posix(), "for-each-ref", "--format=%(refname)", "refs/agent").splitlines())
assert (up / ".rienda/checkpoints").is_dir() and not any(".rienda" in l for l in tools.checkpoint.git(up.as_posix(), "ls-tree", "-r", "--name-only", refs4[-1]).splitlines())  # the second checkpoint holds no .rienda
assert ".rienda/" in tools.checkpoint.ignored(up.as_posix()) and ".rienda" not in [x["name"] for x in main.api_tree(project=up.as_posix())]
tools.checkpoint.undo(up.as_posix(), refs4[0])
assert not (up / "b.txt").exists() and Path(r["path"]).read_text() == "x" and (up / ".rienda/.gitignore").is_file()  # undo removed b.txt, kept the attachment
ug = base / "up5"; ug.mkdir(); subprocess.run(["git", "init", "-q"], cwd=ug, check=True); (ug / "a.txt").write_text("a\n")  # git-backed: .rienda stays out of git status
r = main.api_upload(name="n.txt", content="y", project=ug.as_posix()); tools.checkpoint.checkpoint(ug.as_posix()); (ug / "b.txt").write_text("b\n"); tools.checkpoint.undo(ug.as_posix())
assert Path(r["path"]).read_text() == "y" and not (ug / "b.txt").exists() and ".rienda" not in tools.checkpoint.git(ug.as_posix(), "status", "--porcelain")
assert ".rienda" not in tools.search.find_files("*", up.as_posix())  # find_files/search skip it
for bad in [".rienda/checkpoints/x", ".rienda/.gitignore", ".rienda/other"]:
    try: asyncio.run(tools.write.write_any(f"{up.as_posix()}/{bad}", "x", lines.append)); raise SystemExit(f"write to {bad} not refused")
    except AssertionError: pass
# P5: a write under <project>/.rienda/out is free (no ask, no checkpoint, .gitignore made); any other write in the project still asks; its files stay listed and linked
p5 = base / "p5"; p5.mkdir(); (p5 / "src").mkdir(); texts.clear(); config.RUN.set({"web": False, "checkpointed": set()})
r5 = asyncio.run(tools.write.write_any(f"{p5.as_posix()}/.rienda/out/sub/r.md", "hi", lines.append))
assert r5.startswith("wrote") and not texts and not tools.checkpoint.has_repo(p5.as_posix()) and (p5 / ".rienda/.gitignore").read_text() == "*\n" and (p5 / ".rienda/out/sub/r.md").read_text() == "hi"
assert asyncio.run(tools.write.write_any(f"{p5.as_posix()}/src/x.py", "x", lines.append)) == tools.guard.DENIED and not (p5 / "src/x.py").exists()  # the same project, outside .rienda/out: asks
assert [f["name"] for f in main.api_files(p5.as_posix())] == [".rienda/out/sub/r.md"] and main.api_files(p5.as_posix())[0]["url"].endswith("/p5/.rienda/out/sub/r.md")
assert [x["name"] for x in main.api_tree(project=p5.as_posix())] == [".rienda/out", "src"] and [x["name"] for x in main.api_tree(project=p5.as_posix(), dir=".rienda/out")] == [".rienda/out/sub"] and [x["name"] for x in main.api_tree(project=p5.as_posix(), dir=".rienda/out/sub")] == [".rienda/out/sub/r.md"]
assert main.servable((p5 / ".rienda/out/sub/r.md").resolve())  # the chat link (/local/...) and api_open serve it
tools.checkpoint.checkpoint(p5.as_posix())  # a checkpoint exists now: the panel's +N -M must not git add the ignored file
assert [f["name"] for f in main.api_files(p5.as_posix())] == [".rienda/out/sub/r.md"]
assert main.api_diff(project=p5.as_posix(), chat="p5", path=(p5 / ".rienda/out/sub/r.md").as_posix()) == {}  # the pane's Diff: outputs have none, not an error
q5 = Path(tempfile.mkdtemp(dir=base)); texts.clear()  # the bare .rienda/out path is not a free file: it asks
assert asyncio.run(tools.write.write_any(f"{q5.as_posix()}/.rienda/out", "x", lines.append)) == tools.guard.DENIED and not (q5 / ".rienda/out").exists()
for bad in [{"dir": ".rienda"}, {"dir": ".rienda/checkpoints"}, {"dir": ".rienda/out/../checkpoints"}]:
    try: main.api_tree(project=p5.as_posix(), **bad); raise SystemExit(f"tree listed {bad}")
    except AssertionError: pass
assert ".rienda/out" in config.SYSTEM and ".rienda/out" in tools.guard.WS_PATH
(base / "tr/f.txt").write_text("x\ny\n"); (base / "tr/h.txt").write_text("keep")  # files panel: +N -M and the patch against the newest checkpoint, bare repo
tools.checkpoint.checkpoint(tr)
(base / "tr/f.txt").write_text("x\nz\nw\n"); (base / "tr/n.txt").write_text("diff --git a/q b/q\n")  # a header-like line inside a file must not split the patch
fl = {f["name"]: f for f in main.api_files(tr)}
assert (fl["f.txt"]["adds"], fl["f.txt"]["dels"]) == (2, 1) and "+z" in fl["f.txt"]["diff"] and (fl["n.txt"]["adds"], fl["n.txt"]["dels"]) == (1, 0) and "adds" not in fl["h.txt"], fl
(base / "tr/.gitignore").write_text("*.log\n"); (base / "tr/x.log").write_text("l\n")  # no .git, but the snapshot repo's git add honours a .gitignore too
assert "x.log" not in [f["name"] for f in main.api_files(tr)]
(base / "gp/f.txt").write_text("q\n"); tools.checkpoint.checkpoint(gp); (base / "gp/f.txt").write_text("r\n")  # own .git: same, user's index untouched
assert main.api_files(gp)[0]["name"] == "f.txt" and main.api_files(gp)[0]["adds"] == 1 and git("status", "--porcelain") == "?? f.txt"
(base / "gp/.git/info/exclude").write_text("*.log\n"); (base / "gp/x.log").write_text("l\n")  # a gitignored file (git add would refuse it)
assert [f["name"] for f in main.api_files(gp)] == ["f.txt"]  # not listed at all
# /api/tree: one folder, folders first, without what /api/files hides; refuses a path out of the workspace and a hidden folder
for n in ("sub", "Zdir", "node_modules"): (base / "tr" / n).mkdir()
(base / "tr/sub/in.txt").write_text("i\n"); (base / "tr/.env").write_text("k=1\n"); (base / "tr/node_modules/m.js").write_text("m\n")
top = main.api_tree(project=tr)
assert [(x["name"], x["dir"]) for x in top][:3] == [("sub", True), ("Zdir", True), (".gitignore", False)] and not {"x.log", ".env", "node_modules"} & {x["name"] for x in top} and all("url" in x for x in top if not x["dir"]) and all("url" not in x for x in top if x["dir"]), top
assert [x["name"] for x in main.api_tree(project=tr, dir="sub")] == ["sub/in.txt"] and main.api_tree(project=tr, dir="sub")[0]["url"] == main.api_files(tr)[[f["name"] for f in main.api_files(tr)].index("sub/in.txt")]["url"]  # the same url as the Files tab: an open tab is matched by it
(base / "tr/many").mkdir()
for k in range(502): (base / f"tr/many/{k:03}.txt").write_text("x")
big = main.api_tree(project=tr, dir="many"); assert len(big) == 501 and big[-1]["more"] == 2 and "url" not in big[-1] and "more" not in big[0], big[-1]  # a cut folder says so
for bad in [dict(project=tr, dir=".."), dict(project=tr, dir="node_modules"), dict(project=tr, dir="f.txt"), dict(project="C:/Windows")]:
    try: main.api_tree(**bad); raise SystemExit(f"bad tree request not caught: {bad}")
    except AssertionError: pass
# /api/comment: the pane's "+" on a line appends a comment in the file's syntax; stale line, secret, no syntax, closing token, a project not writable, a running chat are refused; a project is snapshotted first (under the chat), out/ is free
cf = base / "tr/c.py"; cf.write_bytes(b"x = 1\r\ny = 2\n\n")
def cm(path, line, expect, comment, project=tr, chat="cc"): return main.api_comment(project=project, path=path.as_posix(), line=line, expect=expect, comment=comment, chat=chat)
assert tools.checkpoint.chat_base(tr, "cc") is None and cm(cf, 2, "y = 2", " why ")["text"] == "# why" and cf.read_bytes() == b"x = 1\r\ny = 2  # why\n\n" and tools.checkpoint.chat_base(tr, "cc")
assert cm(cf, 1, "x = 1", "a")["text"] == "# a" and cm(cf, 3, "", "note")["text"] == "# note" and cf.read_bytes() == b"x = 1  # a\r\ny = 2  # why\n# note\n", cf.read_bytes()  # a CRLF line keeps its ending, a blank line gets the comment alone
(base / "tr/s.css").write_text("a{}\n"); (base / "tr/d.json").write_text("{}\n")
free = config.chat_dir("cc") / "free.py"; free.parent.mkdir(parents=True, exist_ok=True); free.write_text("z = 1\n")  # no project: the chat folder
assert cm(base / "tr/s.css", 1, "a{}", "box")["text"] == "/* box */" and (base / "tr/s.css").read_text() == "a{}  /* box */\n" and cm(free, 1, "z = 1", "ok", project="")["text"] == "# ok" and free.read_text() == "z = 1  # ok\n"
(base / "tr/bom.py").write_bytes(b"\xef\xbb\xbfx = 1\n"); assert cm(base / "tr/bom.py", 1, "x = 1", "bom")["text"] == "# bom" and (base / "tr/bom.py").read_bytes() == b"\xef\xbb\xbfx = 1  # bom\n"  # a BOM stays, and line 1 matches what the browser shows
seed("cx")
for bad in [lambda: cm(cf, 1, "x = 1  # a", "stale?", chat="cx"), lambda: cm(cf, 1, "x = 9", "stale"), lambda: cm(cf, 9, "", "far"), lambda: cm(cf, 1, "x = 1  # a", " "), lambda: cm(cf, 1, "x = 1  # a", "two\nlines"),
            lambda: cm(base / "tr/s.css", 1, "a{}  /* box */", "bad */ close"), lambda: cm(base / "tr/d.json", 1, "{}", "no syntax"), lambda: cm(base / "tr/.env", 1, "k=1", "secret"),
            lambda: cm(base / "fresh/n.py", 1, "n = 1", "not writable", project=(base / "fresh").as_posix()), lambda: cm(Path("C:/Windows/win.ini"), 1, "", "outside"), lambda: cm(cf, 1, "x = 1  # a", "wrong project", project=pa)]:
    try: bad(); raise SystemExit("bad comment not caught")
    except AssertionError: pass
runs.RUNS.pop("cx")
for bad in [lambda: cm(cf, 1, "stale", "x", chat="fresh"), lambda: cm(base / "tr/d.json", 1, "{}", "x", chat="fresh")]:  # a refused comment leaves no checkpoint (it would take a KEEP slot, or become this chat's baseline)
    try: bad(); raise SystemExit("bad comment not caught")
    except AssertionError: pass
assert tools.checkpoint.chat_base(tr, "fresh") is None
(base / "ck").mkdir()  # check: AGENT.md's `check:` line runs for the files a step changed, with run_command's approvals; the file's own lines come first, 3000 chars at most
ck, notes, ckf = (base / "ck").as_posix(), base / "ck/AGENT.md", base / "ck/f.py"
chk = lambda text, choice="deny": asyncio.run((notes.write_text(text, newline=""), setattr(tools.guard, "approve", answer(choice)), tools.shell.check(ck, [ckf], None))[2])
asked.clear()
assert asyncio.run(tools.shell.check(ck, [ckf], None)) is None and chk("# notes\ncheck:\ncheck: \n") is None  # no AGENT.md; no command on the check lines
assert chk("check: echo hi\n") == "CHECK echo hi: denied" and len(asked) == 1  # untrusted project: asks like run_command
config.save_perms(config.load_perms() | {ck: {"allow": [], "trust": True}})
assert chk("# x\r\ncheck: exit 0\r\n") == "CHECK exit 0: exit 0"
assert tools.shell.green(ck) and (notes.write_text("check: other", "utf-8"), not tools.shell.green(ck))[1]  # green: it passed last time and AGENT.md still names that command
r = chk("check: echo 'other.txt:1 warn'; echo 'f.py:2 error'; exit 1\n")
assert r == "CHECK echo 'other.txt:1 warn'; echo 'f.py:2 error'; exit 1: exit code 1\nf.py:2 error\nother.txt:1 warn", r
cr = config.read_json(config.CHECKS)[ck]  # the project page's last check result: the command, whether it passed, the exit line and when; only while AGENT.md still names that command
assert (cr["cmd"], cr["ok"], cr["head"]) == ("echo 'other.txt:1 warn'; echo 'f.py:2 error'; exit 1", False, "exit code 1") and cr["at"] and not tools.shell.green(ck)
assert main.api_checkpoints(ck) == {"checkpoints": [], "check": {"cmd": cr["cmd"], "last": cr}} and not (base / "ck/.rienda").exists()  # asking creates no snapshot repo
notes.write_text("check: another command", "utf-8"); assert main.api_checkpoints(ck)["check"] == {"cmd": "another command", "last": None}
notes.write_text("no check line", "utf-8"); assert main.api_checkpoints(ck)["check"] == {"cmd": None, "last": None}
setrc(10_000)  # above the cap: the shell's own clip must not cut first
r = chk("check: 1..2000; echo 'f.py:9 late'; exit 1\n")
setrc(1000)
assert len(r) == 3000 and r.startswith("CHECK 1..2000; echo 'f.py:9 late'; exit 1: exit code 1\nf.py:9 late\n1\n2\n"), r
# S7: a checkpoint carries a JSON trailer (its chat and title); /api/checkpoints lists them newest first with what changed after each (until the next one, the newest until now); Restore is /api/undo without a chat id, refused while any run is active
tools.checkpoint.KEEP = 20
cp7 = base / "cp7"; cp7.mkdir(); p7 = cp7.as_posix(); (cp7 / "a.txt").write_text("one\n")
assert main.api_checkpoints(p7) == {"checkpoints": [], "check": {"cmd": None, "last": None}} and not (base / "cp7/.rienda").exists()
config.RUN.set({"web": False, "checkpointed": set(), "chat": "c7", "title": "Neutral task"}); tools.checkpoint.checkpoint(p7)
(cp7 / "a.txt").write_text("two\nthree\n"); (cp7 / "b.txt").write_text("x\n")
config.RUN.set({"web": False, "checkpointed": set(), "chat": "c8", "title": 'Say "hi" · ünï'}); tools.checkpoint.checkpoint(p7)
(cp7 / "a.txt").write_text("two\n")
old = tools.checkpoint.git(p7, "-c", "user.name=a", "-c", "user.email=a@b", "commit-tree", tools.checkpoint.git(p7, "rev-parse", sorted(tools.checkpoint.git(p7, "for-each-ref", "--format=%(refname)", "refs/agent").splitlines())[0] + "^{tree}"), "-m", "agent checkpoint")  # one made before the trailer
tools.checkpoint.git(p7, "update-ref", "refs/agent/20000101-000000", old)
got = main.api_checkpoints(p7)["checkpoints"]
assert [(c["chat"], c["title"]) for c in got] == [("c8", 'Say "hi" · ünï'), ("c7", "Neutral task"), (None, "")], got
assert [(c["files"], c["n"], c["adds"], c["dels"]) for c in got[:2]] == [(["a.txt"], 1, 0, 1), (["a.txt", "b.txt"], 2, 3, 1)], got  # the newest against the working tree, the older against the next one
assert got[0]["at"] == time.strftime("%Y-%m-%dT%H:%M:%S", time.strptime(got[0]["ref"].split("/")[-1][:15], "%Y%m%d-%H%M%S")) and set(got[0]) == {"ref", "at", "chat", "title", "files", "n", "adds", "dels"}
seed("any")
for kw, msg in [({"chat": None}, "a run is active"), ({"chat": "any"}, "chat is running")]:  # no chat id: any run may be writing here; with one: that chat
    try: main.api_undo(project=p7, ref=got[1]["ref"], **kw); raise SystemExit("restore during a run not caught")
    except AssertionError as e: assert msg in str(e)
assert (cp7 / "a.txt").read_text() == "two\n" and main.api_undo(project=p7, ref=got[1]["ref"], chat="other")["ok"]  # another chat's run is no reason to refuse that chat's Undo
runs.RUNS.pop("any")
assert (cp7 / "a.txt").read_text() == "one\n" and not (cp7 / "b.txt").exists()  # restored to c7's checkpoint: changes reverted, the file created since removed
# /api/diff: one file against the chat's first checkpoint; {} for a chat with none or a file it did not change; refuses what /api/files leaves out
assert tools.checkpoint.chat_base(p7, "c7").startswith("refs/agent/") and tools.checkpoint.chat_base(p7, "c7") < tools.checkpoint.chat_base(p7, "c8") and tools.checkpoint.chat_base(p7, "nobody") is None
ap = (cp7 / "a.txt").as_posix(); assert main.api_diff(project=p7, chat="c7", path=ap) == {}  # the file is as c7 found it
(cp7 / "a.txt").write_text("one\nextra\n"); d = main.api_diff(project=p7, chat="c7", path=ap)
assert (d["adds"], d["dels"]) == (1, 0) and d["patch"].startswith("diff --git") and "+extra" in d["patch"] and main.api_diff(project=p7, chat="nobody", path=ap) == {}, d
(cp7 / "t.txt").write_text("a\n\n"); config.RUN.set({"web": False, "checkpointed": set(), "chat": "c9", "title": "t"}); tools.checkpoint.checkpoint(p7); (cp7 / "t.txt").write_text("b\n\n")
assert main.api_diff(project=p7, chat="c9", path=(cp7 / "t.txt").as_posix())["patch"].endswith("\n "), "the trailing blank context line is kept"; (cp7 / "t.txt").unlink()  # it was stripped with the patch's whitespace: the diff's last fold then read one line too many
(cp7 / ".env").write_text("k=1\n")
for bad in [lambda: main.api_diff(project=p7, chat="c7", path=(cp7 / ".env").as_posix()), lambda: main.api_diff(project=p7, chat="c7", path="C:/Windows/win.ini"), lambda: main.api_diff(project="C:/Windows", chat="c7", path=ap)]:
    try: bad(); raise SystemExit("bad diff path not caught")
    except AssertionError: pass
(cp7 / ".env").unlink(); (cp7 / "a.txt").write_text("one\n")
for bad in [lambda: main.api_undo(project=p7, ref="--help", chat=None), lambda: main.api_undo(project=p7, ref="refs/heads/main", chat=None), lambda: main.api_checkpoints("C:/Windows")]:
    try: bad(); raise SystemExit("bad ref or folder not caught")
    except AssertionError: pass
# revoke on the project page saves the permission map without the item: a prefix, trust, or write (the whole entry); its meta goes with it
config.grant(p7, "npm test", trust=True); pm = config.load_perms()
assert set(pm[p7]["meta"]) == {"write", "cmd:npm test", "trust"}
pm[p7]["allow"].remove("npm test"); pm[p7]["trust"] = False; assert main.api_settings_save(None, pm, None) == {"ok": True}
assert config.load_perms()[p7]["allow"] == [] and not config.load_perms()[p7].get("trust") and set(config.load_perms()[p7]["meta"]) == {"write"}
pm = config.load_perms(); del pm[p7]; main.api_settings_save(None, pm, None); assert p7 not in config.load_perms()
tools.checkpoint.KEEP = 2
(base / "broken").mkdir()  # a failed checkpoint blocks the write, and every later one of the run
(base / "broken/.git").write_text("garbage")
config.grant(brk := (base / "broken").as_posix())
config.RUN.set({"web": False, "checkpointed": set()})
for n in ("a", "b"):
    try:
        asyncio.run(tools.write.write_any(f"{brk}/{n}.txt", "x", lines.append))
        raise SystemExit("failed checkpoint didn't block the write")
    except AssertionError:
        pass
assert not list((base / "broken").glob("*.txt"))
assert config.is_web("web_search") and tools.TOOLS["web_search"].schema["function"]["parameters"]["required"] == ["query"]
assert sorted(tools.TOOLS) == sorted(["list_dir", "outline", "read_file", "find_files", "search", "run_command", "command_output", "stop_command", "web_search", "fetch_page", "read_page", "remember", "recall", "delete_file", "write_file", "edit_file", "spawn_subagent", "kill_subagent", "ask_question"]), list(tools.TOOLS)
t = lambda r: {"role": r, "content": "x"}
tc = {"role": "assistant", "content": None, "tool_calls": [{"id": "1", "type": "function", "function": {"name": "f", "arguments": "{}"}}]}
assert loop.compaction_span([t("system"), t("user"), t("assistant")], 2, 6) is None  # short convo: nothing to compact
long = [t("system"), t("user"), t("assistant"), t("assistant"), tc, t("tool"), t("tool"), t("tool")] + [t("assistant")] * 5  # naive cut (index 7) lands on a tool message
assert loop.compaction_span(long, 2, 6) == (2, 4)  # walked back to the assistant(tool_calls), group stays in the tail
# multi-turn: the current task sits after past turns (lo = where this turn begins), so the task is kept verbatim, not summarized
multi = [t("system"), t("user"), t("assistant"), t("user")] + [t("assistant")] * 8  # past Q&A at 1-2, current task at 3, this turn begins at 4
assert loop.compaction_span(multi, 4, 6) == (4, 6) and multi[3]["role"] == "user"  # summarizes only [4:6]; the task at index 3 stays out of the span
bp = loop.budget_parts(multi + [t("tool")], 4, [], 1000)  # this turn begins at 4: the task is at 3, Earlier turns are 1-2
assert sum(bp.values()) == 1000 and list(bp) == ["System & tools", "Earlier turns", "Task", "Tool results", "Agent"] and bp["Tool results"] > 0, bp
# one workspace: relative paths of every file tool resolve against WORKDIR (the project), else the chat's folder
(base / "outd").mkdir()
config.chat_dir("7").mkdir(parents=True)
config.WORKDIR.set(config.chat_dir("7"))
asked.clear()
assert w("t.py", "deny").startswith("wrote") and tools.read.read_file("t.py") == "x" + EOF1 and not asked  # write then read: same file, free in the chat folder
(base / "proj").mkdir()
config.WORKDIR.set(base / "proj")
assert w("t.py", "deny") == tools.guard.DENIED and not (base / "proj/t.py").exists()  # project workspace: asks like an absolute project path
assert w("t.py", "always").startswith("wrote") and (base / "proj/t.py").exists() and tools.read.read_file("t.py") == "x" + EOF1
assert "t.py  (" in tools.read.list_dir("") and tools.search.search("x", "", "t.py") == "t.py:1: x" and tools.search.find_files("t.py") == "t.py"
asked.clear()
assert asyncio.run(tools.shell.run_command("$PWD.Path", emit=None)).endswith("proj\n") and asked  # default cwd = workspace (asks: project has no allowed prefix)
assert tools.read.read_file(str(base / "sub/r.md")) == "hi" + EOF2  # absolute still reaches elsewhere
for bad in ["../..", "C:/Windows/win.ini"]:  # and still can't leave the projects
    try:
        tools.read.read_file(bad)
        raise SystemExit(f"escape not caught: {bad}")
    except AssertionError:
        pass
config.WORKDIR.set(base / "outd")
for bad in ["../home/backend/main.py", "../home/.venv/x.py", "n.py.", "n.py::$DATA", "../memory.md"]:  # guards hold for relative paths too
    try:
        w(bad, "always")
        raise SystemExit(f"bad write not caught: {bad}")
    except AssertionError:
        pass
config.WORKDIR.set(base)
shutil.rmtree(config.chat_dir("7"))
# re-attachable runs: emit buffers events (collapsing progress/stats to the latest) and fans out to every subscriber;
# finish delivers the terminal event to subscribers, then drops the run
seed("x")
try:
    runs.emit("x", {"type": "bogus"})
    raise SystemExit("unknown event not caught")
except AssertionError:
    pass
q = asyncio.Queue()
runs.RUNS["x"].subs.add(q)
for e in [{"type": "tool"}, {"type": "progress", "gen": 1}, {"type": "progress", "gen": 2}, {"type": "stats"}, {"type": "signals", "fails": 1}, {"type": "signals", "fails": 2}]:
    runs.emit("x", e)
assert [e["type"] for e in runs.RUNS["x"].events] == ["tool", "progress", "stats", "signals"]  # buffer keeps only the latest progress/stats/signals: a reconnect replays the current score
assert runs.RUNS["x"].events[3]["fails"] == 2
assert runs.RUNS["x"].events[1]["gen"] == 2
runs.finish("x", {"type": "done"})
assert "x" not in runs.RUNS  # run dropped after finish
assert [q.get_nowait()["type"] for _ in range(q.qsize())] == ["tool", "progress", "progress", "stats", "signals", "signals", "done"]  # subs got every event + terminal
# web_search: SearXNG JSON -> numbered hits; per chat, results are cached in the DB (history.cached), 14 days
n = [0]
tools.web.urlopen = lambda url, timeout=0: (n.__setitem__(0, n[0] + 1), type("R", (), {"read": lambda s: b'{"results":[{"title":"t","url":"u","content":"c"}]}'})())[1]
history._insert("c1", "q", "a", [], {}, None)  # delete_chat below needs the chat to exist (no embedding call)
config.RUN.set({"web": False, "checkpointed": set(), "chat": None})
assert tools.web.web_search("q") == "1. t\n   u\n   c" and tools.web.web_search("q") and n[0] == 2  # no chat: never cached
config.RUN.set({"web": False, "checkpointed": set(), "chat": "c1"})
n[0] = 0
assert tools.web.web_search("cached once") == "1. t\n   u\n   c" and tools.web.web_search("cached once") and n[0] == 1  # repeat: no urlopen
config.RUN.set({"web": False, "checkpointed": set(), "chat": "c2"})
tools.web.web_search("cached once")
assert n[0] == 2  # another chat fetches again
with history.db() as c:  # backdated 15 days: a miss, so c1 fetches again
    c.execute("UPDATE cache SET created = strftime('%Y-%m-%dT%H:%M:%S+00:00', 'now', '-15 days') WHERE chat = 'c1'")
assert history.cached("c1", "web_search", "cached once") is None and history.cached("c2", "web_search", "cached once") is not None
config.RUN.set({"web": False, "checkpointed": set(), "chat": "c1"})
tools.web.web_search("cached once")
assert n[0] == 3
history.delete_chat("c1")  # deleting a chat removes its cache rows only
assert history.cached("c1", "web_search", "cached once") is None and history.cached("c2", "web_search", "cached once") is not None
with history.db() as c:
    c.execute("UPDATE cache SET created = '2000-01-01T00:00:00+00:00' WHERE chat = 'c2'")
history.conn.close(), setattr(history, "conn", None)  # reopening the DB purges stale rows
assert history.db().execute("SELECT count(*) FROM cache").fetchone()[0] == 0
# fetch_page: plain GET + article extraction; not full = the 4 best 600-char chunks by BM25 (fewer matches: earliest fill up), in document order; the text is cached per chat by URL
paras = "".join(f"<p>Paragraph {i} " + ("is about the quokka habitat and its diet. " if i in (3, 6) else f"covers unrelated topic{i}. ") + "lorem ipsum dolor sit amet " * 14 + "</p>" for i in range(8))
pages, fetched = {"https://x.test/q": f"<html><head><title>Quokka Notes</title></head><body><article><h1>Quokka Notes</h1>{paras}</article></body></html>".encode(), "https://x.test/js": b"<html><head><title>App</title></head><body><div id='root'></div></body></html>"}, []
def fake_get(req, timeout=0):
    fetched.append(req.full_url)
    if req.full_url not in pages: raise URLError("404")
    return type("R", (), {"read": lambda s, n: pages[req.full_url][:n]})()
saved_urlopen, tools.web.urlopen = tools.web.urlopen, fake_get
config.RUN.set({"web": False, "checkpointed": set(), "chat": None})
for url, msg in [("file:///etc/passwd", "not an http(s) URL"), ("https://x.test/js", "use browser_navigate"), ("https://x.test/gone", "cannot fetch https://x.test/gone (<urlopen error 404>)")]:
    try:
        tools.web.fetch_page(url, "q")
        raise SystemExit(f"fetch_page accepted {url}")
    except AssertionError as e:
        assert msg in str(e), e
assert "file:///etc/passwd" not in fetched and config.is_web("fetch_page") and tools.TOOLS["fetch_page"].schema["function"]["parameters"]["required"] == ["url", "query"]
config.RUN.set({"web": False, "checkpointed": set(), "chat": "fp1"})
out = tools.web.fetch_page("https://x.test/q", "quokka habitats")  # "habitats" matches "habitat" (porter stemming)
assert out.startswith("https://x.test/q\n\n# Quokka Notes\n\nParagraph 0 ") and out.count("Paragraph ") == 4 and out.endswith("\n[4 more chunks: call fetch_page with full=true for the whole text]")
assert [f"Paragraph {i} " in out for i in range(8)] == [True, True, False, True, False, False, True, False] and out.index("Paragraph 3 ") < out.index("Paragraph 6 ")  # both matches plus the 2 earliest chunks, in document order
assert tools.web.fetch_page("https://x.test/q", "diet").count("Paragraph ") == 4 and fetched.count("https://x.test/q") == 1  # same chat, same URL: cached
assert "[showing chars 0-1000 of" in tools.web.fetch_page("https://x.test/q", "q", full=True) and "[end of page:" in tools.web.fetch_page("https://x.test/q", "q", full=True, start=3000)
tools.web.urlopen = saved_urlopen
history.delete_chat("fp1")
# /api/compact refuses a too-short history before any model call
assert asyncio.run(main.api_compact(chat="no-such-chat-xyz"))["error"].startswith("not enough")
# rating: rate a turn, verify in turns() and search(), invalid ratings assert, boost changes ordering
history.conn.close(), setattr(history, "conn", None)
config.DB = base / "rate.db"
history.add_to_history("ra", "alpha topic unique", "good answer", [], {}), history.add_to_history("ra", "beta topic unique", "bad answer", [], {})
t_ids = [r[0] for r in history.db().execute("SELECT id FROM turns WHERE chat = 'ra' ORDER BY ord")]
history.rate_turn(t_ids[0], 1)
assert history.turns("ra")[0]["rating"] == 1
history.rate_turn(t_ids[1], -1)
assert [h for h in history.search("alpha") if h["chat"] == "ra"][0]["rating"] == 1
assert [h for h in history.search("beta") if h["chat"] == "ra"][0]["rating"] == -1
for bad in [2, "x"]:
    try:
        history.rate_turn(t_ids[0], bad)
        raise SystemExit(f"bad rating not caught: {bad}")
    except AssertionError:
        pass
try:
    history.rate_turn(999999, 1)
    raise SystemExit("unknown turn not caught")
except AssertionError:
    pass
# boost: two turns with same keyword, one rated +1 one -1; +1 comes first in hybrid(), and the order follows the votes when they are swapped
history.add_to_history("rb", "unique xylophone review", "xylophone sounds great", [], {}), history.add_to_history("rc", "unique xylophone review", "xylophone sounds great", [], {})
rb_id = history.db().execute("SELECT id FROM turns WHERE chat = 'rb' ORDER BY ord").fetchone()[0]
rc_id = history.db().execute("SELECT id FROM turns WHERE chat = 'rc' ORDER BY ord").fetchone()[0]
history.rate_turn(rb_id, 1), history.rate_turn(rc_id, -1)
order = lambda: [h["chat"] for h in history.hybrid("xylophone") if h["chat"] in ("rb", "rc")]
assert order() == ["rb", "rc"]
history.rate_turn(rb_id, -1), history.rate_turn(rc_id, 1)
assert order() == ["rc", "rb"]
# /api/clear: deletes the chat's turns+cache, resets CHAT if it was current
history.add_to_history("cl", "clearme question", "clearme answer", [], {})
history.cache_put("cl", "web_search", "k", "cached")
history.CHAT = "cl"
res = main.api_clear(chat="cl")
assert res["ok"] and res["chat"] != "cl" and history.CHAT == res["chat"]  # CHAT reset to a new id
assert history.turns("cl") == [] and history.search("clearme") == [] and history.cached("cl", "web_search", "k") is None
history.add_to_history("cl2", "stay question", "stay answer", [], {})
history.CHAT = "other"
res2 = main.api_clear(chat="cl2")
assert res2["chat"] == "other" and history.CHAT == "other"  # CHAT unchanged when clearing a different chat
# /api/sources: fetch_page rows across chats (search results excluded), one row per URL with how many chats read it and the newest read; stale rows left out; never the page text
history.cache_put("s1", "fetch_page", "https://docs.example.org/a", "SECRET PAGE TEXT"); history.cache_put("s2", "fetch_page", "https://docs.example.org/a", "SECRET PAGE TEXT")
history.cache_put("s1", "fetch_page", "https://example.net/b", "text"); history.cache_put("s1", "web_search", "https://not-a-page.example/", "hits")
with history.db() as c: c.execute("INSERT INTO cache VALUES ('s3', 'fetch_page', 'https://old.example.com/', 'x', ?)", ("2000-01-01T00:00:00+00:00",))
sr = main.api_sources()
assert sr["days"] == config.cfg()["cache_days"] and sorted((p["url"], p["chats"]) for p in sr["pages"]) == [("https://docs.example.org/a", 2), ("https://example.net/b", 1)], sr  # same-second reads: the order between them is not defined
assert all(set(p) == {"url", "chats", "last"} for p in sr["pages"]) and "SECRET" not in json.dumps(sr)
def asgi(path, method="GET", origin=None):  # one request through the live middleware: (did the app run, status, headers)
    ran, sent = [], []
    async def inner(scope, receive, send): ran.append(1); await send({"type": "http.response.start", "status": 200, "headers": []})
    async def rcv(): return {"type": "http.request"}
    async def snd(m): sent.append(m)
    asyncio.run(main._SecurityMiddleware(inner)({"type": "http", "method": method, "path": path, "headers": [(b"origin", origin.encode())] if origin else []}, rcv, snd))
    return bool(ran), sent[0]["status"], {k.decode(): v.decode() for k, v in sent[0]["headers"]}
hdr = lambda p: asgi(p)[2].get("content-security-policy", "")  # agent-made files are sandboxed, the app itself is not
assert hdr("/out/a.html").startswith("sandbox") and "allow-same-origin" not in hdr("/local/p/a.html") and hdr("/") == hdr("/api/status") == ""
# chat menu: meta merges, "" / False unset, bad keys or types refused; fork copies turns under a new id; delete drops the meta
history.add_to_history("m1", "menu question", "menu answer", [], {})
history.set_meta("m1", pinned=True, title=" Renamed ", project="C:/p/x")
history.set_meta("m1", unread=True, project="")
row = lambda i: next(c for c in history.chats() if c["id"] == i)
assert {k: row("m1").get(k) for k in ("title", "pinned", "unread", "project")} == {"title": "Renamed", "pinned": True, "unread": True, "project": None}
history.set_meta("m1", project="C:/p/x")
for bad in [{"color": "red"}, {"pinned": "yes"}]:
    try:
        history.set_meta("m1", **bad)
        raise SystemExit(f"bad meta not caught: {bad}")
    except AssertionError:
        pass
f = main.api_chat_fork(id="m1")["chat"]
assert [t["question"] for t in history.turns(f)] == ["menu question"] and row(f)["title"] == "Renamed (fork)" and history.turns("m1")
assert row(f)["project"] == "C:/p/x"  # a fork inherits the project
history.CHAT = str(int(f) + 5)  # an open unsaved chat with a higher id: a fork must not take it
assert int(main.api_chat_fork(id="m1")["chat"]) == int(f) + 6
history.delete_chat("m1")
assert not history.db().execute("SELECT 1 FROM chat_meta WHERE chat = 'm1'").fetchone()
# /api/open: Windows opens documents with their default app; programs are only shown in Explorer; nothing outside the agent's files
opened, real = [], (main.os.startfile, main.subprocess.Popen)
main.os.startfile, main.subprocess.Popen = (lambda p: opened.append(("open", p.name))), (lambda c: opened.append(("show", c)))
c7 = config.chat_dir("7"); c7.mkdir(parents=True, exist_ok=True)  # /out/ serves the chat folders of config.TMP
(c7 / "doc.html").write_text("x"), (c7 / "s.py").write_text("x")
assert [Path(r.app.directory).name for r in main.app.routes if r.path == "/out"] == ["Rienda"] and main.status()["roots"]["out"] == config.TMP.as_posix()  # the mount is bound at import, to the real temp base  # the mount and the UI's root are the temp base, not out/
main.api_open(url="/out/7/doc.html"), main.api_open(url="/out/7/s.py")
assert opened[0] == ("open", "doc.html") and opened[1][0] == "show" and "s.py" in opened[1][1]
main.api_open(url="/out/7/doc.html", reveal=True)  # reveal: a document is shown in Explorer too, not opened
assert opened[2][0] == "show" and "doc.html" in opened[2][1] and len(opened) == 3
(base / "o.txt").write_text("x")  # out/ is no longer served
for bad in ["/out/../config.py", "/out/7/../../o.txt", "/out/o.txt", "/local/ollama/config.py", "/api/status", "/out/7/nope.txt"]:
    try:
        main.api_open(url=bad)
        raise SystemExit(f"bad open not caught: {bad}")
    except AssertionError:
        pass
main.os.startfile, main.subprocess.Popen = real
# web links open in the default browser; nothing but http(s) with a host
urls, real_wb = [], main.webbrowser.open
main.webbrowser.open = urls.append
main.api_open(url="https://example.com/a?b=1")
assert urls == ["https://example.com/a?b=1"]
for bad in ["https://", "file:///C:/x", "ms-settings:"]:
    try:
        main.api_open(url=bad)
        raise SystemExit(f"bad web link not caught: {bad}")
    except AssertionError:
        pass
main.webbrowser.open = real_wb
# no project: Files lists the chat's temp folder (created on first look), urls are /out/<chat>/…; an upload lands where read_file reads it, in the temp folder or the project's .rienda/out
chat0, history.CHAT = history.CHAT, "9"
shutil.rmtree(config.chat_dir("9"), ignore_errors=True)
assert main.api_files() == [] and config.chat_dir("9").is_dir() and main.api_tree() == []
config.WORKDIR.set(config.chat_dir("9"))  # the run in this chat: read_file reaches its folder, by absolute or relative path
r = main.api_upload(name="../n.txt", content="x", project="")  # a folder in the name stays out
assert r["path"] == (config.chat_dir("9") / "attachments/n.txt").as_posix() and tools.read.read_file(r["path"]) == "x" + EOF1
assert [(f["name"], f["url"]) for f in main.api_files()] == [("attachments/n.txt", "/out/9/attachments/n.txt")] and main.api_tree(dir="attachments")[0]["url"] == "/out/9/attachments/n.txt"
assert tools.read.read_file("attachments/n.txt") == "x" + EOF1
config.WORKDIR.set(base)
pu = base / "upl"; pu.mkdir(exist_ok=True)
r = main.api_upload(name="a.txt", content="x", project=pu.as_posix())
assert r["path"] == (pu / ".rienda/out/attachments/a.txt").as_posix() and tools.read.read_file(r["path"]) == "x" + EOF1
for bad in [lambda: main.api_files(project="C:/Windows"), lambda: main.api_upload(name="a", content="x", project="C:/Windows")]:
    try: bad(); raise SystemExit("a folder outside the projects was served")
    except AssertionError: pass
history.CHAT = chat0
# a route's assert reaches the page as JSON {"error"} with status 400
r = asyncio.run(main.refused(None, AssertionError("nope")))
assert main.app.exception_handlers[AssertionError] is main.refused and r.status_code == 400 and json.loads(r.body) == {"error": "nope"}
# a POST from another origin (or a sandboxed page's "null") is refused before any route runs; the app's own origin and none at all pass
for o, ok in [("https://evil.example", False), ("null", False), (f"http://127.0.0.1:{config.PORT}", True), (None, True)]:
    ran, status, _ = asgi("/api/stop", "POST", o)
    assert ran == ok and status == (200 if ok else 403), o
# ALLOWED_HOSTS in ENV_FILE extends loopback with exact hosts only (no wildcards/schemes/ports) and feeds allowed_origins
_ah_saved = config.ENV.get("ALLOWED_HOSTS")
try:
    config.ENV.pop("ALLOWED_HOSTS", None)
    assert config.allowed_hosts() == ["127.0.0.1", "localhost"]
    config.ENV["ALLOWED_HOSTS"] = " Rienda.Example.com , 100.64.0.5, localhost, "
    assert config.allowed_hosts() == ["127.0.0.1", "localhost", "rienda.example.com", "100.64.0.5"]
    _ao = set(config.allowed_origins())
    assert {"https://rienda.example.com", "http://rienda.example.com", f"http://rienda.example.com:{config.PORT}", "https://100.64.0.5", f"http://100.64.0.5:{config.PORT}"} <= _ao
    for _bad in ("*", "*.trycloudflare.com", "https://rienda.example.com", "rienda.example.com:8000", "a..b"):
        config.ENV["ALLOWED_HOSTS"] = _bad
        try:
            config.allowed_hosts()
            raise SystemExit(f"bad ALLOWED_HOSTS not caught: {_bad}")
        except AssertionError:
            pass
finally:
    if _ah_saved is None: config.ENV.pop("ALLOWED_HOSTS", None)
    else: config.ENV["ALLOWED_HOSTS"] = _ah_saved
# clearing an unsaved chat (no turns, maybe cache rows) works; deleting an unknown chat is refused
history.cache_put("unsaved", "web_search", "k", "cached")
assert main.api_clear(chat="unsaved")["ok"] and history.cached("unsaved", "web_search", "k") is None
try:
    asyncio.run(main.api_chat_delete(id="unsaved"))
    raise SystemExit("delete of unknown chat not caught")
except AssertionError:
    pass
# Stop cancels only its own chat's run
class FakeTask:
    def __init__(self): self.cancelled = False
    def cancel(self): self.cancelled = True
seed("a").t, seed("b").t = FakeTask(), FakeTask()
assert asyncio.run(main.api_cancel(chat="a")) == {"cancelled": True} and runs.RUNS["a"].t.cancelled and not runs.RUNS["b"].t.cancelled
assert asyncio.run(main.api_cancel(chat="gone")) == {"cancelled": False}  # finished as Stop was clicked
runs.RUNS.clear()
# Answer now pressed while the model writes its 2nd tool call: generation stops, the listed call is skipped, the next step answers without tools
import contextlib, os, urllib.error
from types import SimpleNamespace as NS
ctl, streams, choices, offered, caps, lasts = {"inject": [], "answer_now": False}, [], [], [], [], []
call = lambda i, q: NS(index=i, id=f"c{i}", function=NS(name="web_search", arguments='{"query": "%s"}' % q))
chunk = lambda tcs=None, text=None, finish="stop": NS(choices=[NS(delta=NS(content=text, tool_calls=tcs), finish_reason=finish)])  # every fake stream ends the way a real one does: with a finish_reason
class Stream:
    def __init__(self, chunks, press=None): self.chunks, self.press, self.closed = chunks, press, False
    async def _gen(self):
        for i, c in enumerate(self.chunks):
            if i == self.press: ctl["answer_now"] = True
            yield c
    def __aiter__(self): return self._gen()
    async def close(self): self.closed = True
plan = [Stream([chunk([call(0, "a")]), chunk([call(1, "b")]), chunk([call(1, "")])], press=2), Stream([chunk(text="final")])]
async def create(**kw):
    choices.append(kw["tool_choice"]); caps.append(kw["max_tokens"]); offered.append({t["function"]["name"] for t in kw["tools"]}); lasts.append(kw["messages"][-1]); streams.append(plan[len(streams)]); return streams[-1]
class Client:
    def __init__(self, **kw): self.chat = NS(completions=NS(create=create))
    async def __aenter__(self): return self
    async def __aexit__(self, *a): pass
class Session:
    def __init__(self, *a): pass
    async def __aenter__(self): return self
    async def __aexit__(self, *a): pass
    async def initialize(self): pass
    async def list_tools(self): return NS(tools=[NS(name=n, description="", input_schema={}) for n in ("browser_navigate", "browser_take_screenshot")])
saved = llm.urlopen, llm.AsyncOpenAI, dispatch.stdio_client, dispatch.ClientSession
llm.AsyncOpenAI, dispatch.stdio_client, dispatch.ClientSession = Client, lambda p: contextlib.nullcontext((None, None)), Session
ev = []
answer, tr, _, _ = asyncio.run(loop.run("q", emit=ev.append, control=ctl, log=lambda s: None))
assert caps == [config.defaults()["answer_tokens"]] * 2  # every reply is capped so a step can't run into the end of the context
assert answer == "final" and choices == ["auto", "none"] and streams[0].closed  # stopped mid-step, closed so llama-server frees the slot
assert "Not verified:" in lasts[-1]["content"] and not any(e["type"] == "warn" for e in ev + tr)  # every capped turn asks for the lists; an answer the user asked for is not flagged
assert "browser_navigate" in offered[0] and "browser_take_screenshot" not in offered[0]  # only BROWSER_TOOLS reach the model
assert len(dispatch.BROWSER_TOOLS) == 6 and not {"browser_resize", "browser_emulate_media"} & dispatch.BROWSER_TOOLS and "browser_resize" not in config.SYSTEM  # 3.1: the dropped tools are neither offered nor mentioned
assert [(e["type"], e.get("step"), e["text"]) for e in ev if e["type"] in ("tool", "result")][:2] == [("tool", 1, 'web_search {"query": "a"}'), ("result", 1, "skipped: answer requested")]
assert not any(e["type"] == "tool" and e.get("step") == 2 for e in ev)  # the half-written 2nd call was dropped, never listed
assert [e["exact"] for e in ev if e["type"] == "budget"] and all(e["exact"] is True for e in ev if e["type"] == "budget")  # Local counts exactly
# a prompt that can't fit even after trimming and compaction fails loudly, before any model call
pad[0], streams[:] = 4 * 65536, []
try:
    asyncio.run(loop.run("q", emit=ev.append, control={"inject": [], "answer_now": False}, log=lambda s: None))
    raise SystemExit("oversized prompt not caught")
except AssertionError as e:
    assert f"over the {65536 - config.defaults()["answer_tokens"]}-token limit" in str(e) and not streams
pad[0] = 0
# pressed while the step's calls run: the running one finishes, the rest are skipped
ctl["answer_now"], streams[:], choices[:], ev[:] = False, [], [], []
plan = [Stream([chunk([call(0, "a")]), chunk([call(1, "b")])]), Stream([chunk(text="final")])]
real_ws = loop.TOOLS["web_search"]
def fake_ws(query): return ctl.update(answer_now=True) or f"hits for {query}"
fake_ws.__dict__.update(real_ws.__dict__)  # schema and kinds
loop.TOOLS["web_search"] = fake_ws
answer, *_ = asyncio.run(loop.run("q", emit=ev.append, control=ctl, log=lambda s: None))
loop.TOOLS["web_search"] = real_ws
assert answer == "final" and choices == ["auto", "none"]
assert [(e["step"], e["text"]) for e in ev if e["type"] == "result"] == [(1, "hits for a"), (2, "skipped: answer requested")]
# the user's approval decision stays in the saved trace (with the call's step), the open card doesn't; MCP confirm_tools included
tools.guard.approve = real_approve
(base / "ap2").mkdir()
ap2 = (base / "ap2").as_posix()
def decide(name, args, choice):
    ctl["answer_now"], streams[:], plan[:] = False, [], [Stream([chunk([NS(index=0, id="c0", function=NS(name=name, arguments=json.dumps(args)))])]), Stream([chunk(text="final")])]
    def em(e):
        if e["type"] == "confirm": tools.guard.PENDING[e["id"]][0].set_result(choice)
    return asyncio.run(loop.run("q", emit=em, control=ctl, log=lambda s: None, chat="cx"))[1]
appr = lambda trace: [e for e in trace if e["type"] in ("approval", "confirm")]
Session.call_tool = lambda self, name, args: asyncio.sleep(0, NS(content=[NS(type="text", text="ran")]))
for choice, written in [("deny", False), ("once", True), ("always", True)]:
    (base / "ap2/x.py").unlink(missing_ok=True)
    [a] = appr(decide("write_file", {"path": ap2 + "/x.py", "content": "x"}, choice))
    assert (base / "ap2/x.py").exists() == written and a == {"type": "approval", "id": a["id"], "text": a["text"], "choice": choice, "label": {"deny": "Deny", "once": "Allow once", "always": f"Always allow writing in {ap2}"}[choice], "at": a["at"], "step": 1}
    assert len(a["at"]) == 19 and ap2 in a["text"]
assert config.load_perms()[ap2]["meta"]["write"]["chat"] == "cx"  # the "always" run, recorded by chat
config.save_perms(perms0)
for choice in ("deny", "once"):
    [a] = appr(decide("browser_run_code_unsafe", {"code": "1"}, choice))
    assert (a["choice"], a["label"], a["step"]) == (choice, {"deny": "Deny", "once": "Allow"}[choice], 1)
# ask_question: offered to the run; the run waits on the question until /api/confirm brings a reply (a preset option or free text), which the model reads as the tool result
def ask_run(args, reply):
    ctl["answer_now"], streams[:], plan[:], lasts[:] = False, [], [Stream([chunk([NS(index=0, id="c0", function=NS(name="ask_question", arguments=json.dumps(args)))])]), Stream([chunk(text="final")])], []
    got = []
    def em(e):
        got.append(e)
        if e["type"] == "confirm": asyncio.get_running_loop().create_task(main.api_confirm(id=e["id"], choice=reply))
    answer, trace, *_ = asyncio.run(loop.run("q", emit=em, control=ctl, log=lambda s: None, chat="cx"))
    return answer, got, trace
for args, reply in [({"question": "Which DB?", "options": ["pg", "sqlite"]}, "pg"), ({"question": "Which DB?", "options": ["pg", "sqlite"]}, "mysql, please"), ({"question": "Which DB?"}, "pg")]:
    answer, got, trace = ask_run(args, reply)
    [q] = [e for e in got if e["type"] == "confirm"]
    assert answer == "final" and "ask_question" in offered[-2] and q.get("question") and q["text"] == "Which DB?" and set(q["options"]) == set(args.get("options", ())), q
    assert lasts[-1]["role"] == "tool" and reply in lasts[-1]["content"] and any(e["type"] == "approval" and e["choice"] == reply for e in trace) and not tools.guard.PENDING, lasts[-1]
def mcp_err(self, name, args): raise dispatch.MCPError(-32001, "timed out")
Session.call_tool = mcp_err  # an MCP protocol error is the model's tool result, not the end of the run
[r] = [e for e in decide("browser_run_code_unsafe", {"code": "1"}, "once") if e["type"] == "tool"]
assert r["out"] == "ERROR: timed out"
# file:// in the browser: only inside a project, like read_file; other URLs pass through
assert dispatch.file_outside("http://localhost:8080/x") is None and dispatch.file_outside((base / "a/x.html").as_uri()) is None
c7, c8 = config.chat_dir("7"), config.chat_dir("8")  # a no-project run's browser reads its own chat folder only
config.WORKDIR.set(c7)
assert dispatch.file_outside((c7 / "r.html").as_uri()) is None and dispatch.file_outside((c8 / "r.html").as_uri()).startswith("ERROR") and dispatch.file_outside((config.TMP / "x.html").as_uri()).startswith("ERROR")
config.WORKDIR.set(base)
assert dispatch.file_outside("FILE:///C:/Users/x/.ssh/id_rsa").startswith("ERROR") and dispatch.file_outside(base.as_uri() + "/../win.ini").startswith("ERROR")
# dispatch directly, with a fake session: a local tool in confirm_tools asks too; the Outcome says what happened; a refused file:// neither asks nor calls the session
class FakeSession:
    def __init__(self, text): self.calls, self.text = [], text
    async def call_tool(self, name, args): self.calls.append(name); return NS(content=[NS(type="text", text=self.text)])
def dcall(name, args, text="ran", choice="once"):  # -> (Outcome, the session's calls, the events of the call)
    sess, got = FakeSession(text), []
    def note(e):
        got.append(e)
        if e["type"] == "confirm": tools.guard.PENDING[e["id"]][0].set_result(choice)
    real_sess, dispatch.session = dispatch.session, lambda: contextlib.nullcontext(sess)  # the lazy browser opens its session on the first browser call, as a run's does
    try: return asyncio.run(dispatch.Dispatcher(note, dispatch.Browser({}, 8000, lazy=True)).call(name, args, 1)), sess.calls, got
    finally: dispatch.session = real_sess
# Browser.__aenter__ closes the MCP session when listing its tools fails or is cancelled (Stop)
real_session, closed = dispatch.session, []
class FakeCm:  # a class, not a generator: an unclosed generator is finalized by the loop and would hide the leak
    def __init__(self, boom): self.boom = boom
    async def __aenter__(self): return NS(list_tools=self.boom)
    async def __aexit__(self, *exc): closed.append(1)
fake_session = lambda boom: lambda: FakeCm(boom)
async def raising(): raise RuntimeError("no tools")
async def hanging(): await asyncio.sleep(60)
async def enter(): await dispatch.Browser({}, 8000).__aenter__()
for boom, exc in [(raising, RuntimeError), (hanging, asyncio.CancelledError)]:
    dispatch.session, closed[:] = fake_session(boom), []
    async def go():
        t = asyncio.ensure_future(enter()); await asyncio.sleep(0.05)
        if exc is asyncio.CancelledError: t.cancel()
        await t
    try: asyncio.run(go())
    except exc: pass
    else: raise AssertionError("no raise")
    assert closed == [1], (boom, closed)
dispatch.session = real_session
probed = []
@tools.guard.tool("probe")
def probe(): probed.append(1); return "probed"
config.save_settings({"confirm_tools": ["probe"]})
o, _, got = dcall("probe", {}, choice="deny")
assert o == dispatch.Outcome(tools.guard.DENIED, False) and not probed and [(e["type"], e["step"]) for e in got] == [("confirm", 1), ("approval", 1)], (o, got)
o, _, got = dcall("probe", {})
assert o == dispatch.Outcome("probed") and probed == [1] and got[-1]["choice"] == "once"
config.save_settings({"confirm_tools": ["browser_navigate"]})
secret = (base / "p/.env").as_uri()
o, calls, got = dcall("browser_navigate", {"url": secret})
assert o == dispatch.Outcome(dispatch.file_outside(secret), False) and o.text.startswith("ERROR: file://") and not calls and not got
config.save_settings({"confirm_tools": sorted(config.CONFIRM)})
del tools.TOOLS["probe"]
o, *_ = dcall("write_file", {"path": "dsp.txt", "content": "x"})
assert o.wrote and o.ok and not o.read and (base / "dsp.txt").read_text() == "x"
o, *_ = dcall("write_file", {"path": "nope.txt", "content": "x", "append": True})
assert o.text.startswith("ERROR") and not o.ok and not o.wrote
o, calls, _ = dcall("browser_click", {}, text="### Error\nref not found")
assert o.text == "### Error\nref not found" and not o.ok and calls == ["browser_click", "browser_take_screenshot"]
real_fp = tools.TOOLS["fetch_page"]
tools.TOOLS["fetch_page"] = lambda url, query: "fetched"
tools.TOOLS["fetch_page"].__dict__.update(real_fp.__dict__)
o, *_ = dcall("fetch_page", {"url": "http://x/p", "query": "q"})
tools.TOOLS["fetch_page"] = real_fp
assert o == dispatch.Outcome("fetched", read=True)
o, *_ = dcall("browser_navigate", {"url": "http://localhost:8080/x"}, text="### Page")
assert o == dispatch.Outcome("### Page\n### Page text\n### Page", read=True)
# loop guard: a 3rd identical call is refused, but a successful file change resets the count (re-opening the page is a fresh check)
Session.call_tool = lambda self, name, args: asyncio.sleep(0, NS(content=[NS(type="text", text="ran")]))
real_wf = loop.TOOLS["write_file"]
def fake_wf(path, content): return "wrote"
fake_wf.__dict__.update(real_wf.__dict__)  # schema and kinds
loop.TOOLS["write_file"] = fake_wf
nav = lambda i: NS(index=i, id=f"c{i}", function=NS(name="browser_navigate", arguments='{"url": "http://localhost:8080/x.html"}'))
wf = NS(index=2, id="c2", function=NS(name="write_file", arguments='{"path": "x.html", "content": "x"}'))
ctl["answer_now"], streams[:], plan[:] = False, [], [Stream([chunk([nav(0), nav(1), wf, nav(3), nav(4), nav(5)])]), Stream([chunk(text="final")])]
trace = asyncio.run(loop.run("q", emit=lambda e: None, control=ctl, log=lambda s: None))[1]
loop.TOOLS["write_file"] = real_wf
outs = [e["out"] for e in trace if e["type"] == "tool"]
nr = "ran\n### Page text\nran"  # navigate appends the page text (a non-evaluate fake result passes through)
assert outs[:5] == [nr, nr, "wrote", nr, nr] and outs[5].startswith("ERROR: you already made this exact call 3 times"), outs
def script(*sts, **kw):  # a scripted run: each Stream is one model reply; `choices` then tells which steps were capped, `ev` has the events
    ctl["answer_now"], streams[:], plan[:], choices[:], ev[:], lasts[:] = False, [], list(sts), [], [], []
    return asyncio.run(loop.run("q", emit=ev.append, control=ctl, log=lambda s: None, **kw))[1]
def refusals(*calls):  # one step making these (name, arguments) calls: which of them the loop guard refused
    trace = script(Stream([chunk([NS(index=i, id=f"c{i}", function=NS(name=n, arguments=a)) for i, (n, a) in enumerate(calls)])]), Stream([chunk(text="final")]))
    return [e["out"].startswith("ERROR: you already made this exact call") for e in trace if e["type"] == "tool"]
config.chat_dir = real_chat_dir  # a no-project run needs a numeric chat id: None fails loud, before anything is created
try:
    script(Stream([chunk(text="final")]))
    raise SystemExit("a no-project run without a chat id")
except AssertionError as e:
    assert "not a chat id" in str(e), e
config.chat_dir = shim_chat_dir
# subagents: spawn_subagent starts one (no browser/write/spawn tools); the orchestrator's answer waits for its report, which arrives as a user message
slots, llm.slots = llm.slots, lambda: 2  # Local: the server's slots decide, one is the main agent's
gate, seen = asyncio.Event(), []
class Gated(Stream):  # the subagent's reply waits until the orchestrator is waiting for it
    async def _gen(self):
        await gate.wait()
        async for c in super()._gen(): yield c
scripts = {0: [Stream([chunk([NS(index=0, id="d0", function=NS(name="spawn_subagent", arguments='{"task": "find X"}'))])]), Stream([chunk(text="soon")]), Stream([chunk(text="final")])], 1: [Gated([chunk(text="found X")])]}
async def create_sub(**kw):
    names = {t["function"]["name"] for t in kw["tools"]}; who = "spawn_subagent" in names  # only the orchestrator may spawn
    seen.append((not who, names, dict(kw["messages"][-1]))); return scripts[not who].pop(0)
class SubClient(Client):
    def __init__(self, **kw): self.chat = NS(completions=NS(create=create_sub))
llm.AsyncOpenAI = SubClient
sev = []
def sem(e): sev.append(e); e["type"] == "tool" and e["text"].startswith("waiting for") and gate.set()
ctl["answer_now"], ctl["inject"] = False, []
assert asyncio.run(asyncio.wait_for(loop.run("q", emit=sem, control=ctl, log=lambda s: None), 15))[0] == "final"
(o1, o2, o3), [sub1] = [x for x in seen if not x[0]], [x for x in seen if x[0]]
assert sub1[2] == {"role": "user", "content": "find X"} and {"web_search", "read_file"} <= sub1[1]
assert not {n for n in sub1[1] if n.startswith("browser_")} | ({"write_file", "edit_file", "delete_file", "run_command", "read_page", "remember", "spawn_subagent", "ask_question"} & sub1[1])
assert o3[2] == {"role": "user", "content": "[subagent 1 report]\nfound X"} and any(e.get("text") == "waiting for 1 subagents" for e in sev)
llm.AsyncOpenAI = Client
assert {"write_file", "run_command"} <= {t["function"]["name"] for t in loop.tool_list(config.cfg(), 1, True)} and not {"write_file", "spawn_subagent", "read_page", "ask_question"} & {t["function"]["name"] for t in loop.tool_list(config.cfg(), 1)}
assert "ask_question" not in {t["function"]["name"] for t in loop.tool_list(config.cfg(), 1, True)} and "ask_question" in {t["function"]["name"] for t in loop.tool_list(config.cfg())}  # a subagent never asks the user; the run does
(base / "w.txt").write_text("a")
wd = dispatch.Dispatcher(lambda e: None, dispatch.Browser({}, 0), [base / "w.txt"])  # a worker: its own files only
o = asyncio.run(wd.call("write_file", {"path": "other.txt", "content": "x"}, 1))
assert o.text.startswith("ERROR") and not o.ok and not (base / "other.txt").exists()
asks = []
wd.note = asks.append  # its own file passes the check and reaches the usual approval prompt (nobody answers: timeout)
try: asyncio.run(asyncio.wait_for(wd.call("write_file", {"path": "w.txt", "content": "b"}, 1), 2)); raise SystemExit("no approval asked")
except TimeoutError: assert asks and asks[0]["type"] == "confirm", asks
llm.slots = slots
SNAP, CLICK = ("browser_snapshot", "{}"), ("browser_click", "{}")
assert refusals(SNAP, CLICK, SNAP, CLICK, SNAP) == [False] * 5  # a page change makes looking again fresh
assert refusals(SNAP, SNAP, SNAP) == [False, False, True] and refusals(CLICK, CLICK, CLICK) == [False, False, True]  # nothing in between: still a loop
# Playwright reports errors as "### Error" results: 6 of them in a step force the answer, 6 good ones don't
clicks = lambda: Stream([chunk([NS(index=i, id=f"c{i}", function=NS(name="browser_click", arguments=json.dumps({"ref": f"e{i}"}))) for i in range(6)])])
Session.call_tool = lambda self, name, args: asyncio.sleep(0, NS(content=[NS(type="text", text="### Error\nref not found")]))
script(clicks(), Stream([chunk(text="final")]))
assert choices == ["auto", "none"], choices
Session.call_tool = lambda self, name, args: asyncio.sleep(0, NS(content=[NS(type="text", text="ran")]))
script(clicks(), Stream([chunk(text="final")]))
assert choices == ["auto", "auto"], choices
# a step's writes run the project's check once; its text ends the last write inside the project (not the one outside) and the page gets that call's result again
notes.write_text("check: echo run >> n.txt; echo 'f.py:1 err'; exit 1\n")
config.save_perms(perms0 | {ck: {"allow": [], "trust": True}})
wr = lambda i, p: NS(index=i, id=f"c{i}", function=NS(name="write_file", arguments=json.dumps({"path": p, "content": "x"})))
real_rc = loop.TOOLS["run_command"]
def fake_rc(command, background=False): return f"exit code {rc_exit[0]}\nran {command}"
fake_rc.__dict__.update(real_rc.__dict__)  # schema and kinds; rc_exit[0] is the exit code the fake reports
rc_exit = [0]
rc = lambda i, c="python f.py": NS(index=i, id=f"r{i}", function=NS(name="run_command", arguments=json.dumps({"command": c})))
run0 = lambda: Stream([chunk([rc(0)])])  # a step that runs the edited code and works: the referee accepts the answer after it
loop.TOOLS["write_file"], loop.TOOLS["run_command"] = fake_wf, fake_rc
ctl["answer_now"], streams[:], plan[:], ev[:] = False, [], [Stream([chunk([wr(0, "f.py"), wr(1, "g.py"), wr(2, ".rienda/out/s.py"), wr(3, str(base / "other.py"))])]), run0(), Stream([chunk(text="final")])], []
trace, hist = asyncio.run(loop.run("q", project=ck, emit=ev.append, control=ctl, log=lambda s: None))[1::2]
loop.TOOLS["write_file"], loop.TOOLS["run_command"] = real_wf, real_rc
CK, RAN = "wrote\nCHECK echo run >> n.txt; echo 'f.py:1 err'; exit 1: exit code 1\nf.py:1 err", "exit code 0\nran python f.py"
assert [m["content"] for m in hist if m["role"] == "tool"] == ["wrote", CK, "wrote", "wrote", RAN] and (base / "ck/n.txt").read_bytes() == b"run\r\n"
assert [e["text"] for e in ev if e["type"] == "result" and e["step"] == 2] == ["wrote", CK] and [i["out"] for i in trace if i["type"] == "tool"] == ["wrote", CK, "wrote", "wrote", RAN]  # a .rienda/out write after g.py does not take the check note
# a failing check makes its step's writes no progress (+1 per step, not -1 per edit): on a project whose check passed before the run, 6 steps of one good edit and a failing check force the answer; a passing check does not, nor a project already red before the run
for check_cmd, was_ok, forced in [("exit 1", True, True), ("exit 0", True, False), ("exit 1", False, False)]:
    notes.write_text(f"check: {check_cmd}\n")
    config.save_json(config.CHECKS, {ck: {"cmd": check_cmd, "ok": was_ok, "head": "", "at": ""}})
    loop.TOOLS["write_file"], loop.TOOLS["run_command"] = fake_wf, fake_rc
    trace = script(*[Stream([chunk([wr(0, "f.py")])]) for _ in range(6)], *[run0()][forced:], Stream([chunk(text="final")]), project=ck)  # not forced: f.py is run (exit 0) before the answer
    loop.TOOLS["write_file"], loop.TOOLS["run_command"] = real_wf, real_rc
    assert choices == ["auto"] * 6 + (["none"] if forced else ["auto", "auto"]) and any(e.get("text", "").startswith("too many tool calls failed") for e in ev) == forced, (check_cmd, choices)
    # the failure-forced answer is flagged in the page and the trace, and its prompt asks for the two lists; forced, it has no tools to run f.py with: never sent back, flagged unrun too
    flagged = ["answered without running the code after the last edit", "answered after too many tool calls failed: claims may be unverified"] * forced
    assert [e["text"] for e in ev if e["type"] == "warn"] == flagged == [i["text"] for i in trace if i["type"] == "warn"]
    assert not forced or ("Verified:" in lasts[-1]["content"] and "Not verified:" in lasts[-1]["content"])
# "done" counts only after the edited code ran: edit + a run that exits 0 + "done" is accepted; edit + "done" (or a run that fails after it) is sent back twice, then saved with a warn
notes.write_text("check: exit 0\n")  # a passing check that runs no code: it does not count as running f.py
config.save_json(config.CHECKS, {ck: {"cmd": "exit 0", "ok": True, "head": "", "at": ""}})
UNRUN, BACK = "answered without running the code after the last edit", "the answer comes before a run of the edited code, asking again"
backs = lambda: [e for e in ev if e["type"] == "tool" and e["text"] == BACK]
loop.TOOLS["write_file"], loop.TOOLS["run_command"] = fake_wf, fake_rc
trace = script(Stream([chunk([wr(0, "f.py")])]), run0(), Stream([chunk(text="done")]), project=ck)  # case 1: accepted as is
assert len(streams) == 3 and choices == ["auto"] * 3 and not backs() and not [e for e in ev if e["type"] == "warn"] and not [i for i in trace if i["type"] == "warn"], ev
assert not any("Not done yet" in str(m.get("content")) for m in lasts)
for exit_code, why in [(None, "you edited `f.py` after the last run of the code that worked"), (1, "`python f.py` ended with exit code 1 and nothing that ran the code worked after it")]:  # case 2: nothing ran after the edit, or the run failed
    rc_exit[0] = exit_code or 0
    trace = script(Stream([chunk([wr(0, "f.py")])]), *[run0()][exit_code is None:], *[Stream([chunk(text=f"done {i}")]) for i in range(3)], project=ck)
    nb = len(streams) - 3  # the answers come after the edit (and the run)
    assert len(backs()) == 2 and [lasts[k]["content"] for k in (nb + 1, nb + 2)] == [f"Not done yet: {why}. Run the code (its test, the script, or the page) and check the result shows it works; then answer. If you cannot run it, say so plainly in your answer."] * 2, (exit_code, lasts)
    assert [e["text"] for e in ev if e["type"] == "warn"] == [UNRUN] == [i["text"] for i in trace if i["type"] == "warn"] and choices[-3:] == ["auto"] * 3, (exit_code, ev)  # the 3rd answer is saved, flagged
rc_exit[0] = 0
loop.TOOLS["write_file"], loop.TOOLS["run_command"] = real_wf, real_rc
# a call cut off by the output cap, or with malformed JSON, is that call's ERROR; the run goes on
bad = lambda args: NS(index=0, id="c0", function=NS(name="write_file", arguments=args))
for args, finish, want in [('{"path": "x.html", "content": "<ht', "length", "cut off at the"), ('{"path": ', None, "not valid JSON")]:
    ctl["answer_now"], streams[:], plan[:] = False, [], [Stream([chunk([bad(args)]), chunk(finish=finish)]), Stream([chunk(text="final")])]
    answer, trace, *_ = asyncio.run(loop.run("q", emit=lambda e: None, control=ctl, log=lambda s: None))
    [r] = [e["out"] for e in trace if e["type"] == "tool"]
    assert answer == "final" and r.startswith("ERROR") and want in r, r
# a cut-off write_file saves its whole lines and says how to continue (not an ERROR); a cut-off edit_file only gets the skeleton advice
cutf = (base / "app/cut.txt").as_posix()
cut = lambda name, args: NS(index=0, id="c0", function=NS(name=name, arguments=args))
ctl["answer_now"], streams[:], plan[:] = False, [], [Stream([chunk([cut("write_file", '{"path": "%s", "content": "line1\nline2\nhalf' % cutf)]), chunk(finish="length")]), Stream([chunk(text="final")])]
answer, trace, _, hist = asyncio.run(loop.run("q", emit=lambda e: None, control=ctl, log=lambda s: None))
[r] = [e["out"] for e in trace if e["type"] == "tool"]
assert answer == "final" and (base / "app/cut.txt").read_text() == "line1\nline2\n", r
assert r.startswith("CUT OFF") and "append=true" in r and "line1\nline2\n" in r and f'path="{cutf}"' in r, r
assert "half" not in json.dumps(hist) and "{}" in json.dumps(hist), hist
ctl["answer_now"], streams[:], plan[:] = False, [], [Stream([chunk([cut("edit_file", '{"path": "%s", "old": "line1", "new": "a\nb\nhalf' % cutf)]), chunk(finish="length")]), Stream([chunk(text="final")])]
answer, trace, *_ = asyncio.run(loop.run("q", emit=lambda e: None, control=ctl, log=lambda s: None))
[r] = [e["out"] for e in trace if e["type"] == "tool"]
assert r.startswith("ERROR") and "SECTION: name" in r and (base / "app/cut.txt").read_text() == "line1\nline2\n", r
# salvage reads the append flag only before content: a cut-off continuation keeps appending; the text "append": true inside content is not the flag
assert loop.salvage('{"path": "a", "append": true, "content": "x\\ny')["append"] and not loop.salvage('{"path": "a", "content": "\\"append\\": true\\nz')["append"]
# partial_str: the string value so far, up to its last complete char; None until the value starts
ps = llm.partial_str
assert ps('{"path": "a", "content": "x\\ny", "z": 1}', "content") == "x\ny" and ps(r'{"content": "ab\ncd', "content") == "ab\ncd"
assert ps('{"content": "ab\\', "content") == "ab" and ps(r'{"content": "ab\u12', "content") == "ab" and ps(r'{"content": "a\u00e9\"b', "content") == 'a\u00e9"b'
assert ps(r'{"content": "a\\u12', "content") == "a\\u12" and ps('{"content": "a\nb', "content") == "a\nb"  # escaped backslash, then plain u12; raw newline
assert ps('{"path": "p"}', "content") is None and ps('{"content": ', "content") is None and ps('{"content": "', "content") == ""
assert ps(r'{"path": "\"content\": \"x", "content": "y', "content") == "y" and ps(r'{"path": "\"content\": \"x', "content") is None
# a write_file call streamed in pieces: its text shows live (full text, no trace item), listed once, and its trace text has the complete arguments
loop.TOOLS["write_file"] = fake_wf
piece = lambda s, first=False: NS(index=0, id="c0" if first else "", function=NS(name="write_file" if first else "", arguments=s))
ctl["answer_now"], streams[:], plan[:] = False, [], [Stream([chunk([piece('{"path": "x.html", "content": "<ht', True)]), chunk([piece("ml>\\n")]), chunk([piece('ok"}')])]), Stream([chunk(text="final")])]
ev[:] = []
trace = asyncio.run(loop.run("q", emit=lambda e: ev.append(dict(e)), control=ctl, log=lambda s: None))[1]  # copies: the trace item is updated after it was sent
loop.TOOLS["write_file"] = real_wf
drafts = [e for e in ev if e["type"] == "draft"]
assert drafts and all(e["step"] == 1 and "<html>\nok".startswith(e["text"]) for e in drafts), drafts
assert [(e["step"], e["text"]) for e in ev if e["type"] == "tool"] == [(1, "write_file x.html")] and not any(i["type"] == "draft" for i in trace)  # live header: the path, not half the arguments
assert [i["text"] for i in trace if i["type"] == "tool"] == [r'write_file {"path": "x.html", "content": "<html>\nok"}']
# signals: one event per step with the failure score, the call count against the cap, and the worst repeat (the tool's name only)
real_ws = loop.TOOLS["web_search"]
def fake_ws3(query):
    assert query != "bad", "no"  # a tool fails by raising; text that starts with ERROR is content
    return "hits"
fake_ws3.__dict__.update(real_ws.__dict__)  # schema and kinds
loop.TOOLS["web_search"] = fake_ws3
ctl["answer_now"], streams[:], plan[:] = False, [], [Stream([chunk([call(0, "bad")])]), Stream([chunk([call(0, "bad")])]), Stream([chunk([call(0, "ok")])]), Stream([chunk(text="final")])]
ev[:] = []
asyncio.run(loop.run("q", emit=lambda e: ev.append(dict(e)), control=ctl, log=lambda s: None))
sg = [e for e in ev if e["type"] == "signals"]
assert [(e["fails"], e["calls"], e["repeat"]) for e in sg] == [(1, 1, {"name": "web_search", "n": 1}), (2, 2, {"name": "web_search", "n": 2}), (1, 3, {"name": "web_search", "n": 2})], sg  # a good call lowers the score
assert sg[0]["fail_limit"] == config.defaults()["fail_limit"] and sg[0]["max_calls"] == 65536 // config.defaults()["tokens_per_call"] and "bad" not in str(sg)  # the cap; no arguments leak
loop.TOOLS["web_search"] = real_ws
# at most 3 searches without reading: the 4th is refused; a good read_page or fetch_page resets the count
real_rp, real_fp = loop.TOOLS["read_page"], loop.TOOLS["fetch_page"]
def fake_rp(session, start=0, size=None): return "page text"
fake_rp.__dict__.update(real_rp.__dict__)  # schema and kinds
def fake_fp(url, query): return "fetched"
fake_fp.__dict__.update(real_fp.__dict__)  # schema and kinds
def fake_ws2(query): return f"hits for {query}"
fake_ws2.__dict__.update(real_ws.__dict__)  # schema and kinds
loop.TOOLS["web_search"], loop.TOOLS["read_page"], loop.TOOLS["fetch_page"] = fake_ws2, fake_rp, fake_fp
rp = NS(index=3, id="c3", function=NS(name="read_page", arguments="{}"))
fp = NS(index=9, id="c9", function=NS(name="fetch_page", arguments='{"url": "http://x/p", "query": "q"}'))
ctl["answer_now"], streams[:], plan[:] = False, [], [Stream([chunk([call(0, "a"), call(1, "b"), call(2, "c"), call(4, "d"), rp, call(5, "e"), call(6, "f"), call(7, "g"), fp, call(8, "h")])]), Stream([chunk(text="final")])]
trace = asyncio.run(loop.run("q", emit=lambda e: None, control=ctl, log=lambda s: None))[1]
outs = [e["out"] for e in trace if e["type"] == "tool"]
assert outs[:3] == ["hits for a", "hits for b", "hits for c"] and outs[3].startswith("ERROR: you searched 3 times") and outs[4:] == ["page text", "hits for e", "hits for f", "hits for g", "fetched", "hits for h"], outs
config.save_settings({"search_budget": 2}); streams[:], plan[:] = [], [Stream([chunk([call(0, "a"), call(1, "b"), rp, call(2, "c")])]), Stream([chunk(text="final")])]  # per run, reads don't refill it
sbud = lambda: [e["out"] for e in asyncio.run(loop.run("q", emit=lambda e: None, control=ctl, log=lambda s: None))[1] if e["type"] == "tool"]
assert sbud() == ["hits for a", "hits for b", "page text", "ERROR: search budget used up (2): answer from what you have read"]
config.save_settings({"search_budget": 0}); streams[:], plan[:] = [], [Stream([chunk([call(0, "a"), call(1, "b"), rp, call(2, "c")])]), Stream([chunk(text="final")])]  # 0 = off
assert sbud()[3] == "hits for c"
config.save_settings({"search_budget": 8, "search_unread": 2}); streams[:], plan[:] = [], [Stream([chunk([call(0, "a"), call(1, "b"), call(2, "c")])]), Stream([chunk(text="final")])]  # N respected: the 3rd search in a row is refused
assert sbud()[2].startswith("ERROR: you searched 2 times")
config.save_settings({"search_unread": 0}); streams[:], plan[:] = [], [Stream([chunk([call(i, str(i)) for i in range(5)])]), Stream([chunk(text="final")])]  # 0 = off
assert sbud() == [f"hits for {i}" for i in range(5)]
config.save_settings({"search_unread": 3})
loop.TOOLS["web_search"], loop.TOOLS["read_page"], loop.TOOLS["fetch_page"] = real_ws, real_rp, real_fp
# browser_navigate returns the page text (cut at NAV_TEXT_CHARS with the paging hint); a failed one gets none; it counts as reading for the search limit
text = "w" * 8005
loop.TRACE_CHARS = 10**6  # whole results in the trace
def nav_call(self, name, args):
    body = "### Error\nnet::ERR_CERT" if "bad" in args.get("url", "") else "### Page"
    return asyncio.sleep(0, NS(content=[NS(type="text", text=body)]))
def eval_call(self, name, args): return asyncio.sleep(0, NS(content=[NS(type="text", text='### Result\n"%s"\n### Ran' % text)]))
Session.call_tool = lambda self, name, args: (eval_call if name == "browser_evaluate" else nav_call)(self, name, args)
navu = lambda i, u: NS(index=i, id=f"c{i}", function=NS(name="browser_navigate", arguments=json.dumps({"url": u})))
loop.TOOLS["web_search"] = fake_ws2
ctl["answer_now"], streams[:], plan[:] = False, [], [Stream([chunk([navu(0, "http://x/ok"), navu(1, "http://x/bad")])]), Stream([chunk(text="final")])]
trace = asyncio.run(loop.run("q", emit=lambda e: None, control=ctl, log=lambda s: None))[1]
outs = [e["out"] for e in trace if e["type"] == "tool"]
assert outs[0] == "### Page\n### Page text\n" + "w" * 8000 + "\n[showing chars 0-8000 of 8005; call read_page with start=8000 for more]" and outs[1] == "### Error\nnet::ERR_CERT", outs
ctl["answer_now"], streams[:], plan[:] = False, [], [Stream([chunk([call(0, "a"), call(1, "b"), call(2, "c"), navu(3, "http://x/ok"), call(4, "d")])]), Stream([chunk(text="final")])]
trace = asyncio.run(loop.run("q", emit=lambda e: None, control=ctl, log=lambda s: None))[1]
outs = [e["out"] for e in trace if e["type"] == "tool"]
assert outs[4] == "hits for d", outs
loop.TOOLS["web_search"], loop.TRACE_CHARS = real_ws, 4000
# source ledger: a URL in the answer must have been read in this chat (fetch_page / browser_navigate succeeded; search results don't count); a made-up one gets one corrective turn, then the answer is saved with a warn
fargs = lambda u: json.dumps({"url": u, "query": "q"})
fcall = lambda i, name, u: {"id": i, "type": "function", "function": {"name": name, "arguments": fargs(u)}}
fres = lambda i, content: {"role": "tool", "tool_call_id": i, "content": content}
prior = [{"role": "assistant", "content": None, "tool_calls": [fcall("a", "fetch_page", "https://ok.test/a/#x"), fcall("b", "fetch_page", "https://bad.test/b"), fcall("c", "browser_navigate", "https://nav.test/c"), fcall("d", "browser_navigate", "https://err.test/d"), fcall("e", "web_search", "https://search.test/e")]}, fres("a", "text"), fres("b", "ERROR: cannot fetch"), fres("c", "### Page\n### Page text\nx"), fres("d", "### Error\nnet::ERR"), fres("e", "hits")]
assert referee.read_urls(prior) == {"https://ok.test/a", "https://nav.test/c"}  # failed calls and search results are not reads; fragment and trailing slash don't matter
assert {referee.norm(u) for u in referee.URL.findall("[a](https://x.test/a) (see https://x.test/b#s). `https://x.test/c/`, **https://x.test/d** http://localhost:5173/ http://127.0.0.1:8000")} == {f"https://x.test/{c}" for c in "abcd"}
def fake_fp3(url, query): return "text"
fake_fp3.__dict__.update(real_fp.__dict__)  # schema and kinds
loop.TOOLS["fetch_page"] = fake_fp3
def ledger(*steps, past=()):
    ctl["answer_now"], streams[:], plan[:], lasts[:], ev[:] = False, [], list(steps), [], []
    return asyncio.run(loop.run("q", past=past, emit=ev.append, control=ctl, log=lambda s: None))
warns = lambda: [e["text"] for e in ev if e["type"] == "warn"]
FAKE = "see https://fake.test/x."
answer, trace, _, hist = ledger(Stream([chunk(text=FAKE)]), Stream([chunk(text=FAKE + " again")]))  # still there after the correction: saved, with a warn in the page and the trace
assert answer == FAKE + " again" and len(streams) == 2 and lasts[1] == {"role": "user", "content": "These URLs were not read in this chat: https://fake.test/x. Remove them or fetch them."}
assert warns() == ["unverified source: https://fake.test/x"] == [i["text"] for i in trace if i["type"] == "warn"] and not any(i["type"] == "content" for i in trace) and hist == []  # the rejected answer is in neither
answer, trace, _, hist = ledger(Stream([chunk(text=FAKE)]), Stream([chunk(text="no links")]))  # fixed: no warn
assert answer == "no links" and len(streams) == 2 and not warns() and not any(i["type"] == "warn" for i in trace)
answer, trace, _, hist = ledger(Stream([chunk([NS(index=0, id="f0", function=NS(name="fetch_page", arguments=fargs("https://real.test/a")))])]), Stream([chunk(text="from https://real.test/a/ and [it](https://real.test/a#top).")]))  # read this turn: no correction
assert len(streams) == 2 and lasts[1]["role"] == "tool" and not warns() and hist[-1]["content"] == "text"
answer, *_ = ledger(Stream([chunk(text="from https://ok.test/a and http://localhost:5173/")]), past=[{"question": "p", "answer": "a", "msgs": prior}])  # read in an earlier turn of the chat
assert len(streams) == 1 and not warns()
loop.TOOLS["fetch_page"] = real_fp
# the referee alone: no loop, no streams; built from limits, fed calls and outcomes
from dispatch import Outcome as O
def ref(**kw): return referee.Referee(config.defaults() | {"search_budget": 0, "search_unread": 3, "fail_limit": 6, "verified_ending": False} | kw, 8, [])
R = ref()
assert [R.refuse("read_file", "{}", None, False) for _ in range(2)] == [None, None]  # polling tools are never refused; others are, from the 3rd
r3 = R.refuse("read_file", "{}", None, False)
assert r3 == O("ERROR: you already made this exact call 3 times with no file changed in between. Do something different (for a failed edit: read the file fresh and copy an exact UNIQUE snippet), or write your final answer now.", False)
assert [R.refuse("command_output", "{}", None, False) for _ in range(5)] == [None] * 5 and R.signals()["repeat"] == {"name": "read_file", "n": 3}
assert R.refuse("x", "{", "ERROR: bad", False) == O("ERROR: bad", False) and R.refuse("x", "{", "ERROR: bad", True) == O("skipped: answer requested")  # answer-now beats bad JSON
R = ref()
for i in range(5): R.refuse("edit_file", f"{i}", None, False); R.scored("edit_file", O("ERROR", False))
assert R.fails == 5 and not R.forced and R.force(False) is None
R.scored("edit_file", O("ERROR", False))
assert R.forced and R.force(False)[0] == "too many tool calls failed" and R.late  # 6 failures force the answer
R = ref(); R.scored("x", O("ERROR", False)); R.scored("x", O("ok")); R.scored("x", O("ok"))
assert R.fails == 0  # a good call lowers the score, never below 0
R = ref()
for i in range(3): assert R.refuse("web_search", str(i), None, False) is None; R.scored("web_search", O("hits"))
assert R.refuse("web_search", "3", None, False).text.startswith("ERROR: you searched 3 times")
R.scored("fetch_page", O("page", read=True))
assert R.refuse("web_search", "4", None, False) is None and R.searched == 3  # a read resets the count; searched keeps the total
R = ref(search_budget=2)
for i in range(2): R.refuse("web_search", str(i), None, False); R.scored("web_search", O("hits")); R.scored("fetch_page", O("p", read=True))
assert R.refuse("web_search", "9", None, False).text == "ERROR: search budget used up (2): answer from what you have read"
R = ref(); R.refuse("read_file", "{}", None, False); R.refuse("read_file", "{}", None, False)
R.scored("write_file", O("ok", wrote=True))
assert R.seen == {} and R.fails == 0  # a write clears seen and is not scored until the check
for _ in range(8): R.checked("npm test: exit 1", 1)
assert R.fails == 0 and not R.forced  # red before the run and never green since: no score, or edit steps on a red project would force the answer
R.checked("npm test: exit 0", 1); R.checked("npm test: exit 1", 1)
assert R.fails == 1 and R.green  # green since: a failing check after writes is a regression, +1 once
R.checked("npm test: exit 0", 1); R.checked(None, 1)
assert R.fails == 0
R = referee.Referee(ref().lim, 8, [], True); R.checked("npm test: exit 1", 1)
assert R.fails == 1  # green before the run: the first failure already counts
R = ref(); R.refuse("browser_snapshot", "{}", None, False); R.refuse("read_file", "{}", None, False)
R.scored("browser_click", O("### Error", False))
assert len(R.seen) == 2  # a failed action keeps looks
R.scored("browser_click", O("ok"))
assert list(R.seen) == [("read_file", "{}")]  # a good one prunes them
R = referee.Referee(config.defaults() | {"verified_ending": False}, 2, [])
assert R.force(False) is None; R.number(); R.number()
assert R.force(False)[0] == "cap of 2 tool calls reached" and R.late and R.force(True)[0] == "answer requested" and not R.late
R = ref(); R.read = set()
assert R.answer("see https://a.test/x.", {"m": 1}) == ("https://a.test/x", True) and R.rejected == {"m": 1}  # the first one is sent back
assert R.answer("see https://a.test/x.", {"m": 2}) == ("https://a.test/x", False) and R.rejected == {"m": 1}  # the second one only warns
assert R.answer("no links", {}) == ("", False)
R = ref(); R.force(True)
assert R.answer("see https://a.test/x", {}) == ("https://a.test/x", False) and R.rejected is None  # a capped run has no tools to read with
# 1.3 limits: each is off at its off value and respected at N (search_budget and search_unread are tested with the searches above)
Session.call_tool = lambda self, name, args: asyncio.sleep(0, NS(content=[NS(type="text", text="ran")]))
clickn = lambda n: Stream([chunk([NS(index=i, id=f"c{i}", function=NS(name="browser_click", arguments=json.dumps({"ref": f"e{i}"}))) for i in range(n)])])
for tpc, n, hit in [(8192, 8, True), (8192, 7, False), (0, 8, False)]:  # 64K context // 8192 = 8 tool calls; 0 = no cap (the meta event says steps null)
    config.save_settings({"tokens_per_call": tpc})
    script(clickn(n), Stream([chunk(text="final")]))
    assert choices == ["auto", "none" if hit else "auto"] and [e["steps"] for e in ev if e["type"] == "meta"] == [65536 // tpc if tpc else None], (tpc, n, choices)
config.save_settings({"tokens_per_call": 512})
Session.call_tool = lambda self, name, args: asyncio.sleep(0, NS(content=[NS(type="text", text="### Error\nref not found")]))
for fl, n, hit in [(3, 3, True), (3, 2, False), (0, 6, False)]:  # failure score forces the answer at fail_limit; 0 = never
    config.save_settings({"fail_limit": fl})
    script(clickn(n), Stream([chunk(text="final")]))
    assert choices == ["auto", "none" if hit else "auto"], (fl, n, choices)
config.save_settings({"fail_limit": 3})
for ve in (True, False):  # the forced answer's "Verified:" / "Not verified:" ask
    config.save_settings({"verified_ending": ve})
    script(clickn(3), Stream([chunk(text="final")]))
    assert choices == ["auto", "none"] and ("Not verified:" in lasts[-1]["content"]) == ve and lasts[-1]["content"].endswith("in plain text.") != ve
config.save_settings({"fail_limit": 6, "verified_ending": True})
for ab in (False, True):  # the 6 browser tools, or every tool the MCP server lists
    config.save_settings({"all_browser_tools": ab})
    script(Stream([chunk(text="final")]))
    assert ("browser_take_screenshot" in offered[-1]) == ab and "browser_navigate" in offered[-1]
config.save_settings({"all_browser_tools": False})
Session.call_tool = lambda self, name, args: asyncio.sleep(0, NS(content=[NS(type="text", text="x" * 3000)]))
for rc, want in [(1000, 1000 + len("\n[TRUNCATED: showing 1000 of 3000 chars]")), (0, 3000)]:  # a tool result is cut at result_chars; 0 = whole
    config.save_settings({"result_chars": rc})
    [r] = [e["out"] for e in script(clickn(1), Stream([chunk(text="final")])) if e["type"] == "tool"]
    assert len(r) == want, (rc, len(r))
assert config.clip("a" * 100_000) == "a" * 100_000 and config.text_slice("a" * 20, 0, "read_file") == "a" * 20 + "\n[end of file: 20 chars, 1 lines]"  # result_chars is still 0: read_file's chunk is the whole file too
config.save_settings({"result_chars": 1000})
Session.call_tool, loop.TRACE_CHARS = (lambda self, name, args: (eval_call if name == "browser_evaluate" else nav_call)(self, name, args)), 10**6
for pc, tail in [(100, "\n[showing chars 0-100 of 8005; call read_page with start=100 for more]"), (0, "\n[end of page: 8005 chars]")]:  # browser_navigate's page text: page_chars of it; 0 = whole page
    config.save_settings({"page_chars": pc})
    [r, *_] = [e["out"] for e in script(Stream([chunk([navu(0, "http://x/ok")])]), Stream([chunk(text="final")])) if e["type"] == "tool"]
    assert r == "### Page\n### Page text\n" + "w" * (pc or 8005) + tail, (pc, r[-90:])
config.save_settings({"page_chars": 8000}); loop.TRACE_CHARS = 4000
dloc, drem = config.defaults(), config.defaults("remote")  # Local and LAN keep today's limits; Remote has every one off
assert [dloc[k] for k in config.LIMITS] == [512, 6, 8, 3, 24_000, 8000, False, True, 0] and config.defaults("lan") == dloc | dict(zip(config.SAMPLING, (0.4, 0.5, 0.8, 0.95)))  # LAN keeps sampling; Local sends none
assert [drem[k] for k in config.LIMITS] == [0, 0, 0, 0, 0, 0, True, False, 0] and set(config.LIMITS) <= config.MODE_KEYS
# a failing llama-server surfaces its reason, and is not reported as unreachable
def err500(req, timeout=0): raise urllib.error.HTTPError("u", 500, "x", {}, io.BytesIO(b'{"error": "Failed to parse tool call arguments"}'))
llm.urlopen = err500
try:
    llm.post("/apply-template", {})
    raise SystemExit("500 not raised")
except OSError as e:
    assert "/apply-template: HTTP 500" in str(e) and "Failed to parse tool call arguments" in str(e), e
llm.urlopen,llm.AsyncOpenAI, dispatch.stdio_client, dispatch.ClientSession = saved
# slot cache: restore only when the file exists; save prunes to slots_keep newest; a failing server is logged, not raised
saved_slots, saved_open, calls, logs = config.SLOTS, llm.urlopen, [], []
with tempfile.TemporaryDirectory() as d:
    config.SLOTS = Path(d)
    llm.urlopen = lambda req, timeout=0: (calls.append((req.full_url, req.data)), io.BytesIO(b"{}"))[1]
    loop.slot("restore", "m", "c1", logs.append)
    assert not calls  # no file: skipped
    (Path(d) / "m__c1.bin").write_bytes(b"x")
    loop.slot("restore", "m", "c1", logs.append)
    assert calls == [("http://127.0.0.1:9931/slots/0?action=restore", b'{"filename": "m__c1.bin"}')]
    for i in range(config.cfg()["slots_keep"] + 2):
        (Path(d) / f"o{i}.bin").write_bytes(b"x")
        os.utime(Path(d) / f"o{i}.bin", (i, i))
    loop.slot("save", "m", "c1", logs.append, config.cfg()["slots_keep"])
    assert len(list(Path(d).glob("*.bin"))) == config.cfg()["slots_keep"] and (Path(d) / "m__c1.bin").exists()  # c1's file is the newest
    def boom(req, timeout=0): raise urllib.error.URLError("no slots")
    llm.urlopen = boom
    loop.slot("save", "m", "c1", logs.append, config.cfg()["slots_keep"])
    assert len(logs) == 1 and "no slots" in logs[0]
config.SLOTS, llm.urlopen = saved_slots, saved_open
async def confirm_api():  # /api/confirm refuses an unknown id and a choice that isn't an option; the answer is recorded
    got = []
    t = asyncio.create_task(real_approve(got.append, "t", {"once": "Allow"}))
    await asyncio.sleep(0)
    for i, c in [("nope", "once"), (got[0]["id"], "deny")]:
        try:
            await main.api_confirm(id=i, choice=c)
            raise SystemExit(f"bad confirm not caught: {i} {c}")
        except AssertionError:
            pass
    await main.api_confirm(id=got[0]["id"], choice="once")
    assert await t == "once" and got[1] == {"type": "approval", "id": got[0]["id"], "text": "t", "choice": "once", "label": "Allow", "at": got[1]["at"]} and not tools.guard.PENDING
asyncio.run(confirm_api())
async def ask_api():  # a question: /api/confirm takes any non-empty reply, an option or free text (an approval stays strict, above); the question waits until then
    for reply in ("b", "something else"):
        got = []
        t = asyncio.create_task(tools.ask.ask_question("Which?", ["a", "b"], emit=got.append))
        await asyncio.sleep(0)
        assert got[0]["type"] == "confirm" and got[0].get("question") and not t.done()
        for i, c in [("nope", "a"), (got[0]["id"], "  ")]:  # an unknown id; a blank reply
            try: await main.api_confirm(id=i, choice=c); raise SystemExit(f"bad reply not caught: {c!r}")
            except AssertionError: pass
        await main.api_confirm(id=got[0]["id"], choice=reply)
        assert await t == reply and got[-1]["type"] == "approval" and got[-1]["choice"] == reply and not tools.guard.PENDING
asyncio.run(ask_api())
p = (base / "demo").as_posix(); Path(p).mkdir()  # a listed project, not writable until granted
assert {"path": p, "writable": False, "trusted": False} in main.status()["projects"]
for n in ("a.md", ".env", "node_modules/x.js"): (Path(p) / n).parent.mkdir(exist_ok=True); (Path(p) / n).write_text("x")
assert [(f["name"], f["url"]) for f in main.api_files(p)] == [("a.md", "/local/" + p[0] + p[2:] + "/a.md")]  # project files: no secrets, no pruned dirs; the URL is the absolute path without the drive colon
# 1.1 .env outside the workspace: parsed by hand into config.ENV, never into os.environ or the commands' environment; never echoed by the API (a temp file stands in for %APPDATA%\Rienda\.env)
import sys
tmpd = Path(tempfile.mkdtemp()).resolve()
config.ENV_FILE = tmpd / "new/Rienda/.env"
def refuses(f, msg):
    try:
        f()
    except AssertionError as e:
        assert msg in str(e), e
    else:
        raise SystemExit(f"not refused: {msg}")
assert config.parse_env("# c\n\nGEMINI_API_KEY = g1\r\n  # x=y\nLAN_URL=http://h:1/v1  \nX=a=b\n") == {"GEMINI_API_KEY": "g1", "LAN_URL": "http://h:1/v1", "X": "a=b"}
refuses(lambda: config.parse_env("# c\nAIzaSECRETVALUE"), "line 2 of")
try: config.parse_env("AIzaSECRETVALUE")
except AssertionError as e: assert "AIza" not in str(e), e  # the error never quotes the line: it may hold a key
config.load_env()
assert config.ENV == {} and main.api_settings()["keys"] == dict.fromkeys(config.KEYS, False)  # a missing file = no keys yet
assert main.api_keys(name="LAN_URL", value="http://h/v1") == {"LAN_URL": True} and config.ENV_FILE.read_text() == "LAN_URL=http://h/v1\n"  # creates the folder
config.ENV_FILE = tmpd / "Rienda/.env"
config.ENV_FILE.parent.mkdir()
config.ENV_FILE.write_text("# keys\nGEMINI_API_KEY=secret-g\nOPENAI_API_KEY=secret-o\n")
env_before = dict(os.environ)
config.load_env()
assert config.ENV == {"GEMINI_API_KEY": "secret-g", "OPENAI_API_KEY": "secret-o"} and dict(os.environ) == env_before and not {"secret-g", "secret-o"} & set(config.SHELL_ENV.values())
refuses(lambda: tools.read.read_file(str(config.ENV_FILE)), "outside")  # outside the projects: read_file can't reach it
for u in [config.ENV_FILE.as_uri(), (base / "p/.env").as_uri(), (base / "p/.env.local").as_uri(), (base / "client_secret.json").as_uri()]:
    assert dispatch.file_outside(u).startswith("ERROR"), u  # the browser refuses it outside the projects and a secret-looking name inside
assert dispatch.file_outside((base / "p/a.html").as_uri()) is None
s = main.api_settings()
assert s["keys"] == {"GEMINI_API_KEY": True, "OPENAI_API_KEY": True, "LAN_URL": False, "LAN_API_KEY": False} and not any(v in json.dumps(s) for v in ("secret-g", "secret-o"))
assert main.api_keys(name="GEMINI_API_KEY", value="new-g") == {"GEMINI_API_KEY": True}  # replaced where it was
assert config.ENV_FILE.read_text().splitlines() == ["# keys", "GEMINI_API_KEY=new-g", "OPENAI_API_KEY=secret-o"]
assert main.api_keys(name="LAN_API_KEY", value="k") == {"LAN_API_KEY": True} and config.ENV_FILE.read_text().splitlines()[-1] == "LAN_API_KEY=k"  # added at the end
assert main.api_keys(name="OPENAI_API_KEY", value="") == {"OPENAI_API_KEY": False} and "OPENAI_API_KEY" not in config.ENV  # removed
assert main.api_keys(name="LAN_URL", value="") == {"LAN_URL": False}  # removing what isn't there is fine
assert config.ENV_FILE.read_text().splitlines() == ["# keys", "GEMINI_API_KEY=new-g", "LAN_API_KEY=k"] and dict(os.environ) == env_before
refuses(lambda: main.api_keys(name="PATH", value="x"), "unknown key")
refuses(lambda: main.api_keys(name="LAN_URL", value="a\nGEMINI_API_KEY=b"), "one line")
# 1.2 settings keyed by mode: switching, saving per mode
config.SETTINGS = tmpd / "settings.json"
moved = {"instructions": "hi", "cmd_timeout": 7, "local": {"temperature": 0.9, "top_p": 0.5, "result_chars": 5000, "tokens_per_call": 256}}
config.save_json(config.SETTINGS, moved)
assert {k: config.cfg()[k] for k in ("temperature", "result_chars", "tokens_per_call", "cmd_timeout", "answer_tokens")} == {"temperature": 0.9, "result_chars": 5000, "tokens_per_call": 256, "cmd_timeout": 7, "answer_tokens": 6144}
config.save_settings({"mode": "remote"})  # switching mode changes cfg(): the shared keys stay, the saved Local ones and Local's limits don't apply
c = config.cfg()
assert (c["mode"], c["instructions"], c["temperature"], c["tokens_per_call"], c["fail_limit"], c["all_browser_tools"]) == ("remote", "hi", None, 0, 0, True)  # Remote's sampling is unset (null = not sent) until the user sets it
config.save_settings({"temperature": 1.2, "fail_limit": 5})  # saved under the active mode only
saved = config.read_json(config.SETTINGS)
assert saved["remote"] == {"temperature": 1.2, "fail_limit": 5} and saved["local"] == moved["local"] and "lan" not in saved and saved["mode"] == "remote" and "temperature" not in saved
config.save_settings({"mode": "local"})
assert (config.cfg()["temperature"], config.cfg()["fail_limit"]) == (0.9, 6)
config.save_settings({"mode": "lan", "top_p": 0.3, "cmd_timeout": 9})  # one call: the mode switches first, MODE_KEYS go under it, the rest stays shared
saved = config.read_json(config.SETTINGS)
assert saved["lan"] == {"top_p": 0.3} and saved["local"] == moved["local"] and saved["remote"] == {"temperature": 1.2, "fail_limit": 5} and saved["cmd_timeout"] == 9
before = config.read_json(config.SETTINGS)
for bad in [{"mode": "cloud"}, {"mode": 3}, {"mode": "remote", "temperature": 3}, {"mode": "remote", "fail_limit": -1}]:
    refuses(lambda: config.save_settings(bad), "")
assert config.read_json(config.SETTINGS) == before  # nothing half-saved
config.save_settings({"mode": "remote", "fail_limit": 0, "result_chars": 0}); assert config.cfg()["result_chars"] == 0  # the off values are in range
# 1.4 RIENDA_ETC / RIENDA_PORT: the data folder and its derived paths, and the port, follow
probe = lambda **env: subprocess.run([sys.executable, "-c", "import config; print(config.ETC.as_posix(), config.DB.as_posix(), config.SETTINGS.as_posix(), config.PERMS.as_posix(), config.LOG.as_posix(), config.PORT, sep='\\n')"], cwd=Path(__file__).resolve().parent,
                                      env={k: v for k, v in os.environ.items() if not k.startswith("RIENDA_")} | env, capture_output=True, text=True, check=True).stdout.splitlines()
dev = (tmpd / "dev-etc").as_posix()
assert probe(RIENDA_ETC=str(tmpd / "dev-etc"), RIENDA_PORT="8001") == [dev, f"{dev}/agent.db", f"{dev}/settings.json", f"{dev}/permissions.json", f"{dev}/llama.log", "8001"]
home = Path(__file__).resolve().parent.parent.as_posix()
assert probe() == [f"{home}/etc", f"{home}/etc/agent.db", f"{home}/etc/settings.json", f"{home}/etc/permissions.json", f"{home}/etc/llama.log", "8000"]
# 2.1 llm.py: the providers table, the active model of each mode and its errors, extras, counting and calibration, the settings of models and sampling
import math
assert {k: (p["format"], p["key"]) for k, p in llm.PROVIDERS.items()} == {"gemini": ("openai", "GEMINI_API_KEY"), "openai": ("openai", "OPENAI_API_KEY"), "lan": ("openai", "LAN_API_KEY"), "local": ("llama", None)}
assert [llm.PROVIDERS[k]["url"] for k in ("gemini", "openai")] == ["https://generativelanguage.googleapis.com/v1beta/openai/", "https://api.openai.com/v1"]
assert config.REMOTE_PROVIDERS == ("gemini", "openai") and set(config.REMOTE_PROVIDERS) <= set(llm.PROVIDERS) and set(llm.PROVIDERS) - set(config.REMOTE_PROVIDERS) == {"lan", "local"}
env_saved, settings_saved = dict(config.ENV), config.SETTINGS
config.SETTINGS = tmpd / "s21.json"
config.ENV.clear()
config.save_settings({"mode": "lan"})
refuses(llm.active, "no model selected: choose one in Settings › Model")
config.save_settings({"model": "q", "models": [{"id": "q", "context": 8192}]})
refuses(llm.active, "LAN_URL is not set")
config.ENV["LAN_URL"] = "http://h:1/v1"
assert llm.active() == {"provider": "lan", "format": "openai", "url": "http://h:1/v1", "key": "none", "model": "q", "context": 8192}  # a keyless LAN server: "none"
config.ENV["LAN_API_KEY"] = "k1"
assert llm.active()["key"] == "k1" and llm.active(config.cfg())["context"] == 8192
config.save_settings({"model": "zz"})
refuses(llm.active, "'zz' is not in the models list")
config.save_json(config.SETTINGS, config.read_json(config.SETTINGS) | {"lan": {"model": "q", "models": [{"id": "q"}]}})  # edited by hand: no context
refuses(llm.active, "no context window for 'q': set it in Settings › Model")
config.save_settings({"mode": "remote"})  # the default list: Gemini
refuses(llm.active, "GEMINI_API_KEY is not set")
config.ENV["GEMINI_API_KEY"] = "g1"
wreqs, wanswer, lu = [], [{"inputTokenLimit": 1048576}], llm.urlopen  # window(): the provider's answer; fake HTTP only, never Google
def gwin(req, timeout=0):
    wreqs.append(req)
    if isinstance(wanswer[0], Exception): raise wanswer[0]
    return io.BytesIO(json.dumps(wanswer[0]).encode())
llm.urlopen = gwin
llm.WINDOWS.clear()
assert llm.active() == {"provider": "gemini", "format": "openai", "url": llm.PROVIDERS["gemini"]["url"], "key": "g1", "model": "gemini-3.8-flash", "context": 1048576}  # Remote: the window comes from the provider
assert [r.full_url for r in wreqs] == ["https://generativelanguage.googleapis.com/v1beta/models/gemini-3.8-flash"] and dict((k.lower(), v) for k, v in wreqs[0].header_items()) == {"x-goog-api-key": "g1"}  # the key in the header only
assert llm.active()["context"] == llm.window("gemini", "gemini-3.8-flash") == 1048576 and len(wreqs) == 1  # cached per process
wanswer[0] = {"inputTokenLimit": 32768}
assert llm.window("gemini", "gemini-x") == 32768 and len(wreqs) == 2 and llm.WINDOWS == {("gemini", "gemini-3.8-flash"): 1048576, ("gemini", "gemini-x"): 32768}  # per (provider, id)
for ans, msg in [(urllib.error.HTTPError("u", 403, "x", {}, io.BytesIO(b"permission denied")), "permission denied"), (urllib.error.URLError("down"), "can't reach gemini to read the context window of gemini-y"),
                 ({"name": "models/gemini-y"}, "gemini gave no context window for gemini-y"), ({"inputTokenLimit": "8"}, "gave no context window"), ({"inputTokenLimit": 0}, "gave no context window")]:
    wanswer[0] = ans
    try: llm.window("gemini", "gemini-y")
    except (AssertionError, llm.ProviderError) as e: assert msg in str(e) and "g1" not in str(e), str(e)
    else: raise SystemExit(f"no error for {ans}")
assert ("gemini", "gemini-y") not in llm.WINDOWS  # a failure isn't cached
for p in ("openai",): refuses(lambda: llm.window(p, "m"), f"no context-window source for {p} yet")
config.ENV.pop("GEMINI_API_KEY"); llm.WINDOWS.clear(); n = len(wreqs)
refuses(llm.active, "GEMINI_API_KEY"); assert len(wreqs) == n  # a Remote run without its key fails naming it, before any keyless request
config.ENV["GEMINI_API_KEY"] = "g1"
config.save_settings({"model": "gpt-x", "models": [{"id": "gpt-x", "provider": "openai"}]})
refuses(llm.active, "OPENAI_API_KEY is not set")
config.ENV["OPENAI_API_KEY"] = "o1"
refuses(llm.active, "no context-window source for openai yet")
assert (llm.endpoint("openai")["url"], llm.endpoint("openai")["key"]) == ("https://api.openai.com/v1", "o1")
llm.urlopen = lu
config.save_settings({"mode": "local"})
assert llm.active() == {"provider": "local", "format": "llama", "url": config.LLM_URL, "key": "none", "model": "m", "context": 65536, "strata": False}  # /props: the model path's stem and n_ctx
lu0 = llm.urlopen  # Strata: /tokenize takes the very body stream() sends (messages + wire()), and plain text as llama-server does
cnt = []
def strata_llm(req, **kw):
    u = getattr(req, "full_url", req)
    if u.endswith("/props"): return io.BytesIO(json.dumps({"model_path": "m.gguf", "default_generation_settings": {"n_ctx": 65536}, "build_info": "Strata 0.2.45"}).encode())
    assert u.endswith("/tokenize"), u
    cnt.append(json.loads(req.data)); return io.BytesIO(json.dumps({"count": 42, "tokens": [0] * 42}).encode())
llm.urlopen = strata_llm
sa = llm.active()
tcall = {"role": "assistant", "content": None, "tool_calls": [{"id": "t1", "type": "function", "function": {"name": "f", "arguments": '{"x": 1}'}}]}
sm = [{"role": "system", "content": "sys"}, {"role": "user", "content": "q"}, tcall, {"role": "tool", "tool_call_id": "t1", "content": "res"}]
stools = [{"type": "function", "function": {"name": "f", "description": "d", "parameters": {"type": "object"}}}]
assert sa["strata"] and llm.count(sa, sm, stools, True) == 42 and llm.count(sa, sm, stools, True, True) == 42 and llm.text_tokens(sa, "hello") == 42
body = {"model": "local", "messages": sm, "tools": stools, "timings_per_token": True, "return_progress": True, "chat_template_kwargs": {"enable_thinking": True}}
assert cnt[0] == body | {"tool_choice": "auto"} and cnt[1] == body | {"tool_choice": "none"}, cnt[:2]  # a capped turn is counted with the tool_choice it is sent with
assert cnt[2] == {"content": "hello"}, cnt[2]
llm.urlopen = lu0
assert llm.extras(True) == {"timings_per_token": True, "return_progress": True, "chat_template_kwargs": {"enable_thinking": True}}
assert llm.extras(False)["chat_template_kwargs"] == {"enable_thinking": False}
# counting: Local exact (the fake server: 1 token per 4 chars), others chars x ratio, recalibrated by every call's usage.prompt_tokens, per model id
m21 = [{"role": "user", "content": "a" * 100}]
al, ao, ao2 = {"provider": "local", "format": "llama", "model": "m", "strata": False}, {"provider": "lan", "format": "openai", "model": "calib-1"}, {"provider": "lan", "format": "openai", "model": "calib-2"}
llm.RATIO.clear()
chars = llm.size(m21, [])
assert llm.count(al, m21, [], False) == 25 and llm.text_tokens(al, "a" * 40) == 10
assert llm.count(ao, m21, [], False) == math.ceil(chars / 3.5) and llm.text_tokens(ao, "a" * 35) == 10
class Fake21:
    def __init__(self, chunks): self.chunks, self.kw, self.chat = chunks, [], NS(completions=NS(create=self.create))
    async def create(self, **kw): self.kw.append(kw); return Stream(self.chunks)
usage21 = lambda p, c, cached=None: NS(choices=[], usage=NS(prompt_tokens=p, completion_tokens=c, prompt_tokens_details=NS(cached_tokens=cached) if cached is not None else None))
async def deltas(cl, a, *args): return [d async for d in llm.stream(cl, a, *args)]
config.save_settings({"mode": "remote"})
fk = Fake21([chunk(text="hi"), chunk(finish="stop"), usage21(120, 3, 100)])
ds = asyncio.run(deltas(fk, ao, m21, [{"type": "function"}], False, 99, True))
assert [d.get("content") for d in ds[:1]] == ["hi"] and ds[1]["finish"] == "stop" and ds[2] == {"usage": {"prompt": 120, "completion": 3, "cached": 100}}
(kw,) = fk.kw  # the capped turn of an openai-format server: no tools, no tool_choice, usage asked for, no llama field, sampling only when set (Remote's are unset)
assert kw == {"model": "calib-1", "messages": m21, "stream": True, "max_tokens": 99, "stream_options": {"include_usage": True}}, kw
assert llm.RATIO == {("lan", "calib-1"): 120 / llm.size(m21, None)} and llm.count(ao, m21, [], False) == math.ceil(chars * 120 / llm.size(m21, None)) and llm.count(ao2, m21, [], False) == math.ceil(chars / 3.5)  # calibrated on what was sent (no tools); another model keeps the start ratio
asyncio.run(deltas(Fake21([chunk(finish="stop"), usage21(60, 1)]), ao, m21, [], False, 9, False))
assert llm.RATIO["lan", "calib-1"] == 60 / chars  # recalibrated after every call
aoo = {"provider": "openai", "format": "openai", "model": "calib-1"}  # same id on another provider: its own ratio, still the start one
assert llm.count(aoo, m21, [], False) == math.ceil(chars / 3.5) and llm.count(ao, m21, [], False) == math.ceil(chars * 60 / chars)
try: llm.estimate({"format": "openai", "model": "calib-1"}, 5); raise SystemExit("a dict with no provider must fail")
except KeyError: pass
gem = lambda text: NS(choices=[NS(delta=NS(content=text, tool_calls=None, model_extra={"extra_content": {"google": {"thought": True}}}), finish_reason=None)])  # Gemini: thinking arrives as content flagged only by this extra field
ds = asyncio.run(deltas(Fake21([gem("<thought>hm"), gem(" ok"), chunk(text="</thought>ans")]), ao, m21, [], False, 99, False))
assert [(d["reasoning"], d["content"]) for d in ds[:2]] == [("hm", None), (" ok", None)] and ds[2]["content"] == "ans" and ds[2]["reasoning"] is None
try: asyncio.run(deltas(Fake21([gem("cut")]), ao, m21, [], False, 99, False)); raise SystemExit("a stream with no finish_reason must fail")  # a cut reply
except llm.ProviderError as e: assert "ended the reply before finishing" in str(e)
config.save_settings({"mode": "local"})
fk = Fake21([chunk(text="x")])
asyncio.run(deltas(fk, {"provider": "local", "format": "llama", "model": "m"}, m21, [{"type": "function"}], True, 99, True))  # Local keeps tools with tool_choice none, and the llama fields
assert fk.kw[0]["tools"] == [{"type": "function"}] and fk.kw[0]["tool_choice"] == "none" and fk.kw[0]["model"] == "local" and fk.kw[0]["extra_body"] == llm.extras(True) and "stream_options" not in fk.kw[0] and not {"temperature", "top_p"} & set(fk.kw[0])  # Local sends no sampling: the server's own
# settings: models and the selected model per mode, sampling a number or null
config.SETTINGS = tmpd / "s21b.json"
config.save_settings({"mode": "remote"})
c = config.cfg()
assert c["model"] == "gemini-3.8-flash" and c["models"] == [{"id": i, "provider": "gemini"} for i in ("gemini-3.8-flash", "gemini-3.6-flash", "gemini-4-hydrogen")] and all(c[k] is None for k in config.SAMPLING)
d = config.defaults("lan")
assert (d["model"], d["models"], d["temperature"], d["top_p_think"]) == ("", [], 0.4, 0.95) and config.defaults()["models"] == [] and {"model", "models"} <= config.MODE_KEYS
config.save_settings({"temperature": 0.7, "top_p": None, "model": "gemini-3.6-flash"})
assert (config.cfg()["temperature"], config.cfg()["top_p"], config.cfg()["model"]) == (0.7, None, "gemini-3.6-flash") and config.read_json(config.SETTINGS)["remote"] == {"temperature": 0.7, "top_p": None, "model": "gemini-3.6-flash"}
config.save_settings({"mode": "lan", "models": [{"id": "a", "context": 4096}, {"id": "b", "context": 1}], "model": "a", "temperature": None, "top_p_think": 0.5})
assert config.read_json(config.SETTINGS)["lan"] == {"models": [{"id": "a", "context": 4096}, {"id": "b", "context": 1}], "model": "a", "temperature": None, "top_p_think": 0.5}
config.save_settings({"mode": "local", "temperature": None}); assert config.cfg()["temperature"] is None  # null in any mode
before = config.read_json(config.SETTINGS)
ok = {"id": "a", "context": 4096}
for bad, msg in [({"models": "x"}, "must be a list"), ({"models": ["a"]}, "each model must have exactly"), ({"models": [ok | {"provider": "gemini"}]}, "exactly ['context', 'id']"), ({"models": [{"id": "a"}]}, "each model must have"),
                 ({"models": [ok | {"id": ""}]}, "non-empty string"), ({"models": [ok | {"id": 5}]}, "non-empty string"), ({"models": [ok | {"context": 0}]}, "at least 1"), ({"models": [ok | {"context": 1.5}]}, "whole number"),
                 ({"models": [ok | {"context": True}]}, "whole number"), ({"models": [ok | {"context": "8"}]}, "whole number"), ({"models": [ok, ok]}, "unique"), ({"model": 5}, "model must be a str"),
                 ({"temperature": "hot"}, "must be a number or null"), ({"top_p": True}, "must be a number or null"), ({"top_p": 0}, "between 0.01 and 1"), ({"temperature": 9}, "between 0 and 2"),
                 ({"answer_tokens": None}, "must be a number"), ({"fail_limit": None}, "must be a number"), ({"mode": "remote", "models": [{"id": "a", "context": 1}]}, "exactly ['id', 'provider']"),
                 ({"mode": "remote", "models": [{"id": "a", "context": 1, "provider": "gemini"}]}, "exactly ['id', 'provider']"), ({"mode": "remote", "models": [{"id": "a"}]}, "exactly ['id', 'provider']"),
                 ({"mode": "remote", "models": [{"id": "a", "provider": "cloud"}]}, "provider of a must be one of"), ({"mode": "remote", "model": "x", "temperature": "bad"}, "must be a number or null")]:
    refuses(lambda: config.save_settings(bad), msg)
    assert config.read_json(config.SETTINGS) == before, bad  # nothing half-saved
config.save_settings({"mode": "remote", "models": [{"id": "c", "provider": "gemini"}, {"id": "d", "provider": "openai"}]})
assert [m["id"] for m in config.cfg()["models"]] == ["c", "d"]
# 2.1b providers the user adds (Settings › Providers: an OpenAI-compatible URL, its key in .env) and each model's own settings (Settings › Model)
config.SETTINGS = tmpd / "s21c.json"
config.save_settings({"mode": "remote"})
assert config.key_name("nvidia") == "NVIDIA_API_KEY" and config.remote_providers() == ("gemini", "openai") and config.keys() == config.KEYS
refuses(lambda: main.api_keys(name="NVIDIA_API_KEY", value="nv-secret-1"), "unknown key")  # only once its provider is added
nv = {"name": "NVIDIA build", "url": "https://integrate.api.nvidia.com/v1"}
before = config.read_json(config.SETTINGS)
for bad, msg in [({"providers": {"NV": nv}}, "lowercase letters"), ({"providers": {"1x": nv}}, "starting with a letter"), ({"providers": {"gemini": nv}}, "built-in"), ({"providers": {"lan": nv}}, "built-in"),
                 ({"providers": {"nv": {"name": "x"}}}, "exactly ['name', 'url']"), ({"providers": {"nv": nv | {"name": " "}}}, "non-empty"), ({"providers": {"nv": nv | {"url": "ftp://x"}}}, "http:// or https://"),
                 ({"providers": {"nv": nv | {"url": "https://"}}}, "http:// or https://"), ({"providers": []}, "providers must be a dict"), ({"models": [{"id": "k", "provider": "nvidia"}]}, "provider of k must be one of")]:
    refuses(lambda: config.save_settings(bad), msg)
    assert config.read_json(config.SETTINGS) == before, bad
config.save_settings({"providers": {"nvidia": nv}})
assert config.cfg()["providers"] == {"nvidia": nv} and config.read_json(config.SETTINGS)["providers"] == {"nvidia": nv} and config.remote_providers() == ("gemini", "openai", "nvidia") and config.keys() == config.KEYS + ("NVIDIA_API_KEY",)  # shared by the modes
config.save_settings({"mode": "lan"}); assert config.cfg()["providers"] == {"nvidia": nv}; config.save_settings({"mode": "remote"})
assert llm.provider("nvidia") == {"name": "NVIDIA build", "url": nv["url"], "format": "openai", "key": "NVIDIA_API_KEY"} and llm.provider("gemini") is llm.PROVIDERS["gemini"]
refuses(lambda: llm.provider("cloud"), "unknown provider 'cloud': add it in Settings › Providers")
config.save_settings({"model": "k", "models": [{"id": "k", "provider": "nvidia"}, {"id": "k2", "provider": "nvidia"}, {"id": "g", "provider": "gemini"}]})
config.ENV.pop("NVIDIA_API_KEY", None)
refuses(llm.active, "NVIDIA_API_KEY is not set: add it in Settings › Providers")
assert main.api_keys(name="NVIDIA_API_KEY", value="nv-secret-1") == {"NVIDIA_API_KEY": True} and config.ENV["NVIDIA_API_KEY"] == "nv-secret-1"
refuses(llm.active, "no context-window source for nvidia yet: set the model's context window in Settings › Model")  # the provider can't say it
config.save_settings({"model_settings": {"k": {"context": 131072, "answer_tokens": 16384, "reasoning_effort": "low", "temperature": None}, "g": {"answer_tokens": 512, "top_p": 0.5}}})
a = llm.active()
assert a == {"provider": "nvidia", "format": "openai", "url": nv["url"], "key": "nv-secret-1", "model": "k", "context": 131072}, a
c = config.cfg()
assert (c["answer_tokens"], c["temperature"], c["top_p"]) == (16384, None, None) and "reasoning_effort" not in c and "context" not in c  # the selected model's answer cap and sampling; another model's don't apply
config.save_settings({"model": "g"}); assert (config.cfg()["answer_tokens"], config.cfg()["top_p"]) == (512, 0.5); config.save_settings({"model": "k"})
assert config.read_json(config.SETTINGS)["remote"]["model_settings"]["k"] == {"context": 131072, "answer_tokens": 16384, "reasoning_effort": "low", "temperature": None}
before = config.read_json(config.SETTINGS)
for bad, msg in [({"model_settings": {"k": {"nope": 1}}}, "may only have"), ({"model_settings": {"k": []}}, "may only have"), ({"model_settings": {"k": {"reasoning_effort": "medium"}}}, "reasoning effort must be one of"),
                 ({"model_settings": {"k": {"context": 0}}}, "at least 1"), ({"model_settings": {"k": {"context": 1.5}}}, "whole number"), ({"model_settings": {"k": {"answer_tokens": 100}}}, "between 256 and 32768"),
                 ({"model_settings": {"k": {"answer_tokens": None}}}, "must be a number"), ({"model_settings": {"k": {"top_p": 0}}}, "between 0.01 and 1"), ({"model_settings": "x"}, "model_settings must be a dict"),
                 ({"providers": {}}, "nvidia still has models: remove them in Settings › Model first")]:
    refuses(lambda: config.save_settings(bad), msg)
    assert config.read_json(config.SETTINGS) == before, bad
fk = Fake21([chunk(finish="stop")])  # reasoning_effort only when the model sets it, never to llama-server; k's temperature is null: not sent
asyncio.run(deltas(fk, a, m21, [], False, 99, True)); asyncio.run(deltas(fk, a | {"model": "g"}, m21, [], False, 99, True))
assert fk.kw[0]["reasoning_effort"] == "low" and fk.kw[0]["max_tokens"] == 99 and not {"temperature", "top_p"} & set(fk.kw[0]) and "reasoning_effort" not in fk.kw[1], fk.kw
class FakeC21:  # a plain (summary, Test) call
    def __init__(self): self.kw, self.chat = [], NS(completions=NS(create=self.create))
    async def create(self, **kw): self.kw.append(kw); return NS(choices=[NS(message=NS(content="ok"))], usage=None)
fc = FakeC21()
assert asyncio.run(llm.complete(fc, a, m21, max_tokens=16)) == "ok" and fc.kw[0]["reasoning_effort"] == "low" and fc.kw[0]["max_tokens"] == 16
asyncio.run(llm.complete(fc, a | {"model": "g"}, m21)); asyncio.run(llm.complete(fc, {"provider": "local", "format": "llama", "model": "k"}, m21))
assert "reasoning_effort" not in fc.kw[1] and "reasoning_effort" not in fc.kw[2]
config.save_settings({"mode": "lan", "model": "q", "models": [{"id": "q", "context": 8192}], "model_settings": {"q": {"temperature": None, "top_p": 0.9}}})
assert (config.cfg()["temperature"], config.cfg()["top_p"], config.cfg()["top_p_think"]) == (None, 0.9, 0.95)  # LAN too: null = not sent for this model, an unset key keeps the mode's value
config.save_settings({"mode": "remote"})
assert [(m["id"], m["context"], m["key_missing"]) for m in main.api_models()["models"]] == [("k", 131072, False), ("k2", None, False), ("g", None, False)]  # its own window, else the cached one
s = main.api_settings()
assert [(p["id"], p["name"], p["key"], p["builtin"], p["window"]) for p in s["providers"]] == [("gemini", "Gemini", "GEMINI_API_KEY", True, True), ("openai", "OpenAI", "OPENAI_API_KEY", True, False), ("nvidia", "NVIDIA build", "NVIDIA_API_KEY", False, False)]
assert s["keys"]["NVIDIA_API_KEY"] is True and "nv-secret-1" not in json.dumps(s) and s["presets"]["nvidia"]["url"] == nv["url"] and s["efforts"] == config.EFFORTS
seen = []
llm.urlopen = lambda req, timeout=0: (seen.append(req), io.BytesIO(b'{"data": [{"id": "z-ai/glm"}]}'))[1]  # "Fetch from provider": its /models, the key as a Bearer token
assert main.api_models_fetch(provider="nvidia") == {"provider": "nvidia", "ids": ["z-ai/glm"]} and seen[0].full_url == nv["url"] + "/models" and seen[0].get_header("Authorization") == "Bearer nv-secret-1"
llm.urlopen = lu
refuses(lambda: main.api_models_fetch(provider="cloud"), "provider must be one of ('gemini', 'openai', 'nvidia')")
assert services.health() == "ready"
config.save_settings({"model": "g", "models": [{"id": "g", "provider": "gemini"}], "model_settings": {}, "providers": {}})  # one call: the models go, so the provider can
assert config.keys() == config.KEYS and config.ENV["NVIDIA_API_KEY"] == "nv-secret-1"  # its key stays in .env (another tool may use it) until removed by hand
config.save_json(config.SETTINGS, config.read_json(config.SETTINGS) | {"remote": {"model": "k", "models": [{"id": "k", "provider": "nvidia"}]}})  # a provider removed by hand while a model names it
assert services.health() == "not set up" and main.api_models()["models"][0]["id"] == "k" and [p["id"] for p in main.api_settings()["providers"]] == ["gemini", "openai"]  # no 500: the page still opens
config.ENV.clear(); config.ENV.update(env_saved); config.SETTINGS = settings_saved
# 2.2 the loop on llm.py: a full task in LAN mode against a fake OpenAI-format server (stdlib http.server in a thread, port 0)
import http.server, threading, traceback
KEY = "sk-FAKE-LEAK-9f3a"
ALLOWED = {"model", "messages", "tools", "stream", "stream_options", "max_tokens", "temperature", "top_p"}  # nothing llama-only: no top_k, min_p, timings_per_token, return_progress, chat_template_kwargs, tool_choice
class FakeOpenAI(http.server.BaseHTTPRequestHandler):
    reqs, replies, bad = [], [], []  # what arrived; the scripted replies (a list of chunks, or (status, body)); what the server found wrong
    def log_message(self, *a): pass
    gets, get_status, models = [], 200, ["fake", "other"]  # GET /models: what arrived (path, Authorization), the status to answer, the ids
    def do_GET(self):
        FakeOpenAI.gets.append((self.path, self.headers["Authorization"]))
        raw = json.dumps({"data": [{"id": m, "object": "model"} for m in FakeOpenAI.models]}).encode()
        self.send_response(FakeOpenAI.get_status); self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(raw))); self.end_headers(); self.wfile.write(raw)
    def do_POST(self):
        b = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        FakeOpenAI.reqs.append({"auth": self.headers["Authorization"], "path": self.path, "body": b})
        FakeOpenAI.bad += [f"field {k}" for k in b if k not in ALLOWED] + ([] if not b.get("stream") or b["stream_options"] == {"include_usage": True} else ["stream_options"])
        ids = set()
        for m in b["messages"]:  # strict servers: no llama field on a message, every tool message answers a call made before it
            ids |= {c["id"] for c in m.get("tool_calls", [])}
            FakeOpenAI.bad += (["reasoning_content"] if "reasoning_content" in m else []) + ([f"orphan {m['tool_call_id']}"] if m["role"] == "tool" and m["tool_call_id"] not in ids else [])
        r = FakeOpenAI.replies.pop(0)
        if isinstance(r, tuple):
            raw = json.dumps(r[1]).encode()
            self.send_response(r[0]); self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(raw))); self.end_headers(); self.wfile.write(raw)
            return
        self.send_response(200); self.send_header("Content-Type", "text/event-stream"); self.end_headers()
        for c in r + ["[DONE]"]:
            self.wfile.write(b"data: " + (c if c == "[DONE]" else json.dumps(c)).encode() + b"\n\n"); self.wfile.flush()
ck = lambda delta=None, finish=None, usage=None: {"id": "c", "object": "chat.completion.chunk", "created": 0, "model": "fake", "choices": [] if delta is None else [{"index": 0, "delta": delta, "finish_reason": finish}]} | ({"usage": usage} if usage else {})
SIG = {"google": {"thought_signature": "sig-1"}}
first = [ck({"role": "assistant", "reasoning_content": "think "}), ck({"reasoning_content": "hard"}), ck({"content": "Look"}), ck({"content": "ing."}),
         ck({"tool_calls": [{"index": 0, "id": "call_1", "type": "function", "function": {"name": "web_search", "arguments": ""}, "extra_content": SIG}]}),
         ck({"tool_calls": [{"index": 0, "function": {"arguments": '{"query": '}}]}), ck({"tool_calls": [{"index": 0, "function": {"arguments": '"zz"}'}}]}), ck({}, "tool_calls"),
         ck(usage={"prompt_tokens": 1000, "completion_tokens": 12, "total_tokens": 1012, "prompt_tokens_details": {"cached_tokens": 5}})]
second = [ck({"role": "assistant", "reasoning": "alt "}), ck({"content": "all done"}), ck({}, "stop"), ck(usage={"prompt_tokens": 2000, "completion_tokens": 3, "total_tokens": 2003})]
third = [ck({"content": "again"}), ck({}, "stop"), ck(usage={"prompt_tokens": 500, "completion_tokens": 1, "total_tokens": 501})]
srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), FakeOpenAI)
threading.Thread(target=srv.serve_forever, daemon=True).start()
real_openai, ws_real = llm.AsyncOpenAI, loop.TOOLS["web_search"]
def ws21(query): return f"hits for {query}"
ws21.__dict__.update(ws_real.__dict__)  # schema and kinds
loop.TOOLS["web_search"] = ws21
saved_run = dispatch.stdio_client, dispatch.ClientSession
dispatch.stdio_client, dispatch.ClientSession = lambda p: contextlib.nullcontext((None, None)), Session
config.SETTINGS = tmpd / "s22.json"
config.save_settings({"mode": "local"})  # a chat saved in Local mode: a tool call with its id, then the answer
llm.urlopen, llm.AsyncOpenAI = fake_llm, Client
ctl["answer_now"], streams[:], plan[:] = False, [], [Stream([chunk([call(0, "loc")])]), Stream([chunk(text="local answer")])]
answer, _, _, saved_loc = asyncio.run(loop.run("q-local", emit=lambda e: None, control=ctl, log=lambda s: None))
assert answer == "local answer" and saved_loc[0]["tool_calls"][0]["id"] == "c0"
past = [{"question": "q-local", "answer": answer, "msgs": saved_loc}]
def boom_open(*a, **kw): raise AssertionError("a Local-only call (/props, /tokenize, slots) outside Local mode")
llm.urlopen, llm.AsyncOpenAI = boom_open, real_openai
config.ENV.clear(); config.ENV.update({"LAN_URL": f"http://127.0.0.1:{srv.server_port}/v1", "LAN_API_KEY": KEY})
config.save_settings({"mode": "lan", "model": "fake", "models": [{"id": "fake", "context": 20000}], "tokens_per_call": 20000, "answer_tokens": 256})  # one tool call, then the capped turn
llm.RATIO.clear()
ev, logs, err = [], [], io.StringIO()
FakeOpenAI.replies[:] = [first, second]
with contextlib.redirect_stderr(err):
    answer, trace, st, saved = asyncio.run(loop.run("q-lan", past=past, emit=ev.append, control=ctl, log=logs.append, chat="lanchat"))
r1, r2 = FakeOpenAI.reqs
assert FakeOpenAI.bad == [] and answer == "all done" and r1["path"] == "/v1/chat/completions" and r1["auth"] == r2["auth"] == "Bearer " + KEY
assert "tools" in r1["body"] and "tools" not in r2["body"] and not {"tool_choice", "extra_body", "top_k"} & (set(r1["body"]) | set(r2["body"])), (r1["body"].keys(), r2["body"].keys())  # the capped turn: no tools (and no tool_choice at all)
assert r1["body"]["model"] == "fake" and (r1["body"]["temperature"], r1["body"]["top_p"]) == (0.4, 0.8) and r1["body"]["max_tokens"] == 256  # LAN keeps today's sampling numbers
assert "Tool call limit reached" in r2["body"]["messages"][-1]["content"]
sent = [c for m in r2["body"]["messages"] for c in m.get("tool_calls", [])]
assert sent[0]["id"] == "c0" and sent[1] == {"id": "call_1", "type": "function", "function": {"name": "web_search", "arguments": '{"query": "zz"}'}, "extra_content": SIG}  # the Local turn replayed as saved; the opaque field back unchanged
assert saved[0]["tool_calls"][0]["extra_content"] == SIG and "reasoning_content" not in saved[0]  # kept in saved, no llama field on a message outside Local
assert "".join(e["text"] for e in ev if e["type"] == "reasoning") == "think hardalt " and "".join(e["text"] for e in ev if e["type"] == "content") == "Looking.all done"  # reasoning_content or reasoning
assert [e for e in ev if e["type"] == "meta"] == [{"type": "meta", "model": "fake", "n_ctx": 20000, "steps": 1}]
assert [e["phase"] for e in ev if e["type"] == "progress"] and {e["phase"] for e in ev if e["type"] == "progress"} == {"gen"}  # progress from the text written: no prompt-reading phase
b1, b2 = [e for e in ev if e["type"] == "budget"]
s1, s2 = llm.size(r1["body"]["messages"], r1["body"]["tools"]), llm.size(r2["body"]["messages"], r1["body"]["tools"])
assert b1["n"] == math.ceil(s1 / 3.5) and b1["n_ctx"] == 20000 and b1["exact"] is False and b2["exact"] is False  # the first call: the start ratio; an estimate outside Local
assert b2["n"] == math.ceil(s2 * 1000 / s1)  # the second: recalibrated by the first call's usage.prompt_tokens
assert llm.RATIO == {("lan", "fake"): 2000 / llm.size(r2["body"]["messages"], None)}  # and again after the second, on what that one really sent (no tools)
assert (st["model"], st["prompt_tokens"], st["completion_tokens"], st["cached_tokens"], st["prompt_tps"]) == ("fake", 3000, 15, 5, None) and st["gen_tps"] > 0 and not any(k in st for k in ("prompt_n", "timings"))
# the chat continues in LAN mode (its history now has the opaque field), keyless: "Bearer none", never the environment's key
config.ENV.pop("LAN_API_KEY")
os.environ["OPENAI_API_KEY"] = "sk-from-environment"
FakeOpenAI.replies[:] = [third]
past2 = past + [{"question": "q-lan", "answer": answer, "msgs": saved}]
asyncio.run(loop.run("again?", past=past2, emit=ev.append, control=ctl, log=logs.append, chat="lanchat"))
del os.environ["OPENAI_API_KEY"]
r3 = FakeOpenAI.reqs[2]
assert r3["auth"] == "Bearer none" and FakeOpenAI.bad == [] and [c for m in r3["body"]["messages"] for c in m.get("tool_calls", [])][1]["extra_content"] == SIG
assert st["forced"] == "cap of 1 tool calls reached"  # the capped run says what forced its answer
# parallel tool calls streamed under ONE index (Gemini): each stays its own call, with its own id and result; one call split over pieces stays one
tc = lambda **f: {"index": 0, **f}
fn = lambda name="", args="": {"function": {"name": name, "arguments": args}}
cases = {
    "one chunk": [[tc(id="g1", **fn("web_search", '{"query": "a"}')), tc(id="g2", **fn("web_search", '{"query": "b"}'))]],
    "two chunks": [[tc(id="g1", **fn("web_search", '{"query": "a"}'))], [tc(id="g2", **fn("web_search", '{"query": "b"}'))]],
    "pieces": [[tc(id="g1", **fn("web_search", '{"query": '))], [tc(**fn("", '"a"}'))], [tc(id="g2", **fn("web_search", '{"query": "b"}'))]],
}
config.save_settings({"tokens_per_call": 2000})
for label, pieces in cases.items():
    FakeOpenAI.reqs[:], FakeOpenAI.replies[:] = [], [[ck({"tool_calls": ps}) for ps in pieces] + [ck({}, "tool_calls"), ck(usage={"prompt_tokens": 9, "completion_tokens": 1, "total_tokens": 10})], second]
    asyncio.run(loop.run("par", emit=ev.append, control=ctl, log=logs.append, chat="lanchat"))
    msgs2 = FakeOpenAI.reqs[1]["body"]["messages"]
    made = [c for m in msgs2 for c in m.get("tool_calls", [])]
    assert [(c["id"], c["function"]["name"], c["function"]["arguments"]) for c in made] == [("g1", "web_search", pieces[0][0]["function"]["arguments"] + (pieces[1][0]["function"]["arguments"] if label.startswith("pieces") else "")), ("g2", "web_search", '{"query": "b"}')], (label, made)
    assert [(m["tool_call_id"], m["content"]) for m in msgs2 if m["role"] == "tool"] == [("g1", "hits for a"), ("g2", "hits for b")], label
config.save_settings({"tokens_per_call": 20000})
# runs ledger: a saved turn stores its outcome (done, or forced with the reason); /api/runs lists it with its place in the chat (the #chat/<id>/t/<n> anchor), tokens, calls and model
async def ledger_run(chat, task):
    r = await main.api_run(task=task, think=False, chat=chat, project=None)
    return "".join([c.decode() if isinstance(c, bytes) else c async for c in r.body_iterator])
FakeOpenAI.replies[:] = [first, second]
assert '"type": "done"' in asyncio.run(ledger_run("led1", "forced q"))
FakeOpenAI.replies[:] = [third]
assert '"type": "done"' in asyncio.run(ledger_run("led2", "done q"))
rs = {r["chat"]: r for r in main.api_runs()}
assert (rs["led1"]["outcome"], rs["led1"]["detail"], rs["led1"]["calls"], rs["led1"]["turn"], rs["led1"]["model"], rs["led1"]["est"], rs["led1"]["title"]) == ("forced", "cap of 1 tool calls reached", 1, 1, "fake", True, "forced q"), rs["led1"]
assert (rs["led2"]["outcome"], rs["led2"]["detail"], rs["led2"]["calls"], rs["led2"]["tokens"] > 0) == ("done", None, 0, True)
# a turn saved before outcomes were stored has none; compaction summaries and forks' copies are not runs; a compacted turn has no anchor and the summary counts as a shown turn
history.add_to_history("old1", "oldq", "a", [{"type": "tool", "text": "x", "step": 1}, {"type": "nar", "text": "y"}], {"model": "m", "seconds": 5, "budget": {"n": 900, "exact": True}})
history.add_to_history("old1", "oldq2", "a", [], {"model": "m", "seconds": 1}); history.compact_chat("old1", "summary", 1)
ro = [r for r in main.api_runs() if r["chat"] == "old1"]
assert sorted((r["seconds"], r["title"], r["outcome"], r["turn"] or 0, r["calls"], r["tokens"] or 0, r["est"]) for r in ro) == [(1, "oldq", None, 2, 0, 0, False), (5, "oldq", None, 0, 1, 900, False)], ro  # the title is the chat's  # the kept turn is shown 2nd, after the summary
fk = history.fork_chat("led2")
assert not [r for r in main.api_runs() if r["chat"] == fk] and history.turns(fk)[0]["answer"] == "again" and len([r for r in main.api_runs() if r["chat"] == "led2"]) == 1
# a provider error ends the run with its message verbatim; no retry (the SDK's default would retry a 429)
config.ENV["LAN_API_KEY"] = KEY
fails = []
for status, msg in [(400, "This model's maximum context length is 4 tokens, you sent 9."), (429, "Rate limit reached: try again in 20s")]:
    FakeOpenAI.reqs[:], FakeOpenAI.replies[:] = [], [(status, {"error": {"message": msg, "type": "invalid_request_error", "code": "x"}})]
    try:
        with contextlib.redirect_stderr(err):
            asyncio.run(loop.run("boom", emit=ev.append, control=ctl, log=logs.append, chat="lanchat"))
        raise SystemExit("provider error not raised")
    except llm.ProviderError as e:
        assert str(e) == msg and len(FakeOpenAI.reqs) == 1 and KEY not in str(e), (str(e), len(FakeOpenAI.reqs))
        fails.append("".join(traceback.format_exception(e)))
FakeOpenAI.reqs[:], FakeOpenAI.replies[:] = [], [(500, {"detail": "plain"})]  # no error.message: the body as it came
try:
    asyncio.run(loop.run("boom", emit=ev.append, control=ctl, log=logs.append, chat="lanchat"))
except llm.ProviderError as e:
    assert str(e) == '{"detail": "plain"}'
# the key reaches the provider and nothing else: no event, log line, trace, error, stderr, /api/settings or /api/status output
assert config.ENV["LAN_API_KEY"] == KEY and "sk-from-environment" not in json.dumps(ev)
seen = [json.dumps([ev, trace, st, saved]) + "\n".join(logs) + err.getvalue() + "\n".join(fails)]  # everything the key could leak into, checked at the end of the section
# 2.3 readiness per mode: Local as before, LAN asks GET /models with the key, Remote makes no network call; the last provider error rides in status until the next success
reply = lambda text: (200, {"id": "c", "object": "chat.completion", "created": 0, "model": "fake", "choices": [{"index": 0, "message": {"role": "assistant", "content": text}, "finish_reason": "stop"}], "usage": {"prompt_tokens": 5, "completion_tokens": 2, "total_tokens": 7}})
for i in range(6): history.add_to_history("cp", f"q{i}", "a", [], {})
FakeOpenAI.reqs[:], FakeOpenAI.replies[:] = [], [(400, {"error": {"message": "ctx too long"}})]
assert asyncio.run(main.api_compact(chat="cp")) == {"ok": False, "error": "ctx too long"}  # /api/compact: the provider's message, like a connection error
config.save_settings({"mode": "lan"})
assert services.health() == "ready" and FakeOpenAI.gets[-1] == ("/v1/models", "Bearer " + KEY)
st = main.status()
assert (st["mode"], st["health"], st["running"]) == ("lan", "ready", None)
async def ok_reply():
    async with llm.client(llm.active()) as cl: return await llm.complete(cl, llm.active(), [{"role": "user", "content": "hi"}])
FakeOpenAI.replies[:] = [reply("hi")]
assert asyncio.run(ok_reply()) == "hi"
config.ENV.pop("LAN_API_KEY")
assert services.health() == "ready" and FakeOpenAI.gets[-1][1] is None  # keyless: no Authorization header
FakeOpenAI.get_status = 401
assert services.health() == "error 401"
FakeOpenAI.get_status = 200
config.ENV["LAN_URL"] = "http://127.0.0.1:1/v1"
assert services.health() == "stopped"
config.ENV.pop("LAN_URL")
assert services.health() == "not set up"
config.ENV["LAN_API_KEY"] = KEY; config.ENV["LAN_URL"] = f"http://127.0.0.1:{srv.server_port}/v1"
calls = []
def no_net(req, **kw): calls.append(getattr(req, "full_url", req)); raise URLError("no network in Remote")
saved_open = services.urlopen, llm.urlopen, main.urlopen, llm.AsyncOpenAI
services.urlopen = llm.urlopen = main.urlopen = no_net
llm.AsyncOpenAI = lambda **kw: calls.append("client") or (_ for _ in ()).throw(URLError("no network in Remote"))
config.save_settings({"mode": "remote"})
assert services.health() == "not set up"  # no GEMINI_API_KEY
config.ENV["GEMINI_API_KEY"] = "g-secret"
st = main.status()
assert (st["mode"], st["health"], st["running"]) == ("remote", "ready", None) and not [u for u in calls if not u.startswith(config.SEARX)], calls  # only SearXNG was probed
config.ENV.pop("GEMINI_API_KEY")
services.urlopen, llm.urlopen, main.urlopen, llm.AsyncOpenAI = saved_open
seen.append(json.dumps(st))
# 2.4 Test per mode: LAN and Remote send a 16-token reply through the client and report model, context, latency and tok/s from usage
config.save_settings({"mode": "lan"})
FakeOpenAI.reqs[:], FakeOpenAI.replies[:] = [], [reply("hi")]
r = main.api_test(what="model")["text"]
assert r.startswith("fake · 20,000 context · ") and " ms · " in r and r.endswith(" tok/s"), r
assert (FakeOpenAI.reqs[0]["auth"], FakeOpenAI.reqs[0]["body"]["max_tokens"], FakeOpenAI.reqs[0]["body"]["messages"]) == ("Bearer " + KEY, 16, [{"role": "user", "content": "Say hi."}])
no_usage = reply("hi"); del no_usage[1]["usage"]
FakeOpenAI.replies[:] = [no_usage]
assert main.api_test(what="model")["text"].endswith(" ms")  # nothing reported: no made-up tok/s
FakeOpenAI.replies[:] = [(429, {"error": {"message": "quota exceeded for today"}})]
refuses(lambda: main.api_test(what="model"), "quota exceeded for today")
GEM = "You exceeded your current quota.\nlimit: 5, model: gemini-4-hydrogen\nPlease retry in 3.41s. https://ai.google.dev/gemini-api/docs/rate-limits"
gem429 = (429, [{"error": {"code": 429, "message": GEM, "status": "RESOURCE_EXHAUSTED", "details": [{"@type": "x", "violations": []}]}}])  # Gemini's list-shaped error body
FakeOpenAI.replies[:] = [gem429]
try: main.api_test(what="model")
except AssertionError as e: assert str(e) == GEM and KEY not in str(e), str(e)  # the inner message only, not the raw JSON
else: raise SystemExit("no error")
async def run_events():  # the run's error event, as the page receives it
    r = await main.api_run(task="q", think=False, chat="rl429", project=None)
    return "".join([c.decode() if isinstance(c, bytes) else c async for c in r.body_iterator])
FakeOpenAI.reqs[:], FakeOpenAI.replies[:] = [], [gem429]
out = asyncio.run(run_events())
assert json.dumps(GEM)[1:-1] in out and "RESOURCE_EXHAUSTED" not in out and KEY not in out and len(FakeOpenAI.reqs) == 1, out  # the inner message in the event; no retry
er = [r for r in main.api_runs() if r["chat"] == "rl429"]  # a failed run saves no turn: its ledger row is the only trace
assert [(r["outcome"], r["detail"], r["turn"], r["model"], r["title"]) for r in er] == [("error", GEM, None, None, "q")] and history.turns("rl429") == [] and "rl429" not in [c["id"] for c in history.chats()], er
assert '"kind": "quota"' in out and er[0]["kind"] == "quota"  # the event and the ledger row carry the kind, taken from the HTTP status
assert [llm.kind(llm.ProviderError("m", c)) for c in (429, 503, 529, 401, 403, 404, 400, 500, None)] == ["quota", "overloaded", "overloaded", "key", "key", "model", "", "", ""]
assert [llm.kind(e) for e in (URLError("refused"), TimeoutError(), ValueError("x"), AssertionError("x"))] == ["network", "network", "", ""]  # connection and timeout; anything else says nothing
async def fail_events(chat):
    return "".join([c.decode() if isinstance(c, bytes) else c async for c in (await main.api_run(task="f", think=False, chat=chat, project=None)).body_iterator])
def boom_run(*a, **kw): raise RuntimeError("loop broke")
for chat, own in [("rlurl", None), ("rlboom", "loop broke")]:  # every failed run gets its ledger row, with its kind: one that fails before any model call (no LAN_URL), one whose loop raises a plain error
    lan_url = None if own else config.ENV.pop("LAN_URL")
    real_run, loop.run = loop.run, (boom_run if own else loop.run)
    try: out = asyncio.run(fail_events(chat))
    finally: loop.run = real_run; lan_url and config.ENV.update(LAN_URL=lan_url)
    rows = [r for r in main.api_runs() if r["chat"] == chat]
    assert '"type": "error"' in out and '"kind": ' in out and [(r["outcome"], r["turn"]) for r in rows] == [("error", None)] and rows[0]["detail"] and rows[0]["kind"] is not None and history.turns(chat) == [], (out, rows)
    assert not own or own in rows[0]["detail"], rows  # the loop's own failure, not a missing setting
async def stop_run():  # Stop: the task is cancelled while run() works
    async def slow(*a, **kw): await asyncio.sleep(60)
    real, loop.run = loop.run, slow  # the loop owns run(): api_run picks up the fake there
    try:
        r = await main.api_run(task="stop me", think=False, chat="stp1", project=None)
        await asyncio.sleep(0.05)
        await main.api_cancel(chat="stp1")
        return "".join([c.decode() if isinstance(c, bytes) else c async for c in r.body_iterator])
    finally: loop.run = real
assert '"type": "stopped"' in asyncio.run(stop_run())
assert [(r["outcome"], r["detail"], r["title"], r["turn"]) for r in main.api_runs() if r["chat"] == "stp1"] == [("stopped", "", "stop me", None)] and history.turns("stp1") == []
assert history.clip("x" * 80) == "x" * 80 and history.clip("word " * 30) == ("word " * 30)[:80] + "…"  # a long title ends in an ellipsis, a short one is whole
history.delete_chat("stp1"); assert not [r for r in main.api_runs() if r["chat"] == "stp1"]  # deleting a chat takes its ledger rows
# the busy rule, one for every route: a running chat refuses what would write under the run, allows the rest
history.add_to_history("bz", "q", "a", [], {})
bz = seed("bz")
def refused(f, msg):
    try: f(); raise SystemExit(f"{msg!r} not refused")
    except AssertionError as e: assert msg in str(e), (msg, e)
resp = asyncio.run(main.api_run(task="t", think=False, chat="bz", project=None))
assert resp.status_code == 409 and resp.body == b'{"active":true}'  # the page attaches instead
refused(lambda: main.api_clear(chat="bz"), "chat is running")
refused(lambda: main.api_undo(chat="bz", project="p", ref="r"), "chat is running")
refused(lambda: main.api_undo(chat=None, project="p", ref="r"), "a run is active")
refused(lambda: main.api_comment(project="", path="x", line=1, expect="", comment="c", chat="bz"), "chat is running")
assert asyncio.run(main.api_compact(chat="bz")) == {"ok": False, "error": "a run is active; stop it first"}
real_health, main.health = main.health, lambda: "ready"
refused(lambda: main.api_test(what="model"), "busy with a run")
main.health = real_health
refused(lambda: main.api_chat_meta(id="bz", pinned=None, title=None, unread=None, archived=None, project="somewhere"), "chat is running")  # the run's workdir is fixed
assert main.api_chat_meta(id="bz", pinned=True, title="t", unread=True, archived=True, project=None) == {"ok": True}  # the rest may change meanwhile
fk = main.api_chat_fork(id="bz")["chat"]; assert history.turns(fk)[0]["answer"] == "a"; history.delete_chat(fk)
assert asyncio.run(main.api_steer(chat="bz", message=" go ", answer_now=True)) == {"ok": True} and bz.control == {"inject": ["go"], "answer_now": True}
assert asyncio.run(main.api_steer(chat="other", message="x")) == {"ok": False, "error": "no active run for this chat"}
assert [a["chat"] for a in main.status()["active"]] == ["bz"] and runs.busy("bz") and runs.busy() and not runs.busy("other")
runs.RUNS.pop("bz"); history.delete_chat("bz")
assert not runs.busy() and main.status()["active"] == []
async def fake_run(slow):
    async def fake(*a, **kw):
        if slow: await asyncio.sleep(60)
        return "ans", [], {"forced": False}, []
    return fake
async def drain(r): return "".join([c.decode() if isinstance(c, bytes) else c async for c in r.body_iterator])
async def delete_running():  # Delete on a running chat stops it first; nothing the run does comes back
    saved_slots, config.SLOTS = config.SLOTS, Path(tempfile.mkdtemp())
    real, loop.run = loop.run, await fake_run(True)
    try:
        history.add_to_history("dl1", "old", "a", [], {})
        slotf = config.SLOTS / "m__dl1.bin"; slotf.write_text("x")
        r = await main.api_run(task="new", think=False, chat="dl1", project=None)
        await asyncio.sleep(0.05)
        runs.live("dl1").update(v=1, url="http://u", img=b"i", mime="image/jpeg")
        assert await main.api_chat_delete(id="dl1") == {"ok": True}
        assert '"type": "stopped"' in await drain(r)
        assert history.turns("dl1") == [] and not [r for r in main.api_runs() if r["chat"] == "dl1"] and "dl1" not in [c["id"] for c in history.chats()]
        assert not slotf.exists() and "dl1" not in runs.SHOTS and not runs.busy("dl1")
        # a run that finishes on its own, then Delete at once: the saved turn goes, nothing is added back
        loop.run = await fake_run(False)
        history.add_to_history("dl2", "old", "a", [], {})
        r = await main.api_run(task="new", think=False, chat="dl2", project=None)
        while runs.busy("dl2"): await asyncio.sleep(0)
        await main.api_chat_delete(id="dl2")
        await asyncio.sleep(0.05)
        assert '"type": "done"' in await drain(r) and history.turns("dl2") == [] and not [r for r in main.api_runs() if r["chat"] == "dl2"] and not runs.busy()
        # a cancel before work() starts: stop() still returns, with the stopped row written
        r = await main.api_run(task="early", think=False, chat="dl3", project=None)
        await asyncio.wait_for(runs.stop("dl3"), 2)
        assert '"type": "stopped"' in await drain(r) and [x["outcome"] for x in main.api_runs() if x["chat"] == "dl3"] == ["stopped"] and not runs.busy()
        history.delete_chat("dl3")
    finally: loop.run, config.SLOTS = real, saved_slots
asyncio.run(delete_running())
async def run_edges():
    async def sleeper(r): await asyncio.sleep(60)
    # delete race: a new run for the chat starts in the tick between the old run's end and the deleter waking; delete must stop that one too
    history.add_to_history("dl4", "old", "a", [], {})
    stopped = lambda: history.run_failed("dl4", "t", "stopped", "", 0)
    runs.start("dl4", "t", sleeper, stopped)
    runs.RUNS["dl4"].t.add_done_callback(lambda t: runs.start("dl4", "t", sleeper, stopped))  # runs right after end(), before the deleter resumes
    await asyncio.sleep(0)
    await main.api_chat_delete(id="dl4")
    assert not runs.busy("dl4") and history.turns("dl4") == [] and not [x for x in main.api_runs() if x["chat"] == "dl4"]
    # work() dies before finish(): the stream hears the error, the chat is free, ended is set
    async def dies(r): raise UnicodeEncodeError("charmap", "x", 0, 1, "boom")
    s = runs.start("dl5", "t", dies, lambda: None)
    r = runs.RUNS["dl5"]
    async def collect(): return "".join([c async for c in s])
    out = await asyncio.wait_for(collect(), 2)  # without the fix the stream never ends
    await asyncio.wait_for(r.ended.wait(), 2)
    assert '"type": "error"' in out and "UnicodeEncodeError" in out and not runs.busy("dl5")
asyncio.run(run_edges())
# each chat has its own browser shot; status() reports the chats that browsed, /api/shot takes the chat
runs.live("sa").update(v=2, url="http://a", img=b"A", mime="image/jpeg"); runs.live("sb").update(v=1, url="http://b", img=b"B", mime="image/png"); runs.live("sc")
assert main.status()["shots"] == {"sa": {"v": 2, "url": "http://a"}, "sb": {"v": 1, "url": "http://b"}} and "shot" not in main.status()
assert (main.api_shot(chat="sa").body, main.api_shot(chat="sb").media_type) == (b"A", "image/png")
refused(lambda: main.api_shot(chat="sc"), "no screenshot")
refused(lambda: main.api_shot(chat="nope"), "no screenshot")
main.forget("sa"); assert "sa" not in main.status()["shots"]
for n in ("41", "77", "78"): (config.chat_dir(n) / "sub").mkdir(parents=True); (config.chat_dir(n) / "sub/f.txt").write_text("x")
main.forget("41"); assert not config.chat_dir("41").exists()  # deleting a chat removes its folder
history.add_to_history("77", "q", "a", [], {}); main.sweep_chat_dirs()
assert (config.chat_dir("77") / "sub/f.txt").exists() and not config.chat_dir("78").exists()  # the sweep keeps the folder of a chat that exists, removes the orphan
history.delete_chat("77"); main.sweep_chat_dirs(); assert not config.chat_dir("77").exists()
history.add_to_history("79", "q", "a", [], {}); history.db().execute("UPDATE turns SET compacted = 1 WHERE chat = '79'")  # every turn compacted: alive, but chats() does not list it
config.chat_dir("79").mkdir(parents=True); assert history._exists("79") and "79" not in [c["id"] for c in history.chats()]
main.sweep_chat_dirs(); assert config.chat_dir("79").exists()
history.delete_chat("79"); main.sweep_chat_dirs(); assert not config.chat_dir("79").exists()
runs.SHOTS.clear()
FakeOpenAI.replies[:] = [(400, {"error": {"message": "bad request"}})]
assert '"error": "bad request"' in asyncio.run(run_events())  # a dict body as before
class Resp: text = "<html>gateway down</html>"
assert llm.verbatim(NS(body=None, response=Resp)) == "<html>gateway down</html>" and llm.verbatim(NS(body=[], response=Resp)) == Resp.text and llm.verbatim(NS(body=[{"x": 1}], response=Resp)) == Resp.text  # no message: the raw text
seen.append(out)
config.ENV["LAN_URL"] = "http://127.0.0.1:1/v1"
refuses(lambda: main.api_test(what="model"), "can't reach http://127.0.0.1:1/v1")
config.ENV["LAN_URL"] = f"http://127.0.0.1:{srv.server_port}/v1"
config.save_settings({"mode": "remote", "model": "gemini-3.8-flash", "models": [{"id": "gemini-3.8-flash", "provider": "gemini"}]})
config.ENV["GEMINI_API_KEY"] = "g-secret"
real_gemini, llm.PROVIDERS["gemini"]["url"] = llm.PROVIDERS["gemini"]["url"], config.ENV["LAN_URL"]  # the fake server stands in for Google
lu, llm.urlopen = llm.urlopen, gwin  # the window request goes to the fake too
llm.WINDOWS.clear(); wreqs.clear(); wanswer[0] = {"inputTokenLimit": 1048576}
assert main.api_models()["models"][0]["context"] is None and not wreqs  # before any Test: unknown, and the list made no network call
FakeOpenAI.reqs[:], FakeOpenAI.replies[:] = [], [reply("hi")]
r = main.api_test(what="model")["text"]
assert r.startswith("gemini-3.8-flash · 1,048,576 context · ") and FakeOpenAI.reqs[0]["auth"] == "Bearer g-secret"
assert len(wreqs) == 1 and main.api_models()["models"][0]["context"] == 1048576 and len(wreqs) == 1  # Test filled the cache; the list reads it
seen.append(r + json.dumps(main.status()) + json.dumps([q.full_url for q in wreqs]))
FakeOpenAI.replies[:] = [(429, {"error": {"message": "free tier exhausted"}})]
refuses(lambda: main.api_test(what="model"), "free tier exhausted")
llm.WINDOWS.clear(); wanswer[0] = urllib.error.HTTPError("u", 403, "x", {}, io.BytesIO(b"permission denied"))
refuses(lambda: main.api_test(what="model"), "permission denied")
try: main.api_test(what="model")
except AssertionError as e: seen.append(str(e))
NOPE = "Model is not found: models/gemini-nope for api version v1beta"  # a bad model id: Gemini's 404 shows its message only, in Test, status and a run's error event
nf = {"error": {"code": 404, "message": NOPE, "status": "NOT_FOUND"}}
config.save_settings({"model": "gemini-nope", "models": [{"id": "gemini-nope", "provider": "gemini"}]})
llm.WINDOWS.clear()
wanswer[0] = urllib.error.HTTPError("u", 404, "x", {}, io.BytesIO(json.dumps(nf, indent=2).encode()))
try: main.api_test(what="model")
except AssertionError as e: assert str(e) == NOPE, str(e)
else: raise SystemExit("no error")
wanswer[0] = urllib.error.HTTPError("u", 404, "x", {}, io.BytesIO(json.dumps(nf).encode()))
out = asyncio.run(run_events())
assert json.dumps(NOPE)[1:-1] in out and "AssertionError" not in out and "HTTP 404" not in out and "g-secret" not in out and not llm.WINDOWS, out
wanswer[0] = urllib.error.HTTPError("u", 400, "x", {}, io.BytesIO(b"<html>bad gateway</html>"))
try: llm.window("gemini", "gemini-nope")
except llm.ProviderError as e: assert str(e) == "<html>bad gateway</html>"
else: raise SystemExit("no error")
config.save_settings({"model": "gemini-3.8-flash", "models": [{"id": "gemini-3.8-flash", "provider": "gemini"}]})
llm.urlopen = lu
llm.PROVIDERS["gemini"]["url"] = real_gemini
config.ENV.pop("GEMINI_API_KEY")
refuses(lambda: main.api_test(what="model"), "GEMINI_API_KEY is not set")
# 2.5 model lists per mode
config.save_settings({"mode": "local"})
assert main.api_models() == {"mode": "local", "model": None, "models": [{"id": str(s)} for s in services.MODEL_SCRIPTS()]}  # the launch scripts: no context or key to report
config.save_settings({"mode": "lan"})
llm.urlopen = real_urlopen  # the fake server is real HTTP
FakeOpenAI.gets[:] = []
assert main.api_models() == {"mode": "lan", "model": "fake", "models": [{"id": "fake", "context": 20000}, {"id": "other", "context": None}]} and FakeOpenAI.gets == [("/v1/models", "Bearer " + KEY)]  # the server's ids; a context still to be set is null
FakeOpenAI.get_status = 401
refuses(main.api_models, "HTTP 401")
FakeOpenAI.get_status = 200
config.ENV["LAN_URL"] = "http://127.0.0.1:1/v1"
refuses(main.api_models, "can't reach http://127.0.0.1:1/v1")
config.ENV["LAN_URL"] = f"http://127.0.0.1:{srv.server_port}/v1"
config.save_settings({"mode": "remote", "model": "gemini-3.8-flash", "models": [{"id": "gemini-3.8-flash", "provider": "gemini"}, {"id": "gpt-x", "provider": "openai"}]})
llm.WINDOWS[("gemini", "gemini-3.8-flash")] = 1048576  # as a Test would have left it
lu, llm.urlopen, n = llm.urlopen, gwin, len(wreqs)
m = main.api_models()
assert len(wreqs) == n  # no network call
llm.urlopen = lu
assert m == {"mode": "remote", "model": "gemini-3.8-flash", "models": [{"id": "gemini-3.8-flash", "provider": "gemini", "context": 1048576, "key_missing": True}, {"id": "gpt-x", "provider": "openai", "context": None, "key_missing": True}]}
config.ENV["GEMINI_API_KEY"] = "g-secret"
assert [x["key_missing"] for x in main.api_models()["models"]] == [False, True]
# 3.2 status says the selected model and its provider outside Local; settings return the LAN URL and no key value
st = main.status()
assert (st["mode"], st["model"], st["provider"]) == ("remote", "gemini-3.8-flash", "gemini")
config.save_settings({"model": "gpt-x"}); assert (main.status()["model"], main.status()["provider"]) == ("gpt-x", "openai")
config.save_settings({"mode": "lan"}); assert (main.status()["model"], main.status()["provider"]) == ("fake", "lan")
config.save_settings({"mode": "local"}); assert (main.status()["model"], main.status()["provider"]) == (None, None)
config.ENV["LAN_API_KEY"] = "lan-secret"
s = main.api_settings()
assert s["lan_url"] == config.ENV["LAN_URL"] and not any(v in json.dumps(s) + json.dumps(main.status()) for v in ("g-secret", "lan-secret", KEY))
config.ENV["LAN_API_KEY"] = KEY
config.save_settings({"mode": "remote", "model": "gemini-3.8-flash"})
# status n_ctx: the running model's context in Local (from /props), null with no model running or outside Local
so, mo = services.urlopen, main.urlopen
services.urlopen = lambda req, **kw: io.BytesIO(b"{}") if getattr(req, "full_url", req).endswith("/health") else so(req, **kw)
main.urlopen = fake_llm
config.save_settings({"mode": "local"})
assert main.status()["n_ctx"] == 65536
services.CURRENT = str(sh[1]); assert main.status()["running"] == str(sh[1])  # an -hf launcher never matches script_for: ready keeps the started script
services.CURRENT = str(sh[0]); assert main.status()["running"] is None; services.CURRENT = None  # an -m launcher that isn't the loaded model: stale, not shown
services.urlopen = so
assert main.status()["n_ctx"] is None  # stopped
config.save_settings({"mode": "remote"})
assert main.status()["n_ctx"] is None
services.urlopen, main.urlopen = so, mo
FakeOpenAI.models, FakeOpenAI.gets[:], before = ["models/gemini-3.8-flash", "gemini-x"], [], config.read_json(config.SETTINGS)
llm.PROVIDERS["gemini"]["url"] = config.ENV["LAN_URL"]
f = main.api_models_fetch(provider="gemini")
assert f == {"provider": "gemini", "ids": ["gemini-3.8-flash", "gemini-x"]} and FakeOpenAI.gets == [("/v1/models", "Bearer g-secret")] and config.read_json(config.SETTINGS) == before  # bare ids; settings untouched
llm.PROVIDERS["gemini"]["url"] = real_gemini
refuses(lambda: main.api_models_fetch(provider="lan"), "provider must be one of")
refuses(lambda: main.api_models_fetch(provider="anthropic"), "provider must be one of")
refuses(lambda: main.api_models_fetch(provider="openai"), "OPENAI_API_KEY is not set")
seen.append(json.dumps([m, f, main.api_models()]))
assert not any(KEY in x or "g-secret" in x for x in seen), "a key leaked"
srv.shutdown()
# GET /api/budget: the next run's budget with no provider call (LAN here: llm.urlopen and the client are stubbed to raise)
dispatch.MCP_TOOLS.clear()  # no run has filled it: one (faked) stdio session does
config.save_settings({"mode": "lan", "model": "fake", "models": [{"id": "fake", "context": 20000}], "answer_tokens": 256})
b0 = asyncio.run(main.api_budget(chat="nb", project=None, think=False))
assert dispatch.MCP_TOOLS and set(b0) == {"n", "limit", "n_ctx", "exact", "parts"} and b0["n_ctx"] == 20000 and b0["limit"] == 20000 - 256 and b0["exact"] is False  # the budget event's shape; LAN reads the configured context
assert b0["parts"]["Task"] == b0["parts"]["Tool results"] == b0["parts"]["Agent"] == 0 and sum(b0["parts"].values()) == b0["n"]
history.add_to_history("nb", "a question " * 50, "an answer " * 50, [], {})
b1 = asyncio.run(main.api_budget(chat="nb", project=None, think=False))
assert b1["n"] > b0["n"] and b1["parts"]["Earlier turns"] > 0  # a saved turn is replayed
def no_window(*a): raise AssertionError("llm.window called")
real_window, llm.window = llm.window, no_window
config.save_settings({"mode": "remote", "model": "gemini-x", "models": [{"id": "gemini-x", "provider": "gemini"}]})
llm.WINDOWS.clear()
b2 = asyncio.run(main.api_budget(chat="nb", project=None, think=False))
assert b2["limit"] is None and b2["n_ctx"] is None and b2["n"] > 0 and b2["exact"] is False  # Remote with no cached window: unknown, nothing asked
llm.WINDOWS["gemini", "gemini-x"] = 1000
assert asyncio.run(main.api_budget(chat="nb", project=None, think=False))["n_ctx"] == 1000  # a cached one is used
tok = config.WORKDIR.set(None)  # a route runs outside run(): no workspace
assert asyncio.run(main.api_budget(chat="", project="", think=False))["n_ctx"] == 1000  # the UI sends "" for no project
config.WORKDIR.reset(tok)
llm.window = real_window
loop.TOOLS["web_search"] = ws_real
dispatch.stdio_client, dispatch.ClientSession = saved_run
llm.urlopen = fake_llm
config.ENV.clear(); config.ENV.update(env_saved); config.SETTINGS = settings_saved
# the start guard (fakes: no process starts or dies)
config.save_settings({"mode": "local"})
spawned, killed, pids = [], [], {101, 202, 303}
sv_saved = {k: getattr(services, k) for k in ("MODEL_SCRIPTS", "llama_pids", "EMBEDDER")} | {"Popen": services.subprocess.Popen, "run": services.subprocess.run, "LOG": config.LOG}
services.MODEL_SCRIPTS = lambda: ["fake.sh"]
services.llama_pids = lambda: set(pids)
services.subprocess.Popen = lambda *a, **kw: spawned.append(a)
config.LOG = base / "llama-test.log"
services.EMBEDDER = types.SimpleNamespace(pid=101)  # the embedder is not a chat model
services.STARTING[0] = 0.0
assert services.model_pids() == {202, 303}
pids -= {202, 303}
services.start_model("fake.sh"); assert len(spawned) == 1 and services.STARTING[0]  # embedder only: allowed
for why, fix in [("a start is still pending", lambda: None), ("a chat-model llama-server is up", lambda: (services.STARTING.__setitem__(0, 0.0), pids.add(202)))]:
    fix()
    try: services.start_model("fake.sh"); raise SystemExit("double start allowed: " + why)
    except AssertionError as e: assert "still starting" in str(e) or "already running" in str(e), e
assert len(spawned) == 1
services.STARTING[0] -= services.START_TIMEOUT + 1; pids.discard(202)
services.start_model("fake.sh"); assert len(spawned) == 2  # a start that never answered stops blocking after the timeout
pids.add(202)
services.subprocess.run = lambda cmd, **kw: (killed.append(cmd), types.SimpleNamespace(stdout="", stderr=""))[1]
services.PROC = types.SimpleNamespace(pid=4242, poll=lambda: None)
services.stop_model(); assert services.STARTING[0] == 0.0
assert killed[:3] == [["taskkill", "/F", "/T", *k] for k in (["/PID", "4242"], ["/PID", "202"], ["/IM", "strata.exe"])], killed  # PROC, non-embedder chat model pid, strata.exe; never kills EMBEDDER (101)
assert not any("/IM" in c and "llama-server.exe" in c for c in killed), killed
pids.discard(202)
services.PROC = None
for k, v in sv_saved.items():
    if k == "Popen": services.subprocess.Popen = v
    elif k == "run": services.subprocess.run = v
    elif k == "LOG": config.LOG = v
    else: setattr(services, k, v)
# llm.step on its own: normalized deltas in, a finished step and its live events out
def sdelta(tools=(), **k): return {"finish": None, "reasoning": None, "content": None, "tools": [{"index": 0, "id": "", "name": "", "args": "", "extra": {}} | t for t in tools]} | k
class Deltas:  # what llm.stream yields, as an async generator that records its close
    def __init__(self, ds, press=None): self.ds, self.press, self.closed, self.g = ds, press, False, self.gen()
    async def gen(self):
        try:
            for i, d in enumerate(self.ds):
                if i == self.press: stopped[0] = True
                yield d
        finally: self.closed = True
    def __aiter__(self): return self.g
    async def aclose(self): await self.g.aclose()
stopped = [False]
def run_step(ds, fmt="openai", press=None):
    stopped[0], evs, k = False, [], [0]
    def number(): k[0] += 1; return k[0]
    dl = Deltas(ds, press)
    tm, used = dict.fromkeys(("prompt_n", "prompt_ms", "predicted_n", "predicted_ms"), 0), dict.fromkeys(("prompt_tokens", "completion_tokens", "cached_tokens"), 0)
    st = asyncio.run(llm.step(dl, {"provider": "lan", "format": fmt, "context": 1000, "model": "m"}, 10, tm, used, evs.append, number, lambda: stopped[0]))
    return st, evs, dl
# (a) two parallel calls under one index (Gemini), one split over pieces: two calls, their own ids, names and arguments
st, evs, _ = run_step([sdelta([dict(id="g1", name="web_search", args='{"query": ')]), sdelta([dict(args='"a"}')]), sdelta([dict(id="g2", name="web_search", args='{"query": "b"}')]), sdelta(finish="tool_calls")])
assert [(c["id"], c["function"]["name"], c["function"]["arguments"]) for c in st.msg["tool_calls"]] == [("g1", "web_search", '{"query": "a"}'), ("g2", "web_search", '{"query": "b"}')] and st.finish == "tool_calls" and not st.cut
assert [e["step"] for e in evs if e["type"] == "tool"] == [1]  # g2 is not listed until run() calls st.show
st.show(list(st.parts)); assert [e["step"] for e in evs if e["type"] == "tool"] == [1, 2] and list(st.shown) == [0, 1]
# (b) a write_file streamed in pieces: draft events with its step, one tool event
st, evs, _ = run_step([sdelta([dict(id="w", name="write_file", args='{"path": "x.html", "content": "<ht')]), sdelta([dict(args='ml>"}')]), sdelta(finish="tool_calls")])
st.show(list(st.parts))
assert [(e["step"], e["text"]) for e in evs if e["type"] == "tool"] == [(1, "write_file x.html")] and [e for e in evs if e["type"] == "draft"] == [{"type": "draft", "step": 1, "text": "<ht"}]
# (c) stop() going true mid-stream: cut, the stream closed, the calls already listed kept, no message
st, evs, dl = run_step([sdelta([dict(id="a", name="web_search", args="{}")]), sdelta([dict(index=1, id="b", name="web_search", args="{}")]), sdelta([dict(index=1)])], press=2)
assert st.cut and st.msg is None and dl.closed and [e["step"] for e in evs if e["type"] == "tool"] == [1] and list(st.shown) == [0]
# (d) reasoning_content rides on the message only in Local
for fmt, kept in [("llama", True), ("openai", False)]:
    st, evs, _ = run_step([sdelta(reasoning="hm"), sdelta(content="hi", finish="stop")], fmt)
    assert st.msg == {"role": "assistant", "content": "hi"} | ({"reasoning_content": "hm"} if kept else {}) and st.items == [{"type": "reasoning", "text": "hm"}, {"type": "content", "text": "hi"}]
# (e) Strata's last chunk carries timings and usage: tok/s from the engine's timings only (usage's wall time holds the queue)
tg = {"cache_n": 0, "prompt_n": 5, "prompt_ms": 50, "predicted_n": 30, "predicted_ms": 1000}
tm, used = dict.fromkeys(list(tg)[1:], 0), dict.fromkeys(("prompt_tokens", "completion_tokens", "cached_tokens"), 0)
asyncio.run(llm.step(Deltas([sdelta(content="hi", finish="stop", timings=tg, usage={"prompt": 5, "completion": 30, "cached": 0})]), {"provider": "local", "format": "llama", "context": 1000, "model": "m"}, 10, tm, used, lambda e: None, lambda: 1, lambda: False))
assert tm == {k: tg[k] for k in tm}, tm
# projects.json: seeded once, add_project's refusals and re-add, project_of / local_path / URLs for a project outside C:/Projects
config.projects, config.in_project = real_projects, real_in_project  # back to the real list, in a temp file
config.save_json(config.PROJECTS, []); assert config.projects() == []  # an existing file is never reseeded
ext = Path(tempfile.mkdtemp()).resolve()  # a project far from C:/Projects
(ext / "app/sub").mkdir(parents=True); (ext / "app/f.txt").write_text("hi"); (ext / "app/.env").write_text("k")
def refused_add(path):
    try: config.add_project(path)
    except AssertionError: return
    raise SystemExit(f"add_project accepted {path}")
for bad in [Path.home().anchor, Path.home(), config.TMP, config.TMP / "3", config.TMP.parent, ext / "missing", "//server/share/x", ext / "app/f.txt"]: refused_add(bad)
app_ = config.add_project(ext / "app"); assert app_ == (ext / "app").as_posix() and config.add_project(ext / "app") == app_ and config.projects() == [app_]  # idempotent
for bad in [ext, ext / "app/sub"]: refused_add(bad)  # containing / inside a project
other = (ext / "other"); other.mkdir(); assert config.add_project(other) == other.as_posix() and config.projects() == [app_, other.as_posix()]
assert config.project_of(ext / "app/sub/x.py") == app_ and config.project_of(ext / "app") == app_ and config.local_path(ext / "app/f.txt") == ext / "app/f.txt"
for bad in [lambda: config.project_of(ext / "nope"), lambda: config.local_path(ext / "nope/f.txt")]:  # a grant for a folder in no project saves: a removed project keeps its grants (below)
    try: bad(); raise SystemExit("outside the projects not refused")
    except AssertionError: pass
config.save_perms({app_: {"allow": []}})
u = "/local/" + app_[0] + app_[2:] + "/f.txt"  # /local/<drive letter without the colon>/...; Files and the tree spell it the same, an open tab is matched by it
assert Path(main.local_file(u.removeprefix("/local/")).path) == ext / "app/f.txt"
assert [x["url"] for x in main.api_files(app_)] == [u] and [e.get("url") for e in main.api_tree(app_)] == [None, u]  # the .env is not listed
for bad in [lambda: main.local_file(str(ext / "app/.env").replace(":", "", 1)), lambda: main.local_file(base.as_posix()[0] + base.as_posix()[2:] + "/sub/r.md"), lambda: main.local_file("x")]:
    try: bad(); raise SystemExit("an unservable file was served")
    except AssertionError: pass
assert main.servable(ext / "app/f.txt") and not main.servable(ext / "app/.env") and not main.servable(base / "sub/r.md")
assert [p_["path"] for p_ in main.status()["projects"]] == [app_, other.as_posix()] and main.status()["roots"] == {"out": config.TMP.as_posix()}
opened.clear(); main.os.startfile, main.subprocess.Popen = (lambda p: opened.append(("open", p.name))), (lambda c: opened.append(("show", c)))
main.api_open(url=u); main.api_open(url="/local/" + app_[0] + app_[2:] + "/sub"); assert opened == [("open", "f.txt"), ("open", "sub")]
for bad in ["/local/" + ext.as_posix()[0] + ext.as_posix()[2:], "/local/" + app_[0] + app_[2:] + "/.env"]:
    try: main.api_open(url=bad); raise SystemExit("opened outside a project")
    except AssertionError: pass
dispatch_ok = dispatch.file_outside((ext / "app/f.txt").as_uri()) is None and dispatch.file_outside((ext / "app/.env").as_uri()).startswith("ERROR") and dispatch.file_outside((base / "sub/r.md").as_uri()).startswith("ERROR")
assert dispatch_ok
tools.write.writable_file(ext / "app/f.txt"); tools.write.writable_file(ext / "app/.rienda/out/o.txt")  # the .rienda rule holds for a project anywhere
for bad in [ext / "app/.rienda/checkpoints/x", ext / "app/.rienda", ext / "app/n.py::$DATA", config.HOME / "backend/x.py", config.PROJECTS]:
    try: tools.write.writable_file(bad); raise SystemExit(f"writable: {bad}")
    except AssertionError: pass
config.remove_project(other.as_posix()); assert config.projects() == [app_] and other.is_dir() and app_ in config.load_perms()
config.save_perms(config.load_perms() | {other.as_posix(): {"allow": []}}); assert other.as_posix() in config.load_perms()  # a removed folder's grant still saves (Revoke saves the whole map)
try: config.remove_project(other.as_posix()); raise SystemExit("removed twice")
except AssertionError: pass
# the embedder: started on first use and restarted if gone (a refused connection: one start, then asked again); a server that answered with an error is not restarted
eu, eo, ups, answers = services.embed_up, services.urlopen, [], []
services.embed_up = lambda: ups.append(1)  # never a real start here
def emb_open(req, **kw):
    a = answers.pop(0)
    if isinstance(a, Exception): raise a
    return a
services.urlopen = emb_open
answers[:] = [URLError(ConnectionRefusedError(10061, "refused")), io.BytesIO(b'{"data": [{"embedding": [0.5]}]}')]
assert services.embed(["t"], "search_query") == [[0.5]] and ups == [1] and not answers
for err in (urllib.error.HTTPError(config.EMBED_URL, 500, "x", {}, io.BytesIO(b"boom")), TimeoutError("timed out")):  # an answering server's error; a busy one (timeout)
    answers[:] = [err]
    try: services.embed(["t"], "search_query"); raise SystemExit(f"embedder error not raised: {err!r}")
    except OSError: pass
    assert ups == [1], err
services.embed_up, services.urlopen = eu, eo
# Granite 107M config + Smart Router + Handoff tests
assert config.EMBED_DIM == 384 and "granite-embedding-107m-multilingual-Q8_0.gguf" in " ".join(config.EMBED_CMD)
assert services.PREFIX == {"search_query": "", "search_document": "", "classification": ""}
assert history.SCHEMA_VERSION == 3 and history.MAX_DISTANCE == 0.38
import router as rt_mod
rw_saved, rf_saved = config.ROUTER_WEIGHTS, config.ROUTER_FEEDBACK
config.ROUTER_WEIGHTS, config.ROUTER_FEEDBACK = base / "router_weights.npz", base / "router_feedback.jsonl"
ms_saved, rs_saved, emb_saved = services.MODEL_SCRIPTS, services.running_script, services.embed
try:
    s_fable = str(base / "qwen4-35b-a3b-fable5" / "start.sh")
    s_fee = str(base / "qwen4-35b-a3b-frontend-expert" / "start.sh")
    services.MODEL_SCRIPTS = lambda: [Path(s_fable), Path(s_fee)]
    preset = rt_mod.local_preset()
    assert preset and preset["default"] == s_fable and len(preset["routes"]) == 2
    # strict mode validation: remote model rejected in local mode
    try:
        config.save_settings({"mode": "local", "router": preset | {"default": "gemini-3.8-flash"}})
        raise SystemExit("cross-mode router default accepted")
    except AssertionError as e:
        assert "not available in local mode" in str(e), e
    config.save_settings({"mode": "local", "router": preset})
    # deterministic orthogonal mock embeddings (UI vs Bug/Backend)
    def fake_embed(texts, kind):
        out = []
        for t in texts:
            v = [0.0] * config.EMBED_DIM
            tl = t.lower()
            is_bug = any(w in tl for w in ("bug", "fix", "debug", "arregl", "test", "commit", "outdated", "middleware", "falla", "error 500", "sql", "login"))
            if not is_bug and any(w in tl for w in ("ui", "react", "css", "landing", "dashboard", "html", "interfaz", "diseño", "pantalla")):
                v[0] = 1.0
            else:
                v[1] = 1.0
            out.append(v)
        return out
    services.embed = fake_embed
    services.running_script = lambda: None  # stopped: new chat auto-switches to specialist
    d_new = rt_mod.decide("Build a modern React dashboard UI with dark mode", "999", config.cfg())
    assert d_new["action"] == "auto_switch" and d_new["target"] == s_fee and d_new["route"] == "frontend_ui", d_new
    services.running_script = lambda: s_fee  # already on FEE: stays
    d_same = rt_mod.decide("Build a modern React dashboard UI with dark mode", "999", config.cfg())
    assert d_same["action"] == "stay" and d_same["reason"] == "already_active", d_same
    # mid-chat hysteresis & domain-shift handoff suggestion
    history._insert("999", "Build landing page", "Built landing page.", [], {}, None)
    d_short = rt_mod.decide("dale probalo", "999", config.cfg())
    assert d_short["action"] == "stay" and d_short["reason"] == "short_followup", d_short
    d_shift = rt_mod.decide("Fix the 500 error bug in backend SQL query and pytest", "999", config.cfg())
    assert d_shift["action"] == "suggest_handoff" and d_shift["target"] == s_fable and d_shift["current_route"] == "frontend_ui", d_shift
    # feedback + neural linear head training
    n_fb = rt_mod.record_feedback("Fix auth bug in login API", "general_code", "general_code", True, mode="local")
    assert n_fb == 1
    tr = rt_mod.train(config.cfg())
    assert tr["samples"] >= 15 and tr["feedback_used"] == 1 and tr["loo_accuracy"] >= 0.9, tr
    cls_trained = rt_mod.classify("Fix auth bug in login API", config.cfg())
    assert cls_trained["trained"] and cls_trained["route"] == "general_code", cls_trained
    # handoff_chat creates a new chat carrying summary and project
    hc = history.handoff_chat("999", "[Handoff from chat #999]\nSummary of UI work.", "Landing · fable5", project=app_)
    hp = history.turns(hc)
    assert len(hp) == 1 and hp[0]["answer"].startswith("[Handoff from chat #999]") and history.chat_project(hc) == app_
finally:
    config.ROUTER_WEIGHTS, config.ROUTER_FEEDBACK = rw_saved, rf_saved
    services.MODEL_SCRIPTS, services.running_script, services.embed = ms_saved, rs_saved, emb_saved
    config.save_settings({"mode": "local", "router": config.defaults("local")["router"]})
print("ok")
