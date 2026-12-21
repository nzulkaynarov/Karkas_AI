"""The object template follows the reference process (docs/PROCESS.md, plan package 3.1).

Every stage says what it must produce, who signs its result from outside and what they are
handed; stage names live in the template only, never in the portal's code.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from karkas_ai.services.object_template import TemplateError, _parse, load_template

REPO = Path(__file__).resolve().parents[1]
TEMPLATES = sorted(
    p for p in (REPO / "templates" / "objects").glob("*.json") if p.name != "classes.json"
)
SOURCES = [
    *(REPO / "src").rglob("*.py"),
    *(
        p
        for p in (REPO / "web" / "src").rglob("*.ts*")
        if ".test." not in p.name and "/e2e/" not in str(p)
    ),
]


@pytest.mark.parametrize("path", TEMPLATES, ids=lambda p: p.stem)
def test_every_stage_has_an_outcome_gates_outside_signers_and_a_package(path: Path) -> None:
    template = load_template(path)
    assert len(template.stages) == 8
    signers = dict(template.signers)
    for number, (key, name) in enumerate(template.stages):
        info = template.stage_info[key]
        assert info.outcome, name
        assert info.signed_by and all(k in signers for k in info.signed_by), name
        assert info.package, name
        assert template.stage_number(key) == number
        if number < len(template.stages) - 1:
            assert template.stage_gates(key), f"{name}: no gates to leave it"
    # The firm never signs its own result: no signer is a member of the firm.
    assert not {"role:gip", "role:foreman", "gip", "foreman"} & set(signers)
    for old, (new, _) in template.former.items():
        assert new in template.stage_keys() and old not in template.stage_keys()


def test_stage_names_live_only_in_the_template() -> None:
    names: set[str] = set()
    for path in TEMPLATES:
        template = load_template(path)
        names |= {name for _, name in template.stages}
        names |= {name for _, name in template.former.values()}
    phrase = re.compile(r"стади\w*\s+«(" + "|".join(map(re.escape, names)) + r")»")
    hits = []
    for path in SOURCES:
        text = path.read_text(encoding="utf-8")
        rel = path.relative_to(REPO)
        hits += [f"{rel}: «{m.group(1)}»" for m in phrase.finditer(text)]
        quoted = {n for n in names if f'"{n}"' in text}
        if len(quoted) >= 3:  # a list of stages written into the code
            hits.append(f"{rel}: {sorted(quoted)}")
    assert hits == []


def test_a_stage_may_not_name_an_unknown_signer() -> None:
    data = json.loads(TEMPLATES[0].read_text(encoding="utf-8"))
    data["stages"][0]["signed_by"] = ["firm"]
    with pytest.raises(TemplateError, match="unknown signers"):
        _parse(data)
