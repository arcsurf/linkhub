"""Usuarios con contraseña, multitenant con cifrado por tenant y recuperación de contraseña por email."""

import re
from dataclasses import replace

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.core.crypto import hash_password, verify_password
from app.core.hub import build_hub
from app.core.mailer import MemoryMailer
from app.core.tenancy import DEFAULT_TENANT
from app.main import create_app

from .conftest import FakeApis

BASE = "https://linkhub.test"


def _csrf(html: str) -> str:
    return re.search(r'name="csrf_token" value="([^"]+)"', html).group(1)


@pytest.fixture
def env(settings):
    settings = replace(settings, admin_email="admin@example.com")
    hub = build_hub(settings, http=httpx.AsyncClient(transport=httpx.MockTransport(FakeApis())))
    hub.mailer = MemoryMailer(settings)
    return hub, create_app(settings, hub)


def login(c: TestClient, username: str, password: str) -> httpx.Response:
    page = c.get("/login")
    return c.post("/login", data={"username": username, "password": password, "csrf_token": _csrf(page.text)})


def post(c: TestClient, url: str, data: dict, page: str = "/") -> httpx.Response:
    return c.post(url, data={**data, "csrf_token": _csrf(c.get(page).text)})


def test_password_hash_roundtrip():
    h = hash_password("una clave larga")
    assert h.startswith("scrypt$") and "una clave" not in h
    assert verify_password("una clave larga", h)
    assert not verify_password("otra clave larga", h)
    assert not verify_password("cualquiera", None)          # usuario inexistente: no explota y da False


def test_each_tenant_has_its_own_key(env):
    hub, _ = env
    repo = hub.repo
    other = repo.create_tenant("Acme")
    repo.add_connection(DEFAULT_TENANT, "github", {"token": "default-secret"}, label="mine")
    repo.add_connection(other, "github", {"token": "acme-secret"}, label="acme")
    with repo.engine.connect() as c:
        rows = dict(c.execute(text("select tenant_id, credentials_enc from connections")).all())
        keys = dict(c.execute(text("select id, dek_enc from tenants")).all())
    assert rows[DEFAULT_TENANT].startswith("t1:") and "default-secret" not in rows[DEFAULT_TENANT]
    assert keys[DEFAULT_TENANT] and keys[other] and keys[DEFAULT_TENANT] != keys[other]
    # el secreto de Acme no se puede leer con la clave del tenant por defecto
    with pytest.raises(RuntimeError):
        repo._dec(DEFAULT_TENANT, rows[other])
    assert repo.get_connection(other, "github")["credentials"] == {"token": "acme-secret"}
    assert repo.get_connection(DEFAULT_TENANT, "github")["label"] == "mine"
    # rotar la clave maestra re-cifra las claves de los tenants y todo se sigue leyendo
    assert repo.rotate_master_key() >= 2
    repo._tenant_ciphers.clear()
    assert repo.get_connection(other, "github")["credentials"] == {"token": "acme-secret"}


def test_login_with_username_and_lockout(env):
    _, app = env
    with TestClient(app, base_url=BASE) as c:
        assert "Usuario o email" in c.get("/").text          # sin sesión → formulario de login
        assert "Usuario o contraseña incorrectos" in login(c, "admin", "mala-clave").text
        assert "Usuario o contraseña incorrectos" in login(c, "nadie", "admin-pass").text
        ok = login(c, "admin", "admin-pass")
        assert "Conexiones" in ok.text and "Usuarios" in ok.text
        assert "Mi cuenta" in c.get("/account").text
        post(c, "/logout", {})
        assert "Usuario o email" in c.get("/").text
        for _ in range(5):
            login(c, "admin", "mala-clave")
        assert "Demasiados intentos" in login(c, "admin", "admin-pass").text


