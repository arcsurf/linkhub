"""Núcleo: registro, multi-tenant, migración desde v1, rotación de claves y API keys."""

import time

import httpx
import pytest
from alembic import command
from cryptography.fernet import Fernet
from sqlalchemy import text

from app.core.config import Settings
from app.core.crypto import Cipher
from app.core.db.engine import make_engine
from app.core.db.migrate import _config, upgrade
from app.core.db.repositories import Repository
from app.core.errors import HubError
from app.core.hub import build_hub
from app.core.registry import load_registry
from app.core.tenancy import DEFAULT_TENANT, use_tenant

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend():
    return "asyncio"


def test_registry_is_valid_and_complete():
    reg = load_registry()
    expected = {"gmail", "google_drive", "google_calendar", "google_sheets", "google_docs", "google_tasks", "youtube",
                "outlook", "onedrive", "excel", "microsoft_todo", "facebook_pages", "reddit", "pinterest", "x",
                "postiz", "linkedin", "instagram", "github"}
    assert expected <= set(reg.integrations)
    for integ in reg.integrations.values():
        assert integ.id in reg.icons or integ.color.startswith("#"), integ.id
    assert not {p.id for p in reg.planned} & set(reg.integrations)
    assert {i.id for i in reg.integrations_of("google")} >= {"gmail", "youtube"}
    assert reg.scopes_for(reg.get("outlook"))[:2] == ["offline_access", "User.Read"]


def test_registry_can_enable_a_subset():
    reg = load_registry(("gmail", "linkedin"))
    assert set(reg.integrations) == {"gmail", "linkedin"}
    assert "google" in reg.providers


def test_tenants_are_isolated(hub):
    hub.repo.ensure_tenant("acme", "Acme")
    hub.repo.add_connection(DEFAULT_TENANT, "github", {"token": "a"}, "@mio")
    hub.repo.add_connection("acme", "github", {"token": "b"}, "@acme")
    assert hub.connection_state(hub._integration("github"))["account_label"] == "@mio"
    with use_tenant("acme"):
        assert hub.connection_state(hub._integration("github"))["account_label"] == "@acme"
    other = hub.repo.list_connections("acme", "github")[0]
    assert hub.repo.delete_connection(DEFAULT_TENANT, other["id"]) is False  # no se borra lo de otro tenant


async def test_execution_history_is_per_tenant(hub):
    hub.repo.add_connection(DEFAULT_TENANT, "github", {"token": "ghp_good"}, "@x")
    out = await hub.execute("github", "get_me", {})  # token viejo (v1) sigue sirviendo
    with use_tenant("acme"):
        with pytest.raises(HubError) as e:
            hub.get_execution(out["execution_id"])
        assert e.value.code == "unknown_execution"


async def test_failed_write_can_be_retried_with_same_idempotency_key(hub, fake):
    hub.repo.add_connection(DEFAULT_TENANT, "github", {"token": "ghp_good"}, "@x")
    with pytest.raises(HubError):
        await hub.execute("github", "create_issue", {"repo": "arcsurf/otro", "title": "t"}, idempotency_key="k",
                          confirm=True)
    ok = await hub.execute("github", "create_issue", {"repo": "arcsurf/x", "title": "t"}, idempotency_key="k",
                           confirm=True)
    assert ok["status"] == "succeeded"
    again = await hub.execute("github", "create_issue", {"repo": "arcsurf/x", "title": "t"}, idempotency_key="k",
                              confirm=True)
    assert again["replayed"] is True


def test_api_keys_are_hashed_and_seeded(hub, settings):
    row = hub.repo.resolve_api_key(settings.api_key)
    assert row and row["tenant_id"] == DEFAULT_TENANT
    with hub.repo.engine.connect() as c:
        stored = c.execute(text("select key_hash from api_keys")).scalars().all()
    assert settings.api_key not in stored
    assert hub.repo.revoke_api_key(DEFAULT_TENANT, row["id"])
    assert hub.repo.resolve_api_key(settings.api_key) is None


def test_secret_key_rotation(tmp_path):
    old, new = Fernet.generate_key().decode(), Fernet.generate_key().decode()
    url = f"sqlite:///{tmp_path}/r.db"
    eng = make_engine(url)
    upgrade(eng)
    Repository(eng, Cipher((old,))).add_connection(DEFAULT_TENANT, "github", {"token": "t"}, "x")
    rotated = Repository(eng, Cipher((new, old)))
    assert rotated.get_connection(DEFAULT_TENANT, "github")["credentials"] == {"token": "t"}


