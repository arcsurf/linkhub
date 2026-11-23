"""LinkedIn: publicar en el perfil personal (Posts API) con OAuth 2.0 + OpenID Connect.

Requiere una app propia en https://www.linkedin.com/developers/apps con los productos
"Sign In with LinkedIn using OpenID Connect" y "Share on LinkedIn".
"""

from __future__ import annotations

import os
import re
import time
from typing import Any
from urllib.parse import quote

import httpx

from .base import Action, ActionContext, ActionError, Integration, OAuthConfig, raise_for_api

API = "https://api.linkedin.com"
# Las versiones de la API REST de LinkedIn son mensuales (AAAAMM) y caducan ~1 año después.
LINKEDIN_VERSION = os.environ.get("LINKHUB_LINKEDIN_VERSION", "202610")

# Caracteres reservados del formato "little text" de LinkedIn: sin escapar, el post se corta.
_RESERVED = re.compile(r"([\\|{}@\[\]()<>#*_~])")
_HASHTAG = re.compile(r"(?<![\w&])#(\w[\w\-]*)", re.UNICODE)


def to_little_text(text: str) -> str:
    """Escapa el texto para la Posts API y convierte #hashtags en hashtags reales (clicables)."""
    out: list[str] = []
    pos = 0
    for m in _HASHTAG.finditer(text):
        out.append(_RESERVED.sub(r"\\\1", text[pos:m.start()]))
        tag = _RESERVED.sub(r"\\\1", m.group(1))
        out.append("{hashtag|\\#|" + tag + "}")
        pos = m.end()
    out.append(_RESERVED.sub(r"\\\1", text[pos:]))
    return "".join(out)


def _headers(ctx: ActionContext) -> dict[str, str]:
    return {
        "Authorization": f"Bearer {ctx.credentials['access_token']}",
        "LinkedIn-Version": LINKEDIN_VERSION,
        "X-Restli-Protocol-Version": "2.0.0",
    }


async def get_my_info(ctx: ActionContext, _: dict[str, Any]) -> dict[str, Any]:
    resp = await ctx.http.get(f"{API}/v2/userinfo", headers={"Authorization": f"Bearer {ctx.credentials['access_token']}"})
    raise_for_api(resp, "LinkedIn")
    data = resp.json()
    return {
        "id": data.get("sub"),
        "author_urn": f"urn:li:person:{data.get('sub')}",
        "name": data.get("name"),
        "email": data.get("email"),
        "picture": data.get("picture"),
    }


async def _upload_image(ctx: ActionContext, owner: str, image: dict[str, Any]) -> str:
    src = image.get("url") or image.get("s3key")
    if not src:
        raise ActionError("Cada imagen necesita 'url' (HTTP/HTTPS pública o ruta local dentro de LINKHUB_DATA_DIR/media)")
    if str(src).startswith(("http://", "https://")):
        r = await ctx.http.get(src, follow_redirects=True, timeout=60)
        raise_for_api(r, "Servidor de la imagen")
        data = r.content
    else:
        media_dir = os.path.realpath(os.path.join(os.environ.get("LINKHUB_DATA_DIR", "./data"), "media"))
        path = os.path.realpath(os.path.join(media_dir, os.path.basename(str(src))))
        if not path.startswith(media_dir + os.sep) or not os.path.isfile(path):
            raise ActionError(f"Imagen local no encontrada en {media_dir}: {src}")
        with open(path, "rb") as fh:
            data = fh.read()
    init = await ctx.http.post(
        f"{API}/rest/images?action=initializeUpload",
        headers=_headers(ctx),
        json={"initializeUploadRequest": {"owner": owner}},
    )
    raise_for_api(init, "LinkedIn")
    value = init.json()["value"]
    put = await ctx.http.put(value["uploadUrl"], content=data,
                             headers={"Authorization": f"Bearer {ctx.credentials['access_token']}"}, timeout=120)
    raise_for_api(put, "LinkedIn (subida de imagen)")
    return value["image"]


