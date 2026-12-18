"""Испытание отдельных функций модулей на маленьких выдуманных примерах.

Запуск:  scripts/run.sh python scripts/freecad/check_modules.py      (входит в scripts/verify.sh, в том числе --fast)

Зачем: остальные проверки сквозные — на одном доме. Ошибка в одной функции (склейка граней,
размерная цепочка, очистка треугольников) в них видна, только если случайно изменит итоговые
счётчики. Здесь у каждой функции свой пример, ответ для которого посчитан руками.
Все числа в этом файле выдуманы: это не размеры дома.

Модуль Blender (scripts/blender/bl_common.py) испытывается там, где есть Blender:
в scripts/blender/open_model_blender.py.
"""
import json
import os
import struct
import sys

sys.path.insert(0, os.path.join(os.environ["DH_ROOT"], "scripts"))
sys.path.insert(0, os.path.join(os.environ["DH_ROOT"], "scripts", "freecad"))
import dhlib
import numpy as np

import ifc_kit
import ifc_section
import plan_table
import plan_rooms
import rects
import reference_map as rm
import sheet_kit
import sketchup_dae as sd
import sketchup_slice as ss

W1, P1 = "TEST_E1_Wall_01", "TEST_E1_Partition_01"
TABLE = {
    W1: {"тип": "несущая", "вдоль": "x", "линия": "-Y", "координата": "0", "начало": "0", "конец": "6000", "наружу": "-Y"},
    P1: {"тип": "перегородка", "вдоль": "y", "линия": "ось", "координата": "3000", "начало": W1, "конец": "4000", "наружу": "нет"},
    W1 + "_Opening_01": {"привязка": "1000", "ширина": "1200", "высота": "1400", "низ": "900", "заполнение": "окно",
                         "элемент": "TEST_E1_Window_01"},
    W1 + "_Opening_02": {"привязка": "4000", "ширина": "900", "высота": "2100", "низ": "0", "заполнение": "нет"},
}
THICKNESS = {"несущая": 400.0, "перегородка": 100.0}


def refuses(func, *args):
    """Функция обязана отказаться (ValueError), а не вернуть что-нибудь."""
    try:
        func(*args)
    except ValueError:
        return True
    return False


def same(got, want):
    if isinstance(want, np.ndarray):
        return isinstance(got, np.ndarray) and got.shape == want.shape and bool(np.allclose(got, want, atol=1e-9))
    if isinstance(want, float):
        return abs(got - want) < 1e-9
    return got == want


def report(module, samples):
    """Одна проверка на модуль: все примеры (что проверяем, получено, ожидалось) обязаны сойтись."""
    failed = ["%s: получено %s, ожидалось %s" % (what, got, want) for what, got, want in samples if not same(got, want)]
    for line in failed:
        dhlib.log("ПРИМЕР НЕ ПРОШЁЛ:", module, "—", line)
    dhlib.check(not failed, "функции модуля %s на маленьких примерах: примеров %d, не прошло %d" % (module, len(samples), len(failed)))


def table_walls(table):
    rows = [[name, f, v, "предварительно", "проверочный пример", ""] for name, fields in table.items() for f, v in fields.items()]
    records, bad = plan_table.parse(plan_table.rows_to_text(rows))
    walls, bad2 = plan_table.resolve(records, "TEST", THICKNESS.get)
    return {w.name: w for w in walls}, bad + bad2


def chain_text(w, walls):
    segs, bad = plan_table.chain(w, list(walls.values()))
    return ["%s %s…%s" % (s.kind, plan_table.fmt(s.a0), plan_table.fmt(s.a1)) for s in segs], bad


