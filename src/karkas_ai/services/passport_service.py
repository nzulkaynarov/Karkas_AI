"""Service for reading and updating 00_MASTER_CONTEXT/project_passport.md."""

from __future__ import annotations

import re
from pathlib import Path

from karkas_ai.models import PassportData, PassportUpdateRequest

FIELD_MAP: list[tuple[str, str]] = [
    ("Object Name", "object_name"),
    ("Project Code", "project_code"),
    ("Project Owner / Architect (ГИП)", "owner_name"),
    ("Site Manager (PM / Прораб)", "site_manager"),
    ("Location / Region", "location"),
    ("Building & Engineering Standards", "standards"),
    ("Structural / Architectural Constraints", "structural_constraints"),
    ("Utility Limits", "utility_limits"),
    ("Total Budget Cap", "budget_cap"),
    ("Procurement / Contingency Reserve", "reserve_pct"),
    ("Target Packages in Scope", "target_packages"),
    # The class of object and the sizes the calculation proposes it from (plan package 3.6).
    ("Object Class", "object_class"),
    ("Floor Area (m²)", "area_m2"),
    ("Floors", "floors"),
    ("Building Height (m)", "height_m"),
]

LINE_PATTERNS: dict[str, re.Pattern[str]] = {
    attr: re.compile(rf"^\s*-\s*\*\*{re.escape(label)}:\*\*\s*(.*)$") for label, attr in FIELD_MAP
}


def _clean_value(raw: str) -> str:
    val = raw.strip()
    if val.startswith("`") and val.endswith("`") and len(val) >= 2:
        val = val[1:-1].strip()
    return val


def read_passport(master_context_dir: Path) -> PassportData:
    """Parse project_passport.md into structured fields and flag TBD/ASSUMPTION values."""
    passport_path = master_context_dir / "project_passport.md"
    if not passport_path.is_file():
        return PassportData(tbd_fields=[attr for _, attr in FIELD_MAP])

    content = passport_path.read_text(encoding="utf-8")
    values: dict[str, str] = {}

    for line in content.splitlines():
        for attr, pattern in LINE_PATTERNS.items():
            match = pattern.match(line)
            if match:
                values[attr] = _clean_value(match.group(1))
                break

    tbd_fields: list[str] = []
    for _, attr in FIELD_MAP:
        val = values.get(attr, "")
        if not val or "[TBD" in val.upper() or "[ASSUMPTION" in val.upper():
            tbd_fields.append(attr)

    return PassportData(
        object_name=values.get("object_name", ""),
        project_code=values.get("project_code", ""),
        owner_name=values.get("owner_name", ""),
        site_manager=values.get("site_manager", ""),
        location=values.get("location", ""),
        standards=values.get("standards", ""),
        structural_constraints=values.get("structural_constraints", ""),
        utility_limits=values.get("utility_limits", ""),
        budget_cap=values.get("budget_cap", ""),
        reserve_pct=values.get("reserve_pct", ""),
        target_packages=values.get("target_packages", ""),
        object_class=values.get("object_class", ""),
        area_m2=values.get("area_m2", ""),
        floors=values.get("floors", ""),
        height_m=values.get("height_m", ""),
        tbd_fields=tbd_fields,
        raw_markdown=content,
    )


