"""Páginas de Facebook (Graph API). La API no permite publicar en perfiles personales, solo en Páginas.

Al conectar se canjea el token por uno de larga duración y se guardan los tokens de cada Página, que no vencen
mientras el usuario no cambie la contraseña ni revoque el acceso.
"""

from __future__ import annotations

from typing import Any

import httpx

from app.providers.meta.provider import GRAPH_VERSION
from app.sdk import ActionContext, ActionError, raise_for_api
from app.sdk.http import require

GRAPH = f"https://graph.facebook.com/{GRAPH_VERSION}"
SERVICE = "Facebook"


async def _pages(http: httpx.AsyncClient, user_token: str) -> dict[str, dict[str, Any]]:
    resp = await http.get(f"{GRAPH}/me/accounts",
                          params={"fields": "id,name,access_token,category,tasks", "limit": 100,
                                  "access_token": user_token})
    raise_for_api(resp, SERVICE)
    return {p["id"]: {"name": p.get("name"), "access_token": p.get("access_token"), "category": p.get("category"),
                      "tasks": p.get("tasks", [])} for p in resp.json().get("data", [])}


async def finalize(http: httpx.AsyncClient, token: dict[str, Any], client_id: str, client_secret: str) -> dict[str, Any]:
    resp = await http.get(f"{GRAPH}/oauth/access_token",
                          params={"grant_type": "fb_exchange_token", "client_id": client_id,
                                  "client_secret": client_secret, "fb_exchange_token": token["access_token"]})
    raise_for_api(resp, "Facebook (token de larga duración)")
    long = resp.json()["access_token"]
    # expires_at None: los tokens de Página obtenidos con un token largo no vencen.
    return {"access_token": long, "pages": await _pages(http, long), "expires_at": None}


def _page_token(ctx: ActionContext, page_id: str) -> str:
    page = (ctx.credentials.get("pages") or {}).get(str(page_id))
    if not page or not page.get("access_token"):
        raise ActionError(f"No tenés acceso a la página {page_id}; usá list_pages (o refresh=true) para ver las tuyas")
    return page["access_token"]


async def list_pages(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    pages = ctx.credentials.get("pages") or {}
    if data.get("refresh") or not pages:
        pages = await _pages(ctx.http, ctx.credentials["access_token"])
        ctx.save_credentials({**ctx.credentials, "pages": pages})
    return {"pages": [{"page_id": pid, "name": p["name"], "category": p.get("category"),
                       "can_post": "CREATE_CONTENT" in (p.get("tasks") or ["CREATE_CONTENT"])}
                      for pid, p in pages.items()]}


async def create_page_post(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    require(data, "page_id")
    if not data.get("message") and not data.get("link") and not data.get("image_url"):
        raise ActionError("Pasá message, link o image_url")
    token = _page_token(ctx, data["page_id"])
    if data.get("image_url"):
        if not str(data["image_url"]).startswith("https://"):
            raise ActionError("image_url debe ser una URL pública HTTPS: Facebook la descarga desde internet")
        resp = await ctx.http.post(f"{GRAPH}/{data['page_id']}/photos",
                                   data={"url": data["image_url"], "caption": data.get("message", ""),
                                         "published": "true", "access_token": token})
    else:
        form = {k: data[k] for k in ("message", "link") if data.get(k)}
        resp = await ctx.http.post(f"{GRAPH}/{data['page_id']}/feed", data={**form, "access_token": token})
    raise_for_api(resp, SERVICE)
    body = resp.json()
    post_id = body.get("post_id") or body.get("id")
    return {"post_id": post_id, "url": f"https://www.facebook.com/{post_id}" if post_id else None}


async def delete_page_post(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    require(data, "post_id")
    page_id = str(data.get("page_id") or str(data["post_id"]).split("_")[0])
    resp = await ctx.http.delete(f"{GRAPH}/{data['post_id']}", params={"access_token": _page_token(ctx, page_id)})
    if resp.status_code == 404:
        return {"deleted": True, "note": "ya no existía"}
    raise_for_api(resp, SERVICE)
    return {"deleted": True, "post_id": data["post_id"]}


async def describe_account(ctx: ActionContext) -> str | None:
    resp = await ctx.http.get(f"{GRAPH}/me", params={"fields": "name", "access_token": ctx.credentials["access_token"]})
    raise_for_api(resp, SERVICE)
    pages = ctx.credentials.get("pages") or {}
    names = ", ".join(p["name"] for p in list(pages.values())[:3])
    return f"{resp.json().get('name')} · {len(pages)} página(s){': ' + names if names else ''}"
