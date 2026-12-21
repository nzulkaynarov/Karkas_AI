"""Legacy RFC API kept as a thin adapter over the location-bound issue store.

The old RFC page, the field-voice webhook and the AI assistant still speak `RfcItem`;
every RFC is now an issue (see `issue_store`), so both views show the same records.
"""

from __future__ import annotations

import mimetypes
import re
from pathlib import Path

from karkas_ai.models import DomainCode, IssueStatus, IssueSummary, RfcItem
from karkas_ai.services import issue_store
from karkas_ai.services.auth import Principal

PHOTO_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".heic"}

# An issue with a proposal waits for the decision: it is "proposed", never "approved"
# (finding П7). Old clients may still send "approved"; it means the same waiting state.
_TO_RFC_STATUS: dict[str, str] = {
    "open": "open",
    "proposed": "proposed",
    "fixed": "open",  # marked fixed, still waits for the author's check
    "resolved": "resolved",
    "rejected": "rejected",
}
_FROM_RFC_STATUS: dict[str, IssueStatus] = {
    "open": "open",
    "proposed": "proposed",
    "approved": "proposed",
    "resolved": "resolved",
    "rejected": "rejected",
}


def rfc_id_for(issue_id: int) -> str:
    return f"RFC-{issue_id:03d}"


def _issue_id_from(rfc_id: str) -> int:
    match = re.fullmatch(r"RFC-(\d+)", rfc_id.strip())
    if not match:
        raise FileNotFoundError(f"RFC not found: {rfc_id}")
    return int(match.group(1))


def _to_rfc(issue: IssueSummary, photo_url: str | None = None) -> RfcItem:
    return RfcItem(
        id=rfc_id_for(issue.id),
        title=issue.title,
        description=getattr(issue, "description", ""),
        origin_domain=issue.origin_domain,
        affected_domains=issue.affected_domains or [issue.origin_domain],
        red_zone=issue.red_zone,
        status=_TO_RFC_STATUS[issue.status],  # type: ignore[arg-type]
        author=issue.author_name,
        photo_url=photo_url,
        created_at=issue.created_at,
        updated_at=issue.updated_at,
    )


def list_rfcs(wip_dir: Path) -> list[RfcItem]:
    """All issues as RFC records, newest first."""
    items: list[RfcItem] = []
    for summary in issue_store.list_issues(wip_dir):
        detail = issue_store.get_issue(wip_dir, summary.id)
        photo = next(
            (
                a.url
                for ev in detail.events
                for a in ev.attachments
                if a.content_type.startswith("image/")
            ),
            None,
        )
        items.append(_to_rfc(detail, photo))
    return sorted(items, key=lambda item: item.created_at, reverse=True)


def create_rfc(
    wip_dir: Path,
    title: str,
    description: str,
    origin_domain: DomainCode,
    affected_domains: list[DomainCode],
    red_zone: bool,
    author: str,
    photo_filename: str | None = None,
    photo_bytes: bytes | None = None,
    principal: Principal | None = None,
) -> RfcItem:
    """Create an issue from the legacy RFC form; its ball goes to the ГИП."""
    attachments: list[tuple[str, str, bytes]] = []
    if photo_filename and photo_bytes:
        ext = Path(photo_filename).suffix.lower()
        if ext not in PHOTO_EXTENSIONS:
            raise ValueError(f"Unsupported photo extension '{ext}'.")
        content_type = mimetypes.guess_type(photo_filename)[0] or "image/jpeg"
        attachments.append((photo_filename, content_type, photo_bytes))
    who = principal or Principal(name=author.strip() or "—", role="foreman")
    try:
        detail = issue_store.create_issue(
            wip_dir,
            who,
            title=title,
            description=description,
            origin_domain=origin_domain,
            affected_domains=list(affected_domains),
            red_zone=red_zone,
            attachments=attachments,
        )
    except issue_store.IssueValidationError as exc:
        raise ValueError(str(exc)) from exc
    photo = next((a.url for ev in detail.events for a in ev.attachments), None)
    return _to_rfc(detail, photo)


def update_rfc_status(
    wip_dir: Path, rfc_id: str, new_status: str, principal: Principal | None = None
) -> RfcItem:
    """Map a legacy RFC status change onto the issue."""
    issue_id = _issue_id_from(rfc_id)
    who = principal or Principal(name="—", role="gip")
    try:
        detail = issue_store.update_issue(
            wip_dir, issue_id, who, status=_FROM_RFC_STATUS[new_status]
        )
    except issue_store.IssueNotFoundError as exc:
        raise FileNotFoundError(str(exc)) from exc
    photo = next((a.url for ev in detail.events for a in ev.attachments), None)
    return _to_rfc(detail, photo)
