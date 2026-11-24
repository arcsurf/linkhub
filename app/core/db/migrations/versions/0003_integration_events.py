"""Último evento OAuth por integración (diagnóstico), por tenant.

LinkHub 1.0.3 ya creaba integration_events (sin tenant_id) por fuera de Alembic: si existe, se adopta y se migran
sus filas al tenant "default".

Revision ID: 0003
Revises: 0002
"""
from alembic import op
import sqlalchemy as sa

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    existing = sa.inspect(op.get_bind()).get_table_names()
    if "integration_events" in existing:
        op.rename_table("integration_events", "integration_events_v1")
    op.create_table(
        "integration_events",
        sa.Column("tenant_id", sa.String(64), primary_key=True),
        sa.Column("integration", sa.String(64), primary_key=True),
        sa.Column("kind", sa.String(64), nullable=False),
        sa.Column("message", sa.Text, nullable=False),
        sa.Column("at", sa.Float, nullable=False),
    )
    if "integration_events" in existing:
        op.execute("INSERT INTO integration_events (tenant_id, integration, kind, message, at) "
                   "SELECT 'default', integration, kind, message, at FROM integration_events_v1")
        op.drop_table("integration_events_v1")


def downgrade() -> None:
    op.drop_table("integration_events")
