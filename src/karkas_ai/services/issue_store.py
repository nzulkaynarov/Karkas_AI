"""Location-bound issues (BCF-like topics) stored in SQLite under 02_WORK_IN_PROGRESS/issues/.

An issue is pinned to a place (room, element mark, plan point in model mm, sheet point),
carries a thread of events (comments, ball passes, status changes, linked proposals)
and always names one party whose move it is ("ball in court").

Parties are portal roles (`role:gip`, `role:foreman`, `role:guest`) or project
disciplines (`domain:D02_Electrical_Automation`, ...), so no people are hardcoded.

The database lives outside Git and outside rebuild snapshots: a failed model rebuild
must never roll back field conversations.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, get_args
from uuid import uuid4

from karkas_ai.models import (
    DomainCode,
    IssueAttachment,
    IssueDetail,
    IssueEvent,
    IssueLocation,
    IssueParty,
    IssueProposal,
    IssueScenePoint,
    IssueStatus,
    IssueSummary,
    ProposalChange,
)
from karkas_ai.services.auth import Principal
from karkas_ai.services.intake_service import sanitize_filename

ISSUES_DIRNAME = "issues"
DB_FILENAME = "issues.sqlite3"
ATTACHMENTS_DIRNAME = "attachments"
LEGACY_REGISTER = "rfc_register.json"
ATTACHMENT_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".heic", ".pdf", ".m4a", ".mp3", ".ogg"}
MAX_ATTACHMENT_BYTES = 25 * 1024 * 1024

DOMAIN_LABELS: dict[str, str] = {
    "D01_Architecture_Layout": "Архитектура и проёмы",
    "D02_Electrical_Automation": "Электрика",
    "D03_MEP_HVAC_Plumbing": "Отопление и водоснабжение",
    "D04_Custom_Fabrication": "Мебель и изделия",
    "D05_Visuals_Landscape": "Визуализация и участок",
}
PARTY_ROLE_LABELS: dict[str, str] = {"gip": "ГИП", "foreman": "Прораб", "guest": "Заказчик"}

# Each entry upgrades the schema by one version (PRAGMA user_version).
_MIGRATIONS: tuple[str, ...] = (
    """
    CREATE TABLE issues (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        title TEXT NOT NULL,
        description TEXT NOT NULL DEFAULT '',
        status TEXT NOT NULL DEFAULT 'open',
        ball_party TEXT,
        author_name TEXT NOT NULL,
        author_role TEXT NOT NULL,
        origin_domain TEXT NOT NULL,
        affected_domains TEXT NOT NULL DEFAULT '[]',
        red_zone INTEGER NOT NULL DEFAULT 0,
        room_num INTEGER,
        element_mark TEXT,
        plan_x_mm REAL,
        plan_y_mm REAL,
        sheet_pkg TEXT,
        sheet_file TEXT,
        sheet_page INTEGER,
        sheet_x REAL,
        sheet_y REAL,
        proposal_id TEXT,
        resolved_versions TEXT NOT NULL DEFAULT '[]',
        legacy_id TEXT UNIQUE,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
    );
    CREATE TABLE issue_events (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        issue_id INTEGER NOT NULL REFERENCES issues(id) ON DELETE CASCADE,
        kind TEXT NOT NULL,
        author_name TEXT NOT NULL,
        author_role TEXT NOT NULL,
        body TEXT NOT NULL DEFAULT '',
        data TEXT NOT NULL DEFAULT '{}',
        created_at TEXT NOT NULL
    );
    CREATE TABLE issue_attachments (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        issue_id INTEGER NOT NULL REFERENCES issues(id) ON DELETE CASCADE,
        event_id INTEGER REFERENCES issue_events(id) ON DELETE SET NULL,
        stored_name TEXT NOT NULL UNIQUE,
        original_name TEXT NOT NULL,
        content_type TEXT NOT NULL,
        created_at TEXT NOT NULL
    );
    CREATE INDEX ix_issues_status ON issues(status);
    CREATE INDEX ix_issues_ball ON issues(ball_party);
    CREATE INDEX ix_issues_room ON issues(room_num);
    CREATE INDEX ix_issue_events_issue ON issue_events(issue_id);
    CREATE INDEX ix_issue_attachments_issue ON issue_attachments(issue_id);
    """,
    """
    CREATE TABLE issue_proposals (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        issue_id INTEGER NOT NULL REFERENCES issues(id) ON DELETE CASCADE,
        kind TEXT NOT NULL,
        element_mark TEXT NOT NULL,
        record_id TEXT NOT NULL,
        changes TEXT NOT NULL,
        impacts TEXT NOT NULL DEFAULT '[]',
        red_zone_note TEXT NOT NULL DEFAULT '',
        note TEXT NOT NULL DEFAULT '',
        author_name TEXT NOT NULL,
        author_role TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'pending',
        job_id TEXT,
        error TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL,
        decided_at TEXT,
        decided_by TEXT
    );
    CREATE INDEX ix_issue_proposals_issue ON issue_proposals(issue_id);
    CREATE INDEX ix_issue_proposals_status ON issue_proposals(status);
    """,
    """
    ALTER TABLE issues ADD COLUMN client_id TEXT;
    CREATE UNIQUE INDEX ux_issues_client_id ON issues(client_id) WHERE client_id IS NOT NULL;
    """,
    """
    ALTER TABLE issues ADD COLUMN scene_point TEXT;
    """,
)

# Proposals in these states block a new one on the same issue.
OPEN_PROPOSAL_STATES = ("pending", "applying")
SYSTEM_PRINCIPAL = Principal(name="Karkas Desk", role="gip")

_VALID_DOMAINS: frozenset[str] = frozenset(get_args(DomainCode))


class IssueNotFoundError(LookupError):
    """Raised when an issue id does not exist."""


class IssueValidationError(ValueError):
    """Raised for an invalid party, attachment or transition."""


def _now() -> str:
    return datetime.now(UTC).isoformat()


def issues_dir(wip_dir: Path) -> Path:
    return wip_dir / ISSUES_DIRNAME


def attachments_dir(wip_dir: Path) -> Path:
    return issues_dir(wip_dir) / ATTACHMENTS_DIRNAME


def issue_number(issue_id: int) -> str:
    return f"№{issue_id}"


# --- Parties ---------------------------------------------------------------------------


def party_label(key: str) -> str:
    kind, _, value = key.partition(":")
    if kind == "role" and value in PARTY_ROLE_LABELS:
        return PARTY_ROLE_LABELS[value]
    if kind == "domain" and value in DOMAIN_LABELS:
        return DOMAIN_LABELS[value]
    raise IssueValidationError(f"Unknown party '{key}'.")


def make_party(key: str) -> IssueParty:
    return IssueParty(key=key, label=party_label(key))


def list_parties() -> list[IssueParty]:
    """All parties an issue can wait on: portal roles first, then disciplines."""
    keys = [f"role:{role}" for role in PARTY_ROLE_LABELS] + [
        f"domain:{code}" for code in DOMAIN_LABELS
    ]
    return [make_party(key) for key in keys]


def principal_party(principal: Principal) -> str:
    return f"role:{principal.role}"


def _is_mine(ball_party: str | None, principal: Principal | None) -> bool:
    return bool(principal and ball_party and ball_party == principal_party(principal))


# --- Connection & migrations -----------------------------------------------------------


@contextmanager
def _connect(wip_dir: Path) -> Iterator[sqlite3.Connection]:
    root = issues_dir(wip_dir)
    root.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(root / DB_FILENAME, timeout=15.0)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA journal_mode = WAL")
        _migrate(conn)
        _import_legacy_register(conn, wip_dir)
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _migrate(conn: sqlite3.Connection) -> None:
    version = int(conn.execute("PRAGMA user_version").fetchone()[0])
    for index, script in enumerate(_MIGRATIONS[version:], start=version + 1):
        conn.executescript(f"BEGIN;\n{script}\nPRAGMA user_version = {index};\nCOMMIT;")


def _import_legacy_register(conn: sqlite3.Connection, wip_dir: Path) -> None:
    """One-time import of the old JSON RFC register; the file is renamed afterwards."""
    legacy = wip_dir / LEGACY_REGISTER
    if not legacy.is_file():
        return
    try:
        rows = json.loads(legacy.read_text(encoding="utf-8"))
    except ValueError:
        return
    status_map = {"open": "open", "approved": "proposed", "rejected": "rejected"}
    for row in rows:
        legacy_id = str(row.get("id") or "")
        if (
            not legacy_id
            or conn.execute("SELECT 1 FROM issues WHERE legacy_id = ?", (legacy_id,)).fetchone()
        ):
            continue
        origin = row.get("origin_domain") or "D01_Architecture_Layout"
        created = row.get("created_at") or _now()
        cur = conn.execute(
            """INSERT INTO issues (title, description, status, ball_party, author_name,
                   author_role, origin_domain, affected_domains, red_zone, legacy_id,
                   created_at, updated_at)
               VALUES (?, ?, ?, ?, ?, 'foreman', ?, ?, ?, ?, ?, ?)""",
            (
                row.get("title") or legacy_id,
                row.get("description") or "",
                status_map.get(row.get("status"), "resolved"),
                "role:gip",
                row.get("author") or "—",
                origin,
                json.dumps(row.get("affected_domains") or [origin]),
                int(bool(row.get("red_zone"))),
                legacy_id,
                created,
                row.get("updated_at") or created,
            ),
        )
        body = f"Перенесено из реестра RFC ({legacy_id})."
        if row.get("photo_url"):
            body += f" Фото: {row['photo_url']}"
        conn.execute(
            """INSERT INTO issue_events (issue_id, kind, author_name, author_role, body,
                   created_at) VALUES (?, 'created', ?, 'foreman', ?, ?)""",
            (cur.lastrowid, row.get("author") or "—", body, created),
        )
    conn.commit()
    legacy.rename(legacy.with_name(LEGACY_REGISTER + ".migrated"))


# --- Row mapping -----------------------------------------------------------------------


def _location(row: sqlite3.Row) -> IssueLocation:
    return IssueLocation(
        room_num=row["room_num"],
        element_mark=row["element_mark"],
        plan_x_mm=row["plan_x_mm"],
        plan_y_mm=row["plan_y_mm"],
        sheet_pkg=row["sheet_pkg"],
        sheet_file=row["sheet_file"],
        sheet_page=row["sheet_page"],
        sheet_x=row["sheet_x"],
        sheet_y=row["sheet_y"],
        scene=(
            IssueScenePoint.model_validate_json(row["scene_point"]) if row["scene_point"] else None
        ),
    )


def _summary(row: sqlite3.Row, principal: Principal | None) -> IssueSummary:
    ball = row["ball_party"]
    return IssueSummary(
        id=row["id"],
        number=issue_number(row["id"]),
        title=row["title"],
        status=row["status"],
        location=_location(row),
        ball=make_party(ball) if ball else None,
        ball_is_mine=_is_mine(ball, principal),
        author_name=row["author_name"],
        origin_domain=row["origin_domain"],
        affected_domains=json.loads(row["affected_domains"]),
        red_zone=bool(row["red_zone"]),
        proposal_id=row["proposal_id"],
        resolved_versions=json.loads(row["resolved_versions"]),
        comment_count=row["comment_count"],
        attachment_count=row["attachment_count"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


_SUMMARY_SQL = """
    SELECT i.*,
        (SELECT COUNT(*) FROM issue_events e WHERE e.issue_id = i.id AND e.kind = 'comment')
            AS comment_count,
        (SELECT COUNT(*) FROM issue_attachments a WHERE a.issue_id = i.id) AS attachment_count
    FROM issues i
