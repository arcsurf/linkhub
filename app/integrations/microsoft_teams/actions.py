"""Microsoft Teams (Graph): equipos, canales y chats. Requiere cuenta de trabajo o escuela."""

from __future__ import annotations

import html
import re
from typing import Any
from urllib.parse import quote

from app.providers.microsoft.common import graph
from app.sdk import ActionContext
from app.sdk.http import require
from app.sdk.schema import clamp


def _q(v: str) -> str:
    return quote(str(v), safe="")


def _text(body: dict[str, Any] | None) -> str:
    content = (body or {}).get("content") or ""
    if (body or {}).get("contentType") == "html":
        content = html.unescape(re.sub(r"<[^>]+>", " ", content))
    return re.sub(r"\s+", " ", content).strip()


def _msg(m: dict[str, Any]) -> dict[str, Any]:
    sender = ((m.get("from") or {}).get("user") or {}).get("displayName")
    return {"id": m.get("id"), "from": sender, "created": m.get("createdDateTime"), "text": _text(m.get("body"))[:4000],
            "web_url": m.get("webUrl")}


def _body(data: dict[str, Any]) -> dict[str, Any]:
    if data.get("is_html"):
        return {"body": {"contentType": "html", "content": data["text"]}}
    return {"body": {"contentType": "text", "content": data["text"]}}


async def list_teams(ctx: ActionContext, _: dict[str, Any]) -> dict[str, Any]:
    res = await graph(ctx, "GET", "/me/joinedTeams")
    return {"teams": [{"id": t["id"], "name": t.get("displayName"), "description": t.get("description")}
                      for t in res.get("value", [])]}


async def list_channels(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    require(data, "team_id")
    res = await graph(ctx, "GET", f"/teams/{_q(data['team_id'])}/channels")
    return {"channels": [{"id": c["id"], "name": c.get("displayName"), "web_url": c.get("webUrl")}
                         for c in res.get("value", [])]}


async def list_channel_messages(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    require(data, "team_id", "channel_id")
    res = await graph(ctx, "GET", f"/teams/{_q(data['team_id'])}/channels/{_q(data['channel_id'])}/messages",
                      params={"$top": clamp(data.get("limit"), 20, 1, 50)})
    return {"messages": [_msg(m) for m in res.get("value", []) if m.get("messageType") == "message"]}


async def send_channel_message(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    require(data, "team_id", "channel_id", "text")
    m = await graph(ctx, "POST", f"/teams/{_q(data['team_id'])}/channels/{_q(data['channel_id'])}/messages",
                    json=_body(data))
    return _msg(m)


async def list_chats(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    res = await graph(ctx, "GET", "/me/chats", params={"$top": clamp(data.get("limit"), 20, 1, 50),
                                                       "$expand": "members"})
    return {"chats": [{"id": c["id"], "topic": c.get("topic"), "type": c.get("chatType"),
                       "members": [m.get("displayName") for m in c.get("members", [])]} for c in res.get("value", [])]}


async def send_chat_message(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    require(data, "chat_id", "text")
    return _msg(await graph(ctx, "POST", f"/chats/{_q(data['chat_id'])}/messages", json=_body(data)))
