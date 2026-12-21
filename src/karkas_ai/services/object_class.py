"""The class of object (plan package 3.6): proposed by calculation, confirmed by a person.

Classes live in ``templates/objects/classes.json`` as data. Code proposes the first class
whose limits the passport's floor area, floors and height fit; the one who leads the object
confirms it while the object is on its first stage, and the confirmed class picks the
object template (stages and steps are the same for every class; depth is not).
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from karkas_ai.models import ObjectClassOption, ObjectClassView
from karkas_ai.services.passport_service import read_passport, set_passport_field

DEFAULT_TEMPLATE = "private_house.json"


class ObjectClassError(ValueError):
    """A class that cannot be chosen; the message says why."""


@dataclass(frozen=True)
class ObjectClass:
    key: str
    name: str
    template: str | None
    max_area_m2: float | None
    max_floors: int | None
    max_height_m: float | None


def _dir(repo_root: Path) -> Path:
    return repo_root / "templates" / "objects"


def _repo_templates() -> Path:
    return Path(__file__).resolve().parents[3] / "templates" / "objects"


def classes(repo_root: Path) -> list[ObjectClass]:
    path = _dir(repo_root) / "classes.json"
    if not path.is_file():
        path = _repo_templates() / "classes.json"
    raw: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return [
        ObjectClass(
            key=str(c["key"]),
            name=str(c["name"]),
            template=c.get("template"),
            max_area_m2=c.get("max_area_m2"),
            max_floors=c.get("max_floors"),
            max_height_m=c.get("max_height_m"),
        )
        for c in raw["classes"]
    ]


def _number(text: str) -> float | None:
    match = re.search(r"\d+(?:[.,]\d+)?", text or "")
    return float(match.group(0).replace(",", ".")) if match else None


def propose(
    options: list[ObjectClass], area: float | None, floors: float | None, height: float | None
) -> ObjectClass | None:
    """The first class whose limits the sizes fit; None while a size is unknown."""
    if area is None or floors is None or height is None:
        return None
    for c in options:
        limits = (c.max_area_m2, c.max_floors, c.max_height_m)
        if all(lim is None for lim in limits):
            return c  # no limits: the largest class
        if (
            (c.max_area_m2 is None or area <= c.max_area_m2)
            and (c.max_floors is None or floors <= c.max_floors)
            and (c.max_height_m is None or height <= c.max_height_m)
        ):
            return c
    return None


def template_path(repo_root: Path) -> Path:
    """The template of the object's confirmed class; the private house one until then."""
    confirmed = read_passport(repo_root / "00_MASTER_CONTEXT").object_class.strip()
    name = DEFAULT_TEMPLATE
    try:
        found = next((c for c in classes(repo_root) if c.key == confirmed), None)
    except (OSError, ValueError, KeyError):
        found = None
    if found is not None and found.template:
        name = found.template
    path = _dir(repo_root) / name
    return path if path.is_file() else _repo_templates() / name


def view(repo_root: Path, *, can_change: bool) -> ObjectClassView:
    passport = read_passport(repo_root / "00_MASTER_CONTEXT")
    options = classes(repo_root)
    area, floors, height = (
        _number(passport.area_m2),
        _number(passport.floors),
        _number(passport.height_m),
    )
    proposed = propose(options, area, floors, height)
    missing = [
        label
        for value, label in ((area, "площадь"), (floors, "этажи"), (height, "высота"))
        if value is None
    ]
    confirmed = next((c for c in options if c.key == passport.object_class.strip()), None)
    return ObjectClassView(
        confirmed=confirmed.key if confirmed else None,
        confirmed_name=confirmed.name if confirmed else "",
        proposed=proposed.key if proposed else None,
        proposed_name=proposed.name if proposed else "",
        reason=(
            "Для предложения не хватает: " + ", ".join(missing)
            if missing
            else f"{_fmt(area)} м², этажей {_fmt(floors)}, высота {_fmt(height)} м"
        ),
        options=[
            ObjectClassOption(key=c.key, name=c.name, available=bool(c.template)) for c in options
        ],
        can_change=can_change,
    )


def _fmt(value: float | None) -> str:
    if value is None:
        return "—"
    return f"{value:g}".replace(".", ",")


def confirm(repo_root: Path, key: str, *, first_stage: bool) -> None:
    """The one who leads the object confirms the class, once, on the first stage."""
    if not first_stage:
        raise ObjectClassError("Класс выбирают на первой стадии; дальше он не меняется.")
    found = next((c for c in classes(repo_root) if c.key == key), None)
    if found is None:
        raise ObjectClassError("Такого класса нет.")
    if not found.template:
        raise ObjectClassError(f"Для класса «{found.name}» шаблона пока нет.")
    set_passport_field(repo_root / "00_MASTER_CONTEXT", "object_class", found.key)
