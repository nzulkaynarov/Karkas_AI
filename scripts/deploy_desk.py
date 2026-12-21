"""Put a finished package on the working portal without throwing people out of their work.

- The SPA is built aside (``web/dist-next``) and swapped in at once. The assets of the last
  builds are carried over, so a page opened before the swap still loads its own parts; a
  change only in the interface needs no restart at all.
- ``--restart`` (backend changes): waits while anyone is at work (a request in the last
  ``--idle-min`` minutes, ``GET /api/ops/activity`` on loopback) or a heavy job runs, then
  restarts ``karkas-desk.service`` once and waits for it to answer. After ``--wait-min``
  it stops and names who is at work, unless ``--force``.

    uv run python scripts/deploy_desk.py                 # interface only
    uv run python scripts/deploy_desk.py --restart       # backend too
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import ssl
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "web"
KEEP_ASSETS_S = 7 * 24 * 3600
SERVICE = "karkas-desk.service"


def _env() -> dict[str, str]:
    env = dict(os.environ)
    versions = sorted(
        (Path.home() / ".nvm" / "versions" / "node").glob("*/bin"),
        key=lambda p: [int(x) for x in p.parent.name.lstrip("v").split(".") if x.isdigit()],
    )
    if versions:
        env["PATH"] = f"{versions[-1]}:{env['PATH']}"
    return env


def build_spa() -> None:
    env = _env()
    subprocess.run(["pnpm", "--dir", "web", "typecheck"], cwd=ROOT, env=env, check=True)
    subprocess.run(
        ["pnpm", "--dir", "web", "exec", "vite", "build", "--outDir", "dist-next"],
        cwd=ROOT,
        env=env,
        check=True,
    )
    current, built = WEB / "dist" / "assets", WEB / "dist-next" / "assets"
    carried = 0
    if current.is_dir():
        horizon = time.time() - KEEP_ASSETS_S
        for asset in current.iterdir():
            target = built / asset.name
            if asset.is_file() and not target.exists() and asset.stat().st_mtime >= horizon:
                shutil.copy2(asset, target)
                carried += 1
    previous = WEB / "dist-prev"
    shutil.rmtree(previous, ignore_errors=True)
    if (WEB / "dist").exists():
        (WEB / "dist").rename(previous)
    (WEB / "dist-next").rename(WEB / "dist")
    shutil.rmtree(previous, ignore_errors=True)
    print(f"interface swapped in; {carried} parts of earlier builds kept for open pages")


def _get(url: str) -> dict[str, object]:
    context = ssl._create_unverified_context()  # loopback, own certificate
    with urllib.request.urlopen(url, timeout=10, context=context) as reply:
        return json.loads(reply.read())


def _port() -> int:
    return int(os.environ.get("KARKAS_PORT", "8090"))


def open_pages() -> list[str]:
    """Remote addresses with a connection open to the portal: an open page polls, so it shows."""
    ports = {str(_port()), os.environ.get("KARKAS_HTTPS_PORT", "8443"), "8444"}
    out = subprocess.run(["ss", "-Htn", "state", "established"], capture_output=True, text=True)
    peers = []
    for line in out.stdout.splitlines():
        cols = line.split()
        if len(cols) >= 4 and cols[-2].rsplit(":", 1)[-1] in ports:
            peer = cols[-1].rsplit(":", 1)[0].strip("[]")
            if peer not in {"127.0.0.1", "::1", "::ffff:127.0.0.1"}:
                peers.append(peer)
    return sorted(set(peers))


def _state(url: str) -> tuple[list[dict[str, object]], int]:
    try:
        state = _get(url)
    except OSError:  # a process older than the activity endpoint: open pages only
        return [], 0
    return list(state["people"]), int(state["active_jobs"])  # type: ignore[call-overload,arg-type]


def wait_idle(idle_min: float, wait_min: float) -> list[dict[str, object]]:
    """Wait until nobody is at work; return who still is when the wait ran out."""
    deadline = time.monotonic() + wait_min * 60
    url = f"http://127.0.0.1:{_port()}/api/ops/activity?within_s={idle_min * 60:.0f}"
    while True:
        people, jobs = _state(url)
        people += [
            {"name": f"открытая страница с {peer}", "seconds_ago": 0} for peer in open_pages()
        ]
        if not people and not jobs:
            return []
        if time.monotonic() >= deadline:
            return people or [{"name": "фоновая работа", "seconds_ago": 0}]
        names = ", ".join(str(p["name"]) for p in people) or "фоновая работа"
        print(f"at work: {names}; waiting", flush=True)
        time.sleep(30)


def restart() -> None:
    subprocess.run(["systemctl", "--user", "restart", SERVICE], check=True)
    deadline = time.monotonic() + 180
    while time.monotonic() < deadline:
        try:
            if _get(f"http://127.0.0.1:{_port()}/api/health").get("status") == "ok":
                print("portal restarted and answering")
                return
        except OSError:
            pass
        time.sleep(2)
    sys.exit("the portal did not answer within 3 minutes: see journalctl --user -u karkas-desk")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--restart", action="store_true", help="backend changed: restart")
    parser.add_argument("--idle-min", type=float, default=10.0)
    parser.add_argument("--wait-min", type=float, default=30.0)
    parser.add_argument("--force", action="store_true", help="restart even if people work")
    parser.add_argument("--skip-build", action="store_true")
    args = parser.parse_args()
    if not args.skip_build:
        build_spa()
    if not args.restart:
        return 0
    busy = wait_idle(args.idle_min, args.wait_min)
    if busy and not args.force:
        names = ", ".join(str(p["name"]) for p in busy)
        print(f"not restarted: at work — {names}. Retry later or pass --force.", file=sys.stderr)
        return 2
    restart()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
