"""YouTube Data API v3 (tu canal)."""

from __future__ import annotations

from typing import Any

from app.sdk import ActionContext, ActionError
from app.sdk.http import call, require
from app.sdk.schema import clamp

API = "https://www.googleapis.com/youtube/v3"
SERVICE = "YouTube"


async def _my_channel(ctx: ActionContext) -> dict[str, Any]:
    res = await call(ctx, "GET", f"{API}/channels", SERVICE,
                     params={"part": "snippet,statistics,contentDetails", "mine": "true"})
    items = res.get("items") or []
    if not items:
        raise ActionError("La cuenta conectada no tiene un canal de YouTube")
    return items[0]


async def get_my_channel(ctx: ActionContext, _: dict[str, Any]) -> dict[str, Any]:
    ch = await _my_channel(ctx)
    sn, st = ch.get("snippet", {}), ch.get("statistics", {})
    return {"channel_id": ch["id"], "title": sn.get("title"), "custom_url": sn.get("customUrl"),
            "description": sn.get("description"), "subscribers": st.get("subscriberCount"),
            "views": st.get("viewCount"), "videos": st.get("videoCount"),
            "url": f"https://www.youtube.com/channel/{ch['id']}"}


async def list_my_videos(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    ch = await _my_channel(ctx)
    uploads = ch["contentDetails"]["relatedPlaylists"]["uploads"]
    params: dict[str, Any] = {"part": "snippet,contentDetails", "playlistId": uploads,
                              "maxResults": clamp(data.get("max_results"), 20, 1, 50)}
    if data.get("page_token"):
        params["pageToken"] = data["page_token"]
    res = await call(ctx, "GET", f"{API}/playlistItems", SERVICE, params=params)
    ids = [i["contentDetails"]["videoId"] for i in res.get("items", [])]
    stats: dict[str, Any] = {}
    if ids:
        v = await call(ctx, "GET", f"{API}/videos", SERVICE,
                       params={"part": "statistics,status", "id": ",".join(ids)})
        stats = {x["id"]: x for x in v.get("items", [])}
    videos = []
    for i in res.get("items", []):
        vid = i["contentDetails"]["videoId"]
        s = stats.get(vid, {})
        videos.append({"video_id": vid, "title": i["snippet"].get("title"),
                       "published_at": i["contentDetails"].get("videoPublishedAt"),
                       "privacy": (s.get("status") or {}).get("privacyStatus"),
                       "views": (s.get("statistics") or {}).get("viewCount"),
                       "likes": (s.get("statistics") or {}).get("likeCount"),
                       "url": f"https://www.youtube.com/watch?v={vid}"})
    return {"videos": videos, "next_page_token": res.get("nextPageToken")}


async def update_video_metadata(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    require(data, "video_id")
    res = await call(ctx, "GET", f"{API}/videos", SERVICE, params={"part": "snippet,status", "id": data["video_id"]})
    items = res.get("items") or []
    if not items:
        raise ActionError("No existe ese video o no es tuyo")
    video = items[0]
    snippet = video["snippet"]
    # La API exige mandar snippet completo (title + categoryId) en cada update.
    for src, dst in (("title", "title"), ("description", "description"), ("tags", "tags"),
                     ("category_id", "categoryId")):
        if data.get(src) is not None:
            snippet[dst] = data[src]
    body: dict[str, Any] = {"id": video["id"], "snippet": {k: snippet[k] for k in
                            ("title", "description", "tags", "categoryId", "defaultLanguage") if k in snippet}}
    parts = "snippet"
    if data.get("privacy_status"):
        body["status"] = {"privacyStatus": data["privacy_status"]}
        parts += ",status"
    out = await call(ctx, "PUT", f"{API}/videos", SERVICE, params={"part": parts}, json=body)
    return {"video_id": out.get("id"), "title": out.get("snippet", {}).get("title"),
            "privacy": (out.get("status") or {}).get("privacyStatus")}


async def describe_account(ctx: ActionContext) -> str | None:
    try:
        ch = await _my_channel(ctx)
        return ch["snippet"].get("title")
    except ActionError:
        from app.providers.google.common import describe_account as google_account
        return await google_account(ctx)


# ------------------------------------------------------------------ subtítulos (solo videos propios)
async def list_captions(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    require(data, "video_id")
    res = await call(ctx, "GET", f"{API}/captions", SERVICE, params={"part": "snippet", "videoId": data["video_id"]})
    return {"captions": [{"caption_id": c["id"], "language": c["snippet"].get("language"),
                          "name": c["snippet"].get("name"), "kind": c["snippet"].get("trackKind"),
                          "auto_generated": c["snippet"].get("trackKind") == "asr"} for c in res.get("items", [])]}


def _srt_to_text(srt: str) -> str:
    lines = []
    for line in srt.splitlines():
        line = line.strip()
        if not line or line.isdigit() or "-->" in line:
            continue
        if not lines or lines[-1] != line:
            lines.append(line)
    return " ".join(lines)


async def get_transcript(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    require(data, "video_id")
    caps = (await list_captions(ctx, data))["captions"]
    if not caps:
        raise ActionError("Ese video no tiene subtítulos (o no es tuyo: la API solo los da para tus videos)")
    lang = (data.get("language") or "").lower()
    pick = (next((c for c in caps if lang and (c["language"] or "").lower().startswith(lang) and not c["auto_generated"]), None)
            or next((c for c in caps if lang and (c["language"] or "").lower().startswith(lang)), None)
            or next((c for c in caps if not c["auto_generated"]), None) or caps[0])
    resp = await ctx.http.get(f"{API}/captions/{pick['caption_id']}", headers=ctx.bearer(), params={"tfmt": "srt"})
    if resp.status_code == 403:
        raise ActionError("YouTube no permite descargar esos subtítulos: solo se pueden bajar los de tus propios videos",
                          status=403)
    from app.sdk import raise_for_api
    raise_for_api(resp, SERVICE)
    text = _srt_to_text(resp.text)
    limit = 100_000
    return {"video_id": data["video_id"], "language": pick["language"], "auto_generated": pick["auto_generated"],
            "text": text[:limit], "truncated": len(text) > limit}
