"""X (Twitter) API v2."""

from __future__ import annotations

import re
from typing import Any

from app.sdk import ActionContext, ActionError
from app.sdk.http import call, require

API = "https://api.x.com/2"
SERVICE = "X"
MAX_CHARS = 280


_URL = re.compile(r"https?://\S+", re.I)
# Rangos que X cuenta con peso 1 (twitter-text v3); el resto (CJK, emoji…) pesa 2.
_LIGHT = ((0, 4351), (8192, 8205), (8208, 8223), (8242, 8247))


def _weighted_len(text: str) -> int:
    """Conteo de X: cada URL vale 23 (t.co) esté donde esté (también tras un salto de línea), CJK/emoji = 2."""
    urls = _URL.findall(text)
    rest = _URL.sub("", text)
    total = 23 * len(urls)
    for ch in rest:
        cp = ord(ch)
        total += 1 if any(lo <= cp <= hi for lo, hi in _LIGHT) else 2
    return total


async def get_me(ctx: ActionContext, _: dict[str, Any]) -> dict[str, Any]:
    res = await call(ctx, "GET", f"{API}/users/me", SERVICE,
                     params={"user.fields": "username,name,public_metrics,verified_type"})
    return res.get("data", {})


async def create_post(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    require(data, "text")
    text = str(data["text"])
    if not data.get("allow_long") and _weighted_len(text) > MAX_CHARS:
        raise ActionError(f"El texto ocupa ~{_weighted_len(text)} caracteres; X admite {MAX_CHARS} "
                          "(allow_long=true si tu cuenta es Premium)")
    body: dict[str, Any] = {"text": text}
    if data.get("reply_to_id"):
        body["reply"] = {"in_reply_to_tweet_id": data["reply_to_id"]}
    if data.get("quote_id"):
        body["quote_tweet_id"] = data["quote_id"]
    res = await call(ctx, "POST", f"{API}/tweets", SERVICE, json=body)
    post = res.get("data", {})
    username = ctx.credentials.get("username") or "i"
    return {"post_id": post.get("id"), "text": post.get("text"),
            "url": f"https://x.com/{username}/status/{post.get('id')}" if post.get("id") else None}


async def delete_post(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    require(data, "post_id")
    res = await call(ctx, "DELETE", f"{API}/tweets/{data['post_id']}", SERVICE)
    return {"deleted": bool(res.get("data", {}).get("deleted")), "post_id": data["post_id"]}


async def describe_account(ctx: ActionContext) -> str | None:
    me = await get_me(ctx, {})
    if me.get("username") and not ctx.credentials.get("username"):
        ctx.save_credentials({**ctx.credentials, "username": me["username"]})
    return f"@{me.get('username')}"