"""


def _proposal(row: sqlite3.Row) -> IssueProposal:
    return IssueProposal(
        id=row["id"],
        kind=row["kind"],
        element_mark=row["element_mark"],
        record_id=row["record_id"],
        changes=[ProposalChange.model_validate(c) for c in json.loads(row["changes"])],
        impacts=json.loads(row["impacts"]),
        red_zone_note=row["red_zone_note"],
        note=row["note"],
        author_name=row["author_name"],
        author_role=row["author_role"],
        status=row["status"],
        job_id=row["job_id"],
        error=row["error"],
        created_at=row["created_at"],
        decided_at=row["decided_at"],
        decided_by=row["decided_by"],
    )


def _attachment_url(stored_name: str) -> str:
    return f"/api/issues/attachments/{stored_name}"


# --- Writes ----------------------------------------------------------------------------


def _store_attachments(
    conn: sqlite3.Connection,
    wip_dir: Path,
    issue_id: int,
    event_id: int,
    files: list[tuple[str, str, bytes]],
) -> None:
    if not files:
        return
    target = attachments_dir(wip_dir)
    target.mkdir(parents=True, exist_ok=True)
    for original, content_type, payload in files:
        safe = sanitize_filename(original)
        ext = Path(safe).suffix.lower()
        if ext not in ATTACHMENT_EXTENSIONS:
            raise IssueValidationError(f"Unsupported attachment type '{ext}'.")
        if len(payload) > MAX_ATTACHMENT_BYTES:
            raise IssueValidationError(f"Attachment '{safe}' exceeds 25 MB.")
        stored = f"issue{issue_id}_{uuid4().hex[:10]}{ext}"
        (target / stored).write_bytes(payload)
        conn.execute(
            """INSERT INTO issue_attachments (issue_id, event_id, stored_name, original_name,
                   content_type, created_at) VALUES (?, ?, ?, ?, ?, ?)""",
            (issue_id, event_id, stored, safe, content_type or "application/octet-stream", _now()),
        )


def _add_event(
    conn: sqlite3.Connection,
    issue_id: int,
    kind: str,
    principal: Principal,
    body: str = "",
    data: dict[str, Any] | None = None,
) -> int:
    cur = conn.execute(
        """INSERT INTO issue_events (issue_id, kind, author_name, author_role, body, data,
               created_at) VALUES (?, ?, ?, ?, ?, ?, ?)""",
        (
            issue_id,
            kind,
            principal.name,
            principal.role,
            body.strip(),
            json.dumps(data or {}, ensure_ascii=False),
            _now(),
        ),
    )
    conn.execute("UPDATE issues SET updated_at = ? WHERE id = ?", (_now(), issue_id))
    return int(cur.lastrowid or 0)


def _validate_domains(domains: list[str]) -> list[str]:
    bad = [d for d in domains if d not in _VALID_DOMAINS]
    if bad:
        raise IssueValidationError(f"Unknown domain(s): {', '.join(bad)}.")
    return list(dict.fromkeys(domains))


def create_issue(
    wip_dir: Path,
    principal: Principal,
    title: str,
    description: str = "",
    location: IssueLocation | None = None,
    ball: str | None = None,
    origin_domain: str = "D01_Architecture_Layout",
    affected_domains: list[str] | None = None,
    red_zone: bool = False,
    attachments: list[tuple[str, str, bytes]] | None = None,
    client_id: str | None = None,
) -> IssueDetail:
    """Open a new issue; its ball goes to `ball`, else to the ГИП.

    `client_id` is generated on the device; a retry of the same submission (e.g. from
    the offline outbox after a lost response) returns the issue created the first time.
    """
    title = title.strip()
    client_id = (client_id or "").strip()[:64] or None
    if client_id:
        with _connect(wip_dir) as conn:
            existing = conn.execute(
                "SELECT id FROM issues WHERE client_id = ?", (client_id,)
            ).fetchone()
        if existing:
            return get_issue(wip_dir, int(existing["id"]), principal)
    if not title:
        raise IssueValidationError("Issue title must not be empty.")
    ball_key = ball or "role:gip"
    party_label(ball_key)
    origin = _validate_domains([origin_domain])[0]
    affected = _validate_domains(affected_domains or [origin])
    loc = location or IssueLocation()
    now = _now()
    with _connect(wip_dir) as conn:
        cur = conn.execute(
            """INSERT INTO issues (title, description, status, ball_party, author_name,
                   author_role, origin_domain, affected_domains, red_zone, room_num,
                   element_mark, plan_x_mm, plan_y_mm, sheet_pkg, sheet_file, sheet_page,
                   sheet_x, sheet_y, created_at, updated_at, client_id, scene_point)
               VALUES (?, ?, 'open', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                title,
                description.strip(),
                ball_key,
                principal.name,
                principal.role,
                origin,
                json.dumps(affected),
                int(red_zone),
                loc.room_num,
                (loc.element_mark or "").strip() or None,
                loc.plan_x_mm,
                loc.plan_y_mm,
                loc.sheet_pkg,
                loc.sheet_file,
                loc.sheet_page,
                loc.sheet_x,
                loc.sheet_y,
                now,
                now,
                client_id,
                loc.scene.model_dump_json() if loc.scene else None,
            ),
        )
        issue_id = int(cur.lastrowid or 0)
        event_id = _add_event(conn, issue_id, "created", principal, description, {"ball": ball_key})
        _store_attachments(conn, wip_dir, issue_id, event_id, attachments or [])
    return get_issue(wip_dir, issue_id, principal)


