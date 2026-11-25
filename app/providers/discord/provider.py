"""Discord: OAuth para identificarte y agregar el bot de tu app a un servidor; el bot publica los mensajes."""

from typing import Any

import httpx

from app.sdk import AppField, Provider, token_to_credentials

API = "https://discord.com/api/v10"
# Ver canales (1024) + enviar mensajes (2048) + leer el historial (65536).
BOT_PERMISSIONS = str(1024 | 2048 | 65536)


async def _finalize(http: httpx.AsyncClient, token: dict[str, Any], client_id: str, client_secret: str) -> dict[str, Any]:
    creds = token_to_credentials(token)
    guild = token.get("guild") or {}
    creds.update(guild_id=guild.get("id"), guild_name=guild.get("name"))
    return creds


async def _verify(http: httpx.AsyncClient, fields: dict[str, Any]) -> tuple[str, str]:
    tok = fields.get("bot_token")
    if not tok:
        return "fail", "Falta el token del bot"
    resp = await http.get(f"{API}/users/@me", headers={"Authorization": f"Bot {tok}"})
    if resp.status_code == 401:
        return "fail", "Discord rechazó el token del bot (Bot → Reset Token y pegá el nuevo)"
    if not resp.is_success:
        return "warn", f"Discord respondió {resp.status_code}: {resp.text[:200]}"
    me = resp.json()
    app_ok = str(me.get("id")) == str(fields.get("client_id") or me.get("id"))
    return ("ok" if app_ok else "warn",
            f"Token del bot válido: {me.get('username')}" + ("" if app_ok else " (no es el bot de este Client ID)"))


PROVIDER = Provider(
    id="discord",
    name="Discord",
    authorize_url="https://discord.com/oauth2/authorize",
    token_url=f"{API}/oauth2/token",
    developer_portal="https://discord.com/developers/applications",
    base_scopes=["identify", "guilds"],
    extra_authorize_params={"permissions": BOT_PERMISSIONS, "prompt": "consent"},
    finalize=_finalize,
    fields=[AppField("bot_token", "Token del bot", help="Bot → Reset Token. Lo usa LinkHub para publicar")],
    verify=_verify,
    test_scopes=["identify"],
    setup_steps=[
        "En discord.com/developers/applications creá una aplicación.",
        "OAuth2 → Redirects: agregá la redirect URI de abajo. Copiá el Client ID y el Client Secret (Reset Secret).",
        "Bot → Reset Token: copiá el token del bot. Para leer el texto de los mensajes activá 'Message Content Intent'.",
        "Al conectar en LinkHub elegís el servidor al que se suma el bot (necesitás permiso de administrar el servidor).",
    ],
)
