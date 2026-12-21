"""Repository structure, documentation, safety, and CLI script integrity tests."""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

import openpyxl
from pypdf import PdfReader
from weasyprint import HTML

REPO_ROOT = Path(__file__).resolve().parent.parent

REQUIRED_DIRS = [
    "docs",
    "00_MASTER_CONTEXT",
    "00_MASTER_CONTEXT/inputs_measurements",
    "00_MASTER_CONTEXT/site_photos",
    "00_MASTER_CONTEXT/equipment_datasheets",
    "01_BASE_GEOMETRY",
    "02_WORK_IN_PROGRESS",
    "02_WORK_IN_PROGRESS/D01_Architecture_Layout",
    "02_WORK_IN_PROGRESS/D02_Electrical_Automation",
    "02_WORK_IN_PROGRESS/D03_MEP_HVAC_Plumbing",
    "02_WORK_IN_PROGRESS/D04_Custom_Fabrication",
    "02_WORK_IN_PROGRESS/D05_Visuals_Landscape",
    "03_DELIVERABLES",
    "03_DELIVERABLES/PKG_01_Electrical",
    "03_DELIVERABLES/PKG_02_MEP_HVAC",
    "03_DELIVERABLES/PKG_03_Fabrication",
    "03_DELIVERABLES/PKG_04_General_Works",
    "04_BUDGET_AND_PROCUREMENT",
    "99_ARCHIVE",
    "scripts",
    "tests",
    "skills",
]

REQUIRED_SKILLS = [
    "cad-closed-loop",
    "mep-schematics",
    "deliverable-packager",
    "cross-discipline-audit",
    "pascal-scene-workflow",
]

SECRET_PATTERNS = [
    re.compile(r"AKIA[0-9A-Z]{16}"),
    re.compile(r"sk-[A-Za-z0-9]{20,}"),
    re.compile(r"sk-ant-[A-Za-z0-9\-_]{20,}"),
    re.compile(r"ghp_[A-Za-z0-9]{36}"),
    re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
]


def test_iso_19650_directories_exist() -> None:
    """Verify all mandatory ISO 19650 and automation directories exist."""
    missing = [rel for rel in REQUIRED_DIRS if not (REPO_ROOT / rel).is_dir()]
    assert not missing, f"Missing required directories: {missing}"


def test_docs_exist_and_non_empty() -> None:
    """Verify source-of-truth docs exist and contain content."""
    for filename in (
        "MANIFESTO.md",
        "CURRENT_CYCLE.md",
        "ECOSYSTEM_INTEGRATION_SPEC.md",
        "PROJECT_MEMORY.md",
    ):
        doc_path = REPO_ROOT / "docs" / filename
        assert doc_path.is_file(), f"Missing docs/{filename}"
        assert doc_path.stat().st_size > 0, f"docs/{filename} is empty"


def test_core_root_and_mcp_files_exist() -> None:
    """Verify core orchestration, context, and cross-platform MCP files."""
    agents_md = REPO_ROOT / "AGENTS.md"
    claude_md = REPO_ROOT / "CLAUDE.md"
    passport = REPO_ROOT / "00_MASTER_CONTEXT" / "project_passport.md"
    gitignore = REPO_ROOT / ".gitignore"
    mcp_json = REPO_ROOT / ".mcp.json"
    cursor_mcp = REPO_ROOT / ".cursor" / "mcp.json"

    assert agents_md.is_file() and agents_md.stat().st_size > 0
    assert claude_md.is_file() and claude_md.read_text(encoding="utf-8").strip() == "@AGENTS.md"
    assert passport.is_file() and passport.stat().st_size > 0
    assert gitignore.is_file()
    assert (REPO_ROOT / "README.md").is_file() and (REPO_ROOT / "README.md").stat().st_size > 0
    assert (REPO_ROOT / ".env.example").is_file()
    assert (REPO_ROOT / "deploy" / "systemd" / "karkas-desk.service").is_file()

    skills_manifest = REPO_ROOT / ".agents" / "skills.json"
    assert skills_manifest.is_file()
    skills_cfg = json.loads(skills_manifest.read_text(encoding="utf-8"))
    assert any(entry.get("path") == "skills" for entry in skills_cfg.get("entries", []))

    for mcp_path in (mcp_json, cursor_mcp):
        assert mcp_path.exists(), f"Missing MCP config: {mcp_path}"
        config = json.loads(mcp_path.read_text(encoding="utf-8"))
        assert "mcpServers" in config
        assert "freecad" in config["mcpServers"]
        assert "blender" in config["mcpServers"]
        assert "pascal" in config["mcpServers"]
        assert "pdf2takeoff" in config["mcpServers"]


