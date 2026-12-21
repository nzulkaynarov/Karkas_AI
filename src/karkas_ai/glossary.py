"""The one set of words people see for internal codes (design code, «Язык»).

Screens, documents and server messages name packages, domains and package documents with
these words; internal codes (``PKG_01_Electrical``, ``D02_...``, ``04_BOM_Spec``) stay in
paths, ids and file names only. The words live in ``docs/design/glossary.json``, which the
portal reads too.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

GLOSSARY_PATH = Path(__file__).resolve().parents[2] / "docs" / "design" / "glossary.json"


def _load() -> dict[str, Any]:
    data: dict[str, Any] = json.loads(GLOSSARY_PATH.read_text(encoding="utf-8"))
    return data


_GLOSSARY = _load()

PACKAGE_NAMES: dict[str, str] = dict(_GLOSSARY["packages"])
DOMAIN_NAMES: dict[str, str] = dict(_GLOSSARY["domains"])
DOCUMENT_NAMES: dict[str, str] = dict(_GLOSSARY["documents"])
NEVER_SHOWN: list[str] = list(_GLOSSARY["never_shown"])
SHEET_NAMES: dict[str, str] = dict(_GLOSSARY["sheets"])
_MARKERS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(pattern), word)
    for pattern, word in _GLOSSARY["markers"].items()
    if not pattern.startswith("$")
]


def package_name(pkg: str) -> str:
    """People's word for a package code; an unknown code is returned as is."""
    return PACKAGE_NAMES.get(pkg, pkg)


def domain_name(code: str) -> str:
    """People's word for a domain, by its full code or its short ``D0N`` prefix."""
    if code in DOMAIN_NAMES:
        return DOMAIN_NAMES[code]
    for full, name in DOMAIN_NAMES.items():
        if full.split("_", 1)[0] == code:
            return name
    return code


def sheet_name(name: str) -> str:
    """People's word for a workbook sheet; an unknown one loses its number and underscores."""
    if name in SHEET_NAMES:
        return SHEET_NAMES[name]
    return re.sub(r"^\d+_", "", name).replace("_", " ")


_PACKAGE_CODE = re.compile(r"PKG_\d\d(?:_[A-Za-z_]+)?")


def _package_in_text(match: re.Match[str]) -> str:
    """A package code inside a sentence (full or short ``PKG_0N``) as the package's name."""
    code = match.group(0)
    for full, name in PACKAGE_NAMES.items():
        if full == code or full.startswith(code + "_"):
            return f"«{name}»"
    return code


def screen_text(text: str) -> str:
    """A workbook cell as shown on screen: its marks (RED ZONE, ASSUMPTION, …) in words.

    The files keep the marks for the people who build from them; screens never show them.
    """
    shown = text
    for pattern, word in _MARKERS:
        shown = pattern.sub(word, shown)
    shown = _PACKAGE_CODE.sub(_package_in_text, shown)
    if shown != text and text[:1].isupper() and shown[:1].islower():
        shown = shown[:1].upper() + shown[1:]
    return shown
