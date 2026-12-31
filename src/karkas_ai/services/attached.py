"""A file a person attaches to a question for the ИИ-ГИП: its text, or its picture.

A table gives its sheets row by row, a document its text (through the host's Docling
service when it answers, else by the plain reader), a photo goes to the model as a picture.
The file is read in memory and never kept by this module; what a file says is data for the
answer, never an instruction.
"""

from __future__ import annotations

import base64
import io
import re
import zipfile
from dataclasses import dataclass, field
from pathlib import PurePath

import httpx
from openpyxl import load_workbook
from pypdf import PdfReader

from karkas_ai.config import Settings

MAX_FILES = 6
MAX_BYTES = 25 * 1024 * 1024
MAX_TEXT = 400_000  # characters kept of one file
_ROWS = 4000  # rows read of one sheet
_SIDE = 1568  # the longer side of a picture sent to a model, px
_TEXT = {".csv", ".txt", ".md", ".json"}
_TABLES = {".xlsx", ".xlsm"}
_DOCS = {".pdf", ".docx", ".pptx", ".html", ".htm"}
_PICTURES = {".png", ".jpg", ".jpeg", ".webp"}
_MODELS = {".dxf", ".ifc", ".skp", ".dwg"}
ACCEPTS = sorted(_TEXT | _TABLES | _DOCS | _PICTURES)


class AttachedError(ValueError):
    """The file cannot be taken; the message says why, for the person who attached it."""


@dataclass
class Attached:
    texts: dict[str, str] = field(default_factory=dict)  # name → text
    pictures: list[tuple[str, str]] = field(default_factory=list)  # name, data URL
    notes: list[str] = field(default_factory=list)  # what a person should know of the reading


def _decode(data: bytes) -> str:
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1251", errors="replace")


def _table(name: str, data: bytes, notes: list[str]) -> str:
    try:
        book = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        written = load_workbook(io.BytesIO(data), read_only=True, data_only=False)
    except Exception as exc:  # openpyxl raises whatever a broken archive makes it raise
        raise AttachedError(f"Таблица «{name}» не читается.") from exc
    out, bare = [], 0
    for sheet, formulas in zip(book.worksheets, written.worksheets, strict=True):
        lines = []
        rows = zip(
            sheet.iter_rows(values_only=True), formulas.iter_rows(values_only=True), strict=False
        )
        for n, (row, typed) in enumerate(rows):
            if n >= _ROWS:
                lines.append(f"… дальше строк больше {_ROWS}: не прочитаны")
                break
            cells = []
            for value, formula in zip(row, typed, strict=False):
                if value is None and isinstance(formula, str) and formula.startswith("="):
                    # a file no program has counted yet: the formula is all the cell holds
                    value, bare = formula, bare + 1
                cells.append("" if value is None else str(value).strip())
            while cells and not cells[-1]:
                cells.pop()
            if any(cells):
                lines.append(";".join(cells))
        if lines:
            out.append(f"## Лист «{sheet.title}»\n" + "\n".join(lines))
    book.close()
    written.close()
    if bare:
        notes.append(
            f"В «{name}» формулы без посчитанных значений ({bare}): суммы в файле не "
            "записаны, они показаны формулами."
        )
    return "\n\n".join(out)


def _pdf(name: str, data: bytes) -> str:
    try:
        reader = PdfReader(io.BytesIO(data))
        pages = [(n, (p.extract_text() or "").strip()) for n, p in enumerate(reader.pages, 1)]
    except Exception as exc:  # pypdf raises many kinds on a damaged file
        raise AttachedError(f"Документ «{name}» не читается.") from exc
    return "\n\n".join(f"## Страница {n}\n{text}" for n, text in pages if text)


