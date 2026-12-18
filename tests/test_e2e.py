"""Full install + command build against a fake "Mojang" served from local files."""
import hashlib
import json
import stat
import sys
import zipfile

import pytest

from zen_launcher import assets, sysinfo
from zen_launcher.launch import LaunchError, LaunchOptions, Launcher

pytestmark = pytest.mark.skipif(sys.platform.startswith("win"), reason="uses a shell script as fake java")


def sha1(b):
    return hashlib.sha1(b).hexdigest()


def put(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return {"url": path.as_uri(), "sha1": sha1(data), "size": len(data)}


@pytest.fixture
def world(tmp_path, monkeypatch):
    monkeypatch.setattr(sysinfo, "os_name", lambda: "linux")
    monkeypatch.setattr(sysinfo, "os_arch", lambda: "x86_64")
    remote = tmp_path / "remote"

    # assets
    objs = {"icons/a.png": b"AAAA", "sounds/b.ogg": b"BBBBBB"}
    index = {"objects": {}}
    monkeypatch.setattr(assets, "RESOURCES_URL", (remote / "res").as_uri() + "/")
    for name, data in objs.items():
        h = sha1(data)
        put(remote / "res" / h[:2] / h, data)
        index["objects"][name] = {"hash": h, "size": len(data)}
    index_info = put(remote / "indexes" / "12.json", json.dumps(index).encode())

    # libraries
    lib_info = put(remote / "lib.jar", b"libjar")
    native_zip = remote / "native.jar"
    native_zip.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(native_zip, "w") as zf:
        zf.writestr("liblwjgl.so", "native")
    native_info = {"url": native_zip.as_uri(), "sha1": sha1(native_zip.read_bytes()), "size": native_zip.stat().st_size}
    client = put(remote / "client.jar", b"clientjar")

    version = {
        "id": "9.9", "type": "release", "mainClass": "net.minecraft.client.main.Main",
        "assetIndex": {"id": "12", **index_info},
        "downloads": {"client": client},
        "javaVersion": {"component": "java-runtime-delta", "majorVersion": 21},
        "libraries": [
            {"name": "org.test:lib:1", "downloads": {"artifact": {"path": "org/test/lib/1/lib-1.jar", **lib_info}}},
            {"name": "org.test:nat:1", "natives": {"linux": "natives-linux"},
             "downloads": {"classifiers": {"natives-linux": {"path": "org/test/nat/1/nat-1-natives-linux.jar", **native_info}}}},
        ],
        "arguments": {"jvm": ["-Djava.library.path=${natives_directory}", "-cp", "${classpath}"],
                      "game": ["--username", "${auth_player_name}", "--uuid", "${auth_uuid}", "--assetIndex", "${assets_index_name}"]},
    }
    vdir = tmp_path / "game" / "versions" / "9.9"
    vdir.mkdir(parents=True)
    (vdir / "9.9.json").write_text(json.dumps(version))

    fake_java = tmp_path / "bin" / "java"
    fake_java.parent.mkdir()
    fake_java.write_text('#!/bin/sh\necho \'openjdk version "21.0.2" 2024-01-16\' >&2\n')
    fake_java.chmod(fake_java.stat().st_mode | stat.S_IXUSR)
    return tmp_path, fake_java


def opts(tmp_path, java, **kw):
    base = dict(username="Steve", version_id="9.9", game_dir=tmp_path / "game", runtime_dir=tmp_path / "rt", java_path=str(java))
    base.update(kw)
    return LaunchOptions(**base)


def test_prepare_installs_everything_and_builds_command(world):
    tmp_path, java = world
    stages = []
    cmd, cwd = Launcher(progress=lambda s, d, t: stages.append(s)).prepare(opts(tmp_path, java, memory_mb=3000))
    game = tmp_path / "game"
    assert cwd == game
    assert (game / "versions/9.9/9.9.jar").read_bytes() == b"clientjar"
    assert (game / "libraries/org/test/lib/1/lib-1.jar").is_file()
    assert (game / "versions/9.9/natives/liblwjgl.so").read_bytes() == b"native"
    assert (game / "assets/indexes/12.json").is_file()
    assert len(list((game / "assets/objects").glob("*/*"))) == 2
    assert {"Libraries", "Assets"} <= set(stages)

    assert cmd[0] == str(java) and "-Xmx3000M" in cmd
    cp = cmd[cmd.index("-cp") + 1].split(":")
    assert cp[0].endswith("lib-1.jar") and cp[-1].endswith("9.9.jar") and len(cp) == 2  # natives jar not on classpath
    tail = cmd[cmd.index("net.minecraft.client.main.Main") + 1:]
    assert tail[:2] == ["--username", "Steve"] and tail[-2:] == ["--assetIndex", "12"]


def test_second_run_downloads_nothing(world, monkeypatch):
    tmp_path, java = world
    Launcher().prepare(opts(tmp_path, java))
    import shutil
    shutil.rmtree(tmp_path / "remote")  # server gone: everything must come from cache
    cmd, _ = Launcher().prepare(opts(tmp_path, java))
    assert "net.minecraft.client.main.Main" in cmd


def test_bad_nickname_rejected(world):
    tmp_path, java = world
    with pytest.raises(LaunchError):
        Launcher().prepare(opts(tmp_path, java, username="x"))


def test_broken_java_path_reported(world):
    tmp_path, _ = world
    with pytest.raises(LaunchError):
        Launcher().prepare(opts(tmp_path, tmp_path / "nope"))
