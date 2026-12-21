"""Location-bound issues (BCF-like topics) in the record store (PostgreSQL, `karkas_ai.db`).

An issue is pinned to a place (room, element mark, plan point in model mm, sheet point),
carries a thread of events (comments, ball passes, status changes, linked proposals)
and always names one party whose move it is ("ball in court").

Parties are portal roles (`role:gip`, `role:foreman`, `role:guest`) or project
disciplines (`domain:D02_Electrical_Automation`, ...), so no people are hardcoded.

Records live in the database, attachments under 02_WORK_IN_PROGRESS/issues/attachments/;
both are outside Git and outside rebuild snapshots: a failed model rebuild must never roll
back field conversations.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any, Literal, get_args
from uuid import uuid4

from sqlalchemy import Connection, RowMapping, Select, func, insert, or_, select, update

from karkas_ai.db import transaction
from karkas_ai.db.schema import issue_attachments, issue_events, issue_proposals, issues
from karkas_ai.glossary import DOMAIN_NAMES
from karkas_ai.models import (
    ACTIVE_ISSUE_STATUSES,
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
ATTACHMENTS_DIRNAME = "attachments"
ATTACHMENT_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".heic", ".pdf", ".m4a", ".mp3", ".ogg"}
MAX_ATTACHMENT_BYTES = 25 * 1024 * 1024

DOMAIN_LABELS: dict[str, str] = DOMAIN_NAMES
PARTY_ROLE_LABELS: dict[str, str] = {"gip": "ГИП", "foreman": "Прораб", "guest": "Заказчик"}

# Proposals in these states block a new one on the same issue.
OPEN_PROPOSAL_STATES = ("pending", "applying")
SYSTEM_PRINCIPAL = Principal(name="Karkas Desk", role="gip")

_VALID_DOMAINS: frozenset[str] = frozenset(get_args(DomainCode))


class IssueNotFoundError(LookupError):
    """Raised when an issue id does not exist."""


class IssueValidationError(ValueError):
    """Raised for an invalid party, attachment or transition."""


class IssueForbiddenError(PermissionError):
    """The person may not make this change (Э2: only the author or the lead closes)."""


def _now() -> datetime:
    return datetime.now(UTC)


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value is not None else None


def issues_dir(wip_dir: Path) -> Path:
    return wip_dir / ISSUES_DIRNAME


def attachments_dir(wip_dir: Path) -> Path:
    return issues_dir(wip_dir) / ATTACHMENTS_DIRNAME


def issue_number(issue_id: int) -> str:
    return f"№{issue_id}"


# --- Parties ---------------------------------------------------------------------------


def party_label(key: str) -> str:
    from karkas_ai.services import team

    kind, _, value = key.partition(":")
    if kind == "role" and value in PARTY_ROLE_LABELS:
        return PARTY_ROLE_LABELS[value]
    if kind == "domain" and value in DOMAIN_LABELS:
        return DOMAIN_LABELS[value]
    if kind == "domain" and (name := team.section_names().get(value)):
        return name
    if kind == "member" and value.isdigit() and (name := team.member_label(int(value))):
        return name
    raise IssueValidationError(f"Unknown party '{key}'.")


def make_party(key: str) -> IssueParty:
    return IssueParty(key=key, label=party_label(key))


def list_parties() -> list[IssueParty]:
    """All parties a move can go to: portal roles, the object's sections, team members."""
    from karkas_ai.services import team

    sections = {**DOMAIN_LABELS, **team.section_names()}
    return (
        [IssueParty(key=f"role:{role}", label=label) for role, label in PARTY_ROLE_LABELS.items()]
        + [IssueParty(key=f"domain:{code}", label=name) for code, name in sections.items()]
        + [IssueParty(key=key, label=name) for key, name in team.member_parties()]
    )


def principal_party(principal: Principal) -> str:
    if principal.party:
        return principal.party
    if principal.member_id is not None:
        return f"member:{principal.member_id}"
    return f"role:{principal.role}"


