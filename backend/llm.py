"""The model call: the providers table, the active model, one streaming and one plain call over the llama and openai formats, token counts."""

import json, math, re, sys, time
from json.decoder import scanstring as _scanstring
from pathlib import Path
from typing import Callable, NamedTuple
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen
import config as C

_OPENAI_ATTRS = frozenset(("AsyncOpenAI", "APIConnectionError", "APIStatusError"))


def __getattr__(name):  # lazy-load openai (~800ms): not needed at server startup or for Local-only probes
    if name in _OPENAI_ATTRS:
        import openai
        for k in _OPENAI_ATTRS:
            globals().setdefault(k, getattr(openai, k))
        return globals()[name]
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def _openai_exc(e, name):
    cls = globals().get(name)
    if cls is None:
        m = sys.modules.get("openai")
        if m is None:
            return False
        cls = getattr(m, name)
    return isinstance(e, cls)


UNREACHABLE = "can't reach the model server; is it running (and finished loading)?"


def is_connection_error(e):  # the model server is down or still loading (an HTTPError is a URLError, but it got an answer)
    return _openai_exc(e, "APIConnectionError") or (isinstance(e, URLError) and not isinstance(e, HTTPError))

PROVIDERS = {  # the built-in providers -> base URL, request format, key name in ENV. url None: read per use (lan: ENV LAN_URL, local: C.LLM_URL); key None: no key. The user's own: provider()
    "gemini": {"name": "Gemini", "url": "https://generativelanguage.googleapis.com/v1beta/openai/", "format": "openai", "key": "GEMINI_API_KEY"},
    "openai": {"name": "OpenAI", "url": "https://api.openai.com/v1", "format": "openai", "key": "OPENAI_API_KEY"},
    "lan": {"url": None, "format": "openai", "key": "LAN_API_KEY"},  # the key is optional
    "local": {"url": None, "format": "llama", "key": None},
}


WINDOWED = ("gemini",)  # providers window() can ask for a model's context window; on the others the user sets it (Settings › Providers)


def provider(name, c=None):  # a built-in provider, or one added in Settings › Providers: an OpenAI-compatible URL, its key in ENV under C.key_name
    if name in PROVIDERS:
        return PROVIDERS[name]
    p = (c or C.cfg())["providers"].get(name)
    assert p, f"unknown provider {name!r}: add it in Settings › Providers"  # an AssertionError, never a KeyError: health() reads it as "not set up"
    return {"name": p["name"], "url": p["url"], "format": "openai", "key": C.key_name(name)}


class ProviderError(Exception):  # a provider's error answer (400 context length, 429, 5xx...): its own message, nothing added; status = its HTTP status, when it had one
    def __init__(self, msg, status=None):
        super().__init__(msg)
        self.status = status


KINDS = {429: "quota", 503: "overloaded", 529: "overloaded", 401: "key", 403: "key", 404: "model"}  # HTTP status -> what the page tells the user to do (the lines live in web/src/Cause.tsx)


def kind(e):  # "" = nothing to add: the page shows the provider's message alone
    if isinstance(e, ProviderError):
        return KINDS.get(e.status, "")
    return "network" if isinstance(e, TimeoutError) or is_connection_error(e) else ""


def message(body, text):  # the provider's message: a JSON body's error.message, else the response text (the SDK's e.message adds "Error code: N - "). Gemini's body is a list: [{"error": {...}}]
    b = body[0] if isinstance(body, list) and body else body
    b = b.get("error", b) if isinstance(b, dict) else b
    return b["message"] if isinstance(b, dict) and isinstance(b.get("message"), str) and b["message"] else text


def verbatim(e):
    return message(e.body, e.response.text)


def fail(e):
    return ProviderError(verbatim(e), e.status_code)


def reraise(e):  # inside an except block: an API status error becomes a ProviderError, anything else propagates as it was
    if _openai_exc(e, "APIStatusError"):
        raise fail(e) from None
    raise


START_RATIO = 1 / 3.5  # tokens per char before a model's first call has been measured
RATIO = {}  # (provider, model id) -> tokens per char: LAN and OpenAI can share an id with different tokenizers; recalibrated from usage.prompt_tokens after every call


