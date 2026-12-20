"""Tables of the record store (SQLAlchemy Core). Changes go through Alembic migrations."""

from __future__ import annotations

from sqlalchemy import (
    BigInteger,
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Identity,
    Index,
    Integer,
    MetaData,
    Table,
    Text,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB

metadata = MetaData(
    naming_convention={
        "ix": "ix_%(table_name)s_%(column_0_name)s",
        "uq": "uq_%(table_name)s_%(column_0_name)s",
        "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
        "pk": "pk_%(table_name)s",
    }
)

NOW = text("now()")


def _id() -> Column[int]:
    return Column("id", BigInteger, Identity(always=False), primary_key=True)


# Location-bound issue (BCF-like topic): place, thread, and whose move it is.
issues = Table(
    "issues",
    metadata,
    _id(),
    Column("title", Text, nullable=False),
    Column("description", Text, nullable=False, server_default=""),
    Column("status", Text, nullable=False, server_default="open"),
    Column("ball_party", Text),
    Column("author_name", Text, nullable=False),
    Column("author_role", Text, nullable=False),
    Column("origin_domain", Text, nullable=False),
    Column("affected_domains", JSONB, nullable=False, server_default=text("'[]'::jsonb")),
    Column("red_zone", Boolean, nullable=False, server_default=text("false")),
    Column("room_num", Integer),
    Column("element_mark", Text),
    Column("plan_x_mm", Float),
    Column("plan_y_mm", Float),
    Column("sheet_pkg", Text),
    Column("sheet_file", Text),
    Column("sheet_page", Integer),
    Column("sheet_x", Float),
    Column("sheet_y", Float),
    Column("scene_point", JSONB),
    Column("proposal_id", Text),
    Column("resolved_versions", JSONB, nullable=False, server_default=text("'[]'::jsonb")),
    Column("legacy_id", Text, unique=True),
    Column("client_id", Text),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=NOW),
    Column("updated_at", DateTime(timezone=True), nullable=False, server_default=NOW),
    Index("ix_issues_status", "status"),
    Index("ix_issues_ball_party", "ball_party"),
    Index("ix_issues_room_num", "room_num"),
    Index(
        "ux_issues_client_id",
        "client_id",
        unique=True,
        postgresql_where=text("client_id IS NOT NULL"),
    ),
)

issue_events = Table(
    "issue_events",
    metadata,
    _id(),
    Column("issue_id", BigInteger, ForeignKey("issues.id", ondelete="CASCADE"), nullable=False),
    Column("kind", Text, nullable=False),
    Column("author_name", Text, nullable=False),
    Column("author_role", Text, nullable=False),
    Column("body", Text, nullable=False, server_default=""),
    Column("data", JSONB, nullable=False, server_default=text("'{}'::jsonb")),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=NOW),
    Index("ix_issue_events_issue_id", "issue_id"),
)

issue_attachments = Table(
    "issue_attachments",
    metadata,
    _id(),
    Column("issue_id", BigInteger, ForeignKey("issues.id", ondelete="CASCADE"), nullable=False),
    Column("event_id", BigInteger, ForeignKey("issue_events.id", ondelete="SET NULL")),
    Column("stored_name", Text, nullable=False, unique=True),
    Column("original_name", Text, nullable=False),
    Column("content_type", Text, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=NOW),
    Index("ix_issue_attachments_issue_id", "issue_id"),
)

issue_proposals = Table(
    "issue_proposals",
    metadata,
    _id(),
    Column("issue_id", BigInteger, ForeignKey("issues.id", ondelete="CASCADE"), nullable=False),
    Column("kind", Text, nullable=False),
    Column("element_mark", Text, nullable=False),
    Column("record_id", Text, nullable=False),
    Column("changes", JSONB, nullable=False),
    Column("impacts", JSONB, nullable=False, server_default=text("'[]'::jsonb")),
    Column("red_zone_note", Text, nullable=False, server_default=""),
    Column("note", Text, nullable=False, server_default=""),
    Column("author_name", Text, nullable=False),
    Column("author_role", Text, nullable=False),
    Column("status", Text, nullable=False, server_default="pending"),
    Column("job_id", Text),
    Column("error", Text, nullable=False, server_default=""),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=NOW),
    Column("decided_at", DateTime(timezone=True)),
    Column("decided_by", Text),
    Index("ix_issue_proposals_issue_id", "issue_id"),
    Index("ix_issue_proposals_status", "status"),
)