def plan_table_samples():
    walls, bad = table_walls(TABLE)
    chain_w, bad_w = chain_text(walls[W1], walls)
    chain_p, bad_p = chain_text(walls[P1], walls)
    clash = dict(TABLE)
    clash[W1 + "_Opening_02"] = dict(TABLE[W1 + "_Opening_02"], привязка="2900")      # проём попал на примыкание перегородки
    walls_c, _ = table_walls(clash)
    chain_c, bad_c = chain_text(walls_c[W1], walls_c)
    return [
        ("число с точкой", plan_table.number("12.5"), 12.5),
        ("отрицательное число", plan_table.number("-3"), -3.0),
        ("запятая вместо точки — не число", plan_table.number("12,5"), None),
        ("число с пробелом — не число", plan_table.number("1 200"), None),
        ("имя стены — не число", plan_table.number(W1), None),
        ("запись целого без нулей", plan_table.fmt(1200.0), "1200"),
        ("запись дробного", plan_table.fmt(12.5), "12.5"),
        ("запись суммы 0,1 + 0,2 без хвоста", plan_table.fmt(0.1 + 0.2), "0.3"),
        ("марка стены", plan_table.mark("EH_E1_Wall_05"), "С5"),
        ("марка перегородки", plan_table.mark("EH_E1_Partition_03"), "П3"),
        ("марка окна", plan_table.mark("EH_E1_Window_07"), "О7"),
        ("марка двери", plan_table.mark("EH_E1_Door_12"), "Д12"),
        ("марка проёма без заполнения", plan_table.mark("EH_E1_Wall_05_Opening_01"), "С5.1"),
        ("имя не по стандарту — отказ от марки", refuses(plan_table.mark, "EH_E1_Slab_01"), True),
        ("разбор образца таблицы без нарушений", bad, []),
        ("стена по грани −Y: середина толщины", walls[W1].c, 200.0),
        ("прямоугольник стены в плане", walls[W1].rect(), (0.0, 0.0, 6000.0, 400.0)),
        ("перегородка начинается от ближней грани стены", walls[P1].a0, 400.0),
        ("прямоугольник перегородки по оси", walls[P1].rect(), (2950.0, 400.0, 3050.0, 4000.0)),
        ("габарит постройки по наружным граням стен", plan_table.outline(list(walls.values())), (0.0, 0.0, 6000.0, 4000.0)),
        ("проём: от начала стены", (walls[W1].openings[0].a0, walls[W1].openings[0].a1), (1000.0, 2200.0)),
        ("проём: по высоте", (walls[W1].openings[0].z0, walls[W1].openings[0].z1), (900.0, 2300.0)),
        ("размерная цепочка стены с двумя проёмами и перегородкой", chain_w,
         ["простенок 0…1000", "проём 1000…2200", "простенок 2200…2950", "стена 2950…3050", "простенок 3050…4000",
          "проём 4000…4900", "простенок 4900…6000"]),
        ("цепочка стены без нарушений", bad_w, []),
        ("цепочка перегородки без проёмов", (chain_p, bad_p), (["простенок 400…4000"], [])),
        ("цепочка: проём на примыкании перегородки — нарушение", len(bad_c), 1),
        ("цепочка при наложении: простенок идёт от дальнего из двух концов", chain_c[-1], "простенок 3800…6000"),
    ]


def glb_bytes(magic, version, chunk_type, scene):
    body = json.dumps(scene).encode("utf-8")
    return magic + struct.pack("<II", version, sd.GLB_HEADER + sd.GLB_CHUNK_HEADER + len(body)) + struct.pack("<I4s", len(body), chunk_type) + body


def glb_file(name, data):
    path = os.path.join(dhlib.out_dir("check"), name)
    with open(path, "wb") as fh:
        fh.write(data)
    return path


def tiny_model():
    """Модель из двух узлов: у узла «дом» один треугольник, у вложенного «окно» — ещё один. Единица файла — 0,5 м."""
    m = sd.Model()
    m.unit_m = 0.5
    for gid, z in (("g_house", 0.0), ("g_window", 1.0)):
        geo = sd.Geometry(gid)
        geo.positions = np.array([[0.0, 0.0, z], [2.0, 0.0, z], [0.0, 2.0, z]])
        geo.triangles = [("sym", np.array([[0, 1, 2]]))]
        m.geometries[gid] = geo
    shift = np.eye(4)
    shift[0, 3] = 10.0                                  # корень сдвинут на 10 единиц по X
    m.root = sd.Node("root", shift)
    house = sd.Node("дом", np.eye(4))
    house.geoms = [("g_house", {"sym": "brick"})]
    lift = np.eye(4)
    lift[2, 3] = 3.0                                    # окно поднято на 3 единицы над домом
    window = sd.Node("окно", lift)
    window.geoms = [("g_window", {"sym": "glass"})]
    house.children = [window]
    m.root.children = [house]
    return m, house


