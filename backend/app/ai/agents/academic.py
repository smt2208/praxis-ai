from app.ai.state import Finding
from app.integrations.academic_search import search


async def run(state, task):
    rows = await search(state, task.query)
    return Finding(
        "academic",
        "\n".join(f"{s.title}: {text}" for s, text in rows),
        [s for s, _ in rows],
        failed=not rows,
    )
