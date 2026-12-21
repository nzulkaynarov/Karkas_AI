"""The object template follows the reference process (docs/PROCESS.md, plan package 3.1).

Every stage says what it must produce, who signs its result from outside and what they are
handed; stage names live in the template only, never in the portal's code.
"""

from __future__ import annotations

import json
import os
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


def test_an_unreadable_edit_keeps_the_last_good_template(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """Plan К2: a typo or a gate kind newer than the code never breaks a page."""
    good = tmp_path / "t.json"
    good.write_text(TEMPLATES[0].read_text(encoding="utf-8"), encoding="utf-8")
    first = load_template(good)
    data = json.loads(good.read_text(encoding="utf-8"))
    data["stages"][0]["signed_by"] = ["firm"]
    good.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    stat = good.stat()
    os.utime(good, ns=(stat.st_atime_ns, stat.st_mtime_ns + 1_000_000_000))
    assert load_template(good) is first
    good.write_text("{ not json", encoding="utf-8")
    os.utime(good, ns=(stat.st_atime_ns, stat.st_mtime_ns + 2_000_000_000))
    caplog.clear()
    assert load_template(good) is first and load_template(good) is first
    # One line in the log per edit, however many pages ask.
    assert len([r for r in caplog.records if "last good version" in r.getMessage()]) == 1
