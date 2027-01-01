"""An object of its own: its folders, its records and its portal, beside the first one.

Every object lives apart: a root with its own data, a database of its own and a portal on its
own port, run from this checkout. Nothing of an object is written into code — its passport,
the plan of its house (read from the file its author drew) and its tables are data.

    uv run python scripts/object_desk.py create <key> --name "…" --code "…" --base <house.ifc>
    uv run python scripts/object_desk.py start <key> [--host 0.0.0.0]
    uv run python scripts/object_desk.py stop <key>
    uv run python scripts/object_desk.py base <key> <house.ifc>   # a new file of the house
    uv run python scripts/object_desk.py backup <key>             # records and own folders
    uv run python scripts/object_desk.py backup-all               # every object; the daily run
    uv run python scripts/object_desk.py list

`create` makes the folders, the passport with the name and the code, the plan of the house
and an empty table for every section, and gives out the files for work. The rest of the
passport is filled in on «Исходные» → «Паспорт» of the object's own portal. The people of the
first object sign in to the new one with the same access tokens; the team of the new object
is its own. The portal runs as a transient unit: after a reboot of the server start it again.
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
import tarfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from sqlalchemy import make_url

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT))

from karkas_ai.config import Settings  # noqa: E402
from karkas_ai.services import object_setup, own_objects  # noqa: E402
from scripts.dev_desk import CODE_LINKS, CONTAINER, _active, _node_bin, _run  # noqa: E402
from scripts.run_dh_engine import resolve_freecad_python  # noqa: E402

DEFAULT_HOME = Path("/data/karkas_ai/objects")
BACKUPS = Path("/data/backups/karkas_ai/objects")
KEY = re.compile(r"^[a-z][a-z0-9_]{1,19}$")
FIRST_HTTP, FIRST_HTTPS = 8201, 8601
ROOT_COPIES = 14  # copies of an object's own folders kept


_registry = own_objects.registry
_keep = own_objects.keep


def _known(home: Path, key: str) -> dict[str, Any]:
    record = _registry(home).get(key)
    if record is None:
        sys.exit(f"Объекта «{key}» нет. Что есть: {', '.join(_registry(home)) or 'ничего'}.")
    return record


def _database(cfg: Settings, key: str) -> str:
    return f"{make_url(cfg.database_url).database}_obj_{key}"


def _url(cfg: Settings, key: str) -> str:
    url = make_url(cfg.database_url).set(database=_database(cfg, key))
    return url.render_as_string(hide_password=False)


def _unit(key: str) -> str:
    return f"karkas-desk-obj-{key.replace('_', '-')}"


def _env(cfg: Settings, home: Path, key: str, record: dict[str, Any], host: str) -> dict[str, str]:
    node = _node_bin()
    shown = host
    if host == "0.0.0.0":  # noqa: S104 — every address: links name the one people use
        shown = urlparse(cfg.portal_url).hostname or "127.0.0.1"
    portal = f"https://{shown}:{record['https']}"
    return {
        "KARKAS_REPO_ROOT": str(home / key / "root"),
        "KARKAS_DATABASE_URL": _url(cfg, key),
        "KARKAS_HTTPS_PORT": str(record["https"]),
        "KARKAS_PASCAL_PORT": "0",
        "KARKAS_TLS_DIR": str(cfg.tls_dir),
        "KARKAS_SESSION_COOKIE": f"karkas_session_{key}",
        "KARKAS_TELEGRAM_BOT_TOKEN": "",
        "KARKAS_AI_ROUTINES_INTERVAL_S": "0",
        "KARKAS_PORTAL_URL": portal,
        "KARKAS_SECURE_URL": portal,
        "DELIVERABLE_STATUS_BASE_URL": f"http://{shown}:{record['http']}/status",
        "PATH": f"{node}:{os.environ['PATH']}" if node else os.environ["PATH"],
    }


def _links(root: Path) -> None:
    """The code is this checkout's, linked: an object keeps only what is its own."""
    for name in CODE_LINKS:
        link = root / name
        if not link.is_symlink():
            link.symlink_to(ROOT / name)
    web = root / "web"
    if not web.is_symlink():
        web.symlink_to(ROOT / "web")


