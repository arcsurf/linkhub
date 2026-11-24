"""Gmail API v1: leer, buscar, enviar y crear borradores."""

from __future__ import annotations

import base64
from email.message import EmailMessage
from typing import Any

from app.sdk import ActionContext, ActionError
from app.sdk.http import call, require
from app.sdk.schema import clamp

API = "https://gmail.googleapis.com/gmail/v1/users/me"
SERVICE = "Gmail"


def _headers(payload: dict[str, Any]) -> dict[str, str]:
    return {h["name"].lower(): h["value"] for h in payload.get("headers", [])}


def _b64decode(data: str) -> str:
    return base64.urlsafe_b64decode(data + "=" * (-len(data) % 4)).decode("utf-8", errors="replace")


def _body(payload: dict[str, Any]) -> tuple[str, str]:
    """Devuelve (texto plano, html) recorriendo las partes MIME."""
    text, html = "", ""
    stack = [payload]
    while stack:
        part = stack.pop()
        mime = part.get("mimeType", "")
        data = (part.get("body") or {}).get("data")
        if data and mime == "text/plain" and not text:
            text = _b64decode(data)
        elif data and mime == "text/html" and not html:
            html = _b64decode(data)
        stack.extend(part.get("parts") or [])
    return text, html


def _summary(msg: dict[str, Any]) -> dict[str, Any]:
    h = _headers(msg.get("payload", {}))
    return {"id": msg["id"], "thread_id": msg.get("threadId"), "from": h.get("from"), "to": h.get("to"),
            "subject": h.get("subject"), "date": h.get("date"), "snippet": msg.get("snippet"),
            "labels": msg.get("labelIds", [])}


async def list_messages(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    params: dict[str, Any] = {"maxResults": clamp(data.get("max_results"), 10, 1, 25)}
    if data.get("query"):
        params["q"] = data["query"]
    if data.get("page_token"):
        params["pageToken"] = data["page_token"]
    if data.get("label_ids"):
        params["labelIds"] = data["label_ids"]
    listing = await call(ctx, "GET", f"{API}/messages", SERVICE, params=params)
    out = []
    for m in listing.get("messages", []):
        full = await call(ctx, "GET", f"{API}/messages/{m['id']}", SERVICE,
                          params={"format": "metadata", "metadataHeaders": ["From", "To", "Subject", "Date"]})
        out.append(_summary(full))
    return {"messages": out, "next_page_token": listing.get("nextPageToken"),
            "result_size_estimate": listing.get("resultSizeEstimate")}


async def get_message(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    require(data, "message_id")
    msg = await call(ctx, "GET", f"{API}/messages/{data['message_id']}", SERVICE, params={"format": "full"})
    text, html = _body(msg.get("payload", {}))
    limit = clamp(data.get("max_body_chars"), 20000, 500, 100000)
    out = _summary(msg)
    out["body_text"] = text[:limit]
    if not text and html:
        out["body_html"] = html[:limit]
    attachments = []
    stack = [msg.get("payload", {})]
    while stack:
        p = stack.pop()
        if p.get("filename"):
            attachments.append({"filename": p["filename"], "mime_type": p.get("mimeType"),
                                "size": (p.get("body") or {}).get("size")})
        stack.extend(p.get("parts") or [])
    out["attachments"] = attachments
    return out


def _raw_message(data: dict[str, Any]) -> str:
    require(data, "to", "subject")
    msg = EmailMessage()
    msg["To"] = ", ".join(data["to"]) if isinstance(data["to"], list) else data["to"]
    if data.get("cc"):
        msg["Cc"] = ", ".join(data["cc"]) if isinstance(data["cc"], list) else data["cc"]
    if data.get("bcc"):
        msg["Bcc"] = ", ".join(data["bcc"]) if isinstance(data["bcc"], list) else data["bcc"]
    msg["Subject"] = data["subject"]
    if data.get("in_reply_to"):
        msg["In-Reply-To"] = data["in_reply_to"]
        msg["References"] = data["in_reply_to"]
    body = data.get("body") or ""
    if data.get("is_html"):
        msg.set_content("Este mensaje tiene formato HTML.")
        msg.add_alternative(body, subtype="html")
    else:
        msg.set_content(body)
    return base64.urlsafe_b64encode(msg.as_bytes()).decode()


async def send_email(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    payload: dict[str, Any] = {"raw": _raw_message(data)}
    if data.get("thread_id"):
        payload["threadId"] = data["thread_id"]
    sent = await call(ctx, "POST", f"{API}/messages/send", SERVICE, json=payload)
    return {"id": sent.get("id"), "thread_id": sent.get("threadId"), "labels": sent.get("labelIds", [])}


async def create_draft(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    message: dict[str, Any] = {"raw": _raw_message(data)}
    if data.get("thread_id"):
        message["threadId"] = data["thread_id"]
    draft = await call(ctx, "POST", f"{API}/drafts", SERVICE, json={"message": message})
    return {"draft_id": draft.get("id"), "message_id": (draft.get("message") or {}).get("id")}


async def trash_message(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    require(data, "message_id")
    if not str(data["message_id"]).strip():
        raise ActionError("message_id vacío")
    await call(ctx, "POST", f"{API}/messages/{data['message_id']}/trash", SERVICE)
    return {"trashed": True, "message_id": data["message_id"]}
