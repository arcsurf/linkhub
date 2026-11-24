"""Pinterest API v5."""

from __future__ import annotations

import os
from typing import Any

from app.sdk import ActionContext, ActionError
from app.sdk.http import call, require
from app.sdk.schema import clamp

# Con "Trial access" Pinterest solo deja crear pines en el sandbox: LINKHUB_PINTEREST_API=https://api-sandbox.pinterest.com/v5
API = os.environ.get("LINKHUB_PINTEREST_API", "https://api.pinterest.com/v5").rstrip("/")
SERVICE = "Pinterest"


async def list_boards(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    params: dict[str, Any] = {"page_size": clamp(data.get("page_size"), 25, 1, 250)}
    if data.get("bookmark"):
        params["bookmark"] = data["bookmark"]
    res = await call(ctx, "GET", f"{API}/boards", SERVICE, params=params)
    return {"boards": [{"id": b["id"], "name": b.get("name"), "privacy": b.get("privacy"),
                        "pin_count": b.get("pin_count")} for b in res.get("items", [])],
            "bookmark": res.get("bookmark")}


async def create_pin(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    require(data, "board_id", "image_url")
    if not str(data["image_url"]).startswith("https://"):
        raise ActionError("image_url debe ser una URL pública HTTPS: Pinterest la descarga desde internet")
    body: dict[str, Any] = {"board_id": data["board_id"],
                            "media_source": {"source_type": "image_url", "url": data["image_url"]}}
    for src, dst in (("title", "title"), ("description", "description"), ("link", "link"),
                     ("alt_text", "alt_text"), ("board_section_id", "board_section_id")):
        if data.get(src):
            body[dst] = data[src]
    pin = await call(ctx, "POST", f"{API}/pins", SERVICE, json=body)
    return {"pin_id": pin.get("id"), "url": f"https://www.pinterest.com/pin/{pin.get('id')}/" if pin.get("id") else None}


async def delete_pin(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    require(data, "pin_id")
    await call(ctx, "DELETE", f"{API}/pins/{data['pin_id']}", SERVICE)
    return {"deleted": True, "pin_id": data["pin_id"]}


async def describe_account(ctx: ActionContext) -> str | None:
    me = await call(ctx, "GET", f"{API}/user_account", SERVICE)
    return f"@{me.get('username')}" if me.get("username") else None
