"""Reddit (API OAuth en oauth.reddit.com)."""

from __future__ import annotations

from typing import Any

from app.sdk import ActionContext, ActionError
from app.sdk.http import call, require
from app.sdk.schema import clamp

API = "https://oauth.reddit.com"
SERVICE = "Reddit"
# Reddit exige un User-Agent descriptivo y único por app.
UA = {"User-Agent": "web:linkhub:v2.0 (self-hosted integration hub)"}


async def _get(ctx: ActionContext, path: str, **kw: Any) -> Any:
    return await call(ctx, "GET", f"{API}{path}", SERVICE, headers=UA, **kw)


async def get_me(ctx: ActionContext, _: dict[str, Any]) -> dict[str, Any]:
    me = await _get(ctx, "/api/v1/me")
    return {"name": me.get("name"), "id": me.get("id"), "link_karma": me.get("link_karma"),
            "comment_karma": me.get("comment_karma"), "created_utc": me.get("created_utc")}


async def submit_post(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    require(data, "subreddit", "title")
    if data.get("text") and data.get("url"):
        raise ActionError("Pasá text (post de texto) o url (post de link), no los dos")
    form = {"sr": str(data["subreddit"]).removeprefix("r/"), "title": data["title"], "api_type": "json",
            "kind": "link" if data.get("url") else "self", "resubmit": "true",
            "nsfw": str(bool(data.get("nsfw"))).lower(), "spoiler": str(bool(data.get("spoiler"))).lower(),
            "sendreplies": str(data.get("send_replies", True)).lower()}
    if data.get("url"):
        form["url"] = data["url"]
    else:
        form["text"] = data.get("text") or ""
    if data.get("flair_id"):
        form["flair_id"] = data["flair_id"]
    res = await call(ctx, "POST", f"{API}/api/submit", SERVICE, headers=UA, data=form)
    j = res.get("json", {})
    if j.get("errors"):
        raise ActionError(f"Reddit rechazó el post: {j['errors']}", details=j["errors"])
    d = j.get("data", {})
    return {"id": d.get("id"), "fullname": d.get("name"), "url": d.get("url")}


async def list_my_posts(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    me = await _get(ctx, "/api/v1/me")
    res = await _get(ctx, f"/user/{me['name']}/submitted",
                     params={"limit": clamp(data.get("limit"), 25, 1, 100), "sort": data.get("sort") or "new"})
    posts = [c["data"] for c in res.get("data", {}).get("children", [])]
    return {"posts": [{"id": p.get("id"), "fullname": p.get("name"), "title": p.get("title"),
                       "subreddit": p.get("subreddit"), "score": p.get("score"), "num_comments": p.get("num_comments"),
                       "url": f"https://www.reddit.com{p.get('permalink', '')}"} for p in posts]}


async def delete_post(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    require(data, "fullname")
    if not str(data["fullname"]).startswith("t3_"):
        raise ActionError("fullname debe ser el id completo del post: t3_<id>")
    await call(ctx, "POST", f"{API}/api/del", SERVICE, headers=UA, data={"id": data["fullname"]})
    return {"deleted": True, "fullname": data["fullname"]}


async def describe_account(ctx: ActionContext) -> str | None:
    me = await get_me(ctx, {})
    return f"u/{me['name']}"
