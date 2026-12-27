"""What stops or refuses a run: the counters and the rules over them. run() asks and informs; the referee never emits or appends."""

import json, re
from dispatch import Outcome
from tools import TOOLS

BROWSER_ACTIONS = frozenset(("browser_click", "browser_type", "browser_navigate"))  # change the page: after one that worked, looking again is no repeat
BROWSER_LOOKS = frozenset(("browser_snapshot", "browser_console_messages", "browser_evaluate"))
READ_URL_TOOLS = frozenset(("fetch_page", "browser_navigate"))
RUNS = frozenset(("browser_navigate", "browser_click", "browser_type", "browser_evaluate"))  # the page runs the code
EXEC = re.compile(r"\b(python3?|py|pytest|node|deno|bun|npm|npx|pnpm|yarn|uv|go|cargo|dotnet|java|php|ruby|curl|Invoke-WebRequest|Invoke-RestMethod|iwr|irm)\b|\.(ps1|sh|py|js|mjs|ts)\b", re.I)
LINT = re.compile(r"\b(tsc|eslint|ruff|flake8|pylint|mypy|pyright|prettier|black|isort|stylelint|biome|py_compile|compileall)\b|\b(node|deno) --check\b|--noEmit\b", re.I)
DOCS = (".md", ".txt", ".rst")  # an edit to these needs no run
STALE, STUCK = 8, 12  # score of calls that brought nothing new (an output already seen from the same place or an error adds one, a new output takes one off): from here the model is told it is going in circles, and from here it loses its tools
WAIT = re.compile(r"(?<![-\w])(Start-Sleep|sleep|timeout\s+/t)\b", re.I)  # a command that waits
CALL = re.compile(r"<tool_call>|<function=")
BOUNCES = 2  # answers sent back per run for not running the code or for a failing check


def executes(cmd):  # does this command run code? A part that only lints or type-checks does not
    return any(EXEC.search(p) and not LINT.search(p) for p in re.split(r"&&|\|\||[;|\n]", cmd))


URL = re.compile(r"https?://(?!localhost|127\.0\.0\.1)[^\s<>\"'`\]*]+")  # a link in an answer; not the local dev server, which is no source


def norm(u):  # a URL as the source ledger compares it: no #fragment, no trailing punctuation or slash
    return u.split("#")[0].rstrip(".,;:)/")


def read_urls(msgs):  # URLs of fetch_page and browser_navigate calls that succeeded: what was really read in this chat (search results don't count)
    candidates = [
        (c["id"], c["function"]["arguments"])
        for m in msgs
        for c in m.get("tool_calls", ())
        if c["function"]["name"] in READ_URL_TOOLS
    ]
    if not candidates:
        return set()
    want = {cid for cid, _ in candidates}
    ok = {
        m["tool_call_id"]
        for m in msgs
        if m["role"] == "tool"
        and m["tool_call_id"] in want
        and not m["content"].startswith(("ERROR", "skipped"))
        and "### Error" not in m["content"]
    }
    return {norm(json.loads(args)["url"]) for cid, args in candidates if cid in ok}