def add_comment(
    wip_dir: Path,
    issue_id: int,
    principal: Principal,
    body: str,
    pass_ball_to: str | None = None,
    attachments: list[tuple[str, str, bytes]] | None = None,
) -> IssueDetail:
    """Post a message (optionally with files) and optionally pass the ball in one step."""
    if not body.strip() and not attachments:
        raise IssueValidationError("A comment needs text or an attachment.")
    if pass_ball_to:
        party_label(pass_ball_to)
    with _connect(wip_dir) as conn:
        _require(conn, issue_id)
        event_id = _add_event(conn, issue_id, "comment", principal, body)
        _store_attachments(conn, wip_dir, issue_id, event_id, attachments or [])
        if pass_ball_to:
            _pass_ball(conn, issue_id, principal, pass_ball_to)
    return get_issue(wip_dir, issue_id, principal)


def update_issue(
    wip_dir: Path,
    issue_id: int,
    principal: Principal,
    status: IssueStatus | None = None,
    ball: str | None = None,
    note: str = "",
) -> IssueDetail:
    """Change status and/or pass the ball, each recorded as an event."""
    if ball:
        party_label(ball)
    with _connect(wip_dir) as conn:
        row = _require(conn, issue_id)
        if status and status != row["status"] and _has_open_proposal(conn, issue_id):
            raise IssueValidationError(
                "The issue has a proposal awaiting decision: decide on the proposal instead."
            )
        if status and status != row["status"]:
            conn.execute("UPDATE issues SET status = ? WHERE id = ?", (status, issue_id))
            _add_event(
                conn, issue_id, "status", principal, note, {"from": row["status"], "to": status}
            )
        if ball and ball != row["ball_party"]:
            _pass_ball(conn, issue_id, principal, ball, note if not status else "")
    return get_issue(wip_dir, issue_id, principal)