def principal_parties(principal: Principal) -> list[str]:
    """Every party whose move is this principal's: their own and their sections."""
    own = principal_party(principal)
    extra = [*principal.acts_for, *principal.enters_for]
    return [own, *dict.fromkeys(p for p in extra if p != own)]


def _is_mine(ball_party: str | None, principal: Principal | None) -> bool:
    return bool(principal and ball_party and ball_party in principal_parties(principal))


# --- Connection ------------------------------------------------------------------------


@contextmanager
def _connect(wip_dir: Path) -> Iterator[Connection]:
    """One transaction in the record store; `wip_dir` only locates attachment files."""
    del wip_dir
    with transaction() as conn:
        yield conn


# --- Row mapping -----------------------------------------------------------------------


def _location(row: RowMapping) -> IssueLocation:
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
        scene=(IssueScenePoint.model_validate(row["scene_point"]) if row["scene_point"] else None),
    )


def _is_author(row: RowMapping, principal: Principal | None) -> bool:
    if principal is None:
        return False
    if row["author_party"]:
        return str(row["author_party"]) in principal_parties(principal)
    return bool(row["author_name"] == principal.name)


def can_close(row: RowMapping, principal: Principal | None) -> bool:
    """Э2: an issue is closed by its author or by the one who leads the object."""
    return principal is not None and (principal.role == "gip" or _is_author(row, principal))


def _summary(row: RowMapping, principal: Principal | None) -> IssueSummary:
    ball = row["ball_party"]
    due = row["due_date"]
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
        affected_domains=list(row["affected_domains"]),
        red_zone=bool(row["red_zone"]),
        blocks_work=bool(row["blocks_work"]),
        due_date=due.isoformat() if due else None,
        overdue=bool(due and row["status"] in ACTIVE_ISSUE_STATUSES and due < date.today()),
        affects_price=bool(row["affects_price"]),
        affects_time=bool(row["affects_time"]),
        can_close=can_close(row, principal),
        proposal_id=row["proposal_id"],
        resolved_versions=list(row["resolved_versions"]),
        comment_count=row["comment_count"],
        attachment_count=row["attachment_count"],
        has_proposal=bool(row["has_proposal"]),
        took_part=bool(row["took_part"]),
        created_at=_iso(row["created_at"]) or "",
        updated_at=_iso(row["updated_at"]) or "",
    )


def _summary_select(principal: Principal | None = None) -> Select[Any]:
    comments = (
        select(func.count())
        .where(issue_events.c.issue_id == issues.c.id, issue_events.c.kind == "comment")
        .scalar_subquery()
    )
    files = (
        select(func.count()).where(issue_attachments.c.issue_id == issues.c.id).scalar_subquery()
    )
    proposed = (
        select(issue_proposals.c.id).where(issue_proposals.c.issue_id == issues.c.id).exists()
    )
    # "I wait for others": I opened it or wrote in it (people are recorded by role).
    role = principal.role if principal else ""
    took_part = or_(
        issues.c.author_role == role,
        select(issue_events.c.id)
        .where(
            issue_events.c.issue_id == issues.c.id,
            issue_events.c.author_role == role,
            issue_events.c.kind.in_(("comment", "proposal")),
        )
        .exists(),
    )
    return select(
        issues,
        comments.label("comment_count"),
        files.label("attachment_count"),
        proposed.label("has_proposal"),
        took_part.label("took_part"),
    )


