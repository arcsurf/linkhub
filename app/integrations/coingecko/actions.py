"""CoinGecko (API pública): precios de criptomonedas. Solo información, no opera."""

from __future__ import annotations

from typing import Any

from app.sdk import ActionContext
from app.sdk.http import require
from app.sdk.public import get_json

API = "https://api.coingecko.com/api/v3"
SERVICE = "CoinGecko"


def _csv(value: Any) -> str:
    items = value if isinstance(value, list) else str(value).split(",")
    return ",".join(str(x).strip().lower() for x in items if str(x).strip())


async def get_prices(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    require(data, "ids")
    res = await get_json(ctx, f"{API}/simple/price", SERVICE, ttl=60, params={
        "ids": _csv(data["ids"]), "vs_currencies": _csv(data.get("vs_currencies") or "usd"),
        "include_24hr_change": "true", "include_market_cap": "true", "include_last_updated_at": "true"})
    return {"prices": res}


async def search_coins(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    require(data, "query")
    res = await get_json(ctx, f"{API}/search", SERVICE, params={"query": data["query"]}, ttl=3600)
    return {"coins": [{"id": c.get("id"), "name": c.get("name"), "symbol": c.get("symbol"),
                       "market_cap_rank": c.get("market_cap_rank")} for c in res.get("coins", [])[:15]]}
