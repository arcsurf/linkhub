"""OneNote (Microsoft Graph)."""

from __future__ import annotations

import html
import re
from typing import Any
from urllib.parse import quote

from app.providers.microsoft.common import GRAPH, graph
from app.sdk import ActionContext, raise_for_api
from app.sdk.http import require
from app.sdk.schema import clamp


def _q(v: str) -> str:
    return quote(str(v), safe="")


async def list_notebooks(ctx: ActionContext, _: dict[str, Any]) -> dict[str, Any]:
    res = await graph(ctx, "GET", "/me/onenote/notebooks", params={"$select": "id,displayName,lastModifiedDateTime"})
    return {"notebooks": [{"id": n["id"], "name": n.get("displayName"), "modified": n.get("lastModifiedDateTime")}
                          for n in res.get("value", [])]}


async def list_sections(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    path = f"/me/onenote/notebooks/{_q(data['notebook_id'])}/sections" if data.get("notebook_id") else "/me/onenote/sections"
    res = await graph(ctx, "GET", path, params={"$select": "id,displayName"})
    return {"sections": [{"id": s["id"], "name": s.get("displayName")} for s in res.get("value", [])]}


async def list_pages(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    path = f"/me/onenote/sections/{_q(data['section_id'])}/pages" if data.get("section_id") else "/me/onenote/pages"
    res = await graph(ctx, "GET", path, params={"$top": clamp(data.get("limit"), 20, 1, 100),
                                                "$select": "id,title,lastModifiedDateTime,links",
                                                "$orderby": "lastModifiedDateTime desc"})
    return {"pages": [{"id": p["id"], "title": p.get("title"), "modified": p.get("lastModifiedDateTime"),
                       "web_url": ((p.get("links") or {}).get("oneNoteWebUrl") or {}).get("href")}
                      for p in res.get("value", [])]}


async def get_page(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    require(data, "page_id")
    resp = await ctx.http.get(f"{GRAPH}/me/onenote/pages/{_q(data['page_id'])}/content", headers=ctx.bearer())
    raise_for_api(resp, "OneNote")
    body = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", resp.text, flags=re.S | re.I)
    body = re.sub(r"<(br|/p|/div|/li|/h\d)[^>]*>", "\n", body, flags=re.I)
    text = re.sub(r"[ \t]+", " ", html.unescape(re.sub(r"<[^>]+>", "", body)))
    title = re.search(r"<title>(.*?)</title>", resp.text, re.S)
    return {"title": html.unescape(title.group(1)).strip() if title else None,
            "text": re.sub(r"\n\s*\n+", "\n\n", text).strip()[:50000]}


async def create_page(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    require(data, "section_id", "title")
    paragraphs = "".join(f"<p>{html.escape(p)}</p>" for p in str(data.get("text") or "").split("\n") if p.strip())
    doc = (f"<!DOCTYPE html><html><head><title>{html.escape(data['title'])}</title></head>"
           f"<body>{paragraphs}</body></html>")
    p = await graph(ctx, "POST", f"/me/onenote/sections/{_q(data['section_id'])}/pages", content=doc.encode(),
                    headers={"Content-Type": "text/html"})
    return {"id": p.get("id"), "title": p.get("title"),
            "web_url": ((p.get("links") or {}).get("oneNoteWebUrl") or {}).get("href")}
