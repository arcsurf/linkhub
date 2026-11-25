"""Google Analytics 4 (Admin API para listar propiedades, Data API para reportes)."""

from __future__ import annotations

import re
from typing import Any

from app.sdk import ActionContext, ActionError
from app.sdk.http import call, require
from app.sdk.schema import clamp

ADMIN = "https://analyticsadmin.googleapis.com/v1beta"
DATA = "https://analyticsdata.googleapis.com/v1beta"
SERVICE = "Google Analytics"


async def list_properties(ctx: ActionContext, _: dict[str, Any]) -> dict[str, Any]:
    res = await call(ctx, "GET", f"{ADMIN}/accountSummaries", SERVICE, params={"pageSize": 200})
    out = []
    for acc in res.get("accountSummaries", []):
        for p in acc.get("propertySummaries", []):
            out.append({"property_id": p.get("property", "").split("/")[-1], "name": p.get("displayName"),
                        "account": acc.get("displayName")})
    return {"properties": out}


def _list(value: Any) -> list[str]:
    items = value if isinstance(value, list) else str(value or "").split(",")
    return [x.strip() for x in items if str(x).strip()]


async def run_report(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    require(data, "property_id")
    pid = str(data["property_id"]).removeprefix("properties/")
    if not re.fullmatch(r"\d+", pid):
        raise ActionError("property_id debe ser el número de la propiedad (ver list_properties)")
    metrics = _list(data.get("metrics")) or ["activeUsers", "sessions"]
    dims = _list(data.get("dimensions"))
    body: dict[str, Any] = {
        "dateRanges": [{"startDate": data.get("start_date") or "28daysAgo", "endDate": data.get("end_date") or "yesterday"}],
        "metrics": [{"name": m} for m in metrics], "dimensions": [{"name": d} for d in dims],
        "limit": clamp(data.get("limit"), 25, 1, 10000)}
    if dims:
        body["orderBys"] = [{"metric": {"metricName": metrics[0]}, "desc": True}]
    res = await call(ctx, "POST", f"{DATA}/properties/{pid}:runReport", SERVICE, json=body)
    rows = [{**{d: r["dimensionValues"][i]["value"] for i, d in enumerate(dims)},
             **{m: r["metricValues"][i]["value"] for i, m in enumerate(metrics)}} for r in res.get("rows", [])]
    return {"rows": rows, "row_count": res.get("rowCount", 0)}