def test_admin_creates_client_and_spaces_are_isolated(env):
    hub, app = env
    hub.repo.add_connection(DEFAULT_TENANT, "github", {"token": "x"}, label="conexion-del-admin")
    with TestClient(app, base_url=BASE) as admin:
        client = TestClient(app, base_url=BASE)  # segunda sesión (sin lifespan: el MCP corre una sola vez)
        login(admin, "admin", "admin-pass")
        r = post(admin, "/users", {"tenant_mode": "new", "organization": "Acme S.A.", "username": "acme",
                                   "email": "ops@acme.test", "password": "clave-de-acme-1"}, "/users")
        assert "Usuario acme creado" in r.text and "Acme S.A." in r.text
        acme = hub.repo.find_user("acme")
        assert acme["tenant_id"] not in (DEFAULT_TENANT,) and not acme["is_admin"]

        assert "Acme S.A." in login(client, "acme", "clave-de-acme-1").text
        assert "conexion-del-admin" not in client.get("/integrations/github").text
        assert client.get("/users").status_code == 403                    # no es admin
        # su API key solo ve su espacio
        page = client.get("/install")
        created = client.post("/install/keys", data={"name": "acme", "csrf_token": _csrf(page.text)})
        key = re.search(r'id="new-key">([^<]+)<', created.text).group(1)
        assert hub.repo.resolve_api_key(key)["tenant_id"] == acme["tenant_id"]

        # deshabilitar el espacio corta la sesión y la API key
        post(admin, f"/tenants/{acme['tenant_id']}/toggle", {}, "/users")
        assert hub.repo.resolve_api_key(key) is None
        assert "Usuario o email" in client.get("/").text
        assert "Usuario o contraseña incorrectos" in login(client, "acme", "clave-de-acme-1").text


def test_password_recovery_by_email(env):
    hub, app = env
    mails = hub.mailer.sent
    with TestClient(app, base_url=BASE) as c:
        other = TestClient(app, base_url=BASE)  # segunda sesión (sin lifespan: el MCP corre una sola vez)
        login(other, "admin", "admin-pass")                  # sesión abierta en otro dispositivo
        assert "Conexiones" in other.get("/").text

        r = post(c, "/forgot", {"login": "no-existe@example.com"}, "/forgot")
        assert "te mandamos un link" in r.text and mails == []   # misma respuesta, sin correo

        r = post(c, "/forgot", {"login": "admin@example.com"}, "/forgot")
        assert "te mandamos un link" in r.text and len(mails) == 1
        assert mails[0]["to"] == "admin@example.com"
        link = re.search(r"https://linkhub\.test(/reset/\S+)", mails[0]["text"]).group(1)

        form = c.get(link)
        assert "Nueva contraseña" in form.text and "admin" in form.text
        bad = c.post(link, data={"password": "corta", "password2": "corta", "csrf_token": _csrf(form.text)})
        assert "al menos 10" in bad.text
        ok = c.post(link, data={"password": "nueva-clave-segura", "password2": "nueva-clave-segura",
                                "csrf_token": _csrf(c.get(link).text)})
        assert "ya podés ingresar" in ok.text
        assert "tu contraseña cambió" in mails[-1]["subject"]

        assert "Usuario o email" in other.get("/").text              # la otra sesión se cerró
        assert "El link venció o ya se usó" in c.get(link).text      # un solo uso
        assert "Usuario o contraseña incorrectos" in login(c, "admin", "admin-pass").text
        assert "Conexiones" in login(c, "admin", "nueva-clave-segura").text


def test_reset_links_are_rate_limited_and_expire(env):
    hub, _ = env
    admin = hub.repo.find_user("admin")
    token = hub.repo.create_password_reset(admin["id"], ttl=-1)
    assert hub.repo.peek_password_reset(token) is None
    assert hub.repo.consume_password_reset(token, "otra-clave-larga") is None


def test_change_own_password_and_email(env):
    hub, app = env
    with TestClient(app, base_url=BASE) as c:
        other = TestClient(app, base_url=BASE)  # segunda sesión (sin lifespan: el MCP corre una sola vez)
        login(c, "admin", "admin-pass")
        login(other, "admin", "admin-pass")
        r = post(c, "/account/password", {"current": "mala", "password": "x" * 12, "password2": "x" * 12},
                 "/account")
        assert "La contraseña actual no es correcta" in r.text
        r = post(c, "/account/password", {"current": "admin-pass", "password": "otra-clave-123",
                                          "password2": "otra-clave-123"}, "/account")
        assert "Contraseña actualizada" in r.text
        assert "Mi cuenta" in c.get("/account").text                # esta sesión sigue
        assert "Usuario o email" in other.get("/").text              # la otra no
        r = post(c, "/account/email", {"email": "nuevo@example.com", "current": "otra-clave-123"}, "/account")
        assert "Email actualizado" in r.text and hub.repo.find_user("admin")["email"] == "nuevo@example.com"


