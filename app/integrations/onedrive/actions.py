"""OneDrive (Microsoft Graph)."""

from __future__ import annotations

import base64
from typing import Any
from urllib.parse import quote

from app.providers.microsoft.common import GRAPH, graph
from app.sdk import ActionContext, ActionError, raise_for_api
from app.sdk.http import require
from app.sdk.schema import clamp

FIELDS = "id,name,size,lastModifiedDateTime,webUrl,folder,file,parentReference"
MAX_SIMPLE_UPLOAD = 4 * 1024 * 1024


def _path(p: str) -> str:
    return quote(p.strip("/"), safe="/")


def _item(i: dict[str, Any]) -> dict[str, Any]:
    return {"id": i.get("id"), "name": i.get("name"), "is_folder": "folder" in i, "size": i.get("size"),
            "modified": i.get("lastModifiedDateTime"), "web_url": i.get("webUrl"),
            "path": ((i.get("parentReference") or {}).get("path") or "").replace("/drive/root:", "") or "/"}


async def list_files(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    params = {"$top": clamp(data.get("top"), 50, 1, 200), "$select": FIELDS}
    if data.get("search"):
        res = await graph(ctx, "GET", f"/me/drive/root/search(q='{quote(str(data['search']), safe='')}')",
                          params=params)
    elif data.get("path", "").strip("/"):
        res = await graph(ctx, "GET", f"/me/drive/root:/{_path(data['path'])}:/children", params=params)
    else:
        res = await graph(ctx, "GET", "/me/drive/root/children", params=params)
    return {"items": [_item(i) for i in res.get("value", [])]}


async def get_file(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    require(data, "path")
    meta = await graph(ctx, "GET", f"/me/drive/root:/{_path(data['path'])}", params={"$select": FIELDS})
    out = _item(meta)
    if data.get("include_content") and "file" in meta:
        if (meta.get("size") or 0) > 1_000_000:
            return {**out, "content": None, "note": "Archivo mayor a 1 MB: solo metadatos"}
        resp = await ctx.http.get(f"{GRAPH}/me/drive/items/{meta['id']}/content", headers=ctx.bearer(),
                                  follow_redirects=True)
        raise_for_api(resp, "OneDrive")
        out["content"] = resp.content.decode("utf-8", errors="replace")
    return out


async def upload_file(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    require(data, "path")
    if data.get("content_base64"):
        try:
            content = base64.b64decode(data["content_base64"], validate=True)
        except ValueError as exc:
            raise ActionError("content_base64 no es base64 válido") from exc
    elif data.get("content") is not None:
        content = str(data["content"]).encode()
    else:
        raise ActionError("Pasá content (texto) o content_base64 (binario)")
    if len(content) > MAX_SIMPLE_UPLOAD:
        raise ActionError("La subida simple admite hasta 4 MB")
    conflict = "replace" if data.get("overwrite") else "rename"
    item = await graph(ctx, "PUT", f"/me/drive/root:/{_path(data['path'])}:/content", content=content,
                       params={"@microsoft.graph.conflictBehavior": conflict},
                       headers={"Content-Type": data.get("mime_type") or "application/octet-stream"})
    return _item(item)


async def create_folder(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    require(data, "name")
    parent = data.get("parent_path", "").strip("/")
    url = f"/me/drive/root:/{_path(parent)}:/children" if parent else "/me/drive/root/children"
    item = await graph(ctx, "POST", url, json={"name": data["name"], "folder": {},
                                               "@microsoft.graph.conflictBehavior": "rename"})
    return _item(item)
