"""Lector de feeds RSS y Atom de cualquier sitio público (con protección contra SSRF)."""

from __future__ import annotations

import html
import re
from typing import Any

from app.sdk import ActionContext, ActionError
from app.sdk.http import require
from app.sdk.public import fetch_public_url, parse_xml, strip_ns
from app.sdk.schema import clamp


def _clean(s: str | None, limit: int) -> str:
    text = html.unescape(re.sub(r"<[^>]+>", " ", s or ""))
    return re.sub(r"\s+", " ", text).strip()[:limit]


def _child(el, *names: str):
    for c in el:
        if strip_ns(c.tag) in names:
            return c
    return None


def _text(el, *names: str) -> str | None:
    c = _child(el, *names)
    return c.text.strip() if c is not None and c.text else None


async def read_feed(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    require(data, "url")
    limit = clamp(data.get("limit"), 10, 1, 50)
    chars = clamp(data.get("summary_chars"), 500, 0, 5000)
    resp = await fetch_public_url(ctx, str(data["url"]),
                                  accept="application/rss+xml, application/atom+xml, application/xml, text/xml")
    root = parse_xml(resp.content)
    kind = strip_ns(root.tag)
    items: list[dict[str, Any]] = []
    if kind == "rss" or kind == "RDF":
        channel = _child(root, "channel") if kind == "rss" else root
        if channel is None:
            raise ActionError("Feed RSS sin <channel>")
        title = _text(channel, "title")
        entries = [e for e in (channel if kind == "rss" else root) if strip_ns(e.tag) == "item"]
        for e in entries[:limit]:
            items.append({"title": _text(e, "title"), "link": _text(e, "link"),
                          "published": _text(e, "pubDate", "date"),
                          "summary": _clean(_text(e, "description", "encoded"), chars)})
    elif kind == "feed":
        title = _text(root, "title")
        for e in [e for e in root if strip_ns(e.tag) == "entry"][:limit]:
            link = next((l.get("href") for l in e if strip_ns(l.tag) == "link"
                         and l.get("rel", "alternate") == "alternate"), None)
            items.append({"title": _text(e, "title"), "link": link,
                          "published": _text(e, "published", "updated"),
                          "summary": _clean(_text(e, "summary", "content"), chars)})
    else:
        raise ActionError("La URL no es un feed RSS ni Atom (buscá el link al feed en el sitio, p. ej. /feed o /rss)")
    return {"feed_title": title, "url": str(resp.request.url), "items": items}