async def create_post(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    author = data.get("author") or ""
    if not re.fullmatch(r"urn:li:person:[A-Za-z0-9_\-]+", author) or author.endswith((":me", ":self")):
        raise ActionError("author debe ser urn:li:person:<id> con el id real de get_my_info")
    text = (data.get("commentary") or "").strip()
    if not text:
        raise ActionError("commentary no puede estar vacío")
    body: dict[str, Any] = {
        "author": author,
        "commentary": text if data.get("raw_little_text") else to_little_text(text),
        "visibility": data.get("visibility", "PUBLIC"),
        "distribution": {"feedDistribution": "MAIN_FEED", "targetEntities": [], "thirdPartyDistributionChannels": []},
        "lifecycleState": data.get("lifecycleState", "PUBLISHED"),
        "isReshareDisabledByAuthor": bool(data.get("isReshareDisabledByAuthor", False)),
    }
    images = data.get("images") or []
    if images:
        urns = [await _upload_image(ctx, author, img) for img in images[:20]]
        if len(urns) == 1:
            body["content"] = {"media": {"id": urns[0], "altText": images[0].get("alt", "")}}
        else:
            body["content"] = {"multiImage": {"images": [{"id": u, "altText": i.get("alt", "")} for u, i in zip(urns, images)]}}
    resp = await ctx.http.post(f"{API}/rest/posts", headers=_headers(ctx), json=body)
    raise_for_api(resp, "LinkedIn")
    urn = resp.headers.get("x-restli-id") or resp.headers.get("x-linkedin-id")
    return {"x_restli_id": urn, "url": f"https://www.linkedin.com/feed/update/{urn}/" if urn else None}


async def delete_post(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    urn = data.get("post_urn") or ""
    if not urn.startswith(("urn:li:share:", "urn:li:ugcPost:")):
        raise ActionError("post_urn debe ser urn:li:share:<id> o urn:li:ugcPost:<id>")
    resp = await ctx.http.delete(f"{API}/rest/posts/{quote(urn, safe='')}", headers=_headers(ctx))
    if resp.status_code == 404:
        return {"deleted": True, "note": "ya no existía"}
    raise_for_api(resp, "LinkedIn")
    return {"deleted": True}


async def _finalize(http: httpx.AsyncClient, token: dict[str, Any], client_id: str, client_secret: str) -> dict[str, Any]:
    creds = {
        "access_token": token["access_token"],
        "expires_at": time.time() + int(token.get("expires_in", 0)) if token.get("expires_in") else None,
        "refresh_token": token.get("refresh_token"),
        "scope": token.get("scope"),
    }
    return creds


async def _describe(ctx: ActionContext) -> str | None:
    info = await get_my_info(ctx, {})
    return f"{info.get('name') or ''} ({info['author_urn']})".strip()


INTEGRATION = Integration(
    id="linkedin",
    name="LinkedIn",
    description="Publicar y borrar posts en tu perfil personal de LinkedIn",
    auth_type="oauth2",
    oauth=OAuthConfig(
        authorize_url="https://www.linkedin.com/oauth/v2/authorization",
        token_url="https://www.linkedin.com/oauth/v2/accessToken",
        scopes=["openid", "profile", "email", "w_member_social"],
        developer_portal="https://www.linkedin.com/developers/apps",
        finalize=_finalize,
    ),
    describe_account=_describe,
    setup_notes=(
        "Creá una app en LinkedIn Developers, agregale los productos 'Sign In with LinkedIn using OpenID Connect' "
        "y 'Share on LinkedIn', y en Auth → Authorized redirect URLs poné la URL de callback que muestra el panel."
    ),
    actions={
        a.id: a
        for a in [
            Action(
                id="get_my_info",
                description="Devuelve tu id de LinkedIn y el author URN (urn:li:person:<id>) necesario para publicar.",
                side_effect="read",
                input_schema={"type": "object", "properties": {}, "required": []},
                handler=get_my_info,
            ),
            Action(
                id="create_linked_in_post",
                description=(
                    "Publica un post en el feed con tu perfil personal. 'author' debe ser el author_urn de get_my_info. "
                    "Los #hashtags del texto se convierten en hashtags reales y se escapan los caracteres reservados. "
                    "Imágenes opcionales en images[] con 'url' pública o nombre de archivo en LINKHUB_DATA_DIR/media."
                ),
                side_effect="write",
                preconditions=["get_my_info"],
                input_schema={
                    "type": "object",
                    "properties": {
                        "author": {"type": "string", "description": "urn:li:person:<id> de get_my_info"},
                        "commentary": {"type": "string", "description": "Texto del post"},
                        "visibility": {"type": "string", "enum": ["PUBLIC", "CONNECTIONS", "LOGGED_IN"]},
                        "lifecycleState": {"type": "string", "enum": ["PUBLISHED", "DRAFT"]},
                        "isReshareDisabledByAuthor": {"type": "boolean"},
                        "images": {
                            "type": "array",
                            "items": {
                                "type": "object",
                                "properties": {"url": {"type": "string"}, "alt": {"type": "string"}},
                            },
                        },
                        "raw_little_text": {"type": "boolean", "description": "true si commentary ya viene escapado"},
                    },
                    "required": ["author", "commentary"],
                },
                handler=create_post,
            ),
            Action(
                id="delete_post",
                description="Borra un post propio por su URN (urn:li:share:… o urn:li:ugcPost:…).",
                side_effect="delete",
                input_schema={
                    "type": "object",
                    "properties": {"post_urn": {"type": "string"}},
                    "required": ["post_urn"],
                },
                handler=delete_post,
            ),
        ]
    },
)
