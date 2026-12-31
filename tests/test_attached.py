"""A file attached to a question for the ИИ-ГИП: its text, or its picture."""

from __future__ import annotations

import asyncio
import base64
import io
from pathlib import Path

import pytest
from openpyxl import Workbook
from PIL import Image

from karkas_ai.config import Settings
from karkas_ai.services import attached


def _read(
    tmp_path: Path, *given: tuple[str, bytes], hear: attached.Hear | None = None
) -> attached.Attached:
    cfg = Settings(repo_root=tmp_path, docling_serve_url="")
    return asyncio.run(attached.read(cfg, list(given), hear))


def _pdf(pages: int, words: str = "") -> bytes:
    """A PDF of blank pages, or of pages that say `words`."""
    out = io.BytesIO()
    if words:
        from weasyprint import HTML

        HTML(string="".join(f"<p style='page-break-after:always'>{words}</p>" * pages)).write_pdf(
            out
        )
    else:
        sheets = [Image.new("RGB", (200, 280), "white") for _ in range(pages)]
        sheets[0].save(out, format="PDF", save_all=True, append_images=sheets[1:])
    return out.getvalue()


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


def test_a_phone_photo_of_any_kind_is_turned_the_way_it_was_seen(tmp_path: Path) -> None:
    from pillow_heif import register_heif_opener

    register_heif_opener()
    held = Image.new("RGB", (400, 200), "white")
    exif = held.getexif()
    exif[0x0112] = 6  # the phone was held upright: the picture is stored on its side
    sent = io.BytesIO()
    held.save(sent, format="JPEG", exif=exif)
    ((_, url),) = _read(tmp_path, ("шильдик.jpg", sent.getvalue())).pictures
    assert Image.open(io.BytesIO(base64.b64decode(url.split(",", 1)[1]))).size == (200, 400)
    # what an iPhone keeps its photos in (it turns the picture by itself)
    sent = io.BytesIO()
    held.save(sent, format="HEIF")
    ((name, url),) = _read(tmp_path, ("шильдик.heic", sent.getvalue())).pictures
    assert name == "шильдик.heic" and url.startswith("data:image/jpeg;base64,")


def test_a_short_pdf_goes_as_its_pages_and_a_long_scan_says_what_to_send(tmp_path: Path) -> None:
    got = _read(tmp_path, ("паспорт.pdf", _pdf(2)), ("цены.pdf", _pdf(1, "Кабель 1,62")))
    assert [name for name, _ in got.papers] == ["паспорт.pdf", "цены.pdf"] and not got.texts
    assert all(url.startswith("data:application/pdf;base64,") for _, url in got.papers)
    assert got.notes == ["В «паспорт.pdf» нет текста: страницы прочитаны как снимки."]
    with pytest.raises(attached.AttachedError, match="страниц в нём больше 12"):
        _read(tmp_path, ("альбом.pdf", _pdf(13)))
    # a long document with text is read as text, as before
    long = _read(tmp_path, ("договор.pdf", _pdf(13, "Срок 30 дней")))
    assert "Срок 30 дней" in long.texts["договор.pdf"] and not long.papers


def test_a_voice_recording_gives_what_was_heard_and_a_video_is_refused(tmp_path: Path) -> None:
    asked: list[tuple[str, str]] = []

    async def hear(name: str, data: bytes, kind: str) -> str:
        asked.append((name, kind))
        if data == b"silence":
            raise attached.heard.HeardError("На записи не слышно речи.")
        return "Добавь розетку в детской"

    got = _read(tmp_path, ("голос.ogg", b"speech"), hear=hear)
    assert asked == [("голос.ogg", ".ogg")]
    assert got.texts["голос.ogg"].endswith("Добавь розетку в детской")
    assert "могли распознаться неточно" in got.texts["голос.ogg"]
    assert got.notes == ["На записи «голос.ogg» услышано: «Добавь розетку в детской»"]
    for given, why, ears in (
        (("тихо.m4a", b"silence"), "не слышно речи", hear),
        (("голос.mp3", b"speech"), "расшифровать нечем", None),
        (("обход.mp4", b"film"), "видео", hear),
    ):
        with pytest.raises(attached.AttachedError, match=why):
            _read(tmp_path, given, hear=ears)
