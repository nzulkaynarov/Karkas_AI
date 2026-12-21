"""notifications: one message per event to each person, their settings, moves of the ball

Revision ID: 0010
Revises: 0009
Create Date: 2026-12-21 19:00:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0010"
down_revision: str | Sequence[str] | None = "0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

NOW = sa.text("now()")


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "notification_marks",
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("ref", sa.Text(), nullable=False),
        sa.Column("value", sa.Text(), server_default="", nullable=False),
        sa.Column("changed_at", sa.DateTime(timezone=True), server_default=NOW, nullable=False),
        sa.PrimaryKeyConstraint("kind", "ref"),
    )
    op.create_table(
        "ball_moves",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("ref", sa.Text(), nullable=False),
        sa.Column("party", sa.Text(), nullable=False),
        sa.Column("at", sa.DateTime(timezone=True), server_default=NOW, nullable=False),
        sa.Column("answered_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_ball_moves_party", "ball_moves", ["party"])
    op.create_table(
        "notifications",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("person", sa.Text(), nullable=False),
        sa.Column("event", sa.Text(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("body", sa.Text(), server_default="", nullable=False),
        sa.Column("link", sa.Text(), server_default="", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=NOW, nullable=False),
        sa.Column("read_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("send_error", sa.Text(), server_default="", nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ux_notifications_person_event", "notifications", ["person", "event"], unique=True
    )
    op.create_table(
        "notification_prefs",
        sa.Column("person", sa.Text(), nullable=False),
        sa.Column("channel", sa.Text(), server_default="portal", nullable=False),
        sa.Column("ball", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("decisions", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("documents", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("digest", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("telegram_chat", sa.Text(), nullable=True),
        sa.Column("link_code", sa.Text(), nullable=True),
        sa.Column("link_code_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=NOW, nullable=False),
        sa.PrimaryKeyConstraint("person"),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table("notification_prefs")
    op.drop_index("ux_notifications_person_event", table_name="notifications")
    op.drop_table("notifications")
    op.drop_index("ix_ball_moves_party", table_name="ball_moves")
    op.drop_table("ball_moves")
    op.drop_table("notification_marks")
