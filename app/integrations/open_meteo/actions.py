"""Open-Meteo: clima y geocodificación (sin API key, uso no comercial)."""

from __future__ import annotations

from typing import Any

from app.sdk import ActionContext, ActionError
from app.sdk.http import require
from app.sdk.public import get_json
from app.sdk.schema import clamp

SERVICE = "Open-Meteo"
# Códigos WMO de estado del tiempo.
WEATHER = {0: "Despejado", 1: "Mayormente despejado", 2: "Parcialmente nublado", 3: "Nublado", 45: "Niebla",
           48: "Niebla con escarcha", 51: "Llovizna leve", 53: "Llovizna", 55: "Llovizna intensa",
           61: "Lluvia leve", 63: "Lluvia", 65: "Lluvia intensa", 66: "Lluvia helada leve", 67: "Lluvia helada",
           71: "Nevada leve", 73: "Nevada", 75: "Nevada intensa", 77: "Granizo fino", 80: "Chaparrones leves",
           81: "Chaparrones", 82: "Chaparrones fuertes", 85: "Chaparrones de nieve", 86: "Chaparrones de nieve fuertes",
           95: "Tormenta", 96: "Tormenta con granizo", 99: "Tormenta fuerte con granizo"}


async def geocode(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    require(data, "name")
    res = await get_json(ctx, "https://geocoding-api.open-meteo.com/v1/search", SERVICE, ttl=86400,
                         params={"name": data["name"], "count": clamp(data.get("count"), 5, 1, 20),
                                 "language": data.get("language") or "es", "format": "json"})
    return {"places": [{"name": r.get("name"), "admin1": r.get("admin1"), "country": r.get("country"),
                        "latitude": r.get("latitude"), "longitude": r.get("longitude"),
                        "timezone": r.get("timezone"), "population": r.get("population")}
                       for r in res.get("results", [])]}


async def get_forecast(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    place = None
    lat, lon = data.get("latitude"), data.get("longitude")
    if lat is None or lon is None:
        if not data.get("place"):
            raise ActionError("Pasá place (nombre de ciudad) o latitude y longitude")
        found = (await geocode(ctx, {"name": data["place"], "count": 1}))["places"]
        if not found:
            raise ActionError(f"No encontré '{data['place']}'")
        place = found[0]
        lat, lon = place["latitude"], place["longitude"]
    d = await get_json(ctx, "https://api.open-meteo.com/v1/forecast", SERVICE, ttl=600, params={
        "latitude": lat, "longitude": lon, "timezone": "auto", "forecast_days": clamp(data.get("days"), 3, 1, 16),
        "current": "temperature_2m,apparent_temperature,relative_humidity_2m,precipitation,weather_code,wind_speed_10m",
        "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_sum,"
                 "precipitation_probability_max,wind_speed_10m_max",
    })
    cur = d.get("current") or {}
    daily = d.get("daily") or {}
    days = []
    for i, day in enumerate(daily.get("time", [])):
        days.append({"date": day, "summary": WEATHER.get(daily["weather_code"][i], "?"),
                     "max_c": daily["temperature_2m_max"][i], "min_c": daily["temperature_2m_min"][i],
                     "precipitation_mm": daily["precipitation_sum"][i],
                     "precipitation_probability": daily["precipitation_probability_max"][i],
                     "wind_max_kmh": daily["wind_speed_10m_max"][i]})
    return {"place": place, "latitude": lat, "longitude": lon, "timezone": d.get("timezone"),
            "current": {"time": cur.get("time"), "summary": WEATHER.get(cur.get("weather_code"), "?"),
                        "temperature_c": cur.get("temperature_2m"), "feels_like_c": cur.get("apparent_temperature"),
                        "humidity": cur.get("relative_humidity_2m"), "precipitation_mm": cur.get("precipitation"),
                        "wind_kmh": cur.get("wind_speed_10m")},
            "daily": days}