def describe_changes(mark: str, changes: list[ProposalChange]) -> str:
    """One-line "было → станет" summary, e.g. "О8: ширина 1333 → 1360 мм; низ 988 → 860 мм"."""
    parts = [f"{c.label} {c.before:.0f} → {c.after:.0f} мм" for c in changes]
    return f"{mark}: " + "; ".join(parts)


def add_proposal(
    wip_dir: Path,
    issue_id: int,
    principal: Principal,
    *,
    element_mark: str,
    record_id: str,
    changes: list[ProposalChange],
    impacts: list[str],
    red_zone_note: str,
    note: str = "",
) -> IssueDetail:
    """Attach a "было → станет" proposal: the issue becomes `proposed`, the ГИП decides."""
    if not changes:
        raise IssueValidationError("A proposal must change at least one value.")
    with _connect(wip_dir) as conn:
        _require(conn, issue_id)
        if _has_open_proposal(conn, issue_id):
            raise IssueValidationError("This issue already has a proposal awaiting decision.")
        cur = conn.execute(
            """INSERT INTO issue_proposals (issue_id, kind, element_mark, record_id, changes,
                   impacts, red_zone_note, note, author_name, author_role, status, created_at)
               VALUES (?, 'update_opening', ?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?)""",
            (
                issue_id,
                element_mark,
                record_id,
                json.dumps([c.model_dump() for c in changes], ensure_ascii=False),
                json.dumps(impacts, ensure_ascii=False),
                red_zone_note,
                note.strip(),
                principal.name,
                principal.role,
                _now(),
            ),
        )
        proposal_id = int(cur.lastrowid or 0)
        conn.execute(
            "UPDATE issues SET proposal_id = ?, status = 'proposed' WHERE id = ?",
            (str(proposal_id), issue_id),
        )
        _add_event(
            conn,
            issue_id,
            "proposal",
            principal,
            describe_changes(element_mark, changes) + (f"\n{note.strip()}" if note.strip() else ""),
            {"proposal_id": proposal_id},
        )
        if _require(conn, issue_id)["ball_party"] != "role:gip":
            _pass_ball(conn, issue_id, principal, "role:gip")
    return get_issue(wip_dir, issue_id, principal)


