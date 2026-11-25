"""Integraciones nuevas: Google (Slides, Meet, Forms, Contactos, Search Console, Analytics), Microsoft (Teams,
OneNote, SharePoint) y proveedores nuevos (Notion, Slack, Dropbox, GitLab)."""

import json
from urllib.parse import parse_qs, urlparse

import httpx
import pytest

from app.core.errors import HubError
from app.core.tenancy import DEFAULT_TENANT as T

from .conftest import Router, connect

pytestmark = pytest.mark.anyio
body = Router.body


def _q(url: str) -> dict:
    return {k: v[0] for k, v in parse_qs(urlparse(url).query).items()}


# ------------------------------------------------------------------ OAuth de los proveedores nuevos
async def test_slack_uses_user_scope_and_user_token(ihub, api):
    ihub.repo.set_provider_app(T, "slack", "sid", "ssecret")
    q = _q(ihub.oauth_start_url("slack"))
    assert "scope" not in q and "chat:write" in q["user_scope"] and "," in q["user_scope"]
    api.add("POST", "https://slack.com/api/oauth.v2.access", {
        "ok": True, "access_token": "xoxb-bot", "team": {"name": "Casita"},
        "authed_user": {"id": "U1", "access_token": "xoxp-user", "scope": "chat:write"}})
    api.add("GET", "https://slack.com/api/auth.test", {"ok": True, "user": "ariel", "team": "Casita"})
    res = await ihub.oauth_callback("slack", "c", q["state"])
    assert res["account_label"] == "ariel · Casita"
    creds = ihub.repo.get_connection(T, "slack")["credentials"]
    assert creds["access_token"] == "xoxp-user" and creds["team"] == "Casita"


async def test_notion_json_basic_token_and_gitlab_pkce(ihub, api):
    ihub.repo.set_provider_app(T, "notion", "nid", "nsecret")
    q = _q(ihub.oauth_start_url("notion"))
    assert q["owner"] == "user" and "scope" not in q
    api.add("POST", "https://api.notion.com/v1/oauth/token", {"access_token": "ntn_x", "workspace_name": "WS"})
    api.add("GET", "https://api.notion.com/v1/users/me",
            {"bot": {"owner": {"user": {"name": "Ariel"}}, "workspace_name": "WS"}})
    res = await ihub.oauth_callback("notion", "c", q["state"])
    assert res["account_label"] == "Ariel · WS"
    req = api.last("POST", "https://api.notion.com/v1/oauth/token")
    assert req.headers["authorization"].startswith("Basic ") and json.loads(req.content)["code"] == "c"

    ihub.repo.set_provider_app(T, "gitlab", "gid", "gsecret")
    g = _q(ihub.oauth_start_url("gitlab"))
    assert g["code_challenge_method"] == "S256" and set(g["scope"].split()) == {"read_user", "api"}
    d = _q((ihub.repo.set_provider_app(T, "dropbox", "did", "ds"), ihub.oauth_start_url("dropbox"))[1])
    assert d["token_access_type"] == "offline"


async def test_new_providers_appear_in_settings_and_check_patterns(ihub, api):
    ihub.repo.set_provider_app(T, "slack", "sid", "bad")
    api.add("GET", "https://slack.com/oauth/v2/authorize", httpx.Response(200, text="<html>ok</html>"))
    # Slack no es concluyente por el token (valida el código antes que el cliente): se pide la prueba con login
    api.add("POST", "https://slack.com/api/oauth.v2.access", {"ok": False, "error": "invalid_code"})
    res = await ihub.oauth.run_check("slack")
    assert res["status"] == "warn" and "Probar con inicio de sesión" in res["checks"][0]["detail"]


# ------------------------------------------------------------------ Google
async def test_slides_add_slide(ihub, api):
    connect(ihub, "google_slides")
    url = "https://slides.googleapis.com/v1/presentations/P1:batchUpdate"
    api.add("POST", url, {})
    await ihub.execute("google_slides", "add_slide", {"presentation_id": "P1", "title": "Hola", "body": "Texto"},
                       confirm=True)
    reqs = body(api.last("POST", url))["requests"]
    assert reqs[0]["createSlide"]["slideLayoutReference"]["predefinedLayout"] == "TITLE_AND_BODY"
    assert [r["insertText"]["text"] for r in reqs[1:]] == ["Hola", "Texto"]


