import functools
import hashlib
import http.server
import json
import tempfile
import threading
import unittest
import zipfile
from pathlib import Path

from zen import launch, versions
from zen.config import Paths, Settings
from zen.java import parse_java_version
from zen.net import Cancelled, DownloadError, Job, download_all
from zen.offline import offline_uuid, valid_nickname
from zen.rules import allowed, os_name


class OfflineTests(unittest.TestCase):
    def test_uuid_is_v3_and_stable(self):
        u = offline_uuid("Steve")
        self.assertEqual(u, offline_uuid("Steve"))
        self.assertEqual(u[14], "3")
        self.assertIn(u[19], "89ab")
        self.assertNotEqual(u, offline_uuid("steve"))

    def test_nickname(self):
        self.assertTrue(valid_nickname("Steve_1"))
        for bad in ("ab", "a" * 17, "Стив", "a b", ""):
            self.assertFalse(valid_nickname(bad))


class RulesTests(unittest.TestCase):
    def test_rules(self):
        other = "linux" if os_name() != "linux" else "windows"
        self.assertTrue(allowed(None))
        self.assertTrue(allowed([{"action": "allow"}]))
        self.assertFalse(allowed([{"action": "allow", "os": {"name": other}}]))
        self.assertTrue(allowed([{"action": "allow"}, {"action": "disallow", "os": {"name": other}}]))
        self.assertFalse(allowed([{"action": "allow", "features": {"is_demo_user": True}}]))
        self.assertTrue(allowed([{"action": "allow", "features": {"is_demo_user": True}}], {"is_demo_user": True}))


class JavaTests(unittest.TestCase):
    def test_parse(self):
        self.assertEqual(parse_java_version('openjdk version "1.8.0_391"'), 8)
        self.assertEqual(parse_java_version('openjdk version "17.0.9" 2023-10-17'), 17)
        self.assertEqual(parse_java_version('openjdk version "21" 2023-09-19'), 21)
        self.assertIsNone(parse_java_version("garbage"))


class VersionTests(unittest.TestCase):
    def test_inherits_and_jar(self):
        with tempfile.TemporaryDirectory() as t:
            paths = Paths(Path(t))
            for vid, data in {
                "1.20.1": {"id": "1.20.1", "mainClass": "net.minecraft.client.main.Main", "libraries": [{"name": "a:b:1"}],
                           "arguments": {"game": ["--a"], "jvm": ["-X"]}, "downloads": {"client": {"url": "u"}}},
                "fabric-1.20.1": {"id": "fabric-1.20.1", "inheritsFrom": "1.20.1", "mainClass": "net.fabricmc.Knot",
                                  "libraries": [{"name": "c:d:2"}], "arguments": {"game": ["--b"]}},
            }.items():
                (paths.versions / vid).mkdir(parents=True)
                (paths.versions / vid / f"{vid}.json").write_text(json.dumps(data))
            v = versions.resolve(paths, "fabric-1.20.1")
            self.assertEqual(v["mainClass"], "net.fabricmc.Knot")
            self.assertEqual([x["name"] for x in v["libraries"]], ["c:d:2", "a:b:1"])
            self.assertEqual(v["arguments"]["game"], ["--a", "--b"])
            self.assertEqual(v["_jar"], "1.20.1")
            self.assertIn("client", v["downloads"])
            self.assertEqual(versions.local_versions(paths), ["1.20.1", "fabric-1.20.1"])


