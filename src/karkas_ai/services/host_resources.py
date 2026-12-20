"""What the shared host can take right now: CPU load, free memory and free video memory.

The server also runs other services (other stacks, the model gateway, local models), so a
heavy Karkas job starts only when the machine has room for it. Reads Linux /proc and
/sys directly; on other systems the missing figures are simply not checked.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from karkas_ai.config import Settings

_MEMINFO = Path("/proc/meminfo")
_DRM = Path("/sys/class/drm")


@dataclass(frozen=True)
class HostSnapshot:
    load_1m: float | None
    cores: int
    mem_available_mb: int | None
    vram_free_mb: int | None


def _mem_available_mb() -> int | None:
    try:
        for line in _MEMINFO.read_text(encoding="ascii").splitlines():
            if line.startswith("MemAvailable:"):
                return int(line.split()[1]) // 1024
    except (OSError, ValueError, IndexError):
        return None
    return None


def _vram_free_mb() -> int | None:
    """Free memory of the largest GPU that reports it (amdgpu exposes used/total in sysfs)."""
    best: int | None = None
    try:
        cards = sorted(_DRM.glob("card[0-9]*/device"))
    except OSError:
        return None
    for dev in cards:
        try:
            total = int((dev / "mem_info_vram_total").read_text(encoding="ascii"))
            used = int((dev / "mem_info_vram_used").read_text(encoding="ascii"))
        except (OSError, ValueError):
            continue
        free = (total - used) // (1024 * 1024)
        best = free if best is None else max(best, free)
    return best


def snapshot() -> HostSnapshot:
    try:
        load: float | None = os.getloadavg()[0]
    except OSError:
        load = None
    return HostSnapshot(
        load_1m=load,
        cores=os.cpu_count() or 1,
        mem_available_mb=_mem_available_mb(),
        vram_free_mb=_vram_free_mb(),
    )


def busy_reason(cfg: Settings, snap: HostSnapshot, *, needs_gpu: bool) -> str | None:
    """Why a heavy job should not start now, in words for people; None when it may start."""
    reasons: list[str] = []
    if snap.load_1m is not None:
        limit = cfg.host_max_load_per_core * snap.cores
        if snap.load_1m > limit:
            reasons.append(f"процессор загружен ({snap.load_1m:.1f} при пределе {limit:.1f})")
    if snap.mem_available_mb is not None and snap.mem_available_mb < cfg.host_min_free_mem_mb:
        reasons.append(
            f"свободно {snap.mem_available_mb / 1024:.1f} ГБ памяти "
            f"из нужных {cfg.host_min_free_mem_mb / 1024:.1f} ГБ"
        )
    if (
        needs_gpu
        and snap.vram_free_mb is not None
        and snap.vram_free_mb < cfg.host_min_free_vram_mb
    ):
        reasons.append(
            f"видеокарта занята: свободно {snap.vram_free_mb / 1024:.1f} ГБ "
            f"из нужных {cfg.host_min_free_vram_mb / 1024:.1f} ГБ"
        )
    return "; ".join(reasons) or None