async def test_meet_create_and_forms_responses(ihub, api):
    connect(ihub, "google_meet")
    api.add("POST", "https://meet.googleapis.com/v2/spaces",
            {"name": "spaces/abc", "meetingUri": "https://meet.google.com/abc-defg-hij", "meetingCode": "abc-defg-hij"})
    out = await ihub.execute("google_meet", "create_meeting", {}, confirm=True)
    assert out["output"]["meeting_uri"] == "https://meet.google.com/abc-defg-hij"

    connect(ihub, "google_forms")
    f = "https://forms.googleapis.com/v1/forms/F1"
    api.add("GET", f, {"formId": "F1", "info": {"title": "Encuesta"}, "items": [
        {"title": "¿Nombre?", "questionItem": {"question": {"questionId": "q1"}}}]})
    api.add("GET", f"{f}/responses", {"responses": [{"responseId": "r1", "answers": {
        "q1": {"textAnswers": {"answers": [{"value": "Ana"}]}}}}]})
    out = await ihub.execute("google_forms", "list_responses", {"form_id": "F1"})
    assert out["output"]["responses"][0]["answers"] == {"¿Nombre?": "Ana"}


async def test_search_console_and_analytics(ihub, api):
    connect(ihub, "google_search_console")
    url = "https://www.googleapis.com/webmasters/v3/sites/sc-domain%3Aejemplo.com/searchAnalytics/query"
    api.add("POST", url, {"rows": [{"keys": ["linkhub"], "clicks": 10, "impressions": 100, "ctr": 0.1, "position": 3.21}]})
    out = await ihub.execute("google_search_console", "query_performance", {"site_url": "sc-domain:ejemplo.com"})
    assert out["output"]["rows"][0]["position"] == 3.2 and body(api.last("POST", url))["dimensions"] == ["query"]
    with pytest.raises(HubError):
        await ihub.execute("google_search_console", "query_performance", {"site_url": "x", "dimensions": ["mal"]})

    connect(ihub, "google_analytics")
    ga = "https://analyticsdata.googleapis.com/v1beta/properties/123:runReport"
    api.add("POST", ga, {"rowCount": 1, "rows": [{"dimensionValues": [{"value": "AR"}],
                                                   "metricValues": [{"value": "42"}, {"value": "50"}]}]})
    out = await ihub.execute("google_analytics", "run_report", {"property_id": "123", "dimensions": ["country"]})
    assert out["output"]["rows"] == [{"country": "AR", "activeUsers": "42", "sessions": "50"}]


async def test_contacts_search_warms_up_cache(ihub, api):
    connect(ihub, "google_contacts")
    url = "https://people.googleapis.com/v1/people:searchContacts"
    api.add("GET", url, {"results": [{"person": {"resourceName": "people/c1", "names": [{"displayName": "Ana"}],
                                                 "emailAddresses": [{"value": "ana@x.com"}]}}]})
    out = await ihub.execute("google_contacts", "search_contacts", {"query": "ana"})
    assert out["output"]["contacts"][0]["emails"] == ["ana@x.com"]
    assert [c.url.params["query"] for c in api.calls if c.url.path.endswith("searchContacts")] == ["", "ana"]


# ------------------------------------------------------------------ Microsoft
async def test_teams_send_and_onenote_create(ihub, api):
    connect(ihub, "microsoft_teams")
    url = "https://graph.microsoft.com/v1.0/teams/T1/channels/19%3Aabc%40thread.tacv2/messages"
    api.add("POST", url, {"id": "m1", "body": {"contentType": "text", "content": "Hola"}, "from": {"user": {"displayName": "Ariel"}}})
    out = await ihub.execute("microsoft_teams", "send_channel_message",
                             {"team_id": "T1", "channel_id": "19:abc@thread.tacv2", "text": "Hola"}, confirm=True)
    assert out["output"]["text"] == "Hola" and body(api.last("POST", url))["body"]["contentType"] == "text"

    connect(ihub, "onenote")
    on = "https://graph.microsoft.com/v1.0/me/onenote/sections/S1/pages"
    api.add("POST", on, {"id": "p1", "title": "Ideas"})
    await ihub.execute("onenote", "create_page", {"section_id": "S1", "title": "Ideas <1>", "text": "uno\ndos"},
                       confirm=True)
    req = api.last("POST", on)
    assert req.headers["content-type"] == "text/html"
    assert b"<title>Ideas &lt;1&gt;</title>" in req.content and b"<p>dos</p>" in req.content


