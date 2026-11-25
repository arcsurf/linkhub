"""Discord, Telegram, Trello, Threads, Giphy y subtítulos de YouTube."""

import json
import time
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


# ------------------------------------------------------------------ apps con credenciales de la plataforma
async def test_telegram_app_credentials(ihub, api):
    st = ihub.connection_state(ihub._integration("telegram"))
    assert st["state"] == "needs_app_credentials" and not st["can_execute"]
    with pytest.raises(HubError) as e:
        await ihub.execute("telegram", "get_bot", {})
    assert e.value.code == "needs_app_credentials"
    ihub.apps.save("telegram", "", "", {"bot_token": "123:ABC"})
    assert ihub.connection_state(ihub._integration("telegram"))["state"] == "healthy"
    assert "telegram" in {i["integration_id"] for i in ihub.list_integrations(connected_only=True)["items"]}
    api.add("POST", "https://api.telegram.org/bot123:ABC/sendMessage",
            {"ok": True, "result": {"message_id": 7, "chat": {"id": 42}}})
    out = await ihub.execute("telegram", "send_message", {"chat_id": 42, "text": "hola"}, confirm=True)
    assert out["output"] == {"message_id": 7, "chat_id": 42} and out["connection_id"] is None
    assert "123:ABC" not in json.dumps(ihub.get_execution(out["execution_id"]))  # el token no queda en el historial
    api.add("POST", "https://api.telegram.org/bot123:ABC/getMe", {"ok": False, "description": "Unauthorized"}, status=401)
    with pytest.raises(HubError) as e:
        await ihub.execute("telegram", "get_bot", {})
    assert "Unauthorized" in e.value.message


async def test_app_key_check_uses_verify(ihub, api):
    ihub.apps.save("giphy", "", "", {"api_key": "gk"})
    api.add("GET", "https://api.giphy.com/v1/gifs/search", {"data": []})
    res = await ihub.oauth.run_check("giphy")
    assert res["status"] == "ok" and len(res["checks"]) == 1
    with pytest.raises(HubError):
        ihub.oauth.start_test_url("giphy")  # sin inicio de sesión
    api.add("GET", "https://api.giphy.com/v1/gifs/search", {"meta": {"status": 401}}, status=401)
    assert (await ihub.oauth.run_check("giphy"))["status"] == "fail"


async def test_giphy_search(ihub, api):
    ihub.apps.save("giphy", "", "", {"api_key": "gk"})
    api.add("GET", "https://api.giphy.com/v1/gifs/search", {"data": [{"id": "g1", "title": "ok", "url": "u",
                                                                     "images": {"original": {"url": "https://g.gif"}}}]})
    out = await ihub.execute("giphy", "search", {"query": "gato"})
    assert out["output"]["results"][0]["gif"] == "https://g.gif"
    assert api.last("GET", "https://api.giphy.com/v1/gifs/search").url.params["api_key"] == "gk"


def test_app_fields_from_environment(ihub, monkeypatch):
    monkeypatch.setenv("LINKHUB_TELEGRAM_BOT_TOKEN", "9:ENV")
    assert ihub.apps.source("telegram") == "env" and ihub.apps.fields("telegram")["bot_token"] == "9:ENV"
    with pytest.raises(ValueError):
        ihub.apps.save("telegram", "", "", {"bot_token": "x"})


# ------------------------------------------------------------------ Discord (OAuth + token del bot)
async def test_discord_oauth_adds_bot_and_posts_with_bot_token(ihub, api):
    ihub.apps.save("discord", "1234", "dsecret", {"bot_token": "BOT.TOKEN"})
    q = _q(ihub.oauth_start_url("discord"))
    assert set(q["scope"].split()) == {"identify", "guilds", "bot"} and q["permissions"] == str(1024 | 2048 | 65536)
    api.add("POST", "https://discord.com/api/v10/oauth2/token",
            {"access_token": "u", "refresh_token": "r", "expires_in": 604800, "guild": {"id": "G1", "name": "Casita"}})
    api.add("GET", "https://discord.com/api/v10/users/@me", {"id": "U1", "username": "ariel", "global_name": "Ariel"})
    res = await ihub.oauth_callback("discord", "c", q["state"])
    assert res["account_label"] == "Ariel · bot en Casita"
    url = "https://discord.com/api/v10/channels/C9/messages"
    api.add("POST", url, {"id": "M1"})
    out = await ihub.execute("discord", "send_message", {"channel_id": "C9", "content": "hola @everyone"}, confirm=True)
    req = api.last("POST", url)
    assert req.headers["authorization"] == "Bot BOT.TOKEN" and body(req)["allowed_mentions"] == {"parse": []}
    assert out["output"]["url"] == "https://discord.com/channels/G1/C9/M1"
    api.add("GET", "https://discord.com/api/v10/guilds/G1/channels", [{"id": "C9", "name": "general", "type": 0},
                                                                      {"id": "V1", "name": "voz", "type": 2}])
    assert [c["name"] for c in (await ihub.execute("discord", "list_channels", {}))["output"]["channels"]] == ["general"]


