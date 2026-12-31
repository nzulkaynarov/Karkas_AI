"""The standing check of the ИИ-ГИП: ten questions answered from the portal's data.

The questions are data (`templates/ai/control_questions.json`). What an answer must name is
counted here by the same code that makes the sheets and the lists of materials, at the
moment the check runs: a question passes when the answer holds those numbers, read the
data it should have read, and, where it was asked for an edit, left a return whose
difference says what was asked. `scripts/ai_control.py` asks them of a running portal.
"""

from __future__ import annotations

import io
import json
import re
from pathlib import Path
from typing import Any

from karkas_ai.services import (
    ai_tools,
    base_plan,
    clashes,
    electrical,
    finishes,
    plumbing,
    release,
    section_cost,
    section_files,
    section_return,
    sections,
)

QUESTIONS = Path("templates/ai/control_questions.json")
#: The numbers a question may ask for (`numbers` in the file), counted by `facts`.
FACTS = (
    "cable_25_m",
    "cable_25_price",
    "first_lot_usd",
    "kitchen_opening_widths",
    "floor_loops",
    "floor_pipe_m",
    "finishes_usd",
    "release_number",
    "budget_usd",
    "clashes",
    "load_kw",
    "load_amps",
)
CABLE = "3×2,5"
ROOM = "Кухня"


def picture(what: str) -> bytes:
    """A photo for a question, drawn here: the face of a device as a phone would take it."""
    from PIL import Image, ImageDraw, ImageFont

    if what != "breaker_c25":
        raise ValueError(f"no such picture: {what}")
    image = Image.new("RGB", (900, 1200), (235, 235, 230))
    draw = ImageDraw.Draw(image)

    def font(size: int) -> Any:
        return ImageFont.load_default(size=size)

    draw.rectangle((250, 150, 650, 1050), fill=(250, 250, 248), outline=(60, 60, 60), width=6)
    for y, size, text in (
        (200, 40, "ABC Electric"),
        (280, 48, "MCB-63N"),
        (380, 110, "C25"),
        (540, 44, "230/400V~"),
        (630, 44, " 6000"),
        (720, 34, "IEC 60898-1"),
    ):
        draw.text((300, y), text, font=font(size), fill=(20, 20, 20))
    draw.rectangle((300, 620, 470, 690), outline=(20, 20, 20), width=4)
    draw.rectangle((390, 820, 510, 980), fill=(40, 90, 160))
    out = io.BytesIO()
    image.rotate(4, expand=True, fillcolor=(235, 235, 230)).save(out, format="JPEG", quality=80)
    return out.getvalue()


def load(repo_root: Path) -> list[dict[str, Any]]:
    return list(json.loads((repo_root / QUESTIONS).read_text(encoding="utf-8"))["questions"])


def _rows(repo_root: Path, section: sections.Section) -> list[section_files.Row]:
    return section_files.parse_csv((repo_root / section.table).read_text(encoding="utf-8"))


def facts(repo_root: Path) -> dict[str, list[float]]:
    """What the answers must name, as the portal counts it now. A fact is a list of numbers:
    one for a sum or a count, several where each must be named (the widths of openings)."""
    plan = base_plan.load(repo_root)
    eo_rows = _rows(repo_root, sections.ELECTRICS)
    bought = section_cost.lines(repo_root, sections.ELECTRICS, plan, eo_rows)
    cable = next(x for x in bought if CABLE in x.name)
    first = min(x.lot for x in bought if x.lot and not x.later)
    load_now = electrical.load(electrical.of_table(plan, eo_rows))
    water = plumbing.of_table(plan, _rows(repo_root, sections.WATER), sections.WATER.said())
    loops = plumbing.loops(water)
    taken = finishes.materials(plan, finishes.read(repo_root))
    room = next(r for r in plan["rooms"] if r["name"] == ROOM)
    widths = [
        float(m)
        for side in ("север", "юг", "запад", "восток")
        for line in ai_tools.wall_openings(plan, room, side)
        for m in re.findall(r"шириной (\d+)", line)
    ]
    made = release.listing(repo_root)
    budget = json.loads(
        (repo_root / "04_BUDGET_AND_PROCUREMENT" / "budget_summary.json").read_text("utf-8")
    )
    return {
        "cable_25_m": [cable.quantity],
        "cable_25_price": [float(cable.price or 0)],
        "first_lot_usd": [round(sum(x.total for x in bought if x.lot == first), 2)],
        "kitchen_opening_widths": widths,
        "floor_loops": [float(len(loops))],
        "floor_pipe_m": [round(sum(x.length_m for x in loops), 1)],
        "finishes_usd": [round(sum(t.qty * (t.price or 0) for t in taken), 2)],
        "release_number": [float(made[0]["number"])] if made else [],
        "budget_usd": [float(budget["grand_total_usd"])],
        "clashes": [float(len(clashes.everywhere(repo_root)))],
        "load_kw": [load_now["at_once_kw"]],
        "load_amps": [load_now["amps"]],
    }


