"""Чтение экспорта SketchUp в COLLADA (reference/exports/yangibazar.dae).

Почему DAE: из всех экспортов только в нём сохранились и дерево групп SketchUp с именами,
и материалы, и геометрия. IFC из SketchUp — безымянная сетка, в GLB дерево перемешано.
Имена в DAE «испорчены» экспортёром (пробелы и знаки заменены на «_»); исходные имена
восстанавливаются по GLB, где они записаны как есть (функция original_names).

Используют: scripts/freecad/audit_reference.py и scripts/freecad/convert_reference.py.
Зависит только от стандартной библиотеки и numpy — работает в режиме `python`.
"""
import json
import os
import re
import struct
import urllib.parse
import xml.etree.ElementTree as ET

import numpy as np

NS = "{http://www.collada.org/2005/11/COLLADASchema}"
GLB_HEADER = 12          # байт в заголовке GLB: знак «glTF», версия, длина файла
GLB_CHUNK_HEADER = 8     # байт в заголовке блока GLB: длина, тип
GLB_VERSION = 2
MM_PER_M = 1000.0
MIN_AREA_MM2 = 1.0       # вырожденный треугольник — меньше этой площади (стандарт, п. 8)


def sanitize(name):
    """Так экспортёр DAE SketchUp портит имена: всё, кроме букв, цифр, «.», «-», «_», → «_»."""
    return re.sub(r"[^\w.\-]", "_", name)


def glb_json(glb_path):
    """Описание сцены из файла GLB (первый блок, JSON) словарём. Не GLB версии 2 — ValueError."""
    with open(glb_path, "rb") as fh:
        magic, version, _length = struct.unpack("<4sII", fh.read(GLB_HEADER))
        if magic != b"glTF" or version != GLB_VERSION:
            raise ValueError("%s: не GLB версии %d (заголовок %r, версия %s)" % (glb_path, GLB_VERSION, magic, version))
        chunk_len, chunk_type = struct.unpack("<I4s", fh.read(GLB_CHUNK_HEADER))
        if chunk_type != b"JSON":
            raise ValueError("%s: первый блок GLB не JSON, а %r" % (glb_path, chunk_type))
        return json.loads(fh.read(chunk_len))


def original_names(glb_path):
    """Словарь «имя из DAE» → «исходное имя из SketchUp» по именам узлов GLB."""
    g = glb_json(glb_path)
    out = {}
    for nd in g["nodes"] + g.get("materials", []):   # имена узлов и материалов
        name = nd.get("name")
        if name:
            out.setdefault(sanitize(name), name)
    return out


class Material:
    def __init__(self, mid, name):
        self.id = mid
        self.name = name          # имя из DAE (испорченное экспортёром)
        self.color = None         # (r, g, b) 0..1, если задан цветом
        self.texture = None       # абсолютный путь к картинке, если задан текстурой
        self.transparency = 0.0   # 0 — непрозрачный, 1 — полностью прозрачный


class Geometry:
    def __init__(self, gid):
        self.id = gid
        self.positions = None     # массив N×3, единицы файла
        self.triangles = []       # [(символ материала, массив M×3 индексов вершин)]
        self.lines = 0            # число отрезков (рёбра SketchUp; в 3D-модель не идут)


class Node:
    def __init__(self, name, matrix):
        self.name = name or ""
        self.matrix = matrix      # 4×4, локальная, единицы файла
        self.geoms = []           # [(geom_id, {символ: material_id})]
        self.children = []
        self.definition = None    # имя определения, если узел — вхождение компонента


class Model:
    def __init__(self):
        self.unit_m = None        # метров в единице файла
        self.materials = {}
        self.geometries = {}
        self.root = None
        self.camera_nodes = []
        self.empty_geometries = []  # id геометрий без вершин (мусор экспорта)


def _matrix(el):
    m = el.find(NS + "matrix")
    if m is None:
        return np.eye(4)
    return np.array([float(v) for v in m.text.split()]).reshape(4, 4)


def _floats(text):
    return np.array(text.split(), dtype=np.float64)


