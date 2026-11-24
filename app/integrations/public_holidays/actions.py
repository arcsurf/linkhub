"""Feriados nacionales de más de 100 países (Nager.Date, sin API key)."""

from __future__ import annotations

import re
from datetime import date
from typing import Any

from app.sdk import ActionContext, ActionError
from app.sdk.public import get_json

API = "https://date.nager.at/api/v3"
SERVICE = "Nager.Date"


def _country(data: dict[str, Any]) -> str:
    c = str(data.get("country") or "AR").upper()
    if not re.fullmatch(r"[A-Z]{2}", c):
        raise ActionError("country debe ser un código ISO de 2 letras (AR, UY, ES…)")
    return c


def _holiday(h: dict[str, Any]) -> dict[str, Any]:
    return {"date": h.get("date"), "name": h.get("localName"), "name_en": h.get("name"),
            "global": h.get("global"), "types": h.get("types", [])}


async def list_holidays(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    year = int(data.get("year") or date.today().year)
    if not 1975 <= year <= 2100:
        raise ActionError("year fuera de rango")
    res = await get_json(ctx, f"{API}/PublicHolidays/{year}/{_country(data)}", SERVICE, ttl=86400)
    return {"country": _country(data), "year": year, "holidays": [_holiday(h) for h in res]}


async def next_holidays(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    res = await get_json(ctx, f"{API}/NextPublicHolidays/{_country(data)}", SERVICE, ttl=3600)
    return {"country": _country(data), "holidays": [_holiday(h) for h in res[:10]]}


async def is_holiday(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    day = str(data.get("date") or date.today().isoformat())
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", day):
        raise ActionError("date debe ser AAAA-MM-DD")
    res = await list_holidays(ctx, {"country": _country(data), "year": int(day[:4])})
    match = [h for h in res["holidays"] if h["date"] == day]
    return {"date": day, "country": res["country"], "is_holiday": bool(match), "holidays": match}
