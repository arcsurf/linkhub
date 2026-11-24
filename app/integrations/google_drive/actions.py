"""Google Drive API v3."""

from __future__ import annotations

import base64
import json
import uuid
from typing import Any

from app.sdk import ActionContext, ActionError, raise_for_api
from app.sdk.http import call, require
from app.sdk.schema import clamp

API = "https://www.googleapis.com/drive/v3"
UPLOAD = "https://www.googleapis.com/upload/drive/v3/files"
SERVICE = "Google Drive"
FIELDS = "id,name,mimeType,modifiedTime,size,webViewLink,parents"
FOLDER = "application/vnd.google-apps.folder"
EXPORTS = {
    "application/vnd.google-apps.document": "text/plain",
    "application/vnd.google-apps.spreadsheet": "text/csv",
    "application/vnd.google-apps.presentation": "text/plain",
}
MAX_CONTENT = 1_000_000


async def list_files(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    q = ["trashed = false"]
    if data.get("query"):
        q.append(data["query"])
    if data.get("folder_id"):
        q.append(f"'{data['folder_id']}' in parents")
    if data.get("name_contains"):
        name = str(data["name_contains"]).replace("\\", "\\\\").replace("'", "\\'")
        q.append(f"name contains '{name}'")
    params = {"q": " and ".join(q), "pageSize": clamp(data.get("page_size"), 25, 1, 100),
              "fields": f"nextPageToken,files({FIELDS})", "orderBy": data.get("order_by") or "modifiedTime desc"}
    if data.get("page_token"):
        params["pageToken"] = data["page_token"]
    res = await call(ctx, "GET", f"{API}/files", SERVICE, params=params)
    return {"files": res.get("files", []), "next_page_token": res.get("nextPageToken")}


async def get_file(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    require(data, "file_id")
    meta = await call(ctx, "GET", f"{API}/files/{data['file_id']}", SERVICE, params={"fields": FIELDS})
    if not data.get("include_content"):
        return meta
    mime = meta.get("mimeType", "")
    if mime in EXPORTS:
        resp = await ctx.http.get(f"{API}/files/{meta['id']}/export", headers=ctx.bearer(),
                                  params={"mimeType": EXPORTS[mime]})
    elif mime.startswith("text/") or mime in ("application/json", "application/xml"):
        resp = await ctx.http.get(f"{API}/files/{meta['id']}", headers=ctx.bearer(), params={"alt": "media"})
    else:
        return {**meta, "content": None, "note": "Contenido binario: solo se devuelven metadatos"}
    raise_for_api(resp, SERVICE)
    text = resp.content[:MAX_CONTENT].decode("utf-8", errors="replace")
    return {**meta, "content": text, "truncated": len(resp.content) > MAX_CONTENT}


async def upload_file(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    require(data, "name")
    if data.get("content_base64"):
        try:
            content = base64.b64decode(data["content_base64"], validate=True)
        except ValueError as exc:
            raise ActionError("content_base64 no es base64 válido") from exc
    elif data.get("content") is not None:
        content = str(data["content"]).encode()
    else:
        raise ActionError("Pasá content (texto) o content_base64 (binario)")
    if len(content) > 5_000_000:
        raise ActionError("El archivo supera 5 MB; subilo desde Drive directamente")
    mime = data.get("mime_type") or "text/plain"
    meta: dict[str, Any] = {"name": data["name"]}
    if data.get("folder_id"):
        meta["parents"] = [data["folder_id"]]
    if data.get("convert_to"):
        meta["mimeType"] = data["convert_to"]
    boundary = uuid.uuid4().hex
    body = (f"--{boundary}\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n{json.dumps(meta)}\r\n"
            f"--{boundary}\r\nContent-Type: {mime}\r\n\r\n").encode() + content + f"\r\n--{boundary}--".encode()
    return await call(ctx, "POST", UPLOAD, SERVICE, params={"uploadType": "multipart", "fields": FIELDS},
                      content=body, headers={"Content-Type": f"multipart/related; boundary={boundary}"})


async def create_folder(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    require(data, "name")
    meta: dict[str, Any] = {"name": data["name"], "mimeType": FOLDER}
    if data.get("parent_id"):
        meta["parents"] = [data["parent_id"]]
    return await call(ctx, "POST", f"{API}/files", SERVICE, params={"fields": FIELDS}, json=meta)


async def trash_file(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    require(data, "file_id")
    await call(ctx, "PATCH", f"{API}/files/{data['file_id']}", SERVICE, json={"trashed": True})
    return {"trashed": True, "file_id": data["file_id"]}
