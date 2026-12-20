"""Engineering takeoff of the master Pascal project, computed on the server.

Reads what the ГИП placed in the Pascal editor — Pascal's own engineering runs (drain and vent
pipes, traps and fittings, ducts, fittings and registers, HVAC units, refrigerant lines) and
catalog devices (sockets, lights, sanitary fixtures, AC units) — and sums it by trade:
run lengths along their paths, counts of everything else.

Pascal sizes pipes and ducts in nominal US inches. They are converted to mm exactly
(1″ = 25.4 mm) and both are shown; no inch-to-metric catalogue matching is done here: that
choice belongs to the trade and is tagged [ASSUMPTION] in the output.
"""

from __future__ import annotations

import json
import math
from collections import defaultdict
from pathlib import Path
from typing import Any

from karkas_ai.services.pascal_models import NODE_KIND as OWN_MODEL_KIND

CATALOG_DIR = Path("src") / "karkas_ai" / "pascal_catalog"
INCH_MM = 25.4

TRADES = {
    "electrical": "Электрика и свет",
    "sanitary": "Водопровод и канализация",
    "climate": "Отопление, вентиляция, кондиционеры",
    "furniture": "Мебель и прочее",
}

_PIPE_SYSTEM = {"waste": "Канализационная труба", "vent": "Вентиляционный стояк канализации"}
_PIPE_MATERIAL = {"pvc": "ПВХ", "abs": "ABS", "cast-iron": "чугун"}
_DUCT_SYSTEM = {"supply": "приток", "return": "вытяжка"}
_DUCT_MATERIAL = {
    "sheet-metal": "листовой металл",
    "spiral": "спирально-навивной",
    "flex": "гибкий",
    "duct-board": "воздуховодная плита",
}
_TERMINAL = {
    "supply-register": "Приточная решётка",
    "diffuser": "Диффузор",
    "return-grille": "Вытяжная решётка",
}
_EQUIPMENT = {
    "furnace": "Теплогенератор (воздушный)",
    "air-handler": "Внутренний блок / вентустановка",
    "condenser": "Наружный блок",
}

ASSUMPTIONS = [
    "[ASSUMPTION] Размеры труб и воздуховодов — номинал редактора Pascal в дюймах (стандарт США), "
    "переведён в мм точно (1″ = 25,4 мм). Подбор ближайшего метрического типоразмера — за "
    "смежником.",
    "[ASSUMPTION] Длина трассы — сумма отрезков её оси по модели, без запаса на обрезку и "
    "соединения.",
]


def _catalog(repo_root: Path, name: str) -> Any:
    return json.loads((repo_root / CATALOG_DIR / name).read_text(encoding="utf-8"))


def _inches(value: Any) -> str:
    inch = float(value)
    text = f"{inch:g}".replace(".", ",")
    return f"{text}″ ({round(inch * INCH_MM)} мм)"


def _path_length_m(path: Any) -> float:
    if not isinstance(path, list):
        return 0.0
    points = [p for p in path if isinstance(p, list) and len(p) == 3]
    return sum(math.dist(a, b) for a, b in zip(points, points[1:], strict=False))


def _item_trade(asset_id: str, trades: list[dict[str, Any]]) -> str:
    for trade in trades:
        for base in trade["ids"]:
            suffix = asset_id[len(base) :]
            if asset_id == base or (
                asset_id.startswith(base) and len(suffix) == 9 and suffix[0] == "-"
            ):
                return str(trade["layer"])
    return "furniture"


def _pipe_spec(node: dict[str, Any]) -> str:
    material = _PIPE_MATERIAL.get(node.get("pipeMaterial", ""), "")
    return f"{material}, Ø {_inches(node.get('diameter', 2))}"


def _row(node: dict[str, Any]) -> tuple[str, str, str, str, float] | None:
    """(trade, name, spec, unit, quantity) of one engineering node of the editor."""
    kind = node.get("type")
    if kind == "pipe-segment":
        spec = _pipe_spec(node)
        name = _PIPE_SYSTEM.get(node.get("system", "waste"), "Труба")
        return "sanitary", name, spec, "м", _path_length_m(node.get("path"))
    if kind == "pipe-fitting":
        spec = _pipe_spec(node)
        if node.get("angle") is not None:
            spec += f", {node['angle']:g}°"
        return "sanitary", "Фасонная часть трубы", spec, "шт", 1
    if kind == "pipe-trap":
        return "sanitary", "Сифон", f"Ø {_inches(node.get('diameter', 2))}", "шт", 1
    if kind in ("duct-segment", "duct-fitting"):
        shape = node.get("shape", "round")
        size = (
            f"Ø {_inches(node.get('diameter', 6))}"
            if shape == "round"
            else f"{_inches(node.get('width', 14))} × {_inches(node.get('height', 8))}"
        )
        system = _DUCT_SYSTEM.get(node.get("system", "supply"), "")
        material = _DUCT_MATERIAL.get(node.get("ductMaterial", ""), "")
        spec = ", ".join(x for x in (system, material, size) if x)
        if kind == "duct-segment":
            return "climate", "Воздуховод", spec, "м", _path_length_m(node.get("path"))
        return "climate", "Фасонная часть воздуховода", spec, "шт", 1
    if kind == "duct-terminal":
        name = _TERMINAL.get(node.get("terminalType", ""), "Решётка")
        w, d = node.get("width"), node.get("depth")
        spec = f"{round(w * 1000)} × {round(d * 1000)} мм" if w and d else ""
        return "climate", name, spec, "шт", 1
    if kind == "hvac-equipment":
        name = _EQUIPMENT.get(node.get("equipmentType", ""), "Климатическое оборудование")
        dims = [node.get(k) for k in ("width", "depth", "height")]
        spec = " × ".join(str(round(v * 1000)) for v in dims if v) + " мм" if all(dims) else ""
        return "climate", name, spec, "шт", 1
    if kind == "lineset":
        spec = (
            f"газ Ø {_inches(node.get('suctionDiameter', 0.875))}, "
            f"жидкость Ø {_inches(node.get('liquidDiameter', 0.375))}"
        )
        if node.get("insulated"):
            spec += ", в изоляции"
        return "climate", "Фреоновая трасса", spec, "м", _path_length_m(node.get("path"))
    if kind == "liquid-line":
        spec = f"медь Ø {_inches(node.get('diameter', 0.375))}"
        return "climate", "Жидкостная линия", spec, "м", _path_length_m(node.get("path"))
    return None


