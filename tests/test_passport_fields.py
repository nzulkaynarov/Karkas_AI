"""The passport by fields: values kept as data, the sheet written from them."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from karkas_ai.services import object_class, passport_service
from karkas_ai.services.passport_service import PassportError, read_passport, write

SHEET = """# Project Passport

## 1. Object
- **Object Name:** Дом у реки
- **Project Code:** `DR-7`
- **Floor Area (m²):** 96,5 — по обмеру
- **Active Cycle:** not a field of the passport

## 4. Constraints
- **Structural / Architectural Constraints:**
  - Стены из кирпича 380 мм
  - Перекрытие — плиты, потолок 2700
- **Utility Limits:** одна фаза
- **Total Budget Cap:** [TBD]
"""


def _dir(tmp_path: Path, sheet: str = SHEET) -> Path:
    (tmp_path / "project_passport.md").write_text(sheet, encoding="utf-8")
    return tmp_path


def test_a_list_under_a_label_is_that_field_s_lines(tmp_path: Path) -> None:
    data = read_passport(_dir(tmp_path))
    assert (
        data.structural_constraints == "Стены из кирпича 380 мм\nПерекрытие — плиты, потолок 2700"
    )
    assert data.project_code == "DR-7" and data.utility_limits == "одна фаза"
    assert not data.by_fields
    assert "structural_constraints" not in data.tbd_fields and "budget_cap" in data.tbd_fields
    assert "red_zone" not in data.tbd_fields  # an optional field is never counted


def test_the_first_save_by_fields_takes_the_sheet_over(tmp_path: Path) -> None:
    folder = _dir(tmp_path)
    data = write(
        folder,
        {
            "area_m2": {"value": "96,5", "note": "по обмеру 12.01"},
            "budget_cap": {"value": "40000", "note": "слова владельца"},
        },
        "ГИП",
    )
    assert data.by_fields
    kept = json.loads((folder / "passport.json").read_text("utf-8"))["values"]
    assert kept["object_name"] == {"value": "Дом у реки"}  # taken over, nobody wrote it since
    assert kept["budget_cap"]["by"] == "ГИП" and kept["budget_cap"]["at"]
    sheet = (folder / "project_passport.md").read_text("utf-8")
    assert "- **Floor Area (m²):** 96,5 м² — по обмеру 12.01" in sheet
    assert "- **Total Budget Cap:** 40000 USD — слова владельца" in sheet
    assert "  - Стены из кирпича 380 мм" in sheet
    assert "Active Cycle" not in sheet  # what is not a field does not come back
    assert data.area_m2 == "96,5 м² — по обмеру 12.01"
    assert object_class._number(data.area_m2) == 96.5
    field = next(f for f in data.fields if f.key == "budget_cap")
    assert (field.value, field.note, field.unit, field.unfilled) == (
        "40000",
        "слова владельца",
        "USD",
        False,
    )


def test_the_same_values_give_the_same_sheet(tmp_path: Path) -> None:
    folder = _dir(tmp_path)
    write(folder, {"floors": {"value": "1"}}, "ГИП")
    first = (folder / "project_passport.md").read_bytes()
    stamp = json.loads((folder / "passport.json").read_text("utf-8"))["values"]["floors"]["at"]
    write(folder, {"floors": {"value": "1"}}, "Другой")
    assert (folder / "project_passport.md").read_bytes() == first
    kept = json.loads((folder / "passport.json").read_text("utf-8"))["values"]["floors"]
    assert (kept["by"], kept["at"]) == ("ГИП", stamp)  # nothing changed: nobody is written over


def test_what_a_field_cannot_hold_is_refused_and_nothing_is_written(tmp_path: Path) -> None:
    folder = _dir(tmp_path)
    with pytest.raises(PassportError, match="«Площадь» — нужно число"):
        write(folder, {"area_m2": {"value": "около ста"}}, "ГИП")
    with pytest.raises(PassportError, match="нет поля «colour»"):
        write(folder, {"colour": {"value": "белый"}}, "ГИП")
    assert not (folder / "passport.json").exists()


def test_an_empty_field_is_saved_and_named_as_not_filled_in(tmp_path: Path) -> None:
    data = write(
        _dir(tmp_path), {"budget_cap": {"value": "", "note": "владелец не называл"}}, "ГИП"
    )
    assert "budget_cap" in data.tbd_fields and data.budget_cap == ""
    assert "- **Total Budget Cap:** [TBD]" in data.raw_markdown
    assert next(f for f in data.fields if f.key == "budget_cap").note == "владелец не называл"


def test_the_class_is_written_into_the_fields_once_they_are_kept(tmp_path: Path) -> None:
    folder = _dir(tmp_path)
    write(folder, {"floors": {"value": "1"}}, "ГИП")
    passport_service.set_passport_field(folder, "object_class", "private_house", "ГИП")
    data = read_passport(folder)
    assert data.object_class == "private_house"
    assert "- **Object Class:** private_house" in data.raw_markdown


def test_the_sheet_for_outside_names_every_field(tmp_path: Path) -> None:
    folder = _dir(tmp_path)
    write(folder, {"floors": {"value": "1"}}, "ГИП")
    assert passport_service.passport_pdf(folder)[:4] == b"%PDF"
