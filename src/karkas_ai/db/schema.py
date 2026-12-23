"""Tables of the record store (SQLAlchemy Core). Changes go through Alembic migrations."""

from __future__ import annotations

from sqlalchemy import (
    BigInteger,
    Boolean,
    Column,
    Date,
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
    # Raised from the site as «it stops the work»: the move is urgent.
    Column("blocks_work", Boolean, nullable=False, server_default=text("false")),
    # Э3: by when, and whether it touches the price or the schedule (migration 0014).
    Column("due_date", Date),
    Column("affects_price", Boolean, nullable=False, server_default=text("false")),
    Column("affects_time", Boolean, nullable=False, server_default=text("false")),
    # Э2: the author's party, whose move it is once the issue is marked fixed.
    Column("author_party", Text),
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
    # The ИИ-ГИП's summary of what accepting would change (prepared, never decides).
    Column("ai_summary", Text, nullable=False, server_default=""),
    Column("ai_summary_wait", Text, nullable=False, server_default=""),
    Column("ai_summary_trace", Text),
    Column("ai_summary_at", DateTime(timezone=True)),
    Index("ix_issue_proposals_issue_id", "issue_id"),
    Index("ix_issue_proposals_status", "status"),
)


# An assignment: one path for any work — task, inputs, work, result, check, approval.
tasks = Table(
    "tasks",
    metadata,
    _id(),
    Column("title", Text, nullable=False),
    Column("brief", Text, nullable=False, server_default=""),
    Column("domain", Text, nullable=False),
    Column("stage", Text, nullable=False),
    Column("template_key", Text),
    Column("assignee", Text, nullable=False),
    Column("approver", Text, nullable=False),
    Column("issued_by_name", Text, nullable=False),
    Column("issued_by_role", Text, nullable=False),
    Column("due_date", Date),
    Column("state", Text, nullable=False, server_default="inputs"),
    Column("ball_party", Text),
    Column("inputs", JSONB, nullable=False, server_default=text("'[]'::jsonb")),
    Column("inputs_confirmed", JSONB, nullable=False, server_default=text("'{}'::jsonb")),
    Column("inputs_confirmed_at", DateTime(timezone=True)),
    Column("inputs_confirmed_by", Text),
    Column("checks", JSONB, nullable=False, server_default=text("'[]'::jsonb")),
    Column("work_hint", Text, nullable=False, server_default=""),
    Column("work_link", Text, nullable=False, server_default=""),
    # Assignments of the ИИ-ГИП: kind of instruction (reference/work/heavy/fast).
    Column("ai_class", Text, nullable=True),
    # Who signs step 8 from outside: a signer key of the object template, "stage" (with
    # the stage result) or "none" (internal work, it ends at step 6).
    Column("signed_by", Text, nullable=False, server_default="stage"),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=NOW),
    Column("updated_at", DateTime(timezone=True), nullable=False, server_default=NOW),
    Index("ix_tasks_stage", "stage"),
    Index("ix_tasks_ball_party", "ball_party"),
    Index(
        "ux_tasks_template_key",
        "template_key",
        unique=True,
        postgresql_where=text("template_key IS NOT NULL"),
    ),
)

# Each handed-in result is a version; files stay on disk under 02_WORK_IN_PROGRESS/tasks.
task_results = Table(
    "task_results",
    metadata,
    _id(),
    Column("task_id", BigInteger, ForeignKey("tasks.id", ondelete="CASCADE"), nullable=False),
    Column("version", Integer, nullable=False),
    Column("note", Text, nullable=False, server_default=""),
    Column("made_by", Text, nullable=False),
    Column("entered_by_name", Text, nullable=False),
    Column("entered_by_role", Text, nullable=False),
    Column("files", JSONB, nullable=False, server_default=text("'[]'::jsonb")),
    Column("checks", JSONB, nullable=False, server_default=text("'[]'::jsonb")),
    Column("inputs", JSONB, nullable=False, server_default=text("'{}'::jsonb")),
    Column("status", Text, nullable=False, server_default="submitted"),
    Column("return_note", Text, nullable=False, server_default=""),
    Column("submitted_at", DateTime(timezone=True), nullable=False, server_default=NOW),
    # Langfuse trace of the model call that made this version (ИИ-ГИП results only).
    Column("trace_id", Text, nullable=True),
    # Entered for a participant without access: how and when it was received from them.
    Column("received_via", Text, nullable=False, server_default=""),
    Column("received_on", Date),
    Column("final_confirmed", Boolean),
    # A design result: which file is the view of which room ({key: {file, label}}).
    Column("views", JSONB, nullable=False, server_default=text("'{}'::jsonb")),
    Column("approved_by", Text),
    Column("approved_at", DateTime(timezone=True)),
    Index("ix_task_results_task_id", "task_id"),
    Index("ux_task_results_task_version", "task_id", "version", unique=True),
)

