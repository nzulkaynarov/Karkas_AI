"""A file attached to a question for the ИИ-ГИП: its text, or its picture."""

from __future__ import annotations

import asyncio
import io
from pathlib import Path

import pytest
from openpyxl import Workbook
from PIL import Image

from karkas_ai.config import Settings
from karkas_ai.services import attached


def _read(tmp_path: Path, *given: tuple[str, bytes]) -> attached.Attached:
    cfg = Settings(repo_root=tmp_path, docling_serve_url="")
    return asyncio.run(attached.read(cfg, list(given)))


def test_a_table_gives_its_sheets_and_formulas_nobody_counted(tmp_path: Path) -> None:
    book = Workbook()
    sheet = book.active
    sheet.title = "Смета"
    sheet.append(["Кабель", 10, 1.5, "=B1*C1"])
    out = io.BytesIO()
    book.save(out)
    got = _read(
        tmp_path, ("смета.xlsx", out.getvalue()), ("цены.csv", "а;б\n1;2\n".encode("cp1251"))
    )
    assert got.texts["смета.xlsx"] == "## Лист «Смета»\nКабель;10;1.5;=B1*C1"
    assert got.texts["цены.csv"] == "а;б\n1;2\n"
    assert got.notes == [
        "В «смета.xlsx» формулы без посчитанных значений (1): суммы в файле не записаны, "
        "они показаны формулами."
    ]


def test_a_photo_goes_as_a_picture_and_what_cannot_be_read_says_why(tmp_path: Path) -> None:
    out = io.BytesIO()
    Image.new("RGB", (4000, 1000), "white").save(out, format="PNG")
    got = _read(tmp_path, ("щит.png", out.getvalue()))
    name, url = got.pictures[0]
    assert name == "щит.png" and url.startswith("data:image/jpeg;base64,") and not got.texts
    for given, why in (
        (("план.ifc", b"ISO"), "Файлы для работы"),
        (("архив.zip", b"PK"), "такой файл не читается"),
        (("пусто.txt", b"  "), "нет текста"),
        (("снимок.jpg", b"not a picture"), "не читается"),
    ):
        with pytest.raises(attached.AttachedError, match=why):
            _read(tmp_path, given)
    with pytest.raises(attached.AttachedError, match="не больше 6 файлов"):
        _read(tmp_path, *[(f"{n}.txt", b"x") for n in range(7)])