def _has_open_proposal(conn: sqlite3.Connection, issue_id: int) -> bool:
    placeholders = ",".join("?" * len(OPEN_PROPOSAL_STATES))
    row = conn.execute(
        f"SELECT 1 FROM issue_proposals WHERE issue_id = ? AND status IN ({placeholders})",
        (issue_id, *OPEN_PROPOSAL_STATES),
    ).fetchone()
    return row is not None


def _require_proposal(conn: sqlite3.Connection, issue_id: int, proposal_id: int) -> sqlite3.Row:
    row = conn.execute(
        "SELECT * FROM issue_proposals WHERE id = ? AND issue_id = ?", (proposal_id, issue_id)
    ).fetchone()
    if row is None:
        raise IssueNotFoundError(f"Proposal not found: {proposal_id}")
    return row


def get_proposal(wip_dir: Path, issue_id: int, proposal_id: int) -> IssueProposal:
    with _connect(wip_dir) as conn:
        return _proposal(_require_proposal(conn, issue_id, proposal_id))


def decide_proposal(
    wip_dir: Path,
    issue_id: int,
    proposal_id: int,
    principal: Principal,
    decision: str,
    note: str = "",
) -> IssueDetail:
    """ГИП decision on a pending proposal.

    accept -> `applying` (the caller starts the transactional rebuild);
    return -> back to the proposal's author for rework;
    reject -> the proposal is declined and the issue goes back to its author.
    """
    if decision not in ("accept", "return", "reject"):
        raise IssueValidationError(f"Unknown decision '{decision}'.")
    with _connect(wip_dir) as conn:
        issue = _require(conn, issue_id)
        prop = _require_proposal(conn, issue_id, proposal_id)
        if prop["status"] != "pending":
            raise IssueValidationError(f"Proposal is already {prop['status']}.")
        new_status = {"accept": "applying", "return": "returned", "reject": "rejected"}[decision]
        conn.execute(
            """UPDATE issue_proposals SET status = ?, decided_at = ?, decided_by = ?
               WHERE id = ?""",
            (new_status, _now(), principal.name, proposal_id),
        )
        _add_event(
            conn,
            issue_id,
            "decision",
            principal,
            note,
            {"proposal_id": proposal_id, "decision": decision},
        )
        if decision != "accept":
            conn.execute(
                "UPDATE issues SET status = 'open', proposal_id = NULL WHERE id = ?", (issue_id,)
            )
            back_to = (
                f"role:{prop['author_role']}"
                if decision == "return"
                else f"role:{issue['author_role']}"
            )
            if back_to != issue["ball_party"]:
                _pass_ball(conn, issue_id, principal, back_to)
    return get_issue(wip_dir, issue_id, principal)


