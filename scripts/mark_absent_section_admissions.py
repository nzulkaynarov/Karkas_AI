"""Mark admissions made before the record named a section without a person.

Until 2026-12-22 a result the ГИП entered and admitted for a section nobody answers for
looked like a usual admission. Such events get the section's name and the sentence new
admissions carry, plus `recorded_later`; nothing else in the records changes. An event is
marked only when the section has nobody now and the result names no person as its maker.

    uv run python scripts/mark_absent_section_admissions.py          # shows what it writes
    uv run python scripts/mark_absent_section_admissions.py --apply  # writes it
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from sqlalchemy import select, update

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "src"))

from karkas_ai.config import get_settings  # noqa: E402
from karkas_ai.db import transaction  # noqa: E402
from karkas_ai.db.schema import task_events, task_results, tasks  # noqa: E402
from karkas_ai.services import task_store  # noqa: E402
from karkas_ai.services.auth import Principal, parse_tokens  # noqa: E402
from karkas_ai.services.object_template import load_template  # noqa: E402


def mark(ctx: task_store.TaskContext, apply: bool) -> list[str]:
    """Mark the admissions that need it; returns «№ task vN: section» for each."""
    out = []
    with transaction() as conn:
        rows = conn.execute(
            select(task_events, tasks.c.assignee)
            .join(tasks, tasks.c.id == task_events.c.task_id)
            .where(task_events.c.kind == "approved", task_events.c.body == "")
            .order_by(task_events.c.id)
        ).mappings()
        for event in list(rows):
            result = (
                conn.execute(
                    select(task_results).where(
                        task_results.c.task_id == event["task_id"],
                        task_results.c.version == event["data"].get("version"),
                    )
                )
                .mappings()
                .first()
            )
            if result is None or event["author_role"] != "gip":
                continue
            by = Principal(name=event["author_name"], role="gip")
            section = task_store.absent_section_of(ctx, by, event["assignee"], result)
            if section is None:
                continue
            out.append(f"№{event['task_id']} v{result['version']}: {section}")
            if apply:
                conn.execute(
                    update(task_events)
                    .where(task_events.c.id == event["id"])
                    .values(
                        body=task_store.absent_section_note(section),
                        data={**event["data"], "absent_section": section, "recorded_later": True},
                    )
                )
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--apply", action="store_true", help="write the marks")
    args = parser.parse_args()
    cfg = get_settings()
    ctx = task_store.TaskContext(
        wip_dir=cfg.wip_dir,
        master_context_dir=cfg.master_context_dir,
        base_geometry_dir=cfg.base_geometry_dir,
        deliverables_dir=cfg.deliverables_dir,
        template=load_template(cfg.object_template_path),
        server_people=tuple(p for p in parse_tokens(cfg.auth_tokens).values() if p.role != "guest"),
    )
    marked = mark(ctx, args.apply)
    print("\n".join(marked) or "Nothing to mark.")
    if marked:
        print("written" if args.apply else "dry run: add --apply to write")
    return 0


if __name__ == "__main__":
    sys.exit(main())
