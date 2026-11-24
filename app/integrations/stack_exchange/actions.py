"""Stack Exchange (Stack Overflow y el resto de la red). Sin key: ~300 pedidos por día por IP."""

from __future__ import annotations

import html
import re
from typing import Any

from app.sdk import ActionContext
from app.sdk.http import require
from app.sdk.public import get_json
from app.sdk.schema import clamp

API = "https://api.stackexchange.com/2.3"
SERVICE = "Stack Exchange"


def _plain(s: str | None, limit: int) -> str:
    s = re.sub(r"<pre[^>]*><code>(.*?)</code></pre>", r"\n```\n\1\n```\n", s or "", flags=re.S)
    return html.unescape(re.sub(r"<[^>]+>", "", s)).strip()[:limit]


async def search_questions(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    require(data, "query")
    params: dict[str, Any] = {"q": data["query"], "site": data.get("site") or "stackoverflow", "order": "desc",
                              "sort": data.get("sort") or "relevance", "pagesize": clamp(data.get("limit"), 10, 1, 30)}
    if data.get("tagged"):
        params["tagged"] = ";".join(data["tagged"]) if isinstance(data["tagged"], list) else data["tagged"]
    if data.get("accepted_only"):
        params["accepted"] = "True"
    res = await get_json(ctx, f"{API}/search/advanced", SERVICE, params=params, ttl=900)
    return {"questions": [{"question_id": q["question_id"], "title": html.unescape(q.get("title", "")),
                           "score": q.get("score"), "answers": q.get("answer_count"), "is_answered": q.get("is_answered"),
                           "tags": q.get("tags", []), "url": q.get("link")} for q in res.get("items", [])],
            "quota_remaining": res.get("quota_remaining")}


async def get_answers(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    require(data, "question_id")
    chars = clamp(data.get("max_chars"), 4000, 200, 20000)
    res = await get_json(ctx, f"{API}/questions/{int(data['question_id'])}/answers", SERVICE, ttl=900, params={
        "site": data.get("site") or "stackoverflow", "order": "desc", "sort": "votes", "filter": "withbody",
        "pagesize": clamp(data.get("limit"), 3, 1, 10)})
    return {"answers": [{"answer_id": a["answer_id"], "score": a.get("score"), "accepted": a.get("is_accepted"),
                         "body": _plain(a.get("body"), chars)} for a in res.get("items", [])],
            "quota_remaining": res.get("quota_remaining")}