def post(path, body, timeout=60):  # JSON POST to llama-server's root (not /v1), parsed reply: Local only
    req = Request(C.LLM_URL.removesuffix("/v1") + path, json.dumps(body).encode(), {"Content-Type": "application/json"}, method="POST")
    try:
        return json.load(urlopen(req, timeout=timeout))
    except HTTPError as e:  # keep the server's reason; OSError so slot() still treats it as a miss
        raise OSError(f"llama-server {path}: HTTP {e.code}: {e.read().decode(errors='replace')[:500]}") from None


def strata_count(body):  # the prompt tokens Strata would read for this chat body
    try:
        return post("/v1/chat/completions/count_tokens", body)["input_tokens"]
    except OSError as e:
        if ": HTTP 404:" not in str(e):
            raise
    return post("/tokenize", body)["count"]  # released Strata has no such route: its /tokenize takes the same body


def tokens(text, strata=False):  # exact token count, special tokens parsed (Local)
    if strata:  # its prompt counter, given the text as one user message
        return strata_count({"model": "local", "messages": [{"role": "user", "content": text}]})
    return len(post("/tokenize", {"content": text})["tokens"])


def wire(tools, think, capped):  # Local's request fields besides model and messages: what stream() sends and prompt_tokens() counts
    return {"tools": tools, "tool_choice": "none" if capped else "auto"} | extras(think)


def prompt_tokens(msgs, tools, think, strata=False, capped=False):  # exactly what the next model call sends: messages + tool schemas, rendered by the chat template (Local)
    if strata:  # the very body stream() sends, counted by the engine itself: no second rendering of ours
        return strata_count({"model": "local", "messages": msgs} | wire(tools, think, capped))
    return tokens(
        post("/apply-template", {"messages": msgs, "tools": tools, "chat_template_kwargs": {"enable_thinking": think}})["prompt"]
    )


def active(c=None):  # the mode's model, resolved once per run: provider, format, URL, key, model id, context window. A missing setting fails naming it
    c = c or C.cfg()
    if c["mode"] == "local":  # whatever launcher runs, however it was started
        props = json.load(urlopen(C.LLM_URL.removesuffix("/v1") + "/props", timeout=5))
        return {"provider": "local", "format": "llama", "url": C.LLM_URL, "key": "none", "model": Path(props["model_path"]).stem, "context": props["default_generation_settings"]["n_ctx"], "strata": props.get("build_info", "").startswith("Strata")}
    assert c["model"], "no model selected: choose one in Settings › Model"
    m = next((m for m in c["models"] if m["id"] == c["model"]), None)
    assert m, f"model {c['model']!r} is not in the models list: choose another in Settings › Model"
    remote = c["mode"] == "remote"
    if not remote:
        assert isinstance(m.get("context"), int) and m["context"] >= 1, f"no context window for {c['model']!r}: set it in Settings › Model"
    e = endpoint(m["provider"] if remote else "lan", c)
    own = c["model_settings"].get(m["id"], {}).get("context") if remote else None  # set in Settings › Providers, else asked of the provider
    return e | {"model": m["id"], "context": (own or window(m["provider"], m["id"])) if remote else m["context"]}


def slots():  # how many requests the running local model answers at once: its launcher's --parallel
    return json.load(urlopen(C.LLM_URL.removesuffix("/v1") + "/props", timeout=5)).get("total_slots", 1)


WINDOWS = {}  # (provider, model id) -> context window read from the provider, kept for the process


def window(provider, model_id):  # a Remote model's context window, fixed by its provider: asked once, then cached. The key goes in a header, never the URL
    assert provider in WINDOWED, f"no context-window source for {provider} yet: set the model's context window in Settings › Model"
    if (provider, model_id) not in WINDOWS:
        name = PROVIDERS[provider]["key"]
        assert C.ENV.get(name), f"{name} is not set: add it in Settings › Providers"
        req = Request("https://generativelanguage.googleapis.com/v1beta/models/" + quote(model_id, safe=""), headers={"x-goog-api-key": C.ENV[name]})
        try:
            with urlopen(req, timeout=5) as r:
                n = json.load(r).get("inputTokenLimit")
        except HTTPError as x:
            text = x.read().decode(errors="replace")
            try: body = json.loads(text)
            except ValueError: body = None
            raise ProviderError(message(body, text), x.code) from None  # the provider's answer, as a chat call's error is
        except OSError:
            raise AssertionError(f"can't reach {provider} to read the context window of {model_id}") from None
        assert type(n) is int and n >= 1, f"{provider} gave no context window for {model_id}"
        WINDOWS[provider, model_id] = n
    return WINDOWS[provider, model_id]


