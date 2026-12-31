"""The standing check of the ИИ-ГИП: ten questions asked of a running portal.

uv run python scripts/ai_control.py                 # the check instance, all eleven
uv run python scripts/ai_control.py --only cable release
uv run python scripts/ai_control.py --base http://127.0.0.1:8090 --root . --no-edits

A question passes when the answer names the numbers the portal's own code counts at that
moment, read the portal's data and, where an edit was asked for, left a return whose
difference says what was asked (`services/ai_control.py`). The returns the check makes are
left without writing in at the end. On the working portal ask with `--no-edits`: the
questions that prepare an edit are skipped, nothing there changes.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import httpx

REPO_ROOT = Path(__file__).resolve().parents[1]


def _bytes(given: dict[str, str]) -> bytes:
    """A question's file: its text, or a photo the check draws (`draw`)."""
    if given.get("draw"):
        return ai_control.picture(given["draw"])
    return given["text"].encode("utf-8")


for folder in (REPO_ROOT, REPO_ROOT / "src"):
    if str(folder) not in sys.path:
        sys.path.insert(0, str(folder))

from karkas_ai.config import get_settings  # noqa: E402
from karkas_ai.services import ai_control  # noqa: E402
from karkas_ai.services.auth import parse_tokens  # noqa: E402

CHECK_BASE = "https://127.0.0.1:8543"
CHECK_ROOT = Path("/data/karkas_ai/dev/root")


def _token() -> str:
    tokens = parse_tokens(get_settings().auth_tokens)
    return next(token for token, who in tokens.items() if who.role == "gip")


def _ask(client: httpx.Client, question: dict[str, Any]) -> tuple[dict[str, Any], float]:
    started = time.time()
    # a talk of its own: what one question attaches is not before the next one
    talk = f"ai-control-{question['key']}-{uuid.uuid4().hex[:8]}"
    given = question.get("file")
    if given:
        resp = client.post(
            "/api/ai/chat",
            data={"message": question["question"], "session_id": talk},
            files=[("files", (given["name"], _bytes(given)))],
        )
    else:
        resp = client.post(
            "/api/ai/chat", json={"message": question["question"], "session_id": talk}
        )
    if resp.status_code != 200:
        return {"reply": f"HTTP {resp.status_code}: {resp.text[:200]}"}, time.time() - started
    return dict(resp.json()), time.time() - started


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--base", default=CHECK_BASE, help="the portal to ask")
    parser.add_argument("--root", type=Path, default=None, help="that portal's files")
    parser.add_argument("--only", nargs="*", default=[], help="keys of the questions to ask")
    parser.add_argument("--no-edits", action="store_true", help="skip what prepares an edit")
    parser.add_argument("--parallel", type=int, default=2)
    parser.add_argument("--show", action="store_true", help="print every answer")
    parser.add_argument("--out", type=Path, default=None, help="write the answers as JSON")
    args = parser.parse_args()

    root = (args.root or (CHECK_ROOT if args.base == CHECK_BASE else REPO_ROOT)).resolve()
    if args.base != CHECK_BASE and not args.no_edits:
        print("Не проверочный экземпляр: спрашиваю только с --no-edits.")
        return 2
    questions = [
        q
        for q in ai_control.load(REPO_ROOT)
        if (not args.only or q["key"] in args.only) and not (args.no_edits and q.get("edits"))
    ]
    known = ai_control.facts(root)
    client = httpx.Client(
        base_url=args.base,
        verify=False,  # noqa: S501 - the portal's own certificate, loopback
        headers={"Authorization": f"Bearer {_token()}"},
        timeout=300,
    )
    with ThreadPoolExecutor(max_workers=max(1, args.parallel)) as pool:
        answers = list(pool.map(lambda q: _ask(client, q), questions))

    failed, made, kept = 0, [], []
    for question, (answer, seconds) in zip(questions, answers, strict=True):
        wrong = ai_control.check(question, answer, known)
        made += [(r["section"], int(r["number"])) for r in answer.get("returns") or []]
        failed += bool(wrong)
        kept.append(
            {"key": question["key"], "seconds": round(seconds, 1), "wrong": wrong, **answer}
        )
        mark = "НЕТ" if wrong else "да "
        print(f"{mark} {seconds:5.1f} с  {question['key']}: {question['question'][:70]}")
        for line in wrong:
            print(f"        - {line}")
        if args.show or wrong:
            print("        " + str(answer.get("reply", "")).replace("\n", "\n        "))
    for _, number in made:
        if ai_control.standing(root, [number]):
            client.post(f"/api/section/returns/{number}/dismiss")
    if made:
        print("Возвраты проверки оставлены без внесения: " + ", ".join(f"№ {n}" for _, n in made))
    if args.out:
        args.out.write_text(json.dumps(kept, ensure_ascii=False, indent=1), encoding="utf-8")
    slowest = max((s for _, s in answers), default=0.0)
    print(
        f"Прошло {len(questions) - failed} из {len(questions)}; самый долгий ответ {slowest:.0f} с."
    )
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
