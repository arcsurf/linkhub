"""Telegram Bot API. El token va en la URL: nunca se loguea ni se devuelve."""

from __future__ import annotations

from typing import Any

from app.sdk import ActionContext, ActionError
from app.sdk.http import require
from app.sdk.schema import clamp


async def _tg(ctx: ActionContext, method: str, **body: Any) -> Any:
    tok = ctx.credentials.get("bot_token", "")
    resp = await ctx.http.post(f"https://api.telegram.org/bot{tok}/{method}", json=body)
    data = resp.json() if resp.content else {}
    if not data.get("ok"):
        raise ActionError(f"Telegram: {data.get('description') or resp.status_code}", status=resp.status_code,
                          retryable=resp.status_code == 429)
    return data["result"]


async def get_bot(ctx: ActionContext, _: dict[str, Any]) -> dict[str, Any]:
    me = await _tg(ctx, "getMe")
    return {"id": me.get("id"), "username": me.get("username"), "name": me.get("first_name"),
            "url": f"https://t.me/{me.get('username')}"}


async def get_updates(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    res = await _tg(ctx, "getUpdates", limit=clamp(data.get("limit"), 20, 1, 100), timeout=0)
    out = []
    for u in res:
        m = u.get("message") or u.get("channel_post") or u.get("edited_message") or {}
        chat = m.get("chat") or {}
        if m:
            out.append({"chat_id": chat.get("id"), "chat": chat.get("title") or chat.get("username") or chat.get("first_name"),
                        "chat_type": chat.get("type"), "from": (m.get("from") or {}).get("username"),
                        "text": m.get("text"), "date": m.get("date")})
    return {"messages": out, "note": "Solo muestra mensajes de las últimas 24 h que el bot todavía no procesó."}


async def send_message(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    require(data, "chat_id", "text")
    body: dict[str, Any] = {"chat_id": data["chat_id"], "text": data["text"]}
    if data.get("parse_mode") in ("Markdown", "MarkdownV2", "HTML"):
        body["parse_mode"] = data["parse_mode"]
    if data.get("silent"):
        body["disable_notification"] = True
    m = await _tg(ctx, "sendMessage", **body)
    return {"message_id": m.get("message_id"), "chat_id": (m.get("chat") or {}).get("id")}


async def send_photo(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    require(data, "chat_id", "photo_url")
    if not str(data["photo_url"]).startswith("https://"):
        raise ActionError("photo_url debe ser una URL pública HTTPS")
    m = await _tg(ctx, "sendPhoto", chat_id=data["chat_id"], photo=data["photo_url"], caption=data.get("caption") or "")
    return {"message_id": m.get("message_id")}
