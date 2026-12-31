"""A section over an object of the plot: its own table, plan, rules and files."""

from __future__ import annotations

import io
import json
from dataclasses import replace
from pathlib import Path
from typing import Any

import ezdxf
import pytest
from openpyxl import load_workbook
from pypdf import PdfReader

from karkas_ai.services import (
    clashes,
    electrical,
    object_plan,
    object_purchase,
    plot_objects,
    plumbing,
    release,
    section_files,
    section_return,
    sections,
    start,
)
from karkas_ai.services.auth import Principal
from karkas_ai.services.section_files import CEILING, Row
from tests.test_section_return import ROOM, repo  # noqa: F401
from tests.test_work_files import FOREMAN, GIP, _client, _done

NAME = "Баня у пруда"
SLUG = "Баня_у_пруда"
STEAM, HALL = "Парная", "Холл"
#: What the worker measured in the object's file: two rooms behind one outer door.
MEASURES: dict[str, Any] = {
    "sources": {"Баня.ifc": "ab" * 32},
    "elements": [],
    "plan": {
        "units": "mm", "ceiling": 2400, "outline": [20000, 5000, 24300, 8400],
        "walls": [
            {"name": "Стена 1", "kind": "стена", "axis": "x", "thickness": 200, "outer": True,
             "rect": [20000, 5000, 24300, 5200], "openings": [
                {"name": "Дверь входная", "kind": "door", "rect": [22800, 5000, 23700, 5200],
                 "width": 900, "sill": 0, "height": 2100}]},
            {"name": "Стена 2", "kind": "перегородка", "axis": "y", "thickness": 100,
             "outer": False, "rect": [22200, 5200, 22300, 8200], "openings": []},
        ],
        "wall_section": [],
        "rooms": [
            {"number": 1, "name": "Помещение 1", "rect": [20200, 5200, 22200, 8200],
             "label": [21200, 6700], "area_m2": 6.0, "floor": 0, "ceiling": 2100,
             "outline": [[22200, 5200], [20200, 5200], [20200, 8200], [22200, 8200]]},
            {"number": 2, "name": "Помещение 2", "rect": [22300, 5200, 24100, 8200],
             "label": [23200, 6700], "area_m2": 5.4, "floor": 0, "ceiling": 2400,
             "outline": [[24100, 5200], [22300, 5200], [22300, 8200], [24100, 8200]]},
        ],
    },
}  # fmt: skip
#: The object's own instead of the house's rules: its panel on the plot and its lines.
RULES: dict[str, Any] = {
    "number": 3,
    "words": {"of_building": "бани", "measured": "плану из файла объекта"},
    "groups": {
        "light": {"name": "Свет бани", "watts_each": 40, "breaker": "B10",
                  "rcd": "УЗО 2P 25А 30мА", "cable": "ВВГнг(А)-LS 3×1,5"},
        "hall": {"name": "Розетки холла бани", "watts": 1500, "breaker": "C16",
                 "rcd": "УЗО 2P 40А 30мА", "cable": "ВВГнг(А)-LS 3×2,5"},
    },
    "input": {"phases": 1, "volts": 230, "note": "линия от щита участка"},
    "checks": {"not_in_model": ["Свет на крыше"]},
    "smart": [],
}  # fmt: skip
POINTS = [
    Row(1, HALL, "panel", "восток", 500, 0, 1400, "hall", x=24100, y=7700),
    Row(2, HALL, "socket_2", "север", 600, 0, 300, "hall", x=22900, y=8200),
    Row(3, HALL, "switch_1", "юг", 300, 0, 900, "light", x=22600, y=5200, note="Свет: Холл: общий"),
    Row(4, HALL, "spot", CEILING, 900, 1500, 0, "light", "общий", x=23200, y=6700),
]


def _folder(root: Path) -> Path:
    return root / object_plan.OUT / SLUG


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


