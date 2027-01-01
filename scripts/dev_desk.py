"""The check instance of the portal: work in progress is looked at here, never on the working one.

The working portal (karkas-desk.service) is in use: every restart drops open pages and the
Pascal editor. This instance runs next to it from the same checkout, on its own copy of
everything it writes, so checking a change never touches people at work:

- data: a copy of 00–04 and 99 in ``--root`` (rsync), the code dirs linked to the checkout;
- records: the database ``<working>_dev``, restored from a dump of the working one;
- model: its own stock Pascal (own home with a copy of ``pascal.db``) on another port;
- SPA: built into ``web/dist-dev``, so the working ``web/dist`` is not rebuilt under people;
- no Telegram, no standing ИИ-ГИП instructions, loopback only, a memory cap (systemd-run).

    uv run python scripts/dev_desk.py refresh   # copy data, records and the model project
    uv run python scripts/dev_desk.py start     # build the SPA if stale and start both units
    uv run python scripts/dev_desk.py stop
    uv run python scripts/dev_desk.py status

Address: https://127.0.0.1:8543 (Pascal gateway 8544), same sign-in tokens as the working one.
"""

from __future__ import annotations

import argparse
import os
import shutil
import sqlite3
import subprocess
import sys
from pathlib import Path

from sqlalchemy import make_url

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from karkas_ai.config import Settings  # noqa: E402

DATA_DIRS = (
    "00_MASTER_CONTEXT",
    "01_BASE_GEOMETRY",
    "02_WORK_IN_PROGRESS",
    "03_DELIVERABLES",
    "04_BUDGET_AND_PROCUREMENT",
    "99_ARCHIVE",
)
CODE_LINKS = ("scripts", "templates", "docs", "src", "migrations", "skills")
PORTAL_UNIT = "karkas-desk-dev"
PASCAL_UNIT = "karkas-pascal-dev"
DEFAULT_HOME = Path("/data/karkas_ai/dev")
HTTP_PORT, HTTPS_PORT, GATEWAY_PORT, PASCAL_PORT = 8190, 8543, 8544, 3212
CONTAINER = "karkas-postgres"


def _run(cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, check=True, text=True, **kwargs)  # type: ignore[call-overload]


def _node_bin() -> str | None:
    versions = sorted(
        (Path.home() / ".nvm" / "versions" / "node").glob("*/bin"),
        key=lambda p: [int(x) for x in p.parent.name.lstrip("v").split(".") if x.isdigit()],
    )
    return str(versions[-1]) if versions else None


def _dev_url(cfg: Settings) -> str:
    url = make_url(cfg.database_url)
    return url.set(database=f"{url.database}_dev").render_as_string(hide_password=False)


def refresh_data(home: Path) -> None:
    root = home / "root"
    root.mkdir(parents=True, exist_ok=True)
    for name in DATA_DIRS:
        src = ROOT / name
        if src.is_dir():
            _run(["rsync", "-a", "--delete", f"{src}/", f"{root / name}/"])
    for name in CODE_LINKS:
        link = root / name
        if not link.is_symlink():
            link.symlink_to(ROOT / name)
    # web: everything from the checkout but the SPA, which is the check build
    web = root / "web"
    web.mkdir(exist_ok=True)
    for entry in (ROOT / "web").iterdir():
        if entry.name in {"dist", "dist-dev"}:
            continue
        link = web / entry.name
        if not link.exists() and not link.is_symlink():
            link.symlink_to(entry)
    dist = web / "dist"
    if not dist.is_symlink():
        dist.symlink_to(ROOT / "web" / "dist-dev")
    print(f"data copied to {root}")


