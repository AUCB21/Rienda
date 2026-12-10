from config import RUN, clip
from . import guard

SHOWN = 5  # results returned; the search fetches more, since the current chat's own turns are dropped


@guard.tool(
    "Search your past chats (earlier questions, answers and tool results) by keywords or by a description of the topic. Use it when the topic was probably covered before: the same project, the same question, a repeat of earlier research. "
    "Results are past answers: they may be outdated or wrong, so verify them before relying on them.",
    {"query": guard.STR},
    ["query"],
)
def recall(query):
    import history
    run = RUN.get()
    chat = run["chat"]
    hits = [h for h in history.hybrid(query, SHOWN * 4) if h["chat"] != chat][:SHOWN]
    if not hits:
        return f"Nothing found in past chats for: {query}"
    run["web"] |= any(h["web"] for h in hits)  # web text from an old turn must pause trust mode like fresh web text
    return clip("\n".join(f"{h['created'][:10]} chat {h['chat']}: {h['question'][:150]}\n  {h['snippet']}" for h in hits))