async def test_sharepoint_search_files(ihub, api):
    connect(ihub, "sharepoint")
    url = "https://graph.microsoft.com/v1.0/sites/site1/drive/root/search(q='informe%20anual')"
    api.add("GET", url, {"value": [{"id": "i1", "name": "informe.docx", "file": {}}]})
    out = await ihub.execute("sharepoint", "search_files", {"site_id": "site1", "query": "informe anual"})
    assert out["output"]["items"][0]["name"] == "informe.docx"


# ------------------------------------------------------------------ Notion, Slack, Dropbox, GitLab
async def test_notion_page_text_and_append(ihub, api):
    connect(ihub, "notion")
    n = "https://api.notion.com/v1"
    api.add("GET", f"{n}/pages/PG", {"object": "page", "id": "PG", "url": "u", "properties": {
        "title": {"type": "title", "title": [{"plain_text": "Plan"}]}}})
    api.add("GET", f"{n}/blocks/PG/children", {"results": [
        {"type": "heading_2", "heading_2": {"rich_text": [{"plain_text": "Metas"}]}},
        {"type": "to_do", "to_do": {"checked": True, "rich_text": [{"plain_text": "Deploy"}]}}]})
    out = (await ihub.execute("notion", "get_page", {"page_id": "PG"}))["output"]
    assert out["title"] == "Plan" and out["text"] == "## Metas\n[x] Deploy"
    assert api.last("GET", f"{n}/pages/PG").headers["notion-version"] == "2022-06-28"
    api.add("PATCH", f"{n}/blocks/PG/children", {})
    await ihub.execute("notion", "append_text", {"page_id": "PG", "text": "a\n\nb"}, confirm=True)
    assert len(body(api.last("PATCH", f"{n}/blocks/PG/children"))["children"]) == 2


async def test_slack_errors_become_actionable(ihub, api):
    connect(ihub, "slack")
    api.add("POST", "https://slack.com/api/chat.postMessage", {"ok": False, "error": "channel_not_found"})
    with pytest.raises(HubError) as e:
        await ihub.execute("slack", "send_message", {"channel": "C1", "text": "hola"}, confirm=True)
    assert "channel_not_found" in e.value.message
    api.add("GET", "https://slack.com/api/conversations.list", {"ok": False, "error": "token_revoked"})
    with pytest.raises(HubError) as e:
        await ihub.execute("slack", "list_channels", {})
    assert e.value.code == "needs_reauth"


async def test_dropbox_upload_and_gitlab_issue(ihub, api):
    connect(ihub, "dropbox")
    up = "https://content.dropboxapi.com/2/files/upload"
    api.add("POST", up, {"name": "hoy.txt", "path_display": "/Notas/hoy.txt", "size": 4})
    out = await ihub.execute("dropbox", "upload_file", {"path": "Notas/hoy.txt", "content": "hola"}, confirm=True)
    assert out["output"]["path"] == "/Notas/hoy.txt"
    assert json.loads(api.last("POST", up).headers["dropbox-api-arg"]) == {"path": "/Notas/hoy.txt", "mode": "add",
                                                                         "autorename": True}
    connect(ihub, "gitlab")
    gl = "https://gitlab.com/api/v4/projects/grupo%2Fproyecto/issues"
    api.add("POST", gl, {"iid": 5, "web_url": "https://gitlab.com/grupo/proyecto/-/issues/5"})
    out = await ihub.execute("gitlab", "create_issue", {"project": "grupo/proyecto", "title": "Bug",
                                                        "labels": ["bug", "p1"]}, confirm=True)
    assert out["output"]["iid"] == 5 and body(api.last("POST", gl))["labels"] == "bug,p1"