# Signatures from outside (the reference process: the firm never signs its own result).
# subject "task:<id>" signs a result version; a stage package signs as "stage:<key>" (3.3).
signatures = Table(
    "signatures",
    metadata,
    _id(),
    Column("subject", Text, nullable=False),
    Column("version", Integer, nullable=False),
    Column("signer", Text, nullable=False),
    Column("member_id", BigInteger, ForeignKey("team_members.id")),
    Column("signer_name", Text, nullable=False),
    Column("decision", Text, nullable=False),
    Column("note", Text, nullable=False, server_default=""),
    Column("entered_by_name", Text, nullable=False),
    Column("entered_by_role", Text, nullable=False),
    # Entered for the signer: how and when it was received, and the proof attached.
    Column("received_via", Text, nullable=False, server_default=""),
    Column("received_on", Date),
    Column("proof", JSONB, nullable=False, server_default=text("'[]'::jsonb")),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=NOW),
    Index("ix_signatures_subject", "subject"),
)

# A stage's package as sent to the outside parties for signing: what was in it (files and
# their hashes) is frozen with the version; a signature (subject "stage:<key>") refers to it.
stage_packages = Table(
    "stage_packages",
    metadata,
    _id(),
    Column("stage", Text, nullable=False),
    Column("version", Integer, nullable=False),
    # sent → signed | returned | superseded (a newer version was sent)
    Column("status", Text, nullable=False, server_default="sent"),
    Column("manifest", JSONB, nullable=False, server_default=text("'{}'::jsonb")),
    Column("sent_by_name", Text, nullable=False),
    Column("sent_by_role", Text, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=NOW),
    Column("closed_at", DateTime(timezone=True)),
    Index("ux_stage_packages_stage_version", "stage", "version", unique=True),
)

# Kept as a record: who took the former editor's project for editing (plan К11, retired 2026-12-23).
model_checkouts = Table(
    "model_checkouts",
    metadata,
    _id(),
    Column("project", Text, nullable=False),
    Column("base_version", Integer, nullable=False),
    # out → returned | released
    Column("state", Text, nullable=False, server_default="out"),
    Column("token_hash", Text, nullable=False),
    Column("taken_by_name", Text, nullable=False),
    Column("taken_by_party", Text, nullable=False),
    Column("taken_at", DateTime(timezone=True), nullable=False, server_default=NOW),
    Column("closed_by_name", Text),
    Column("closed_at", DateTime(timezone=True)),
    Column("result", JSONB, nullable=False, server_default=text("'{}'::jsonb")),
    Index(
        "ux_model_checkouts_out",
        "project",
        unique=True,
        postgresql_where=text("state = 'out'"),
    ),
)

task_events = Table(
    "task_events",
    metadata,
    _id(),
    Column("task_id", BigInteger, ForeignKey("tasks.id", ondelete="CASCADE"), nullable=False),
    Column("kind", Text, nullable=False),
    Column("author_name", Text, nullable=False),
    Column("author_role", Text, nullable=False),
    Column("body", Text, nullable=False, server_default=""),
    Column("data", JSONB, nullable=False, server_default=text("'{}'::jsonb")),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=NOW),
    Index("ix_task_events_task_id", "task_id"),
)


# The object's moves between the template's stages: who moved it and what the gates said.
object_stage_events = Table(
    "object_stage_events",
    metadata,
    _id(),
    Column("stage", Text, nullable=False),
    Column("from_stage", Text),
    Column("by_name", Text, nullable=False),
    Column("by_role", Text, nullable=False),
    Column("note", Text, nullable=False, server_default=""),
    Column("gates", JSONB, nullable=False, server_default=text("'[]'::jsonb")),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=NOW),
)


# The object's sections: those of the template and those the lead engineer added.
object_sections = Table(
    "object_sections",
    metadata,
    Column("key", Text, primary_key=True),
    Column("name", Text, nullable=False),
    Column("origin", Text, nullable=False, server_default="added"),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=NOW),
)

# Team as data: any specialist or company, what they work as, their sections and one of the
# five access levels fixed in code (or no access, with someone who enters for them).
team_members = Table(
    "team_members",
    metadata,
    _id(),
    Column("kind", Text, nullable=False),
    Column("name", Text, nullable=False),
    Column("contact_name", Text, nullable=False, server_default=""),
    Column("contact", Text, nullable=False, server_default=""),
    Column("works_as", Text, nullable=False, server_default=""),
    Column("sections", JSONB, nullable=False, server_default=text("'[]'::jsonb")),
    Column("access", Text, nullable=False),
    Column("proxy_id", BigInteger, ForeignKey("team_members.id")),
    # An outside party this participant signs for (a signer key of the object template).
    Column("signs_as", Text, nullable=False, server_default=""),
    Column("confirm_inputs", Boolean, nullable=False, server_default=text("true")),
    Column("active", Boolean, nullable=False, server_default=text("true")),
    Column("created_by", Text, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=NOW),
    Column("updated_at", DateTime(timezone=True), nullable=False, server_default=NOW),
    Column("last_seen_at", DateTime(timezone=True)),
)

