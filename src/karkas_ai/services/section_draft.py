"""A draft of a section made by the ИИ-ГИП: edits of the table of points, taken as a return.

The ИИ-ГИП names the rows it would change, add or take out (the tool `edit` of `ai_tools`).
Code lays those rows over the table and reads the result exactly as it reads a table a
person returned (`section_return`): what the reader refuses is refused here too, and the
table itself is never touched. A kept draft waits for the ГИП beside the returns of people.
An assignment that drafts a part is also told the walls where the parts meet (`walls`).
"""

from __future__ import annotations

import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from karkas_ai.services import base_plan, clashes, plumbing, section_files, section_return, sections
from karkas_ai.services.section_files import COLUMNS, Row, SectionFileError
from karkas_ai.services.sections import RoomTable, Section

BY = "ИИ-ГИП"
_GIVEN = [c for c, _ in COLUMNS if c not in ("x", "y")]  # the place is its ties, never x and y
_OPENING = {"window": "окно", "door": "дверь"}
_MAX_WALLS = 16000


class SectionDraftError(ValueError):
    """The rows cannot be laid over the table; the message says why, for the one who asked."""


@dataclass(frozen=True)
class Trial:
    """The rows tried on the table: nothing is kept yet."""

    words: str  # what the edit is for, in a line
    table: str  # the whole table as the specialist would return it
    says: dict[str, Any]  # the difference, as for any return
    faults: list[str]  # what to put right before a person sees it
    base: str = ""  # the table it was laid over, as it stood then


def part(key: str) -> Section:
    found = next((p for p in sections.PARTS if p.key == key), None)
    if not isinstance(found, Section):
        raise SectionDraftError(f"У раздела «{key}» нет таблицы точек.")
    return found


def by(task_id: int) -> str:
    return f"{BY} (черновик, поручение № {task_id})"


# --- what the ИИ-ГИП is told


def _standing(repo_root: Path, section: Section | RoomTable) -> list[str]:
    return [c.text for c in clashes.find(repo_root) if section.name in c.parts]


def _span(room: dict[str, Any], side: str) -> float:
    x0, y0, x1, y1 = map(float, room["rect"])
    return x1 - x0 if side in ("север", "юг") else y1 - y0


def _openings(plan: dict[str, Any], room: dict[str, Any], side: str) -> list[str]:
    x0, y0, x1, y1 = room["rect"]
    out = []
    for wall in plan.get("walls", []):
        for o in wall["openings"]:
            a0, b0, a1, b1 = o["rect"]
            if side in ("север", "юг"):
                at = y1 if side == "север" else y0
                if not b0 - 1 <= at <= b1 + 1:
                    continue
                start, end = max(a0, x0) - x0, min(a1, x1) - x0
            else:
                at = x0 if side == "запад" else x1
                if not a0 - 1 <= at <= a1 + 1:
                    continue
                start, end = y1 - min(b1, y1), y1 - max(b0, y0)
            if end > start:
                what = _OPENING.get(str(o.get("kind")), "проём")
                top = o["sill"] + o["height"]
                out.append(
                    f"{what} вдоль {start:.0f}–{end:.0f}, по высоте {o['sill']:.0f}–{top:.0f}"
                )
    return out