def known(c, ready):  # active() with no provider call: "context" is None when it isn't known yet. Local asks only its own server, and only when it is ready; LAN reads settings; Remote reads only what window() cached
    m = next((m for m in c["models"] if m["id"] == c["model"]), {})
    if c["mode"] == "local":
        return active(c) if ready else {"provider": "local", "format": "llama", "model": "", "context": None}
    ctx = m.get("context") if c["mode"] == "lan" else c["model_settings"].get(c["model"], {}).get("context") or WINDOWS.get((m.get("provider"), c["model"]))
    return {"provider": "lan" if c["mode"] == "lan" else m.get("provider"), "format": "openai", "model": c["model"], "context": ctx if isinstance(ctx, int) and ctx >= 1 else None}


def endpoint(name, c=None):  # where and how to call a provider: format, URL, key ("none" for a keyless LAN server). A missing key, URL or provider fails naming it
    p = provider(name, c)
    url = C.ENV.get("LAN_URL") if name == "lan" else p["url"]
    assert url, "LAN_URL is not set: add the server's URL in Settings › Providers"
    key = C.ENV.get(p["key"], "")
    assert key or name == "lan", f"{p['key']} is not set: add it in Settings › Providers"
    return {"provider": name, "format": p["format"], "url": url, "key": key or "none"}


def get_models(e):  # the ids a server lists at GET {url}/models (Gemini prefixes them "models/": the chat call takes the bare id)
    try:
        with urlopen(models_request(e["url"], e["key"]), timeout=5) as r:
            return [m["id"].removeprefix("models/") for m in json.load(r)["data"]]
    except HTTPError as x:
        raise AssertionError(f"{e['provider']} /models: HTTP {x.code}: {x.read().decode(errors='replace')[:300]}") from None
    except OSError:
        raise AssertionError(f"can't reach {e['url']}") from None


def client(a):  # one per run (async with): explicit key and URL, never the environment's. Retries off outside Local: a provider error ends the run
    cls = globals().get("AsyncOpenAI") or __getattr__("AsyncOpenAI")
    return cls(base_url=a["url"], api_key=a["key"], **({} if a["format"] == "llama" else {"max_retries": 0}))


def models_request(url, key):  # GET {url}/models, the key as a Bearer token when there is one (the same call lists models and checks a LAN server is up)
    return Request(url.rstrip("/") + "/models", headers={"Authorization": f"Bearer {key}"} if key and key != "none" else {})


def effort(a, c=None):  # the model's reasoning_effort when set in Settings › Model, else nothing: a strict provider schema (NVIDIA's) refuses fields it doesn't know
    e = (c or C.cfg())["model_settings"].get(a["model"], {}).get("reasoning_effort")
    return {"reasoning_effort": e} if e else {}


def extras(think):  # request fields only llama-server knows
    return {
        "timings_per_token": True,  # live timings in every chunk, not only the last
        "return_progress": True,  # a prompt_progress object while it is still reading the prompt
        "chat_template_kwargs": {"enable_thinking": think},
    }


def size(msgs, tools):  # characters of a request: what the estimate counts and the ratio is calibrated on
    return sum(len(json.dumps(m, ensure_ascii=False)) for m in msgs) + len(json.dumps(tools or []))


def estimate(a, chars):
    return math.ceil(chars * RATIO.get((a["provider"], a["model"]), START_RATIO))


def count(a, msgs, tools, think, capped=False):  # tokens of the next request: exact on Local, else estimated
    return prompt_tokens(msgs, tools, think, a["strata"], capped) if a["format"] == "llama" else estimate(a, size(msgs, tools))


def text_tokens(a, text):
    return tokens(text, a["strata"]) if a["format"] == "llama" else estimate(a, len(text))


def model_id(a):  # the name sent: llama-server serves whatever it loaded
    return "local" if a["format"] == "llama" else a["model"]