def _proposal(row: RowMapping) -> IssueProposal:
    return IssueProposal(
        id=row["id"],
        kind=row["kind"],
        element_mark=row["element_mark"],
        record_id=row["record_id"],
        changes=[ProposalChange.model_validate(c) for c in row["changes"]],
        impacts=list(row["impacts"]),
        red_zone_note=row["red_zone_note"],
        note=row["note"],
        author_name=row["author_name"],
        author_role=row["author_role"],
        status=row["status"],
        job_id=row["job_id"],
        error=row["error"],
        created_at=_iso(row["created_at"]) or "",
        decided_at=_iso(row["decided_at"]),
        decided_by=row["decided_by"],
        ai_summary=row["ai_summary"],
        ai_summary_at=_iso(row["ai_summary_at"]),
        ai_summary_wait=row["ai_summary_wait"],
    )


def _attachment_url(stored_name: str) -> str:
    return f"/api/issues/attachments/{stored_name}"


# --- Writes ----------------------------------------------------------------------------


def _store_attachments(
    conn: Connection,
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
            insert(issue_attachments).values(
                issue_id=issue_id,
                event_id=event_id,
                stored_name=stored,
                original_name=safe,
                content_type=content_type or "application/octet-stream",
                created_at=_now(),
            )
        )


def _add_event(
    conn: Connection,
    issue_id: int,
    kind: str,
    principal: Principal,
    body: str = "",
    data: dict[str, Any] | None = None,
) -> int:
    event_id = conn.execute(
        insert(issue_events)
        .values(
            issue_id=issue_id,
            kind=kind,
            author_name=principal.name,
            author_role=principal.role,
            body=body.strip(),
            data=data or {},
            created_at=_now(),
        )
        .returning(issue_events.c.id)
    ).scalar_one()
    conn.execute(update(issues).where(issues.c.id == issue_id).values(updated_at=_now()))
    return int(event_id)


def _set_issue(conn: Connection, issue_id: int, **values: Any) -> None:
    conn.execute(update(issues).where(issues.c.id == issue_id).values(**values))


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
    blocks_work: bool = False,
    due_date: date | None = None,
    affects_price: bool = False,
    affects_time: bool = False,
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
                select(issues.c.id).where(issues.c.client_id == client_id)
            ).scalar_one_or_none()
        if existing is not None:
            return get_issue(wip_dir, int(existing), principal)
    if not title:
        raise IssueValidationError("Issue title must not be empty.")
    ball_key = ball or "role:gip"
    party_label(ball_key)
    origin = _validate_domains([origin_domain])[0]
    affected = _validate_domains(affected_domains or [origin])
    loc = location or IssueLocation()
    now = _now()
    with _connect(wip_dir) as conn:
        issue_id = int(
            conn.execute(
                insert(issues)
                .values(
                    title=title,
                    description=description.strip(),
                    status="open",
                    ball_party=ball_key,
                    author_name=principal.name,
                    author_role=principal.role,
                    origin_domain=origin,
                    affected_domains=affected,
                    red_zone=red_zone,
                    blocks_work=blocks_work,
                    due_date=due_date,
                    affects_price=affects_price,
                    affects_time=affects_time,
                    author_party=principal_party(principal),
                    room_num=loc.room_num,
                    element_mark=(loc.element_mark or "").strip() or None,
                    plan_x_mm=loc.plan_x_mm,
                    plan_y_mm=loc.plan_y_mm,
                    sheet_pkg=loc.sheet_pkg,
                    sheet_file=loc.sheet_file,
                    sheet_page=loc.sheet_page,
                    sheet_x=loc.sheet_x,
                    sheet_y=loc.sheet_y,
                    scene_point=loc.scene.model_dump(mode="json") if loc.scene else None,
                    client_id=client_id,
                    created_at=now,
                    updated_at=now,
                )
                .returning(issues.c.id)
            ).scalar_one()
        )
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
    due_date: date | None | Literal[False] = False,
    affects_price: bool | None = None,
    affects_time: bool | None = None,
) -> IssueDetail:
    """Change status and/or pass the ball, each recorded as an event.

    Э2: the issue is closed (resolved, rejected) or reopened only by its author or the one
    who leads the object; whoever holds the move marks it fixed, and the move goes back to
    the author to check. Э3: the author or the lead sets the due date and the flags
    (`due_date=False` leaves the date as it is)."""
    if ball:
        party_label(ball)
    with _connect(wip_dir) as conn:
        row = _require(conn, issue_id)
        if status and status != row["status"] and _has_open_proposal(conn, issue_id):
            raise IssueValidationError(
                "The issue has a proposal awaiting decision: decide on the proposal instead."
            )
        facts: dict[str, Any] = {}
        if due_date is not False:
            facts["due_date"] = due_date
        if affects_price is not None:
            facts["affects_price"] = affects_price
        if affects_time is not None:
            facts["affects_time"] = affects_time
        if facts:
            if not can_close(row, principal):
                raise IssueForbiddenError("Срок и признаки меняет автор или ведущий объекта.")
            _set_issue(conn, issue_id, **facts)
        if status and status != row["status"]:
            if status == "fixed":
                if row["status"] != "open" or not (
                    _is_mine(row["ball_party"], principal) or principal.role == "gip"
                ):
                    raise IssueForbiddenError("«Устранено» отмечает тот, чей сейчас ход.")
                ball = ball or row["author_party"] or "role:gip"
            elif not can_close(row, principal):
                raise IssueForbiddenError("Закрывает замечание его автор или ведущий объекта.")
            _set_issue(conn, issue_id, status=status)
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
        proposal_id = int(
            conn.execute(
                insert(issue_proposals)
                .values(
                    issue_id=issue_id,
                    kind="update_opening",
                    element_mark=element_mark,
                    record_id=record_id,
                    changes=[c.model_dump(mode="json") for c in changes],
                    impacts=impacts,
                    red_zone_note=red_zone_note,
                    note=note.strip(),
                    author_name=principal.name,
                    author_role=principal.role,
                    status="pending",
                    created_at=_now(),
                )
                .returning(issue_proposals.c.id)
            ).scalar_one()
        )
        _set_issue(conn, issue_id, proposal_id=str(proposal_id), status="proposed")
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


