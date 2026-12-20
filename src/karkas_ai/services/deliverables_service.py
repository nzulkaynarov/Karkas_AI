"""Service for deliverables Traffic-Light status, BOM verification, stamping, and QR Sign-Off."""

from __future__ import annotations

import json
import re
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from karkas_ai.glossary import DOCUMENT_NAMES, PACKAGE_NAMES
from karkas_ai.models import (
    ApprovePackageRequest,
    BomVerifyResponse,
    MandatorySlotStatus,
    PackageFileItem,
    PackageSummary,
    QrStatusResponse,
    SignoffRecord,
)
from karkas_ai.services.site_freshness import current_sources
from scripts.build_deliverable import (
    archive_existing_files,
    build_status_url,
    generate_qr_data_uri,
    stamp_pdf,
)
from scripts.verify_bom import verify_bom_workbook

PACKAGES: list[tuple[str, str, bool]] = [
    (pkg, name, pkg == "PKG_01_Electrical") for pkg, name in PACKAGE_NAMES.items()
]

MANDATORY_SLOTS: list[tuple[str, str, str]] = [
    (prefix, DOCUMENT_NAMES[prefix], ext)
    for prefix, ext in (
        ("01_TZ_and_RFQ", ".pdf"),
        ("02_Drawings", ".pdf"),
        ("03_Schematics_Bindings", ".pdf"),
        ("04_BOM_Spec", ".xlsx"),
    )
]

PACKAGE_TITLE_MAP = {pkg: title for pkg, title, _ in PACKAGES}
RECOMMENDED_SET = {pkg for pkg, _, rec in PACKAGES if rec}


def _meta_path(deliverables_dir: Path, pkg: str) -> Path:
    return deliverables_dir / pkg / "package_meta.json"


def _signoff_log_path(master_context_dir: Path) -> Path:
    return master_context_dir / "signoff_log.json"


def _read_meta(deliverables_dir: Path, pkg: str) -> dict[str, Any]:
    path = _meta_path(deliverables_dir, pkg)
    if not path.is_file():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except ValueError:
        return {}


def _write_meta(deliverables_dir: Path, pkg: str, data: dict[str, Any]) -> None:
    path = _meta_path(deliverables_dir, pkg)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def _read_signoff_log(master_context_dir: Path) -> list[SignoffRecord]:
    path = _signoff_log_path(master_context_dir)
    if not path.is_file():
        return []
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except ValueError:
        return []
    return [SignoffRecord.model_validate(item) for item in raw]


