"""Google Meet REST API v2: crear salas y ver reuniones pasadas."""

from __future__ import annotations

from typing import Any

from app.sdk import ActionContext
from app.sdk.http import call, require
from app.sdk.schema import clamp

API = "https://meet.googleapis.com/v2"
SERVICE = "Google Meet"


def _space(s: dict[str, Any]) -> dict[str, Any]:
    return {"name": s.get("name"), "meeting_uri": s.get("meetingUri"), "meeting_code": s.get("meetingCode"),
            "access_type": (s.get("config") or {}).get("accessType")}


async def create_meeting(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    body: dict[str, Any] = {}
    if data.get("access_type"):
        body["config"] = {"accessType": data["access_type"]}
    return _space(await call(ctx, "POST", f"{API}/spaces", SERVICE, json=body))


async def get_meeting(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    require(data, "space")
    name = data["space"] if str(data["space"]).startswith("spaces/") else f"spaces/{data['space']}"
    return _space(await call(ctx, "GET", f"{API}/{name}", SERVICE))


async def list_past_meetings(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    res = await call(ctx, "GET", f"{API}/conferenceRecords", SERVICE,
                     params={"pageSize": clamp(data.get("limit"), 10, 1, 100)})
    return {"meetings": [{"name": r.get("name"), "space": r.get("space"), "start": r.get("startTime"),
                          "end": r.get("endTime")} for r in res.get("conferenceRecords", [])]}
