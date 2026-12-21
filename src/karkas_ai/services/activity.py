"""Who is at work right now: the last request of each signed-in person, kept in memory only.

A restart of the portal drops open pages and the Pascal editor (same process), so the
deploy script (scripts/deploy_desk.py) asks this before restarting and waits while anyone is
at work. Nothing is written anywhere: after a restart the list starts empty.

Before it waits, the deploy script announces the restart with its latest time: everyone in the
portal sees «Портал перезапустится в HH:MM» above the page. The new process starts with no
announcement.
"""

from __future__ import annotations

import time
from datetime import datetime
from threading import Lock

from karkas_ai.services.auth import Principal

_lock = Lock()
_seen: dict[str, tuple[str, float]] = {}
_restart_at: datetime | None = None


def _key(principal: Principal) -> str:
    if principal.member_id is not None:
        return f"member:{principal.member_id}"
    return f"user:{principal.role}:{principal.name}"


def touch(principal: Principal, *, now: float | None = None) -> None:
    """Note a request of this person."""
    with _lock:
        _seen[_key(principal)] = (principal.name, time.monotonic() if now is None else now)


def recent(within_s: float = 600.0, *, now: float | None = None) -> list[dict[str, object]]:
    """People with a request in the last `within_s` seconds, the most recent first."""
    moment = time.monotonic() if now is None else now
    with _lock:
        rows = [
            {"name": name, "seconds_ago": round(moment - at)}
            for name, at in _seen.values()
            if moment - at <= within_s
        ]
    return sorted(rows, key=lambda row: row["seconds_ago"])  # type: ignore[arg-type,return-value]


def announce_restart(at: datetime | None) -> None:
    """Announce the restart by `at` at the latest (aware time), or withdraw it with None."""
    global _restart_at
    if at is not None and at.tzinfo is None:
        raise ValueError("the restart time needs its time zone")
    with _lock:
        _restart_at = at


def restart_at() -> datetime | None:
    with _lock:
        return _restart_at


def clear() -> None:
    global _restart_at
    with _lock:
        _seen.clear()
        _restart_at = None