def set_proposal_job(wip_dir: Path, issue_id: int, proposal_id: int, job_id: str) -> None:
    with _connect(wip_dir) as conn:
        _require_proposal(conn, issue_id, proposal_id)
        conn.execute("UPDATE issue_proposals SET job_id = ? WHERE id = ?", (job_id, proposal_id))


def finish_proposal(
    wip_dir: Path,
    issue_id: int,
    proposal_id: int,
    *,
    ok: bool,
    versions: list[str] | None = None,
    error: str = "",
) -> None:
    """Record the rebuild outcome of an accepted proposal (called from the rebuild job)."""
    with _connect(wip_dir) as conn:
        _require_proposal(conn, issue_id, proposal_id)
        if ok:
            conn.execute(
                "UPDATE issue_proposals SET status = 'applied', error = '' WHERE id = ?",
                (proposal_id,),
            )
            conn.execute(
                """UPDATE issues SET status = 'resolved', resolved_versions = ?
                   WHERE id = ?""",
                (json.dumps(versions or [], ensure_ascii=False), issue_id),
            )
            _add_event(
                conn,
                issue_id,
                "status",
                SYSTEM_PRINCIPAL,
                "Документы перевыпущены: " + ", ".join(versions or []),
                {"from": "proposed", "to": "resolved", "proposal_id": proposal_id},
            )
        else:
            conn.execute(
                "UPDATE issue_proposals SET status = 'failed', error = ? WHERE id = ?",
                (error[:2000], proposal_id),
            )
            conn.execute(
                "UPDATE issues SET status = 'open', proposal_id = NULL WHERE id = ?", (issue_id,)
            )
            _add_event(
                conn,
                issue_id,
                "status",
                SYSTEM_PRINCIPAL,
                "Пересборка не удалась, модель и документы возвращены к прежнему состоянию.",
                {"from": "proposed", "to": "open", "proposal_id": proposal_id},
            )


def fail_interrupted_proposals(wip_dir: Path) -> int:
    """Mark proposals left `applying` by a service restart as failed (the job queue is
    in-memory, so their rebuild will never report back)."""
    with _connect(wip_dir) as conn:
        rows = conn.execute(
            "SELECT id, issue_id FROM issue_proposals WHERE status = 'applying'"
        ).fetchall()
    for row in rows:
        finish_proposal(
            wip_dir,
            row["issue_id"],
            row["id"],
            ok=False,
            error="Пересборка прервана перезапуском сервиса.",
        )
    return len(rows)


