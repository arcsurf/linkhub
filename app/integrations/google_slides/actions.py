"""Google Slides API v1."""

from __future__ import annotations

import uuid
from typing import Any

from app.sdk import ActionContext
from app.sdk.http import call, require

API = "https://slides.googleapis.com/v1/presentations"
SERVICE = "Google Slides"


def _url(pid: str) -> str:
    return f"https://docs.google.com/presentation/d/{pid}/edit"


def _texts(elements: list[dict[str, Any]]) -> list[str]:
    out = []
    for el in elements:
        runs = ((el.get("shape") or {}).get("text") or {}).get("textElements", [])
        text = "".join((r.get("textRun") or {}).get("content", "") for r in runs).strip()
        if text:
            out.append(text)
    return out


async def get_presentation(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    require(data, "presentation_id")
    p = await call(ctx, "GET", f"{API}/{data['presentation_id']}", SERVICE)
    return {"presentation_id": p.get("presentationId"), "title": p.get("title"), "url": _url(p.get("presentationId", "")),
            "slides": [{"index": i + 1, "object_id": s.get("objectId"), "texts": _texts(s.get("pageElements", []))}
                       for i, s in enumerate(p.get("slides", []))]}


async def create_presentation(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    require(data, "title")
    p = await call(ctx, "POST", API, SERVICE, json={"title": data["title"]})
    return {"presentation_id": p["presentationId"], "url": _url(p["presentationId"])}


async def add_slide(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    require(data, "presentation_id")
    sid, tid, bid = (f"lh_{uuid.uuid4().hex[:12]}" for _ in range(3))
    reqs: list[dict[str, Any]] = [{"createSlide": {
        "objectId": sid, "slideLayoutReference": {"predefinedLayout": "TITLE_AND_BODY"},
        "placeholderIdMappings": [{"layoutPlaceholder": {"type": "TITLE"}, "objectId": tid},
                                  {"layoutPlaceholder": {"type": "BODY"}, "objectId": bid}]}}]
    if data.get("title"):
        reqs.append({"insertText": {"objectId": tid, "text": data["title"]}})
    if data.get("body"):
        reqs.append({"insertText": {"objectId": bid, "text": data["body"]}})
    await call(ctx, "POST", f"{API}/{data['presentation_id']}:batchUpdate", SERVICE, json={"requests": reqs})
    return {"slide_id": sid, "url": _url(data["presentation_id"])}
