"""arXiv (API pública en Atom)."""

from __future__ import annotations

import re
from typing import Any

from app.sdk import ActionContext, ActionError
from app.sdk.http import require
from app.sdk.public import get_text, parse_xml, strip_ns
from app.sdk.schema import clamp

API = "https://export.arxiv.org/api/query"
SERVICE = "arXiv"


def _entries(xml: str) -> list[dict[str, Any]]:
    root = parse_xml(xml.encode())
    out = []
    for entry in root:
        if strip_ns(entry.tag) != "entry":
            continue
        e: dict[str, Any] = {"authors": [], "categories": []}
        for child in entry:
            tag = strip_ns(child.tag)
            text = re.sub(r"\s+", " ", (child.text or "")).strip()
            if tag in ("title", "summary", "published", "updated", "id"):
                e[tag] = text
            elif tag == "author":
                e["authors"] += [re.sub(r"\s+", " ", n.text or "").strip() for n in child if strip_ns(n.tag) == "name"]
            elif tag == "link" and child.get("title") == "pdf":
                e["pdf_url"] = child.get("href")
            elif tag == "category":
                e["categories"].append(child.get("term"))
        if e.get("id"):
            e["arxiv_id"] = e["id"].rsplit("/abs/", 1)[-1]
            out.append(e)
    return out


async def search_papers(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    require(data, "query")
    q = data["query"] if ":" in data["query"] else f"all:{data['query']}"
    xml = await get_text(ctx, API, SERVICE, params={
        "search_query": q, "start": 0, "max_results": clamp(data.get("limit"), 10, 1, 50),
        "sortBy": "submittedDate" if data.get("sort") == "date" else "relevance", "sortOrder": "descending"})
    return {"papers": _entries(xml)}


async def get_paper(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    require(data, "arxiv_id")
    pid = str(data["arxiv_id"]).strip().removeprefix("arXiv:").rsplit("/abs/", 1)[-1]
    papers = _entries(await get_text(ctx, API, SERVICE, params={"id_list": pid}))
    if not papers or not papers[0].get("title"):
        raise ActionError(f"No existe el paper {pid}")
    return papers[0]
