"""Instagram: publicar fotos y carruseles con la "Instagram API with Instagram Login".

Requiere una cuenta profesional (Empresa o Creador) y una app de Meta con el producto Instagram
(https://developers.facebook.com/apps). Meta descarga las imágenes desde una URL pública HTTPS:
no puede leer archivos de tu red local.
"""

from __future__ import annotations

import asyncio
import os
import time
from typing import Any

import httpx

from .base import Action, ActionContext, ActionError, Integration, OAuthConfig, raise_for_api

GRAPH_VERSION = os.environ.get("LINKHUB_IG_GRAPH_VERSION", "v23.0")
GRAPH = f"https://graph.instagram.com/{GRAPH_VERSION}"
CAPTION_MAX = 2200
HASHTAG_MAX = 30


def _token(ctx: ActionContext) -> str:
    return ctx.credentials["access_token"]


def _user_id(ctx: ActionContext) -> str:
    return str(ctx.credentials.get("user_id") or "me")


def _check_caption(caption: str) -> None:
    if len(caption) > CAPTION_MAX:
        raise ActionError(f"caption tiene {len(caption)} caracteres; Instagram admite {CAPTION_MAX}")
    if caption.count("#") > HASHTAG_MAX:
        raise ActionError(f"caption tiene más de {HASHTAG_MAX} hashtags")


def _check_public_url(url: str) -> None:
    if not url.startswith("https://"):
        raise ActionError("image_url debe ser una URL pública HTTPS: Meta la descarga desde internet")


async def get_user_info(ctx: ActionContext, _: dict[str, Any]) -> dict[str, Any]:
    resp = await ctx.http.get(
        f"{GRAPH}/me",
        params={"fields": "user_id,username,name,account_type,followers_count,media_count", "access_token": _token(ctx)},
    )
    raise_for_api(resp, "Instagram")
    return resp.json()


async def publishing_limit(ctx: ActionContext, _: dict[str, Any]) -> dict[str, Any]:
    resp = await ctx.http.get(
        f"{GRAPH}/{_user_id(ctx)}/content_publishing_limit",
        params={"fields": "config,quota_usage", "access_token": _token(ctx)},
    )
    raise_for_api(resp, "Instagram")
    return resp.json()


