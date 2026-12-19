import json

import pytest

from zen_launcher import manifest


def write(game_dir, vid, data):
    d = game_dir / "versions" / vid
    d.mkdir(parents=True)
    (d / f"{vid}.json").write_text(json.dumps(data))


def test_inherits_from_merges(tmp_path):
    write(tmp_path, "1.20.1", {
        "id": "1.20.1", "mainClass": "vanilla.Main", "libraries": [{"name": "v:lib:1"}],
        "arguments": {"game": ["--a"], "jvm": ["-Dv"]}, "downloads": {"client": {"url": "x"}},
    })
    write(tmp_path, "fabric-1.20.1", {
        "id": "fabric-1.20.1", "inheritsFrom": "1.20.1", "mainClass": "fabric.Knot",
        "libraries": [{"name": "f:lib:2"}], "arguments": {"game": ["--b"], "jvm": []},
    })
    v = manifest.load_version(tmp_path, "fabric-1.20.1")
    assert v["id"] == "fabric-1.20.1" and v["mainClass"] == "fabric.Knot"
    assert [l["name"] for l in v["libraries"]] == ["f:lib:2", "v:lib:1"]
    assert v["arguments"]["game"] == ["--a", "--b"]
    assert v["_jar_id"] == "1.20.1" and "downloads" in v


def test_plain_version_jar_id(tmp_path):
    write(tmp_path, "1.8.9", {"id": "1.8.9"})
    assert manifest.load_version(tmp_path, "1.8.9")["_jar_id"] == "1.8.9"


def test_local_versions_and_remote_filter(tmp_path):
    write(tmp_path, "b", {"id": "b"})
    write(tmp_path, "a", {"id": "a"})
    (tmp_path / "versions" / "junk").mkdir()
    assert manifest.local_versions(tmp_path) == ["a", "b"]
    m = {"latest": {"release": "2"}, "versions": [
        {"id": "3-snap", "type": "snapshot"}, {"id": "2", "type": "release"}, {"id": "1", "type": "release"}]}
    assert manifest.list_remote(m) == ["2", "1"]
    assert manifest.list_remote(m, True) == ["3-snap", "2", "1"]


def test_unknown_version_raises(tmp_path):
    with pytest.raises(manifest.VersionNotFound):
        manifest.ensure_version_json(tmp_path, "nope", {"versions": []})
