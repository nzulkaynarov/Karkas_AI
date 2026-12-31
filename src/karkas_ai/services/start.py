"""The first screen by what a person does on the object (work plan, step 9).

Nothing here is a record of its own: the one who leads a part sees that part's files, what
they returned and what runs into it; the one who leads the object sees the returns that wait
for a decision and what has gathered for the next release; supply sees what to buy by the
latest release. Every line is read from the files and records that already exist.
"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import select

from karkas_ai.db import transaction
from karkas_ai.db.schema import task_results, tasks
from karkas_ai.services import (
    base_plan,
    base_return,
    clashes,
    object_plan,
    package_bom,
    plot_objects,
    purchase,
    release,
    section_return,
    sections,
    task_store,
    team,
)
from karkas_ai.services.auth import Principal
from karkas_ai.services.base_plan import BasePlanError

SUPPLY = "supply"  # the section of the object template whose people buy
CHECK = "ai:return_check"  # the frequent instruction of the ИИ-ГИП that reads the returns
KEPT = 3  # lines of a list shown on the first screen
_COUNTED = ("changed", "new", "removed", "refused")


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else ""


def _state(record: dict[str, Any]) -> str:
    return (
        "applied"
        if record.get("applied")
        else "dismissed"
        if record.get("dismissed")
        else "waiting"
    )


def _clashes(repo_root: Path, over: str | None = "") -> list[clashes.Clash] | None:
    """The clashes of the house, of one object, or (`None`) of the house and every object."""
    try:
        if over is None:
            return clashes.everywhere(repo_root)
        return clashes.find(repo_root, over=over)
    except (ValueError, KeyError, StopIteration, object_plan.ObjectPlanError, BasePlanError):
        return None  # a table that does not count is named where the table is shown


def _fresh(repo_root: Path, part: sections.Section | sections.RoomTable) -> bool | None:
    """Whether the files given out were made from the table and the house as they are now."""
    if not isinstance(part, sections.Section):
        return None
    text = (repo_root / part.table).read_text(encoding="utf-8")
    kept = repo_root / section_return.ISSUED / f"{section_return._mark(text)}.csv"
    if not kept.is_file():
        return False  # the table went on since the files were made
    over = kept.with_suffix(".base.json")
    if not over.is_file():
        return None  # made before the house was kept beside every version given out
    try:
        plan = section_return.plan_of(repo_root, part)
        house = json.dumps(plan.get("sources") or {}, sort_keys=True)
    except (base_plan.BasePlanError, object_plan.ObjectPlanError):
        return False
    return over.read_text(encoding="utf-8") == house


def own(repo_root: Path, principal: Principal) -> list[dict[str, Any]]:
    """The parts this person leads: when their files were made, their returns, what meets them.

    A part nobody of the team answers for is led by the one who leads the object (`stand_in`):
    absence never stops the work, so the ГИП takes its files and returns them like its lead.
    """
    mine = {key.removeprefix("domain:") for key in principal.acts_for if key.startswith("domain:")}
    led: set[str] = set()
    if principal.has_role("gip"):
        for member in team.active_principals():
            led |= {k.removeprefix("domain:") for k in member.acts_for if k.startswith("domain:")}
    parts = []
    alone: set[str] = set()
    for p in sections.parts(repo_root):
        if not (repo_root / p.table).is_file():
            continue
        if sections.leads(p) & mine:
            parts.append(p)
        elif principal.has_role("gip") and not sections.leads(p) & led:
            parts.append(p)
            alone.add(p.key)
    if not parts:
        return []
    found = _clashes(repo_root)
    out = []
    for part in parts:
        given = section_return.out_of(repo_root, part) / part.files[0]
        over = getattr(part, "object", "")
        met = _clashes(repo_root, over) if over else found
        meets = [c.text for c in met or [] if part.name in c.parts]
        out.append(
            {
                "key": part.key,
                "title": part.name,
                "size": sections.plural(
                    part.count((repo_root / part.table).read_text(encoding="utf-8")), *part.words
                ),
                "given_at": datetime.fromtimestamp(given.stat().st_mtime, UTC).isoformat()
                if given.is_file()
                else None,
                "fresh": _fresh(repo_root, part),
                "stand_in": part.key in alone,
                # their own returns, and the drafts the ИИ-ГИП made at their word
                "returned": [
                    {
                        "number": r["number"],
                        "at": r["at"],
                        "state": _state(r),
                        "draft": r["by"] != principal.name,
                    }
                    for r in section_return.listing(repo_root, part)
                    if r["by"] == principal.name or r["by"].endswith(f": {principal.name})")
                ][:KEPT],
                "clashes": meets[:KEPT],
                "clashes_all": meets,
            }
        )
    return out


def _checks() -> list[tuple[int, str, set[str], str]]:
    """The ИИ-ГИП's checks of returned files, the latest first: task, state, returns, words."""
    with transaction() as conn:
        rows = list(
            conn.execute(
                select(tasks.c.id, tasks.c.state)
                .where(
                    tasks.c.assignee == task_store.AI_PARTY, tasks.c.template_key.like(f"{CHECK}%")
                )
                .order_by(tasks.c.id.desc())
            ).mappings()
        )
        results: dict[int, Any] = {}
        for r in conn.execute(
            select(task_results)
            .where(task_results.c.task_id.in_([row["id"] for row in rows]))
            .order_by(task_results.c.version)
        ).mappings():
            results[r["task_id"]] = r  # the latest version wins
    out = []
    for row in rows:
        result = results.get(row["id"])
        read = {
            number.strip()
            for version in ((result["inputs"] or {}).values() if result else ())
            for number in str(version).split(",")
        }
        out.append((int(row["id"]), str(row["state"]), read, str(result["note"]) if result else ""))
    return out


