"""Threads API (Meta): perfil, publicar texto o imagen, y tus posts."""

from __future__ import annotations

import asyncio
from typing import Any

from app.sdk import ActionContext, ActionError
from app.sdk.http import call, require
from app.sdk.schema import clamp

API = "https://graph.threads.net/v1.0"
SERVICE = "Threads"
MAX_CHARS = 500


async def get_profile(ctx: ActionContext, _: dict[str, Any]) -> dict[str, Any]:
    me = await call(ctx, "GET", f"{API}/me", SERVICE,
                    params={"fields": "id,username,name,threads_biography,threads_profile_picture_url"})
    return {"id": me.get("id"), "username": me.get("username"), "name": me.get("name"),
            "bio": me.get("threads_biography"), "url": f"https://www.threads.net/@{me.get('username')}"}


async def create_post(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    text = str(data.get("text") or "")
    if not text and not data.get("image_url"):
        raise ActionError("Pasá text, image_url o ambos")
    if len(text) > MAX_CHARS:
        raise ActionError(f"El texto tiene {len(text)} caracteres; Threads admite {MAX_CHARS}")
    params: dict[str, Any] = {"media_type": "IMAGE" if data.get("image_url") else "TEXT", "text": text}
    if data.get("image_url"):
        if not str(data["image_url"]).startswith("https://"):
            raise ActionError("image_url debe ser una URL pública HTTPS: Threads la descarga desde internet")
        params["image_url"] = data["image_url"]
    if data.get("reply_to_id"):
        params["reply_to_id"] = data["reply_to_id"]
    container = await call(ctx, "POST", f"{API}/me/threads", SERVICE, params=params)
    cid = container.get("id")
    if data.get("image_url"):
        for _ in range(10):  # Meta recomienda esperar a que el contenedor termine de procesarse
            st = await call(ctx, "GET", f"{API}/{cid}", SERVICE, params={"fields": "status,error_message"})
            if st.get("status") in ("FINISHED", "PUBLISHED"):
                break
            if st.get("status") in ("ERROR", "EXPIRED"):
                raise ActionError(f"Threads no pudo procesar la imagen: {st.get('error_message')}")
            await asyncio.sleep(3)
    pub = await call(ctx, "POST", f"{API}/me/threads_publish", SERVICE, params={"creation_id": cid})
    post = await call(ctx, "GET", f"{API}/{pub.get('id')}", SERVICE, params={"fields": "permalink"})
    return {"post_id": pub.get("id"), "url": post.get("permalink")}


async def list_my_posts(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    res = await call(ctx, "GET", f"{API}/me/threads", SERVICE, params={
        "fields": "id,text,media_type,permalink,timestamp", "limit": clamp(data.get("limit"), 20, 1, 100)})
    return {"posts": [{"id": p.get("id"), "text": p.get("text"), "type": p.get("media_type"),
                       "url": p.get("permalink"), "timestamp": p.get("timestamp")} for p in res.get("data", [])]}


async def delete_post(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    require(data, "post_id")
    res = await call(ctx, "DELETE", f"{API}/{data['post_id']}", SERVICE)
    return {"deleted": bool(res.get("success", True)), "post_id": data["post_id"]}


async def describe_account(ctx: ActionContext) -> str | None:
    return f"@{(await get_profile(ctx, {}))['username']}"
