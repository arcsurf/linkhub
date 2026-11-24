"""Código compartido por las integraciones de Google."""

from __future__ import annotations

from app.sdk import ActionContext
from app.sdk.http import call

USERINFO = "https://openidconnect.googleapis.com/v1/userinfo"


async def describe_account(ctx: ActionContext) -> str | None:
    info = await call(ctx, "GET", USERINFO, "Google")
    return info.get("email") or info.get("name")