async def test_discord_check_includes_bot_token(ihub, api):
    ihub.apps.save("discord", "1234", "s", {"bot_token": "BAD"})
    api.add("POST", "https://discord.com/api/v10/oauth2/token", {"error": "invalid_grant"}, status=400)
    api.add("GET", "https://discord.com/oauth2/authorize", httpx.Response(200, text="<html>ok</html>"))
    api.add("GET", "https://discord.com/api/v10/users/@me", {"message": "401: Unauthorized"}, status=401)
    res = await ihub.oauth.run_check("discord")
    assert res["status"] == "fail" and res["checks"][2]["name"] == "Campos extra"


# ------------------------------------------------------------------ Trello (token en el fragmento)
async def test_trello_fragment_flow(ihub, api):
    ihub.apps.save("trello", "TKEY", "", {})
    url = ihub.oauth_start_url("trello")
    q = _q(url)
    assert url.startswith("https://trello.com/1/authorize?") and q["key"] == "TKEY"
    assert q["return_url"].startswith("https://linkhub.test/oauth/callback/trello?state=")
    assert q["response_type"] == "token" and q["scope"] == "read,write" and "client_id" not in q
    state = _q(q["return_url"])["state"]
    api.add("GET", "https://api.trello.com/1/members/me", {"username": "ariel"})
    res = await ihub.oauth.fragment_callback("trello", state, "TTOKEN")
    assert res["account_label"] == "@ariel"
    assert api.last("GET", "https://api.trello.com/1/members/me").url.params["key"] == "TKEY"
    api.add("POST", "https://api.trello.com/1/cards", {"id": "c1", "url": "https://trello.com/c/1"})
    out = await ihub.execute("trello", "create_card", {"list_id": "L1", "name": "Tarea"}, confirm=True)
    p = api.last("POST", "https://api.trello.com/1/cards").url.params
    assert out["output"]["id"] == "c1" and p["token"] == "TTOKEN" and p["idList"] == "L1"
    with pytest.raises(HubError):  # el state es de un solo uso
        await ihub.oauth.fragment_callback("trello", state, "TTOKEN")


# ------------------------------------------------------------------ Threads
async def test_threads_long_lived_token_and_post(ihub, api):
    ihub.apps.save("threads", "thid", "thsecret")
    q = _q(ihub.oauth_start_url("threads"))
    assert q["scope"] == "threads_basic,threads_content_publish,threads_delete"
    api.add("POST", "https://graph.threads.net/oauth/access_token", {"access_token": "short", "user_id": 77})
    api.add("GET", "https://graph.threads.net/access_token", {"access_token": "long", "expires_in": 5184000})
    api.add("GET", "https://graph.threads.net/v1.0/me", {"id": "77", "username": "couso"})
    res = await ihub.oauth_callback("threads", "c", q["state"])
    assert res["account_label"] == "@couso"
    assert ihub.repo.get_connection(T, "threads")["credentials"]["access_token"] == "long"
    api.add("POST", "https://graph.threads.net/v1.0/me/threads", {"id": "CT1"})
    api.add("POST", "https://graph.threads.net/v1.0/me/threads_publish", {"id": "P1"})
    api.add("GET", "https://graph.threads.net/v1.0/P1", {"permalink": "https://www.threads.net/@couso/post/x"})
    out = await ihub.execute("threads", "create_post", {"text": "hola"}, confirm=True)
    assert out["output"]["url"].endswith("/post/x")
    assert api.last("POST", "https://graph.threads.net/v1.0/me/threads").url.params["media_type"] == "TEXT"
    with pytest.raises(HubError):
        await ihub.execute("threads", "create_post", {"text": "x" * 501}, confirm=True)


async def test_threads_refresh_before_expiry(ihub, api):
    connect(ihub, "threads", {"access_token": "old", "expires_at": time.time() + 3600})
    api.add("GET", "https://graph.threads.net/refresh_access_token", {"access_token": "new", "expires_in": 5184000})
    api.add("GET", "https://graph.threads.net/v1.0/me", {"id": "77", "username": "couso"})
    await ihub.execute("threads", "get_profile", {})
    assert ihub.repo.get_connection(T, "threads")["credentials"]["access_token"] == "new"


# ------------------------------------------------------------------ YouTube: subtítulos de videos propios
async def test_youtube_transcript_own_video(ihub, api):
    connect(ihub, "youtube")
    api.add("GET", "https://www.googleapis.com/youtube/v3/captions", {"items": [
        {"id": "asr1", "snippet": {"language": "es", "trackKind": "asr"}},
        {"id": "man1", "snippet": {"language": "es", "trackKind": "standard"}}]})
    srt = "1\n00:00:00,000 --> 00:00:02,000\nHola a todos\n\n2\n00:00:02,000 --> 00:00:04,000\nbienvenidos\n"
    api.add("GET", "https://www.googleapis.com/youtube/v3/captions/man1", httpx.Response(200, text=srt))
    out = (await ihub.execute("youtube", "get_transcript", {"video_id": "V1", "language": "es"}))["output"]
    assert out["text"] == "Hola a todos bienvenidos" and out["auto_generated"] is False
    api.add("GET", "https://www.googleapis.com/youtube/v3/captions/man1", httpx.Response(403, json={"error": {}}))
    with pytest.raises(HubError) as e:
        await ihub.execute("youtube", "get_transcript", {"video_id": "V1"})
    assert "tus propios videos" in e.value.message