def create(home: Path, args: argparse.Namespace) -> None:
    cfg = Settings()
    key = args.key
    if not KEY.match(key):
        sys.exit("Ключ объекта: латинские буквы, цифры и «_», от 2 до 20 знаков, с буквы.")
    registry = _registry(home)
    if key in registry:
        sys.exit(f"Объект «{key}» уже есть: {registry[key]['name']}.")
    root = home / key / "root"
    http, https = own_objects.free_ports(registry, FIRST_HTTP, FIRST_HTTPS)
    record = {
        "name": args.name,
        "code": args.code,
        "house": args.house or args.name,
        "http": http,
        "https": https,
        "database": _database(cfg, key),
    }
    object_setup.folders(root)
    _links(root)
    object_setup.passport(root, args.name, args.code, args.by)
    if args.rooms:
        shutil.copy2(
            args.rooms, root / "02_WORK_IN_PROGRESS/D01_Architecture_Layout/object_rooms.csv"
        )
    made = object_setup.tables(root)
    print(f"папки, паспорт и пустые таблицы: {', '.join(made)}")
    if args.base:
        cad = resolve_freecad_python(cfg.freecad_cmd)
        try:
            plan = object_setup.base(root, args.base.resolve(), cad, record["house"])["plan"]
        except object_setup.SetupError as exc:
            sys.exit(
                f"{exc}\nПапки объекта остались в {root}: поправьте файл и дайте его снова "
                f"командой base после create без --base."
            )
        rooms = ", ".join(f"{r['name']} {r['area_m2']} м²" for r in plan["rooms"])
        print(f"план дома из файла: {len(plan['rooms'])} помещений — {rooms}")
        print("файлы для работы:", ", ".join(object_setup.files(root)))
    user = make_url(cfg.database_url).username or "postgres"
    psql = ["docker", "exec", CONTAINER, "psql", "-U", user, "-d", "postgres", "-q", "-c"]
    _run([*psql, f'CREATE DATABASE "{record["database"]}"'])
    env = {**os.environ, "KARKAS_DATABASE_URL": _url(cfg, key)}
    _run(["uv", "run", "alembic", "upgrade", "head"], cwd=ROOT, env=env, capture_output=True)
    registry[key] = record
    _keep(home, registry)
    print(f"объект «{args.name}» ({args.code}) создан: {root}; записи в {record['database']}")
    print(f"дальше: uv run python scripts/object_desk.py start {key}")


def start(home: Path, key: str, host: str, memory: str) -> None:
    cfg = Settings()
    record = _known(home, key)
    stop(key)
    env = _env(cfg, home, key, record, host)
    _run(
        ["uv", "run", "alembic", "upgrade", "head"],
        cwd=ROOT,
        env={**os.environ, **env},
        capture_output=True,
    )
    _run(
        [
            "systemd-run",
            "--user",
            f"--unit={_unit(key)}",
            "-p",
            f"MemoryMax={memory}",
            f"--working-directory={ROOT}",
            # By name only: the values (the database's address has its password) go through
            # this process's environment, not a command line that `ps` and an error show.
            *(f"--setenv={k}" for k in env),
            shutil.which("uv") or "uv",
            "run",
            "python",
            "scripts/serve_desk.py",
            "--host",
            host,
            "--port",
            str(record["http"]),
        ],
        env={**os.environ, **env},
        capture_output=True,
    )
    print(
        f"{record['name']}: http порт {record['http']}, https порт {record['https']} "
        f"(слушает {host}); журнал: journalctl --user -u {_unit(key)}"
    )


def stop(key: str) -> None:
    unit = _unit(key)
    if _active(unit):
        _run(["systemctl", "--user", "stop", f"{unit}.service"])
        print(f"остановлен {unit}")
    subprocess.run(
        ["systemctl", "--user", "reset-failed", f"{unit}.service"], capture_output=True, check=False
    )