async def create_media(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    caption = data.get("caption") or ""
    _check_caption(caption)
    children = data.get("children") or []
    params: dict[str, Any] = {"access_token": _token(ctx)}
    if children:
        if not 2 <= len(children) <= 10:
            raise ActionError("un carrusel necesita entre 2 y 10 elementos (children)")
        params.update(media_type="CAROUSEL", children=",".join(children), caption=caption)
    elif data.get("image_url"):
        _check_public_url(data["image_url"])
        params["image_url"] = data["image_url"]
        if data.get("is_carousel_item"):
            params["is_carousel_item"] = "true"
        else:
            params["caption"] = caption
        if data.get("alt_text"):
            params["alt_text"] = data["alt_text"]
    else:
        raise ActionError("pasá image_url (foto) o children (carrusel)")
    resp = await ctx.http.post(f"{GRAPH}/{_user_id(ctx)}/media", data=params)
    raise_for_api(resp, "Instagram")
    return {"creation_id": resp.json().get("id")}


async def _wait_finished(ctx: ActionContext, creation_id: str, timeout_s: float) -> str:
    deadline = time.monotonic() + timeout_s
    status = "UNKNOWN"
    while True:
        r = await ctx.http.get(f"{GRAPH}/{creation_id}", params={"fields": "status_code", "access_token": _token(ctx)})
        raise_for_api(r, "Instagram")
        status = r.json().get("status_code", "UNKNOWN")
        if status in ("FINISHED", "PUBLISHED", "ERROR", "EXPIRED") or time.monotonic() >= deadline:
            return status
        await asyncio.sleep(3)


async def publish_media(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    creation_id = data.get("creation_id")
    if not creation_id:
        raise ActionError("creation_id es obligatorio (sale de post_ig_user_media)")
    status = await _wait_finished(ctx, creation_id, float(data.get("max_wait_seconds", 60)))
    if status == "PUBLISHED":
        return {"published": True, "note": "ese contenedor ya estaba publicado"}
    if status in ("ERROR", "EXPIRED"):
        raise ActionError(f"el contenedor quedó en estado {status}; creá uno nuevo")
    if status != "FINISHED":
        raise ActionError(f"el contenedor sigue en {status}; reintentá con el MISMO creation_id", retryable=True)
    resp = await ctx.http.post(
        f"{GRAPH}/{_user_id(ctx)}/media_publish", data={"creation_id": creation_id, "access_token": _token(ctx)}
    )
    raise_for_api(resp, "Instagram")
    media_id = resp.json().get("id")
    link = None
    r = await ctx.http.get(f"{GRAPH}/{media_id}", params={"fields": "permalink", "access_token": _token(ctx)})
    if r.is_success:
        link = r.json().get("permalink")
    return {"published": True, "media_id": media_id, "permalink": link}


async def publish_photo(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    """Atajo: crea el contenedor y lo publica en un solo paso."""
    created = await create_media(ctx, {k: data[k] for k in ("image_url", "caption", "alt_text") if k in data})
    return await publish_media(ctx, {"creation_id": created["creation_id"]})


async def _finalize(http: httpx.AsyncClient, token: dict[str, Any], client_id: str, client_secret: str) -> dict[str, Any]:
    # La respuesta puede venir como {"data":[{...}]} o plana.
    if isinstance(token.get("data"), list) and token["data"]:
        token = token["data"][0]
    short = token["access_token"]
    resp = await http.get(
        "https://graph.instagram.com/access_token",
        params={"grant_type": "ig_exchange_token", "client_secret": client_secret, "access_token": short},
    )
    raise_for_api(resp, "Instagram (token de larga duración)")
    long = resp.json()
    return {
        "access_token": long["access_token"],
        "expires_at": time.time() + int(long.get("expires_in", 0)),
        "user_id": str(token.get("user_id", "")) or None,
        "scope": token.get("permissions"),
    }


async def _refresh(http: httpx.AsyncClient, creds: dict[str, Any], client_id: str, client_secret: str) -> dict[str, Any]:
    resp = await http.get(
        "https://graph.instagram.com/refresh_access_token",
        params={"grant_type": "ig_refresh_token", "access_token": creds["access_token"]},
    )
    raise_for_api(resp, "Instagram (renovación del token)")
    data = resp.json()
    return {**creds, "access_token": data["access_token"], "expires_at": time.time() + int(data.get("expires_in", 0))}


async def _describe(ctx: ActionContext) -> str | None:
    info = await get_user_info(ctx, {})
    if info.get("user_id") and not ctx.credentials.get("user_id"):
        ctx.save_credentials({**ctx.credentials, "user_id": str(info["user_id"])})
    return f"@{info.get('username')} ({info.get('account_type', '?')})"


_CAPTION = {"type": "string", "description": f"Texto del post (máx. {CAPTION_MAX} caracteres, {HASHTAG_MAX} hashtags). Los links no son clicables."}

INTEGRATION = Integration(
    id="instagram",
    name="Instagram",
    description="Publicar fotos y carruseles en una cuenta profesional de Instagram",
    auth_type="oauth2",
    oauth=OAuthConfig(
        authorize_url="https://www.instagram.com/oauth/authorize",
        token_url="https://api.instagram.com/oauth/access_token",
        scopes=["instagram_business_basic", "instagram_business_content_publish"],
        scope_separator=",",
        extra_authorize_params={"enable_fb_login": "0", "force_authentication": "1"},
        developer_portal="https://developers.facebook.com/apps",
        finalize=_finalize,
    ),
    refresh=_refresh,
    describe_account=_describe,
    setup_notes=(
        "Pasá tu cuenta a profesional (Empresa o Creador). En developers.facebook.com creá una app, agregá el producto "
        "Instagram → 'API setup with Instagram login', copiá el Instagram App ID y App Secret y cargá la URL de callback "
        "del panel en 'Business login settings → OAuth redirect URIs'. Meta exige que esa URL sea HTTPS."
    ),
    actions={
        a.id: a
        for a in [
            Action("get_user_info", "Datos de tu cuenta profesional: user_id, username, tipo, seguidores.", "read",
                   {"type": "object", "properties": {}, "required": []}, get_user_info),
            Action("get_ig_user_content_publishing_limit", "Cuántas publicaciones usaste del cupo de 24 h.", "read",
                   {"type": "object", "properties": {}, "required": []}, publishing_limit),
            Action(
                "post_ig_user_media",
                "Paso 1: crea un contenedor de foto (image_url pública HTTPS + caption) o de carrusel (children = "
                "creation_ids creados con is_carousel_item=true). No publica nada todavía.",
                "write",
                {
                    "type": "object",
                    "properties": {
                        "image_url": {"type": "string"},
                        "caption": _CAPTION,
                        "alt_text": {"type": "string"},
                        "is_carousel_item": {"type": "boolean"},
                        "children": {"type": "array", "items": {"type": "string"}},
                    },
                    "required": [],
                },
                create_media,
            ),
            Action(
                "post_ig_user_media_publish",
                "Paso 2: publica un contenedor. Espera a que esté FINISHED. Si falla, reintentá con el MISMO creation_id "
                "(nunca crees otro contenedor, eso publica dos veces).",
                "write",
                {
                    "type": "object",
                    "properties": {"creation_id": {"type": "string"}, "max_wait_seconds": {"type": "number"}},
                    "required": ["creation_id"],
                },
                publish_media,
            ),
            Action(
                "publish_photo",
                "Atajo: crea el contenedor y publica una foto en un solo paso.",
                "write",
                {
                    "type": "object",
                    "properties": {"image_url": {"type": "string"}, "caption": _CAPTION, "alt_text": {"type": "string"}},
                    "required": ["image_url", "caption"],
                },
                publish_photo,
            ),
        ]
    },
)
