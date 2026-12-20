"""proxy entry: how and when a result entered for a participant was received

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-21 14:00:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0007"
down_revision: str | Sequence[str] | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        "task_results", sa.Column("received_via", sa.Text(), server_default="", nullable=False)
    )
    op.add_column("task_results", sa.Column("received_on", sa.Date(), nullable=True))
    op.add_column("task_results", sa.Column("final_confirmed", sa.Boolean(), nullable=True))


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("task_results", "final_confirmed")
    op.drop_column("task_results", "received_on")
    op.drop_column("task_results", "received_via")
