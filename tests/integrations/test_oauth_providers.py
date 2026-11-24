"""Flujo OAuth genérico: app compartida por proveedor, PKCE, auth básica, refresh y finalize propio."""

import base64
import json
import time
from urllib.parse import parse_qs, urlparse

import httpx
import pytest

from app.core.errors import HubError
from app.core.tenancy import DEFAULT_TENANT as T

from .conftest import connect

pytestmark = pytest.mark.anyio


def _q(url: str) -> dict:
    return {k: v[0] for k, v in parse_qs(urlparse(url).query).items()}


def _form(req: httpx.Request) -> dict:
    return {k: v[0] for k, v in parse_qs(req.content.decode()).items()}


async def test_google_app_is_shared_and_connects(ihub, api):
    with pytest.raises(HubError) as e:
        ihub.oauth_start_url("gmail")
    assert e.value.code == "needs_app_credentials"
    assert e.value.details["redirect_uri"] == "https://linkhub.test/oauth/callback/google"

    ihub.repo.set_provider_app(T, "google", "gcid", "gsecret")
    gmail = _q(ihub.oauth_start_url("gmail"))
    drive = _q(ihub.oauth_start_url("google_drive"))
    assert gmail["redirect_uri"] == drive["redirect_uri"] == "https://linkhub.test/oauth/callback/google"
    assert gmail["access_type"] == "offline" and gmail["prompt"] == "consent"
    assert "openid" in gmail["scope"] and "gmail.modify" in gmail["scope"] and "drive" not in gmail["scope"]
    assert ihub.connection_state(ihub._integration("google_drive"))["state"] == "not_connected"

    api.add("POST", "https://oauth2.googleapis.com/token",
            {"access_token": "ya29", "refresh_token": "1//r", "expires_in": 3599, "scope": "x"})
    api.add("GET", "https://openidconnect.googleapis.com/v1/userinfo", {"email": "yo@gmail.com"})
    with pytest.raises(HubError) as wrong:
        await ihub.oauth_callback("microsoft", "c", gmail["state"])
    assert wrong.value.code == "invalid_state"
    gmail = _q(ihub.oauth_start_url("gmail"))
    res = await ihub.oauth_callback("google", "code-1", gmail["state"])
    assert res["account_label"] == "yo@gmail.com"
    form = _form(api.last("POST", "https://oauth2.googleapis.com/token"))
    assert form["client_id"] == "gcid" and form["client_secret"] == "gsecret" and form["code"] == "code-1"
    creds = ihub.repo.get_connection(T, "gmail")["credentials"]
    assert creds["refresh_token"] == "1//r" and creds["expires_at"] > time.time()


async def test_google_token_refreshes_when_expired(ihub, api):
    ihub.repo.set_provider_app(T, "google", "gcid", "gsecret")
    connect(ihub, "google_tasks", {"access_token": "old", "refresh_token": "1//r", "expires_at": time.time() - 10})
    api.add("POST", "https://oauth2.googleapis.com/token", {"access_token": "new", "expires_in": 3599})
    api.add("GET", "https://tasks.googleapis.com/tasks/v1/users/@me/lists", {"items": [{"id": "L1", "title": "Mis tareas"}]})
    out = await ihub.execute("google_tasks", "list_task_lists", {})
    assert out["output"]["task_lists"][0]["id"] == "L1"
    form = _form(api.last("POST", "https://oauth2.googleapis.com/token"))
    assert form["grant_type"] == "refresh_token" and form["refresh_token"] == "1//r"
    creds = ihub.repo.get_connection(T, "google_tasks")["credentials"]
    assert creds["access_token"] == "new" and creds["refresh_token"] == "1//r"  # se conserva el refresh_token
    assert api.last("GET", "https://tasks.googleapis.com/tasks/v1/users/@me/lists").headers["authorization"] == "Bearer new"


async def test_revoked_refresh_token_marks_needs_reauth(ihub, api):
    ihub.repo.set_provider_app(T, "microsoft", "mcid", "msecret")
    cid = connect(ihub, "outlook", {"access_token": "old", "refresh_token": "bad", "expires_at": time.time() - 10})
    api.add("POST", "https://login.microsoftonline.com/common/oauth2/v2.0/token", {"error": "invalid_grant"}, status=400)
    with pytest.raises(HubError) as e:
        await ihub.execute("outlook", "list_messages", {})
    assert e.value.code == "needs_reauth"
    assert ihub.repo.get_connection(T, "outlook", cid)["status"] == "needs_reauth"


