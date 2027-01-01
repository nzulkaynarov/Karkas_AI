"""The album of a release in one PDF: for the client, and for a contractor.

Both are made from the files a release keeps (`services/release.py`), so an album shows
what the ГИП approved and not what the object has become since. The client's album: the
views, the plan of the house with the rooms and their areas, the finishes, the estimate
by packages, and the text about the project where a person admitted one written over this
release. A contractor's album: the sheets of their package and nothing else, each
already carrying its version and code.
"""

from __future__ import annotations

import base64
import csv
import io
import json
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

from pypdf import PdfReader, PdfWriter

from karkas_ai.services import release
from karkas_ai.services.electrical_sheets import _e, _label
from karkas_ai.services.plumbing_sheets import CSS, _house, _n, _svg, plan_scale
from karkas_ai.services.plumbing_sheets import _table as table
from karkas_ai.services.release import ReleaseError

PLAN = "02_WORK_IN_PROGRESS/D01_Architecture_Layout/base_plan.json"
BUDGET = "04_BUDGET_AND_PROCUREMENT/budget_summary.json"
FINISHES = "02_WORK_IN_PROGRESS/D05_Visuals_Landscape/room_finishes.csv"
_STYLE = """
.cover { padding-top: 70mm }
.cover h1 { font-size: 30pt; margin: 0 0 4mm }
.cover p { font-size: 12pt; margin: 0 0 2mm; max-width: none }
.shot { width: 100%; max-height: 235mm; object-fit: contain }
.total td { font-weight: bold; border-top: .5mm solid #1b1a17 }
.words { max-width: 175mm }
.words p, .words li { font-size: 11pt; line-height: 1.45; margin: 0 0 3mm; max-width: none }
.words h2 { font-size: 12pt; margin: 5mm 0 2mm }
.words .by { font-size: 8.5pt; color: #55524b; margin-top: 8mm }
"""
_MARKS = re.compile(r"\*\*|__|`")
_ITEM = re.compile(r"^\s*(?:[-•*]|\d+[.)])\s+")
# what the ИИ-ГИП adds for the one who admits the text, not for the one who reads the album
_DRAFT = re.compile(r"^\s*Черновик ИИ-ГИП[^\n]*\n+")
_FOR_GIP = re.compile(r"\n\s*Для (?:сведения )?ГИПа?\s*:.*\Z", re.S)
_SOURCE = re.compile(
    r"\s*\((?=[^()]*(?:\b[0-9a-f]{8}\b|Последний выпуск|Задания объекта|Паспорт объекта))[^()]*\)"
)


def _heading(lines: list[str]) -> bool:
    """A short first line with no full stop, over other lines or alone: the title of a part."""
    first = lines[0]
    return first.startswith("#") or (len(first) <= 70 and first[-1] not in ".:;,!?…")


def _words(text: str) -> str:
    """A text written in plain lines as paragraphs, lists and headings.

    Left out: the line that calls it a draft, the marks of sources and versions, the list of
    sources and everything after «Для ГИП:».
    """
    text = _SOURCE.sub("", _FOR_GIP.sub("", _DRAFT.sub("", _MARKS.sub("", text).strip() + "\n")))
    out = []
    for block in re.split(r"\n\s*\n", text.strip()):
        lines = [line.strip() for line in block.splitlines() if line.strip()]
        if not lines or lines[0].lower().startswith("источники"):
            continue
        if not _ITEM.match(lines[0]) and _heading(lines):
            out.append(f"<h2>{_e(lines.pop(0).lstrip('# '))}</h2>")
        while lines:
            if _ITEM.match(lines[0]):
                items = []
                while lines and _ITEM.match(lines[0]):
                    items.append(f"<li>{_e(_ITEM.sub('', lines.pop(0)))}</li>")
                out.append(f"<ul>{''.join(items)}</ul>")
            else:
                plain = []
                while lines and not _ITEM.match(lines[0]):
                    plain.append(lines.pop(0))
                out.append(f"<p>{_e(' '.join(plain))}</p>")
    return "".join(out)


def _kept(repo_root: Path, record: dict[str, Any], path: str) -> Path | None:
    if path not in {f["path"] for f in record["files"]}:
        return None
    return release.file_of(repo_root, int(record["number"]), path)


def _plan(plan: dict[str, Any]) -> str:
    k = 0.02
    walls, at, wide, high = _house(plan, k)
    out = [walls]
    for room in plan["rooms"]:
        x, y = at(*room["label"])
        out.append(_label(x, y, f"{room['number']}. {room['name']}", 2.7, "#1b1a17", bold=True))
        out.append(_label(x, y + 3.6, f"{_n(room['area_m2'])} м²", 2.6, "#55524b"))
    return _svg("".join(out), wide, high)


def _money(value: object) -> str:
    return f"{float(value or 0):,.0f}".replace(",", " ")  # type: ignore[arg-type]


