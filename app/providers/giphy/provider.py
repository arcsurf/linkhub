"""Giphy: API key de la plataforma (no hay cuentas de usuario)."""

from typing import Any

import httpx

from app.sdk import AppField, Provider


async def _verify(http: httpx.AsyncClient, fields: dict[str, Any]) -> tuple[str, str]:
    resp = await http.get("https://api.giphy.com/v1/gifs/search",
                          params={"api_key": fields.get("api_key", ""), "q": "ok", "limit": 1})
    if resp.is_success:
        return "ok", "API key válida"
    if resp.status_code in (401, 403):
        return "fail", "Giphy rechazó la API key"
    return "warn", f"Giphy respondió {resp.status_code}: {resp.text[:200]}"


PROVIDER = Provider(
    id="giphy",
    name="Giphy",
    developer_portal="https://developers.giphy.com/dashboard/",
    kind="app_key",
    fields=[AppField("api_key", "API key")],
    verify=_verify,
    setup_steps=[
        "En developers.giphy.com/dashboard tocá 'Create an App' → API.",
        "Copiá la API key (las beta tienen un límite de pedidos por hora).",
    ],
)
