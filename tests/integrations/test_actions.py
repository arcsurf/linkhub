"""Acciones de cada integración contra APIs simuladas: qué se manda y qué se devuelve."""

import base64
import email
import json
from urllib.parse import parse_qs

import pytest

from app.core.errors import HubError

from .conftest import Router, connect

pytestmark = pytest.mark.anyio
body = Router.body


# ------------------------------------------------------------------ Google
async def test_gmail_send_builds_mime(ihub, api):
    connect(ihub, "gmail")
    api.add("POST", "https://gmail.googleapis.com/gmail/v1/users/me/messages/send", {"id": "m1", "threadId": "t1"})
    out = await ihub.execute("gmail", "send_email", {"to": ["a@x.com", "b@x.com"], "subject": "Hola ñ",
                                                     "body": "Cuerpo"}, confirm=True)
    assert out["output"]["id"] == "m1"
    raw = body(api.last("POST", "https://gmail.googleapis.com/gmail/v1/users/me/messages/send"))["raw"]
    msg = email.message_from_bytes(base64.urlsafe_b64decode(raw))
    assert msg["To"] == "a@x.com, b@x.com" and "Hola" in str(msg["Subject"])
    assert "Cuerpo" in msg.get_payload(decode=True).decode()


async def test_gmail_requires_confirmation_and_reads(ihub, api):
    connect(ihub, "gmail")
    with pytest.raises(HubError) as e:
        await ihub.execute("gmail", "send_email", {"to": "a@x.com", "subject": "s", "body": "b"})
    assert e.value.code == "confirmation_required"
    g = "https://gmail.googleapis.com/gmail/v1/users/me/messages"
    api.add("GET", g, {"messages": [{"id": "m1"}], "resultSizeEstimate": 1})
    api.add("GET", f"{g}/m1", {"id": "m1", "threadId": "t", "snippet": "hola", "payload": {
        "headers": [{"name": "From", "value": "Ana <ana@x.com>"}, {"name": "Subject", "value": "Asunto"}],
        "mimeType": "multipart/alternative",
        "parts": [{"mimeType": "text/plain", "body": {"data": base64.urlsafe_b64encode(b"texto plano").decode()}}]}})
    listing = await ihub.execute("gmail", "list_messages", {"query": "is:unread"})
    assert listing["output"]["messages"][0]["subject"] == "Asunto"
    assert api.last("GET", g).url.params["q"] == "is:unread"
    full = await ihub.execute("gmail", "get_message", {"message_id": "m1"})
    assert full["output"]["body_text"] == "texto plano"


async def test_drive_upload_multipart(ihub, api):
    connect(ihub, "google_drive")
    api.add("POST", "https://www.googleapis.com/upload/drive/v3/files", {"id": "f1", "name": "a.txt"})
    out = await ihub.execute("google_drive", "upload_file", {"name": "a.txt", "content": "hola", "folder_id": "F"},
                             confirm=True)
    assert out["output"]["id"] == "f1"
    req = api.last("POST", "https://www.googleapis.com/upload/drive/v3/files")
    assert req.url.params["uploadType"] == "multipart"
    assert b'"parents": ["F"]' in req.content and b"hola" in req.content


async def test_calendar_all_day_and_timed(ihub, api):
    connect(ihub, "google_calendar")
    url = "https://www.googleapis.com/calendar/v3/calendars/primary/events"
    api.add("POST", url, lambda r: __import__("httpx").Response(200, json={"id": "e1", **json.loads(r.content)}))
    out = await ihub.execute("google_calendar", "create_event",
                             {"summary": "Feriado", "start": "2026-12-25", "end": "2026-12-26"}, confirm=True)
    assert out["output"]["start"] == {"date": "2026-12-25"}
    await ihub.execute("google_calendar", "create_event",
                       {"summary": "Call", "start": "2026-11-25T10:00:00-03:00", "end": "2026-11-25T11:00:00-03:00",
                        "attendees": ["a@x.com"], "add_meet_link": True}, confirm=True)
    req = api.last("POST", url)
    assert body(req)["start"] == {"dateTime": "2026-11-25T10:00:00-03:00"}
    assert req.url.params["conferenceDataVersion"] == "1"
    with pytest.raises(HubError) as e:
        await ihub.execute("google_calendar", "create_event", {"summary": "x", "start": "mañana", "end": "x"},
                           confirm=True)
    assert "ISO 8601" in e.value.message


