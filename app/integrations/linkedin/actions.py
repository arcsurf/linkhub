"""LinkedIn: acciones sobre la Posts API (perfil personal)."""

from __future__ import annotations

import os
import re
from typing import Any
from urllib.parse import quote

from app.sdk import ActionContext, ActionError, raise_for_api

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


async def describe_account(ctx: ActionContext) -> str | None:
    info = await get_my_info(ctx, {})
    return f"{info.get('name') or ''} ({info['author_urn']})".strip()

