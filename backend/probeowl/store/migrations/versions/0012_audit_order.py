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


def upgrade() -> None:
    # Empty on events stored before, which are read as 0: among themselves they keep the order
    # they had, by time and then id. Adding a column changes no event: the audit stays as it was.
    op.add_column("audit_events", sa.Column("seq", sa.BigInteger()))


def downgrade() -> None:
    with op.batch_alter_table("audit_events") as batch:
        batch.drop_column("seq")
