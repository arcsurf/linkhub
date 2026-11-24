"""OpenStreetMap Nominatim: geocodificación. Política de uso: máximo 1 pedido por segundo."""

from __future__ import annotations

import asyncio
import time
from typing import Any

from app.sdk import ActionContext
from app.sdk.http import require
from app.sdk.public import get_json
from app.sdk.schema import clamp

API = "https://nominatim.openstreetmap.org"
SERVICE = "OpenStreetMap"
_lock = asyncio.Lock()
_last = 0.0


async def _throttled(ctx: ActionContext, path: str, params: dict[str, Any]) -> Any:
    global _last
    async with _lock:
        wait = 1.0 - (time.monotonic() - _last)
        if wait > 0:
            await asyncio.sleep(wait)
        try:
            return await get_json(ctx, f"{API}{path}", SERVICE, params={**params, "format": "jsonv2"}, ttl=86400,
                                  headers={"Accept-Language": params.pop("_lang", "es")})
        finally:
            _last = time.monotonic()


def _place(p: dict[str, Any]) -> dict[str, Any]:
    return {"name": p.get("display_name"), "latitude": float(p["lat"]), "longitude": float(p["lon"]),
            "type": p.get("type"), "category": p.get("category"), "address": p.get("address"),
            "osm_url": f"https://www.openstreetmap.org/{p.get('osm_type')}/{p.get('osm_id')}"}


async def search(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    require(data, "query")
    res = await _throttled(ctx, "/search", {"q": data["query"], "limit": clamp(data.get("limit"), 5, 1, 20),
                                            "addressdetails": 1, "_lang": data.get("language") or "es"})
    return {"places": [_place(p) for p in res]}


async def reverse(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    require(data, "latitude", "longitude")
    p = await _throttled(ctx, "/reverse", {"lat": data["latitude"], "lon": data["longitude"], "addressdetails": 1,
                                           "_lang": data.get("language") or "es"})
    return _place(p) if p.get("lat") else {"place": None}
