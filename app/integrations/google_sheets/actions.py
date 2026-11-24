"""Google Sheets API v4."""

from __future__ import annotations

from typing import Any
from urllib.parse import quote

from app.sdk import ActionContext, ActionError
from app.sdk.http import call, require

API = "https://sheets.googleapis.com/v4/spreadsheets"
SERVICE = "Google Sheets"


def _values(data: dict[str, Any]) -> list[list[Any]]:
    values = data.get("values")
    if not isinstance(values, list) or not values or not all(isinstance(r, list) for r in values):
        raise ActionError("values debe ser una lista de filas, p. ej. [[\"a\", 1], [\"b\", 2]]")
    return values


def _input_option(data: dict[str, Any]) -> str:
    return "RAW" if data.get("raw") else "USER_ENTERED"


async def get_spreadsheet(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    require(data, "spreadsheet_id")
    res = await call(ctx, "GET", f"{API}/{data['spreadsheet_id']}", SERVICE,
                     params={"fields": "spreadsheetId,properties.title,spreadsheetUrl,"
                                       "sheets.properties(sheetId,title,gridProperties)"})
    return {"spreadsheet_id": res.get("spreadsheetId"), "title": (res.get("properties") or {}).get("title"),
            "url": res.get("spreadsheetUrl"),
            "sheets": [s["properties"] for s in res.get("sheets", [])]}


async def get_values(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    require(data, "spreadsheet_id", "range")
    res = await call(ctx, "GET", f"{API}/{data['spreadsheet_id']}/values/{quote(data['range'], safe='')}", SERVICE,
                     params={"valueRenderOption": data.get("render") or "FORMATTED_VALUE"})
    return {"range": res.get("range"), "values": res.get("values", [])}


async def append_rows(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    require(data, "spreadsheet_id", "range")
    res = await call(ctx, "POST", f"{API}/{data['spreadsheet_id']}/values/{quote(data['range'], safe='')}:append",
                     SERVICE, params={"valueInputOption": _input_option(data), "insertDataOption": "INSERT_ROWS"},
                     json={"values": _values(data)})
    up = res.get("updates", {})
    return {"updated_range": up.get("updatedRange"), "updated_rows": up.get("updatedRows")}


async def update_values(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    require(data, "spreadsheet_id", "range")
    res = await call(ctx, "PUT", f"{API}/{data['spreadsheet_id']}/values/{quote(data['range'], safe='')}", SERVICE,
                     params={"valueInputOption": _input_option(data)}, json={"values": _values(data)})
    return {"updated_range": res.get("updatedRange"), "updated_cells": res.get("updatedCells")}


async def create_spreadsheet(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    require(data, "title")
    body: dict[str, Any] = {"properties": {"title": data["title"]}}
    if data.get("sheet_titles"):
        body["sheets"] = [{"properties": {"title": t}} for t in data["sheet_titles"]]
    res = await call(ctx, "POST", API, SERVICE, json=body)
    return {"spreadsheet_id": res.get("spreadsheetId"), "url": res.get("spreadsheetUrl")}