def test_migrates_v1_database_keeping_connections(tmp_path):
    key = Fernet.generate_key().decode()
    cipher = Cipher((key,))
    eng = make_engine(f"sqlite:///{tmp_path}/linkhub.db")
    # Crear una base v1 (revisión 0001) con datos y sacarle alembic_version, como las bases reales de v1.
    cfg = _config(eng)
    with eng.begin() as conn:
        cfg.attributes["connection"] = conn
        command.upgrade(cfg, "0001")
        now = time.time()
        conn.execute(text("insert into oauth_apps values ('linkedin','cid',:s,:t)"),
                     {"s": cipher.encrypt({"s": "secret"}), "t": now})
        conn.execute(text("insert into connections(integration,label,credentials_enc,is_default,status,created_at,"
                          "updated_at) values ('linkedin','Ariel',:c,1,'healthy',:t,:t)"),
                     {"c": cipher.encrypt({"access_token": "li"}), "t": now})
        conn.execute(text("insert into executions(id,integration,action,idempotency_key,status,started_at) "
                          "values ('e1','linkedin','create_linked_in_post','k1','succeeded',:t)"), {"t": now})
        # tabla que LinkHub 1.0.3 creaba por fuera de Alembic
        conn.execute(text("create table integration_events (integration text primary key, kind text not null, "
                          "message text not null, at real not null)"))
        conn.execute(text("insert into integration_events values ('linkedin','connected','Conectado: Ariel',:t)"),
                     {"t": now})
        conn.execute(text("drop table alembic_version"))

    settings = Settings(data_dir=tmp_path, secret_keys=(key,), api_key="k", admin_password="p",
                        base_url="https://linkhub.test")
    hub = build_hub(settings, http=httpx.AsyncClient())
    assert hub.repo.get_provider_app(DEFAULT_TENANT, "linkedin") == ("cid", "secret")
    conn = hub.repo.get_connection(DEFAULT_TENANT, "linkedin")
    assert conn["label"] == "Ariel" and conn["credentials"] == {"access_token": "li"} and conn["is_default"]
    assert hub.repo.find_execution_by_idempotency(DEFAULT_TENANT, "linkedin", "create_linked_in_post", "k1")
    assert hub.connection_state(hub._integration("linkedin"))["state"] == "healthy"
    with hub.repo.engine.connect() as c:
        assert c.execute(text("select version_num from alembic_version")).scalar_one() == "0004"
        # las credenciales v1 (clave maestra) quedaron re-cifradas con la clave del tenant
        assert c.execute(text("select credentials_enc from connections")).scalar_one().startswith("t1:")
        assert c.execute(text("select client_secret_enc from provider_apps")).scalar_one().startswith("t1:")
    assert hub.connection_state(hub._integration("linkedin"))["last_oauth_event"]["message"] == "Conectado: Ariel"


def test_migration_downgrade_roundtrip(tmp_path):
    eng = make_engine(f"sqlite:///{tmp_path}/d.db")
    upgrade(eng)
    cfg = _config(eng)
    with eng.begin() as conn:
        cfg.attributes["connection"] = conn
        command.downgrade(cfg, "0001")
        command.upgrade(cfg, "head")


def test_provider_apps_come_from_environment(tmp_path):
    from app.core.config import load_provider_apps
    secret_file = tmp_path / "gsecret"
    secret_file.write_text("from-file\n")
    apps = load_provider_apps({"LINKHUB_GOOGLE_CLIENT_ID": "gid", "LINKHUB_GOOGLE_CLIENT_SECRET_FILE": str(secret_file),
                               "LINKHUB_X_CLIENT_ID": "xid", "LINKHUB_X_CLIENT_SECRET": "xs", "LINKHUB_API_KEY": "nada"})
    assert apps == {"google": ("gid", "from-file"), "x": ("xid", "xs")}
    with pytest.raises(RuntimeError):
        load_provider_apps({"LINKHUB_GITHUB_CLIENT_ID": "sin-secret"})


def test_env_provider_apps_are_platform_wide_and_win_over_panel(tmp_path):
    from dataclasses import replace
    settings = Settings(data_dir=tmp_path, secret_keys=(Fernet.generate_key().decode(),), api_key="k",
                        admin_password="p", base_url="https://linkhub.test",
                        provider_apps={"google": ("env-id", "env-secret")})
    hub = build_hub(settings, http=httpx.AsyncClient())
    hub.repo.set_provider_app(DEFAULT_TENANT, "google", "legacy-id", "legacy-secret")
    hub.repo.set_provider_app(DEFAULT_TENANT, "linkedin", "li-legacy", "s")
    assert hub.apps.get("google") == ("env-id", "env-secret") and hub.apps.source("google") == "env"
    assert hub.apps.source("linkedin") == "panel" and hub.apps.source("x") is None
    with pytest.raises(ValueError):
        hub.apps.save("google", "otro", "otro")  # lo define el entorno: no se pisa desde el panel
    with use_tenant("acme"):
        assert hub.connection_state(hub._integration("gmail"))["state"] == "not_connected"
        assert "client_id=env-id" in hub.oauth_start_url("gmail")
    assert hub.connection_state(hub._integration("x"))["state"] == "needs_app_credentials"