def _pass_ball(
    conn: sqlite3.Connection, issue_id: int, principal: Principal, to: str, note: str = ""
) -> None:
    conn.execute("UPDATE issues SET ball_party = ? WHERE id = ?", (to, issue_id))
    _add_event(conn, issue_id, "ball", principal, note, {"to": to, "label": party_label(to)})


def _require(conn: sqlite3.Connection, issue_id: int) -> sqlite3.Row:
    row = conn.execute("SELECT * FROM issues WHERE id = ?", (issue_id,)).fetchone()
    if row is None:
        raise IssueNotFoundError(f"Issue not found: {issue_id}")
    return row


# --- Reads -----------------------------------------------------------------------------


def list_issues(
    wip_dir: Path,
    principal: Principal | None = None,
    status: str | None = None,
    room_num: int | None = None,
    element_mark: str | None = None,
    mine: bool = False,
) -> list[IssueSummary]:
    """Issues newest-updated first, filtered by status/room/element/ball."""
    clauses: list[str] = []
    params: list[Any] = []
    if status == "active":
        clauses.append("i.status IN ('open', 'proposed')")
    elif status:
        clauses.append("i.status = ?")
        params.append(status)
    if room_num is not None:
        clauses.append("i.room_num = ?")
        params.append(room_num)
    if element_mark:
        clauses.append("i.element_mark = ?")
        params.append(element_mark)
    if mine and principal:
        clauses.append("i.ball_party = ?")
        params.append(principal_party(principal))
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    with _connect(wip_dir) as conn:
        rows = conn.execute(
            f"{_SUMMARY_SQL}{where} ORDER BY i.updated_at DESC, i.id DESC", params
        ).fetchall()
    return [_summary(row, principal) for row in rows]


def get_issue(wip_dir: Path, issue_id: int, principal: Principal | None = None) -> IssueDetail:
    with _connect(wip_dir) as conn:
        row = conn.execute(f"{_SUMMARY_SQL} WHERE i.id = ?", (issue_id,)).fetchone()
        if row is None:
            raise IssueNotFoundError(f"Issue not found: {issue_id}")
        event_rows = conn.execute(
            "SELECT * FROM issue_events WHERE issue_id = ? ORDER BY id", (issue_id,)
        ).fetchall()
        att_rows = conn.execute(
            "SELECT * FROM issue_attachments WHERE issue_id = ? ORDER BY id", (issue_id,)
        ).fetchall()
        proposal_rows = conn.execute(
            "SELECT * FROM issue_proposals WHERE issue_id = ? ORDER BY id DESC", (issue_id,)
        ).fetchall()
    by_event: dict[int | None, list[IssueAttachment]] = {}
    for att in att_rows:
        by_event.setdefault(att["event_id"], []).append(
            IssueAttachment(
                id=att["id"],
                url=_attachment_url(att["stored_name"]),
                original_name=att["original_name"],
                content_type=att["content_type"],
            )
        )
    events = [
        IssueEvent(
            id=ev["id"],
            kind=ev["kind"],
            author_name=ev["author_name"],
            author_role=ev["author_role"],
            body=ev["body"],
            data=json.loads(ev["data"]),
            attachments=by_event.get(ev["id"], []),
            created_at=ev["created_at"],
        )
        for ev in event_rows
    ]
    participants: list[str] = [f"role:{row['author_role']}"]
    for ev in events:
        participants.append(f"role:{ev.author_role}")
        if ev.kind == "ball":
            participants.append(str(ev.data.get("to")))
    if row["ball_party"]:
        participants.append(row["ball_party"])
    summary = _summary(row, principal)
    return IssueDetail(
        **summary.model_dump(),
        description=row["description"],
        participants=[make_party(key) for key in dict.fromkeys(participants) if key],
        events=events,
        proposals=[_proposal(p) for p in proposal_rows],
    )


def attachment_path(wip_dir: Path, stored_name: str) -> Path:
    """Resolve a stored attachment safely inside the attachments directory."""
    safe = sanitize_filename(stored_name)
    base = attachments_dir(wip_dir).resolve()
    candidate = (base / safe).resolve()
    if candidate.parent != base or not candidate.is_file():
        raise IssueNotFoundError(f"Attachment not found: {stored_name}")
    return candidate