async def stream(cl, a, msgs, tools, think, max_tokens, capped, c=None, chars=None):
    """One reply as normalized deltas, one dict per chunk holding only the keys present:
    progress {total, processed} (Local, reading the prompt), timings (llama's), usage {prompt, completion, cached},
    finish, reasoning, content, tools [{index, id, name, args, extra}] (extra: the call's non-standard fields, kept as they came)."""
    c = C.cfg() if c is None else c
    llama, local = a["format"] == "llama", a["provider"] == "local"
    kw = {"model": model_id(a), "messages": msgs, "stream": True, "max_tokens": max_tokens}
    if llama:  # a capped turn keeps the tools: they sit in the template's system block, dropping them re-reads the whole context
        w = wire(tools, think, capped)
        kw |= {"tools": w.pop("tools"), "tool_choice": w.pop("tool_choice"), "extra_body": w}
    else:  # tool_choice isn't universal (Ollama): a capped turn is just sent without tools
        kw |= {"stream_options": {"include_usage": True}} | ({} if capped else {"tools": tools}) | effort(a, c)
    if not local:  # Local sends no sampling: the launcher's server picks it (Strata: the model card's, per Think)
        kw |= {k: v for k in ("temperature", "top_p") if (v := c[k + "_think" * think]) is not None}  # sent only when set
    done = False  # done: a chunk carried a finish_reason
    try:
        s = await cl.chat.completions.create(**kw)
        try:
            async for ch in s:
                pp = getattr(ch, "prompt_progress", None)
                if pp is not None:  # a progress-only chunk carries no choices
                    tot = pp.get("total") if isinstance(pp, dict) else None
                    yield {"progress": {"total": tot, "processed": pp.get("processed", 0)}} if tot else {}
                    continue
                d = {"timings": tg} if llama and (tg := getattr(ch, "timings", None)) else {}  # a LAN llama-server sends them too: its usage is what counts there
                if u := getattr(ch, "usage", None):
                    det = getattr(u, "prompt_tokens_details", None)
                    d["usage"] = {"prompt": u.prompt_tokens, "completion": u.completion_tokens, "cached": (getattr(det, "cached_tokens", 0) or 0) if det is not None else 0}
                    if u.prompt_tokens:
                        if chars is None:
                            chars = size(msgs, kw.get("tools"))  # chars: of what is really sent (computed lazily only when usage arrives)
                        if chars:
                            RATIO[a["provider"], a["model"]] = u.prompt_tokens / chars
                choices = ch.choices
                if choices:
                    c0 = choices[0]
                    x = c0.delta
                    fr = c0.finish_reason
                    d["finish"] = fr
                    d["reasoning"] = getattr(x, "reasoning_content", None) or getattr(x, "reasoning", None)  # whichever the provider sends
                    xc = x.content
                    d["content"] = xc.removeprefix("</thought>") if xc and xc[0] == "<" else xc  # Gemini's first answer chunk opens with the closing tag
                    me = getattr(x, "model_extra", None)
                    if me is not None and (ec := me.get("extra_content")) and (g := ec.get("google")) and g.get("thought"):  # Gemini sends its thinking as content, flagged only by this extra field
                        d["reasoning"], d["content"] = (xc or "").removeprefix("<thought>"), None
                    if fr is not None:
                        done = True
                    tcs = x.tool_calls
                    d["tools"] = (
                        [{"index": t.index, "id": t.id or "", "name": t.function.name or "", "args": t.function.arguments or "", "extra": getattr(t, "model_extra", None) or {}} for t in tcs]
                        if tcs
                        else []
                    )
                yield d
        finally:
            await s.close()  # also when the caller stops early: frees llama-server's slot
        if not done:  # Gemini can end the stream with no finish_reason: a cut reply, not a finished one
            raise ProviderError("the provider ended the reply before finishing")
    except Exception as e:  # 400 context length, 429, 5xx...: the provider's own message, no retry
        reraise(e)


async def complete(cl, a, msgs, usage=None, **kw):  # one plain reply (summaries, Test): text; Local with thinking off. usage: a dict filled with prompt and completion tokens when the server reports them
    if a["format"] == "llama":
        kw["extra_body"] = {"chat_template_kwargs": {"enable_thinking": False}}
    else:  # summaries too: a model that needs low effort to answer in content (GLM) needs it here as well
        kw = effort(a) | kw
    try:
        r = await cl.chat.completions.create(model=model_id(a), messages=msgs, **kw)
        text = r.choices[0].message.content
        if usage is not None and r.usage:
            usage.update(prompt=r.usage.prompt_tokens, completion=r.usage.completion_tokens)
    except Exception as e:
        reraise(e)
    return text


