"""Типы стен старого дома: слои и толщина — по params.py. Модуль, сам не запускается.

Типы — те, что стоят в поле «тип» таблицы плана (plan_table.WALL_KINDS). Толщина стены — сумма
её слоёв, поэтому слои и толщина не могут разойтись. Толщина кладки числом нигде не хранится: она
считается из размеров кирпича, шва и числа кирпичей (masonry).
"""
import params

P = params.get


def masonry(bricks, length, width, joint):
    """Толщина кирпичной кладки, мм. bricks — число кирпичей в толщину стены, кратное половине.

    Целый кирпич лежит поперёк стены длиной, половина — шириной, между ними шов:
    полкирпича = ширина; кирпич = длина; полтора кирпича = длина + шов + ширина.
    """
    whole = int(bricks)
    half = (bricks - whole) * 2
    if bricks <= 0 or half not in (0, 1):
        raise ValueError("Число кирпичей в толщину стены должно быть больше нуля и кратно половине, а записано %s." % bricks)
    return whole * length + half * width + (whole + half - 1) * joint


def brickwork(count_param):
    """Толщина кладки по params.py; count_param — параметр «число кирпичей в толщину». Читает только нужные размеры кирпича."""
    bricks = P(count_param)
    whole = int(bricks)
    length = P("eh.brick_length") if whole else 0
    width = P("eh.brick_width") if bricks != whole else 0
    joint = P("eh.brick_joint") if bricks > 1 else 0
    return masonry(bricks, length, width, joint)


def wall_layers(kind):
    """Слои стены снаружи внутрь: [(материал, толщина в мм)].

    Читаются только параметры этого типа стены: по журналу чтений (params.READ) сборка записывает в IFC,
    из каких размеров собрана стена.
    """
    if kind == "несущая":
        return [("Штукатурка ц/п", P("eh.plaster_outer_thickness")), ("Кирпич", brickwork("eh.wall_bearing_bricks")),
                ("Штукатурка ц/п", P("eh.plaster_inner_thickness"))]
    if kind in ("перегородка", "перегородка котельной"):
        pi = P("eh.plaster_inner_thickness")
        return [("Штукатурка ц/п", pi), ("Кирпич", brickwork("eh.partition_boiler_bricks")), ("Штукатурка ц/п", pi)]
    if kind == "перегородка ГКЛ":
        g = P("eh.gkl_sheet_thickness")
        return [("Гипсокартон", g), ("Профиль с утеплителем", P("eh.partition_gkl_thickness") - 2 * g), ("Гипсокартон", g)]
    raise ValueError("Неизвестный тип стены '%s'. Типы перечислены в plan_table.WALL_KINDS." % kind)


def wall_thickness(kind):
    """Полная толщина стены вместе с отделочными слоями, мм."""
    return sum(t for _, t in wall_layers(kind))
