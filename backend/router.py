"""Smart LLM Router: lightweight neural/prototype intent classifier on top of Granite 107M embeddings.

Mode-aware: routes strictly among the models available in the active mode (local Strata launchers, LAN, or Remote).
- New chat (0 turns): auto-switches to the best specialist (or mode default when confidence < threshold).
- Active chat (>=1 turns): suggests a 1-click session handoff only on high-confidence domain shifts with hysteresis.
"""

import hashlib, json, threading, time
from pathlib import Path
import numpy as np
import config as C
import history, services

SHORT_FOLLOWUP_CHARS = 25  # mid-chat messages shorter than this ("dale", "ok", "try again") never trigger a handoff
HANDOFF_MARGIN = 0.12  # min probability gap (top1 - top2) required to suggest a mid-chat handoff
PROTO_TEMP = 0.12  # softmax temperature over cosine similarities for zero-shot prototype scoring

_LOCK = threading.Lock()
_PROTO_CACHE = {"sig": None, "names": [], "mat": None}  # (K, D) L2-normalized centroids per route
_MODEL_CACHE = {"mtime": 0.0, "mode": None, "names": None, "W": None, "b": None}

PRESET_EXAMPLES = {
    "frontend_ui": [
        "Build a modern responsive landing page or UI component in HTML/CSS/React with clean styling and layout",
        "Creá una interfaz web nueva, dashboard, formulario estilizado o app en React con diseño pulido y responsive",
        "Rediseñá esta pantalla para que se vea moderna, prolija, con modo oscuro, cards, filtros y buena tipografía",
        "Make an interactive HTML page or web app from scratch matching a visual style guide on desktop and mobile",
        "Armame una app React con Vite desde cero para llevar gastos con filtros, diseño limpio y estados interactivos",
        "Create a sleek interactive product card, pricing toggle, notifications feed, or calculator component in CSS and JS",
        "Haceme una página HTML interactiva para revisar sugerencias y aprobar o rechazar cada ítem con feedback visual",
    ],
    "general_code": [
        "Fix a bug in an existing repository, backend API, database query, auth flow, or unit test",
        "Arreglá este bug en el repo existente, investigá por qué falla el test o tira error 500 en el servidor",
        "Debug why an existing Next.js, React, or Python module behaves wrong and patch the root cause cleanly",
        "Implement a Python module or algorithm so the existing test suite passes without modifying tests",
        "Investigá en el repo o en documentación qué cambió en los últimos commits, armá un commit message o compará settings",
        "Check outdated npm dependencies, benchmark Strata or llama-server settings, or review security middleware",
        "En el formulario de registro o login de este repo falla la validación de errores o el redirect de sesión, arreglalo",
    ],
}


def model_label(model_id):  # human-readable name: folder basename for local start.sh launchers, raw id otherwise
    p = Path(model_id)
    return p.parent.name if p.name.lower() == "start.sh" else model_id


def available_models(c=None):  # exact list of selectable model IDs for the active mode
    c = c or C.cfg()
    if c["mode"] == "local":
        return [str(s) for s in services.MODEL_SCRIPTS()]
    return [m["id"] for m in c["models"] if isinstance(m, dict) and m.get("id")]


def current_model(c=None):  # currently active model ID in the active mode (or None if stopped/unset)
    c = c or C.cfg()
    if c["mode"] == "local":
        return services.running_script()
    return c["model"] or None


def local_preset():  # 1-click Local preset when both fable5 and frontend-expert launchers exist, else None
    scripts = [str(s) for s in services.MODEL_SCRIPTS()]
    by_name = {Path(s).parent.name.lower(): s for s in scripts}
    fable = next((s for k, s in by_name.items() if "fable5" in k and "frontend" not in k), None)
    fee = next((s for k, s in by_name.items() if "frontend" in k), None)
    if not (fable and fee):
        return None
    return {
        "enabled": True,
        "default": fable,
        "threshold": 0.58,
        "handoff_threshold": 0.68,
        "routes": [
            {"name": "frontend_ui", "model": fee, "examples": list(PRESET_EXAMPLES["frontend_ui"])},
            {"name": "general_code", "model": fable, "examples": list(PRESET_EXAMPLES["general_code"])},
        ],
    }


def _norm(v):
    arr = np.asarray(v, dtype=np.float32)
    if arr.ndim == 1:
        n = float(np.linalg.norm(arr))
        return arr / max(n, 1e-12)
    norms = np.linalg.norm(arr, axis=1, keepdims=True)
    return arr / np.maximum(norms, 1e-12)


def _softmax(logits):
    z = np.asarray(logits, dtype=np.float64)
    z = z - np.max(z)
    e = np.exp(z)
    return e / np.sum(e)


