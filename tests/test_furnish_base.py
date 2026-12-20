"""The furnish scene is built on the server and follows the models: rebuilt when a source
changes, never served stale."""

from __future__ import annotations

import gzip
import json
import stat
import sys
from pathlib import Path

import pytest

from karkas_ai.services import furnish_base

REPO = Path(__file__).resolve().parents[1]


def _fake_node(tmp_path: Path) -> Path:
    """Stands in for Node + the bundle: writes the scene with the sources it was asked for."""
    path = tmp_path / "fake-node"
    body = (
        "import json, sys\n"
        "req = json.load(open(sys.argv[2]))\n"
        "open(req['out_json'], 'w').write(json.dumps({'kind': 'furnish_base',"
        " 'sources': req['sources'], 'scene': {'nodes': {}, 'rootNodeIds': []}}))\n"
        "open(req['out_json'] + '.calls', 'a').write('x')\n"
        "print('FURNISH_BASE_RESULT {\"nodes\": 0}')\n"
    )
    path.write_text(f"#!{sys.executable}\n{body}", encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IEXEC)
    return path


def _repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = tmp_path / "repo"
    for path in furnish_base.source_paths(root).values():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(path.name, encoding="utf-8")
    (root / furnish_base.BUNDLE).parent.mkdir(parents=True)
    (root / furnish_base.BUNDLE).write_text("// bundle", encoding="utf-8")
    (root / furnish_base.WASM_DIR).mkdir(parents=True)
    (root / "web").mkdir(exist_ok=True)
    monkeypatch.setattr(furnish_base, "list_eh_openings", lambda _root: [])
    return root


def test_scene_follows_its_sources(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = _repo(tmp_path, monkeypatch)
    node = _fake_node(tmp_path)
    calls = furnish_base.scene_path(root).with_name("scene.json.calls")
    assert furnish_base.can_build(root, node)
    assert not furnish_base.is_fresh(root)

    packed = furnish_base.ensure_furnish_base(root, node)
    data = json.loads(gzip.decompress(packed.read_bytes()))
    assert data["sources"] == furnish_base.current_sources(root)
    assert set(data["sources"]) == {
        "dream_home.ifc",
        "yangibazar.ifc",
        "eh_section_1200.json",
        "eh_table.csv",
    }
    furnish_base.ensure_furnish_base(root, node)
    assert calls.read_text() == "x"  # fresh: not rebuilt

    # the house model changes (an EH rebuild, a LiDAR apply): the next request rebuilds
    furnish_base.source_paths(root)["dream_home.ifc"].write_text("new house", encoding="utf-8")
    assert not furnish_base.is_fresh(root)
    furnish_base.ensure_furnish_base(root, node)
    assert calls.read_text() == "xx"
    assert furnish_base.is_fresh(root)


def test_missing_builder_is_reported(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = _repo(tmp_path, monkeypatch)
    (root / furnish_base.BUNDLE).unlink()
    with pytest.raises(furnish_base.FurnishBaseError, match="pnpm --dir web build"):
        furnish_base.ensure_furnish_base(root, _fake_node(tmp_path))
    with pytest.raises(furnish_base.FurnishBaseError, match="KARKAS_NODE_CMD"):
        furnish_base.build_furnish_base(root, tmp_path / "no-node")


@pytest.mark.skipif(
    not furnish_base.can_build(REPO), reason="needs Node and the built web/dist-server bundle"
)
def test_real_build_has_the_whole_house(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The real builder on the repo models: every opening placed, arches cut, plot around."""
    monkeypatch.setattr(furnish_base, "BASE_DIR", tmp_path / "base")
    monkeypatch.setattr(
        furnish_base, "scene_path", lambda _root: tmp_path / "base" / furnish_base.SCENE_NAME
    )
    (tmp_path / "base").mkdir()
    report = furnish_base.build_furnish_base(REPO)
    assert report["openings_unmatched"] == []
    assert report["openings_placed"] == 18
    assert report["passages"] == ["EH_E1_Wall_05_Opening_01", "EH_E1_Wall_06_Opening_01"]
    assert report["site"]["buildings"] == ["NH", "SB"]
    scene = json.loads((tmp_path / "base" / furnish_base.SCENE_NAME).read_text(encoding="utf-8"))
    assert scene["sources"] == furnish_base.current_sources(REPO)
