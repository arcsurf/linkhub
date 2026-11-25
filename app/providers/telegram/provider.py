"""Telegram: un bot creado con @BotFather. No hay inicio de sesión: solo el token del bot."""

from typing import Any

import httpx

from app.sdk import AppField, Provider


async def _verify(http: httpx.AsyncClient, fields: dict[str, Any]) -> tuple[str, str]:
    resp = await http.get(f"https://api.telegram.org/bot{fields.get('bot_token', '')}/getMe")
    data = resp.json() if resp.content else {}
    if data.get("ok"):
        return "ok", f"Token válido: bot @{data['result'].get('username')}"
    return "fail", f"Telegram rechazó el token: {data.get('description') or resp.status_code}"


PROVIDER = Provider(
    id="telegram",
    name="Telegram",
    developer_portal="https://t.me/BotFather",
    kind="app_key",
    fields=[AppField("bot_token", "Token del bot", help="Lo da @BotFather al crear el bot", placeholder="123456:ABC…")],
    verify=_verify,
    setup_steps=[
        "En Telegram abrí @BotFather y mandá /newbot; elegí nombre y usuario del bot.",
        "Copiá el token que te da (formato 123456789:ABC…).",
        "Para que el bot pueda escribirte, abrí su chat y mandale /start (o agregalo a un grupo).",
        "Con get_updates LinkHub ve los mensajes recientes al bot y los chat_id para responder.",
    ],
)
