"""Trello REST API (key de la app + token del usuario)."""

from __future__ import annotations

from typing import Any

from app.sdk import ActionContext, raise_for_api
from app.sdk.http import require
from app.sdk.schema import clamp

API = "https://api.trello.com/1"
SERVICE = "Trello"


async def _t(ctx: ActionContext, method: str, path: str, params: dict[str, Any] | None = None, **kw: Any) -> Any:
    auth = {"key": ctx.app.get("client_id", ""), "token": ctx.credentials["access_token"]}
    resp = await ctx.http.request(method, f"{API}{path}", params={**(params or {}), **auth},
                                  headers={"Accept": "application/json"}, **kw)
    raise_for_api(resp, SERVICE)
    return resp.json() if resp.content else {}


async def list_boards(ctx: ActionContext, _: dict[str, Any]) -> dict[str, Any]:
    res = await _t(ctx, "GET", "/members/me/boards", {"filter": "open", "fields": "name,url,desc"})
    return {"boards": [{"id": b["id"], "name": b.get("name"), "url": b.get("url")} for b in res]}


async def list_lists(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    require(data, "board_id")
    res = await _t(ctx, "GET", f"/boards/{data['board_id']}/lists", {"filter": "open", "fields": "name"})
    return {"lists": [{"id": li["id"], "name": li.get("name")} for li in res]}


async def list_cards(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    if data.get("list_id"):
        path = f"/lists/{data['list_id']}/cards"
    else:
        require(data, "board_id")
        path = f"/boards/{data['board_id']}/cards"
    res = await _t(ctx, "GET", path, {"fields": "name,desc,due,dueComplete,idList,url,labels"})
    limit = clamp(data.get("limit"), 50, 1, 500)
    return {"cards": [{"id": c["id"], "name": c.get("name"), "desc": (c.get("desc") or "")[:500], "due": c.get("due"),
                       "done": c.get("dueComplete"), "list_id": c.get("idList"), "url": c.get("url"),
                       "labels": [lb.get("name") or lb.get("color") for lb in c.get("labels", [])]} for c in res[:limit]]}


async def create_card(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    require(data, "list_id", "name")
    params = {"idList": data["list_id"], "name": data["name"], "pos": "top" if data.get("top") else "bottom"}
    if data.get("desc"):
        params["desc"] = data["desc"]
    if data.get("due"):
        params["due"] = data["due"]
    c = await _t(ctx, "POST", "/cards", params)
    return {"id": c.get("id"), "url": c.get("url")}


async def move_card(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    require(data, "card_id", "list_id")
    c = await _t(ctx, "PUT", f"/cards/{data['card_id']}", {"idList": data["list_id"]})
    return {"id": c.get("id"), "list_id": c.get("idList"), "url": c.get("url")}


async def add_comment(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    require(data, "card_id", "text")
    a = await _t(ctx, "POST", f"/cards/{data['card_id']}/actions/comments", {"text": data["text"]})
    return {"comment_id": a.get("id")}


async def describe_account(ctx: ActionContext) -> str | None:
    me = await _t(ctx, "GET", "/members/me", {"fields": "username,fullName"})
    return f"@{me.get('username')}"
