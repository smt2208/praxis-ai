import os
from threading import Lock

_init = Lock()


def store(state):
    # The first requests can reach Mem0 from different worker threads.
    with _init:
        if state.memory is None:
            os.environ["MEM0_TELEMETRY"] = "False"
            from mem0 import Memory

            s = state.settings
            state.memory = Memory.from_config(
                {
                    "vector_store": {
                        "provider": "qdrant",
                        "config": {
                            "url": s.qdrant_url,
                            "api_key": s.qdrant_api_key or None,
                            "collection_name": s.memory_collection,
                        },
                    },
                    "llm": {
                        "provider": "openai",
                        "config": {"api_key": s.openai_api_key, "model": s.fast_model},
                    },
                    "embedder": {
                        "provider": "openai",
                        "config": {
                            "api_key": s.openai_api_key,
                            "model": s.embedding_model,
                        },
                    },
                }
            )
        return state.memory


def search(state, user_id, query):
    # Memory follows the user across conversations, unlike document retrieval.
    data = store(state).search(query=query, filters={"user_id": str(user_id)}, top_k=5)
    return [item["memory"][:500] for item in data["results"]]


def remember(state, user_id, question, answer):
    store(state).add(
        [
            {"role": "user", "content": question},
            {"role": "assistant", "content": answer},
        ],
        user_id=str(user_id),
    )


def clear(state, user_id):
    store(state).delete_all(user_id=str(user_id))
