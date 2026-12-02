"""The model call: the providers table, the active model, one streaming and one plain call over the llama and openai formats, token counts."""

import json, math
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen
from openai import APIConnectionError, APIStatusError, AsyncOpenAI
import config as C

PROVIDERS = {  # provider -> base URL, request format, key name in ENV. url None: read per use (lan: ENV LAN_URL, local: C.LLM_URL); key None: no key
    "gemini": {"url": "https://generativelanguage.googleapis.com/v1beta/openai/", "format": "openai", "key": "GEMINI_API_KEY"},
    "anthropic": {"url": "https://api.anthropic.com/v1", "format": "anthropic", "key": "ANTHROPIC_API_KEY"},
    "openai": {"url": "https://api.openai.com/v1", "format": "openai", "key": "OPENAI_API_KEY"},
    "lan": {"url": None, "format": "openai", "key": "LAN_API_KEY"},  # the key is optional
    "local": {"url": None, "format": "llama", "key": None},
}


class ProviderError(Exception):  # a provider's error answer (400 context length, 429, 5xx...): its own message, nothing added; status = its HTTP status, when it had one
    def __init__(self, msg, status=None):
        super().__init__(msg)
        self.status = status


KINDS = {429: "quota", 503: "overloaded", 529: "overloaded", 401: "key", 403: "key", 404: "model"}  # HTTP status -> what the page tells the user to do (the lines live in web/src/Cause.tsx)


def kind(e):  # "" = nothing to add: the page shows the provider's message alone
    if isinstance(e, ProviderError):
        return KINDS.get(e.status, "")
    return "network" if isinstance(e, (APIConnectionError, TimeoutError)) or (isinstance(e, URLError) and not isinstance(e, HTTPError)) else ""


def message(body, text):  # the provider's message: a JSON body's error.message, else the response text (the SDK's e.message adds "Error code: N - "). Gemini's body is a list: [{"error": {...}}]
    b = body[0] if isinstance(body, list) and body else body
    b = b.get("error", b) if isinstance(b, dict) else b
    return b["message"] if isinstance(b, dict) and isinstance(b.get("message"), str) and b["message"] else text


def verbatim(e):
    return message(e.body, e.response.text)


def fail(e):
    return ProviderError(verbatim(e), e.status_code)


START_RATIO = 1 / 3.5  # tokens per char before a model's first call has been measured
RATIO = {}  # model id -> tokens per char, recalibrated from usage.prompt_tokens after every call


def post(path, body, timeout=60):  # JSON POST to llama-server's root (not /v1), parsed reply: Local only
    req = Request(
        C.LLM_URL.removesuffix("/v1") + path,
        json.dumps(body).encode(),
        {"Content-Type": "application/json"},
        method="POST",
    )
    try:
        return json.load(urlopen(req, timeout=timeout))
    except HTTPError as e:  # keep the server's reason; OSError so slot() still treats it as a miss
        raise OSError(f"llama-server {path}: HTTP {e.code}: {e.read().decode(errors='replace')[:500]}") from None


def tokens(text):  # exact token count, special tokens parsed (Local)
    return len(post("/tokenize", {"content": text})["tokens"])


def prompt_tokens(msgs, tools, think):  # exactly what the next model call sends: messages + tool schemas, rendered by the chat template (Local)
    return tokens(
        post("/apply-template", {"messages": msgs, "tools": tools, "chat_template_kwargs": {"enable_thinking": think}})["prompt"]
    )


def active(c=None):  # the mode's model, resolved once per run: provider, format, URL, key, model id, context window. A missing setting fails naming it
    c = c or C.cfg()
    if c["mode"] == "local":  # whatever launcher runs, however it was started
        props = json.load(urlopen(C.LLM_URL.removesuffix("/v1") + "/props", timeout=5))
        return {"provider": "local", "format": "llama", "url": C.LLM_URL, "key": "none", "model": Path(props["model_path"]).stem, "context": props["default_generation_settings"]["n_ctx"]}
    assert c["model"], "no model selected: choose one in Settings › Model"
    m = next((m for m in c["models"] if m["id"] == c["model"]), None)
    assert m, f"model {c['model']!r} is not in the models list: add it in Settings › Model"
    remote = c["mode"] == "remote"
    if not remote:
        assert isinstance(m.get("context"), int) and m["context"] >= 1, f"no context window for {c['model']!r}: set it in Settings › Model"
    e = endpoint(m["provider"] if remote else "lan")
    return e | {"model": m["id"], "context": window(m["provider"], m["id"]) if remote else m["context"]}