def sketchup_dae_samples():
    scene = {"asset": {"generator": "пример"}, "nodes": [{"name": "Старый дом: окна"}, {"name": "group_4"}, {}],
             "materials": [{"name": "Кирпич (красный)"}]}
    good = glb_file("sample.glb", glb_bytes(b"glTF", sd.GLB_VERSION, b"JSON", scene))
    face = np.array([[0.0, 0.0, 0.0], [30.0, 0.0, 0.0], [0.0, 40.0, 0.0]])
    other = face + np.array([0.0, 0.0, 500.0])
    sliver = np.array([[0.0, 0.0, 0.0], [10.0, 0.0, 0.0], [20.0, 0.0, 0.0]])       # три точки на одной прямой
    tris = np.array([face, face[::-1], sliver, other])
    kept, kept_m, dup, degen = sd.dedup(tris, np.array(["a", "b", "c", "d"], dtype=object))
    m, house = tiny_model()
    own, own_m = sd.node_tris(m, house, m.root.matrix, own_only=True)
    full, full_m = sd.node_tris(m, house, m.root.matrix)
    paths = [(p, tuple(w[:3, 3])) for _, w, p in sd.walk(m.root)]
    return [
        ("имя, как его портит экспортёр DAE", sd.sanitize("Старый дом: окна"), "Старый_дом__окна"),
        ("GLB: сцена читается", sd.glb_json(good), scene),
        ("GLB: исходные имена по испорченным", sd.original_names(good),
         {"Старый_дом__окна": "Старый дом: окна", "group_4": "group_4", "Кирпич__красный_": "Кирпич (красный)"}),
        ("GLB: чужой заголовок — отказ", refuses(sd.glb_json, glb_file("bad_magic.glb", glb_bytes(b"glTX", sd.GLB_VERSION, b"JSON", scene))), True),
        ("GLB: версия 1 — отказ", refuses(sd.glb_json, glb_file("bad_version.glb", glb_bytes(b"glTF", 1, b"JSON", scene))), True),
        ("GLB: первый блок не JSON — отказ", refuses(sd.glb_json, glb_file("bad_chunk.glb", glb_bytes(b"glTF", sd.GLB_VERSION, b"BIN\x00", scene))), True),
        ("площадь треугольника с катетами 30 и 40", sd.triangle_area(np.array([face])), np.array([600.0])),
        ("очистка: остались лицо и вторая грань", kept, np.array([face, other])),
        ("очистка: материалы оставшихся — по порядку файла", list(kept_m), ["a", "d"]),
        ("очистка: изнанок 1, вырожденных 1", (dup, degen), (1, 1)),
        ("очистка пустого набора", sd.dedup(np.zeros((0, 3, 3)), np.array([], dtype=object))[2:], (0, 0)),
        ("обход: мировые сдвиги узлов", paths,
         [(("root",), (10.0, 0.0, 0.0)), (("root", "дом"), (10.0, 0.0, 0.0)), (("root", "дом", "окно"), (10.0, 0.0, 3.0))]),
        ("число треугольников узла с потомками", sd.count_triangles(m, house), 2),
        ("собственные грани узла: в миллиметрах, со сдвигом корня", own,
         np.array([[[5000.0, 0.0, 0.0], [6000.0, 0.0, 0.0], [5000.0, 1000.0, 0.0]]])),
        ("собственные грани узла: материал", list(own_m), ["brick"]),
        ("грани узла с потомками: отметки вершин", sorted(set(full[:, :, 2].ravel().tolist())), [0.0, 2000.0]),
        ("грани узла с потомками: материалы", sorted(full_m), ["brick", "glass"]),
        ("узел без граней", sd.node_tris(m, m.root, np.eye(4), own_only=True)[0].shape, (0, 3, 3)),
        ("служебное имя экспортёра", (sd.is_noise_name("group_12"), sd.is_noise_name("Старый дом")), (True, False)),
    ]


def reference_map_samples():
    m, _ = tiny_model()
    box = (5000.0, 0.0, 0.0, 6000.0, 1000.0, 2000.0)       # дом из tiny_model вместе с окном, мм
    m.root.children.append(sd.Node("пусто", np.eye(4)))
    twin, _ = tiny_model()
    twin.root.children.append(sd.Node("дом", np.eye(4)))

    def problems(model, table):
        return len(rm.service_problems(model, 0.5, table))

    return [
        ("паспорт группы: треугольники и габарит", rm.passport(m, m.root.children[0]), (2, box)),
        ("паспорт группы без граней", rm.passport(m, m.root.children[1]), (0, None)),
        ("та самая группа — нарушений нет", problems(m, {"дом": ("дом", 2, box)}), 0),
        ("габарит в пределах допуска — нарушений нет", problems(m, {"дом": ("дом", 2, (5000.4,) + box[1:])}), 0),
        ("другое число треугольников — нарушение", problems(m, {"дом": ("дом", 3, box)}), 1),
        ("тот же счёт, но габарит сдвинут на 4 мм — нарушение", problems(m, {"дом": ("дом", 2, (5004.0,) + box[1:])}), 1),
        ("группы с таким именем нет — нарушение", problems(m, {"дом": ("group_9", 2, box)}), 1),
        ("две группы с одним именем — нарушение", problems(twin, {"дом": ("дом", 2, box)}), 1),
        ("служебное имя по роли", rm.service("стены старого дома"), rm.SERVICE_GROUPS["стены старого дома"][0]),
        ("правило раскладки находит группу по служебному имени", rm.top_rule(rm.service("автомобиль"))[3], "drop"),
        ("у каждой служебной группы есть правило раскладки",
         [role for role, (name, _, _) in rm.SERVICE_GROUPS.items() if rm.top_rule(name) is None], []),
    ]


