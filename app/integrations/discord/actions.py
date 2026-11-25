"""Discord: tu usuario y servidores (token OAuth) y canales/mensajes con el bot de la app."""

from __future__ import annotations

from typing import Any

from app.providers.discord.provider import API
from app.sdk import ActionContext, ActionError, raise_for_api
from app.sdk.http import call, require
from app.sdk.schema import clamp

SERVICE = "Discord"


async def _bot(ctx: ActionContext, method: str, path: str, **kw: Any) -> Any:
    tok = ctx.app.get("bot_token")
    if not tok:
        raise ActionError("Falta el token del bot: configuralo en Configuración → Discord")
    resp = await ctx.http.request(method, f"{API}{path}", headers={"Authorization": f"Bot {tok}"}, **kw)
    if resp.status_code == 403:
        raise ActionError("El bot no tiene permiso en ese canal o servidor (¿lo agregaste al servidor?)",
                          status=403, details=resp.text[:300])
    raise_for_api(resp, "Discord (bot)")
    return resp.json() if resp.content else {}


def _guild(ctx: ActionContext, data: dict[str, Any]) -> str:
    gid = data.get("guild_id") or ctx.credentials.get("guild_id")
    if not gid:
        raise ActionError("Pasá guild_id (ver list_guilds) o conectá Discord eligiendo un servidor")
    return str(gid)


async def get_me(ctx: ActionContext, _: dict[str, Any]) -> dict[str, Any]:
    me = await call(ctx, "GET", f"{API}/users/@me", SERVICE)
    return {"id": me.get("id"), "username": me.get("username"), "global_name": me.get("global_name"),
            "bot_server": {"id": ctx.credentials.get("guild_id"), "name": ctx.credentials.get("guild_name")}}


async def list_guilds(ctx: ActionContext, _: dict[str, Any]) -> dict[str, Any]:
    res = await call(ctx, "GET", f"{API}/users/@me/guilds", SERVICE)
    return {"guilds": [{"id": g["id"], "name": g.get("name"), "owner": g.get("owner")} for g in res]}


async def list_channels(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    res = await _bot(ctx, "GET", f"/guilds/{_guild(ctx, data)}/channels")
    kinds = {0: "texto", 2: "voz", 4: "categoría", 5: "anuncios", 15: "foro"}
    return {"channels": [{"id": c["id"], "name": c.get("name"), "type": kinds.get(c.get("type"), c.get("type"))}
                         for c in res if c.get("type") in (0, 5, 15)]}


async def send_message(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    require(data, "channel_id", "content")
    if len(str(data["content"])) > 2000:
        raise ActionError("Discord admite hasta 2000 caracteres por mensaje")
    body: dict[str, Any] = {"content": data["content"], "allowed_mentions": {"parse": []}}
    if data.get("reply_to_message_id"):
        body["message_reference"] = {"message_id": data["reply_to_message_id"]}
    m = await _bot(ctx, "POST", f"/channels/{data['channel_id']}/messages", json=body)
    gid = ctx.credentials.get("guild_id") or "@me"
    return {"message_id": m.get("id"), "url": f"https://discord.com/channels/{gid}/{data['channel_id']}/{m.get('id')}"}


async def read_messages(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    require(data, "channel_id")
    res = await _bot(ctx, "GET", f"/channels/{data['channel_id']}/messages",
                     params={"limit": clamp(data.get("limit"), 20, 1, 100)})
    return {"messages": [{"id": m["id"], "author": (m.get("author") or {}).get("username"), "content": m.get("content"),
                          "timestamp": m.get("timestamp")} for m in res],
            "note": "Si content viene vacío, activá 'Message Content Intent' en la configuración del bot."}


async def describe_account(ctx: ActionContext) -> str | None:
    me = await get_me(ctx, {})
    srv = ctx.credentials.get("guild_name")
    return f"{me.get('global_name') or me.get('username')}" + (f" · bot en {srv}" if srv else "")
