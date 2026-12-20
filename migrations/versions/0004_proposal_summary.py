"""proposal summary: the AI lead engineer's summary of what a proposal changes

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-21 08:00:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0004"
down_revision: str | Sequence[str] | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        "issue_proposals",
        sa.Column("ai_summary", sa.Text(), nullable=False, server_default=""),
    )
    op.add_column(
        "issue_proposals",
        sa.Column("ai_summary_wait", sa.Text(), nullable=False, server_default=""),
    )
    op.add_column("issue_proposals", sa.Column("ai_summary_trace", sa.Text(), nullable=True))
    op.add_column(
        "issue_proposals", sa.Column("ai_summary_at", sa.DateTime(timezone=True), nullable=True)
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("issue_proposals", "ai_summary_at")
    op.drop_column("issue_proposals", "ai_summary_trace")
    op.drop_column("issue_proposals", "ai_summary_wait")
    op.drop_column("issue_proposals", "ai_summary")