WINDOWS = {}  # (provider, model id) -> context window read from the provider, kept for the process


def window(provider, model_id):  # a Remote model's context window, fixed by its provider: asked once, then cached. The key goes in a header, never the URL
    assert provider == "gemini", f"no context-window source for {provider} yet"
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
        return active(c) if ready else {"format": "llama", "model": "", "context": None}
    ctx = m.get("context") if c["mode"] == "lan" else WINDOWS.get((m.get("provider"), c["model"]))
    return {"format": "openai", "model": c["model"], "context": ctx if isinstance(ctx, int) and ctx >= 1 else None}


def endpoint(provider):  # where and how to call a provider: format, URL, key ("none" for a keyless LAN server). A missing key or URL fails naming it
    p = PROVIDERS[provider]
    assert p["format"] != "anthropic", "the anthropic format isn't implemented yet: pick a gemini or openai model"
    url = C.ENV.get("LAN_URL") if provider == "lan" else p["url"]
    assert url, "LAN_URL is not set: add the server's URL in Settings › Providers"
    key = C.ENV.get(p["key"], "")
    assert key or provider == "lan", f"{p['key']} is not set: add it in Settings › Providers"
    return {"provider": provider, "format": p["format"], "url": url, "key": key or "none"}


def get_models(e):  # the ids a server lists at GET {url}/models (Gemini prefixes them "models/": the chat call takes the bare id)
    try:
        with urlopen(models_request(e["url"], e["key"]), timeout=5) as r:
            return [m["id"].removeprefix("models/") for m in json.load(r)["data"]]
    except HTTPError as x:
        raise AssertionError(f"{e['provider']} /models: HTTP {x.code}: {x.read().decode(errors='replace')[:300]}") from None
    except OSError:
        raise AssertionError(f"can't reach {e['url']}") from None


def client(a):  # one per run (async with): explicit key and URL, never the environment's. Retries off outside Local: a provider error ends the run
    return AsyncOpenAI(base_url=a["url"], api_key=a["key"], **({} if a["format"] == "llama" else {"max_retries": 0}))


def models_request(url, key):  # GET {url}/models, the key as a Bearer token when there is one (the same call lists models and checks a LAN server is up)
    return Request(url.rstrip("/") + "/models", headers={"Authorization": f"Bearer {key}"} if key and key != "none" else {})


def extras(fmt, think):  # request fields only llama-server knows
    return {
        "top_k": 20,
        "min_p": 0.0,
        "timings_per_token": True,  # live timings in every chunk, not only the last
        "return_progress": True,  # a prompt_progress object while it is still reading the prompt
        "chat_template_kwargs": {"enable_thinking": think},
    } if fmt == "llama" else {}


def size(msgs, tools):  # characters of a request: what the estimate counts and the ratio is calibrated on
    return sum(len(json.dumps(m, ensure_ascii=False)) for m in msgs) + len(json.dumps(tools or []))


def estimate(a, chars):
    return math.ceil(chars * RATIO.get(a["model"], START_RATIO))


def count(a, msgs, tools, think):  # tokens of the next request: exact on Local, else estimated
    return prompt_tokens(msgs, tools, think) if a["format"] == "llama" else estimate(a, size(msgs, tools))


def text_tokens(a, text):
    return tokens(text) if a["format"] == "llama" else estimate(a, len(text))


def model_id(a):  # the name sent: llama-server serves whatever it loaded
    return "local" if a["format"] == "llama" else a["model"]