def update_passport(master_context_dir: Path, payload: PassportUpdateRequest) -> PassportData:
    """Update structured fields in project_passport.md while preserving existing sections."""
    passport_path = master_context_dir / "project_passport.md"
    master_context_dir.mkdir(parents=True, exist_ok=True)

    if passport_path.is_file():
        lines = passport_path.read_text(encoding="utf-8").splitlines()
    else:
        lines = [
            "# Project Passport",
            "",
            "## 1. Object Name & Identification",
            "- **Object Name:** [TBD]",
            "- **Project Code:** [TBD]",
            "- **Project Owner / Architect (ГИП):** [TBD]",
            "- **Site Manager (PM / Прораб):** [TBD]",
            "",
            "## 2. Location & Applicable Norms",
            "- **Location / Region:** [TBD]",
            "- **Building & Engineering Standards:** [TBD]",
            "",
            "## 4. Constraints & Boundaries",
            "- **Structural / Architectural Constraints:** [TBD]",
            "- **Utility Limits:** [TBD]",
            "- **Target Packages in Scope:** [TBD]",
            "",
            "## 5. Budget Cap & Timeline",
            "- **Total Budget Cap:** [TBD]",
            "- **Procurement / Contingency Reserve:** [TBD]",
        ]

    payload_dict = payload.model_dump()
    label_by_attr = {attr: label for label, attr in FIELD_MAP}
    updated_attrs: set[str] = set()
    new_lines: list[str] = []

    for line in lines:
        replaced = False
        for attr, pattern in LINE_PATTERNS.items():
            if pattern.match(line) and attr in payload_dict:
                val = str(payload_dict.get(attr, "")).strip() or "[TBD]"
                new_lines.append(f"- **{label_by_attr[attr]}:** {val}")
                updated_attrs.add(attr)
                replaced = True
                break
        if not replaced:
            new_lines.append(line)

    missing_attrs = [
        attr for _, attr in FIELD_MAP if attr not in updated_attrs and attr in payload_dict
    ]
    if missing_attrs:
        new_lines.append("")
        for attr in missing_attrs:
            val = str(payload_dict.get(attr, "")).strip() or "[TBD]"
            new_lines.append(f"- **{label_by_attr[attr]}:** {val}")

    passport_path.write_text("\n".join(new_lines).rstrip() + "\n", encoding="utf-8")
    return read_passport(master_context_dir)


def set_passport_field(master_context_dir: Path, attr: str, value: str) -> None:
    """Write one field of the passport, keeping everything else as it is."""
    label = {a: lbl for lbl, a in FIELD_MAP}[attr]
    path = master_context_dir / "project_passport.md"
    lines = path.read_text(encoding="utf-8").splitlines() if path.is_file() else []
    line = f"- **{label}:** {value}"
    for i, old in enumerate(lines):
        if LINE_PATTERNS[attr].match(old):
            lines[i] = line
            break
    else:
        lines += ["", line]
    path.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")


# The passport as people read it (the same labels as «Исходные» → «Паспорт»).
SHEET_FIELDS: list[tuple[str, str]] = [
    ("object_name", "Название"),
    ("project_code", "Код"),
    ("location", "Адрес"),
    ("owner_name", "Ведёт объект"),
    ("site_manager", "Прораб"),
    ("standards", "Нормы"),
    ("structural_constraints", "Ограничения конструкции"),
    ("utility_limits", "Сети: мощность, давление"),
    ("budget_cap", "Бюджет"),
    ("reserve_pct", "Резерв"),
    ("target_packages", "Пакеты исполнителям"),
]


def passport_pdf(master_context_dir: Path) -> bytes:
    """One A4 sheet of the passport, for whoever checks it outside the firm."""
    import html

    from weasyprint import HTML

    data = read_passport(master_context_dir)
    rows = "".join(
        f"<tr><th>{html.escape(label)}</th><td>"
        + (
            html.escape(value)
            if (value := str(getattr(data, attr) or "")) and "[TBD]" not in value
            else "<span class='no'>не заполнено</span>"
        )
        + "</td></tr>"
        for attr, label in SHEET_FIELDS
    )
    page = f"""<html><head><meta charset="utf-8"><style>
@page {{ size: A4; margin: 18mm }}
body {{ font-family: sans-serif; font-size: 10.5pt; color: #111 }}
h1 {{ font-size: 16pt; margin: 0 0 6mm }} table {{ width: 100%; border-collapse: collapse }}
th, td {{ border-bottom: 0.5pt solid #bbb; padding: 2.5mm 2mm; text-align: left;
  vertical-align: top }}
th {{ width: 38%; font-weight: 600 }} .no {{ color: #a15c00 }}
</style></head><body><h1>Паспорт объекта</h1><table>{rows}</table></body></html>"""
    return bytes(HTML(string=page).write_pdf())
