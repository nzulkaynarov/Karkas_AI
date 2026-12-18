"""Общие функции скриптов проекта: пути, журнал, проверки, завершение.

Работает и в FreeCAD, и в Blender, и в обычном Python — зависит только от стандартной библиотеки.
Скрипты запускаются только через scripts/run.sh, который задаёт DH_ROOT и DH_LOG.

Шаблон скрипта:

    import os, sys
    sys.path.insert(0, os.path.join(os.environ["DH_ROOT"], "scripts"))
    import dhlib

    def main():
        ...
        dhlib.check(условие, "что проверяем")

    dhlib.run(main)   # сам запишет RESULT: PASS или RESULT: FAIL и завершит процесс

Файлы, которые хранятся в git (model/, docs/facts/), скрипт пишет через dhlib.staged(...):
это путь-черновик в out/stage/, а на место файл переносится только при RESULT: PASS.

Для проверки самой системы: DH_FORCE_FAIL=<имя скрипта> scripts/run.sh ... — скрипт отработает
как обычно, но итог будет FAIL (и результат не должен попасть на место).
"""
import glob
import json
import os
import re
import sys
import traceback

if "DH_ROOT" not in os.environ or "DH_LOG" not in os.environ:
    raise SystemExit("Запускай через scripts/run.sh — он задаёт DH_ROOT и DH_LOG")

ROOT = os.environ["DH_ROOT"]
# Допуск сверки координат и размеров модели между таблицей, IFC и программами, мм — один для всех скриптов.
# Размеры записаны в целых миллиметрах; программы хранят координаты много точнее (Blender — числа одинарной
# точности в метрах: на 30 м шаг около 0,002 мм). Расхождение в полмиллиметра и больше — ошибка, а не округление.
TOL_MM = 0.5
# Разброс яркости картинки (0..1): меньше — картинка однотонная (пустая, чёрная, залита одним цветом)
FLAT_SPREAD = 0.02
_LOG_PATH = os.environ["DH_LOG"]
_failures = []
_staged = []     # (черновик, место назначения) — см. staged()


def path(*parts):
    """Абсолютный путь внутри проекта: dhlib.path('reference', 'exports', 'yangibazar.ifc')."""
    return os.path.join(ROOT, *parts)


def out_dir(name):
    """Создаёт и возвращает папку out/<name>/ для чернового вывода."""
    d = os.path.join(ROOT, "out", name)
    os.makedirs(d, exist_ok=True)
    return d


def staged(*parts):
    """Путь-черновик для файла проекта: OUT = dhlib.staged('model', 'dream_home.ifc').

    Скрипт пишет и читает файл по этому пути; run() переносит его на место только при RESULT: PASS.
    При провале прежний файл остаётся нетронутым, черновик лежит в out/stage/ для разбора.
    """
    final = os.path.join(ROOT, *parts)
    draft = os.path.join(ROOT, "out", "stage", *parts)
    os.makedirs(os.path.dirname(draft), exist_ok=True)
    if os.path.exists(draft):
        os.remove(draft)
    _staged.append((draft, final))
    return draft


def drop_backups(path):
    """Убирает резервные копии рядом с только что сохранённым файлом модели.

    FreeCAD кладёт <имя>.<дата>.FCBak, Blender — <имя>.blend1. Сам файл — производный и пересобирается
    скриптом из IFC, поэтому копии не нужны и только засоряют model/.
    """
    stem = os.path.splitext(path)[0]
    for old in glob.glob(glob.escape(stem) + ".*.FCBak") + glob.glob(glob.escape(path) + "1"):
        os.remove(old)


def env_versions():
    """Версии программы, в которой идёт скрипт: {'python': '3.13', 'ifcopenshell': ..., 'freecad' | 'blender', 'bonsai'}."""
    found = {"python": "%d.%d" % sys.version_info[:2]}
    try:
        import ifcopenshell
        found["ifcopenshell"] = ifcopenshell.version
    except ImportError:
        pass
    try:
        import FreeCAD
        found["freecad"] = ".".join(FreeCAD.Version()[:3])
    except ImportError:
        pass
    try:
        import bpy
        found["blender"] = bpy.app.version_string
        try:
            from bonsai import get_debug_info
            found["bonsai"] = get_debug_info()["bonsai_version"]
        except Exception:
            found["bonsai"] = "нет"
    except ImportError:
        pass
    # ifcopenshell и Bonsai пишут одну версию по-разному: 0.9.0post1, 0.9.0.post1, 0.9.0-post1
    return {k: re.sub(r"[.-]post", "post", v) for k, v in found.items()}


def check_env():
    """Сверяет версии программ с scripts/environment.json: приёмы API проверены именно на них."""
    with open(os.path.join(ROOT, "scripts", "environment.json"), encoding="utf-8") as fh:
        pinned = json.load(fh)
    found = env_versions()
    diff = ["%s: установлена %s, приёмы проверены на %s" % (k, v, pinned.get(k)) for k, v in found.items() if pinned.get(k) != v]
    check(not diff, "версии программ как в scripts/environment.json (%s)%s" % (
        ", ".join("%s %s" % kv for kv in sorted(found.items())),
        "" if not diff else " — РАСХОЖДЕНИЕ: " + "; ".join(diff)
        + ". Программа обновилась: впиши новую версию в scripts/environment.json и запусти scripts/verify.sh;"
          " что упадёт — чинить по docs/api-notes.md"))


def log(*args):
    line = " ".join(str(a) for a in args)
    with open(_LOG_PATH, "a", encoding="utf-8") as fh:
        fh.write(line + "\n")
    try:
        print(line)
        sys.stdout.flush()
    except Exception:
        pass


def check(condition, message):
    """Проверка факта. Провал не останавливает скрипт, но итог будет FAIL."""
    if condition:
        log("CHECK OK  :", message)
    else:
        log("CHECK FAIL:", message)
        _failures.append(message)
    return bool(condition)


def check_close(actual, expected, tolerance, message):
    """Проверка числа с допуском."""
    ok = abs(actual - expected) <= tolerance
    return check(ok, "%s: получено %s, ожидалось %s ± %s" % (message, actual, expected, tolerance))


def run(main):
    """Выполняет main(), пишет итог в журнал и завершает процесс без диалогов."""
    name = os.path.splitext(os.path.basename(_LOG_PATH))[0]
    try:
        check_env()
        main()
    except BaseException:
        log(traceback.format_exc())
        _failures.append("исключение")
    if name in os.environ.get("DH_FORCE_FAIL", "").split(","):
        check(False, "принудительный провал (DH_FORCE_FAIL) — проверка, что результат не попадёт на место")
    for draft, final in _staged:
        if not os.path.exists(draft):
            continue    # черновик объявлен, но не записан (например, модуль импортирован другим скриптом)
        if _failures:
            log("НЕ ОБНОВЛЁН:", os.path.relpath(final, ROOT), "(черновик: %s)" % os.path.relpath(draft, ROOT))
        else:
            os.makedirs(os.path.dirname(final), exist_ok=True)
            os.replace(draft, final)
            log("обновлён:", os.path.relpath(final, ROOT))
    if _failures:
        log("RESULT: FAIL %s (%d): %s" % (name, len(_failures), "; ".join(_failures)))
        code = 1
    else:
        log("RESULT: PASS %s" % name)
        code = 0
    sys.stdout.flush()
    os._exit(code)
