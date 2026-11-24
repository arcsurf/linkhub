"""Banco Mundial (API de datos abiertos, sin API key): países e indicadores económicos y sociales."""

from __future__ import annotations

import re
from typing import Any

from app.sdk import ActionContext, ActionError
from app.sdk.http import require
from app.sdk.public import get_json
from app.sdk.schema import clamp

API = "https://api.worldbank.org/v2"
SERVICE = "Banco Mundial"
# Atajos para los indicadores más pedidos (también se acepta cualquier código del Banco Mundial).
INDICATORS = {
    "population": "SP.POP.TOTL", "gdp": "NY.GDP.MKTP.CD", "gdp_per_capita": "NY.GDP.PCAP.CD",
    "gdp_growth": "NY.GDP.MKTP.KD.ZG", "inflation": "FP.CPI.TOTL.ZG", "unemployment": "SL.UEM.TOTL.ZS",
    "life_expectancy": "SP.DYN.LE00.IN", "poverty": "SI.POV.NAHC", "co2_per_capita": "EN.GHG.CO2.PC.CE.AR5",
    "internet_users": "IT.NET.USER.ZS", "exports_gdp": "NE.EXP.GNFS.ZS", "debt_gdp": "GC.DOD.TOTL.GD.ZS",
}


def _country(data: dict[str, Any]) -> str:
    code = str(data.get("country") or "").strip().upper()
    if not re.fullmatch(r"[A-Z0-9]{2,3}", code):
        raise ActionError("country debe ser un código ISO de 2 o 3 letras (AR, ARG, UY…); usá search_countries")
    return code


def _rows(res: Any) -> list[dict[str, Any]]:
    if isinstance(res, list) and res and isinstance(res[0], dict) and res[0].get("message"):
        raise ActionError(f"Banco Mundial: {res[0]['message'][0].get('value')}")
    return res[1] if isinstance(res, list) and len(res) > 1 and res[1] else []


def _c(c: dict[str, Any]) -> dict[str, Any]:
    return {"code": c.get("iso2Code"), "code3": c.get("id"), "name": c.get("name"),
            "capital": c.get("capitalCity") or None, "region": (c.get("region") or {}).get("value", "").strip(),
            "income_level": (c.get("incomeLevel") or {}).get("value"),
            "latitude": c.get("latitude") or None, "longitude": c.get("longitude") or None}


async def get_country(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    rows = _rows(await get_json(ctx, f"{API}/country/{_country(data)}", SERVICE, params={"format": "json"}, ttl=86400))
    if not rows:
        raise ActionError("No existe ese país")
    return _c(rows[0])


async def search_countries(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    require(data, "query")
    rows = _rows(await get_json(ctx, f"{API}/country", SERVICE, params={"format": "json", "per_page": 400}, ttl=86400))
    q = str(data["query"]).lower()
    return {"countries": [_c(c) for c in rows if (c.get("region") or {}).get("id") != "NA"
                          and (q in c.get("name", "").lower() or q == c.get("iso2Code", "").lower()
                               or q == c.get("id", "").lower())][:20]}


async def get_indicator(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    require(data, "indicator")
    code = INDICATORS.get(str(data["indicator"]).lower(), str(data["indicator"]))
    if not re.fullmatch(r"[A-Za-z0-9._]+", code):
        raise ActionError("indicator inválido")
    years = clamp(data.get("years"), 5, 1, 60)
    res = await get_json(ctx, f"{API}/country/{_country(data)}/indicator/{code}", SERVICE, ttl=86400,
                         params={"format": "json", "mrnev": years})
    rows = _rows(res)
    if not rows:
        raise ActionError(f"Sin datos de {code} para ese país")
    return {"indicator": rows[0]["indicator"]["value"], "code": code, "country": rows[0]["country"]["value"],
            "values": [{"year": r["date"], "value": r["value"]} for r in rows]}