async def test_sheets_append_validates_rows(ihub, api):
    connect(ihub, "google_sheets")
    url = "https://sheets.googleapis.com/v4/spreadsheets/S1/values/Hoja1%21A1:append"
    api.add("POST", url, {"updates": {"updatedRange": "Hoja1!A5:B5", "updatedRows": 1}})
    out = await ihub.execute("google_sheets", "append_rows", {"spreadsheet_id": "S1", "range": "Hoja1!A1",
                                                              "values": [["a", 1]]}, confirm=True)
    assert out["output"]["updated_rows"] == 1
    assert api.last("POST", url).url.params["valueInputOption"] == "USER_ENTERED"
    with pytest.raises(HubError):
        await ihub.execute("google_sheets", "append_rows", {"spreadsheet_id": "S1", "range": "A1", "values": ["a"]},
                           confirm=True)


async def test_docs_create_with_text_and_read(ihub, api):
    connect(ihub, "google_docs")
    d = "https://docs.googleapis.com/v1/documents"
    api.add("POST", d, {"documentId": "D1", "title": "Notas"})
    api.add("POST", f"{d}/D1:batchUpdate", {})
    api.add("GET", f"{d}/D1", {"documentId": "D1", "title": "Notas", "body": {"content": [
        {"paragraph": {"elements": [{"textRun": {"content": "Hola\n"}}]}},
        {"table": {"tableRows": [{"tableCells": [{"content": [{"paragraph": {"elements": [{"textRun": {"content": "celda"}}]}}]}]}]}}]}})
    out = await ihub.execute("google_docs", "create_document", {"title": "Notas", "text": "Hola"}, confirm=True)
    assert out["output"]["url"].endswith("/D1/edit")
    assert body(api.last("POST", f"{d}/D1:batchUpdate"))["requests"][0]["insertText"]["text"] == "Hola"
    doc = await ihub.execute("google_docs", "get_document", {"document_id": "D1"})
    assert doc["output"]["text"] == "Hola\ncelda"


async def test_youtube_update_keeps_snippet(ihub, api):
    connect(ihub, "youtube")
    v = "https://www.googleapis.com/youtube/v3/videos"
    api.add("GET", v, {"items": [{"id": "V1", "snippet": {"title": "Viejo", "description": "d", "categoryId": "22",
                                                          "channelTitle": "no se manda"}, "status": {"privacyStatus": "private"}}]})
    api.add("PUT", v, lambda r: __import__("httpx").Response(200, json=json.loads(r.content)))
    out = await ihub.execute("youtube", "update_video_metadata", {"video_id": "V1", "title": "Nuevo",
                                                                  "privacy_status": "public"}, confirm=True)
    assert out["output"] == {"video_id": "V1", "title": "Nuevo", "privacy": "public"}
    sent = body(api.last("PUT", v))
    assert sent["snippet"] == {"title": "Nuevo", "description": "d", "categoryId": "22"}
    assert api.last("PUT", v).url.params["part"] == "snippet,status"


# ------------------------------------------------------------------ Microsoft
async def test_outlook_send_mail(ihub, api):
    connect(ihub, "outlook")
    api.add("POST", "https://graph.microsoft.com/v1.0/me/sendMail", status=202)
    await ihub.execute("outlook", "send_mail", {"to": "a@x.com", "subject": "S", "body": "B"}, confirm=True)
    sent = body(api.last("POST", "https://graph.microsoft.com/v1.0/me/sendMail"))
    assert sent["message"]["toRecipients"] == [{"emailAddress": {"address": "a@x.com"}}]
    assert sent["message"]["body"] == {"contentType": "Text", "content": "B"}


async def test_onedrive_upload_path(ihub, api):
    connect(ihub, "onedrive")
    url = "https://graph.microsoft.com/v1.0/me/drive/root:/Notas/hoy%201.txt:/content"
    api.add("PUT", url, {"id": "i1", "name": "hoy 1.txt", "file": {}})
    out = await ihub.execute("onedrive", "upload_file", {"path": "/Notas/hoy 1.txt", "content": "x"}, confirm=True)
    assert out["output"]["name"] == "hoy 1.txt" and out["output"]["is_folder"] is False
    assert api.last("PUT", url).url.params["@microsoft.graph.conflictBehavior"] == "rename"


async def test_excel_append_rows_to_table(ihub, api):
    connect(ihub, "excel")
    url = "https://graph.microsoft.com/v1.0/me/drive/root:/Finanzas/gastos.xlsx:/workbook/tables/Tabla1/rows"
    api.add("POST", url, {"index": 9})
    out = await ihub.execute("excel", "append_rows", {"path": "Finanzas/gastos.xlsx", "table": "Tabla1",
                                                      "values": [["café", 3.5]]}, confirm=True)
    assert out["output"] == {"appended": 1, "index": 9}
    with pytest.raises(HubError) as e:
        await ihub.execute("excel", "append_rows", {"table": "T", "values": [["x"]]}, confirm=True)
    assert "path" in e.value.message