def new_base(home: Path, key: str, ifc: Path) -> None:
    cfg = Settings()
    record = _known(home, key)
    root = home / key / "root"
    try:
        result = object_setup.base(
            root, ifc.resolve(), resolve_freecad_python(cfg.freecad_cmd), record["house"]
        )
    except object_setup.SetupError as exc:
        sys.exit(str(exc))
    print(f"план дома из файла: {len(result['plan']['rooms'])} помещений")
    if result["archived"]:
        print(f"прежний файл основы: {result['archived']}")
    for line in result["moved"]:
        print(" ", line)
    print("файлы для работы:", ", ".join(object_setup.files(root)))


def backup(home: Path, key: str) -> None:
    """The object's records, then its own folders: nothing of them is in this repository."""
    cfg = Settings()
    record = _known(home, key)
    env = {**os.environ, **_env(cfg, home, key, record, "127.0.0.1")}
    dest = BACKUPS / key
    _run(
        [sys.executable, "scripts/backup_issues.py", "--dest", str(dest), "--no-model"],
        cwd=ROOT,
        env=env,
    )
    folders = dest / "root"
    folders.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    root = home / key / "root"
    part = folders / f".{stamp}.tar.gz.part"
    with tarfile.open(part, "w:gz") as tar:
        for path in sorted(root.iterdir()):
            if path.is_dir() and not path.is_symlink():  # the code is linked, never copied
                tar.add(path, arcname=path.name)
    part.rename(folders / f"{stamp}.tar.gz")
    for old in sorted(folders.glob("*.tar.gz"))[:-ROOT_COPIES]:
        old.unlink()
    print(f"папки объекта «{key}»: {folders / f'{stamp}.tar.gz'}")


def backup_all(home: Path) -> int:
    """Every object of the list; one that fails is named and the rest are still copied."""
    failed = []
    for key in _registry(home):
        try:
            backup(home, key)
        except (subprocess.CalledProcessError, OSError, SystemExit) as exc:
            failed.append(key)
            print(f"объект «{key}» не скопирован: {exc}", file=sys.stderr)
    return 1 if failed else 0


def listing(home: Path) -> None:
    for key, record in _registry(home).items():
        state = "работает" if _active(_unit(key)) else "остановлен"
        print(
            f"{key}: {record['name']} ({record['code']}) — http {record['http']}, "
            f"https {record['https']}, {state}"
        )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--home", type=Path, default=DEFAULT_HOME)
    sub = parser.add_subparsers(dest="command", required=True)
    new = sub.add_parser("create")
    new.add_argument("key")
    new.add_argument("--name", required=True, help="the object's name, as in its passport")
    new.add_argument("--code", required=True, help="the object's code, as in its passport")
    new.add_argument("--house", default="", help="the name of the house on the sheets")
    new.add_argument("--base", type=Path, help="the house as its author drew it, IFC")
    new.add_argument("--rooms", type=Path, help="a table naming the rooms: объект;помещение;x;y")
    new.add_argument("--by", default="ГИП", help="who creates the object")
    run = sub.add_parser("start")
    run.add_argument("key")
    run.add_argument("--host", default="127.0.0.1")
    run.add_argument("--memory", default="1G")
    for name in ("stop", "backup"):
        sub.add_parser(name).add_argument("key")
    again = sub.add_parser("base")
    again.add_argument("key")
    again.add_argument("file", type=Path)
    sub.add_parser("list")
    sub.add_parser("backup-all")
    args = parser.parse_args()
    if args.command == "create":
        create(args.home, args)
    elif args.command == "start":
        start(args.home, args.key, args.host, args.memory)
    elif args.command == "stop":
        stop(args.key)
    elif args.command == "base":
        new_base(args.home, args.key, args.file)
    elif args.command == "backup":
        backup(args.home, args.key)
    elif args.command == "backup-all":
        return backup_all(args.home)
    else:
        listing(args.home)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
