"""LinkedIn: acciones sobre la Posts API (perfil personal)."""

from __future__ import annotations

import html
import os
import re
from typing import Any
from urllib.parse import quote

from app.core.tenancy import DEFAULT_TENANT, current_tenant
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
        # Cada espacio tiene su carpeta (media/<tenant>); el espacio por defecto usa media/ (compatibilidad).
        tenant = current_tenant()
        media_dir = os.path.realpath(os.path.join(os.environ.get("LINKHUB_DATA_DIR", "./data"), "media",
                                                  *([] if tenant == DEFAULT_TENANT else [tenant])))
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


_META = re.compile(r"<meta\s[^>]*>", re.I | re.S)
_ATTR = re.compile(r'([a-zA-Z:_-]+)\s*=\s*("([^"]*)"|\'([^\']*)\')', re.S)
_UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130 Safari/537.36"


async def fetch_open_graph(ctx: ActionContext, url: str) -> dict[str, str]:
    """Lee og:title / og:description / og:image (o twitter:*) de la página de la fuente."""
    try:
        r = await ctx.http.get(url, follow_redirects=True, timeout=30, headers={"User-Agent": _UA})
    except Exception:  # noqa: BLE001 - la página puede bloquear bots; seguimos sin metadatos
        return {}
    if not r.is_success:
        return {}
    found: dict[str, str] = {}
    for tag in _META.findall(r.text[:400_000]):
        attrs = {m.group(1).lower(): m.group(3) if m.group(3) is not None else m.group(4) for m in _ATTR.finditer(tag)}
        key = (attrs.get("property") or attrs.get("name") or "").lower()
        val = html.unescape(attrs.get("content") or "").strip()
        if not val:
            continue
        for want in ("title", "description", "image"):
            if key in (f"og:{want}", f"twitter:{want}") and want not in found:
                found[want] = val
    if "title" not in found:
        m = re.search(r"<title[^>]*>(.*?)</title>", r.text[:200_000], re.I | re.S)
        if m:
            found["title"] = html.unescape(re.sub(r"\s+", " ", m.group(1))).strip()
    if found.get("image", "").startswith("//"):
        found["image"] = "https:" + found["image"]
    return found


async def _article_content(ctx: ActionContext, author: str, art: dict[str, Any]) -> dict[str, Any]:
    """Tarjeta de link (como al pegar una URL en LinkedIn). La API no la genera sola: hay que mandar
    título, descripción y miniatura; si faltan, se toman de las etiquetas Open Graph de la fuente."""
    source = (art.get("source") or art.get("url") or "").strip()
    if not source.startswith(("http://", "https://")):
        raise ActionError("article.source debe ser la URL de la fuente (http/https)")
    og = await fetch_open_graph(ctx, source) if not (art.get("title") and art.get("thumbnail_url")) else {}
    title = (art.get("title") or og.get("title") or source)[:400]
    article: dict[str, Any] = {"source": source, "title": title}
    desc = art.get("description") or og.get("description")
    if desc:
        article["description"] = desc[:4000]
    thumb = art.get("thumbnail_url") or og.get("image")
    if thumb:
        try:
            article["thumbnail"] = await _upload_image(ctx, author, {"url": thumb})
        except ActionError:
            pass  # sin miniatura la tarjeta sale igual, solo con título y dominio
    return {"article": article}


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
    article = data.get("article")
    if article and images:
        raise ActionError("LinkedIn no permite imágenes y tarjeta de link en el mismo post: usá images o article")
    if article:
        body["content"] = await _article_content(ctx, author, article)
    elif images:
        urns = [await _upload_image(ctx, author, img) for img in images[:20]]
        if len(urns) == 1:
            body["content"] = {"media": {"id": urns[0], "altText": images[0].get("alt", "")}}
        else:
            body["content"] = {"multiImage": {"images": [{"id": u, "altText": i.get("alt", "")} for u, i in zip(urns, images)]}}
    resp = await ctx.http.post(f"{API}/rest/posts", headers=_headers(ctx), json=body)
    raise_for_api(resp, "LinkedIn")
    urn = resp.headers.get("x-restli-id") or resp.headers.get("x-linkedin-id")
    out = {"x_restli_id": urn, "url": f"https://www.linkedin.com/feed/update/{urn}/" if urn else None}
    if article:
        art = body["content"]["article"]
        out["article"] = {"source": art["source"], "title": art["title"], "has_thumbnail": "thumbnail" in art}
    return out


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