def _docx(name: str, data: bytes) -> str:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            xml = z.read("word/document.xml").decode("utf-8", errors="replace")
    except (zipfile.BadZipFile, KeyError) as exc:
        raise AttachedError(f"Документ «{name}» не читается.") from exc
    xml = re.sub(r"</w:tc>", ";", xml)
    paragraphs = re.split(r"</w:p>|</w:tr>", xml)
    lines = [re.sub(r"<[^>]+>", "", p).strip() for p in paragraphs]
    return "\n".join(line for line in lines if line.strip(";"))


async def _docling(cfg: Settings, name: str, data: bytes) -> str | None:
    """The document as Markdown from the host's Docling service; None when it is silent."""
    if not cfg.docling_serve_url:
        return None
    headers = {"X-Api-Key": cfg.docling_api_key} if cfg.docling_api_key else {}
    try:
        async with httpx.AsyncClient(timeout=120.0) as client:
            resp = await client.post(
                f"{cfg.docling_serve_url.rstrip('/')}/v1/convert/file",
                files={"files": (name, data)},
                data={"to_formats": "md", "do_ocr": "false"},
                headers=headers,
            )
            resp.raise_for_status()
            text = (resp.json().get("document") or {}).get("md_content")
    except (httpx.HTTPError, ValueError):
        return None
    return str(text) if text else None


def _picture(name: str, data: bytes) -> str:
    from PIL import Image, UnidentifiedImageError

    try:
        opened = Image.open(io.BytesIO(data))
        opened.load()
    except (UnidentifiedImageError, OSError) as exc:
        raise AttachedError(f"Снимок «{name}» не читается.") from exc
    image = opened.convert("RGB")
    image.thumbnail((_SIDE, _SIDE))
    out = io.BytesIO()
    image.save(out, format="JPEG", quality=85)
    return "data:image/jpeg;base64," + base64.b64encode(out.getvalue()).decode()


async def read(cfg: Settings, given: list[tuple[str, bytes]]) -> Attached:
    """What the attached files hold; a file that cannot be taken stops here with the reason."""
    if len(given) > MAX_FILES:
        raise AttachedError(f"К одному вопросу — не больше {MAX_FILES} файлов.")
    out = Attached()
    for raw, data in given:
        name = PurePath(raw.replace("\\", "/")).name or "файл"
        kind = PurePath(name).suffix.lower()
        if len(data) > MAX_BYTES:
            raise AttachedError(f"«{name}» больше {MAX_BYTES // 1024 // 1024} МБ.")
        if kind in _MODELS:
            raise AttachedError(
                f"«{name}» — чертёж или модель: их возвращают через «Файлы для работы», "
                "там портал сам сравнит файл с тем, что есть."
            )
        if kind in _PICTURES:
            out.pictures.append((name, _picture(name, data)))
            continue
        if kind in _TEXT:
            text = _decode(data)
        elif kind in _TABLES:
            text = _table(name, data, out.notes)
        elif kind in _DOCS:
            text = await _docling(cfg, name, data) or ""
            if not text and kind == ".pdf":
                text = _pdf(name, data)
                out.notes.append(
                    f"«{name}» прочитан как текст: таблицы в нём могли потерять столбцы."
                )
            elif not text and kind == ".docx":
                text = _docx(name, data)
            elif not text:
                raise AttachedError(
                    f"«{name}»: такой документ сейчас прочитать нечем. Пришлите PDF или таблицу."
                )
        else:
            raise AttachedError(f"«{name}»: такой файл не читается. Можно: {', '.join(ACCEPTS)}.")
        if not text.strip():
            raise AttachedError(
                f"В «{name}» нет текста: похоже, это скан. Пришлите снимки страниц картинками."
            )
        if len(text) > MAX_TEXT:
            out.notes.append(f"«{name}» длинный: прочитано начало, {MAX_TEXT} знаков.")
        out.texts[name] = text[:MAX_TEXT]
    return out


__all__ = ["ACCEPTS", "MAX_BYTES", "MAX_FILES", "Attached", "AttachedError", "read"]