@pytest.fixture
def plot(repo: Path) -> Path:  # noqa: F811
    """The house with its electrics, and an object that stands by a file of its own."""
    _write(_folder(repo) / object_plan.RECORD, json.dumps({"name": NAME, "file": "Баня.ifc"}))
    _write(_folder(repo) / object_plan.MEASURES, json.dumps(MEASURES))
    rooms = f"объект;помещение;x;y\n{NAME};{STEAM};21000;6000\n{NAME};{HALL};23000;6000\n"
    _write(repo / object_plan.ROOMS, rooms)
    return repo


def _electrics(root: Path) -> sections.Section:
    own = sections.for_object(sections.ELECTRICS, NAME, root)
    _write(root / own.table, section_files.rows_csv(POINTS))
    _write(root / own.table.with_name("eo_rules.json"), json.dumps(RULES))
    return own


def test_a_section_lies_over_an_object_once_its_table_exists(plot: Path) -> None:
    assert object_plan.standing(plot) == [NAME]
    assert [r["name"] for r in object_plan.load(plot, NAME)["rooms"]] == [STEAM, HALL]
    assert sections.objects(plot) == ()
    assert [p.key for p in sections.parts(plot)] == [p.key for p in sections.PARTS]
    own = _electrics(plot)
    (found,) = sections.objects(plot)
    assert (found.key, found.name) == (f"electrics@{NAME}", f"Электрика · {NAME}")
    assert found.table == Path(
        f"02_WORK_IN_PROGRESS/D02_Electrical_Automation/{SLUG}/eo_points.csv"
    )
    assert found.files == (f"{SLUG}_ЭО_точки.xlsx", f"{SLUG}_ЭО_план.dxf", f"{SLUG}_ЭО_листы.pdf")
    assert found.object == NAME and not found.package
    assert sections.leads(found) == sections.leads(sections.ELECTRICS)  # the same people
    assert sections.parts(plot)[-1].key == own.key
    assert sections.by_key(own.key, plot).table == own.table
    assert sections.by_key("electrics") is sections.ELECTRICS
    # the lines a row may name are the object's own
    assert found.lines() == {"light": "Свет бани", "hall": "Розетки холла бани"}
    with pytest.raises(section_files.SectionFileError, match="Раздела «gas@"):
        sections.by_key(f"gas@{NAME}", plot)
    with pytest.raises(object_plan.ObjectPlanError, match="ещё нет своего файла"):
        object_plan.load(plot, "Летняя кухня")


def test_its_files_are_made_over_the_objects_plan_by_its_own_rules(plot: Path) -> None:
    own = _electrics(plot)
    house = (plot / section_return.OUT / "ЭО_точки.csv").read_text(encoding="utf-8")
    section_return.issue(plot, own)
    made = {p.name for p in _folder(plot).iterdir()}
    assert {*own.files, f"{SLUG}_ЭО_точки.csv"} <= made
    # the house's files lie where they lay, untouched
    assert (plot / section_return.OUT / "ЭО_точки.csv").read_text(encoding="utf-8") == house
    doc = ezdxf.readfile(_folder(plot) / f"{SLUG}_ЭО_план.dxf")
    blocks = [b.dxf.name for b in doc.modelspace().query("INSERT")]
    assert any(name.startswith("ЭО_002 ") and name.endswith(HALL) for name in blocks)
    assert {"АР_Стены", "ЭО_Розетки"} <= {layer.dxf.name for layer in doc.layers}
    pages = PdfReader(io.BytesIO((_folder(plot) / f"{SLUG}_ЭО_листы.pdf").read_bytes())).pages
    text = "\n".join(page.extract_text() for page in pages)
    assert NAME in text and "плану из файла объекта" in text
    assert "3.01" in text and "Свет бани" in text  # the object's panel is the plot's third
    assert "щит бани" in text and "Свет на крыше" in text
    assert "2.01" not in text and "Умный дом" not in text  # nothing of the house's rules
    # the count itself: the object's lines, its own ceiling
    eo = electrical.of_table(object_plan.load(plot, NAME), POINTS, said=RULES)
    assert [(g.number, g.name) for g in electrical.groups(eo)] == [
        ("3.01", "Свет бани"),
        ("3.02", "Розетки холла бани"),
    ]
    assert electrical.remarks(eo) == [f"{STEAM}: нет светильника."]


