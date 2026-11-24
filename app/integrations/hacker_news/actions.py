"""Hacker News (API de Firebase + búsqueda de Algolia, públicas)."""

from __future__ import annotations

import asyncio
import html
import re
from typing import Any

from app.sdk import ActionContext, ActionError
from app.sdk.http import require
from app.sdk.public import get_json
from app.sdk.schema import clamp

FB = "https://hacker-news.firebaseio.com/v0"
ALGOLIA = "https://hn.algolia.com/api/v1"
SERVICE = "Hacker News"
KINDS = {"top": "topstories", "new": "newstories", "best": "beststories", "ask": "askstories", "show": "showstories"}


def _text(s: str | None) -> str:
    return html.unescape(re.sub(r"<[^>]+>", " ", s or "")).strip()


def _story(i: dict[str, Any]) -> dict[str, Any]:
    sid = i.get("id") or i.get("objectID")
    return {"id": sid, "title": i.get("title"), "url": i.get("url"), "points": i.get("score", i.get("points")),
            "author": i.get("by", i.get("author")), "comments": i.get("descendants", i.get("num_comments")),
            "time": i.get("time", i.get("created_at")), "hn_url": f"https://news.ycombinator.com/item?id={sid}"}


async def top_stories(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    kind = data.get("kind") or "top"
    if kind not in KINDS:
        raise ActionError(f"kind debe ser uno de {sorted(KINDS)}")
    ids = (await get_json(ctx, f"{FB}/{KINDS[kind]}.json", SERVICE, ttl=120))[: clamp(data.get("limit"), 10, 1, 30)]
    items = await asyncio.gather(*(get_json(ctx, f"{FB}/item/{i}.json", SERVICE, ttl=300) for i in ids))
    return {"kind": kind, "stories": [_story(i) for i in items if i]}


async def search(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    require(data, "query")
    endpoint = "search_by_date" if data.get("sort") == "date" else "search"
    res = await get_json(ctx, f"{ALGOLIA}/{endpoint}", SERVICE, params={
        "query": data["query"], "tags": data.get("tags") or "story",
        "hitsPerPage": clamp(data.get("limit"), 10, 1, 50)})
    return {"hits": [_story(h) for h in res.get("hits", [])], "total": res.get("nbHits")}


async def get_item(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    require(data, "id")
    d = await get_json(ctx, f"{ALGOLIA}/items/{int(data['id'])}", SERVICE)
    limit = clamp(data.get("max_comments"), 20, 0, 100)
    comments: list[dict[str, Any]] = []
    stack = list(reversed(d.get("children", [])))
    while stack and len(comments) < limit:
        c = stack.pop()
        if c.get("text"):
            comments.append({"author": c.get("author"), "text": _text(c["text"])[:2000], "parent_id": c.get("parent_id")})
        stack.extend(reversed(c.get("children", [])))
    return {**_story(d), "text": _text(d.get("text")), "comments": comments}
