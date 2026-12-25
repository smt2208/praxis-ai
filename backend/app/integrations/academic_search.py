import asyncio
import html
import re
from xml.etree import ElementTree

from app.schemas.chat import Source


async def arxiv(http, query):
    r = await http.get(
        "https://export.arxiv.org/api/query",
        params={"search_query": "all:" + query, "max_results": 5},
    )
    r.raise_for_status()
    entries = ElementTree.fromstring(r.content).findall("{*}entry")
    return [
        (
            Source(
                type="arxiv",
                title=entry.findtext("{*}title").strip(),
                url=entry.findtext("{*}id"),
            ),
            entry.findtext("{*}summary")[:1500],
        )
        for entry in entries
    ]


async def pubmed(http, query):
    base = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/"
    params = {"db": "pubmed", "retmode": "json"}
    r = await http.get(
        base + "esearch.fcgi", params={**params, "term": query, "retmax": 5}
    )
    r.raise_for_status()
    ids = r.json()["esearchresult"]["idlist"]
    if not ids:
        return []
    r = await http.get(base + "esummary.fcgi", params={**params, "id": ",".join(ids)})
    r.raise_for_status()
    records = r.json()["result"]
    return [
        (
            Source(
                type="pubmed",
                title=records[i]["title"],
                url=f"https://pubmed.ncbi.nlm.nih.gov/{i}/",
            ),
            records[i]["fulljournalname"] + " " + records[i]["pubdate"],
        )
        for i in ids
    ]


async def wikipedia(http, query):
    r = await http.get(
        "https://en.wikipedia.org/w/api.php",
        headers={"User-Agent": "PraxisAI/2.0 (https://praxisapp.online)"},
        params={
            "action": "query",
            "format": "json",
            "list": "search",
            "srsearch": query,
            "srlimit": 3,
        },
    )
    r.raise_for_status()
    return [
        (
            Source(
                type="wikipedia",
                title=row["title"],
                url=f"https://en.wikipedia.org/?curid={row['pageid']}",
            ),
            html.unescape(re.sub("<[^>]+>", "", row["snippet"])),
        )
        for row in r.json()["query"]["search"]
    ]


async def search(state, query):
    # A failed provider should leave the other providers' results available.
    batches = await asyncio.gather(
        *(fn(state.http, query) for fn in (arxiv, pubmed, wikipedia)),
        return_exceptions=True,
    )
    return [item for batch in batches if isinstance(batch, list) for item in batch]
