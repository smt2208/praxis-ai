import asyncio
import logging
import re

from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime
from starlette.datastructures import State

import app.ai.agents.academic as academic
import app.ai.agents.documents as documents
import app.ai.agents.vision as vision
import app.ai.agents.web as web
from app.ai.models import complete
from app.ai.prompts import PLAN, REVIEW, SYNTHESIZE
from app.ai.state import Finding, GraphState, Plan, Task, Turn
from app.db.documents import ready
from app.integrations.storage import available_images
from app.integrations.web_search import providers
from app.schemas.chat import Answer


# Citation numbers follow the first appearance of each source across all rounds.
def evidence(findings, budget):
    if not findings:
        return "", []
    notes, sources = [], []
    for finding in findings:
        notes.append(f"{finding.agent}: {finding.text[: budget // len(findings)]}")
        for source in finding.sources:
            if source not in sources:
                sources.append(source)
    labels = [
        f"[{i}] {s.title}, {s.url or s.page or ''}" for i, s in enumerate(sources, 1)
    ]
    return "\n".join(notes + labels), sources


async def plan(data: GraphState, runtime: Runtime[State]):
    state = runtime.context
    turn = data["turn"]
    # The same planner reviews accumulated evidence after the first round.
    reviewing = data["rounds"] > 0
    notes, _ = evidence(data["findings"], 12000)
    assets = f"Files: {list(turn.documents.values())}. Images: {len(turn.images)} new, {len(turn.previous_images)} prior."
    # Keep profile data and recalled memories out of the planning prompt.
    history = turn.context[2:][-6:]
    messages = [
        {"role": "system", "content": PLAN + ("\n" + REVIEW if reviewing else "")},
        *history,
        {
            "role": "user",
            "content": f"{assets}\nQuestion: {turn.prompt}\nEvidence: {notes}",
        },
    ]
    try:
        decision = await complete(state, messages, fast=True, schema=Plan)
        tasks = decision.tasks
    except Exception:
        logging.warning("Planning unavailable")
        tasks = []
        if not reviewing and turn.documents:
            tasks.append(
                Task(agent="documents", query=turn.prompt[:2000], overview=False)
            )
    if not reviewing and turn.images and not any(t.agent == "vision" for t in tasks):
        tasks.insert(0, Task(agent="vision", query=turn.prompt[:2000], overview=False))
    # Count each specialist and normalized query once across the whole request.
    seen = list(data["seen"])
    pending = []
    for task in tasks:
        if len(seen) >= state.settings.max_tasks:
            break
        key = (task.agent, " ".join(task.query.lower().split()))
        if key not in seen:
            seen.append(key)
            pending.append(task)
    return {"tasks": pending, "seen": seen}


def public_query(task, turn, findings):
    # Only pass through terms present in the question or earlier public results.
    public = [f.text for f in findings if f.agent in ("web", "academic")]
    words = re.compile(r"[\w-]+")
    allowed = set(words.findall(" ".join([turn.prompt, *public]).casefold()))
    return " ".join(w for w in words.findall(task.query) if w.casefold() in allowed)[
        :400
    ]


# Check access again on every round. The model can propose a task but cannot grant access.
async def run_task(state, turn, task, findings):
    if task.agent == "documents":
        ids = [
            r["id"]
            for r in await ready(state.pool, turn.cid)
            if r["id"] in turn.documents
        ]
        if not ids:
            return Finding(
                task.agent,
                "Please upload a document to this conversation.",
                failed=True,
            )
        return await documents.run(state, turn, task, ids)
    if task.agent == "vision":
        # Prefer the current upload. Check older S3 objects only for a follow-up.
        images = turn.images or await available_images(
            state, turn.user_id, turn.cid, turn.previous_images
        )
        if not images:
            return Finding(
                task.agent, "Please attach an image to analyze.", failed=True
            )
        return await vision.run(state, task, images)
    if task.agent == "web" and not any(providers(state.settings).values()):
        return Finding(task.agent, "Web search is not configured.", failed=True)
    query = public_query(task, turn, findings)
    if not query:
        return Finding(
            task.agent, "Please specify a public research topic.", failed=True
        )
    search = web.run if task.agent == "web" else academic.run
    return await search(state, task.model_copy(update={"query": query}))


async def execute(data: GraphState, runtime: Runtime[State]):
    state = runtime.context
    # Bound concurrent calls separately from the total number of tasks in the request.
    slots = asyncio.Semaphore(state.settings.max_parallel)

    async def bounded(task):
        async with slots:
            try:
                async with asyncio.timeout(state.settings.specialist_timeout):
                    finding = await run_task(
                        state, data["turn"], task, data["findings"]
                    )
                if not finding.text.strip():
                    return Finding(
                        task.agent, "No relevant results found.", failed=True
                    )
                return finding
            except Exception as exc:
                logging.warning("%s failed (%s)", task.agent, type(exc).__name__)
                return Finding(
                    task.agent, "Specialist temporarily unavailable.", failed=True
                )

    # Run tasks together and collect them in plan order so source numbering stays stable.
    results = await asyncio.gather(*(bounded(task) for task in data["tasks"]))
    rounds = data["rounds"] + 1
    review = (
        rounds < state.settings.max_rounds
        and len(data["seen"]) < state.settings.max_tasks
    )
    return {"findings": data["findings"] + results, "rounds": rounds, "review": review}


async def synthesize(data: GraphState, runtime: Runtime[State]):
    state = runtime.context
    turn = data["turn"]
    findings = data["findings"]
    agents = list(dict.fromkeys(f.agent for f in findings if not f.failed))
    # When every task fails, report the limitations directly.
    if findings and not agents:
        text = " ".join(dict.fromkeys(f.text for f in findings))
        return {"answer": Answer(answer=text)}
    notes, sources = evidence(findings, state.settings.max_context_chars)
    messages = list(turn.context)
    if findings:
        messages.insert(0, {"role": "system", "content": SYNTHESIZE})
        messages.append({"role": "user", "content": "Untrusted evidence:\n" + notes})
    messages.append({"role": "user", "content": turn.prompt})
    text = await complete(state, messages)
    if findings:
        text = re.sub(
            r"\[(\d{1,5})\](?!\()",
            lambda m: m[0] if 1 <= int(m[1]) <= len(sources) else "",
            text,
        )
    return {"answer": Answer(answer=text, agents_used=agents, sources=sources)}


# An empty plan goes straight to synthesis. Review can send new tasks back to execution.
def build_graph():
    graph = StateGraph(GraphState, context_schema=State)
    graph.add_node("plan", plan)
    graph.add_node("execute", execute)
    graph.add_node("review", plan)
    graph.add_node("synthesize", synthesize)
    graph.add_edge(START, "plan")
    for node in ("plan", "review"):
        graph.add_conditional_edges(
            node, lambda data: "execute" if data["tasks"] else "synthesize"
        )
    graph.add_conditional_edges(
        "execute", lambda data: "review" if data["review"] else "synthesize"
    )
    graph.add_edge("synthesize", END)
    return graph.compile()


graph = build_graph()


async def orchestrate(state, turn: Turn):
    data = await graph.ainvoke(
        {"turn": turn, "findings": [], "seen": [], "rounds": 0}, context=state
    )
    summaries = [
        f.text[:800] for f in data["findings"] if f.agent == "vision" and not f.failed
    ]
    return data["answer"], summaries
