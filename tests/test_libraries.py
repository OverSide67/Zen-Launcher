import zipfile

from zen_launcher import libraries, sysinfo


def test_maven_path():
    assert libraries.maven_path("net.fabricmc:fabric-loader:0.15.0") == \
        "net/fabricmc/fabric-loader/0.15.0/fabric-loader-0.15.0.jar"
    assert libraries.maven_path("org.lwjgl:lwjgl:3.3.3:natives-linux") == \
        "org/lwjgl/lwjgl/3.3.3/lwjgl-3.3.3-natives-linux.jar"


def test_resolve_dedupes_and_filters(monkeypatch):
    monkeypatch.setattr(sysinfo, "os_name", lambda: "linux")
    version = {"libraries": [
        {"name": "a:b:2.0", "downloads": {"artifact": {"path": "a/b/2.0/b-2.0.jar", "url": "u2", "sha1": "x", "size": 1}}},
        {"name": "a:b:1.0", "downloads": {"artifact": {"path": "a/b/1.0/b-1.0.jar", "url": "u1", "sha1": "y", "size": 1}}},
        {"name": "w:only:1", "rules": [{"action": "allow", "os": {"name": "windows"}}],
         "downloads": {"artifact": {"path": "w/only/1/only-1.jar", "url": "uw"}}},
    ]}
    libs = libraries.resolve_libraries(version)
    assert [l.path for l in libs] == ["a/b/2.0/b-2.0.jar"]  # first wins, windows-only skipped


def test_old_style_natives_not_on_classpath(monkeypatch):
    monkeypatch.setattr(sysinfo, "os_name", lambda: "windows")
    monkeypatch.setattr(sysinfo, "os_arch", lambda: "x86_64")
    version = {"libraries": [{
        "name": "org.lwjgl.lwjgl:lwjgl-platform:2.9.4",
        "natives": {"windows": "natives-windows", "linux": "natives-linux"},
        "extract": {"exclude": ["META-INF/"]},
        "downloads": {"classifiers": {"natives-windows": {"path": "p/n-win.jar", "url": "uw", "sha1": "s", "size": 5}}},
    }]}
    (lib,) = libraries.resolve_libraries(version)
    assert lib.extract and not lib.on_classpath and lib.path == "p/n-win.jar"


def test_fabric_style_library_without_downloads():
    version = {"libraries": [{"name": "org.ow2.asm:asm:9.6", "url": "https://maven.fabricmc.net/"}]}
    (lib,) = libraries.resolve_libraries(version)
    assert lib.url == "https://maven.fabricmc.net/org/ow2/asm/asm/9.6/asm-9.6.jar"


def test_extract_natives(tmp_path):
    libs_dir, natives = tmp_path / "libs", tmp_path / "natives"
    jar = libs_dir / "n.jar"
    jar.parent.mkdir()
    with zipfile.ZipFile(jar, "w") as zf:
        zf.writestr("META-INF/MANIFEST.MF", "x")
        zf.writestr("lwjgl.dll", "bin")
    lib = libraries.LibFile("n.jar", "", on_classpath=False, extract=True)
    assert libraries.extract_natives([lib], libs_dir, natives) == 1
    assert (natives / "lwjgl.dll").read_bytes() == b"bin"
    assert not (natives / "META-INF").exists()
    assert libraries.extract_natives([lib], libs_dir, natives) == 0  # idempotent


def test_new_style_natives_are_flattened(tmp_path):
    libs_dir, natives = tmp_path / "libs", tmp_path / "natives"
    jar = libs_dir / "n.jar"
    jar.parent.mkdir()
    with zipfile.ZipFile(jar, "w") as zf:
        zf.writestr("linux/x64/org/lwjgl/liblwjgl.so", "bin")
        zf.writestr("linux/x64/org/lwjgl/lwjgl.so.sha1", "hash")
    lib = libraries.LibFile("n.jar", "", extract=True, flatten=True)
    libraries.extract_natives([lib], libs_dir, natives)
    assert [p.name for p in natives.iterdir()] == ["liblwjgl.so"]
