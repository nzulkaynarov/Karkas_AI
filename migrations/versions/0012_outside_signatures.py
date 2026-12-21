"""Outside signatures: who signs step 8 of an assignment, who signs as whom, the signatures

Revision ID: 0012
Revises: 0011
Create Date: 2026-12-21 23:00:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0012"
down_revision: str | Sequence[str] | None = "0011"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        "tasks", sa.Column("signed_by", sa.Text(), server_default="stage", nullable=False)
    )
    # The ИИ-ГИП's assignments are internal work: nothing is signed from outside.
    op.execute("UPDATE tasks SET signed_by = 'none' WHERE assignee = 'ai:gip'")
    op.add_column(
        "team_members", sa.Column("signs_as", sa.Text(), server_default="", nullable=False)
    )
    op.create_table(
        "signatures",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("subject", sa.Text(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("signer", sa.Text(), nullable=False),
        sa.Column("member_id", sa.BigInteger(), nullable=True),
        sa.Column("signer_name", sa.Text(), nullable=False),
        sa.Column("decision", sa.Text(), nullable=False),
        sa.Column("note", sa.Text(), server_default="", nullable=False),
        sa.Column("entered_by_name", sa.Text(), nullable=False),
        sa.Column("entered_by_role", sa.Text(), nullable=False),
        sa.Column("received_via", sa.Text(), server_default="", nullable=False),
        sa.Column("received_on", sa.Date(), nullable=True),
        sa.Column(
            "proof",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["member_id"], ["team_members.id"], name="fk_signatures_member_id_team_members"
        ),
        sa.PrimaryKeyConstraint("id", name="pk_signatures"),
    )
    op.create_index("ix_signatures_subject", "signatures", ["subject"], unique=False)


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index("ix_signatures_subject", table_name="signatures")
    op.drop_table("signatures")
    op.drop_column("team_members", "signs_as")
    op.drop_column("tasks", "signed_by")