# Personal sign-in links (invite, single use) and the sessions they open; only hashes kept.
member_tokens = Table(
    "member_tokens",
    metadata,
    _id(),
    Column(
        "member_id", BigInteger, ForeignKey("team_members.id", ondelete="CASCADE"), nullable=False
    ),
    Column("kind", Text, nullable=False),
    Column("token_hash", Text, nullable=False, unique=True),
    Column("expires_at", DateTime(timezone=True), nullable=False),
    Column("used_at", DateTime(timezone=True)),
    Column("revoked_at", DateTime(timezone=True)),
    Column("created_by", Text, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=NOW),
    Index("ix_member_tokens_member_id", "member_id"),
)


# What the client is shown, and since when (plan package 2.9: approved room views).
client_showings = Table(
    "client_showings",
    metadata,
    _id(),
    Column("what", Text, nullable=False),
    Column("versions", JSONB, nullable=False, server_default=text("'{}'::jsonb")),
    Column("by_name", Text, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=NOW),
    Column("closed_at", DateTime(timezone=True)),
)


# Standing instructions of the ИИ-ГИП (plan package 2.11): switched on or off from the
# interface (the template gives the default), and each run — one per event, never twice.
ai_routine_settings = Table(
    "ai_routine_settings",
    metadata,
    Column("key", Text, primary_key=True),
    Column("enabled", Boolean, nullable=False),
    # Events before this moment do not start it (switching on does not replay history).
    Column("since", DateTime(timezone=True), nullable=False),
    Column("changed_by", Text, nullable=False),
    Column("changed_at", DateTime(timezone=True), nullable=False, server_default=NOW),
)

ai_routine_runs = Table(
    "ai_routine_runs",
    metadata,
    _id(),
    Column("routine", Text, nullable=False),
    Column("ref", Text, nullable=False),
    Column("label", Text, nullable=False, server_default=""),
    Column("task_id", BigInteger, ForeignKey("tasks.id", ondelete="SET NULL")),
    Column("job_ids", Text, nullable=False, server_default=""),
    Column("body", Text, nullable=False, server_default=""),
    Column("trace_id", Text),
    Column("wait", Text, nullable=False, server_default=""),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=NOW),
    Index("ux_ai_routine_runs_routine_ref", "routine", "ref", unique=True),
)


# Notifications (plan package 2.14): what was last seen of each object (to notice a change),
# each move of the ball (the «answered within 24 hours» measure), one message per event to
# each person, and each person's settings (where to, what about, their Telegram chat).
notification_marks = Table(
    "notification_marks",
    metadata,
    Column("kind", Text, primary_key=True),
    Column("ref", Text, primary_key=True),
    Column("value", Text, nullable=False, server_default=""),
    Column("changed_at", DateTime(timezone=True), nullable=False, server_default=NOW),
)

ball_moves = Table(
    "ball_moves",
    metadata,
    _id(),
    Column("kind", Text, nullable=False),
    Column("ref", Text, nullable=False),
    Column("party", Text, nullable=False),
    Column("at", DateTime(timezone=True), nullable=False, server_default=NOW),
    Column("answered_at", DateTime(timezone=True)),
    Index("ix_ball_moves_party", "party"),
)

notifications = Table(
    "notifications",
    metadata,
    _id(),
    Column("person", Text, nullable=False),
    Column("event", Text, nullable=False),
    Column("kind", Text, nullable=False),
    Column("title", Text, nullable=False),
    Column("body", Text, nullable=False, server_default=""),
    Column("link", Text, nullable=False, server_default=""),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=NOW),
    Column("read_at", DateTime(timezone=True)),
    Column("sent_at", DateTime(timezone=True)),
    Column("send_error", Text, nullable=False, server_default=""),
    Index("ux_notifications_person_event", "person", "event", unique=True),
)

notification_prefs = Table(
    "notification_prefs",
    metadata,
    Column("person", Text, primary_key=True),
    Column("channel", Text, nullable=False, server_default="portal"),
    Column("ball", Boolean, nullable=False, server_default=text("true")),
    Column("decisions", Boolean, nullable=False, server_default=text("true")),
    Column("documents", Boolean, nullable=False, server_default=text("true")),
    Column("digest", Boolean, nullable=False, server_default=text("false")),
    Column("telegram_chat", Text),
    Column("link_code", Text),
    Column("link_code_at", DateTime(timezone=True)),
    Column("updated_at", DateTime(timezone=True), nullable=False, server_default=NOW),
)
