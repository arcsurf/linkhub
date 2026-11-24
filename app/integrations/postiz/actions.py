"""Postiz (API pública): programar publicaciones en los canales que tengas conectados en Postiz.

Se conecta por OAuth. El token va en el header Authorization sin "Bearer" (igual que una API key de Postiz).
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from app.providers.postiz.provider import BACKEND
from app.sdk import ActionContext, ActionError, raise_for_api
from app.sdk.http import require

SERVICE = "Postiz"


def _base(ctx: ActionContext) -> str:
    return f"{BACKEND}/public/v1"


async def _req(ctx: ActionContext, method: str, path: str, **kw: Any) -> Any:
    resp = await ctx.http.request(method, f"{_base(ctx)}{path}",
                                  headers={"Authorization": ctx.credentials["access_token"], "Accept": "application/json"},
                                  **kw)
    raise_for_api(resp, SERVICE)
    return resp.json() if resp.content else {}


async def list_integrations(ctx: ActionContext, _: dict[str, Any]) -> dict[str, Any]:
    res = await _req(ctx, "GET", "/integrations")
    items = res if isinstance(res, list) else res.get("integrations", [])
    return {"channels": [{"id": i.get("id"), "name": i.get("name"), "provider": i.get("identifier") or i.get("providerIdentifier"),
                          "disabled": i.get("disabled"), "picture": i.get("picture")} for i in items]}


async def create_post(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    require(data, "channel_ids", "content")
    mode = data.get("mode") or ("schedule" if data.get("date") else "now")
    if mode not in ("now", "schedule", "draft"):
        raise ActionError("mode debe ser now, schedule o draft")
    if mode == "schedule" and not data.get("date"):
        raise ActionError("Para programar pasá date en ISO 8601 (UTC)")
    images = [{"path": u} for u in data.get("image_urls") or []]
    body = {
        "type": mode,
        "date": data.get("date") or datetime.now(timezone.utc).isoformat(),
        "shortLink": bool(data.get("short_link")),
        "tags": [],
        "posts": [{"integration": {"id": cid}, "value": [{"content": data["content"], "image": images}],
                   "settings": data.get("settings") or {}} for cid in data["channel_ids"]],
    }
    res = await _req(ctx, "POST", "/posts", json=body)
    return {"mode": mode, "result": res}


async def describe_account(ctx: ActionContext) -> str | None:
    res = await list_integrations(ctx, {})
    host = _base(ctx).split("//")[-1].split("/")[0]
    return f"{host} · {len(res['channels'])} canal(es)"