_ADVICE = re.compile(r"Совет[^:\n]{0,40}:\s*(.+?)(?=\n\s*\n|\Z)", re.S)


def _advice(note: str, number: int) -> str:
    """What the ИИ-ГИП advised on this return: the words after «Совет:», else how it begins."""
    found = [(m.start(), m.group(1)) for m in _ADVICE.finditer(note)]
    if len(found) > 1:  # an answer about several returns: the advice that follows this one
        at = note.find(f"№ {number}")
        found = [next((f for f in found if f[0] > at), found[0])]
    said = " ".join((found[0][1] if found else note).split())
    return said if len(said) <= 220 else said[:220].rsplit(" ", 1)[0] + "…"


def _summary(record: dict[str, Any]) -> list[str]:
    """A return of a section in a few words: how much it changes, the materials, the clashes."""
    says = record["difference"]
    titles = dict(section_return._PARTS)
    out = [f"{titles[key]}: {len(says[key])}" for key in _COUNTED if says.get(key)]
    out += list(says.get("effect") or [])[:2]
    meets = len(says.get("clashes") or [])
    out.append(f"Новых пересечений: {meets}" if meets else "Новых пересечений нет")
    gone = len(says.get("cleared") or [])
    return [*out, f"Уйдёт пересечений: {gone}"] if gone else out


def decisions(repo_root: Path) -> list[dict[str, Any]]:
    """The returned files nobody has decided on: the latest of the base, of every object of
    the plot and of every part."""
    out = []
    returned = base_return.listing(repo_root)
    base = [r for r in returned if not r.get("object")][:1]
    for r in [*base, *plot_objects.waiting(returned).values()]:
        if r.get("applied") or r.get("dismissed"):
            continue
        own = r.get("object")
        parts = plot_objects.sections(r) if own else base_return.sections(r)
        out.append(
            {
                "section": "object" if own else "base",
                "title": own["name"] if own else "Дом и участок",
                "number": r["number"],
                "by": r["by"],
                "at": r["at"],
                "check": None,
                "summary": [f"{p['title']}: {len(p['lines'])}" for p in parts[:4]],
            }  # fmt: skip
        )
    checks: list[tuple[int, str, set[str], str]] | None = None
    for part in sections.parts(repo_root):
        kept = section_return.listing(repo_root, part)
        if not kept or kept[0].get("applied") or kept[0].get("dismissed"):
            continue
        r = kept[0]
        checks = _checks() if checks is None else checks
        number = f"№ {r['number']}"
        check = next((c for c in checks if number in c[2]), None)
        if check is None and checks and checks[0][1] in ("inputs", "work"):
            check = checks[0]  # given and not answered yet: it reads everything that waits
        out.append(
            {
                "section": part.key,
                "title": part.name,
                "number": r["number"],
                "by": r["by"],
                "at": r["at"],
                "summary": _summary(r),
                "check": {
                    "task": check[0],
                    "state": check[1],
                    "state_label": task_store.STATE_LABELS[check[1]],
                    "excerpt": _advice(check[3], int(r["number"])),
                }
                if check
                else None,
            }  # fmt: skip
        )
    return out


def next_release(repo_root: Path) -> dict[str, Any]:
    """What a release made now would differ in from the latest one."""
    releases = release.listing(repo_root)
    now = release.versions(repo_root)
    titles = release.PACKAGE_TITLES
    found = _clashes(repo_root, None)
    changed: list[str] = []
    if releases:
        last = releases[0]
        kept = {f["path"]: f["sha256"] for f in last["files"]}

        def differs(path: Path) -> bool:
            return bool(_sha(repo_root / path) != kept.get(path.as_posix(), ""))

        if any(differs(p) for p in release.BASE[:2]):
            changed.append("Дом и участок")
        moved = set()
        for pkg, version in now.items():
            was = last["packages"].get(pkg)
            folder = f"{(release.PACKAGES / pkg).as_posix()}/"
            if was != version:
                changed.append(f"{titles.get(pkg, pkg)} {was + ' → ' if was else ''}{version}")
            elif any(differs(Path(path)) for path in kept if path.startswith(folder)):
                changed.append(f"{titles.get(pkg, pkg)} {version}: файлы пакета изменились")
            else:
                continue
            moved.add(pkg)
        changed += [
            f"{part.name} (таблица)"
            for part in sections.PARTS
            if package_bom.of(repo_root, part) not in moved and differs(part.table)
        ]
        for name in object_plan.standing(repo_root):  # the objects of the plot and their sections
            file = object_plan.record(repo_root, name).get("file")
            if file and differs(release.GIVEN / object_plan.slug(name) / file):
                changed.append(f"{name} (файл объекта)")
            changed += [
                f"{part.name} (таблица)"
                for part in sections.objects(repo_root, name)
                if differs(part.table)
            ]
    return {
        "number": len(releases) + 1,
        "previous": int(releases[0]["number"]) if releases else None,
        "packages": [f"{titles.get(pkg, pkg)} {version}" for pkg, version in now.items()],
        "changed": changed,
        "clashes": len(found) if found is not None else None,
    }


def buys(principal: Principal) -> bool:
    """Supply buys; while nobody answers for supply, the one who leads the object does."""
    if f"domain:{SUPPLY}" in principal.acts_for:
        return True
    return principal.has_role("gip") and not any(
        f"domain:{SUPPLY}" in p.acts_for for p in team.active_principals()
    )


def view(repo_root: Path, principal: Principal) -> dict[str, Any]:
    leads = principal.has_role("gip")
    return {
        "own": own(repo_root, principal),
        "decisions": decisions(repo_root) if leads else None,
        "next_release": next_release(repo_root) if leads else None,
        "purchase": purchase.of_latest(repo_root) if buys(principal) else None,
    }
