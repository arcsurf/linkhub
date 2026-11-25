"""Slack Web API con token de usuario."""

from __future__ import annotations

from typing import Any

from app.sdk import ActionContext, ActionError, AuthExpired
from app.sdk.http import call, require
from app.sdk.schema import clamp

API = "https://slack.com/api"
SERVICE = "Slack"
AUTH_ERRORS = {"invalid_auth", "token_revoked", "token_expired", "not_authed", "account_inactive"}


async def _s(ctx: ActionContext, method: str, endpoint: str, **kw: Any) -> dict[str, Any]:
    res = await call(ctx, method, f"{API}/{endpoint}", SERVICE, **kw)
    if not res.get("ok"):
        err = res.get("error", "desconocido")
        if err in AUTH_ERRORS:
            raise AuthExpired(f"Slack: {err}; reconectá la cuenta")
        raise ActionError(f"Slack respondió error: {err}", details=res.get("response_metadata"))
    return res


async def list_channels(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    res = await _s(ctx, "GET", "conversations.list", params={
        "types": "public_channel,private_channel", "exclude_archived": "true",
        "limit": clamp(data.get("limit"), 100, 1, 1000)})
    return {"channels": [{"id": c["id"], "name": c.get("name"), "is_private": c.get("is_private"),
                          "is_member": c.get("is_member"), "members": c.get("num_members")}
                         for c in res.get("channels", [])]}


async def read_history(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    require(data, "channel")
    res = await _s(ctx, "GET", "conversations.history",
                   params={"channel": data["channel"], "limit": clamp(data.get("limit"), 20, 1, 200)})
    return {"messages": [{"ts": m.get("ts"), "user": m.get("user"), "text": m.get("text"),
                          "replies": m.get("reply_count", 0)} for m in res.get("messages", [])]}


async def send_message(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    require(data, "channel", "text")
    body = {"channel": data["channel"], "text": data["text"]}
    if data.get("thread_ts"):
        body["thread_ts"] = data["thread_ts"]
    res = await _s(ctx, "POST", "chat.postMessage", json=body)
    link = await _s(ctx, "GET", "chat.getPermalink", params={"channel": res["channel"], "message_ts": res["ts"]})
    return {"channel": res.get("channel"), "ts": res.get("ts"), "permalink": link.get("permalink")}


async def search_messages(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    require(data, "query")
    res = await _s(ctx, "GET", "search.messages", params={"query": data["query"],
                                                         "count": clamp(data.get("limit"), 20, 1, 100)})
    return {"messages": [{"channel": (m.get("channel") or {}).get("name"), "user": m.get("username"),
                          "text": m.get("text"), "ts": m.get("ts"), "permalink": m.get("permalink")}
                         for m in (res.get("messages") or {}).get("matches", [])]}


async def describe_account(ctx: ActionContext) -> str | None:
    me = await _s(ctx, "GET", "auth.test")
    return f"{me.get('user')} · {me.get('team')}"