def sketchup_slice_samples():
    def quad(a, b, c, d):
        return [np.array([a, b, c], dtype=float), np.array([a, c, d], dtype=float)]

    wall_plus = quad((1000, 0, 0), (1000, 2000, 0), (1000, 2000, 3000), (1000, 0, 3000))      # грань X = 1000, нормаль +X
    wall_minus = quad((0, 500, 0), (2000, 500, 0), (2000, 500, 3000), (0, 500, 3000))         # грань Y = 500, нормаль −Y
    floor = quad((0, 0, 1500), (4000, 0, 1500), (4000, 4000, 1500), (0, 4000, 1500))          # пол: не вертикальная
    low = quad((3000, 0, 0), (3000, 2000, 0), (3000, 2000, 900), (3000, 0, 900))              # подоконная часть: ниже среза
    skew = quad((0, 0, 0), (2000, 2000, 0), (2000, 2000, 3000), (0, 0, 3000))                 # стена под 45°: не вдоль осей
    raw = ss.face_segments(wall_plus + wall_minus + floor + low + skew, 1500.0)
    return [
        ("срез: найдены только две грани вдоль осей (по два треугольника)", raw,
         [("x", 1000.0, 0.0, 2000.0, 1)] * 2 + [("y", 500.0, 0.0, 2000.0, -1)] * 2),
        ("склейка: треугольники одной грани — один отрезок", ss.merge(raw), [("x", 1000.0, 0.0, 2000.0, 1), ("y", 500.0, 0.0, 2000.0, -1)]),
        ("склейка: стык в 1 мм клеится, разрыв в 500 мм — нет, другая сторона стены — отдельно",
         ss.merge([("x", 1000.0, 0.0, 2000.0, 1), ("x", 1000.0, 2001.0, 3000.0, 1), ("x", 1000.0, 3500.0, 4000.0, 1),
                   ("x", 1000.0, 0.0, 500.0, -1)]),
         [("x", 1000.0, 0.0, 3000.0, 1), ("x", 1000.0, 3500.0, 4000.0, 1), ("x", 1000.0, 0.0, 500.0, -1)]),
        ("склейка: порядок отрезков на входе не важен",
         ss.merge([("y", 0.0, 900.0, 1500.0, 1), ("y", 0.0, 0.0, 1000.0, 1)]), [("y", 0.0, 0.0, 1500.0, 1)]),
    ]


def ifc_kit_samples():
    a = ifc_kit.stable_guid("пример.ifc", "IfcWall|TEST_E1_Wall_01")
    return [
        ("GlobalId: 22 знака", len(a), 22),
        ("GlobalId: тот же ключ — тот же номер", ifc_kit.stable_guid("пример.ifc", "IfcWall|TEST_E1_Wall_01"), a),
        ("GlobalId: другой элемент — другой номер", ifc_kit.stable_guid("пример.ifc", "IfcWall|TEST_E1_Wall_02") != a, True),
        ("GlobalId: другой файл — другой номер", ifc_kit.stable_guid("другой.ifc", "IfcWall|TEST_E1_Wall_01") != a, True),
    ]


SELF_TESTED = (("rects", rects), ("plan_rooms", plan_rooms), ("ifc_section", ifc_section), ("sheet_kit", sheet_kit))


def main():
    for name, module in SELF_TESTED:      # модули, которые испытывают себя сами (функция self_test)
        failed, n = module.self_test()
        for line in failed:
            dhlib.log("ПРИМЕР НЕ ПРОШЁЛ: %s —" % name, line)
        dhlib.check(not failed, "функции модуля %s на маленьких примерах: примеров %d, не прошло %d" % (name, n, len(failed)))
    report("plan_table", plan_table_samples())
    report("sketchup_dae", sketchup_dae_samples())
    report("reference_map", reference_map_samples())
    report("sketchup_slice", sketchup_slice_samples())
    report("ifc_kit", ifc_kit_samples())


if __name__ == "__main__":
    dhlib.run(main)
