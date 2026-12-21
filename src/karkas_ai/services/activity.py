"""Who is at work right now: the last request of each signed-in person, kept in memory only.

A restart of the portal drops open pages and the Pascal editor (same process), so the
deploy script (scripts/deploy_desk.py) asks this before restarting and waits while anyone is
at work. Nothing is written anywhere: after a restart the list starts empty.
"""

from __future__ import annotations

import time
from threading import Lock

from karkas_ai.services.auth import Principal

_lock = Lock()
_seen: dict[str, tuple[str, float]] = {}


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


def clear() -> None:
    with _lock:
        _seen.clear()
