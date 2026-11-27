"""Composio (opcional): conectar apps con las apps OAuth ya aprobadas de Composio, sin registrar una propia.

Los tokens quedan en Composio; LinkHub guarda solo el id de la cuenta conectada y ejecuta los pedidos a la API del
proveedor a través del proxy de Composio, que agrega la autenticación.
"""

from typing import Any

import httpx

from app.sdk import AppField, Provider

API = "https://backend.composio.dev/api/v3.1"


async def _verify(http: httpx.AsyncClient, fields: dict[str, Any]) -> tuple[str, str]:
    resp = await http.get(f"{API}/auth_configs", params={"limit": 1}, headers={"x-api-key": fields.get("api_key", "")})
    if resp.is_success:
        return "ok", "API key de Composio válida"
    if resp.status_code in (401, 403):
        return "fail", "Composio rechazó la API key"
    return "warn", f"Composio respondió {resp.status_code}: {resp.text[:200]}"


PROVIDER = Provider(
    id="composio",
    name="Composio",
    developer_portal="https://platform.composio.dev",
    kind="app_key",
    fields=[AppField("api_key", "API key del proyecto", help="composio.dev → Settings → Project Settings → API Keys")],
    verify=_verify,
    setup_steps=[
        "Creá una cuenta en composio.dev y un proyecto.",
        "Settings → Project Settings → API Keys: generá una API key y pegala acá.",
        "Después, en cada proveedor (Google, Microsoft, LinkedIn…) elegí 'Composio' como modo de conexión.",
        "Con Composio los tokens quedan en sus servidores (no en tu VM) y rigen sus límites y precios.",
    ],
)
