"""SharePoint (Microsoft Graph): sitios y documentos."""

from __future__ import annotations

from typing import Any
from urllib.parse import quote

from app.providers.microsoft.common import GRAPH, graph
from app.sdk import ActionContext, raise_for_api
from app.sdk.http import require
from app.sdk.schema import clamp


def _q(v: str) -> str:
    return quote(str(v), safe="")


def _item(i: dict[str, Any]) -> dict[str, Any]:
    return {"id": i.get("id"), "name": i.get("name"), "is_folder": "folder" in i, "size": i.get("size"),
            "modified": i.get("lastModifiedDateTime"), "web_url": i.get("webUrl")}


async def search_sites(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    res = await graph(ctx, "GET", "/sites", params={"search": data.get("query") or "*"})
    return {"sites": [{"id": s["id"], "name": s.get("displayName") or s.get("name"), "web_url": s.get("webUrl")}
                      for s in res.get("value", [])[:50]]}


async def list_files(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    require(data, "site_id")
    site = _q(data["site_id"])
    path = str(data.get("path") or "").strip("/")
    url = f"/sites/{site}/drive/root:/{quote(path, safe='/')}:/children" if path else f"/sites/{site}/drive/root/children"
    res = await graph(ctx, "GET", url, params={"$top": clamp(data.get("limit"), 50, 1, 200)})
    return {"items": [_item(i) for i in res.get("value", [])]}


async def search_files(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    require(data, "site_id", "query")
    q = str(data["query"]).replace("'", "''")
    res = await graph(ctx, "GET", f"/sites/{_q(data['site_id'])}/drive/root/search(q='{_q(q)}')",
                      params={"$top": clamp(data.get("limit"), 25, 1, 100)})
    return {"items": [_item(i) for i in res.get("value", [])]}


async def get_file_text(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    require(data, "site_id", "item_id")
    meta = await graph(ctx, "GET", f"/sites/{_q(data['site_id'])}/drive/items/{_q(data['item_id'])}")
    if (meta.get("size") or 0) > 1_000_000 or "file" not in meta:
        return {**_item(meta), "content": None, "note": "Carpeta o archivo mayor a 1 MB: solo metadatos"}
    resp = await ctx.http.get(f"{GRAPH}/sites/{_q(data['site_id'])}/drive/items/{_q(data['item_id'])}/content",
                              headers=ctx.bearer(), follow_redirects=True)
    raise_for_api(resp, "SharePoint")
    return {**_item(meta), "content": resp.content.decode("utf-8", errors="replace")}
