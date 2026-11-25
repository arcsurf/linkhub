"""Dropbox API v2."""

from __future__ import annotations

import base64
import json
from typing import Any

from app.sdk import ActionContext, ActionError, raise_for_api
from app.sdk.http import call, require
from app.sdk.schema import clamp

API = "https://api.dropboxapi.com/2"
CONTENT = "https://content.dropboxapi.com/2"
SERVICE = "Dropbox"


def _path(p: Any) -> str:
    p = str(p or "").strip()
    return "" if p in ("", "/") else "/" + p.strip("/")


def _entry(e: dict[str, Any]) -> dict[str, Any]:
    return {"name": e.get("name"), "path": e.get("path_display"), "is_folder": e.get(".tag") == "folder",
            "size": e.get("size"), "modified": e.get("server_modified")}


async def list_folder(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    res = await call(ctx, "POST", f"{API}/files/list_folder", SERVICE,
                     json={"path": _path(data.get("path")), "limit": clamp(data.get("limit"), 100, 1, 2000)})
    return {"entries": [_entry(e) for e in res.get("entries", [])], "has_more": res.get("has_more")}


async def search(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    require(data, "query")
    res = await call(ctx, "POST", f"{API}/files/search_v2", SERVICE, json={
        "query": data["query"], "options": {"max_results": clamp(data.get("limit"), 20, 1, 100)}})
    return {"matches": [_entry((m.get("metadata") or {}).get("metadata") or {}) for m in res.get("matches", [])]}


async def get_file(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    require(data, "path")
    resp = await ctx.http.post(f"{CONTENT}/files/download", headers={
        **ctx.bearer(), "Dropbox-API-Arg": json.dumps({"path": _path(data["path"])})})
    raise_for_api(resp, SERVICE)
    meta = json.loads(resp.headers.get("dropbox-api-result", "{}"))
    if len(resp.content) > 1_000_000:
        return {**_entry(meta), "content": None, "note": "Archivo mayor a 1 MB: solo metadatos"}
    return {**_entry(meta), "content": resp.content.decode("utf-8", errors="replace")}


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
    if len(content) > 150_000_000:
        raise ActionError("La subida simple admite hasta 150 MB")
    arg = {"path": _path(data["path"]), "mode": "overwrite" if data.get("overwrite") else "add", "autorename": True}
    resp = await ctx.http.post(f"{CONTENT}/files/upload", content=content, headers={
        **ctx.bearer(), "Content-Type": "application/octet-stream", "Dropbox-API-Arg": json.dumps(arg)})
    raise_for_api(resp, SERVICE)
    return _entry({**resp.json(), ".tag": "file"})


async def create_shared_link(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    require(data, "path")
    resp = await ctx.http.post(f"{API}/sharing/create_shared_link_with_settings", headers=ctx.bearer(),
                               json={"path": _path(data["path"])})
    if resp.status_code == 409 and "shared_link_already_exists" in resp.text:
        existing = await call(ctx, "POST", f"{API}/sharing/list_shared_links", SERVICE,
                              json={"path": _path(data["path"]), "direct_only": True})
        links = existing.get("links") or [{}]
        return {"url": links[0].get("url"), "existing": True}
    raise_for_api(resp, SERVICE)
    return {"url": resp.json().get("url"), "existing": False}


async def describe_account(ctx: ActionContext) -> str | None:
    me = await call(ctx, "POST", f"{API}/users/get_current_account", SERVICE)
    return me.get("email") or (me.get("name") or {}).get("display_name")
