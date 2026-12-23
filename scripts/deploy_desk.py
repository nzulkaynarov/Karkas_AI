"""Put a finished package on the working portal without throwing people out of their work.

- The SPA is built aside (``web/dist-next``) and swapped in at once. The assets of the last
  builds are carried over, so a page opened before the swap still loads its own parts; a
  change only in the interface needs no restart at all.
- ``--restart`` (backend changes): first announces the restart with its latest time, now +
  ``--wait-min`` (``PUT /api/ops/restart`` on loopback): everyone in the portal sees
  «Портал перезапустится в HH:MM» above the page. Then it waits while anyone is at work (a
  request in the last ``--idle-min`` minutes, ``GET /api/ops/activity``, or an open page) or a
  heavy job runs, and restarts ``karkas-desk.service`` once, at the announced time at the
  latest, and waits for it to answer. A heavy job still running then is never cut off: the
  announcement is withdrawn and the script stops, unless ``--force``. A process older than
  the announcement stops instead of restarting while people work, as before. Nothing is
  restarted while the object template does not read: a fresh process would have no earlier
  version of it to work by.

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
import urllib.error
import urllib.request
from datetime import datetime, timedelta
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


def _get(url: str, method: str = "GET", body: dict[str, object] | None = None) -> dict[str, object]:
    context = ssl._create_unverified_context()  # loopback, own certificate
    request = urllib.request.Request(
        url,
        method=method,
        data=None if body is None else json.dumps(body).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=10, context=context) as reply:
        return json.loads(reply.read())


def announce(at: datetime | None) -> bool:
    """Announce the restart by `at` (or withdraw it); False when the process cannot."""
    url = f"http://127.0.0.1:{_port()}/api/ops/restart"
    try:
        if at is None:
            _get(url, "DELETE")
        else:
            _get(url, "PUT", {"at": at.isoformat()})
    except (OSError, urllib.error.HTTPError):
        return False
    return True


def restart_deadline(wait_min: float, now: datetime | None = None) -> datetime:
    """Now + `wait_min`, up to the next whole minute: the time people see on the notice."""
    moment = (now or datetime.now().astimezone()) + timedelta(minutes=wait_min)
    if moment.second or moment.microsecond:
        moment = moment.replace(second=0, microsecond=0) + timedelta(minutes=1)
    return moment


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


def wait_idle(idle_min: float, deadline: datetime) -> tuple[list[dict[str, object]], int]:
    """Wait until nobody is at work or the deadline; return who still is and the heavy jobs."""
    url = f"http://127.0.0.1:{_port()}/api/ops/activity?within_s={idle_min * 60:.0f}"
    while True:
        people, jobs = _state(url)
        people += [
            {"name": f"открытая страница с {peer}", "seconds_ago": 0} for peer in open_pages()
        ]
        if (not people and not jobs) or datetime.now().astimezone() >= deadline:
            return people, jobs
        names = ", ".join(str(p["name"]) for p in people) or "фоновая работа"
        print(f"at work: {names}; waiting until {deadline:%H:%M} at the latest", flush=True)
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


def editor_problem() -> str | None:
    """Why a save from the editor opened through the portal would fail, or None.

    For days every such save was refused and nothing showed it but the person's screen. The
    probe goes the person's way (their address, sign-in, the gateway) to a project that does
    not exist: Pascal must answer about the project (400 or 404), not refuse the page (403).
    """
    from karkas_ai.config import get_settings
    from karkas_ai.services.auth import SESSION_COOKIE, parse_tokens

    cfg = get_settings()
    if not cfg.pascal_port or not cfg.https_port:
        return None
    token = next((t for t, p in parse_tokens(cfg.auth_tokens).items() if p.role == "gip"), None)
    if token is None:
        return None
    here = f"https://127.0.0.1:{cfg.pascal_port}"
    request = urllib.request.Request(
        f"{here}/api/scenes/__save_probe__",
        method="PUT",
        data=b"{}",
        headers={
            "Content-Type": "application/json",
            "Origin": here,
            "Cookie": f"{SESSION_COOKIE}={token}",
        },
    )
    try:
        context = ssl._create_unverified_context()  # loopback, own certificate
        with urllib.request.urlopen(request, timeout=15, context=context) as reply:
            return f"unexpected answer {reply.status}"
    except urllib.error.HTTPError as exc:
        return None if exc.code in {400, 404} else f"the editor refuses to save ({exc.code})"
    except OSError as exc:
        return f"the editor does not answer ({type(exc).__name__})"


# Read in a fresh process, as the restarted portal will read it.
_TEMPLATE_CHECK = """
from karkas_ai.config import get_settings
from karkas_ai.services.object_template import describe, load_template
path = get_settings().object_template_path
try:
    load_template(path)
except Exception as exc:
    print(f"{path}: {describe(exc)}")
"""


def template_problem() -> str | None:
    """Why a restarted portal would not read the object template, or None (plan К2).

    A running process keeps the last good version of the file and works by it; a restarted
    one has none, so a restart with a template it cannot read would break the object's pages.
    """
    out = subprocess.run(
        [sys.executable, "-c", _TEMPLATE_CHECK], cwd=ROOT, capture_output=True, text=True
    )
    if out.returncode != 0:
        return f"the check itself failed: {out.stderr.strip()[-500:]}"
    return out.stdout.strip() or None


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--restart", action="store_true", help="backend changed: restart")
    parser.add_argument("--idle-min", type=float, default=10.0)
    parser.add_argument("--wait-min", type=float, default=30.0)
    parser.add_argument("--force", action="store_true", help="restart even if people work")
    parser.add_argument("--skip-build", action="store_true")
    args = parser.parse_args()
    problem = template_problem() if args.restart else None
    if problem:
        print(f"not restarted: the object template does not read — {problem}", file=sys.stderr)
        return 3
    if not args.skip_build:
        build_spa()
    if not args.restart:
        return 0
    deadline = restart_deadline(args.wait_min)
    announced = announce(deadline)
    print(
        f"restart announced for {deadline:%H:%M} at the latest"
        if announced
        else "this portal process cannot announce a restart: no notice is shown",
        flush=True,
    )
    try:
        people, jobs = wait_idle(args.idle_min, deadline)
    except BaseException:
        if announced:
            announce(None)
        raise
    # People were told the time; a process that could not tell them, or a heavy job, still waits.
    stop = jobs > 0 or (people and not announced)
    if stop and not args.force:
        if announced:
            announce(None)
        names = ", ".join(str(p["name"]) for p in people) or "фоновая работа"
        print(f"not restarted: at work — {names}. Retry later or pass --force.", file=sys.stderr)
        return 2
    restart()
    problem = editor_problem()
    if problem:
        # The editor is a tool of its own: the portal is deployed either way, this is a note.
        print(f"note, the Pascal editor behind the portal's gateway: {problem}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
