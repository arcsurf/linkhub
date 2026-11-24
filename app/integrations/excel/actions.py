"""Excel en OneDrive / SharePoint (Microsoft Graph workbook API)."""

from __future__ import annotations

from typing import Any
from urllib.parse import quote

from app.providers.microsoft.common import graph
from app.sdk import ActionContext, ActionError
from app.sdk.http import require


def _book(data: dict[str, Any]) -> str:
    if data.get("item_id"):
        return f"/me/drive/items/{quote(data['item_id'], safe='')}/workbook"
    if data.get("path"):
        return f"/me/drive/root:/{quote(data['path'].strip('/'), safe='/')}:/workbook"
    raise ActionError("Pasá path (ruta del .xlsx en OneDrive) o item_id")


def _rows(data: dict[str, Any]) -> list[list[Any]]:
    values = data.get("values")
    if not isinstance(values, list) or not values or not all(isinstance(r, list) for r in values):
        raise ActionError("values debe ser una lista de filas, p. ej. [[\"a\", 1], [\"b\", 2]]")
    return values


async def list_worksheets(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    ws = await graph(ctx, "GET", f"{_book(data)}/worksheets")
    tables = await graph(ctx, "GET", f"{_book(data)}/tables")
    return {"worksheets": [{"id": w["id"], "name": w["name"], "visibility": w.get("visibility")}
                           for w in ws.get("value", [])],
            "tables": [{"id": t["id"], "name": t["name"]} for t in tables.get("value", [])]}


async def get_range(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    require(data, "worksheet")
    sheet = quote(data["worksheet"], safe="")
    if data.get("address"):
        addr = str(data["address"]).replace("'", "''")
        r = await graph(ctx, "GET", f"{_book(data)}/worksheets/{sheet}/range(address='{addr}')")
    else:
        r = await graph(ctx, "GET", f"{_book(data)}/worksheets/{sheet}/usedRange(valuesOnly=true)")
    return {"address": r.get("address"), "values": r.get("values", []), "row_count": r.get("rowCount")}


async def update_range(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    require(data, "worksheet", "address")
    sheet = quote(data["worksheet"], safe="")
    addr = str(data["address"]).replace("'", "''")
    r = await graph(ctx, "PATCH", f"{_book(data)}/worksheets/{sheet}/range(address='{addr}')",
                    json={"values": _rows(data)})
    return {"address": r.get("address"), "row_count": r.get("rowCount")}


async def append_rows(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    require(data, "table")
    r = await graph(ctx, "POST", f"{_book(data)}/tables/{quote(data['table'], safe='')}/rows",
                    json={"index": None, "values": _rows(data)})
    return {"appended": len(_rows(data)), "index": r.get("index")}