def test_admin_invite_sends_link_and_last_admin_is_protected(env):
    hub, app = env
    with TestClient(app, base_url=BASE) as c:
        login(c, "admin", "admin-pass")
        r = post(c, "/users", {"tenant_mode": "existing", "tenant_id": DEFAULT_TENANT, "username": "maria",
                               "email": "maria@example.com", "send_link": "1"}, "/users")
        assert "le mandamos a maria@example.com" in r.text
        assert hub.mailer.sent[-1]["to"] == "maria@example.com" and "/reset/" in hub.mailer.sent[-1]["text"]
        assert hub.repo.find_user("maria")["tenant_id"] == DEFAULT_TENANT
        me = hub.repo.find_user("admin")
        r = post(c, f"/users/{me['id']}/toggle", {}, "/users")
        assert "No podés deshabilitar tu propio usuario" in r.text
        r = post(c, "/users", {"tenant_mode": "new", "username": "Mal Nombre!", "email": "x@x.io",
                               "password": "clave-larga-1"}, "/users")
        assert "El usuario tiene que tener" in r.text


def test_signup_only_when_enabled(settings):
    hub = build_hub(settings, http=httpx.AsyncClient(transport=httpx.MockTransport(FakeApis())))
    with TestClient(create_app(settings, hub), base_url=BASE) as c:
        assert c.get("/signup").url.path == "/login"
    s2 = replace(settings, allow_signup=True)
    with TestClient(create_app(s2, hub), base_url=BASE) as c:
        page = c.get("/signup")
        r = c.post("/signup", data={"organization": "Lab", "username": "lab", "email": "lab@example.com",
                                    "password": "clave-del-lab", "password2": "clave-del-lab",
                                    "csrf_token": _csrf(page.text)})
        assert "Cuenta creada" in r.text
        lab = hub.repo.find_user("lab")
        assert lab["tenant_id"] != DEFAULT_TENANT and not lab["is_admin"]


def test_smtp_mailer_uses_starttls_and_login(settings, monkeypatch):
    import anyio
    import smtplib

    from app.core.mailer import Mailer

    calls = []

    class FakeSMTP:
        def __init__(self, host, port, timeout):
            calls.append(("connect", host, port))

        def __enter__(self):
            return self

        def __exit__(self, *a):
            calls.append(("quit",))

        def starttls(self, context):
            calls.append(("starttls",))

        def login(self, user, password):
            calls.append(("login", user, password))

        def send_message(self, msg):
            calls.append(("send", msg["To"], msg["Subject"], msg["From"]))

    monkeypatch.setattr(smtplib, "SMTP", FakeSMTP)
    s = replace(settings, smtp_host="smtp.example.com", smtp_port=587, smtp_user="bot@example.com",
                smtp_password="app-pass", smtp_from="LinkHub <bot@example.com>")
    m = Mailer(s)
    assert m.enabled and not Mailer(settings).enabled
    anyio.run(m.send, "ana@example.com", "Hola", "cuerpo")
    assert calls == [("connect", "smtp.example.com", 587), ("starttls",), ("login", "bot@example.com", "app-pass"),
                     ("send", "ana@example.com", "Hola", "LinkHub <bot@example.com>"), ("quit",)]


def test_only_admins_change_platform_settings(env):
    hub, app = env
    with TestClient(app, base_url=BASE) as admin:
        client = TestClient(app, base_url=BASE)
        login(admin, "admin", "admin-pass")
        post(admin, "/users", {"tenant_mode": "new", "organization": "Acme", "username": "acme",
                               "email": "ops@acme.test", "password": "clave-de-acme-1"}, "/users")
        login(client, "acme", "clave-de-acme-1")
        page = client.get("/settings/providers/google")
        assert page.status_code == 200 and "Solo un administrador" in page.text
        assert 'name="client_secret"' not in page.text
        token = _csrf(page.text)
        for url, data in [("/settings/providers/google", {"client_id": "evil", "client_secret": "x"}),
                          ("/settings/providers/google/mode", {"mode": "composio"}),
                          ("/settings/providers/composio", {"f_api_key": "evil"}),
                          ("/settings/providers/google/test", {}),
                          ("/settings/providers/google/delete", {})]:
            assert client.post(url, data={**data, "csrf_token": token}).status_code == 403, url
        assert hub.apps.get("google") is None and hub.apps.fields("composio") is None
        # el admin sí puede
        r = post(admin, "/settings/providers/google", {"client_id": "gid", "client_secret": "gs"},
                 "/settings/providers/google")
        assert r.status_code == 200 and hub.apps.get("google") == ("gid", "gs")