def _has_open_proposal(conn: Connection, issue_id: int) -> bool:
    found = conn.execute(
        select(issue_proposals.c.id).where(
            issue_proposals.c.issue_id == issue_id,
            issue_proposals.c.status.in_(OPEN_PROPOSAL_STATES),
        )
    ).first()
    return found is not None


def _require_proposal(conn: Connection, issue_id: int, proposal_id: int) -> RowMapping:
    row = (
        conn.execute(
            select(issue_proposals).where(
                issue_proposals.c.id == proposal_id, issue_proposals.c.issue_id == issue_id
            )
        )
        .mappings()
        .first()
    )
    if row is None:
        raise IssueNotFoundError(f"Proposal not found: {proposal_id}")
    return row


def get_proposal(wip_dir: Path, issue_id: int, proposal_id: int) -> IssueProposal:
    with _connect(wip_dir) as conn:
        return _proposal(_require_proposal(conn, issue_id, proposal_id))


def _set_proposal(conn: Connection, proposal_id: int, **values: Any) -> None:
    conn.execute(
        update(issue_proposals).where(issue_proposals.c.id == proposal_id).values(**values)
    )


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
        _set_proposal(
            conn, proposal_id, status=new_status, decided_at=_now(), decided_by=principal.name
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
            _set_issue(conn, issue_id, status="open", proposal_id=None)
            back_to = (
                f"role:{prop['author_role']}"
                if decision == "return"
                else f"role:{issue['author_role']}"
            )
            if back_to != issue["ball_party"]:
                _pass_ball(conn, issue_id, principal, back_to)
    return get_issue(wip_dir, issue_id, principal)


def set_proposal_summary(
    wip_dir: Path,
    issue_id: int,
    proposal_id: int,
    *,
    text: str = "",
    wait: str = "",
    trace_id: str | None = None,
) -> None:
    """Store the ИИ-ГИП's summary of a proposal, or why it is not ready."""
    with _connect(wip_dir) as conn:
        _require_proposal(conn, issue_id, proposal_id)
        values: dict[str, Any] = {"ai_summary_wait": wait}
        if text:
            values.update(ai_summary=text, ai_summary_trace=trace_id, ai_summary_at=_now())
        _set_proposal(conn, proposal_id, **values)


def set_proposal_job(wip_dir: Path, issue_id: int, proposal_id: int, job_id: str) -> None:
    with _connect(wip_dir) as conn:
        _require_proposal(conn, issue_id, proposal_id)
        _set_proposal(conn, proposal_id, job_id=job_id)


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
            _set_proposal(conn, proposal_id, status="applied", error="")
            _set_issue(conn, issue_id, status="resolved", resolved_versions=versions or [])
            _add_event(
                conn,
                issue_id,
                "status",
                SYSTEM_PRINCIPAL,
                "Документы перевыпущены: " + ", ".join(versions or []),
                {"from": "proposed", "to": "resolved", "proposal_id": proposal_id},
            )
        else:
            _set_proposal(conn, proposal_id, status="failed", error=error[:2000])
            _set_issue(conn, issue_id, status="open", proposal_id=None)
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
            select(issue_proposals.c.id, issue_proposals.c.issue_id).where(
                issue_proposals.c.status == "applying"
            )
        ).all()
    for proposal_id, issue_id in rows:
        finish_proposal(
            wip_dir,
            int(issue_id),
            int(proposal_id),
            ok=False,
            error="Пересборка прервана перезапуском сервиса.",
        )
    return len(rows)


