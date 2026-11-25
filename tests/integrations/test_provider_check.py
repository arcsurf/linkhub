"""Botones de prueba de las apps OAuth: chequeo automático y prueba con inicio de sesión (sin crear conexión)."""

import httpx
import pytest
from urllib.parse import parse_qs, urlparse

from app.core.errors import HubError
from app.core.tenancy import DEFAULT_TENANT as T

pytestmark = pytest.mark.anyio

GOOGLE_TOKEN = "https://oauth2.googleapis.com/token"
GOOGLE_AUTH = "https://accounts.google.com/o/oauth2/v2/auth"


async def test_check_ok_when_only_the_code_is_rejected(ihub, api):
    ihub.repo.set_provider_app(T, "google", "gid", "gsecret")
    api.add("POST", GOOGLE_TOKEN, {"error": "invalid_grant", "error_description": "Malformed auth code."}, status=400)
    api.add("GET", GOOGLE_AUTH, httpx.Response(302, headers={"location": "https://accounts.google.com/v3/signin"}))
    res = await ihub.oauth.run_check("google")
    assert res["status"] == "ok", res
    assert ihub.oauth.last_test("google")["status"] == "ok"
    auth = api.last("GET", GOOGLE_AUTH).url.params
    assert auth["redirect_uri"] == "https://linkhub.test/oauth/callback/google" and auth["scope"] == "openid email"


async def test_check_fails_with_bad_secret_and_bad_redirect(ihub, api):
    ihub.repo.set_provider_app(T, "google", "gid", "mal")
    api.add("POST", GOOGLE_TOKEN, {"error": "invalid_client", "error_description": "Unauthorized"}, status=401)
    api.add("GET", GOOGLE_AUTH, httpx.Response(400, text="<html>Error 400: redirect_uri_mismatch</html>"))
    res = await ihub.oauth.run_check("google")
    assert res["status"] == "fail"
    token, auth = res["checks"]
    assert token["status"] == "fail" and "Client ID o el secret" in token["detail"]
    assert auth["status"] == "fail" and "/oauth/callback/google" in auth["detail"]


async def test_check_understands_github_and_facebook_errors(ihub, api):
    ihub.repo.set_provider_app(T, "github", "ghid", "s")
    api.add("POST", "https://github.com/login/oauth/access_token", {"error": "bad_verification_code"})
    api.add("GET", "https://github.com/login/oauth/authorize", httpx.Response(302, headers={"location": "https://github.com/login"}))
    assert (await ihub.oauth.run_check("github"))["status"] == "ok"
    ihub.repo.set_provider_app(T, "meta", "fbid", "s")
    api.add("POST", "https://graph.facebook.com/v23.0/oauth/access_token",
            {"error": {"message": "Error validating client secret.", "type": "OAuthException", "code": 1}}, status=400)
    api.add("GET", "https://www.facebook.com/v23.0/dialog/oauth", httpx.Response(200, text="<html>login</html>"))
    res = await ihub.oauth.run_check("meta")
    assert res["status"] == "fail" and res["checks"][0]["status"] == "fail"


async def test_check_without_app_and_network_error(ihub, api):
    assert (await ihub.oauth.run_check("x"))["status"] == "fail"
    ihub.repo.set_provider_app(T, "reddit", "rid", "s")

    def boom(req):
        raise httpx.ConnectError("sin red")
    api.add("POST", "https://www.reddit.com/api/v1/access_token", boom)
    api.add("GET", "https://www.reddit.com/api/v1/authorize", boom)
    res = await ihub.oauth.run_check("reddit")
    assert res["status"] == "fail" and "No se pudo contactar" in res["checks"][0]["detail"]


async def test_login_test_does_not_create_a_connection(ihub, api):
    ihub.repo.set_provider_app(T, "google", "gid", "gsecret")
    url = ihub.oauth.start_test_url("google")
    q = {k: v[0] for k, v in parse_qs(urlparse(url).query).items()}
    assert q["scope"] == "openid email" and q["access_type"] == "offline"
    api.add("POST", GOOGLE_TOKEN, {"access_token": "ya29", "expires_in": 3599})
    res = await ihub.oauth_callback("google", "real-code", q["state"])
    assert res["test"] is True and res["status"] == "ok"
    assert ihub.repo.list_connections(T) == []
    assert ihub.oauth.last_test("google")["kind"] == "login"
    with pytest.raises(HubError):  # el state es de un solo uso
        await ihub.oauth_callback("google", "real-code", q["state"])


async def test_login_test_reports_failed_exchange(ihub, api):
    ihub.repo.set_provider_app(T, "github", "ghid", "s")
    q = {k: v[0] for k, v in parse_qs(urlparse(ihub.oauth.start_test_url("github")).query).items()}
    api.add("POST", "https://github.com/login/oauth/access_token", {"error": "incorrect_client_credentials"})
    res = await ihub.oauth_callback("github", "c", q["state"])
    assert res["status"] == "fail" and "incorrect_client_credentials" in res["detail"]
    with pytest.raises(HubError):
        ihub.oauth.start_test_url("x")  # sin app configurada


async def test_linkedin_token_probe_is_not_conclusive_but_bad_client_id_is_caught(ihub, api):
    ihub.repo.set_provider_app(T, "linkedin", "liid", "s")
    api.add("POST", "https://www.linkedin.com/oauth/v2/accessToken",
            {"error": "invalid_request", "error_description": "authorization code not found"}, status=401)
    api.add("GET", "https://www.linkedin.com/oauth/v2/authorization", httpx.Response(200, text="<html>Sign in</html>"))
    res = await ihub.oauth.run_check("linkedin")
    assert res["status"] == "warn" and "Probar con inicio de sesión" in res["checks"][0]["detail"]
    api.add("GET", "https://www.linkedin.com/oauth/v2/authorization",
            httpx.Response(200, text="<html>The passed in client_id is invalid</html>"))
    assert (await ihub.oauth.run_check("linkedin"))["status"] == "fail"


async def test_x_secret_mismatch_gets_specific_hint(ihub, api):
    ihub.repo.set_provider_app(T, "x", "Y2lkLWNvbi0zNC1jYXJhY3RlcmVzOjE6Y2k", "api-key-secret-oauth1")
    api.add("POST", "https://api.x.com/2/oauth2/token",
            {"error": "unauthorized_client", "error_description": "Missing valid authorization header"}, status=401)
    api.add("GET", "https://x.com/i/oauth2/authorize", httpx.Response(200, text="<html>ok</html>"))
    res = await ihub.oauth.run_check("x")
    token = res["checks"][0]
    assert token["status"] == "fail"
    assert "OAuth 2.0 Client Secret" in token["detail"] and "API Key Secret" in token["detail"]
    sent = api.last("POST", "https://api.x.com/2/oauth2/token")
    assert sent.headers["authorization"].startswith("Basic ")


async def test_x_invalid_request_after_auth_means_credentials_ok(ihub, api):
    ihub.repo.set_provider_app(T, "x", "Y2lkLWNvbi0zNC1jYXJhY3RlcmVzOjE6Y2k", "oauth2-client-secret")
    api.add("POST", "https://api.x.com/2/oauth2/token",
            {"error": "invalid_request", "error_description": "The method was either called with invalid arguments"},
            status=400)
    api.add("GET", "https://x.com/i/oauth2/authorize", httpx.Response(200, text="<html>ok</html>"))
    res = await ihub.oauth.run_check("x")
    assert res["checks"][0]["status"] == "ok", res
