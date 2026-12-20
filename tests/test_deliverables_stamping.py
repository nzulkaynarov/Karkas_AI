"""Regression tests for package stamping source selection and archiving."""

from __future__ import annotations

from pathlib import Path

from pypdf import PdfReader
from weasyprint import HTML

from karkas_ai.services.deliverables_service import build_package_pdfs

PKG = "PKG_01_Electrical"


def _pdf(path: Path, text: str) -> None:
    HTML(string=f"<html><body><h1>{text}</h1></body></html>").write_pdf(str(path))


def _text(path: Path) -> str:
    return " ".join(page.extract_text() or "" for page in PdfReader(str(path)).pages)


def _build(root: Path, version: str) -> None:
    build_package_pdfs(
        deliverables_dir=root / "03_DELIVERABLES",
        archive_dir=root / "99_ARCHIVE",
        master_context_dir=root / "00_MASTER_CONTEXT",
        status_base_url="http://127.0.0.1:8090/status",
        pkg=PKG,
        version=version,
        approved=False,
    )


def test_fresh_upload_wins_over_previous_stamped_release(tmp_path: Path) -> None:
    pkg_dir = tmp_path / "03_DELIVERABLES" / PKG
    pkg_dir.mkdir(parents=True)
    (tmp_path / "00_MASTER_CONTEXT").mkdir()
    for slot in ("01_TZ_and_RFQ", "02_Drawings", "03_Schematics_Bindings"):
        _pdf(pkg_dir / f"{slot}.pdf", f"{slot} OLDCONTENT")
    _build(tmp_path, "v1.0")
    assert not (pkg_dir / "02_Drawings.pdf").exists()  # source consumed
    assert not (tmp_path / "99_ARCHIVE" / PKG).exists()  # nothing released before

    # A corrected drawing is uploaded next to the stamped v1.0 release.
    _pdf(pkg_dir / "02_Drawings.pdf", "02_Drawings NEWCONTENT")
    _build(tmp_path, "v1.1")

    drawings = pkg_dir / "02_Drawings_v1.1.pdf"
    assert "NEWCONTENT" in _text(drawings)
    assert "OLDCONTENT" in _text(pkg_dir / "01_TZ_and_RFQ_v1.1.pdf")  # re-stamped slot
    assert sorted(p.name for p in pkg_dir.glob("*.pdf")) == [
        "01_TZ_and_RFQ_v1.1.pdf",
        "02_Drawings_v1.1.pdf",
        "03_Schematics_Bindings_v1.1.pdf",
    ]
    batches = list((tmp_path / "99_ARCHIVE" / PKG).iterdir())
    assert len(batches) == 1
    assert sorted(p.name for p in batches[0].glob("*.pdf")) == [
        "01_TZ_and_RFQ_v1.0.pdf",
        "02_Drawings_v1.0.pdf",
        "03_Schematics_Bindings_v1.0.pdf",
    ]