def _routes_sig(mode, routes):
    raw = json.dumps({"m": mode, "r": routes}, sort_keys=True, ensure_ascii=False).encode("utf-8")
    return hashlib.sha1(raw).hexdigest()


def _load_weights(mode, names):  # trained linear head matching (mode, names), or None if absent/stale
    p = C.ROUTER_WEIGHTS
    if not p.is_file():
        return None
    mtime = p.stat().st_mtime
    with _LOCK:
        if _MODEL_CACHE["mtime"] == mtime and _MODEL_CACHE["mode"] == mode and _MODEL_CACHE["names"] == names:
            return _MODEL_CACHE["W"], _MODEL_CACHE["b"]
    with np.load(p, allow_pickle=False) as d:
        if str(d["mode"]) != mode or list(d["names"]) != names or int(d["W"].shape[0]) != C.EMBED_DIM:
            return None
        W, b = d["W"].astype(np.float32), d["b"].astype(np.float32)
    with _LOCK:
        _MODEL_CACHE.update(mtime=mtime, mode=mode, names=list(names), W=W, b=b)
    return W, b


def _prototypes(mode, routes):  # cached L2-normalized centroid per route for cold-start routing
    sig = _routes_sig(mode, routes)
    with _LOCK:
        if _PROTO_CACHE["sig"] == sig and _PROTO_CACHE["mat"] is not None:
            return _PROTO_CACHE["names"], _PROTO_CACHE["mat"]
    flat, spans, names = [], [], []
    for r in routes:
        lo = len(flat)
        flat.extend(r["examples"])
        spans.append((lo, len(flat)))
        names.append(r["name"])
    vecs = _norm(services.embed(flat, "classification"))
    cents = np.vstack([_norm(vecs[lo:hi].mean(axis=0)) for lo, hi in spans])
    with _LOCK:
        _PROTO_CACHE.update(sig=sig, names=names, mat=cents)
    return names, cents


def classify(task, c=None):  # -> {route, target, confidence, margin, scores, trained}
    c = c or C.cfg()
    rt = c["router"]
    routes = rt["routes"]
    assert len(routes) >= 2, "router needs at least 2 routes"
    names = [r["name"] for r in routes]
    model_of = {r["name"]: r["model"] for r in routes}
    x = _norm(services.embed([task], "classification")[0])
    loaded = _load_weights(c["mode"], names)
    if loaded is not None:
        W, b = loaded
        probs = _softmax(x @ W + b)
        trained = True
    else:
        _, cents = _prototypes(c["mode"], routes)
        probs = _softmax((cents @ x) / PROTO_TEMP)
        trained = False
    order = np.argsort(probs)[::-1]
    top, runner = int(order[0]), int(order[1])
    best_name = names[top]
    return {
        "route": best_name,
        "target": model_of[best_name],
        "target_label": model_label(model_of[best_name]),
        "confidence": round(float(probs[top]), 3),
        "margin": round(float(probs[top] - probs[runner]), 3),
        "scores": {names[i]: round(float(probs[i]), 3) for i in range(len(names))},
        "trained": trained,
    }


def decide(task, chat, c=None):  # -> {action: stay|auto_switch|suggest_handoff, ...}
    c = c or C.cfg()
    rt = c["router"]
    if not rt["enabled"]:
        return {"action": "stay", "reason": "disabled"}
    avail = set(available_models(c))
    assert rt["default"] in avail, f"router default not available in {c['mode']} mode: {rt['default']}"
    for r in rt["routes"]:
        assert r["model"] in avail, f"route {r['name']} model not available in {c['mode']} mode: {r['model']}"
    cur = current_model(c)
    cur_route = next((r["name"] for r in rt["routes"] if r["model"] == cur), None) if cur else None
    has_turns = bool(history.turns(chat)) if chat else False
    if has_turns and cur is not None and len(task.strip()) < SHORT_FOLLOWUP_CHARS:
        return {"action": "stay", "current": cur, "current_label": model_label(cur), "current_route": cur_route, "reason": "short_followup"}
    cls = classify(task, c)
    base = cls | {"current": cur, "current_label": model_label(cur) if cur else None, "current_route": cur_route, "mode": c["mode"]}
    if not has_turns or cur is None:  # new chat (or local model currently stopped): auto-switch silently
        desired = cls["target"] if cls["confidence"] >= rt["threshold"] else rt["default"]
        route_used = cls["route"] if cls["confidence"] >= rt["threshold"] else "default"
        if cur == desired:
            return base | {"action": "stay", "route": route_used, "target": desired, "target_label": model_label(desired), "reason": "already_active"}
        return base | {"action": "auto_switch", "route": route_used, "target": desired, "target_label": model_label(desired), "reason": "new_chat" if not has_turns else "model_stopped"}
    # mid-chat: suggest a handoff only on a clear, high-confidence domain shift
    if cls["target"] != cur and cls["confidence"] >= rt["handoff_threshold"] and cls["margin"] >= HANDOFF_MARGIN:
        return base | {"action": "suggest_handoff", "reason": "domain_shift"}
    return base | {"action": "stay", "reason": "same_model" if cls["target"] == cur else "below_handoff_threshold"}