class Referee:
    def __init__(self, lim, max_calls, msgs, green=False):  # max_calls None = no cap; msgs: what the run starts from, for the source ledger; green: the project's check passed before this run
        self.lim, self.max_calls, self.green = lim, max_calls, green
        self.calls = self.fails = self.searches = self.searched = 0  # searches: web_search calls since the last read; searched: web_searches that ran this run
        self.seen = {}  # (name, raw arguments) -> times made, however calls interleave
        self.forced = self.capped = self.asked = False
        self.why = None  # what forced the answer, saved in stats
        self.read = read_urls(msgs)  # a set: compaction drops old messages
        self.rejected = None  # the answer sent back once for citing URLs not in the ledger
        self.unrun = None  # why the code is not known to work: the last edited code file, or the last executing command that failed
        self.red = None  # (the project's check command, its output) while it fails on a project where it had passed
        self.fakes = 0  # answers dropped for being a tool call as text
        self.bounces = 0  # answers sent back for either
        self.last = ""  # the newest call, for the redirects
        self.failed = ""  # the newest failure behind the score, for the redirect
        self.warned = False  # the redirect was sent; again only after the score went back to 0
        self.outs = set()  # (output, where) seen since the last file change
        self.stale = 0  # the score of calls that brought nothing new since then
        self.told = self.stuck = False  # told it is going in circles (again only after the score went back to 0); it went on, so it must answer. The page is not told of either
        self.again = False  # the newest call was refused as a repeat: a loop, not a failure

    def number(self):  # the next call's step number
        self.calls += 1
        return self.calls

    def force(self, asked):  # before a model call: None, or (why, the user message) when this one must answer without tools
        self.asked = asked
        self.capped = (self.max_calls is not None and self.max_calls <= self.calls) or self.forced or self.stuck or asked
        if not self.capped:
            return None
        stuck = self.stuck and not asked
        self.why = "answer requested" if asked else "going in circles" if stuck else "too many tool calls failed" if self.forced else f"cap of {self.max_calls} tool calls reached"
        lead = "You were asked to answer now" if asked else "You kept going in circles" if stuck else "Too many tool calls failed in a row" if self.forced else "Tool call limit reached"
        return self.why, lead + ": tools are off and a tool call would not run. Write the final answer to the user now: what you did, what you found, and what you could not find or finish, as sentences in plain text." + (" End it with two short lists: 'Verified:' (only what a tool result in this run showed working) and 'Not verified:' (everything else you did or claim)." if self.lim["verified_ending"] and not stuck else "")

    def fake(self, content):  # an answer without tools that is a tool call written as text: drop it and ask again, twice at most
        if not (self.capped and CALL.search(content)) or self.fakes >= 2:
            return False
        self.fakes += 1
        return True

    def refuse(self, name, raw, bad, answer_now):  # before a call runs: the refusal Outcome, or None to dispatch. bad: the ERROR text of unusable arguments, or None
        key = name, raw  # the original string, so repeated broken calls still count as repeats
        n = self.seen[key] = self.seen.get(key, 0) + 1
        self.again = False
        if answer_now:  # pressed during this step's calls: the rest don't run, but each still needs its tool message
            return Outcome("skipped: answer requested")
        if bad:
            return Outcome(bad, False)
        if name == "web_search" and (sb := self.lim["search_budget"]) and self.searched >= sb:  # engines rate-limit a run that keeps searching
            return Outcome(f"ERROR: search budget used up ({sb}): answer from what you have read", False)
        if name == "web_search" and (su := self.lim["search_unread"]) and self.searches >= su:
            return Outcome(f"ERROR: you searched {su} times without reading a page. Open 2-3 of the results you already have with fetch_page before searching again.", False)
        self.again = n >= 3 and not getattr(TOOLS.get(name), "poll", False)  # polling a server is fine
        if self.again:
            return Outcome(f"ERROR: you already made this exact call {n} times with no file changed in between. Do something different (for a failed edit: read the file fresh and copy an exact UNIQUE snippet), or write your final answer now.", False)

    def scored(self, name, o):  # after a call's Outcome. A write is scored later, by checked()
        self.searches = 0 if o.read else self.searches + (name == "web_search")
        self.searched += name == "web_search" and o.ok
        if o.wrote:
            self.moved()
            self.seen.clear()  # files changed: re-reading, re-running or re-opening the same thing is a fresh check, not a loop
        else:
            self.fails = self.fails + (not self.again) if not o.ok else max(self.fails - 1, 0)
            self.forced |= 0 < self.lim["fail_limit"] <= self.fails
        if name in BROWSER_ACTIONS and o.ok:
            self.seen = {k: v for k, v in self.seen.items() if k[0] not in BROWSER_LOOKS}

    def checked(self, result, writes):  # after a step's check: its output (falsy if none ran) and the step's write count
        # writes are scored only now: a step whose check fails made no progress however many edits it had (+1 once), and undoing their -1s afterwards would break on the floor at 0
        # a failing check scores only once the project was green (before the run or since): a project that was already red would otherwise force the answer after fail_limit edit steps, however well they went
        if result and not result.endswith(": exit 0"):
            self.fails += self.green
        else:
            self.green |= bool(result)
            self.fails = max(self.fails - writes, 0)
        self.forced |= 0 < self.lim["fail_limit"] <= self.fails

    def ran(self, name, args, o):  # after a call: did it run the code (clears unrun) or fail running it (sets it)?
        args = args if isinstance(args, dict) else {}
        cmd = str(args.get("command") or "")  # refused arguments get here too: null, a number
        self.last = f"`{name} {json.dumps(args, ensure_ascii=False)[:200]}`"
        if o.text.strip() != "exit code 0" or WAIT.search(cmd):  # a silent command that worked may have done something, unless it waited
            out = o.text, args.get("path"), args.get("glob")  # "no matches" in another file is news
            poll = getattr(TOOLS.get(name), "poll", False)  # may repeat; its news makes up for the waits between two looks
            self.stale = max(self.stale - 1, 0) if o.ok and out not in self.outs else self.stale + (not poll)
            self.outs.add(out)
        if not o.ok:
            self.failed = f"{self.last}: {o.text[:500]}"
        head = o.text.partition("\n")[0]
        if self.red and name == "run_command" and head == "exit code 0" and self.red[0] in cmd:
            self.red = None  # fixed without an edit (an install, a formatter): the model ran the check itself
        if name in RUNS and o.ok:
            self.unrun = None
        elif name == "run_command" and not args.get("background") and executes(cmd):
            if head.startswith("exit code "):
                self.unrun = None if head == "exit code 0" else f"`{cmd[:120]}` ended with {head} and nothing that ran the code worked after it"

    def edited(self, paths, check=None, cmd=None):  # after a step's writes in the project (.rienda excluded) and its check
        if code := [p for p in paths if p.suffix.lower() not in DOCS]:
            self.unrun = f"you edited `{code[-1].name}` after the last run of the code that worked"
        if check and check.endswith(": exit 0") and cmd and executes(cmd):
            self.unrun = None
        if paths:  # a check that was already failing before the run never blocks, nor does one the user denied
            head = (check or "").partition("\n")[0]
            self.red = (cmd, check) if self.green and check and not head.endswith((": exit 0", ": denied")) else None
            if check and not head.endswith(": exit 0"):
                self.failed = check[:500]

    def cleaned(self):  # old outputs left the context: reading them again is no loop
        self.outs.clear()
        self.seen.clear()

    def moved(self):  # a file changed or the user wrote: the run is not stuck
        self.outs, self.stale, self.told, self.stuck = set(), 0, False, False

    def redirect(self):  # after a step: None, or the user message that steers a stuck run; the page is not told
        limit = self.lim["fail_limit"]
        self.warned &= self.fails > 0
        if self.forced or self.stuck or not limit:
            return None
        if self.fails * 2 >= limit and not self.warned:
            self.warned = True
            return f"Your calls keep failing. The latest: {self.failed}\nDeal with that before anything else, or take a different approach."
        self.told &= self.stale > 0
        self.stuck = self.told and self.stale >= STUCK  # many calls in one step: told first
        if self.stale >= STALE and not self.told:
            self.told = True
            return f"Your last calls brought nothing new: you are going in circles. The latest: {self.last}. {f'Still open: {self.unrun}. ' if self.unrun else ''}If you have what you need, or it cannot be found, answer now and say so; otherwise try something different."

    def unverified(self):  # a final answer: None to accept it, or (why, the user message) that sends it back
        if not (self.lim["verified_ending"] and (self.red or self.unrun)) or self.capped or self.bounces >= BOUNCES:
            return None
        self.bounces += 1
        if self.red:
            return "the project's check fails", f"The project's check `{self.red[0]}` passed before your changes and fails now:\n{self.red[1][:1000]}\nIf you made a mistake, fix it. If the failure follows from what the user asked for, keep that change, do not edit the check or its tests to make it pass, and answer again saying that the check fails and why."
        return "the answer comes before a run of the edited code", f"Not done yet: {self.unrun}. Run the code (its test, the script, or the page) and check the result shows it works; then answer. If you cannot run it, say so plainly in your answer."

    def learned(self, msgs):  # after a step: its assistant message and results extend the source ledger
        self.read |= read_urls(msgs)

    def answer(self, content, msg):  # a final answer: (the unread URLs as text, whether to send it back once). msg: the assistant message, kept out of history if sent back
        unread = ", ".join(sorted({norm(u) for u in URL.findall(content)} - self.read)) if "http" in content else ""  # a small model invents plausible URLs
        retry = bool(unread) and not (self.rejected or self.capped)  # a capped one has no tools to read with
        if retry:
            self.rejected = msg
        return unread, retry

    @property
    def late(self):  # the cap or the failure score ended the run, not the user
        return self.capped and not (self.asked or self.stuck)

    def signals(self):  # what ends a run early, for the Run tab; repeat names the tool only (its arguments may be file text), the guard refuses the 3rd
        rep = max(((k[0], v) for k, v in self.seen.items() if not getattr(TOOLS.get(k[0]), "poll", False)), key=lambda x: x[1], default=None)
        return {"type": "signals", "fails": self.fails, "fail_limit": self.lim["fail_limit"], "calls": self.calls, "max_calls": self.max_calls, "repeat": rep and {"name": rep[0], "n": rep[1]}}