def _effects(root, images):
    """id эффекта → (цвет, текстура, прозрачность, только_для_линий)."""
    effects = {}
    for eff in root.find(NS + "library_effects"):
        prof = eff.find(NS + "profile_COMMON")
        params = {}
        for np_ in prof.findall(NS + "newparam"):
            surf = np_.find(NS + "surface/" + NS + "init_from")
            samp = np_.find(NS + "sampler2D/" + NS + "source")
            params[np_.get("sid")] = surf.text if surf is not None else samp.text
        shader = prof.find(NS + "technique")[0]
        # <constant> SketchUp пишет только для цвета рёбер (edge_color…): граней с ним нет
        lines_only = shader.tag == NS + "constant"
        color, texture, transp = None, None, 0.0
        diff = shader.find(NS + "diffuse")
        if diff is not None:
            c = diff.find(NS + "color")
            t = diff.find(NS + "texture")
            if c is not None:
                rgba = [float(v) for v in c.text.split()]
                color = tuple(rgba[:3])
                # Прозрачность SketchUp кладёт в альфу цвета диффузии (opaque="RGB_ZERO")
                transp = 1.0 - rgba[3] if len(rgba) > 3 else 0.0
            if t is not None:
                surface = params.get(params.get(t.get("texture")))
                texture = images.get(surface)
        effects[eff.get("id")] = (color, texture, round(transp, 3), lines_only)
    return effects


def load(dae_path):
    root = ET.parse(dae_path).getroot()
    model = Model()
    model.unit_m = float(root.find(NS + "asset/" + NS + "unit").get("meter"))
    base = os.path.dirname(dae_path)

    images = {}
    for im in root.find(NS + "library_images"):
        rel = urllib.parse.unquote(im.find(NS + "init_from").text)
        images[im.get("id")] = os.path.join(base, rel)
    effects = _effects(root, images)

    for m in root.find(NS + "library_materials"):
        mat = Material(m.get("id"), m.get("name"))
        mat.color, mat.texture, mat.transparency, mat.lines_only = \
            effects[m.find(NS + "instance_effect").get("url")[1:]]
        model.materials[mat.id] = mat

    for g in root.find(NS + "library_geometries"):
        geo = Geometry(g.get("id"))
        mesh = g.find(NS + "mesh")
        if mesh is None or mesh.find(NS + "vertices") is None:
            # Пустая геометрия: в SketchUp это группа или компонент без граней
            geo.positions = np.zeros((0, 3))
            model.geometries[geo.id] = geo
            model.empty_geometries.append(geo.id)
            continue
        sources = {s.get("id"): s for s in mesh.findall(NS + "source")}
        pos_src = [i for i in mesh.find(NS + "vertices").findall(NS + "input")
                   if i.get("semantic") == "POSITION"][0].get("source")[1:]
        # (ElementTree не понимает предикаты [@attr='x'] вместе с пространством имён в пути)
        geo.positions = _floats(sources[pos_src].find(NS + "float_array").text).reshape(-1, 3)
        for tri in mesh.findall(NS + "triangles"):
            inputs = tri.findall(NS + "input")
            stride = max(int(i.get("offset")) for i in inputs) + 1
            voff = int([i for i in inputs if i.get("semantic") == "VERTEX"][0].get("offset"))
            p = np.array(tri.find(NS + "p").text.split(), dtype=np.int64)
            geo.triangles.append((tri.get("material"), p[voff::stride].reshape(-1, 3)))
        for ln in mesh.findall(NS + "lines"):
            geo.lines += int(ln.get("count"))
        model.geometries[geo.id] = geo

    library = {n.get("id"): n for n in root.find(NS + "library_nodes").findall(NS + "node")}

    def build(el):
        node = Node(el.get("name"), _matrix(el))
        for ig in el.findall(NS + "instance_geometry"):
            binding = {im.get("symbol"): im.get("target")[1:] for im in ig.iter(NS + "instance_material")}
            node.geoms.append((ig.get("url")[1:], binding))
        for inst in el.findall(NS + "instance_node"):
            lib = library[inst.get("url")[1:]]
            child = build(lib)
            child.matrix = np.eye(4)     # определение компонента лежит в своих координатах
            child.definition = lib.get("name")
            node.children.append(child)
        for ch in el.findall(NS + "node"):
            if ch.find(NS + "instance_camera") is not None:
                model.camera_nodes.append(ch.get("name"))
                continue
            node.children.append(build(ch))
        return node

    scene = root.find(NS + "library_visual_scenes")[0]
    model.root = build(scene.find(NS + "node"))
    return model