def walls(repo_root: Path, section: Section) -> str:
    """The walls of the rooms where the section meets another part: what stands on each."""
    standing = _standing(repo_root, section)
    plan = base_plan.load(repo_root)
    rooms = [r for r in plan["rooms"] if any(str(r["name"]) in text for text in standing)]
    own = section_files.parse_csv((repo_root / section.table).read_text(encoding="utf-8"))
    names = {k: str(v.get("name", k)) for k, v in section.catalog().items()}
    water = sections.WATER
    pipes = (
        section_files.parse_csv((repo_root / water.table).read_text(encoding="utf-8"))
        if section is not water and (repo_root / water.table).is_file()
        else []
    )
    count = plumbing.of_table(plan, pipes) if pipes else None
    fixtures = plumbing.catalog()
    rule = clashes.rules()
    out = []
    for room in rooms:
        for side in ("север", "юг", "запад", "восток"):
            lines = [f"### {room['name']}, стена «{side}», длина {_span(room, side):.0f}"]
            lines += [f"- {o}" for o in _openings(plan, room, side)]
            for r in own:
                if r.room == room["name"] and r.place == side:
                    lines.append(
                        f"- № {r.number} {names.get(r.key, r.key)} ({r.key}): вдоль {r.along}, "
                        f"высота {r.height}" + (f"; {r.note}" if r.note else "")
                    )
            for f in pipes:
                if f.room != room["name"] or f.place != side or count is None:
                    continue
                half = plumbing.length_of(count, f) / 2
                low = rule["behind_bottom_mm"].get(f.key, 0)
                top = rule["behind_top_mm"].get(f.key)
                covers = f", закрывает стену по высоте {low}–{top}" if top else ""
                lines.append(
                    f"- {water.name}, № {f.number} {fixtures[f.key]['name']} ({f.key}): "
                    f"занимает вдоль {f.along - half:.0f}–{f.along + half:.0f}{covers}"
                )
            if count is not None:
                for end in plumbing.outlets(count):
                    if end.room == room["name"] and end.side == side:
                        lines.append(
                            f"- {water.name}, вывод {end.number}{end.letter}: вдоль {end.along}, "
                            f"высота {end.height}"
                        )
            if len(lines) > 1:
                out.append("\n".join(lines))
    checks = (
        "## По каким расстояниям портал считает пересечение\n"
        f"- точка и вывод трубы на одной стене ближе {rule['same_place_mm']} мм и по длине "
        "стены, и по высоте;\n"
        "- розетка, выключатель или вывод кабеля за прибором: в пределах его длины и той "
        "высоты, которую он закрывает;\n"
        f"- розетка или выключатель без защиты от брызг ближе {rule['splash_mm']} мм от края "
        "мойки, раковины, ванны или душа;\n"
        "- точка в проёме окна или двери, по месту и по высоте."
    )
    found = "\n".join(f"- {text}" for text in standing) or "- пересечений нет"
    told = "\n\n".join(out)[:_MAX_WALLS]
    return (
        f"## Пересечения раздела «{section.name}», записанные сейчас\n{found}\n\n{checks}\n\n"
        f"## Стены, где есть пересечения (миллиметры)\n{told}"
    )


# --- what code takes from the answer


def _laid(now: list[Row], edits: list[dict[str, str]], gone: tuple[int, ...] = ()) -> str:
    """The table as it stands with the edited rows in place; a new row has no number.

    A row named in `gone` is left out, as in a table a person returned without it.
    """
    kept = {r.number: r for r in now}
    missing = [n for n in gone if n not in kept]
    if missing:
        raise SectionDraftError(f"Точки № {missing[0]} в таблице нет: убирать нечего.")
    head = ";".join(c for c, _ in COLUMNS)
    lines = {r.number: section_files.rows_csv([r]).splitlines()[1] for r in now}
    fresh = []
    for number in gone:
        del lines[number]
    for edit in edits:
        number = int(edit["номер"]) if str(edit.get("номер", "")).isdigit() else 0
        if number in gone:
            raise SectionDraftError(f"Точка № {number} и меняется, и убирается: оставьте одно.")
        if number and number not in kept:
            raise SectionDraftError(f"Точки № {number} в таблице нет: новую дайте без номера.")
        was = kept.get(number)
        # an empty cell of a point that exists is «as it is»: a draft never clears a cell
        cells = [
            edit[c] if edit.get(c) or (was is None and c in edit) else str(getattr(was, f, 0))
            for c, f in COLUMNS
        ]
        if number:
            lines[number] = ";".join(cells)
        else:
            fresh.append(";".join(cells))
    return "\n".join([head, *(lines[n] for n in sorted(lines)), *fresh]) + "\n"


