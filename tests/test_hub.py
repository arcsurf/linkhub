import json
import time
from urllib.parse import parse_qs, urlparse

import pytest

from app.hub import HubError
from app.integrations.linkedin import to_little_text

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend():
    return "asyncio"


def test_credentials_are_encrypted_at_rest(hub, settings):
    hub.store.add_connection("github", {"token": "ghp_supersecret"}, "@x")
    raw = settings.db_path.read_bytes()
    assert b"ghp_supersecret" not in raw
    assert hub.store.get_connection("github")["credentials"]["token"] == "ghp_supersecret"


def test_little_text_escapes_and_hashtags():
    out = to_little_text("Falla (crítica) en v1.2 #Ciberseguridad #IoT")
    assert "\\(crítica\\)" in out
    assert "{hashtag|\\#|Ciberseguridad}" in out and "{hashtag|\\#|IoT}" in out


async def test_linkedin_oauth_flow_and_post(hub, fake):
    hub.store.set_oauth_app("linkedin", "cid", "csecret")
    url = hub.oauth_start_url("linkedin")
    q = parse_qs(urlparse(url).query)
    assert q["redirect_uri"] == ["https://linkhub.test/oauth/callback/linkedin"]
    assert "w_member_social" in q["scope"][0]

    with pytest.raises(HubError) as bad:
        await hub.oauth_callback("linkedin", "good-code", "estado-falso")
    assert bad.value.code == "invalid_state"
    assert hub.connection_state(hub._integration("linkedin"))["last_oauth_event"]["kind"] == "invalid_state"

    res = await hub.oauth_callback("linkedin", "good-code", q["state"][0])
    assert res["account_label"] == "Ariel Couso (urn:li:person:PfE1xxn0Ez)"
    assert hub.connection_state(hub._integration("linkedin"))["last_oauth_event"]["kind"] == "connected"
    # el state es de un solo uso
    with pytest.raises(HubError):
        await hub.oauth_callback("linkedin", "good-code", q["state"][0])

    exp = hub.connection_state(hub._integration("linkedin"))["connections"][0]
    assert 59.9 < exp["token_days_left"] <= 60 and exp["auto_refresh"] is False
    me = await hub.execute("linkedin", "get_my_info", {})
    assert me["output"]["author_urn"] == "urn:li:person:PfE1xxn0Ez"

    with pytest.raises(HubError) as nc:
        await hub.execute("linkedin", "create_linked_in_post", {"author": "urn:li:person:PfE1xxn0Ez", "commentary": "hola"})
    assert nc.value.code == "confirmation_required"

    post = await hub.execute(
        "linkedin", "create_linked_in_post",
        {"author": "urn:li:person:PfE1xxn0Ez", "commentary": "Hola (prueba) #Test",
         "images": [{"url": "https://img.example.com/a.jpg", "alt": "x"}]},
        idempotency_key="k1", confirm=True,
    )
    assert post["output"]["x_restli_id"] == "urn:li:share:123"
    sent = json.loads([c for c in fake.calls if c.url.path == "/rest/posts"][-1].content)
    assert sent["content"]["media"]["id"] == "urn:li:image:9"
    assert "{hashtag|\\#|Test}" in sent["commentary"]

    # misma idempotency_key: no vuelve a publicar
    n_posts = len([c for c in fake.calls if c.url.path == "/rest/posts"])
    again = await hub.execute("linkedin", "create_linked_in_post",
                              {"author": "urn:li:person:PfE1xxn0Ez", "commentary": "Hola (prueba) #Test"},
                              idempotency_key="k1", confirm=True)
    assert again["replayed"] is True
    assert len([c for c in fake.calls if c.url.path == "/rest/posts"]) == n_posts


async def test_linkedin_rejects_placeholder_author(hub):
    hub.store.add_connection("linkedin", {"access_token": "li-token"}, "x")
    with pytest.raises(HubError) as e:
        await hub.execute("linkedin", "create_linked_in_post", {"author": "urn:li:person:me", "commentary": "x"}, confirm=True)
    assert e.value.code == "action_failed"


async def test_expired_token_marks_needs_reauth(hub):
    cid = hub.store.add_connection("linkedin", {"access_token": "otro"}, "x")
    with pytest.raises(HubError) as e:
        await hub.execute("linkedin", "get_my_info", {})
    assert e.value.code == "needs_reauth"
    assert hub.store.get_connection("linkedin", cid)["status"] == "needs_reauth"


async def test_instagram_oauth_long_lived_and_publish(hub, fake):
    hub.store.set_oauth_app("instagram", "igapp", "igsecret")
    url = hub.oauth_start_url("instagram")
    q = parse_qs(urlparse(url).query)
    assert q["scope"] == ["instagram_business_basic,instagram_business_content_publish"]
    res = await hub.oauth_callback("instagram", "any", q["state"][0])
    assert res["account_label"] == "@arisurfing (MEDIA_CREATOR)"
    conn = hub.store.get_connection("instagram")
    assert conn["credentials"]["access_token"] == "ig-long"
    assert conn["credentials"]["user_id"] == "1789"

    with pytest.raises(HubError) as e:
        await hub.execute("instagram", "publish_photo", {"image_url": "http://lan/x.jpg", "caption": "x"}, confirm=True)
    assert "HTTPS" in e.value.message

    out = await hub.execute("instagram", "publish_photo",
                            {"image_url": "https://img.example.com/a.jpg", "caption": "Hola #IA"}, confirm=True)
    assert out["output"] == {"published": True, "media_id": "media-77", "permalink": "https://www.instagram.com/p/abc/"}


async def test_instagram_token_refresh_before_expiry(hub, fake):
    hub.store.set_oauth_app("instagram", "igapp", "igsecret")
    hub.store.add_connection("instagram", {"access_token": "ig-long", "user_id": "1789",
                                           "expires_at": time.time() + 3600}, "@a")
    await hub.execute("instagram", "get_user_info", {})
    assert hub.store.get_connection("instagram")["credentials"]["access_token"] == "ig-refreshed"


async def test_instagram_caption_limit(hub):
    hub.store.add_connection("instagram", {"access_token": "t", "user_id": "1789"}, "@a")
    with pytest.raises(HubError) as e:
        await hub.execute("instagram", "post_ig_user_media",
                          {"image_url": "https://img.example.com/a.jpg", "caption": "x" * 2201}, confirm=True)
    assert "2200" in e.value.message


async def test_github_api_key_connection(hub):
    with pytest.raises(HubError) as e:
        await hub.add_api_key_connection("github", {"token": "ghp_bad"})
    assert e.value.code == "credentials_rejected"
    res = await hub.add_api_key_connection("github", {"token": "ghp_good"})
    assert res["account_label"] == "@arcsurf"
    out = await hub.execute("github", "create_issue", {"repo": "arcsurf/x", "title": "t"}, confirm=True)
    assert out["output"]["number"] == 7
    ex = hub.get_execution(out["execution_id"])
    assert ex["status"] == "succeeded"


def test_catalog(hub):
    names = {i["integration_id"] for i in hub.list_integrations()["items"]}
    assert names == {"linkedin", "instagram", "github"}
    act = hub.get_action("linkedin", "create_linked_in_post")
    assert act["requires_confirmation"] and act["input_summary"]["required"] == ["author", "commentary"]
    assert hub.search("instagram publish")["items"][0]["integration_id"] == "instagram"
    with pytest.raises(HubError):
        hub.get_action("linkedin", "nope")
    st = hub.connection_state(hub._integration("instagram"))
    assert st["state"] == "needs_app_credentials"
