"""Composio (opcional): conectar apps con las apps OAuth ya aprobadas de Composio, sin registrar una propia.

Los tokens quedan en Composio; LinkHub guarda solo el id de la cuenta conectada y ejecuta los pedidos a la API del
proveedor a través del proxy de Composio, que agrega la autenticación.
"""

from typing import Any

import httpx

from app.sdk import AppField, Provider

API = "https://backend.composio.dev/api/v3.1"


WRONG_KEY_TYPES = {
    "ck_": "Es una consumer key (ck_…) de Composio Connect/MCP. LinkHub necesita la API key del proyecto (ak_…): "
           "platform.composio.dev → tu proyecto → Settings → API Keys.",
    "uak_": "Es una user API key (uak_…). LinkHub necesita la API key del proyecto (ak_…): "
            "platform.composio.dev → tu proyecto → Settings → API Keys.",
}


async def _verify(http: httpx.AsyncClient, fields: dict[str, Any]) -> tuple[str, str]:
    key = (fields.get("api_key") or "").strip()
    for prefix, msg in WRONG_KEY_TYPES.items():
        if key.startswith(prefix):
            return "fail", msg
    resp = await http.get(f"{API}/auth_configs", params={"limit": 1}, headers={"x-api-key": key})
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
    fields=[AppField("api_key", "API key del proyecto", help="platform.composio.dev → tu proyecto → Settings → API Keys. Empieza con ak_ (no la consumer key ck_ de Connect/MCP)", placeholder="ak_…")],
    verify=_verify,
    setup_steps=[
        "Creá una cuenta en composio.dev y un proyecto.",
        "En platform.composio.dev, Settings del proyecto → API Keys: copiá la API key del proyecto (empieza con ak_) y pegala acá. La consumer key (ck_…) de Composio Connect no sirve para esto.",
        "Después, en cada proveedor (Google, Microsoft, LinkedIn…) elegí 'Composio' como modo de conexión.",
        "Con Composio los tokens quedan en sus servidores (no en tu VM) y rigen sus límites y precios.",
    ],
)