def _append_signoff_log(master_context_dir: Path, record: SignoffRecord) -> None:
    records = _read_signoff_log(master_context_dir)
    records.append(record)
    path = _signoff_log_path(master_context_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps([r.model_dump() for r in records], ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def _list_pkg_files(deliverables_dir: Path, pkg: str) -> list[PackageFileItem]:
    pkg_dir = deliverables_dir / pkg
    if not pkg_dir.is_dir():
        return []
    items: list[PackageFileItem] = []
    for entry in sorted(pkg_dir.iterdir()):
        if not entry.is_file() or entry.name in {".gitkeep", "package_meta.json"}:
            continue
        stat = entry.stat()
        items.append(
            PackageFileItem(
                name=entry.name,
                size_bytes=stat.st_size,
                modified_at=datetime.fromtimestamp(stat.st_mtime, tz=UTC).isoformat(),
                extension=entry.suffix.lower(),
                download_url=f"/api/packages/{pkg}/files/{entry.name}",
            )
        )
    return items


def _list_archived_batches(archive_dir: Path, pkg: str) -> list[str]:
    pkg_archive = archive_dir / pkg
    if not pkg_archive.is_dir():
        return []
    return sorted((d.name for d in pkg_archive.iterdir() if d.is_dir()), reverse=True)


def get_package_summary(
    deliverables_dir: Path,
    archive_dir: Path,
    master_context_dir: Path,
    status_base_url: str,
    pkg: str,
) -> PackageSummary:
    """Build complete status, mandatory slot checklist, and Poka-Yoke metadata for one package."""
    if pkg not in PACKAGE_TITLE_MAP:
        raise ValueError(f"Unknown package: {pkg}")

    files = _list_pkg_files(deliverables_dir, pkg)
    meta = _read_meta(deliverables_dir, pkg)
    archived_versions = _list_archived_batches(archive_dir, pkg)

    signoffs = [s for s in _read_signoff_log(master_context_dir) if s.pkg == pkg]
    latest_signoff = signoffs[-1] if signoffs else None

    slots: list[MandatorySlotStatus] = []
    present_count = 0
    for prefix, label, expected_ext in MANDATORY_SLOTS:
        matched = [
            f.name for f in files if f.name.startswith(prefix) and f.extension == expected_ext
        ]
        is_present = len(matched) > 0
        if is_present:
            present_count += 1
        slots.append(
            MandatorySlotStatus(
                slot=prefix,
                label=label,
                present=is_present,
                matched_files=matched,
            )
        )

    completeness_pct = int(round((present_count / len(MANDATORY_SLOTS)) * 100))
    approved_version = meta.get("approved_version")
    draft_version = meta.get("draft_version")
    current_version = meta.get("current_version") or approved_version or draft_version

    if approved_version and current_version == approved_version:
        traffic_light = "green"
        status_label = f"Утверждён, {approved_version}"
    elif draft_version or files:
        traffic_light = "amber"
        ver_str = draft_version or current_version or "черновик"
        status_label = f"Черновик, {ver_str}"
    else:
        traffic_light = "empty"
        status_label = "Не собран"

    qr_url = build_status_url(status_base_url, pkg, current_version) if current_version else None
    qr_uri = generate_qr_data_uri(qr_url) if qr_url else None

    return PackageSummary(
        pkg=pkg,
        title=PACKAGE_TITLE_MAP[pkg],
        recommended_first=(pkg in RECOMMENDED_SET),
        traffic_light=traffic_light,  # type: ignore[arg-type]
        status_label=status_label,
        current_version=current_version,
        approved_version=approved_version,
        draft_version=draft_version,
        mandatory_slots=slots,
        completeness_pct=completeness_pct,
        files=files,
        archived_versions=archived_versions,
        latest_signoff=latest_signoff,
        qr_status_url=qr_url,
        qr_data_uri=qr_uri,
    )


def list_packages(
    deliverables_dir: Path,
    archive_dir: Path,
    master_context_dir: Path,
    status_base_url: str,
) -> list[PackageSummary]:
    """Return summaries for all 4 standard contractor packages."""
    return [
        get_package_summary(
            deliverables_dir=deliverables_dir,
            archive_dir=archive_dir,
            master_context_dir=master_context_dir,
            status_base_url=status_base_url,
            pkg=pkg,
        )
        for pkg, _, _ in PACKAGES
    ]


def verify_package_bom(deliverables_dir: Path, pkg: str) -> BomVerifyResponse:
    """Validate the package's XLSX BOM file via scripts/verify_bom.py."""
    if pkg not in PACKAGE_TITLE_MAP:
        raise ValueError(f"Unknown package: {pkg}")
    pkg_dir = deliverables_dir / pkg
    xlsx_files = sorted(pkg_dir.glob("04_BOM_Spec*.xlsx")) if pkg_dir.is_dir() else []
    if not xlsx_files:
        xlsx_files = sorted(pkg_dir.glob("*.xlsx")) if pkg_dir.is_dir() else []
    if not xlsx_files:
        return BomVerifyResponse(
            file="04_BOM_Spec.xlsx",
            ok=False,
            checked_sheets=[],
            sum_formula_count=0,
            errors=[f"No .xlsx BOM file found in 03_DELIVERABLES/{pkg}/"],
        )

    target = xlsx_files[-1]
    res = verify_bom_workbook(target)
    return BomVerifyResponse(
        file=target.name,
        ok=res.ok,
        checked_sheets=res.checked_sheets,
        sum_formula_count=res.sum_formula_count,
        errors=res.errors,
    )


_STAMPED_SUFFIX = re.compile(r"_v[0-9]+\.[0-9]+(?:\.[0-9]+)?$")


def _is_stamped(pdf_path: Path) -> bool:
    return bool(_STAMPED_SUFFIX.search(pdf_path.stem))


def _slot_of(stem: str) -> str:
    """Map a PDF stem to its mandatory slot name, stripping any _vX.Y suffix."""
    for slot_prefix, _, _ in MANDATORY_SLOTS:
        if stem.startswith(slot_prefix):
            return slot_prefix
    return _STAMPED_SUFFIX.sub("", stem)


def build_package_pdfs(
    deliverables_dir: Path,
    archive_dir: Path,
    master_context_dir: Path,
    status_base_url: str,
    pkg: str,
    version: str,
    approved: bool = False,
) -> PackageSummary:
    """Stamp all PDF files in 03_DELIVERABLES/<pkg>/, archiving previous releases."""
    if pkg not in PACKAGE_TITLE_MAP:
        raise ValueError(f"Unknown package: {pkg}")

    pkg_dir = deliverables_dir / pkg
    if not pkg_dir.is_dir():
        raise FileNotFoundError(f"Package directory missing: 03_DELIVERABLES/{pkg}")

    pdf_files = sorted(pkg_dir.glob("*.pdf"))
    if not pdf_files:
        raise FileNotFoundError(f"No PDF files found in 03_DELIVERABLES/{pkg}/ to stamp.")

    xlsx_files = sorted(pkg_dir.glob("*.xlsx"))
    status_url = build_status_url(status_base_url, pkg, version)

    # One source per slot. A fresh unstamped PDF (new upload or build-script output) wins
    # over an older stamped release of the same slot, which is only re-stamped when no
    # fresh source exists.
    sources: dict[str, Path] = {}
    for pdf_path in pdf_files:
        slot = _slot_of(pdf_path.stem)
        current = sources.get(slot)
        if current is None or (_is_stamped(current) and not _is_stamped(pdf_path)):
            sources[slot] = pdf_path

    staged_bytes: list[tuple[str, bytes]] = []
    with tempfile.TemporaryDirectory() as tmp_dir:
        for slot, pdf_path in sorted(sources.items()):
            out_name = f"{slot}_{version}.pdf"
            tmp_out = Path(tmp_dir) / out_name
            stamp_pdf(
                input_path=pdf_path,
                output_path=tmp_out,
                pkg=pkg,
                version=version,
                status_url=status_url,
                approved=approved,
            )
            staged_bytes.append((out_name, tmp_out.read_bytes()))

        # Preserve .xlsx alongside stamped PDFs after archiving old PDFs
        preserved_xlsx = [(x.name, x.read_bytes()) for x in xlsx_files]
        existing_meta = _read_meta(deliverables_dir, pkg)
        # Unstamped sources are consumed (their stamped copies replace them); only a
        # previous stamped release is worth a batch in 99_ARCHIVE. Build scripts archive
        # the prior release themselves, so a rebuild creates exactly one archive batch.
        for pdf_path in pdf_files:
            if not _is_stamped(pdf_path):
                pdf_path.unlink()
        if any(_is_stamped(p) for p in pdf_files):
            archive_existing_files(pkg_dir, archive_dir / pkg)

        for name, data in staged_bytes:
            (pkg_dir / name).write_bytes(data)
        for name, data in preserved_xlsx:
            (pkg_dir / name).write_bytes(data)

    existing_meta["current_version"] = version
    if approved:
        existing_meta["approved_version"] = version
        existing_meta["draft_version"] = None
    else:
        existing_meta["draft_version"] = version
    existing_meta["updated_at"] = datetime.now(UTC).isoformat()
    # The base models this release was built from: the stage gate «пакеты свежие» checks them.
    existing_meta["sources"] = current_sources(deliverables_dir.parent / "01_BASE_GEOMETRY")
    _write_meta(deliverables_dir, pkg, existing_meta)

    return get_package_summary(
        deliverables_dir=deliverables_dir,
        archive_dir=archive_dir,
        master_context_dir=master_context_dir,
        status_base_url=status_base_url,
        pkg=pkg,
    )


def approve_package(
    deliverables_dir: Path,
    archive_dir: Path,
    master_context_dir: Path,
    status_base_url: str,
    pkg: str,
    payload: ApprovePackageRequest,
) -> PackageSummary:
    """Execute Poka-Yoke Sign-Off: stamp approved PDFs, archive prior versions, and log signoff."""
    if not payload.confirmed:
        raise ValueError("Explicit confirmation (confirmed=true) is required for Sign-Off.")

    build_package_pdfs(
        deliverables_dir=deliverables_dir,
        archive_dir=archive_dir,
        master_context_dir=master_context_dir,
        status_base_url=status_base_url,
        pkg=pkg,
        version=payload.version,
        approved=True,
    )
    record = SignoffRecord(
        pkg=pkg,
        version=payload.version,
        approver_name=payload.approver_name.strip(),
        approver_role=payload.approver_role.strip(),
        comment=payload.comment.strip(),
        approved_at=datetime.now(UTC).isoformat(),
    )
    _append_signoff_log(master_context_dir, record)
    return get_package_summary(
        deliverables_dir=deliverables_dir,
        archive_dir=archive_dir,
        master_context_dir=master_context_dir,
        status_base_url=status_base_url,
        pkg=pkg,
    )


def get_qr_status(
    deliverables_dir: Path,
    master_context_dir: Path,
    pkg: str,
    version: str,
) -> QrStatusResponse:
    """Resolve live Traffic-Light status for a printed PDF QR-code."""
    if pkg not in PACKAGE_TITLE_MAP:
        return QrStatusResponse(
            pkg=pkg,
            version=version,
            traffic_light="red",
            headline="Пакет не найден",
            message="Такого пакета нет в проекте. Сверьте распечатку с ГИП.",
        )

    meta = _read_meta(deliverables_dir, pkg)
    approved_ver = meta.get("approved_version")
    draft_ver = meta.get("draft_version")
    signoffs = [
        s for s in _read_signoff_log(master_context_dir) if s.pkg == pkg and s.version == version
    ]
    signoff = signoffs[-1] if signoffs else None

    pkg_dir = deliverables_dir / pkg
    latest_pdf = None
    if pkg_dir.is_dir():
        drawings = sorted(pkg_dir.glob("02_Drawings*.pdf"))
        if drawings:
            latest_pdf = f"/api/packages/{pkg}/files/{drawings[-1].name}"
        else:
            pdfs = sorted(pkg_dir.glob("*.pdf"))
            if pdfs:
                latest_pdf = f"/api/packages/{pkg}/files/{pdfs[-1].name}"

    if approved_ver == version:
        return QrStatusResponse(
            pkg=pkg,
            title=PACKAGE_TITLE_MAP[pkg],
            version=version,
            traffic_light="green",
            headline="Версия актуальна — можно работать",
            message=f"Пакет «{PACKAGE_TITLE_MAP[pkg]}», версия {version}, утверждён и актуален.",
            current_approved_version=approved_ver,
            current_draft_version=draft_ver,
            signoff=signoff,
            latest_pdf_url=latest_pdf,
        )

    if approved_ver and approved_ver != version:
        return QrStatusResponse(
            pkg=pkg,
            title=PACKAGE_TITLE_MAP[pkg],
            version=version,
            traffic_light="red",
            headline="Стоп: чертёж устарел",
            message=f"Версия {version} неактуальна. Выпущена утверждённая версия {approved_ver}.",
            current_approved_version=approved_ver,
            current_draft_version=draft_ver,
            signoff=signoff,
            latest_pdf_url=latest_pdf,
        )

    if draft_ver == version:
        return QrStatusResponse(
            pkg=pkg,
            title=PACKAGE_TITLE_MAP[pkg],
            version=version,
            traffic_light="amber",
            headline="Черновик — не для производства",
            message=f"Версия {version} находится на согласовании и ещё не утверждена.",
            current_approved_version=approved_ver,
            current_draft_version=draft_ver,
            signoff=None,
            latest_pdf_url=latest_pdf,
        )

    return QrStatusResponse(
        pkg=pkg,
        title=PACKAGE_TITLE_MAP[pkg],
        version=version,
        traffic_light="red",
        headline="Версия не актуальна",
        message=(f"Версия {version} не числится в выпусках пакета «{PACKAGE_TITLE_MAP[pkg]}»."),
        current_approved_version=approved_ver,
        current_draft_version=draft_ver,
        signoff=None,
        latest_pdf_url=latest_pdf,
    )
