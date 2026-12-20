"""The one set of words people see for internal codes (design code, «Язык»).

Screens, documents and server messages name packages, domains and package documents with
these words; internal codes (``PKG_01_Electrical``, ``D02_...``, ``04_BOM_Spec``) stay in
paths, ids and file names only. The words live in ``docs/design/glossary.json``, which the
portal reads too.
"""

from __future__ import annotations

import json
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