class LaunchTests(unittest.TestCase):
    def test_maven(self):
        self.assertEqual(launch.maven_path("net.fabricmc:fabric-loader:0.15.0"),
                         "net/fabricmc/fabric-loader/0.15.0/fabric-loader-0.15.0.jar")
        self.assertEqual(launch.maven_path("org.lwjgl:lwjgl:3.3.3:natives-windows"),
                         "org/lwjgl/lwjgl/3.3.3/lwjgl-3.3.3-natives-windows.jar")
        self.assertEqual(launch.lib_key("org.ow2.asm:asm:9.5"), launch.lib_key("org.ow2.asm:asm:9.6"))

    def test_collect_dedup_and_rules(self):
        other = "linux" if os_name() != "linux" else "windows"
        v = {"libraries": [
            {"name": "x:y:1", "downloads": {"artifact": {"path": "x/y/1/y-1.jar", "url": "u", "sha1": "s", "size": 1}}},
            {"name": "x:y:2", "downloads": {"artifact": {"path": "x/y/2/y-2.jar", "url": "u", "sha1": "s", "size": 1}}},
            {"name": "o:p:1", "rules": [{"action": "allow", "os": {"name": other}}],
             "downloads": {"artifact": {"path": "o/p/1/p-1.jar", "url": "u"}}},
            {"name": "f:g:1", "url": "https://maven.example/"},
        ]}
        libs = launch.collect_libraries(v, Paths(Path("/g")))
        names = [p.name for p in libs.classpath]
        self.assertEqual(names, ["y-1.jar", "g-1.jar"])
        self.assertEqual(libs.jobs[1].url, "https://maven.example/f/g/1/g-1.jar")

    def test_legacy_natives(self):
        key = os_name()
        v = {"libraries": [{"name": "org.lwjgl:lwjgl-platform:2.9.4", "natives": {key: "natives-" + key},
                            "extract": {"exclude": ["META-INF/"]},
                            "downloads": {"classifiers": {"natives-" + key: {"path": "n/n.jar", "url": "u", "sha1": "s", "size": 1}}}}]}
        libs = launch.collect_libraries(v, Paths(Path("/g")))
        self.assertEqual(len(libs.natives), 1)
        self.assertEqual(libs.classpath, [])

    def test_extract_natives_blocks_zip_slip(self):
        with tempfile.TemporaryDirectory() as t:
            t = Path(t)
            jar = t / "n.jar"
            with zipfile.ZipFile(jar, "w") as z:
                z.writestr("lwjgl.dll", "x")
                z.writestr("META-INF/m", "x")
                z.writestr("../evil.txt", "x")
            dest = t / "natives"
            launch.extract_natives([(jar, [])], dest)
            self.assertTrue((dest / "lwjgl.dll").exists())
            self.assertFalse((dest / "META-INF").exists())
            self.assertFalse((t / "evil.txt").exists())

    def _build(self, version):
        paths = Paths(Path("/g"))
        s = Settings(nickname="Steve", ram_mb=3072, jvm_args="-Dfoo=bar")
        return launch.build_command(version, java=Path("/j/java"), settings=s, paths=paths, classpath=["a.jar", "c.jar"],
                                    natives_dir=Path("/n"), game_assets=Path("/g/assets"), log_arg="-Dlog=1", vid="1.20.1", nick="Steve")

    def test_modern_command(self):
        v = {"mainClass": "Main", "assets": "12", "type": "release", "arguments": {
            "jvm": ["-Djava.library.path=${natives_directory}", {"rules": [{"action": "allow", "os": {"name": "nope"}}], "value": "-Xbad"},
                    "-cp", "${classpath}"],
            "game": ["--username", "${auth_player_name}", "--uuid", "${auth_uuid}",
                     {"rules": [{"action": "allow", "features": {"is_demo_user": True}}], "value": "--demo"},
                     "--assetIndex", "${assets_index_name}"]}}
        cmd = self._build(v)
        self.assertEqual(cmd[0], str(Path("/j/java")))
        self.assertIn("-Xmx3072M", cmd)
        self.assertIn("-Dfoo=bar", cmd)
        self.assertNotIn("-Xbad", cmd)
        self.assertNotIn("--demo", cmd)
        self.assertEqual(cmd[cmd.index("-cp") + 1], "a.jar" + __import__("os").pathsep + "c.jar")
        self.assertEqual(cmd[cmd.index("Main") + 1:][:2], ["--username", "Steve"])
        self.assertEqual(cmd[cmd.index("--uuid") + 1], offline_uuid("Steve").replace("-", ""))
        self.assertTrue(all("${" not in a for a in cmd))

    def test_ely_command_uses_authenticated_profile(self):
        version = {"mainClass": "Main", "arguments": {
            "jvm": ["-Djava.library.path=${natives_directory}", "-cp", "${classpath}"],
            "game": ["--username", "${auth_player_name}", "--uuid", "${auth_uuid}",
                     "--accessToken", "${auth_access_token}", "--userType", "${user_type}",
                     "--userProperties", "${user_properties}"]}}
        auth = {
            "profile": {"id": "0123456789abcdef0123456789abcdef", "name": "ElyPlayer"},
            "accessToken": "test-access-token",
            "userProperties": [{"name": "preferredLanguage", "value": "ru"}],
            "injector_path": "/game/libraries/zen/authlib-injector.jar",
        }
        paths = Paths(Path("/g"))
        cmd = launch.build_command(version, java=Path("/j/java"), settings=Settings(nickname="offline"),
                                    paths=paths, classpath=["a.jar"], natives_dir=Path("/n"),
                                    game_assets=Path("/g/assets"), log_arg=None, vid="1.20.1",
                                    nick="offline", auth=auth)
        self.assertIn("-javaagent:/game/libraries/zen/authlib-injector.jar=ely.by", cmd)
        self.assertEqual(cmd[cmd.index("--username") + 1], "ElyPlayer")
        self.assertEqual(cmd[cmd.index("--uuid") + 1], "0123456789abcdef0123456789abcdef")
        self.assertEqual(cmd[cmd.index("--accessToken") + 1], "test-access-token")
        self.assertEqual(cmd[cmd.index("--userType") + 1], "mojang")
        self.assertIn('"preferredLanguage"', cmd[cmd.index("--userProperties") + 1])

    def test_legacy_command(self):
        v = {"mainClass": "net.minecraft.client.main.Main", "assets": "legacy",
             "minecraftArguments": "--username ${auth_player_name} --session ${auth_session} --gameDir ${game_directory} --assetsDir ${game_assets}"}
        cmd = self._build(v)
        self.assertIn("-Djava.library.path=" + str(Path("/n")), cmd)
        self.assertIn("-cp", cmd)
        self.assertEqual(cmd[-2:], ["--assetsDir", str(Path("/g/assets"))])


