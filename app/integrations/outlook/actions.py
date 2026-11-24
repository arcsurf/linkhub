"""Outlook (Microsoft Graph): correo y calendario."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import quote

from app.providers.microsoft.common import graph
from app.sdk import ActionContext
from app.sdk.http import require
from app.sdk.schema import clamp

MSG_FIELDS = "id,subject,from,toRecipients,receivedDateTime,bodyPreview,isRead,hasAttachments,webLink,conversationId"


def _addrs(value: Any) -> list[dict[str, Any]]:
    items = value if isinstance(value, list) else [value] if value else []
    return [{"emailAddress": {"address": a}} for a in items]


def _msg(m: dict[str, Any]) -> dict[str, Any]:
    return {"id": m.get("id"), "subject": m.get("subject"),
            "from": ((m.get("from") or {}).get("emailAddress") or {}).get("address"),
            "to": [((r.get("emailAddress") or {}).get("address")) for r in m.get("toRecipients", [])],
            "received": m.get("receivedDateTime"), "preview": m.get("bodyPreview"), "is_read": m.get("isRead"),
            "has_attachments": m.get("hasAttachments"), "web_link": m.get("webLink")}


async def list_messages(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    folder = quote(data.get("folder") or "inbox", safe="")
    params: dict[str, Any] = {"$top": clamp(data.get("top"), 15, 1, 50), "$select": MSG_FIELDS}
    if data.get("search"):
        params["$search"] = f'"{data["search"]}"'
    else:
        params["$orderby"] = "receivedDateTime desc"
    if data.get("unread_only"):
        params["$filter"] = "isRead eq false"
    res = await graph(ctx, "GET", f"/me/mailFolders/{folder}/messages", params=params,
                      headers={"ConsistencyLevel": "eventual"} if data.get("search") else None)
    return {"messages": [_msg(m) for m in res.get("value", [])]}


async def get_message(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    require(data, "message_id")
    m = await graph(ctx, "GET", f"/me/messages/{quote(data['message_id'], safe='')}",
                    headers={"Prefer": 'outlook.body-content-type="text"'})
    return {**_msg(m), "body": ((m.get("body") or {}).get("content") or "")[:50000]}


async def send_mail(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    require(data, "to", "subject")
    message = {"subject": data["subject"],
               "body": {"contentType": "HTML" if data.get("is_html") else "Text", "content": data.get("body") or ""},
               "toRecipients": _addrs(data["to"])}
    if data.get("cc"):
        message["ccRecipients"] = _addrs(data["cc"])
    if data.get("bcc"):
        message["bccRecipients"] = _addrs(data["bcc"])
    await graph(ctx, "POST", "/me/sendMail", json={"message": message,
                                                   "saveToSentItems": data.get("save_to_sent", True)})
    return {"sent": True}


def _event(e: dict[str, Any]) -> dict[str, Any]:
    return {"id": e.get("id"), "subject": e.get("subject"), "start": e.get("start"), "end": e.get("end"),
            "location": (e.get("location") or {}).get("displayName"), "web_link": e.get("webLink"),
            "online_meeting_url": (e.get("onlineMeeting") or {}).get("joinUrl"),
            "attendees": [((a.get("emailAddress") or {}).get("address")) for a in e.get("attendees", [])]}


async def list_events(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    now = datetime.now(timezone.utc)
    params = {"startDateTime": data.get("start") or now.isoformat(),
              "endDateTime": data.get("end") or (now + timedelta(days=7)).isoformat(),
              "$top": clamp(data.get("top"), 25, 1, 100), "$orderby": "start/dateTime",
              "$select": "id,subject,start,end,location,webLink,onlineMeeting,attendees"}
    headers = {"Prefer": f'outlook.timezone="{data["time_zone"]}"'} if data.get("time_zone") else None
    res = await graph(ctx, "GET", "/me/calendarView", params=params, headers=headers)
    return {"events": [_event(e) for e in res.get("value", [])]}


async def create_event(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    require(data, "subject", "start", "end")
    tz = data.get("time_zone") or "UTC"
    body: dict[str, Any] = {"subject": data["subject"],
                            "start": {"dateTime": data["start"], "timeZone": tz},
                            "end": {"dateTime": data["end"], "timeZone": tz}}
    if data.get("body"):
        body["body"] = {"contentType": "Text", "content": data["body"]}
    if data.get("location"):
        body["location"] = {"displayName": data["location"]}
    if data.get("attendees"):
        body["attendees"] = [{"emailAddress": {"address": a}, "type": "required"} for a in data["attendees"]]
    if data.get("online_meeting"):
        body.update(isOnlineMeeting=True, onlineMeetingProvider="teamsForBusiness")
    e = await graph(ctx, "POST", "/me/events", json=body)
    return _event(e)
