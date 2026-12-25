from app.ai.state import Finding
from app.rag.retrieval import retrieve
from app.schemas.chat import Source


async def run(state, turn, task, ids):
    rows = await retrieve(state, turn.user_id, turn.cid, ids, task.query, task.overview)
    budget = state.settings.max_context_chars
    if task.overview and sum(len(r["text"]) for r in rows) > budget:
        # Sample in order across the whole document, including its final sections.
        count = max(1, budget // 1300)
        rows = [rows[i * (len(rows) - 1) // max(count - 1, 1)] for i in range(count)]
        note = "Overview based on selected excerpts. Mention this limitation."
    else:
        note = ""
    # Multiple chunks on the same page share one citation.
    sources = {}
    passages = []
    for row in rows:
        key = (row["filename"], row["page"])
        sources[key] = Source(type="document", title=key[0], page=key[1])
        passages.append(f"{key[0]} page {key[1]}: {row['text']}")
    return Finding(
        "documents", note + "\n".join(passages), list(sources.values()), failed=not rows
    )
