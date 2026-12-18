"""Service for cross-discipline change requests (RFC) under 02_WORK_IN_PROGRESS/."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from karkas_ai.models import DomainCode, RfcItem
from karkas_ai.services.intake_service import sanitize_filename

PHOTO_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".heic"}


def _register_path(wip_dir: Path) -> Path:
    return wip_dir / "rfc_register.json"


def _attachments_dir(wip_dir: Path) -> Path:
    return wip_dir / "rfc_attachments"


def list_rfcs(wip_dir: Path) -> list[RfcItem]:
    """Load all RFC records ordered newest first."""
    path = _register_path(wip_dir)
    if not path.is_file():
        return []
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except ValueError:
        return []
    items = [RfcItem.model_validate(item) for item in raw]
    return list(reversed(items))


def _save_rfcs(wip_dir: Path, items_oldest_first: list[RfcItem]) -> None:
    path = _register_path(wip_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    serialized = json.dumps(
        [item.model_dump() for item in items_oldest_first],
        ensure_ascii=False,
        indent=2,
    )
    path.write_text(serialized, encoding="utf-8")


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
) -> RfcItem:
    """Create a new cross-discipline RFC item with optional site photo."""
    now = datetime.now(UTC).isoformat()
    existing = list(reversed(list_rfcs(wip_dir)))
    rfc_id = f"RFC-{len(existing) + 1:03d}"

    photo_url: str | None = None
    if photo_filename and photo_bytes:
        safe_name = sanitize_filename(photo_filename)
        ext = Path(safe_name).suffix.lower()
        if ext not in PHOTO_EXTENSIONS:
            raise ValueError(f"Unsupported photo extension '{ext}'.")
        stored_name = f"{rfc_id}_{uuid4().hex[:8]}{ext}"
        att_dir = _attachments_dir(wip_dir)
        att_dir.mkdir(parents=True, exist_ok=True)
        (att_dir / stored_name).write_bytes(photo_bytes)
        photo_url = f"/api/rfcs/attachments/{stored_name}"

    item = RfcItem(
        id=rfc_id,
        title=title.strip(),
        description=description.strip(),
        origin_domain=origin_domain,
        affected_domains=affected_domains,
        red_zone=red_zone,
        status="open",
        author=author.strip(),
        photo_url=photo_url,
        created_at=now,
        updated_at=now,
    )
    existing.append(item)
    _save_rfcs(wip_dir, existing)
    return item


def update_rfc_status(wip_dir: Path, rfc_id: str, new_status: str) -> RfcItem:
    """Update status of an existing RFC."""
    items = list(reversed(list_rfcs(wip_dir)))
    for item in items:
        if item.id == rfc_id:
            item.status = new_status  # type: ignore[assignment]
            item.updated_at = datetime.now(UTC).isoformat()
            _save_rfcs(wip_dir, items)
            return item
    raise FileNotFoundError(f"RFC not found: {rfc_id}")
