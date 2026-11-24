"""Bluesky: perfiles y posts públicos (AppView pública, sin login)."""

from __future__ import annotations

from typing import Any

from app.sdk import ActionContext
from app.sdk.http import require
from app.sdk.public import get_json
from app.sdk.schema import clamp

API = "https://public.api.bsky.app/xrpc"
SERVICE = "Bluesky"


def _actor(data: dict[str, Any]) -> str:
    return str(data.get("handle") or "").strip().lstrip("@")


async def get_profile(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    require(data, "handle")
    p = await get_json(ctx, f"{API}/app.bsky.actor.getProfile", SERVICE, params={"actor": _actor(data)})
    return {"handle": p.get("handle"), "display_name": p.get("displayName"), "description": p.get("description"),
            "followers": p.get("followersCount"), "following": p.get("followsCount"), "posts": p.get("postsCount"),
            "avatar": p.get("avatar"), "url": f"https://bsky.app/profile/{p.get('handle')}"}


async def get_author_feed(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    require(data, "handle")
    res = await get_json(ctx, f"{API}/app.bsky.feed.getAuthorFeed", SERVICE, ttl=120, params={
        "actor": _actor(data), "limit": clamp(data.get("limit"), 20, 1, 100), "filter": "posts_no_replies"})
    posts = []
    for item in res.get("feed", []):
        p = item.get("post") or {}
        rkey = (p.get("uri") or "").rsplit("/", 1)[-1]
        handle = (p.get("author") or {}).get("handle")
        posts.append({"text": (p.get("record") or {}).get("text"), "created_at": (p.get("record") or {}).get("createdAt"),
                      "likes": p.get("likeCount"), "reposts": p.get("repostCount"), "replies": p.get("replyCount"),
                      "author": handle, "is_repost": "reason" in item,
                      "url": f"https://bsky.app/profile/{handle}/post/{rkey}" if rkey else None})
    return {"posts": posts}
