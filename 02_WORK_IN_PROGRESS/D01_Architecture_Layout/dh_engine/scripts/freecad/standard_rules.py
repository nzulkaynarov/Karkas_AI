"""Правила стандарта оформления (docs/standard.md), которые на языке требований IDS не записать. Модуль, сам не запускается.

Правил семь: схема IFC4, метры, уникальные имена элементов и материалов, постоянные GlobalId и заголовок,
слой из перечня стандарта, нулевое размещение. Записаны они только здесь, а вызываются в двух местах:
  * сборка (build_eh.py, convert_reference.py) — до того, как файл попадёт в model/: файл не по этим правилам туда не ляжет;
  * scripts/blender/check_standard.py — вместе с правилами из docs/standard.ids; там же каждое правило испытано порчей модели.
Правила из docs/standard.ids (имена по шаблону, описание, материал, место, источник) проверяет только check_standard.py:
модуль ifctester есть лишь в питоне Blender.
"""
import collections

import ifcopenshell.util.element as ue
import ifcopenshell.util.placement as up
import numpy as np

import ifc_kit
import reference_map as rm

# Правила вне IDS: так они называются в сообщениях
SCHEMA, UNIT, UNIQUE, UNIQUE_MATERIAL, STABLE, LAYER, PLACEMENT = (
    "Схема IFC4", "Единица длины", "Уникальное имя", "Уникальное имя материала", "Постоянный GlobalId", "Слой элемента", "Нулевое размещение")
RULES = (SCHEMA, UNIT, UNIQUE, UNIQUE_MATERIAL, STABLE, LAYER, PLACEMENT)
LAYERS = sorted(v for k, v in vars(rm).items() if k.startswith("L_"))       # перечень слоёв стандарта (раздел 7) — в reference_map.py


def elements(f):
    """Элементы модели, к которым относится стандарт: всё, кроме проёмов (у них своё правило имени)."""
    return [e for e in f.by_type("IfcElement") if not e.is_a("IfcOpeningElement")]


def problems(f, file_name):
    """Нарушения правил стандарта, которые на языке IDS не записать: [строки «правило: что не так»].
    f — открытый файл IFC, file_name — имя, под которым он хранится (по нему считаются постоянные GlobalId)."""
    bad = []
    if f.schema != "IFC4":
        bad.append("%s: файл в схеме %s" % (SCHEMA, f.schema))
    units = [(u.Prefix, u.Name) for u in f.by_type("IfcSIUnit") if u.UnitType == "LENGTHUNIT"]
    if units != [(None, "METRE")]:
        bad.append("%s: должна быть одна — метр, а в файле %s" % (UNIT, units or "нет"))
    for name, n in collections.Counter(e.Name for e in f.by_type("IfcElement")).items():
        if n > 1:
            bad.append("%s: имя %s носят %d элемента" % (UNIQUE, name, n))
    for name, n in collections.Counter(m.Name for m in f.by_type("IfcMaterial")).items():
        if n > 1:
            bad.append("%s: материалов с именем «%s» — %d" % (UNIQUE_MATERIAL, name, n))
    bad += ["%s: %s" % (STABLE, what) for what in ifc_kit.stable_problems(f, file_name)]
    for e in elements(f):
        layers = [layer.Name for layer in ue.get_layers(f, e)]
        if len(layers) != 1 or layers[0] not in LAYERS:
            bad.append("%s: у %s слои %s — нужен один из перечня стандарта" % (LAYER, e.Name, layers or "не заданы"))
        if not np.allclose(up.get_local_placement(e.ObjectPlacement), np.eye(4), atol=1e-9):        # 4: матрица размещения 4 × 4
            bad.append("%s: у %s размещение сдвинуто или повёрнуто" % (PLACEMENT, e.Name))
    return bad