def refresh_records(cfg: Settings) -> None:
    working = make_url(cfg.database_url)
    user = working.username or "postgres"
    dev = f"{working.database}_dev"
    psql = ["docker", "exec", CONTAINER, "psql", "-U", user, "-d", "postgres", "-q", "-c"]
    _run([*psql, f'DROP DATABASE IF EXISTS "{dev}" WITH (FORCE)'])
    _run([*psql, f'CREATE DATABASE "{dev}"'])
    dump = f"pg_dump -U {user} -Fc {working.database}"
    restore = f"pg_restore -U {user} -d {dev} --no-owner --no-privileges"
    _run(["docker", "exec", CONTAINER, "sh", "-c", f"{dump} | {restore}"])
    print(f"records restored into {dev}")


def refresh_model(home: Path) -> None:
    pascal = home / "pascal_home" / ".pascal"
    (pascal / "data").mkdir(parents=True, exist_ok=True)
    runtime = pascal / "runtime"
    if not runtime.is_symlink():
        runtime.symlink_to(Path.home() / ".pascal" / "runtime")
    target = pascal / "data" / "pascal.db"
    target.unlink(missing_ok=True)
    # The online backup API copies a consistent state while the working editor writes.
    with (
        sqlite3.connect(Path.home() / ".pascal" / "data" / "pascal.db") as source,
        sqlite3.connect(target) as copy,
    ):
        source.backup(copy)
    # Objects authored in the project (lamps, basins) keep their models beside the store.
    artifacts = Path.home() / ".pascal" / "data" / "pascal.db.artifacts"
    shutil.rmtree(pascal / "data" / "pascal.db.artifacts", ignore_errors=True)
    if artifacts.is_dir():
        shutil.copytree(artifacts, pascal / "data" / "pascal.db.artifacts")
    # Which projects are open by a link (the viewer on «Модель» → «3D») is kept beside the store.
    shares = Path.home() / ".pascal" / "data" / "shares"
    shutil.rmtree(pascal / "data" / "shares", ignore_errors=True)
    if shares.is_dir():
        shutil.copytree(shares, pascal / "data" / "shares")
    print(f"model project copied to {target}")


def _active(unit: str) -> bool:
    state = subprocess.run(
        ["systemctl", "--user", "is-active", f"{unit}.service"], capture_output=True, text=True
    )
    return state.stdout.strip() == "active"


def stop() -> None:
    for unit in (PORTAL_UNIT, PASCAL_UNIT):
        if _active(unit):
            _run(["systemctl", "--user", "stop", f"{unit}.service"])
            print(f"stopped {unit}")
        # A unit that ended with an error keeps its name taken until it is reset.
        subprocess.run(
            ["systemctl", "--user", "reset-failed", f"{unit}.service"],
            capture_output=True,
            check=False,
        )


def build_spa() -> None:
    dist = ROOT / "web" / "dist-dev" / "index.html"
    sources = [ROOT / "web" / "src", ROOT / "web" / "index.html", ROOT / "docs" / "design"]
    newest = max(
        (p.stat().st_mtime for s in sources for p in ([s] if s.is_file() else s.rglob("*"))),
        default=0.0,
    )
    if dist.is_file() and dist.stat().st_mtime >= newest:
        return
    env = dict(os.environ)
    node = _node_bin()
    if node:
        env["PATH"] = f"{node}:{env['PATH']}"
    _run(
        ["pnpm", "--dir", "web", "exec", "vite", "build", "--outDir", "dist-dev"],
        cwd=ROOT,
        env=env,
    )


