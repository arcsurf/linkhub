"""Google Calendar API v3."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any
from urllib.parse import quote

from app.sdk import ActionContext, ActionError
from app.sdk.http import call, require
from app.sdk.schema import clamp

API = "https://www.googleapis.com/calendar/v3"
SERVICE = "Google Calendar"


def _cal(data: dict[str, Any]) -> str:
    return quote(data.get("calendar_id") or "primary", safe="")


def _when(value: str, tz: str | None) -> dict[str, str]:
    value = str(value).strip()
    if len(value) == 10:  # AAAA-MM-DD -> evento de día completo
        return {"date": value}
    try:
        datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ActionError(f"Fecha inválida '{value}': usá ISO 8601 (2026-11-25T10:00:00-03:00) o AAAA-MM-DD") from exc
    out = {"dateTime": value}
    if tz:
        out["timeZone"] = tz
    return out


def _event(e: dict[str, Any]) -> dict[str, Any]:
    return {"id": e.get("id"), "summary": e.get("summary"), "start": e.get("start"), "end": e.get("end"),
            "location": e.get("location"), "status": e.get("status"), "html_link": e.get("htmlLink"),
            "attendees": [x.get("email") for x in e.get("attendees", [])],
            "meet_link": e.get("hangoutLink")}


async def list_calendars(ctx: ActionContext, _: dict[str, Any]) -> dict[str, Any]:
    res = await call(ctx, "GET", f"{API}/users/me/calendarList", SERVICE)
    return {"calendars": [{"id": c["id"], "summary": c.get("summary"), "primary": c.get("primary", False),
                           "access_role": c.get("accessRole")} for c in res.get("items", [])]}


async def list_events(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    params: dict[str, Any] = {
        "singleEvents": "true", "orderBy": "startTime",
        "timeMin": data.get("time_min") or datetime.now(timezone.utc).isoformat(),
        "maxResults": clamp(data.get("max_results"), 25, 1, 250),
    }
    if data.get("time_max"):
        params["timeMax"] = data["time_max"]
    if data.get("query"):
        params["q"] = data["query"]
    if data.get("page_token"):
        params["pageToken"] = data["page_token"]
    res = await call(ctx, "GET", f"{API}/calendars/{_cal(data)}/events", SERVICE, params=params)
    return {"events": [_event(e) for e in res.get("items", [])], "time_zone": res.get("timeZone"),
            "next_page_token": res.get("nextPageToken")}


async def create_event(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    require(data, "summary", "start", "end")
    tz = data.get("time_zone")
    body: dict[str, Any] = {"summary": data["summary"], "start": _when(data["start"], tz),
                            "end": _when(data["end"], tz)}
    for k in ("description", "location"):
        if data.get(k):
            body[k] = data[k]
    if data.get("attendees"):
        body["attendees"] = [{"email": e} for e in data["attendees"]]
    params: dict[str, Any] = {"sendUpdates": "all" if data.get("notify_attendees") else "none"}
    if data.get("add_meet_link"):
        body["conferenceData"] = {"createRequest": {"requestId": f"linkhub-{uuid.uuid4().hex}",
                                                    "conferenceSolutionKey": {"type": "hangoutsMeet"}}}
        params["conferenceDataVersion"] = 1
    e = await call(ctx, "POST", f"{API}/calendars/{_cal(data)}/events", SERVICE, params=params, json=body)
    return _event(e)


async def delete_event(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    require(data, "event_id")
    await call(ctx, "DELETE", f"{API}/calendars/{_cal(data)}/events/{quote(data['event_id'], safe='')}", SERVICE,
               params={"sendUpdates": "all" if data.get("notify_attendees") else "none"})
    return {"deleted": True, "event_id": data["event_id"]}