def record_feedback(task, predicted, chosen, accepted, mode=None):  # append one labeled decision to router_feedback.jsonl
    mode = mode or C.cfg()["mode"]
    assert isinstance(task, str) and task.strip(), "task must be non-empty"
    assert isinstance(chosen, str) and chosen.strip(), "chosen route must be non-empty"
    C.ETC.mkdir(parents=True, exist_ok=True)
    row = {"at": time.strftime("%Y-%m-%dT%H:%M:%S"), "mode": mode, "task": task.strip()[:C.EMBED_CHARS],
           "predicted": predicted, "chosen": chosen, "accepted": bool(accepted)}
    with C.ROUTER_FEEDBACK.open("a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")
    return len(_read_feedback(mode))


def _read_feedback(mode):
    if not C.ROUTER_FEEDBACK.is_file():
        return []
    out = []
    for line in C.ROUTER_FEEDBACK.read_text("utf-8").splitlines():
        if line.strip():
            r = json.loads(line)
            if r.get("mode") == mode:
                out.append(r)
    return out


def _fit_linear(X, y, weights, n_classes, lam=0.35, steps=220, lr=0.4):  # weighted L2-regularized multinomial logistic regression
    n, d = X.shape
    W = np.zeros((d, n_classes), dtype=np.float64)
    b = np.zeros(n_classes, dtype=np.float64)
    Y = np.eye(n_classes, dtype=np.float64)[y]
    w = weights[:, None] / np.sum(weights)
    for _ in range(steps):
        z = X @ W + b
        z -= np.max(z, axis=1, keepdims=True)
        e = np.exp(z)
        P = e / np.sum(e, axis=1, keepdims=True)
        diff = (P - Y) * w
        gW = X.T @ diff + (lam / n) * W
        gb = np.sum(diff, axis=0)
        W -= lr * gW
        b -= lr * gb
    return W.astype(np.float32), b.astype(np.float32)


def train(c=None):  # train linear head from route examples + recorded feedback for this mode; returns LOO accuracy
    c = c or C.cfg()
    rt = c["router"]
    routes = rt["routes"]
    assert len(routes) >= 2, "router needs at least 2 routes to train"
    names = [r["name"] for r in routes]
    idx = {n: i for i, n in enumerate(names)}
    texts, labels, weights = [], [], []
    for r in routes:
        for ex in r["examples"]:
            texts.append(ex)
            labels.append(idx[r["name"]])
            weights.append(1.0)
    fb = _read_feedback(c["mode"])
    fb_used = 0
    for r in fb:
        if r.get("chosen") in idx:
            texts.append(r["task"])
            labels.append(idx[r["chosen"]])
            weights.append(2.0)  # user corrections carry 2x weight
            fb_used += 1
    X = _norm(services.embed(texts, "classification")).astype(np.float64)
    y = np.asarray(labels, dtype=np.int64)
    w = np.asarray(weights, dtype=np.float64)
    W, b = _fit_linear(X, y, w, len(names))
    # Leave-one-out accuracy check
    ok = 0
    for i in range(len(texts)):
        m = np.ones(len(texts), dtype=bool)
        m[i] = False
        Wi, bi = _fit_linear(X[m], y[m], w[m], len(names), steps=120)
        if int(np.argmax(X[i] @ Wi + bi)) == int(y[i]):
            ok += 1
    C.ETC.mkdir(parents=True, exist_ok=True)
    tmp = C.ROUTER_WEIGHTS.with_suffix(".tmp.npz")
    np.savez(tmp, W=W, b=b, names=np.asarray(names), mode=np.asarray(c["mode"]))
    tmp.replace(C.ROUTER_WEIGHTS)
    with _LOCK:
        _MODEL_CACHE.update(mtime=0.0, mode=None, names=None, W=None, b=None)
    return {"samples": len(texts), "feedback_used": fb_used, "classes": names, "loo_accuracy": round(ok / len(texts), 3)}


def info(c=None):  # compact status for Settings > Model
    c = c or C.cfg()
    rt = c["router"]
    names = [r["name"] for r in rt["routes"]]
    return {
        "trained": bool(names and _load_weights(c["mode"], names) is not None),
        "feedback_count": len(_read_feedback(c["mode"])),
        "preset": local_preset() if c["mode"] == "local" else None,
    }