class _Handler(http.server.SimpleHTTPRequestHandler):
    hits = 0

    def do_GET(self):
        type(self).hits += 1
        super().do_GET()

    def log_message(self, *a):
        pass


class DownloadTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "srv").mkdir()
        _Handler.hits = 0
        h = functools.partial(_Handler, directory=str(self.root / "srv"))
        self.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), h)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.base = f"http://127.0.0.1:{self.srv.server_address[1]}"

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()
        self.tmp.cleanup()

    def _file(self, name, data):
        (self.root / "srv" / name).write_bytes(data)
        return hashlib.sha1(data).hexdigest()

    def test_download_verify_and_skip(self):
        jobs = []
        for i in range(20):
            data = bytes([i]) * 5000
            jobs.append(Job(f"{self.base}/f{i}", self.root / "out" / f"f{i}", self._file(f"f{i}", data), len(data)))
        seen = []
        download_all(jobs, lambda d, t: seen.append((d, t)))
        self.assertTrue(all(j.path.read_bytes() == bytes([i]) * 5000 for i, j in enumerate(jobs)))
        self.assertEqual(seen[-1], (100000, 100000))
        hits = _Handler.hits
        download_all(jobs)
        self.assertEqual(_Handler.hits, hits)  # всё уже на месте, сеть не трогаем

    def test_corrupted_file_is_redownloaded(self):
        sha = self._file("a", b"hello")
        j = Job(f"{self.base}/a", self.root / "out" / "a", sha, 5)
        j.path.parent.mkdir()
        j.path.write_bytes(b"jello")
        download_all([j])
        self.assertEqual(j.path.read_bytes(), b"hello")

    def test_bad_hash_raises_and_leaves_no_file(self):
        self._file("b", b"data")
        j = Job(f"{self.base}/b", self.root / "out" / "b", "0" * 40, 4)
        with self.assertRaises(DownloadError):
            download_all([j])
        self.assertFalse(j.path.exists())

    def test_cancel(self):
        self._file("c", b"x" * 10)
        ev = threading.Event()
        ev.set()
        with self.assertRaises(Cancelled):
            download_all([Job(f"{self.base}/c", self.root / "out" / "c", None, 10)], cancel=ev)


if __name__ == "__main__":
    unittest.main()
