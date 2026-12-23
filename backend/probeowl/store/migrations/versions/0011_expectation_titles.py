# Author: @SaadZarook
"""Expectation results keep their title, and the rows a failed one is about.

Revision ID: 0011
Revises: 0010
Create Date: 2026-12-20
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0011"
down_revision: str | None = "0010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_COLUMNS = ("title", "failing_rows", "rows_total")


def upgrade() -> None:
    # All empty on runs stored before: read as no title and no rows named. failing_rows is
    # JSON as plain text, as on every database (see tables.JsonText), and holds masked values.
    op.add_column("expectation_results", sa.Column("title", sa.String(120)))
    op.add_column("expectation_results", sa.Column("failing_rows", sa.Text()))
    op.add_column("expectation_results", sa.Column("rows_total", sa.Integer()))


def downgrade() -> None:
    with op.batch_alter_table("expectation_results") as batch:
        for column in _COLUMNS:
            batch.drop_column(column)
