"""Slack (OAuth v2 con token de usuario: LinkHub actúa como vos, no como un bot)."""

from typing import Any

import httpx

from app.sdk import AuthExpired, Provider, token_to_credentials


async def _finalize(http: httpx.AsyncClient, token: dict[str, Any], client_id: str, client_secret: str) -> dict[str, Any]:
    if not token.get("ok", True):
        raise AuthExpired(f"Slack rechazó la autorización: {token.get('error')}")
    user = token.get("authed_user") or {}
    creds = token_to_credentials({**user, "access_token": user.get("access_token") or token.get("access_token")})
    creds.update(team=(token.get("team") or {}).get("name"), user_id=user.get("id"))
    return creds


async def _refresh(http: httpx.AsyncClient, creds: dict[str, Any], client_id: str, client_secret: str) -> dict[str, Any]:
    # Solo aplica si activaste "token rotation" en la app de Slack (si no, los tokens no vencen).
    resp = await http.post("https://slack.com/api/oauth.v2.access", data={
        "grant_type": "refresh_token", "refresh_token": creds.get("refresh_token", ""),
        "client_id": client_id, "client_secret": client_secret})
    data = resp.json()
    if not data.get("ok"):
        raise AuthExpired(f"Slack no renovó el token: {data.get('error')}")
    return {**creds, **{k: v for k, v in token_to_credentials(data).items() if v is not None}}


PROVIDER = Provider(
    id="slack",
    name="Slack",
    authorize_url="https://slack.com/oauth/v2/authorize",
    token_url="https://slack.com/api/oauth.v2.access",
    developer_portal="https://api.slack.com/apps",
    scope_separator=",",
    scope_param="user_scope",
    token_probe_reliable=False,  # valida el código antes que el cliente (verificado con la API real)
    finalize=_finalize,
    refresh=_refresh,
    test_scopes=["users:read"],
    composio_domains=['slack.com'],
    setup_steps=[
        "En api.slack.com/apps tocá 'Create New App' → 'From scratch' y elegí tu workspace.",
        "OAuth & Permissions → Redirect URLs: agregá la redirect URI de abajo (Slack exige HTTPS).",
        "No hace falta configurar scopes a mano: LinkHub los pide como 'User Token Scopes' al conectar.",
        "Basic Information → App Credentials: copiá el Client ID y el Client Secret.",
        "Para usarla en otros workspaces, activá 'Manage Distribution'.",
    ],
)
