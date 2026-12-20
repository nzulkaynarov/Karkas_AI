"""Files the browser shows open in place; the rest download."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from karkas_ai.app import create_app
from karkas_ai.config import Settings
from tests.test_furnish_photos import GUEST_TOKEN, TOKENS

GUEST = {"Authorization": f"Bearer {GUEST_TOKEN}"}


def test_drawing_pdf_opens_in_the_preview_and_the_bom_downloads(tmp_path: Path) -> None:
    pkg = tmp_path / "03_DELIVERABLES" / "PKG_01_Electrical"
    pkg.mkdir(parents=True)
    (pkg / "02_Drawings.pdf").write_bytes(b"%PDF-1.7\n")
    (pkg / "04_BOM_Spec.xlsx").write_bytes(b"PK")
    with TestClient(create_app(Settings(repo_root=tmp_path, auth_tokens=TOKENS))) as client:
        pdf = client.get("/api/packages/PKG_01_Electrical/files/02_Drawings.pdf", headers=GUEST)
        assert pdf.status_code == 200
        # embedded in the drawing preview: an attachment would download on every visit
        assert pdf.headers["content-disposition"].startswith("inline")
        bom = client.get("/api/packages/PKG_01_Electrical/files/04_BOM_Spec.xlsx", headers=GUEST)
        assert bom.headers["content-disposition"].startswith("attachment")
