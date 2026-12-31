"""What to buy by the latest release, and which of its albums went to whom.

The list is the lines of the packages' lists of materials as the release keeps them: nothing
is counted anew. A mark «отдан» is a line of `releases/handed.json`, beside the releases and
never inside one: a release is not rewritten. An album that was handed over has a link
(`releases/links.json`) by which an outside person opens it on a phone without signing in: the
link belongs to the album, not to a release, and shows the release marked «отдан» last.
"""

from __future__ import annotations

import hmac
import io
import json
import secrets
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Font
from openpyxl.utils import get_column_letter

from karkas_ai.glossary import screen_text
from karkas_ai.services import release
from karkas_ai.services.release import PACKAGE_TITLES, ReleaseError

HANDED = release.RELEASES / "handed.json"
LINKS = release.RELEASES / "links.json"
#: An opening of a link is written down no more often than this.
_OPENED_EVERY = timedelta(minutes=10)
BOM = "04_BOM_Spec.xlsx"
CLIENT = "client"


def _lines(repo_root: Path, record: dict[str, Any]) -> dict[str, list[dict[str, Any]]]:
    """The lines to buy of every package the release keeps a list of materials for."""
    kept = {f["path"] for f in record["files"]}
    out = {}
    for pkg in record["packages"]:
        path = (release.PACKAGES / pkg / BOM).as_posix()
        if path in kept:
            out[pkg] = release.bom_lines(release.file_of(repo_root, int(record["number"]), path))
    return out


