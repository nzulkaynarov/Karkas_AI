"""The object's passport: fields kept as data, the sheet people read written from them.

What a passport holds is a list of fields (`templates/passport_fields.json`, data).
Their values live in `00_MASTER_CONTEXT/passport.json`, each with a note of where it comes
from and who wrote it when; `project_passport.md` beside it is written from them after every
save, so whoever reads the file (the ИИ-ГИП, an input's version, a stage package) reads what
the fields say. An object whose passport was never saved by fields is read from its
markdown, line by line, as before.
"""

from __future__ import annotations

import json
import os
import re
from datetime import UTC, datetime
from functools import lru_cache
from pathlib import Path
from typing import Any

from karkas_ai.models import PassportData, PassportField, PassportUpdateRequest

FIELDS = Path(__file__).resolve().parents[3] / "templates" / "passport_fields.json"
STORE, SHEET = "passport.json", "project_passport.md"
_NUMBER = re.compile(r"^\d[\d  ]*([.,]\d+)?$")
_LINE = re.compile(r"^\s*-\s*\*\*(.+?):\*\*\s*(.*)$")
_NESTED = re.compile(r"^\s{2,}-\s+(.*)$")


class PassportError(ValueError):
    """A value the passport cannot hold; the message says which field and why."""


@lru_cache(maxsize=2)
def _schema(_stamp: float) -> tuple[dict[str, Any], ...]:
    groups = json.loads(FIELDS.read_text(encoding="utf-8"))["groups"]
    return tuple({**f, "group": g["title"]} for g in groups for f in g["fields"])


def schema() -> tuple[dict[str, Any], ...]:
    """The fields of a passport in their order, each with its group; read anew after an edit."""
    return _schema(FIELDS.stat().st_mtime)


#: The label a field has in the markdown → its key (kept for those who read the file).
FIELD_MAP: list[tuple[str, str]] = [(str(f["md"]), str(f["key"])) for f in schema()]


def _clean_value(raw: str) -> str:
    val = raw.strip()
    if val.startswith("`") and val.endswith("`") and val.count("`") == 2:
        val = val[1:-1].strip()
    return val


def _from_sheet(content: str) -> dict[str, str]:
    """The values a markdown passport holds; a list under a label is that label's lines."""
    keys = {str(f["md"]): str(f["key"]) for f in schema()}
    values: dict[str, str] = {}
    under = ""
    for line in content.splitlines():
        nested = _NESTED.match(line)
        if nested and under:
            values[under] = (values[under] + "\n" + nested.group(1).strip()).strip()
            continue
        found = _LINE.match(line)
        under = ""
        if found and found.group(1) in keys:
            key = keys[found.group(1)]
            values[key] = _clean_value(found.group(2))
            under = key
    return values


def _stored(master_context_dir: Path) -> dict[str, dict[str, str]] | None:
    path = master_context_dir / STORE
    if not path.is_file():
        return None
    return dict(json.loads(path.read_text(encoding="utf-8")).get("values") or {})


def _unfilled(value: str) -> bool:
    return not value.strip() or "[TBD" in value.upper() or "[ASSUMPTION" in value.upper()


def _shown(entry: dict[str, str], unit: str = "") -> str:
    """A value as one string: the number with its unit or the text, then where it comes from."""
    value, note = str(entry.get("value") or ""), str(entry.get("note") or "")
    if value and unit and "\n" not in value:
        value = f"{value} {unit}"
    return f"{value} — {note}" if value and note else value


def read_passport(master_context_dir: Path) -> PassportData:
    """The passport's fields with their values; `tbd_fields` names what is not filled in."""
    sheet = master_context_dir / SHEET
    content = sheet.read_text(encoding="utf-8") if sheet.is_file() else ""
    stored = _stored(master_context_dir)
    entries = (
        stored
        if stored is not None
        else {key: {"value": value} for key, value in _from_sheet(content).items()}
    )
    fields, legacy, tbd = [], {}, []
    for f in schema():
        entry = entries.get(str(f["key"]), {})
        shown = _shown(entry, str(f.get("unit") or ""))
        unfilled = _unfilled(str(entry.get("value") or ""))
        if unfilled and not f.get("optional"):
            tbd.append(str(f["key"]))
        fields.append(
            PassportField(
                key=str(f["key"]),
                label=str(f["label"]),
                group=str(f["group"]),
                kind=str(f["kind"]),
                unit=str(f.get("unit") or ""),
                required=bool(f.get("required")),
                hint=str(f.get("hint") or ""),
                value=str(entry.get("value") or ""),
                note=str(entry.get("note") or ""),
                unfilled=unfilled,
            )
        )
        if f["key"] in PassportData.model_fields:
            legacy[str(f["key"])] = shown
    return PassportData(
        **legacy, tbd_fields=tbd, raw_markdown=content, fields=fields, by_fields=stored is not None
    )


def _sheet_text(entries: dict[str, dict[str, str]]) -> str:
    """The markdown people and programs read, written from the fields; no dates in it, so
    the same values always give the same file."""
    out = [
        "# Паспорт объекта",
        "",
        "> Собран порталом из полей «Исходные» → «Паспорт». Правьте поля там: этот файл "
        "переписывается после каждого сохранения.",
    ]
    group = ""
    for f in schema():
        if f["group"] != group:
            group = str(f["group"])
            out += ["", f"## {group}"]
        shown = _shown(entries.get(str(f["key"]), {}), str(f.get("unit") or "")) or "[TBD]"
        if "\n" in shown:
            out.append(f"- **{f['md']}:**")
            out += [f"  - {line.strip()}" for line in shown.splitlines() if line.strip()]
        else:
            out.append(f"- **{f['md']}:** {shown}")
    return "\n".join(out) + "\n"


