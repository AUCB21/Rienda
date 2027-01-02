"""Ask the user a clarifying question mid-run and wait for their reply."""

import asyncio
from datetime import datetime
from . import guard


@guard.tool(
    "Ask the user a short clarifying question when requirements, file choices, or tradeoffs are ambiguous. "
    "Pauses the run until they reply and returns their answer. Never use this for command/file approvals (the app handles those).",
    {
        "question": guard.STR,
        "options": {"type": "array", "items": guard.STR, "description": "optional quick-reply choices, each a complete answer. Never one that asks the user to type something: the card always has a text field for that"},
    },
    ["question"],
)
async def ask_question(question, options=None, emit=None):
    q = question.strip()
    assert q, "question must not be empty"
    assert emit is not None, "ask_question requires an interactive session"
    clean = [o.strip() for o in (options or ())]
    assert all(clean), "options must be non-empty"
    assert len(set(clean)) == len(clean), "options must be unique"
    opts = {o: o for o in clean}
    fut = asyncio.get_running_loop().create_future()
    guard.PENDING[key := str(id(fut))] = fut, None  # None = accept any non-empty reply (preset choice or free text)
    try:
        emit({"type": "confirm", "id": key, "question": True, "text": q, "options": opts})
        reply = await fut
    finally:
        guard.PENDING.pop(key, None)
    emit({"type": "approval", "id": key, "question": True, "text": q, "choice": reply, "label": reply, "at": datetime.now().isoformat(timespec="seconds")})
    return reply
