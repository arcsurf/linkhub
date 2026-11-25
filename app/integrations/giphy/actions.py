"""Giphy API (con la API key de la plataforma)."""

from __future__ import annotations

from typing import Any

from app.sdk import ActionContext, raise_for_api
from app.sdk.http import require
from app.sdk.schema import clamp

API = "https://api.giphy.com/v1"
SERVICE = "Giphy"


async def _g(ctx: ActionContext, path: str, params: dict[str, Any]) -> Any:
    resp = await ctx.http.get(f"{API}{path}", params={**params, "api_key": ctx.credentials.get("api_key", "")})
    raise_for_api(resp, SERVICE)
    return resp.json()


def _gif(g: dict[str, Any]) -> dict[str, Any]:
    images = g.get("images") or {}
    return {"id": g.get("id"), "title": g.get("title"), "url": g.get("url"),
            "gif": (images.get("original") or {}).get("url"), "mp4": (images.get("original") or {}).get("mp4"),
            "preview": (images.get("fixed_height_small") or {}).get("url"), "rating": g.get("rating")}


async def search(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    require(data, "query")
    kind = "stickers" if data.get("stickers") else "gifs"
    res = await _g(ctx, f"/{kind}/search", {"q": data["query"], "limit": clamp(data.get("limit"), 10, 1, 50),
                                             "rating": data.get("rating") or "g", "lang": data.get("lang") or "es"})
    return {"results": [_gif(g) for g in res.get("data", [])]}


async def trending(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    res = await _g(ctx, "/gifs/trending", {"limit": clamp(data.get("limit"), 10, 1, 50), "rating": data.get("rating") or "g"})
    return {"results": [_gif(g) for g in res.get("data", [])]}


async def random(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    res = await _g(ctx, "/gifs/random", {"tag": data.get("tag") or "", "rating": data.get("rating") or "g"})
    return _gif(res.get("data") or {})