def start(home: Path, memory: str) -> None:
    cfg = Settings()
    root = home / "root"
    if not (root / "01_BASE_GEOMETRY").is_dir():
        sys.exit("No copy yet: run `dev_desk.py refresh` first.")
    stop()
    build_spa()
    node = _node_bin()
    path = f"{node}:{os.environ['PATH']}" if node else os.environ["PATH"]
    pascal_home = home / "pascal_home"
    _run(
        [
            "systemd-run",
            "--user",
            f"--unit={PASCAL_UNIT}",
            "-p",
            "MemoryMax=1536M",
            f"--setenv=HOME={pascal_home}",
            f"--setenv=PATH={path}",
            "--setenv=PASCAL_AUTH=proxy",
            "--setenv=PASCAL_SERVER_SCRIPT_COMPILE=1",
            str(ROOT / "web" / "node_modules" / ".bin" / "pascal"),
            "start",
            "--foreground",
            "--port",
            str(PASCAL_PORT),
        ]
    )
    portal = f"https://127.0.0.1:{HTTPS_PORT}"
    env = {
        "KARKAS_REPO_ROOT": str(root),
        "KARKAS_DATABASE_URL": _dev_url(cfg),
        "KARKAS_HTTPS_PORT": str(HTTPS_PORT),
        "KARKAS_PASCAL_PORT": str(GATEWAY_PORT),
        "KARKAS_PASCAL_UPSTREAM": f"http://127.0.0.1:{PASCAL_PORT}",
        "KARKAS_PASCAL_RUN_DIR": str(pascal_home / ".pascal" / "run"),
        "KARKAS_TLS_DIR": str(cfg.tls_dir),
        "KARKAS_TELEGRAM_BOT_TOKEN": "",
        "KARKAS_AI_ROUTINES_INTERVAL_S": "0",
        "KARKAS_PORTAL_URL": portal,
        "KARKAS_SECURE_URL": portal,
        "DELIVERABLE_STATUS_BASE_URL": f"http://127.0.0.1:{HTTP_PORT}/status",
        "PATH": path,
    }
    # The templates are linked to the working portal's: to try an edit of one, point the check
    # instance at a copy (KARKAS_OBJECT_TEMPLATE=<copy> dev_desk.py start), never edit the original.
    if os.environ.get("KARKAS_OBJECT_TEMPLATE"):
        env["KARKAS_OBJECT_TEMPLATE"] = os.environ["KARKAS_OBJECT_TEMPLATE"]
    # Another model for a kind of instruction, on the check instance only:
    # KARKAS_LLM_MODEL_WORK=luna-fast dev_desk.py start
    for name in ("KARKAS_LLM_MODEL_WORK", "KARKAS_LLM_MODEL_HEAVY", "KARKAS_LLM_MODEL_FAST"):
        if os.environ.get(name):
            env[name] = os.environ[name]
    # The bot is tried against a stand-in for Telegram's API, never against Telegram itself:
    # KARKAS_DEV_TELEGRAM_API=http://127.0.0.1:<port> dev_desk.py start
    if os.environ.get("KARKAS_DEV_TELEGRAM_API"):
        env["KARKAS_TELEGRAM_BOT_TOKEN"] = "dev"  # noqa: S105 — the stand-in checks nothing
        env["KARKAS_TELEGRAM_BOT_NAME"] = "karkas_dev_bot"
        env["KARKAS_TELEGRAM_API"] = os.environ["KARKAS_DEV_TELEGRAM_API"]
    _run(["uv", "run", "alembic", "upgrade", "head"], cwd=ROOT, env={**os.environ, **env})
    _run(
        [
            "systemd-run",
            "--user",
            f"--unit={PORTAL_UNIT}",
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
            "127.0.0.1",
            "--port",
            str(HTTP_PORT),
        ],
        env={**os.environ, **env},
    )
    print(
        f"check instance: {portal} (memory cap {memory}); logs: journalctl --user -u {PORTAL_UNIT}"
    )


def status() -> None:
    for unit in (PORTAL_UNIT, PASCAL_UNIT):
        print(f"{unit}: {'running' if _active(unit) else 'stopped'}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=["refresh", "start", "stop", "status"])
    parser.add_argument("--home", type=Path, default=DEFAULT_HOME)
    parser.add_argument("--memory", default="2G", help="memory cap of the portal process")
    args = parser.parse_args()
    if args.command == "refresh":
        stop()
        refresh_data(args.home)
        refresh_records(Settings())
        refresh_model(args.home)
    elif args.command == "start":
        start(args.home, args.memory)
    elif args.command == "stop":
        stop()
    else:
        status()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