def client_html(
    repo_root: Path, number: int, accuracy: str = "", words: dict[str, Any] | None = None
) -> str:
    """The client's album; `words` is the admitted text about the project and who admitted it."""
    record = release.load(repo_root, number)
    plan_file = _kept(repo_root, record, PLAN)
    if plan_file is None:
        raise ReleaseError(f"В выпуске {number} нет плана дома.")
    plan = json.loads(plan_file.read_text(encoding="utf-8"))
    budget_file = _kept(repo_root, record, BUDGET)
    budget = json.loads(budget_file.read_text(encoding="utf-8")) if budget_file else {}
    name = str(budget.get("object_name") or "Объект")
    made = ".".join(reversed(str(record["at"])[:10].split("-")))
    foot = f"{name} · выпуск {number} от {made}"
    count = 0

    def sheet(title: str, body: str, sub: str = "") -> str:
        nonlocal count
        count += 1
        return (
            f"<section><h1>{count}. {_e(title)}</h1>"
            f'<p class="sub">{_e(foot)}{_e(sub)}</p>{body}</section>'
        )

    pages = [
        '<section class="cover">'
        f"<h1>{_e(name)}</h1><p>Альбом для заказчика</p>"
        f"<p>Выпуск {number} от {made}. Допустил: {_e(record['by'])}.</p>"
        + (f"<p>{_e(record['note'])}</p>" if record["note"] else "")
        + "</section>"
    ]
    if words and words.get("text"):
        by = f"Текст подготовил ИИ-ГИП по данным выпуска, допустил: {words.get('by') or '—'}."
        pages.append(
            sheet(
                "О проекте",
                f'<div class="words">{_words(words["text"])}<p class="by">{_e(by)}</p></div>',
            )
        )
    for f in record["files"]:
        if f["group"] == "Виды" and f["path"].endswith(".png") and "/renders/" in f["path"]:
            data = base64.b64encode((_kept(repo_root, record, f["path"]) or Path()).read_bytes())
            pages.append(
                sheet("Вид", f'<img class="shot" src="data:image/png;base64,{data.decode()}"/>')
            )
    rooms = sorted(plan["rooms"], key=lambda r: int(r["number"]))
    finishes: dict[str, dict[str, str]] = {}
    kept = _kept(repo_root, record, FINISHES)
    if kept is not None:
        for line in csv.DictReader(io.StringIO(kept.read_text(encoding="utf-8")), delimiter=";"):
            finishes[str(line.get("помещение", "")).strip()] = line
    listed = []
    for r in rooms:
        chosen = finishes.get(str(r["name"]), {})
        surfaces = [chosen.get(k) or "не выбрано" for k in ("пол", "стены", "потолок")]
        listed.append([r["number"], r["name"], _n(r["area_m2"]), *surfaces])
    total = _n(round(sum(float(r["area_m2"]) for r in rooms), 1))
    pages.append(
        sheet(
            "План дома и помещения",
            f'<div class="side"><div>{_plan(plan)}</div><div class="small">'
            + table(["№", "Помещение", "Площадь, м²", "Пол", "Стены", "Потолок"], listed, {0, 2})
            + f"<p>Всего в чистоте: {total} м².</p></div></div>",
            f" · север вверху, 1:{plan_scale(plan)}",
        )
    )
    packages = [
        [p.get("title") or p.get("pkg"), p.get("version", ""), _money(p.get("total_usd"))]
        for p in budget.get("packages", [])
    ]
    if packages:
        reserve = f"Запас {budget.get('contingency_pct', 0)} %"
        packages += [
            ["Итого по пакетам", "", _money(budget.get("subtotal_usd"))],
            [reserve, "", _money(budget.get("reserve_usd"))],
            ["Всего с запасом", "", _money(budget.get("grand_total_usd"))],
        ]
        note = (
            f"<p>Точность оценки: {_e(accuracy)}.</p>" if accuracy else ""
        ) + "<p>Цены — ориентировочные, до предложений подрядчиков.</p>"
        pages.append(
            sheet(
                "Смета по пакетам работ",
                '<div class="small">'
                + table(["Пакет работ", "Версия", "Сумма, USD"], packages, {2})
                + f"</div>{note}",
            )
        )
    return f'<!doctype html><meta charset="utf-8"><style>{CSS}{_STYLE}</style>{"".join(pages)}'


def client_pdf(
    repo_root: Path, number: int, accuracy: str = "", words: dict[str, Any] | None = None
) -> bytes:
    from weasyprint import HTML

    return bytes(HTML(string=client_html(repo_root, number, accuracy, words)).write_pdf())


def client_name(words: dict[str, Any] | None) -> str:
    """The kept file of the client's album: another text admitted later is another file."""
    return f"client-{words['task']}-{words['version']}" if words else "client"


def kept_pdf(repo_root: Path, number: int, name: str, make: Callable[[], bytes]) -> Path:
    """An album of a release is made once and kept beside it: the release does not change."""
    folder = release.file_of(repo_root, number, PLAN).parents[3] / "albums"
    path = folder / f"{name}.pdf"
    if not path.is_file():
        folder.mkdir(parents=True, exist_ok=True)
        path.write_bytes(make())
    return path


def contractor_pdf(repo_root: Path, number: int, pkg: str) -> bytes:
    """The sheets of one package of the release in one file, in their order."""
    record = release.load(repo_root, number)
    sheets = [f["path"] for f in record["files"] if f["group"] == "Пакеты"]
    paths = sorted(p for p in sheets if Path(p).parent.name == pkg and p.endswith(".pdf"))
    if not paths:
        raise ReleaseError(f"В выпуске {number} нет листов пакета «{pkg}».")
    out = PdfWriter()
    for path in paths:
        for page in PdfReader(release.file_of(repo_root, number, path)).pages:
            out.add_page(page)
    data = io.BytesIO()
    out.write(data)
    return data.getvalue()