def test_a_return_is_laid_over_the_objects_table_and_written_in(plot: Path) -> None:
    own = _electrics(plot)
    section_return.issue(plot, own)
    moved = [
        r if r.number != 2 else Row(**{**r.__dict__, "along": 900, "x": 23200}) for r in POINTS
    ]
    back = plot / "back.csv"
    back.write_text(section_files.rows_csv(moved), encoding="utf-8")
    record = section_return.receive(plot, [back], "Электрик", own)
    assert record["section"] == own.key
    says = record["difference"]
    assert len(says["changed"]) == 1 and "№ 2" in says["changed"][0]
    assert says["clashes"] == [] and says["cleared"] == []  # the object has no water yet
    assert section_return.listing(plot, own) == [record]
    assert section_return.listing(plot, sections.ELECTRICS) == []  # not the house's return
    # a row that names a room of the house is refused: the plan is the object's
    alien = plot / "alien.csv"
    alien.write_text(
        section_files.rows_csv([*POINTS, Row(0, ROOM, "socket_1", "юг", 500, 0, 300, "hall")]),
        encoding="utf-8",
    )
    refused = section_return.receive(plot, [alien], "Электрик", own)["difference"]["refused"]
    assert len(refused) == 1 and f"нет помещения «{ROOM}»" in refused[0]

    def alone(before: Any) -> dict[str, Any]:
        before()
        return {"packages_rebuilt": []}

    section_return.apply(plot, record["number"], "ГИП", alone)
    now = section_files.parse_csv((plot / own.table).read_text(encoding="utf-8"))
    assert next(r for r in now if r.number == 2).along == 900
    given = (_folder(plot) / f"{SLUG}_ЭО_точки.csv").read_text(encoding="utf-8")
    assert given == (plot / own.table).read_text(encoding="utf-8")  # the files were made anew


def test_the_points_follow_the_walls_of_the_objects_new_file(plot: Path) -> None:
    own = _electrics(plot)
    section_return.issue(plot, own)
    before = object_plan.load(plot, NAME)
    grown = json.loads(json.dumps(MEASURES))
    hall = grown["plan"]["rooms"][1]
    hall["rect"][2] = 24700  # the hall grew 600 mm to the east
    _write(_folder(plot) / object_plan.MEASURES, json.dumps(grown))
    assert section_return.follow(plot, NAME, before) == []
    rows = {r.number: r for r in section_files.parse_csv((plot / own.table).read_text("utf-8"))}
    assert (rows[1].x, rows[1].along) == (24700, 500)  # the panel went with its wall
    assert rows[4].along == 1200  # the lamp kept its share of the room
    # a file without the room a row stands in: the files stay, the person is told
    grown["plan"]["rooms"] = grown["plan"]["rooms"][:1]
    _write(_folder(plot) / object_plan.MEASURES, json.dumps(grown))
    (off,) = section_return.follow(plot, NAME, object_plan.load(plot, NAME))
    assert off.startswith(f"Электрика · {NAME}: файлы раздела не пересобраны")
    assert f"нет помещения «{HALL}»" in off


def test_an_objects_water_is_counted_without_the_houses_heating(plot: Path) -> None:
    plan = object_plan.load(plot, NAME)
    rows = [
        Row(1, HALL, "water_manifold", "север", 300, 0, 600, x=22600, y=8200),
        Row(2, HALL, "water_heater", "север", 900, 0, 0, x=23200, y=8200),
        Row(3, HALL, "sink", "восток", 1500, 0, 0, x=24100, y=6700),
    ]
    as_house = plumbing.remarks(plumbing.of_table(plan, rows))
    assert "Нет коллектора тёплого пола: контуры не посчитаны" in as_house
    assert any("не хватает" in line for line in as_house)
    said = {"heating": False, "words": {"of_building": "бани"}, "notes": ["Слив — в лоток"]}
    own = plumbing.of_table(plan, rows, said)
    assert plumbing.remarks(own) == [
        "Нет выпуска канализации из бани: канализация не посчитана",
        "Слив — в лоток",
    ]
    # the heater feeds the manifold there and back
    mains = [r for r in plumbing.runs(own) if r.what == "main"]
    assert [r.to for r in mains] == ["водонагреватель ↔ коллектор воды"] * 2
    water = sections.for_object(sections.WATER, NAME, plot)
    _write(plot / water.table, section_files.rows_csv(rows))
    _write(plot / water.table.with_name("vk_rules.json"), json.dumps(said))
    section_return.issue(plot, water)
    pages = PdfReader(io.BytesIO((_folder(plot) / f"{SLUG}_ВК_листы.pdf").read_bytes())).pages
    text = "\n".join(page.extract_text() for page in pages)
    assert NAME in text and "Водонагреватель накопительный" in text and "Слив — в лоток" in text


