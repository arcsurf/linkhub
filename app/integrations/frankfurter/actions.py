"""Frankfurter: tipos de cambio de referencia del Banco Central Europeo (sin API key)."""

from __future__ import annotations

import re
from typing import Any

from app.sdk import ActionContext, ActionError
from app.sdk.http import require
from app.sdk.public import get_json

API = "https://api.frankfurter.dev/v1"
SERVICE = "Frankfurter"


def _code(value: Any, field: str) -> str:
    code = str(value or "").upper().strip()
    if not re.fullmatch(r"[A-Z]{3}", code):
        raise ActionError(f"{field} debe ser un código ISO de 3 letras (USD, EUR, BRL…)")
    return code


def _symbols(data: dict[str, Any]) -> dict[str, str]:
    syms = data.get("symbols")
    if not syms:
        return {}
    items = syms if isinstance(syms, list) else str(syms).split(",")
    return {"symbols": ",".join(_code(s, "symbols") for s in items)}


async def latest_rates(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    params = {"base": _code(data.get("base") or "USD", "base"), **_symbols(data)}
    return await get_json(ctx, f"{API}/latest", SERVICE, params=params, ttl=900)


async def convert(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    require(data, "amount", "from", "to")
    src, dst = _code(data["from"], "from"), _code(data["to"], "to")
    path = data.get("date") or "latest"
    if path != "latest" and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(path)):
        raise ActionError("date debe ser AAAA-MM-DD")
    res = await get_json(ctx, f"{API}/{path}", SERVICE, params={"base": src, "symbols": dst}, ttl=900)
    rate = (res.get("rates") or {}).get(dst)
    if rate is None:
        raise ActionError(f"No hay cotización {src}→{dst} (el BCE no publica esa moneda)")
    return {"from": src, "to": dst, "amount": float(data["amount"]), "rate": rate,
            "result": round(float(data["amount"]) * rate, 4), "date": res.get("date")}


async def historical(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    require(data, "start_date")
    span = f"{data['start_date']}..{data.get('end_date') or ''}"
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}\.\.(\d{4}-\d{2}-\d{2})?", span):
        raise ActionError("start_date y end_date deben ser AAAA-MM-DD")
    params = {"base": _code(data.get("base") or "USD", "base"), **_symbols(data)}
    return await get_json(ctx, f"{API}/{span}", SERVICE, params=params, ttl=3600)


async def currencies(ctx: ActionContext, _: dict[str, Any]) -> dict[str, Any]:
    return {"currencies": await get_json(ctx, f"{API}/currencies", SERVICE, ttl=86400)}