async def stream(cl, a, msgs, tools, think, max_tokens, capped):
    """One reply as normalized deltas, one dict per chunk holding only the keys present:
    progress {total, processed} (Local, reading the prompt), timings (llama's), usage {prompt, completion, cached},
    finish, reasoning, content, tools [{index, id, name, args, extra}] (extra: the call's non-standard fields, kept as they came)."""
    c, llama = C.cfg(), a["format"] == "llama"
    kw = {"model": model_id(a), "messages": msgs, "stream": True, "max_tokens": max_tokens}
    if llama:  # a capped turn keeps the tools: they sit in the template's system block, dropping them re-reads the whole context
        kw |= {"tools": tools, "tool_choice": "none" if capped else "auto", "extra_body": extras(a["format"], think)}
    else:  # tool_choice isn't universal (Ollama): a capped turn is just sent without tools
        kw |= {"stream_options": {"include_usage": True}} | ({} if capped else {"tools": tools})
    kw |= {k: v for k in ("temperature", "top_p") if (v := c[k + "_think" * think]) is not None}  # sent only when set
    chars, done = size(msgs, kw.get("tools")), False  # chars: of what is really sent. done: a chunk carried a finish_reason
    try:
        s = await cl.chat.completions.create(**kw)
        try:
            async for ch in s:
                if (pp := getattr(ch, "prompt_progress", None)) is not None:  # a progress-only chunk carries no choices
                    tot = (pp.get("total") or pp.get("n_prompt_tokens")) if isinstance(pp, dict) else None
                    yield {"progress": {"total": tot, "processed": pp.get("processed", 0)}} if tot else {}
                    continue
                d = {"timings": tg} if llama and (tg := getattr(ch, "timings", None)) else {}  # a LAN llama-server sends them too: its usage is what counts there
                if u := getattr(ch, "usage", None):
                    d["usage"] = {"prompt": u.prompt_tokens, "completion": u.completion_tokens, "cached": getattr(getattr(u, "prompt_tokens_details", None), "cached_tokens", 0) or 0}
                    if u.prompt_tokens and chars:
                        RATIO[a["model"]] = u.prompt_tokens / chars
                if ch.choices:
                    x = ch.choices[0].delta
                    d["finish"] = ch.choices[0].finish_reason
                    d["reasoning"] = getattr(x, "reasoning_content", None) or getattr(x, "reasoning", None)  # whichever the provider sends
                    d["content"] = x.content and x.content.removeprefix("</thought>")  # Gemini's first answer chunk opens with the closing tag
                    if ((getattr(x, "model_extra", None) or {}).get("extra_content") or {}).get("google", {}).get("thought"):  # Gemini sends its thinking as content, flagged only by this extra field
                        d["reasoning"], d["content"] = (x.content or "").removeprefix("<thought>"), None
                    done = done or ch.choices[0].finish_reason is not None
                    d["tools"] = [{"index": t.index, "id": t.id or "", "name": t.function.name or "", "args": t.function.arguments or "", "extra": getattr(t, "model_extra", None) or {}} for t in x.tool_calls or []]
                yield d
        finally:
            await s.close()  # also when the caller stops early: frees llama-server's slot
        if not done:  # Gemini can end the stream with no finish_reason: a cut reply, not a finished one
            raise ProviderError("the provider ended the reply before finishing")
    except APIStatusError as e:  # 400 context length, 429, 5xx...: the provider's own message, no retry
        raise fail(e) from None


async def complete(cl, a, msgs, usage=None, **kw):  # one plain reply (summaries, Test): text; Local with thinking off. usage: a dict filled with prompt and completion tokens when the server reports them
    if a["format"] == "llama":
        kw["extra_body"] = {"chat_template_kwargs": {"enable_thinking": False}}
    try:
        r = await cl.chat.completions.create(model=model_id(a), messages=msgs, **kw)
        text = r.choices[0].message.content
        if usage is not None and r.usage:
            usage.update(prompt=r.usage.prompt_tokens, completion=r.usage.completion_tokens)
    except APIStatusError as e:
        raise fail(e) from None
    return text
