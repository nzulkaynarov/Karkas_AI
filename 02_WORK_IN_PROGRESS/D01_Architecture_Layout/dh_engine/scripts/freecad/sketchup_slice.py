"""Срез модели SketchUp: грани стен на заданной высоте, блоки окон и дверей. Модуль, сам не запускается.

Пользуется засев таблицы плана (seed_eh_table.py). Для модели дома эти функции не нужны: модель
строится из таблицы. Числа здесь — настройки разбора модели SketchUp, а не размеры дома.

Осторожно: pair_walls теряет куски стен (одну грань сопоставляет только с одной противоположной,
куски короче 150 мм отбрасывает) — на ней был построен лист обмера 2026-12-05. Засев использует её
только для сверки; number_items повторяет нумерацию того листа, чтобы сопоставить старые номера.
"""
import os
import sys

sys.path.insert(0, os.path.join(os.environ["DH_ROOT"], "scripts"))
sys.path.insert(0, os.path.join(os.environ["DH_ROOT"], "scripts", "freecad"))
import dhlib
import numpy as np

import reference_map as rm
import sketchup_dae as sd

DAE = dhlib.path("reference", "exports", "yangibazar.dae")
GLB = dhlib.path("reference", "exports", "yangibazar.glb")
SLICE_Z = 1500.0       # мм: высота среза плана
EH_GROUPS = tuple(rm.service(role) for role in ("стены старого дома", "перегородки старого дома", "стекло в раме"))
EH_PREFIX = ("Старый дом: окна и двери", "Веранда 3,5 м: раздвижное")
MARGIN = 800.0         # мм вокруг дома


def face_segments(tris, z):
    """Вертикальные грани, пересекающие плоскость Z = z, вдоль осей X или Y.

    Возвращает список (ось, положение, от, до, знак нормали): ось 'x' — грань лежит в плоскости
    X = положение и тянется по Y от…до; ось 'y' — наоборот.
    """
    raw = []
    for t in tris:
        zs = t[:, 2]
        if zs.min() >= z or zs.max() <= z:
            continue
        n = np.cross(t[1] - t[0], t[2] - t[0])
        ln = np.linalg.norm(n)
        if ln < 1.0:
            continue
        n = n / ln
        for ax, name in ((0, "x"), (1, "y")):
            if abs(n[ax]) > 0.99:
                other = 1 - ax
                raw.append((name, round(float(t[:, ax].mean()), 0), float(t[:, other].min()),
                            float(t[:, other].max()), 1 if n[ax] > 0 else -1))
    return raw


def merge(raw):
    """Склеивает соседние отрезки одной плоскости и одного знака."""
    groups = {}
    for name, pos, a, b, sign in raw:
        groups.setdefault((name, pos, sign), []).append((a, b))
    out = []
    for (name, pos, sign), spans in groups.items():
        spans.sort()
        cur = list(spans[0])
        for a, b in spans[1:]:
            if a <= cur[1] + 2.0:
                cur[1] = max(cur[1], b)
            else:
                out.append((name, pos, cur[0], cur[1], sign))
                cur = [a, b]
        out.append((name, pos, cur[0], cur[1], sign))
    return out


def pair_walls(faces, tmin=60.0, tmax=800.0, overlap=150.0):
    """Стена = пара граней, смотрящих в разные стороны. Возвращает прямоугольники (x0, y0, x1, y1)."""
    walls = []
    for name in ("x", "y"):
        fs = [f for f in faces if f[0] == name]
        plus = [f for f in fs if f[4] > 0]
        minus = [f for f in fs if f[4] < 0]
        for p in plus:
            best = None
            for m in minus:
                t = p[1] - m[1]
                lo, hi = max(p[2], m[2]), min(p[3], m[3])
                if tmin <= t <= tmax and hi - lo >= overlap and (best is None or t < best[0]):
                    best = (t, lo, hi, m)
            if best:
                t, lo, hi, m = best
                if name == "x":
                    walls.append((m[1], lo, p[1], hi))
                else:
                    walls.append((lo, m[1], hi, p[1]))
    uniq = {tuple(round(v) for v in w): w for w in walls}
    return list(uniq.values())


def collect(m, names):
    """Вертикальные грани стен и проёмов старого дома на высоте среза."""
    walls_raw, open_raw = [], []
    for top in m.root.children:
        tname = names.get(top.name, top.name)
        if top.name in EH_GROUPS:
            tris = np.concatenate(list(sd.triangles_world(m, top, m.root.matrix).values()))
            walls_raw += face_segments(tris, SLICE_Z)
        elif tname.startswith(EH_PREFIX):
            for ch in top.children:
                cname = names.get(ch.name, ch.name)
                by = sd.triangles_world(m, ch, m.root.matrix @ top.matrix)
                if not by:
                    continue
                tris = np.concatenate(list(by.values()))
                lo, hi = tris.reshape(-1, 3).min(0), tris.reshape(-1, 3).max(0)
                if lo[2] < SLICE_Z < hi[2] or cname in ("Дверь", "Стеклопакет", "Рама"):
                    open_raw.append((cname, lo, hi))
    return merge(walls_raw), open_raw


def classify_openings(open_raw):
    """Группирует рамы, стеклопакеты и двери в проёмы: ближайшие по положению сливаются."""
    items = [(n, lo, hi) for n, lo, hi in open_raw if n in ("Дверь", "Стеклопакет", "Рама", "Створка раздвижная")]
    used = [False] * len(items)
    clusters = []
    for i, (n, lo, hi) in enumerate(items):
        if used[i]:
            continue
        used[i] = True
        cl_lo, cl_hi, kinds = lo.copy(), hi.copy(), [n]
        changed = True
        while changed:
            changed = False
            for j, (n2, lo2, hi2) in enumerate(items):
                if used[j]:
                    continue
                near = all(lo2[k] <= cl_hi[k] + 60 and hi2[k] >= cl_lo[k] - 60 for k in range(3))
                if near:
                    used[j] = True
                    cl_lo, cl_hi = np.minimum(cl_lo, lo2), np.maximum(cl_hi, hi2)
                    kinds.append(n2)
                    changed = True
        clusters.append((cl_lo, cl_hi, kinds))
    return clusters


def number_items(walls, clusters):
    """Нумерация слева направо, снизу вверх: С — стены, О — окна, Д — двери."""
    ws = sorted(walls, key=lambda w: (round(w[1] / 500), w[0]))
    rows = []
    for i, w in enumerate(ws, 1):
        dx, dy = w[2] - w[0], w[3] - w[1]
        length, thick = max(dx, dy), min(dx, dy)
        rows.append(("С%d" % i, "стена", w, length, thick))
    cs = sorted(clusters, key=lambda c: (round(c[0][1] / 500), c[0][0]))
    wi = di = 0
    for lo, hi, kinds in cs:
        w, d = max(hi[0] - lo[0], hi[1] - lo[1]), hi[2] - lo[2]
        is_door = "Дверь" in kinds or lo[2] < 200
        if is_door:
            di += 1
            tag, kind = "Д%d" % di, "дверь"
        else:
            wi += 1
            tag, kind = "О%d" % wi, "окно"
        rows.append((tag, kind, (lo[0], lo[1], hi[0], hi[1]), w, d, lo[2]))
    return rows


MIN_OPENING = 300.0    # мм: короче — это деталь рамы, а не проём