async def test_x_uses_pkce_and_basic_auth(ihub, api):
    ihub.repo.set_provider_app(T, "x", "xcid", "xsecret")
    q = _q(ihub.oauth_start_url("x"))
    assert q["code_challenge_method"] == "S256" and len(q["code_challenge"]) >= 43
    assert set(q["scope"].split()) == {"users.read", "tweet.read", "offline.access", "tweet.write"}
    api.add("POST", "https://api.x.com/2/oauth2/token", {"access_token": "xa", "refresh_token": "xr", "expires_in": 7200})
    api.add("GET", "https://api.x.com/2/users/me", {"data": {"id": "1", "username": "ari"}})
    res = await ihub.oauth_callback("x", "c", q["state"])
    assert res["account_label"] == "@ari"
    req = api.last("POST", "https://api.x.com/2/oauth2/token")
    assert req.headers["authorization"] == "Basic " + base64.b64encode(b"xcid:xsecret").decode()
    form = _form(req)
    assert form["code_verifier"] and "client_secret" not in form
    assert ihub.repo.get_connection(T, "x")["credentials"]["username"] == "ari"


async def test_reddit_basic_auth_and_permanent(ihub, api):
    ihub.repo.set_provider_app(T, "reddit", "rcid", "rsecret")
    q = _q(ihub.oauth_start_url("reddit"))
    assert q["duration"] == "permanent"
    api.add("POST", "https://www.reddit.com/api/v1/access_token", {"access_token": "ra", "refresh_token": "rr", "expires_in": 86400})
    api.add("GET", "https://oauth.reddit.com/api/v1/me", {"name": "ari_dev", "id": "abc"})
    res = await ihub.oauth_callback("reddit", "c", q["state"])
    assert res["account_label"] == "u/ari_dev"
    assert api.last("POST", "https://www.reddit.com/api/v1/access_token").headers["authorization"].startswith("Basic ")
    assert "LinkHub" in api.last("GET", "https://oauth.reddit.com/api/v1/me").headers["user-agent"] or \
        "linkhub" in api.last("GET", "https://oauth.reddit.com/api/v1/me").headers["user-agent"]


async def test_facebook_pages_finalize_stores_page_tokens(ihub, api):
    ihub.repo.set_provider_app(T, "meta", "fbid", "fbsecret")
    q = _q(ihub.oauth_start_url("facebook_pages"))
    assert q["scope"] == "pages_show_list,pages_manage_posts,pages_read_engagement"
    g = "https://graph.facebook.com/v23.0"
    api.add("POST", f"{g}/oauth/access_token", {"access_token": "short", "expires_in": 3600})
    api.add("GET", f"{g}/oauth/access_token", {"access_token": "long"})
    api.add("GET", f"{g}/me/accounts", {"data": [{"id": "123", "name": "Mi Página", "access_token": "ptok",
                                                  "tasks": ["CREATE_CONTENT"]}]})
    api.add("GET", f"{g}/me", {"name": "Ariel"})
    res = await ihub.oauth_callback("meta", "c", q["state"])
    assert res["account_label"] == "Ariel · 1 página(s): Mi Página"
    creds = ihub.repo.get_connection(T, "facebook_pages")["credentials"]
    assert creds["access_token"] == "long" and creds["pages"]["123"]["access_token"] == "ptok"
    assert creds["expires_at"] is None


async def test_postiz_oauth_json_token_and_raw_header(ihub, api):
    ihub.repo.set_provider_app(T, "postiz", "pca_1", "pcs_1")
    q = _q(ihub.oauth_start_url("postiz"))
    assert "redirect_uri" not in q and "scope" not in q
    assert ihub.oauth_start_url("postiz").startswith("https://platform.postiz.com/oauth/authorize?")
    api.add("POST", "https://api.postiz.com/oauth/token", {"access_token": "pos_abc", "token_type": "bearer"})
    api.add("GET", "https://api.postiz.com/public/v1/integrations", [{"id": "c1", "name": "Mi X"}])
    res = await ihub.oauth_callback("postiz", "c", q["state"])
    assert res["account_label"] == "api.postiz.com · 1 canal(es)"
    sent = json.loads(api.last("POST", "https://api.postiz.com/oauth/token").content)
    assert sent == {"grant_type": "authorization_code", "code": "c", "client_id": "pca_1", "client_secret": "pcs_1"}
    assert api.last("GET", "https://api.postiz.com/public/v1/integrations").headers["authorization"] == "pos_abc"


async def test_github_oauth(ihub, api):
    ihub.repo.set_provider_app(T, "github", "ghid", "ghsecret")
    q = _q(ihub.oauth_start_url("github"))
    assert set(q["scope"].split()) == {"read:user", "repo"}
    api.add("POST", "https://github.com/login/oauth/access_token", {"access_token": "gho_x", "scope": "repo"})
    api.add("GET", "https://api.github.com/user", {"login": "arcsurf", "id": 1})
    res = await ihub.oauth_callback("github", "c", q["state"])
    assert res["account_label"] == "@arcsurf"
    assert api.last("GET", "https://api.github.com/user").headers["authorization"] == "Bearer gho_x"