def compute_takeoff(repo_root: Path, scene: dict[str, Any]) -> dict[str, Any]:
    """Sum a scene's placed nodes by trade; `scene` is a Pascal scene graph ({nodes, ...})."""
    names: dict[str, str] = _catalog(repo_root, "item-names-ru.json")
    trades: list[dict[str, Any]] = _catalog(repo_root, "item-trades.json")
    sums: dict[tuple[str, str, str, str], float] = defaultdict(float)
    nodes = scene.get("nodes") if isinstance(scene.get("nodes"), dict) else {}
    for node in nodes.values():
        if not isinstance(node, dict):
            continue
        if node.get("type") == "item":
            asset = node.get("asset") if isinstance(node.get("asset"), dict) else {}
            asset_id = str(asset.get("id", ""))
            base = asset_id[:-9] if len(asset_id) > 9 and asset_id[-9] == "-" else asset_id
            name = names.get(asset_id) or names.get(base) or str(asset.get("name") or asset_id)
            sums[(_item_trade(asset_id, trades), name, "", "шт")] += 1
            continue
        metadata = node.get("metadata") if isinstance(node.get("metadata"), dict) else {}
        if node.get("type") == "imported-mesh" and metadata.get("kind") == OWN_MODEL_KIND:
            # an own model the ГИП uploaded (services/pascal_models): one piece each
            sums[("furniture", str(node.get("name") or "Своя модель"), "своя модель", "шт")] += 1
            continue
        row = _row(node)
        if row is not None:
            trade, name, spec, unit, qty = row
            sums[(trade, name, spec, unit)] += qty
    order = list(TRADES)
    rows = [
        {
            "trade": trade,
            "trade_label": TRADES[trade],
            "name": name,
            "spec": spec,
            "unit": unit,
            "quantity": round(qty, 2) if unit == "м" else int(qty),
        }
        for (trade, name, spec, unit), qty in sorted(
            sums.items(), key=lambda kv: (order.index(kv[0][0]), kv[0][1], kv[0][2])
        )
    ]
    return {"rows": rows, "assumptions": ASSUMPTIONS}


def takeoff_workbook(takeoff: dict[str, Any], *, variant: str, saved_at: str) -> bytes:
    """The takeoff as a draft .xlsx: a ЧЕРНОВИК banner, rows by trade, the assumptions."""
    from io import BytesIO

    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill

    wb = Workbook()
    ws = wb.active
    ws.title = "Ведомость инженерии"
    ws.append(["ЧЕРНОВИК — НЕ ДЛЯ ПРОИЗВОДСТВА"])
    ws["A1"].font = Font(bold=True, color="B91C1C", size=13)
    ws.append([f"Ведомость инженерии по расстановке «{variant}» (сохранена {saved_at})"])
    ws.append(["Источник: вариант «Обставить», D01; размеры и длины — по модели."])
    ws.append([])
    header = ["Раздел", "Наименование", "Характеристика", "Ед.", "Кол-во"]
    ws.append(header)
    for cell in ws[ws.max_row]:
        cell.font = Font(bold=True)
        cell.fill = PatternFill("solid", fgColor="E5E7EB")
    for row in takeoff["rows"]:
        ws.append([row["trade_label"], row["name"], row["spec"], row["unit"], row["quantity"]])
        ws.cell(ws.max_row, 5).number_format = "0.00" if row["unit"] == "м" else "0"
    ws.append([])
    for note in takeoff["assumptions"]:
        ws.append([note])
        ws.cell(ws.max_row, 1).alignment = Alignment(wrap_text=False)
    for col, width in zip("ABCDE", (34, 36, 48, 6, 10), strict=True):
        ws.column_dimensions[col].width = width
    out = BytesIO()
    wb.save(out)
    return out.getvalue()
