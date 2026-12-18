"""Service for managing 00_MASTER_CONTEXT intake files and uploads."""

from __future__ import annotations

import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from karkas_ai.models import IntakeFileItem

IntakeCategory = Literal["inputs_measurements", "site_photos", "equipment_datasheets"]

CAD_IMPORT_EXTENSIONS = {
    ".ifc",
    ".dxf",
    ".dae",
    ".obj",
    ".glb",
    ".gltf",
    ".fbx",
    ".step",
    ".stp",
    ".stl",
}

ALLOWED_BY_CATEGORY: dict[IntakeCategory, set[str]] = {
    "inputs_measurements": CAD_IMPORT_EXTENSIONS
    | {".skp", ".pdf", ".png", ".jpg", ".jpeg", ".csv", ".xlsx"},
    "site_photos": {".jpg", ".jpeg", ".png", ".webp", ".heic"},
    "equipment_datasheets": {".pdf", ".xlsx", ".csv", ".png", ".jpg", ".jpeg", ".md", ".txt"},
}


def sanitize_filename(raw_name: str) -> str:
    """Sanitize uploaded filename while preserving readable Cyrillic/Latin letters and extension."""
    base = Path(raw_name).name.strip()
    if not base or base in {".", ".."}:
        raise ValueError("Invalid filename.")
    cleaned = re.sub(r"[^\w.\-()\s]", "_", base, flags=re.UNICODE).strip()
    if not cleaned or cleaned.startswith("."):
        raise ValueError("Invalid filename.")
    return cleaned


def list_intake_files(master_context_dir: Path) -> list[IntakeFileItem]:
    """List all uploaded context files across the 3 ISO 19650 intake folders."""
    items: list[IntakeFileItem] = []
    for category in ("inputs_measurements", "site_photos", "equipment_datasheets"):
        cat_dir = master_context_dir / category
        if not cat_dir.is_dir():
            continue
        for entry in sorted(cat_dir.iterdir()):
            if not entry.is_file() or entry.name == ".gitkeep":
                continue
            stat = entry.stat()
            ext = entry.suffix.lower()
            items.append(
                IntakeFileItem(
                    category=category,  # type: ignore[arg-type]
                    name=entry.name,
                    size_bytes=stat.st_size,
                    modified_at=datetime.fromtimestamp(stat.st_mtime, tz=UTC).isoformat(),
                    extension=ext,
                    download_url=f"/api/intake/download/{category}/{entry.name}",
                    cad_importable=(
                        category == "inputs_measurements" and ext in CAD_IMPORT_EXTENSIONS
                    ),
                )
            )
    return items


def save_intake_file(
    master_context_dir: Path,
    category: IntakeCategory,
    raw_filename: str,
    content: bytes,
) -> IntakeFileItem:
    """Validate extension, sanitize filename, and store uploaded file in 00_MASTER_CONTEXT."""
    if category not in ALLOWED_BY_CATEGORY:
        raise ValueError(f"Unknown intake category: {category}")

    safe_name = sanitize_filename(raw_filename)
    ext = Path(safe_name).suffix.lower()
    if ext not in ALLOWED_BY_CATEGORY[category]:
        allowed = ", ".join(sorted(ALLOWED_BY_CATEGORY[category]))
        raise ValueError(f"Extension '{ext}' is not allowed in {category}. Allowed: {allowed}")

    target_dir = master_context_dir / category
    target_dir.mkdir(parents=True, exist_ok=True)
    target_path = (target_dir / safe_name).resolve()
    if target_path.parent != target_dir.resolve():
        raise ValueError("Invalid target path.")

    target_path.write_bytes(content)
    stat = target_path.stat()
    return IntakeFileItem(
        category=category,
        name=target_path.name,
        size_bytes=stat.st_size,
        modified_at=datetime.fromtimestamp(stat.st_mtime, tz=UTC).isoformat(),
        extension=ext,
        download_url=f"/api/intake/download/{category}/{target_path.name}",
        cad_importable=(category == "inputs_measurements" and ext in CAD_IMPORT_EXTENSIONS),
    )


def resolve_intake_file(
    master_context_dir: Path,
    category: IntakeCategory,
    filename: str,
) -> Path:
    """Resolve an existing intake file safely inside its category directory."""
    if category not in ALLOWED_BY_CATEGORY:
        raise ValueError(f"Unknown intake category: {category}")
    safe_name = sanitize_filename(filename)
    cat_dir = (master_context_dir / category).resolve()
    candidate = (cat_dir / safe_name).resolve()
    if candidate.parent != cat_dir or not candidate.is_file():
        raise FileNotFoundError(f"File not found: {category}/{safe_name}")
    return candidate