async def test_todo_uses_default_list(ihub, api):
    connect(ihub, "microsoft_todo")
    g = "https://graph.microsoft.com/v1.0/me/todo/lists"
    api.add("GET", g, {"value": [{"id": "other"}, {"id": "DEF", "wellknownListName": "defaultList"}]})
    api.add("POST", f"{g}/DEF/tasks", {"id": "t1", "title": "Comprar", "status": "notStarted"})
    out = await ihub.execute("microsoft_todo", "create_task", {"title": "Comprar", "due": "2026-12-01"}, confirm=True)
    assert out["output"]["id"] == "t1"
    assert body(api.last("POST", f"{g}/DEF/tasks"))["dueDateTime"] == {"dateTime": "2026-12-01T00:00:00", "timeZone": "UTC"}


# ------------------------------------------------------------------ Social
async def test_facebook_page_post_uses_page_token(ihub, api):
    connect(ihub, "facebook_pages", {"access_token": "user", "pages": {"123": {"name": "P", "access_token": "ptok"}}})
    api.add("POST", "https://graph.facebook.com/v23.0/123/feed", {"id": "123_456"})
    out = await ihub.execute("facebook_pages", "create_page_post", {"page_id": "123", "message": "Hola"}, confirm=True)
    assert out["output"]["post_id"] == "123_456"
    form = parse_qs(api.last("POST", "https://graph.facebook.com/v23.0/123/feed").content.decode())
    assert form["access_token"] == ["ptok"] and form["message"] == ["Hola"]
    with pytest.raises(HubError) as e:
        await ihub.execute("facebook_pages", "create_page_post", {"page_id": "999", "message": "x"}, confirm=True)
    assert "999" in e.value.message


async def test_reddit_submit_reports_errors(ihub, api):
    connect(ihub, "reddit")
    api.add("POST", "https://oauth.reddit.com/api/submit",
            {"json": {"errors": [["SUBREDDIT_NOTALLOWED", "no podés", "sr"]]}})
    with pytest.raises(HubError) as e:
        await ihub.execute("reddit", "submit_post", {"subreddit": "r/test", "title": "t", "text": "x"}, confirm=True)
    assert "SUBREDDIT_NOTALLOWED" in e.value.message
    form = parse_qs(api.last("POST", "https://oauth.reddit.com/api/submit").content.decode())
    assert form["sr"] == ["test"] and form["kind"] == ["self"]


async def test_pinterest_create_pin(ihub, api):
    connect(ihub, "pinterest")
    api.add("POST", "https://api.pinterest.com/v5/pins", {"id": "P1"})
    out = await ihub.execute("pinterest", "create_pin", {"board_id": "B", "image_url": "https://img.example.com/a.jpg",
                                                         "title": "T"}, confirm=True)
    assert out["output"]["url"] == "https://www.pinterest.com/pin/P1/"
    assert body(api.last("POST", "https://api.pinterest.com/v5/pins"))["media_source"]["url"] == "https://img.example.com/a.jpg"


async def test_x_post_length_and_reply(ihub, api):
    connect(ihub, "x", {"access_token": "t", "username": "ari"})
    api.add("POST", "https://api.x.com/2/tweets", {"data": {"id": "99", "text": "hola"}})
    with pytest.raises(HubError) as e:
        await ihub.execute("x", "create_post", {"text": "a" * 281}, confirm=True)
    assert "280" in e.value.message
    out = await ihub.execute("x", "create_post", {"text": "hola https://example.com/" + "x" * 200,
                                                  "reply_to_id": "5"}, confirm=True)
    assert out["output"]["url"] == "https://x.com/ari/status/99"
    assert body(api.last("POST", "https://api.x.com/2/tweets"))["reply"] == {"in_reply_to_tweet_id": "5"}


async def test_postiz_schedule(ihub, api):
    connect(ihub, "postiz", {"access_token": "pos_abc"})
    api.add("POST", "https://api.postiz.com/public/v1/posts", [{"postId": "p1"}])
    out = await ihub.execute("postiz", "create_post", {"channel_ids": ["c1"], "content": "Hola",
                                                       "date": "2026-12-01T12:00:00Z"}, confirm=True)
    assert out["output"]["mode"] == "schedule"
    req = api.last("POST", "https://api.postiz.com/public/v1/posts")
    assert req.headers["authorization"] == "pos_abc"
    assert body(req)["posts"][0]["integration"] == {"id": "c1"}


def test_x_weighted_len_counts_urls_after_newlines_as_23():
    from app.integrations.x.actions import _weighted_len
    assert _weighted_len("hola https://example.com/una/ruta/larguisima") == 5 + 23
    assert _weighted_len("texto\n\nhttps://example.com/una/ruta/larguisima\n\n#tag") == 7 + 23 + 6
    assert _weighted_len("🌱x") == 3
