"""Wikipedia (APIs públicas de MediaWiki, sin login)."""

from __future__ import annotations

from typing import Any
from urllib.parse import quote

from app.sdk import ActionContext, ActionError
from app.sdk.http import require
from app.sdk.public import get_json
from app.sdk.schema import clamp

SERVICE = "Wikipedia"


def _lang(data: dict[str, Any]) -> str:
    lang = str(data.get("lang") or "es").lower()
    if not lang.replace("-", "").isalpha() or len(lang) > 12:
        raise ActionError("lang debe ser un código de idioma, p. ej. es, en, pt")
    return lang


async def search(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    require(data, "query")
    lang = _lang(data)
    res = await get_json(ctx, f"https://{lang}.wikipedia.org/w/rest.php/v1/search/page", SERVICE,
                         params={"q": data["query"], "limit": clamp(data.get("limit"), 5, 1, 20)})
    return {"results": [{"title": p.get("title"), "description": p.get("description"),
                         "excerpt": (p.get("excerpt") or "").replace('<span class="searchmatch">', "").replace("</span>", ""),
                         "url": f"https://{lang}.wikipedia.org/wiki/{p.get('key')}"} for p in res.get("pages", [])]}


async def get_summary(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    require(data, "title")
    lang = _lang(data)
    d = await get_json(ctx, f"https://{lang}.wikipedia.org/api/rest_v1/page/summary/"
                            f"{quote(str(data['title']).replace(' ', '_'), safe='')}", SERVICE)
    return {"title": d.get("title"), "description": d.get("description"), "extract": d.get("extract"),
            "url": ((d.get("content_urls") or {}).get("desktop") or {}).get("page"),
            "thumbnail": (d.get("thumbnail") or {}).get("source"), "type": d.get("type")}


async def get_article(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    require(data, "title")
    lang = _lang(data)
    limit = clamp(data.get("max_chars"), 20000, 500, 100000)
    d = await get_json(ctx, f"https://{lang}.wikipedia.org/w/api.php", SERVICE,
                       params={"action": "query", "prop": "extracts", "explaintext": 1, "redirects": 1,
                               "titles": data["title"], "format": "json", "formatversion": 2})
    pages = (d.get("query") or {}).get("pages") or []
    if not pages or pages[0].get("missing"):
        raise ActionError(f"No existe el artículo '{data['title']}' en {lang}.wikipedia.org")
    text = pages[0].get("extract") or ""
    return {"title": pages[0].get("title"), "text": text[:limit], "truncated": len(text) > limit,
            "url": f"https://{lang}.wikipedia.org/wiki/{quote(pages[0].get('title', '').replace(' ', '_'))}"}