def test_an_objects_sections_are_laid_over_one_another_over_its_own_plan(plot: Path) -> None:
    own = _electrics(plot)
    water = sections.for_object(sections.WATER, NAME, plot)
    sink = Row(1, HALL, "sink", "север", 1500, 0, 0, x=23800, y=8200)
    _write(plot / water.table, section_files.rows_csv([sink]))
    assert clashes.find(plot, over=NAME) == []  # the socket stands 900 mm from the sink
    house = clashes.find(plot)
    near = [r if r.number != 2 else replace(r, along=1100, x=23400) for r in POINTS]
    text = section_files.rows_csv(near)
    (met,) = clashes.find(plot, {own.table.as_posix(): text}, NAME)
    assert met.parts == (own.name, water.name)
    assert met.text == (
        f"№ 2 Розетка, мест 2, {HALL}: 100 мм от прибора «Раковина» (№ 1); "
        "ближе 600 мм ставят с защитой от брызг"
    )
    assert clashes.find(plot) == house  # the house's parts meet as they met
    # a returned edit says what it would run into, like one of the house
    section_return.issue(plot, own)
    back = plot / "back.csv"
    back.write_text(text, encoding="utf-8")
    says = section_return.receive(plot, [back], "Электрик", own)["difference"]
    assert says["clashes"] == [met.text] and says["cleared"] == []
    # a point of the object in a doorway of the object
    door = [*POINTS, Row(5, HALL, "socket_1", "юг", 900, 0, 300, "hall", x=23200, y=5200)]
    (hole,) = clashes.find(plot, {own.table.as_posix(): section_files.rows_csv(door)}, NAME)
    assert hole.parts == (own.name, NAME) and "попадает в проём Дверь входная" in hole.text
    # the one who leads electrics sees the object's part with what meets it
    _write(plot / own.table, text)
    electrician = Principal(
        name="Электрик", role="foreman", access="section",
        acts_for=frozenset({"domain:D02_Electrical_Automation"}),
    )  # fmt: skip
    mine = {p["key"]: p for p in start.own(plot, electrician)}
    assert list(mine) == ["electrics", own.key]
    assert mine[own.key]["title"] == own.name and mine[own.key]["clashes"] == [met.text]
    assert mine[own.key]["fresh"] is False  # the table went on since its files were made


