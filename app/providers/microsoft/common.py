"""Código compartido por las integraciones de Microsoft Graph."""

from __future__ import annotations

from app.sdk import ActionContext
from app.sdk.http import call

GRAPH = "https://graph.microsoft.com/v1.0"


async def graph(ctx: ActionContext, method: str, path: str, **kwargs):
    return await call(ctx, method, f"{GRAPH}{path}", "Microsoft Graph", **kwargs)


async def describe_account(ctx: ActionContext) -> str | None:
    me = await graph(ctx, "GET", "/me", params={"$select": "displayName,mail,userPrincipalName"})
    return me.get("mail") or me.get("userPrincipalName") or me.get("displayName")
