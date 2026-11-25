"""Google Search Console (Search Analytics)."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any
from urllib.parse import quote

from app.sdk import ActionContext, ActionError
from app.sdk.http import call, require
from app.sdk.schema import clamp

API = "https://www.googleapis.com/webmasters/v3"
SERVICE = "Search Console"
DIMENSIONS = {"query", "page", "country", "device", "date", "searchAppearance"}


async def list_sites(ctx: ActionContext, _: dict[str, Any]) -> dict[str, Any]:
    res = await call(ctx, "GET", f"{API}/sites", SERVICE)
    return {"sites": [{"site_url": s.get("siteUrl"), "permission": s.get("permissionLevel")}
                      for s in res.get("siteEntry", [])]}


async def query_performance(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    require(data, "site_url")
    end = data.get("end_date") or (date.today() - timedelta(days=2)).isoformat()
    start = data.get("start_date") or (date.fromisoformat(end) - timedelta(days=27)).isoformat()
    dims = data.get("dimensions") or ["query"]
    bad = set(dims) - DIMENSIONS
    if bad:
        raise ActionError(f"Dimensiones inválidas: {sorted(bad)}; válidas: {sorted(DIMENSIONS)}")
    res = await call(ctx, "POST", f"{API}/sites/{quote(data['site_url'], safe='')}/searchAnalytics/query", SERVICE,
                     json={"startDate": start, "endDate": end, "dimensions": dims,
                           "rowLimit": clamp(data.get("limit"), 25, 1, 1000)})
    return {"start_date": start, "end_date": end, "dimensions": dims,
            "rows": [{"keys": r.get("keys"), "clicks": r.get("clicks"), "impressions": r.get("impressions"),
                      "ctr": round(r.get("ctr", 0), 4), "position": round(r.get("position", 0), 1)}
                     for r in res.get("rows", [])]}