DRAFT_KEYS = {"write_file": "content", "edit_file": "new"}  # the argument shown live while the model writes it
_STR_BODY = re.compile(r'(?:[^"\\]+|\\u[0-9a-fA-F]{4}|\\["\\/bfnrt])*')
_HEX_CHARS = frozenset("0123456789abcdefABCDEF")
_JSON_END_CHARS = frozenset('}]"0123456789el \t\r\n')


def _trim_partial_escape(s):  # strip an incomplete trailing \ or \uXXX (only when preceded by an even number of \)
    if "\\" not in s[-6:]:
        return s
    n = len(s)
    end, i = n, n - 1
    while i >= 0 and n - i <= 3 and s[i] in _HEX_CHARS:
        i -= 1
    if i > 0 and s[i] == "u" and s[i - 1] == "\\":
        end = i
    if end == 0 or s[end - 1] != "\\":
        return s
    bs, j = 0, end - 1
    while j >= 0 and s[j] == "\\":
        bs += 1
        j -= 1
    return s[: end - 1] if (bs & 1) else s


def partial_str(args, key):  # a string value from still-streaming JSON arguments, up to its last complete char; None until the value starts
    if not (m := re.search(rf'"{re.escape(key)}"\s*:\s*"', args)):
        return None
    start = m.end()
    trimmed = _trim_partial_escape(args)
    if len(trimmed) < start:
        return ""
    try:
        return _scanstring(trimmed + '"', start, False)[0]  # C-level JSON string scanner; stops at the real closing quote if already closed
    except json.JSONDecodeError:
        body = _STR_BODY.match(args, start)[0]  # malformed escape inside the string: stop before it
        return json.loads(f'"{body}"', strict=False) if "\\" in body else body  # strict=False: raw newlines a model may emit


def is_json(raw):  # arguments that already parse as JSON
    if not raw:
        return False
    c = raw[-1]
    if c not in _JSON_END_CHARS:
        return False
    if raw[0] == "{" and c != "}" and not raw.rstrip().endswith("}"):
        return False
    try:
        json.loads(raw)
        return True
    except json.JSONDecodeError:
        return False


class Step(NamedTuple):  # one finished model step. cut: Answer now stopped it (msg is None, tm and used untouched)
    content: str
    items: list  # reasoning/content, merged, for the trace
    parts: dict  # call number -> the call as sent
    shown: dict  # call number -> its trace item (those listed so far)
    finish: str | None  # "length" = stopped by the answer_tokens cap
    cut: bool
    msg: dict | None  # the assistant message
    show: Callable  # show(done): list the calls of these numbers (the ones not yet shown) now