def test_skills_have_valid_frontmatter() -> None:
    """Verify all 4 modular skills exist with valid YAML frontmatter."""
    frontmatter_re = re.compile(r"^---\n(.*?)\n---\n", re.DOTALL)

    for skill_name in REQUIRED_SKILLS:
        skill_path = REPO_ROOT / "skills" / skill_name / "SKILL.md"
        assert skill_path.is_file(), f"Missing skill file: {skill_path}"

        content = skill_path.read_text(encoding="utf-8")
        match = frontmatter_re.match(content)
        assert match is not None, f"{skill_path} is missing YAML frontmatter"

        frontmatter_lines = match.group(1).splitlines()
        fields: dict[str, str] = {}
        for line in frontmatter_lines:
            if ":" in line:
                key, value = line.split(":", 1)
                fields[key.strip()] = value.strip()

        assert fields.get("name") == skill_name, f"Skill name mismatch in {skill_path}"
        assert fields.get("description"), f"Empty description in {skill_path}"
        assert "docs/MANIFESTO.md" in content, f"{skill_path} must reference docs/MANIFESTO.md"


def test_no_secrets_or_env_tracked_in_git() -> None:
    """Verify no .env files or raw credentials are tracked in Git."""
    proc = subprocess.run(
        ["git", "ls-files"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    tracked_files = [line.strip() for line in proc.stdout.splitlines() if line.strip()]

    for rel_path in tracked_files:
        name = Path(rel_path).name
        assert not (name == ".env" or (name.startswith(".env.") and name != ".env.example")), (
            f"Environment secret file is tracked in Git: {rel_path}"
        )

        full_path = REPO_ROOT / rel_path
        if not full_path.is_file():
            continue
        if full_path.suffix.lower() in {".png", ".jpg", ".jpeg", ".pdf", ".xlsx", ".fcstd", ".ifc"}:
            continue
        if rel_path == "tests/test_repo_integrity.py":
            continue

        text = full_path.read_text(encoding="utf-8", errors="ignore")
        for pattern in SECRET_PATTERNS:
            assert pattern.search(text) is None, (
                f"Potential secret matching {pattern.pattern!r} found in {rel_path}"
            )


def test_build_deliverable_dry_run_and_stamp_archive(tmp_path: Path) -> None:
    """Verify build_deliverable.py passes dry-run and stamps/archives PDFs properly."""
    script = REPO_ROOT / "scripts" / "build_deliverable.py"

    dry_run = subprocess.run(
        [
            sys.executable,
            str(script),
            "--pkg",
            "PKG_01_Electrical",
            "--version",
            "v1.0",
            "--dry-run",
        ],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert dry_run.returncode == 0, dry_run.stderr
    assert "[DRY-RUN OK]" in dry_run.stdout

    sample_pdf = tmp_path / "02_Drawings.pdf"
    HTML(string="<html><body><h1>Test Drawing Sheet</h1></body></html>").write_pdf(str(sample_pdf))

    out_dir = tmp_path / "deliverables"
    archive_dir = tmp_path / "archive"

    # Build v1.0 draft
    run_v1 = subprocess.run(
        [
            sys.executable,
            str(script),
            "--pkg",
            "PKG_01_Electrical",
            "--version",
            "v1.0",
            "--input-pdf",
            str(sample_pdf),
            "--output-dir",
            str(out_dir),
            "--archive-dir",
            str(archive_dir),
        ],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert run_v1.returncode == 0, run_v1.stderr
    stamped_v1 = out_dir / "02_Drawings_v1.0.pdf"
    assert stamped_v1.is_file()
    v1_reader = PdfReader(str(stamped_v1))
    assert len(v1_reader.pages) == 1
    v1_text = v1_reader.pages[0].extract_text() or ""
    assert "ЧЕРНОВИК" in v1_text

    # «Утверждено» without a recorded outside signature is refused (decision Р14).
    refused = subprocess.run(
        [
            sys.executable,
            str(script),
            "--pkg",
            "PKG_01_Electrical",
            "--version",
            "v1.1",
            "--input-pdf",
            str(sample_pdf),
            "--output-dir",
            str(out_dir),
            "--archive-dir",
            str(archive_dir),
            "--approved",
        ],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert refused.returncode == 1 and "not signed from outside" in refused.stderr
    assert stamped_v1.exists()

    # Build v1.1 approved once the portal recorded its signature -> v1.0 must be archived
    (out_dir / "package_meta.json").write_text('{"signed_version": "v1.1"}', encoding="utf-8")
    run_v2 = subprocess.run(
        [
            sys.executable,
            str(script),
            "--pkg",
            "PKG_01_Electrical",
            "--version",
            "v1.1",
            "--input-pdf",
            str(sample_pdf),
            "--output-dir",
            str(out_dir),
            "--archive-dir",
            str(archive_dir),
            "--approved",
        ],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert run_v2.returncode == 0, run_v2.stderr
    stamped_v2 = out_dir / "02_Drawings_v1.1.pdf"
    assert stamped_v2.is_file()
    assert not stamped_v1.exists(), "Previous version must be moved to archive"

    archived_files = list(archive_dir.rglob("02_Drawings_v1.0.pdf"))
    assert len(archived_files) == 1
    v2_text = PdfReader(str(stamped_v2)).pages[0].extract_text() or ""
    assert "УТВЕРЖДЕНО" in v2_text
    assert "НЕ ДЛЯ ПРОИЗВОДСТВА" not in v2_text


def _create_bom_xlsx(path: Path, rows: list[list[object]]) -> Path:
    """Create a temporary XLSX BOM file for testing."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "BOM"
    for row in rows:
        ws.append(row)
    wb.save(path)
    wb.close()
    return path


def test_verify_bom_valid_and_invalid_workbooks(tmp_path: Path) -> None:
    """Verify verify_bom.py passes valid BOMs and rejects errors, missing SUM, and negatives."""
    script = REPO_ROOT / "scripts" / "verify_bom.py"

    valid_bom = _create_bom_xlsx(
        tmp_path / "valid_bom.xlsx",
        [
            ["SKU", "Item", "Qty", "Unit Price", "Total"],
            ["ABB-C16", "MCB 16A", 6, 450, "=C2*D2"],
            ["VVG-3x2.5", "Cable VVGng-LS 3x2.5", 120, 95, "=C3*D3"],
            ["", "Grand Total", "=SUM(C2:C3)", "", "=SUM(E2:E3)"],
        ],
    )
    ok_res = subprocess.run(
        [sys.executable, str(script), "--file", str(valid_bom)],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert ok_res.returncode == 0, ok_res.stderr
    assert "[BOM OK]" in ok_res.stdout

    ref_err_bom = _create_bom_xlsx(
        tmp_path / "ref_err_bom.xlsx",
        [
            ["SKU", "Item", "Qty", "Total"],
            ["ABB-C16", "MCB 16A", 2, "=#REF!"],
            ["", "Total", "=SUM(C2:C2)", "=SUM(D2:D2)"],
        ],
    )
    ref_res = subprocess.run(
        [sys.executable, str(script), "--file", str(ref_err_bom)],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert ref_res.returncode != 0
    assert "#REF!" in ref_res.stderr

    no_sum_bom = _create_bom_xlsx(
        tmp_path / "no_sum_bom.xlsx",
        [
            ["SKU", "Item", "Qty", "Total"],
            ["ABB-C16", "MCB 16A", 2, 900],
        ],
    )
    no_sum_res = subprocess.run(
        [sys.executable, str(script), "--file", str(no_sum_bom)],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert no_sum_res.returncode != 0
    assert "SUM" in no_sum_res.stderr

    neg_qty_bom = _create_bom_xlsx(
        tmp_path / "neg_qty_bom.xlsx",
        [
            ["SKU", "Item", "Quantity", "Total"],
            ["ABB-C16", "MCB 16A", -3, 900],
            ["", "Total", "=SUM(C2:C2)", "=SUM(D2:D2)"],
        ],
    )
    neg_res = subprocess.run(
        [sys.executable, str(script), "--file", str(neg_qty_bom)],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert neg_res.returncode != 0
    assert "Negative quantity" in neg_res.stderr


def test_wireviz_renders_krk001_harness(tmp_path: Path) -> None:
    """Verify WireViz renders the KRK-001 boiler UPS harness YAML using bundled Graphviz."""
    from karkas_ai.services.wireviz_service import render_wireviz_yaml

    yaml_path = (
        REPO_ROOT
        / "02_WORK_IN_PROGRESS"
        / "D02_Electrical_Automation"
        / "vru_boiler_ups.wireviz.yml"
    )
    assert yaml_path.is_file()
    out = render_wireviz_yaml(yaml_path, out_dir=tmp_path)
    assert out["svg"].is_file() and out["svg"].stat().st_size > 1000
    assert out["bom_tsv"].is_file() and out["bom_tsv"].stat().st_size > 50
