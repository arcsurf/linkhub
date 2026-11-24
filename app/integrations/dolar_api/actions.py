"""DolarAPI: cotizaciones del dólar y otras monedas en Argentina (oficial, blue, MEP, CCL, tarjeta…)."""

from __future__ import annotations

import re
from typing import Any

from app.sdk import ActionContext, ActionError
from app.sdk.public import get_json

API = "https://dolarapi.com/v1"
SERVICE = "DolarAPI"


def _rate(r: dict[str, Any]) -> dict[str, Any]:
    return {"type": r.get("casa"), "name": r.get("nombre"), "currency": r.get("moneda"), "buy": r.get("compra"),
            "sell": r.get("venta"), "updated_at": r.get("fechaActualizacion")}


async def get_dollar_rates(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    kind = str(data.get("type") or "").lower().strip()
    if kind:
        if not re.fullmatch(r"[a-z]+", kind):
            raise ActionError("type inválido")
        return {"rates": [_rate(await get_json(ctx, f"{API}/dolares/{kind}", SERVICE, ttl=300))]}
    return {"rates": [_rate(r) for r in await get_json(ctx, f"{API}/dolares", SERVICE, ttl=300)]}


async def get_other_currencies(ctx: ActionContext, _: dict[str, Any]) -> dict[str, Any]:
    return {"rates": [_rate(r) for r in await get_json(ctx, f"{API}/cotizaciones", SERVICE, ttl=300)]}