async def step(deltas, a, n, tm, used, emit, number, stop):
    """Turns one stream's deltas into a finished step, emitting its live events (reasoning, content, tool, draft, progress).
    n: prompt tokens. tm, used: the run's totals, added to when the step ends. number() -> the next call's step number. stop() -> True: cut now."""
    local, n_ctx = a["format"] == "llama", a["context"]
    t_call, last_tg, usage = time.monotonic(), None, None  # last_tg: llama-server's timings of its last chunk; usage: what other providers report
    content_parts, reasoning_parts, gen_chars = [], [], 0
    items, parts, arg_bufs = [], {}, {}  # parts: our own call number -> call being assembled from deltas
    item_kind, item_chunks = None, []
    cur = {}  # the provider's index -> the number of its latest call (Gemini sends parallel calls under one index)
    last_prog = last_draft = 0.0  # throttle the live progress events to ~4/s; the live write_file/edit_file text has its own
    shown = {}  # tool call index -> its trace item, listed on the page once the model has finished writing it (a write_file/edit_file at its first draft)

    def flush_item():
        nonlocal item_kind
        if item_kind is not None:
            items.append({"type": item_kind, "text": "".join(item_chunks)})
            item_kind = None
            item_chunks.clear()

    def flush_args(idx):
        buf = arg_bufs.get(idx)
        if buf:
            f = parts[idx]["function"]
            f["arguments"] = (f["arguments"] + "".join(buf)) if f["arguments"] else "".join(buf)
            buf.clear()

    def show(done, text=None):  # done: indexes of calls to list now (complete, or drafting: then text is the header)
        for i in done:
            if i not in shown:
                if text is None:
                    flush_args(i)
                f = parts[i]["function"]
                emit(shown.setdefault(i, {"type": "tool", "step": number(), "text": text or f"{f['name']} {f['arguments'][:200]}"}))

    finish, cut = None, False
    async for d in deltas:
        if stop():  # pressed mid-step: stop generating at once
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
            reasoning_parts.append(text)
            gen_chars += len(text)
            if item_kind == "reasoning":
                item_chunks.append(text)
            else:
                flush_item()
                item_kind = "reasoning"
                item_chunks.append(text)
            emit({"type": "reasoning", "text": text})
        if text := d["content"]:
            content_parts.append(text)
            gen_chars += len(text)
            if item_kind == "content":
                item_chunks.append(text)
            else:
                flush_item()
                item_kind = "content"
                item_chunks.append(text)
            emit({"type": "content", "text": text})
        for t in d["tools"]:
            k = cur.get(t["index"])
            if k is None:
                show(list(parts))  # a new call starts: the earlier ones are complete
                k = cur[t["index"]] = len(parts)
                parts[k] = {"id": "", "type": "function", "function": {"name": "", "arguments": ""}}
                arg_bufs[k] = []
            elif t["name"] and (g := parts[k]["function"])["name"]:
                buf = arg_bufs[k]
                tail = buf[-1] if buf else g["arguments"]
                first = g["arguments"][0] if g["arguments"] else (buf[0][0] if buf else "")
                if tail and (tail[-1] in ("}", " ", "\t", "\r", "\n") if first == "{" else tail[-1] in _JSON_END_CHARS):
                    flush_args(k)
                    if is_json(g["arguments"]):  # a named piece after a finished call (a repeated name on every piece of one call has unfinished arguments or none yet)
                        show(list(parts))
                        k = cur[t["index"]] = len(parts)
                        parts[k] = {"id": "", "type": "function", "function": {"name": "", "arguments": ""}}
                        arg_bufs[k] = []
            f = parts[k]
            if t["id"]:
                f["id"] += t["id"]
            if t["name"]:
                f["function"]["name"] += t["name"]
            if a_chunk := t["args"]:
                arg_bufs[k].append(a_chunk)
                gen_chars += len(a_chunk)
            if t["extra"]:
                f |= t["extra"]  # the provider's opaque fields (Gemini's extra_content: a thought signature) ride on the call: saved, replayed unchanged
        if parts and now - last_draft > 0.25:  # live text of the call being written (the newest)
            i = len(parts) - 1
            f = parts[i]["function"]
            if key := DRAFT_KEYS.get(f["name"]):
                flush_args(i)
                if (text := partial_str(f["arguments"], key)) is not None:
                    last_draft = now
                    if i not in shown:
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
            g = estimate(a, gen_chars)
            emit({"type": "progress", "phase": "gen", "n_ctx": n_ctx, "ctx": n + g, "gen": tm["predicted_n"] + g, "tps": round(g / (now - t_call or 1), 1)})
    flush_item()
    for k in parts:
        flush_args(k)
    content, reasoning = "".join(content_parts), "".join(reasoning_parts)
    if cut:  # drop the half-written step (closing frees llama-server's slot)
        await deltas.aclose()
        return Step(content, items, parts, shown, finish, True, None, show)
    if last_tg is not None:
        if a.get("strata"):  # the count was the engine's, of this very body: the prompt it read must be that many tokens
            read = last_tg.get("cache_n", 0) + last_tg["prompt_n"]
            assert read == n, f"Strata read a {read}-token prompt, Rienda counted {n}: the count must be of the exact body sent"
        for k in tm:
            tm[k] += last_tg[k]  # llama-server's last chunk
    elif usage:  # the provider's count; tok/s from the wall time of the call (it includes reading the prompt and any queue). Local sends both: its timings win
        used["prompt_tokens"] += usage["prompt"]
        used["completion_tokens"] += usage["completion"]
        used["cached_tokens"] += usage["cached"]
        tm["predicted_n"] += usage["completion"]
        tm["predicted_ms"] += 1000 * (time.monotonic() - t_call)
    tool_calls = list(parts.values())
    msg = {
        "role": "assistant",
        "content": content or None,
        **({"tool_calls": tool_calls} if tool_calls else {}),
        **({"reasoning_content": reasoning} if reasoning and local else {}),
    }  # llama's template keeps reasoning; other servers may reject the field
    return Step(content, items, parts, shown, finish, False, msg, show)
