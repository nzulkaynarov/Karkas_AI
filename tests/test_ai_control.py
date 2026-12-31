"""The standing check of the ИИ-ГИП: the questions are well formed, an answer is judged."""

from __future__ import annotations

import io
from pathlib import Path

from karkas_ai.services import ai_control

REPO = Path(__file__).resolve().parents[1]
KNOWN = {"cable_25_m": [353.0], "first_lot_usd": [2582.54], "clashes": [0.0]}


def test_the_questions_ask_only_for_what_code_counts() -> None:
    questions = ai_control.load(REPO)
    assert len(questions) == 11 and len({q["key"] for q in questions}) == 11
    asked = {key for q in questions for key in q.get("numbers", [])}
    assert asked <= set(ai_control.FACTS)
    # the first three are the ones the ИИ-ГИП failed on 31 December 2026
    assert [q["key"] for q in questions[:3]] == ["cable", "add_socket", "robot_socket"]
    assert [bool(q.get("returns")) for q in questions[:3]] == [False, True, True]


def test_a_number_is_found_as_people_write_it() -> None:
    assert ai_control.said("Нужно 353 м кабеля", 353.0)
    assert ai_control.said("на 2 582,54 USD", 2582.54)
    assert ai_control.said("около 12,7 кВт", 12.68)
    assert ai_control.said("Пересечений нет.", 0.0)
    assert not ai_control.said("Нужно 1 353 м кабеля", 353.0)
    assert not ai_control.said("в 2026 году", 26.0)


def test_an_answer_passes_only_with_the_numbers_the_data_and_the_asked_return() -> None:
    question = {
        "key": "cable",
        "numbers": ["cable_25_m", "first_lot_usd"],
        "words": [["линия", "линии"]],
    }
    good = {
        "reply": "353 м на линии 2.03; первая закупка 2 582,54 USD.",
        "llm_used": True,
        "looked": ["закупку раздела «Электрика»"],
        "returns": [],
    }
    assert ai_control.check(question, good, KNOWN) == []
    made_up = {**good, "reply": "Около 400 м, линия 2.03.", "looked": []}
    assert ai_control.check(question, made_up, KNOWN) == [
        "нет числа «cable_25_m»: 353",
        "нет числа «first_lot_usd»: 2582.54",
        "ответ дан без данных портала",
    ]
    edit = {
        "key": "add_socket",
        "returns": {"parts": ["new", "money"], "lines": ["Детская", "вдоль 1000"]},
        "says_return_money": True,
    }
    kept = {
        "number": 5,
        "parts": [
            {"key": "new", "lines": ["№ 159 Розетка, мест 2, Детская: север, вдоль 1000"]},
            {"key": "money", "lines": ["Итого закупка раздела: +21,50 USD (было …)"]},
        ],
    }
    answer = {"reply": "Возврат № 5: закупка +21,50 USD.", "llm_used": True, "returns": [kept]}
    assert ai_control.check(edit, answer, KNOWN) == []
    assert ai_control.check(edit, {**answer, "reply": "Готово, возврат № 5."}, KNOWN) == [
        "ответ не называет разницу в закупке: Итого закупка раздела: +21,50 USD (было …)"
    ]
    assert ai_control.check(edit, {**answer, "returns": []}, KNOWN) == ["возвратов 0, а нужен один"]
    assert ai_control.check(question, {**good, "returns": [kept]}, KNOWN) == [
        "оставлен возврат, о котором не просили: № 5"
    ]


def test_a_question_may_come_with_a_photo_the_check_draws() -> None:
    from PIL import Image

    (asked,) = [q for q in ai_control.load(REPO) if (q.get("file") or {}).get("draw")]
    drawn = ai_control.picture(asked["file"]["draw"])
    assert Image.open(io.BytesIO(drawn)).format == "JPEG" and len(drawn) > 20_000
