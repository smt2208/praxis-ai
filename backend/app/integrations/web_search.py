import logging

from app.schemas.chat import Source


def providers(settings):
    return {
        "tavily": settings.tavily_api_key,
        "exa": settings.exa_api_key,
        "firecrawl": settings.firecrawl_api_key,
    }


async def request(http, provider, key, query):
    if provider == "tavily":
        response = await http.post(
            "https://api.tavily.com/search",
            headers={"Authorization": f"Bearer {key}"},
            json={"query": query, "max_results": 6},
        )
    elif provider == "exa":
        response = await http.post(
            "https://api.exa.ai/search",
            headers={"x-api-key": key},
            json={
                "query": query,
                "numResults": 6,
                "contents": {"text": {"maxCharacters": 1800}},
            },
        )
    else:
        response = await http.post(
            "https://api.firecrawl.dev/v2/search",
            headers={"Authorization": f"Bearer {key}"},
            json={"query": query, "limit": 6},
        )
    response.raise_for_status()
    data = response.json()
    return data["data"]["web"] if provider == "firecrawl" else data["results"]


async def search(state, query):
    # Try configured providers in order and stop at the first usable result set.
    for provider, key in providers(state.settings).items():
        if not key:
            continue
        try:
            rows = await request(state.http, provider, key, query)
            results = {}
            for row in rows:
                url = row.get("url", "")
                if not url.startswith(("http://", "https://")) or url in results:
                    continue
                source = Source(type="web", title=row.get("title") or url, url=url)
                text = (
                    row.get("content")
                    or row.get("text")
                    or row.get("description")
                    or source.title
                )
                results[url] = (source, text[:1800])
            if results:
                return list(results.values())
        except Exception:
            logging.warning("%s search unavailable", provider)
    return []
