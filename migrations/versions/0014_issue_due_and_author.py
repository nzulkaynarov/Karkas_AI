"""Issues: a due date, «affects price / time», and the author's party

Revision ID: 0014
Revises: 0013
Create Date: 2026-12-21 23:50:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0014"
down_revision: str | Sequence[str] | None = "0013"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column("issues", sa.Column("due_date", sa.Date(), nullable=True))
    op.add_column(
        "issues",
        sa.Column("affects_price", sa.Boolean(), server_default=sa.text("false"), nullable=False),
    )
    op.add_column(
        "issues",
        sa.Column("affects_time", sa.Boolean(), server_default=sa.text("false"), nullable=False),
    )
    # Whose move it is once the issue is marked fixed: the author checks it (Э2).
    op.add_column("issues", sa.Column("author_party", sa.Text(), nullable=True))


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("issues", "author_party")
    op.drop_column("issues", "affects_time")
    op.drop_column("issues", "affects_price")
    op.drop_column("issues", "due_date")
