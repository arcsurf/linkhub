"""Multi-tenant (tenant_id en todo), API keys en la base, apps OAuth por proveedor y throttle de login.

Revision ID: 0002
Revises: 0001
"""
import time

from alembic import op
import sqlalchemy as sa

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

DEFAULT = "default"


def upgrade() -> None:
    now = time.time()
    tenants = op.create_table(
        "tenants",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("created_at", sa.Float, nullable=False),
    )
    op.bulk_insert(tenants, [{"id": DEFAULT, "name": "Default", "created_at": now}])

    op.create_table(
        "api_keys",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("tenant_id", sa.String(64), sa.ForeignKey("tenants.id"), nullable=False, index=True),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("prefix", sa.String(16), nullable=False),
        sa.Column("key_hash", sa.String(64), nullable=False, unique=True),
        sa.Column("created_at", sa.Float, nullable=False),
        sa.Column("last_used_at", sa.Float),
        sa.Column("revoked_at", sa.Float),
    )

    # Apps OAuth: de una por integración a una por proveedor (y por tenant).
    # En v1 los ids de integración OAuth (linkedin, instagram) coinciden con los de su proveedor.
    op.create_table(
        "provider_apps",
        sa.Column("tenant_id", sa.String(64), primary_key=True),
        sa.Column("provider", sa.String(64), primary_key=True),
        sa.Column("client_id", sa.String(500), nullable=False),
        sa.Column("client_secret_enc", sa.Text, nullable=False),
        sa.Column("updated_at", sa.Float, nullable=False),
    )
    op.execute(
        "INSERT INTO provider_apps (tenant_id, provider, client_id, client_secret_enc, updated_at) "
        f"SELECT '{DEFAULT}', integration, client_id, client_secret_enc, updated_at FROM oauth_apps"
    )
    op.drop_table("oauth_apps")

    with op.batch_alter_table("connections") as b:
        b.add_column(sa.Column("tenant_id", sa.String(64), nullable=False, server_default=DEFAULT))
        b.create_index("idx_conn_tenant_integration", ["tenant_id", "integration"])
        # v1 lo guardaba como entero (SQLite); en Postgres tiene que ser boolean.
        b.alter_column("is_default", existing_type=sa.Integer, server_default=None, existing_nullable=False)
        b.alter_column("is_default", existing_type=sa.Integer, type_=sa.Boolean, existing_nullable=False,
                       postgresql_using="is_default::boolean")
        b.alter_column("is_default", existing_type=sa.Boolean, server_default=sa.true(), existing_nullable=False)

    with op.batch_alter_table("oauth_states") as b:
        b.add_column(sa.Column("tenant_id", sa.String(64), nullable=False, server_default=DEFAULT))

    op.drop_index("idx_exec_idem", table_name="executions")
    with op.batch_alter_table("executions") as b:
        b.add_column(sa.Column("tenant_id", sa.String(64), nullable=False, server_default=DEFAULT))
        b.create_unique_constraint("uq_exec_idem", ["tenant_id", "integration", "action", "idempotency_key"])
        b.create_index("idx_exec_tenant_started", ["tenant_id", "started_at"])

    op.create_table(
        "login_attempts",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("ip", sa.String(64), nullable=False, index=True),
        sa.Column("at", sa.Float, nullable=False),
    )


def downgrade() -> None:
    op.drop_table("login_attempts")
    with op.batch_alter_table("executions") as b:
        b.drop_index("idx_exec_tenant_started")
        b.drop_constraint("uq_exec_idem", type_="unique")
        b.drop_column("tenant_id")
    op.create_index("idx_exec_idem", "executions", ["integration", "action", "idempotency_key"], unique=True)
    with op.batch_alter_table("oauth_states") as b:
        b.drop_column("tenant_id")
    with op.batch_alter_table("connections") as b:
        b.drop_index("idx_conn_tenant_integration")
        b.drop_column("tenant_id")
    op.create_table(
        "oauth_apps",
        sa.Column("integration", sa.Text, primary_key=True),
        sa.Column("client_id", sa.Text, nullable=False),
        sa.Column("client_secret_enc", sa.Text, nullable=False),
        sa.Column("updated_at", sa.Float, nullable=False),
    )
    op.execute(
        "INSERT INTO oauth_apps (integration, client_id, client_secret_enc, updated_at) "
        f"SELECT provider, client_id, client_secret_enc, updated_at FROM provider_apps WHERE tenant_id='{DEFAULT}'"
    )
    op.drop_table("provider_apps")
    op.drop_table("api_keys")
    op.drop_table("tenants")
