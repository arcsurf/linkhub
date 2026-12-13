"""Esquema de la base (SQLAlchemy Core). Debe coincidir con la última migración de Alembic.

Funciona igual en SQLite (local) y en PostgreSQL (nube). Todas las tablas de datos de usuario llevan tenant_id.
"""

from __future__ import annotations

from sqlalchemy import (Boolean, Column, Float, ForeignKey, Index, Integer, MetaData, String, Table, Text, false,
                        true, UniqueConstraint)

metadata = MetaData()

tenants = Table(
    "tenants", metadata,
    Column("id", String(64), primary_key=True),
    Column("name", String(200), nullable=False),
    Column("created_at", Float, nullable=False),
    Column("dek_enc", Text),          # clave de datos del tenant, cifrada con la clave maestra
    Column("disabled_at", Float),
)

users = Table(
    "users", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("tenant_id", String(64), ForeignKey("tenants.id"), nullable=False, index=True),
    Column("username", String(64), nullable=False, unique=True),     # siempre en minúsculas
    Column("email", String(320), nullable=False, index=True),       # siempre en minúsculas
    Column("password_hash", String(200), nullable=False),
    Column("is_admin", Boolean, nullable=False, server_default=false()),  # administra la plataforma
    Column("password_changed_at", Float, nullable=False),
    Column("created_at", Float, nullable=False),
    Column("last_login_at", Float),
    Column("disabled_at", Float),
)

password_resets = Table(
    "password_resets", metadata,
    Column("token_hash", String(64), primary_key=True),
    Column("user_id", Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True),
    Column("created_at", Float, nullable=False),
    Column("expires_at", Float, nullable=False),
    Column("used_at", Float),
)

api_keys = Table(
    "api_keys", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("tenant_id", String(64), ForeignKey("tenants.id"), nullable=False, index=True),
    Column("name", String(200), nullable=False),
    Column("prefix", String(16), nullable=False),
    Column("key_hash", String(64), nullable=False, unique=True),
    Column("created_at", Float, nullable=False),
    Column("last_used_at", Float),
    Column("revoked_at", Float),
)

provider_apps = Table(
    "provider_apps", metadata,
    Column("tenant_id", String(64), primary_key=True),
    Column("provider", String(64), primary_key=True),
    Column("client_id", String(500), nullable=False),
    Column("client_secret_enc", Text, nullable=False),
    Column("updated_at", Float, nullable=False),
)

connections = Table(
    "connections", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("tenant_id", String(64), nullable=False, server_default="default"),
    Column("integration", String(64), nullable=False),
    Column("label", String(500)),
    Column("credentials_enc", Text, nullable=False),
    Column("is_default", Boolean, nullable=False, server_default=true()),
    Column("status", String(32), nullable=False, server_default="healthy"),
    Column("health_reason", Text),
    Column("created_at", Float, nullable=False),
    Column("updated_at", Float, nullable=False),
    Index("idx_conn_tenant_integration", "tenant_id", "integration"),
)

oauth_states = Table(
    "oauth_states", metadata,
    Column("state", String(128), primary_key=True),
    Column("tenant_id", String(64), nullable=False, server_default="default"),
    Column("integration", String(64), nullable=False),
    Column("code_verifier", String(200)),
    Column("created_at", Float, nullable=False),
    Column("return_to", Text),        # API de servicio: URL de la app cliente a la que se vuelve tras conectar
)

executions = Table(
    "executions", metadata,
    Column("id", String(36), primary_key=True),
    Column("tenant_id", String(64), nullable=False, server_default="default"),
    Column("integration", String(64), nullable=False),
    Column("action", String(128), nullable=False),
    Column("connection_id", Integer),
    Column("idempotency_key", String(200)),
    Column("status", String(32), nullable=False),
    Column("input_json", Text),
    Column("output_json", Text),
    Column("error", Text),
    Column("started_at", Float, nullable=False),
    Column("finished_at", Float),
    UniqueConstraint("tenant_id", "integration", "action", "idempotency_key", name="uq_exec_idem"),
    Index("idx_exec_tenant_started", "tenant_id", "started_at"),
)

integration_events = Table(
    "integration_events", metadata,
    Column("tenant_id", String(64), primary_key=True),
    Column("integration", String(64), primary_key=True),
    Column("kind", String(64), nullable=False),
    Column("message", Text, nullable=False),
    Column("at", Float, nullable=False),
)

app_settings = Table(
    "app_settings", metadata,
    Column("tenant_id", String(64), primary_key=True),
    Column("key", String(200), primary_key=True),
    Column("value", Text, nullable=False),
    Column("updated_at", Float, nullable=False),
)

login_attempts = Table(
    "login_attempts", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("ip", String(64), nullable=False, index=True),
    Column("at", Float, nullable=False),
)