def _plain(text: str) -> str:
    """Digits as a program compares them: no spaces inside a number, a point for a comma."""
    text = re.sub(r"(?<=\d)[\s\u00a0\u202f](?=\d{3}(?!\d))", "", text)
    return re.sub(r"(?<=\d),(?=\d)", ".", text)


def said(text: str, value: float) -> bool:
    """Whether the text names this number: as counted, or rounded to tenths or to a whole
    (people say «353 м» for 353.0 and «12,7 кВт» for 12.68)."""
    if value == 0 and re.search(r"\bнет\b|ни одного", text.lower()):
        return True  # «пересечений нет» names a zero
    plain = _plain(text)
    forms = {f"{value:.2f}", f"{value:.1f}", f"{value:.0f}", f"{value:g}"}
    forms |= {f.rstrip("0").rstrip(".") for f in forms if "." in f}
    return any(re.search(rf"(?<![\d.]){re.escape(f)}(?![\d]|\.\d)", plain) for f in forms if f)


def check(
    question: dict[str, Any], answer: dict[str, Any], known: dict[str, list[float]]
) -> list[str]:
    """What is wrong with the answer; nothing when the question passes."""
    text = str(answer.get("reply", ""))
    wrong = []
    if not answer.get("llm_used"):
        wrong.append("ответа модели нет: " + text[:120])
    for key in question.get("numbers", []):
        missing = [v for v in known[key] if not said(text, v)]
        if missing or not known[key]:
            wrong.append(
                f"нет числа «{key}»: {', '.join(f'{v:g}' for v in missing) or 'не посчитано'}"
            )
    for group in question.get("words", []):
        if not any(w.lower() in text.lower() for w in group):
            wrong.append("нет слов: " + " / ".join(group))
    if not answer.get("looked") and not question.get("returns"):
        wrong.append("ответ дан без данных портала")
    made = answer.get("returns") or []
    want = question.get("returns")
    if want is None:
        if made:
            wrong.append(f"оставлен возврат, о котором не просили: № {made[0]['number']}")
        return wrong
    if len(made) != 1:
        return [*wrong, f"возвратов {len(made)}, а нужен один"]
    parts = {p["key"]: p["lines"] for p in made[0]["parts"]}
    wrong += [f"в разнице нет части «{k}»" for k in want.get("parts", []) if not parts.get(k)]
    lines = " | ".join(line for k in ("new", "changed") for line in parts.get(k, []))
    wrong += [f"в правке нет «{w}»: {lines}" for w in want.get("lines", []) if w not in lines]
    if f"№ {made[0]['number']}" not in text and f"№{made[0]['number']}" not in text:
        wrong.append("ответ не называет номер возврата")
    if question.get("says_return_money"):
        total = next((x for x in parts.get("money", []) if x.startswith("Итого")), "")
        delta = re.search(r"([+\-−]?[\d\s\u00a0]+,\d\d) USD", total)
        if not delta or not said(text, abs(float(_plain(delta.group(1)).replace("−", "-")))):
            wrong.append(f"ответ не называет разницу в закупке: {total}")
    return wrong


def standing(repo_root: Path, numbers: list[int]) -> list[int]:
    """Of these returns, the ones nobody decided on: the check takes its own away."""
    out = []
    for n in numbers:
        record = section_return.load(repo_root, n)
        if not record["applied"] and not record.get("dismissed"):
            out.append(n)
    return out


__all__ = ["FACTS", "QUESTIONS", "check", "facts", "load", "picture", "said", "standing"]