def walk(node, matrix=None, path=()):
    """Обход с накоплением матриц: (узел, мировая матрица, путь имён)."""
    m = node.matrix if matrix is None else matrix @ node.matrix
    p = path + (node.name,)
    yield node, m, p
    for ch in node.children:
        yield from walk(ch, m, p)


def triangles_world(model, node, matrix):
    """Треугольники узла и всех потомков в мировых координатах, в миллиметрах.

    matrix — мировая матрица РОДИТЕЛЯ узла. Возвращает {material_id: массив K×3×3}.
    """
    out = {}
    scale = model.unit_m * MM_PER_M
    for nd, m, _ in walk(node, matrix):
        for gid, binding in nd.geoms:
            geo = model.geometries[gid]
            if not geo.triangles:
                continue
            pts = (np.c_[geo.positions, np.ones(len(geo.positions))] @ m.T)[:, :3] * scale
            for symbol, idx in geo.triangles:
                out.setdefault(binding.get(symbol), []).append(pts[idx])
    return {k: np.concatenate(v) for k, v in out.items()}


def count_triangles(model, node):
    """Число треугольников узла с потомками (с учётом повторных вхождений компонентов)."""
    n = 0
    for nd, _, _ in walk(node):
        for gid, _ in nd.geoms:
            n += sum(len(idx) for _, idx in model.geometries[gid].triangles)
    return n


def triangle_area(tris):
    """Площади треугольников: массив K×3×3 → K (в квадрате единиц координат)."""
    return 0.5 * np.linalg.norm(np.cross(tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0]), axis=1)


def node_tris(model, node, parent_world, own_only=False):
    """(tris K×3×3 в мм, mats K) узла с потомками (или только его собственных граней).

    parent_world — мировая матрица РОДИТЕЛЯ узла; mats — id материала DAE у каждого треугольника.
    """
    if own_only:
        world = parent_world @ node.matrix
        scale = model.unit_m * MM_PER_M
        parts, labels = [], []
        for gid, binding in node.geoms:
            geo = model.geometries[gid]
            if not geo.triangles:
                continue
            pts = (np.c_[geo.positions, np.ones(len(geo.positions))] @ world.T)[:, :3] * scale
            for symbol, idx in geo.triangles:
                parts.append(pts[idx])
                labels += [binding.get(symbol)] * len(idx)
        if not parts:
            return np.zeros((0, 3, 3)), np.array([], dtype=object)
        return np.concatenate(parts), np.array(labels, dtype=object)
    by_mat = triangles_world(model, node, parent_world)
    if not by_mat:
        return np.zeros((0, 3, 3)), np.array([], dtype=object)
    tris = np.concatenate(list(by_mat.values()))
    mats = np.concatenate([np.array([k] * len(v), dtype=object) for k, v in by_mat.items()])
    return tris, mats


def dedup(tris, mats):
    """Убирает вторую копию двусторонних граней и вырожденные треугольники.

    tris — K×3×3 в мм, mats — K меток материала. Возвращает (tris, mats, дублей, вырожденных).
    Из пары «лицо + изнанка» остаётся первая по порядку в файле.
    """
    ok = triangle_area(tris) >= MIN_AREA_MM2
    degenerate = int((~ok).sum())
    tris, mats = tris[ok], mats[ok]
    if not len(tris):
        return tris, mats, 0, degenerate
    # Ключ вершины — одно целое число из координат с точностью 0,1 мм (сдвиг делает их ≥ 0);
    # ключ треугольника — три ключа вершин по возрастанию (порядок обхода не важен).
    q = np.round(tris * 10).astype(np.int64) + 1000000
    vkey = (q[:, :, 0] * 2000000 + q[:, :, 1]) * 2000000 + q[:, :, 2]
    key = np.sort(vkey, axis=1)
    _, first = np.unique(key, axis=0, return_index=True)
    first.sort()
    return tris[first], mats[first], len(tris) - len(first), degenerate


def is_noise_name(name):
    """Служебное имя, которое дал экспортёр, а не автор модели."""
    return bool(re.fullmatch(r"(group|instance|node|ID)_?\d*|", name or ""))
