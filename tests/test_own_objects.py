"""The list of the objects led apart: who leads a building, which ports are free."""

from __future__ import annotations

from pathlib import Path

from karkas_ai.services import own_objects


def test_a_building_led_apart_is_found_by_the_name_of_its_house(tmp_path: Path) -> None:
    assert own_objects.registry(tmp_path) == {}
    assert own_objects.of_house(tmp_path, "Баня") is None
    own_objects.keep(
        tmp_path,
        {
            "bath": {
                "name": "Баня у реки",
                "code": "T-2",
                "house": "Баня",
                "http": 8201,
                "https": 8601,
            }
        },
    )
    found = own_objects.of_house(tmp_path, "Баня")
    assert found == {
        "key": "bath",
        "name": "Баня у реки",
        "code": "T-2",
        "http": 8201,
        "https": 8601,
    }
    assert own_objects.of_house(tmp_path, "Дом") is None
    # a portal never points at itself
    assert own_objects.of_house(tmp_path, "Баня", but=tmp_path / "bath" / "root") is None


def test_a_removed_object_frees_its_ports_and_nobody_shares_a_pair(tmp_path: Path) -> None:
    assert own_objects.free_ports({}, 8201, 8601) == (8201, 8601)
    second = {"b": {"http": 8202, "https": 8602}}
    assert own_objects.free_ports(second, 8201, 8601) == (8201, 8601)
    both = {**second, "a": {"http": 8201, "https": 8601}}
    assert own_objects.free_ports(both, 8201, 8601) == (8203, 8603)


def test_a_list_that_does_not_read_is_an_empty_one(tmp_path: Path) -> None:
    (tmp_path / own_objects.FILE).write_text("{", encoding="utf-8")
    assert own_objects.registry(tmp_path) == {}
