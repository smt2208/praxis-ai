from fastapi import HTTPException


def client(state):
    if not state.llm:
        raise HTTPException(503, "OpenAI is not configured.")
    return state.llm


async def complete(state, messages, *, fast=False, schema=None):
    model = state.settings.fast_model if fast else state.settings.default_model
    api = client(state).chat.completions
    # Planning and review need validated tasks. Other calls return plain text.
    if schema:
        result = await api.parse(model=model, messages=messages, response_format=schema)
        parsed = result.choices[0].message.parsed
        if parsed is None:
            raise ValueError("No structured result")
        return parsed
    result = await api.create(model=model, messages=messages)
    text = result.choices[0].message.content
    if not text:
        raise HTTPException(502, "No response from the model.")
    return text.strip()