def test_what_an_objects_sections_take_is_listed_with_assumed_prices(
    plot: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(plot_objects, "_about", lambda data: "2 предмета в 1 группе.")
    assert object_purchase.of(plot, NAME) == [] and object_purchase.write(plot, NAME) is None
    with pytest.raises(plot_objects.PlotObjectError):
        plot_objects.file_of(plot, NAME, object_purchase.file(NAME))
    assert plot_objects._note(plot, NAME, _folder(plot)) == "2 предмета в 1 группе."
    own = _electrics(plot)
    rules = {**RULES, "purchase": [
        {"name": "Кабель до щита бани", "unit": "м", "quantity": 20, "price": 3.5,
         "note": "трассы нет"},
        {"name": "Уравнивание потенциалов", "unit": "компл"},
    ]}  # fmt: skip
    _write(plot / own.table.with_name("eo_rules.json"), json.dumps(rules))
    prices = {"$comment": "допущение", "Розетка, мест 2": 12, "Кабель ВВГнг(А)-LS 3×2,5": 1.5,
              "Электрощит": 85, "Светильник": 9}  # fmt: skip
    _write(plot / own.prices, json.dumps(prices))
    section_return.issue(plot, own)  # the list is made with the section's files
    path = _folder(plot) / f"{SLUG}_закупка.xlsx"
    assert path == _folder(plot) / object_purchase.file(NAME) and path.is_file()
    (part,) = object_purchase.of(plot, NAME)
    assert (part.key, part.title) == ("electrics", "Электрика")
    line = {x.name: x for x in part.lines}
    counted = dict((n, q) for n, _, q in own.materials(object_plan.load(plot, NAME), POINTS))
    assert line["Розетка, мест 2"].price == 12 and line["Электрощит"].quantity == 1
    assert line["Кабель ВВГнг(А)-LS 3×2,5"].quantity == counted["Кабель ВВГнг(А)-LS 3×2,5"]
    # a name that ends with a size takes the price of its kind; nothing else is guessed
    assert object_purchase.price_of(prices, "Светильник 600 мм") == 9
    assert object_purchase.price_of(prices, "Светильники") is None
    assert line["Выключатель, клавиш 1"].price is None
    assert "Выключатель, клавиш 1" in part.unpriced and "Уравнивание потенциалов" in part.unpriced
    assert line["Кабель до щита бани"].note == "трассы нет"
    priced = [x for x in part.lines if x.price is not None]
    assert part.total == round(sum(x.quantity * x.price for x in priced if x.price), 2)
    assert part.total >= 20 * 3.5 + 12 + 85
    words = object_purchase.words([part])
    assert (
        words.startswith("Материалы разделов (электрика): ") and "USD по ценам-допущениям" in words
    )
    assert f"без цены — {len(part.unpriced)} " in words
    book = load_workbook(path)
    assert book.sheetnames == ["Итог", "Электрика"]
    sheet = book["Электрика"]
    rows = {r[1]: r for r in sheet.iter_rows(min_row=2, values_only=True)}
    assert rows["Розетка, мест 2"][4] == 12 and str(rows["Розетка, мест 2"][5]).startswith("=D")
    assert rows["Выключатель, клавиш 1"][5] is None
    assert rows["Выключатель, клавиш 1"][6] == "цена не названа"
    assert str(rows["Итого"][5]).startswith("=SUM(F2:F")
    assert book["Итог"]["B5"].value == f"='Электрика'!F{sheet.max_row}"
    # the list is a file of the object, and the object's line says what its sections take
    assert plot_objects.file_of(plot, NAME, path.name) == path
    assert plot_objects._note(plot, NAME, _folder(plot)) == f"2 предмета в 1 группе. {words}"
    # a change of the table reaches the list by the same step that remakes the files
    more = [*POINTS, Row(5, HALL, "socket_2", "север", 1200, 0, 300, "hall", x=23500, y=8200)]
    _write(plot / own.table, section_files.rows_csv(more))
    section_return.issue(plot, own)
    (after,) = object_purchase.of(plot, NAME)
    assert {x.name: x for x in after.lines}["Розетка, мест 2"].quantity == 2
    again = load_workbook(path)["Электрика"]
    assert {r[1]: r[3] for r in again.iter_rows(min_row=2, values_only=True)}[
        "Розетка, мест 2"
    ] == 2


def test_a_release_keeps_the_objects_of_the_plot_with_their_sections(plot: Path) -> None:
    for path in release.BASE:
        if not (plot / path).is_file():
            _write(plot / path, "ISO-10303-21;")
    _write(_folder(plot) / "Баня.ifc", "ISO-10303-21;")
    own = _electrics(plot)
    water = sections.for_object(sections.WATER, NAME, plot)
    sink = Row(1, HALL, "sink", "север", 1500, 0, 0, x=23800, y=8200)
    _write(plot / water.table, section_files.rows_csv([sink]))  # 600 mm clear of the socket
    section_return.issue(plot, own)
    section_return.issue(plot, water)
    house = [c.text for c in clashes.find(plot)]
    assert clashes.everywhere(plot) == clashes.find(plot)
    first = release.make(plot, "ГИП")
    kept = {f["path"]: f["group"] for f in first["files"]}
    home = (object_plan.OUT / SLUG).as_posix()
    assert kept[f"{home}/Баня.ifc"] == release.OBJECTS
    assert kept[f"{home}/{SLUG}_закупка.xlsx"] == release.OBJECTS
    assert kept[f"{home}/{SLUG}_ЭО_листы.pdf"] == kept[f"{home}/{SLUG}_ВК_точки.xlsx"]
    assert kept[own.table.as_posix()] == kept[water.table.as_posix()] == "Таблицы"
    assert kept[own.table.with_name("eo_rules.json").as_posix()] == "Таблицы"
    assert first["clashes"] == house and release.verify(plot, 1) == []
    assert start.next_release(plot)["changed"] == []
    # the object goes on: its file and a table change, the socket comes to the sink
    _write(_folder(plot) / "Баня.ifc", "ISO-10303-21; next")
    near = [r if r.number != 2 else replace(r, along=1100, x=23400) for r in POINTS]
    _write(plot / own.table, section_files.rows_csv(near))
    ahead = start.next_release(plot)
    assert ahead["changed"] == [f"{NAME} (файл объекта)", f"{own.name} (таблица)"]
    assert ahead["clashes"] == len(house) + 1
    second = release.make(plot, "ГИП")
    (met,) = [c for c in second["clashes"] if c not in house]
    assert met.startswith(f"№ 2 Розетка, мест 2, {HALL}: 100 мм от прибора «Раковина»")
    assert release.verify(plot, 1) == []  # the first release keeps the object as it was


def test_the_objects_section_is_taken_and_returned_in_files_for_work(plot: Path) -> None:
    own = _electrics(plot)
    section_return.issue(plot, own)
    with _client(plot) as client:
        parts = client.get("/api/work-files", headers=FOREMAN).json()["sections"]
        assert [p["key"] for p in parts] == ["base", "electrics", "water", "ceilings", own.key]
        part = parts[-1]
        assert (part["title"], part["object"]) == (f"Электрика · {NAME}", NAME)
        assert part["note"].startswith("4 точки.") and not part["package"]
        assert part["makes"] == "листы ЭО" and parts[1]["object"] == ""
        assert [f["name"] for f in part["files"]] == list(own.files)
        table = client.get(part["files"][0]["url"], headers=FOREMAN)
        assert table.status_code == 200 and table.content[:2] == b"PK"
        # the house's row gives the house's file under the same route
        assert client.get(parts[1]["files"][0]["url"], headers=FOREMAN).status_code == 200
        stray = f"/api/work-files/file/{own.files[0]}"
        assert client.get(stray, headers=FOREMAN).status_code == 404  # not without its object
        assert client.get(f"{stray}?object=Нет", headers=FOREMAN).status_code == 404
        moved = [
            r if r.number != 2 else Row(**{**r.__dict__, "along": 900, "x": 23200}) for r in POINTS
        ]
        sent = client.post(
            "/api/section/returns",
            headers=FOREMAN,
            data={"section": own.key},
            files=[("files", ("точки.csv", section_files.rows_csv(moved).encode(), "text/csv"))],
        )
        assert sent.status_code == 200, sent.text
        came = sent.json()
        assert came["section"] == own.key and came["parts"][0]["title"] == "Изменено"
        waiting = client.get("/api/work-files", headers=FOREMAN).json()["sections"][-1]["waiting"]
        assert waiting["number"] == came["number"]
        job = client.post(
            f"/api/section/returns/{came['number']}/apply", headers=GIP, json={}
        ).json()
        assert job["title"] == f"Электрика · {NAME}: внести правку и пересобрать листы"
        assert _done(client, job)["status"] == "succeeded"
        last = client.get("/api/work-files", headers=FOREMAN).json()["sections"][-1]
        assert last["waiting"] is None and last["last_applied"]["number"] == came["number"]
    now = section_files.parse_csv((plot / own.table).read_text(encoding="utf-8"))
    assert next(r for r in now if r.number == 2).along == 900
