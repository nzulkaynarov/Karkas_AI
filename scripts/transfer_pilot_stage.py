"""Move an object started before the reference process onto its stage (decision Р16).

The stage is read from the records of moves. The gates the object passed before the rule
get one record each: «Ворота закрыты до введения правила, 21 декабря 2026». Nothing is
signed here: the next stage result is signed from outside through the portal, as always.

    uv run python scripts/transfer_pilot_stage.py --to concept          # shows what it writes
    uv run python scripts/transfer_pilot_stage.py --to concept --apply  # writes it

It refuses when the object already has records of moves (run it once, on an empty record).
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from sqlalchemy import Connection, func, insert, select

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "src"))

from karkas_ai.db import transaction  # noqa: E402
from karkas_ai.db.schema import object_stage_events  # noqa: E402
from karkas_ai.services.object_template import ObjectTemplate, load_template  # noqa: E402

NOTE = "Ворота закрыты до введения правила, 21 декабря 2026 (решение Р16)"
BY = "Перенос объекта на стадии эталона"


class TransferError(RuntimeError):
    """The object cannot be moved as asked."""


def plan(template: ObjectTemplate, to: str) -> list[tuple[str, str]]:
    """(from, to) for every gate passed before the rule, up to the stage `to`."""
    keys = template.stage_keys()
    target = template.resolve_stage(to)
    if target not in keys:
        raise TransferError(f"Такой стадии нет в шаблоне: {to}.")
    upto = keys.index(target)
    return [(keys[i], keys[i + 1]) for i in range(upto)]


def transfer(conn: Connection, template: ObjectTemplate, to: str) -> list[tuple[str, str]]:
    moves = plan(template, to)
    if conn.execute(select(func.count()).select_from(object_stage_events)).scalar_one():
        raise TransferError("У объекта уже есть записи переходов: перенос делают один раз.")
    for frm, nxt in moves:
        conn.execute(
            insert(object_stage_events).values(
                stage=nxt, from_stage=frm, by_name=BY, by_role="transfer", note=NOTE, gates=[]
            )
        )
    return moves


def main() -> int:
    from karkas_ai.config import get_settings

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--to", required=True, help="the stage key the object is at now")
    parser.add_argument("--apply", action="store_true", help="write the records")
    args = parser.parse_args()
    template = load_template(get_settings().object_template_path)
    try:
        moves = plan(template, args.to)
        for frm, nxt in moves:
            print(f"{template.stage_name(frm)} → {template.stage_name(nxt)}: {NOTE}")
        if not args.apply:
            print("Ничего не записано: добавьте --apply.")
            return 0
        with transaction() as conn:
            transfer(conn, template, args.to)
    except TransferError as exc:
        print(exc, file=sys.stderr)
        return 1
    print(f"Записано переходов: {len(moves)}. Стадия объекта: {template.stage_name(args.to)}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