def _pass_ball(
    conn: Connection, issue_id: int, principal: Principal, to: str, note: str = ""
) -> None:
    _set_issue(conn, issue_id, ball_party=to)
    _add_event(conn, issue_id, "ball", principal, note, {"to": to, "label": party_label(to)})


def _require(conn: Connection, issue_id: int) -> RowMapping:
    row = conn.execute(select(issues).where(issues.c.id == issue_id)).mappings().first()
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
    query = _summary_select(principal)
    if status == "active":
        query = query.where(issues.c.status.in_(ACTIVE_ISSUE_STATUSES))
    elif status:
        query = query.where(issues.c.status == status)
    if room_num is not None:
        query = query.where(issues.c.room_num == room_num)
    if element_mark:
        query = query.where(issues.c.element_mark == element_mark)
    if mine and principal:
        query = query.where(issues.c.ball_party.in_(principal_parties(principal)))
    query = query.order_by(issues.c.updated_at.desc(), issues.c.id.desc())
    with _connect(wip_dir) as conn:
        rows = conn.execute(query).mappings().all()
    return [_summary(row, principal) for row in rows]


def get_issue(wip_dir: Path, issue_id: int, principal: Principal | None = None) -> IssueDetail:
    with _connect(wip_dir) as conn:
        row = (
            conn.execute(_summary_select(principal).where(issues.c.id == issue_id))
            .mappings()
            .first()
        )
        if row is None:
            raise IssueNotFoundError(f"Issue not found: {issue_id}")
        event_rows = (
            conn.execute(
                select(issue_events)
                .where(issue_events.c.issue_id == issue_id)
                .order_by(issue_events.c.id)
            )
            .mappings()
            .all()
        )
        att_rows = (
            conn.execute(
                select(issue_attachments)
                .where(issue_attachments.c.issue_id == issue_id)
                .order_by(issue_attachments.c.id)
            )
            .mappings()
            .all()
        )
        proposal_rows = (
            conn.execute(
                select(issue_proposals)
                .where(issue_proposals.c.issue_id == issue_id)
                .order_by(issue_proposals.c.id.desc())
            )
            .mappings()
            .all()
        )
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
            data=dict(ev["data"]),
            attachments=by_event.get(ev["id"], []),
            created_at=_iso(ev["created_at"]) or "",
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