def _file(section: Section, mark: str = "") -> str:
    """A kept draft's file names the version of the table it was made from: written in
    later, it changes only its own rows, whatever was added to the table meanwhile."""
    return f"{section.standard.code}_точки_черновик{'_' + mark if mark else ''}.csv"


def try_rows(
    repo_root: Path,
    section: Section,
    edits: list[dict[str, str]],
    gone: tuple[int, ...] = (),
    words: str = "",
) -> Trial:
    """Lay the rows over the table as it stands and read the result as a returned table;
    nothing is kept. `gone` are the numbers of the points to take out."""
    unknown = sorted({k for edit in edits for k in edit} - set(_GIVEN))
    if unknown:
        raise SectionDraftError(
            f"В строке есть ячейки, которых нет в таблице: {', '.join(unknown)}. "
            f"Столбцы таблицы: {', '.join(_GIVEN)}."
        )
    base = (repo_root / section.table).read_text(encoding="utf-8")
    now = section_files.parse_csv(base)
    table = _laid(now, [{c: str(e.get(c, "")).strip() for c in _GIVEN} for e in edits], gone)
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / _file(section)
        path.write_text(table, encoding="utf-8")
        try:
            _, says = section_return._compare_files(repo_root, [path], False, section)
        except SectionFileError as exc:
            raise SectionDraftError(str(exc)) from exc
    if not (says["changed"] or says["new"] or says["removed"]):
        refused = "; ".join(says["refused"]) or "строки те же, что в таблице"
        raise SectionDraftError(f"Ни одна правка не принята: {refused}.")
    faults = [f"Не принято: {x}" for x in says["refused"]]
    faults += [f"Правка приносит новое пересечение: {x}" for x in says["clashes"]]
    return Trial(words, table, says, faults, base)


def keep(
    repo_root: Path,
    section: Section,
    trial: Trial,
    task_id: int = 0,
    name: str = "",
    replaces: bool = False,
) -> dict[str, Any]:
    """Take the draft as a return; the table is not touched. An earlier draft of the same
    assignment nobody decided on gives way to it; a draft made under a `name` of its own
    stands beside the earlier ones unless it `replaces` them."""
    replaces = name == "" or replaces
    name = name or by(task_id)
    for record in section_return.listing(repo_root, section) if replaces else []:
        if record["by"] == name and not record["applied"] and not record.get("dismissed"):
            section_return.dismiss(repo_root, int(record["number"]), f"{BY}: есть новый черновик")
    mark = section_return.taken(repo_root, section, trial.base) if trial.base else ""
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / _file(section, mark)
        path.write_text(trial.table, encoding="utf-8")
        return section_return.receive(repo_root, [path], name, section)


def outcome(repo_root: Path, section: Section | RoomTable, record: dict[str, Any]) -> str:
    """What became of the draft, in words for the one who decides."""
    before = _standing(repo_root, section)
    says = record["difference"]
    gone = set(says.get("cleared") or [])
    left = [text for text in before if text not in gone]
    lines = [
        f"Черновик принят как возврат № {record['number']} и ждёт решения ГИП: «Модель» → "
        "«Файлы для работы». Таблица раздела не изменена.",
        f"Изменено точек: {len(says['changed'])}, новых: {len(says['new'])}.",
        f"Пересечений раздела сейчас {len(before)}; с этой правкой уйдёт "
        f"{len(before) - len(left)}, останется {len(left)}.",
    ]
    lines += [f"- остаётся: {text}" for text in left]
    lines += [f"- в материалах: {text}" for text in says.get("effect", [])[:6]]
    lines += [f"- новое пересечение: {text}" for text in says["clashes"]]
    lines += [f"- портал не принял: {text}" for text in says["refused"]]
    return "\n".join(lines)


__all__ = [
    "BY",
    "SectionDraftError",
    "Trial",
    "by",
    "keep",
    "outcome",
    "part",
    "try_rows",
    "walls",
]
