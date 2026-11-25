"""Trello: autorización propia de Atlassian (devuelve el token en el fragmento de la URL). Solo hace falta la API key."""

from typing import Any

import httpx

from app.sdk import Provider


async def _verify(http: httpx.AsyncClient, fields: dict[str, Any]) -> tuple[str, str]:
    key = fields.get("client_id")
    resp = await http.get("https://api.trello.com/1/members/me", params={"key": key})
    text = resp.text.lower()
    if "invalid key" in text:
        return "fail", "Trello no reconoce la API key"
    if resp.status_code in (400, 401) and ("token" in text or "unauthorized" in text):
        return "ok", "Trello reconoce la API key (pide un token de usuario, como se esperaba)"
    return "warn", f"Respuesta no concluyente ({resp.status_code}): {resp.text[:200]}"


PROVIDER = Provider(
    id="trello",
    name="Trello",
    authorize_url="https://trello.com/1/authorize",
    developer_portal="https://trello.com/power-ups/admin",
    kind="token_fragment",
    client_id_label="API key",
    uses_client_secret=False,
    client_id_param="key",
    redirect_param="return_url",
    scope_separator=",",
    base_scopes=["read", "write"],
    extra_authorize_params={"expiration": "never", "name": "LinkHub", "response_type": "token",
                            "callback_method": "fragment"},
    verify=_verify,
    test_scopes=["read"],
    setup_steps=[
        "En trello.com/power-ups/admin creá un Power-Up (sirve para obtener la API key; no hace falta publicarlo).",
        "En la pestaña 'API key' generá la clave y copiala.",
        "En 'Allowed origins' agregá el origen de LinkHub (p. ej. https://casita.linkhub).",
        "Al conectar, Trello te muestra qué permisos pide LinkHub y devuelve el token.",
    ],
)