def _put(path: Path, text: str) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def write(master_context_dir: Path, values: dict[str, dict[str, str]], by: str) -> PassportData:
    """Keep the given fields and write the sheet anew; fields not given stay as they are.

    The first save by fields takes over what the markdown held.
    """
    known = {str(f["key"]): f for f in schema()}
    wrong = [f"нет поля «{key}»" for key in values if key not in known]
    for key, entry in values.items():
        f = known.get(key)
        value = str(entry.get("value") or "").strip()
        # an empty field is saved as it is: the passport says what is not filled in yet
        if f is not None and value and f["kind"] == "number" and not _NUMBER.match(value):
            wrong.append(f"«{f['label']}» — нужно число, а примечание пишется отдельно")
    if wrong:
        raise PassportError("Паспорт не сохранён: " + "; ".join(wrong) + ".")
    master_context_dir.mkdir(parents=True, exist_ok=True)
    entries = _stored(master_context_dir)
    if entries is None:
        sheet = master_context_dir / SHEET
        held = _from_sheet(sheet.read_text(encoding="utf-8")) if sheet.is_file() else {}
        entries = {key: {"value": value} for key, value in held.items()}
    now = datetime.now(UTC).isoformat(timespec="seconds")
    for key, entry in values.items():
        new = {
            "value": str(entry.get("value") or "").strip(),
            "note": str(entry.get("note") or "").strip(),
        }
        was = entries.get(key, {})
        if (was.get("value", ""), was.get("note", "")) != (new["value"], new["note"]):
            entries[key] = {**new, "by": by, "at": now}
    ordered = {key: entries[key] for key in known if key in entries}
    _put(
        master_context_dir / STORE,
        json.dumps({"values": ordered}, ensure_ascii=False, indent=1) + "\n",
    )
    _put(master_context_dir / SHEET, _sheet_text(ordered))
    return read_passport(master_context_dir)


def update_passport(master_context_dir: Path, payload: PassportUpdateRequest) -> PassportData:
    """Save the passport as the earlier form sent it: every field one string."""
    given = payload.model_dump()
    if _stored(master_context_dir) is not None:
        values = {key: {"value": "" if _unfilled(v) else str(v)} for key, v in given.items()}
        return write(master_context_dir, values, "")
    path = master_context_dir / SHEET
    master_context_dir.mkdir(parents=True, exist_ok=True)
    label = {str(f["key"]): str(f["md"]) for f in schema()}
    lines = path.read_text(encoding="utf-8").splitlines() if path.is_file() else ["# Паспорт"]
    done: set[str] = set()
    for i, line in enumerate(lines):
        found = _LINE.match(line)
        key = next((k for k, md in label.items() if found and md == found.group(1)), "")
        if key in given:
            lines[i] = f"- **{label[key]}:** {str(given[key]).strip() or '[TBD]'}"
            done.add(key)
    missing = [key for key in given if key not in done]
    if missing:
        lines.append("")
        lines += [f"- **{label[key]}:** {str(given[key]).strip() or '[TBD]'}" for key in missing]
    path.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")
    return read_passport(master_context_dir)


def set_passport_field(master_context_dir: Path, attr: str, value: str, by: str = "") -> None:
    """Write one field of the passport, keeping everything else as it is."""
    if _stored(master_context_dir) is not None:
        write(master_context_dir, {attr: {"value": value}}, by)
        return
    label = {str(f["key"]): str(f["md"]) for f in schema()}[attr]
    path = master_context_dir / SHEET
    lines = path.read_text(encoding="utf-8").splitlines() if path.is_file() else []
    line = f"- **{label}:** {value}"
    for i, old in enumerate(lines):
        found = _LINE.match(old)
        if found and found.group(1) == label:
            lines[i] = line
            break
    else:
        lines += ["", line]
    path.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")


def passport_pdf(master_context_dir: Path) -> bytes:
    """One A4 sheet of the passport, for whoever checks it outside the firm."""
    import html

    from weasyprint import HTML

    data = read_passport(master_context_dir)
    rows, group = "", ""
    for f in data.fields:
        if f.group != group:
            group = f.group
            rows += f"<tr><td colspan='2' class='g'>{html.escape(group)}</td></tr>"
        shown = (f"{f.value} {f.unit}".strip() + (f" — {f.note}" if f.note else "")).strip()
        cell = (
            "<span class='no'>не заполнено</span>"
            if f.unfilled
            else html.escape(shown).replace("\n", "<br>")
        )
        rows += f"<tr><th>{html.escape(f.label)}</th><td>{cell}</td></tr>"
    page = f"""<html><head><meta charset="utf-8"><style>
@page {{ size: A4; margin: 18mm }}
body {{ font-family: sans-serif; font-size: 10pt; color: #111 }}
h1 {{ font-size: 16pt; margin: 0 0 6mm }} table {{ width: 100%; border-collapse: collapse }}
th, td {{ border-bottom: 0.5pt solid #bbb; padding: 2.2mm 2mm; text-align: left;
  vertical-align: top }}
th {{ width: 34%; font-weight: 600 }} .no {{ color: #a15c00 }}
.g {{ font-weight: 700; padding-top: 5mm; border-bottom: 1pt solid #111 }}
</style></head><body><h1>Паспорт объекта</h1><table>{rows}</table></body></html>"""
    return bytes(HTML(string=page).write_pdf())
