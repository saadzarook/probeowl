# Author: @SaadZarook
"""Audit events keep the order they were written in, to settle events of the same instant.

Revision ID: 0012
Revises: 0011
Create Date: 2026-12-21
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0012"
down_revision: str | None = "0011"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_INDEX = "ix_audit_events_seq"


def upgrade() -> None:
    # The store database numbers the events itself, so the order holds across every session
    # using the store. Adding the column changes no event's own fields.
    dialect = op.get_context().dialect.name
    if dialect == "sqlite":
        # SQLite numbers only a primary key by itself, so store.audit numbers each event as it
        # inserts it. Events stored before read as 0: time and id order them as before.
        op.add_column(
            "audit_events",
            sa.Column("seq", sa.BigInteger(), nullable=False, server_default="0"),
        )
        op.create_index(_INDEX, "audit_events", ["seq"])
    elif dialect in ("mysql", "mariadb"):
        # MariaDB numbers a column only when it is indexed, and in the same statement.
        op.execute(
            "ALTER TABLE audit_events ADD COLUMN seq BIGINT NOT NULL AUTO_INCREMENT, "
            f"ADD INDEX {_INDEX} (seq)"
        )
    else:
        # PostgreSQL, SQL Server and Oracle: an identity column, which also numbers the events
        # already stored. Time still orders those; the number only settles the same instant.
        op.add_column(
            "audit_events", sa.Column("seq", sa.BigInteger(), sa.Identity(), nullable=False)
        )
        op.create_index(_INDEX, "audit_events", ["seq"])


def downgrade() -> None:
    op.drop_index(_INDEX, table_name="audit_events")
    with op.batch_alter_table("audit_events") as batch:
        batch.drop_column("seq")