def _changed(repo_root: Path, releases: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if len(releases) < 2:
        return []
    a, b = int(releases[1]["number"]), int(releases[0]["number"])
    return [
        {**line, "package": PACKAGE_TITLES.get(line["package"], line["package"])}
        for line in release.compare(repo_root, a, b)["lines"]
    ]


def of_latest(repo_root: Path) -> dict[str, Any]:
    """The purchase by the latest release: packages with their sums, what changed, the albums."""
    releases = release.listing(repo_root)
    if not releases:
        return {"number": None}
    record = releases[0]
    packages = [
        {
            "key": pkg,
            "title": PACKAGE_TITLES.get(pkg, pkg),
            "version": record["packages"][pkg],
            "lines": len(lines),
            "money": round(sum(x["qty"] * x["price"] for x in lines), 2),
        }
        for pkg, lines in _lines(repo_root, record).items()
    ]
    return {
        "number": int(record["number"]),
        "previous": int(releases[1]["number"]) if len(releases) > 1 else None,
        "packages": packages,
        "money": round(sum(p["money"] for p in packages), 2),
        "changed": _changed(repo_root, releases),
        "handed": handed(repo_root),
    }


def xlsx(repo_root: Path) -> tuple[bytes, int]:
    """The list to buy as one sheet with live sums, and the number of its release."""
    releases = release.listing(repo_root)
    if not releases:
        raise ReleaseError("Выпуска ещё нет.")
    record = releases[0]
    number = int(record["number"])
    before = {(c["package"], c["name"]): c["was"] for c in _changed(repo_root, releases)}
    book = Workbook()
    sheet = book.worksheets[0]
    sheet.title = "Закупка"
    head = ["Пакет", "Код", "Наименование", "Ед.", "Количество", "Цена, USD (оценка)", "Сумма, USD"]
    if len(releases) > 1:
        head.append(f"Количество в выпуске {releases[1]['number']}")
    sheet.append([*head, "Примечание", "Когда покупать"])
    for pkg, lines in _lines(repo_root, record).items():
        title = f"{PACKAGE_TITLES.get(pkg, pkg)} {record['packages'][pkg]}"
        for x in lines:
            row = sheet.max_row + 1
            cells = [title, x["code"], screen_text(x["name"]), x["unit"], x["qty"], x["price"]]
            cells.append(f"=E{row}*F{row}")
            if len(releases) > 1:  # named only where the quantity is another now
                cells.append(before.get((PACKAGE_TITLES.get(pkg, pkg), x["name"]), ""))
            sheet.append([*cells, screen_text(x["note"]), x.get("lot", "")])
    last = sheet.max_row
    sheet.append(["Итого", "", "", "", "", "", f"=SUM(G2:G{last})" if last > 1 else 0])
    for cell in (*sheet[1], *sheet[sheet.max_row]):
        cell.font = Font(bold=True)
    sheet.freeze_panes = "A2"
    widths = [22, 16, 60, 8, 12, 18, 14, *([22] if len(releases) > 1 else []), 50, 34]
    for i, width in enumerate(widths, start=1):
        sheet.column_dimensions[get_column_letter(i)].width = width
    out = io.BytesIO()
    book.save(out)
    return out.getvalue(), number


# --- which album went to whom


def _marks(repo_root: Path) -> list[dict[str, Any]]:
    path = repo_root / HANDED
    return list(json.loads(path.read_text(encoding="utf-8"))) if path.is_file() else []


def _keep(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fresh = path.with_suffix(".json.new")
    fresh.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    fresh.replace(path)


def _write(repo_root: Path, marks: list[dict[str, Any]]) -> None:
    _keep(repo_root / HANDED, marks)


def _albums(record: dict[str, Any]) -> list[tuple[str, str]]:
    return [
        (CLIENT, "Заказчику — альбом проекта"),
        *(
            (pkg, f"Подрядчику — альбом «{PACKAGE_TITLES.get(pkg, pkg)}»")
            for pkg in record["packages"]
        ),
    ]


def _album_files(record: dict[str, Any], key: str) -> dict[str, str]:
    """What an album is made from: a package's own files, or for the client everything kept."""
    folder = f"{(release.PACKAGES / key).as_posix()}/"
    return {
        f["path"]: f["sha256"]
        for f in record["files"]
        if key == CLIENT or f["path"].startswith(folder)
    }


def handed(repo_root: Path) -> list[dict[str, Any]]:
    """Every album of the latest release with the release of it that was last handed over.

    `newer` is said only where the album itself differs: a later release that left a package
    as it was gives its contractor nothing new.
    """
    releases = release.listing(repo_root)
    if not releases:
        return []
    latest = int(releases[0]["number"])
    by_number = {int(r["number"]): r for r in releases}
    marks = [m for m in _marks(repo_root) if int(m["release"]) in by_number]
    out = []
    for key, title in _albums(releases[0]):
        mine = sorted((m for m in marks if m["album"] == key), key=lambda m: int(m["release"]))
        last = mine[-1] if mine else None
        newer = bool(
            last
            and int(last["release"]) < latest
            and _album_files(by_number[int(last["release"])], key) != _album_files(releases[0], key)
        )
        out.append(
            {
                "key": key,
                "title": title,
                "release": latest,
                "handed": {k: last[k] for k in ("release", "at", "by")} if last else None,
                "newer": newer,
                "link": _link(repo_root, key) if last else None,
            }
        )
    return out


def mark(repo_root: Path, album: str, number: int, by: str) -> list[dict[str, Any]]:
    """Write down that this album of this release was handed over; once per album and release."""
    record = release.load(repo_root, number)
    if album not in {key for key, _ in _albums(record)}:
        raise ReleaseError(f"В выпуске {number} нет альбома «{album}».")
    marks = _marks(repo_root)
    if not any(m["album"] == album and int(m["release"]) == number for m in marks):
        at = datetime.now(UTC).isoformat()
        _write(repo_root, [*marks, {"album": album, "release": number, "by": by, "at": at}])
    return handed(repo_root)


def unmark(repo_root: Path, album: str, number: int) -> list[dict[str, Any]]:
    """Take a mark put by mistake away."""
    marks = _marks(repo_root)
    left = [m for m in marks if not (m["album"] == album and int(m["release"]) == number)]
    if len(left) != len(marks):
        _write(repo_root, left)
    return handed(repo_root)


# --- the link of an album that was handed over


def _links(repo_root: Path) -> dict[str, dict[str, Any]]:
    path = repo_root / LINKS
    return dict(json.loads(path.read_text(encoding="utf-8"))) if path.is_file() else {}


def _link(repo_root: Path, album: str, fresh: bool = False) -> dict[str, Any]:
    """The link of an album: made with its first mark, another one when `fresh`."""
    links = _links(repo_root)
    if fresh or album not in links:
        links[album] = {"code": secrets.token_urlsafe(16), "opened_at": None}
        _keep(repo_root / LINKS, links)
    return {"path": f"/s/{links[album]['code']}", "opened_at": links[album]["opened_at"]}


def renew_link(repo_root: Path, album: str) -> list[dict[str, Any]]:
    """Another link for the album: the earlier one opens nothing from now on."""
    if not any(a["key"] == album and a["handed"] for a in handed(repo_root)):
        raise ReleaseError("Ссылку дают альбому, который отмечен «отдан».")
    _link(repo_root, album, fresh=True)
    return handed(repo_root)


def by_link(repo_root: Path, code: str) -> dict[str, Any] | None:
    """What a link opens: the album and its release marked «отдан» last; None when nothing.

    `replaced_at` is said when an earlier mark stood on other sheets: the person holding a
    printout of those must know.
    """
    album = next(
        (key for key, link in _links(repo_root).items() if hmac.compare_digest(link["code"], code)),
        None,
    )
    releases = {int(r["number"]): r for r in release.listing(repo_root)}
    marks = sorted(
        (m for m in _marks(repo_root) if m["album"] == album and int(m["release"]) in releases),
        key=lambda m: int(m["release"]),
    )
    if album is None or not marks:
        return None
    record = releases[int(marks[-1]["release"])]
    earlier = [releases[int(m["release"])] for m in marks[:-1]]
    replaced = any(_album_files(r, album) != _album_files(record, album) for r in earlier)
    return {
        "album": album,
        "title": "Альбом проекта" if album == CLIENT else PACKAGE_TITLES.get(album, album),
        "release": int(record["number"]),
        "made_at": record["at"],
        "replaced_at": marks[-1]["at"] if replaced else None,
    }


def opened(repo_root: Path, code: str) -> None:
    """Write down that the link was opened: the one who gave it sees when."""
    links = _links(repo_root)
    now = datetime.now(UTC)
    for link in links.values():
        if hmac.compare_digest(link["code"], code):
            last = link["opened_at"]
            if last is None or now - datetime.fromisoformat(last) > _OPENED_EVERY:
                link["opened_at"] = now.isoformat()
                _keep(repo_root / LINKS, links)
