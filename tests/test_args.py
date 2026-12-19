from pathlib import Path


def P(s):
    return str(Path(s))

from zen_launcher.args import LaunchParams, build_command, substitute


def params(**kw):
    base = dict(username="Steve", uuid="u-u-i-d", game_dir=Path("/g"), classpath=[Path("/g/a.jar"), Path("/g/c.jar")],
                natives_dir=Path("/g/n"), assets_index="12", game_assets=Path("/g/assets"))
    base.update(kw)
    return LaunchParams(**base)


MODERN = {
    "id": "1.21", "type": "release", "mainClass": "net.minecraft.client.main.Main",
    "arguments": {
        "jvm": [
            "-Djava.library.path=${natives_directory}",
            {"rules": [{"action": "allow", "os": {"name": "osx"}}], "value": ["-XstartOnFirstThread"]},
            "-cp", "${classpath}",
        ],
        "game": [
            "--username", "${auth_player_name}", "--version", "${version_name}",
            {"rules": [{"action": "allow", "features": {"has_custom_resolution": True}}],
             "value": ["--width", "${resolution_width}", "--height", "${resolution_height}"]},
        ],
    },
    "logging": {"client": {"argument": "-Dlog4j.configurationFile=${path}"}},
}


def test_substitute_leaves_unknown():
    assert substitute("a ${x} ${y}", {"x": "1"}) == "a 1 ${y}"


def test_modern_command(monkeypatch):
    from zen_launcher import sysinfo
    monkeypatch.setattr(sysinfo, "os_name", lambda: "linux")
    cmd = build_command("java", MODERN, params(memory_mb=4096, log_config=Path("/g/log.xml")))
    assert cmd[0] == "java" and "-Xmx4096M" in cmd
    assert "-XstartOnFirstThread" not in cmd
    assert f"-Djava.library.path={P('/g/n')}" in cmd
    assert cmd[cmd.index("-cp") + 1] == ":".join([P("/g/a.jar"), P("/g/c.jar")])
    assert f"-Dlog4j.configurationFile={P('/g/log.xml')}" in cmd
    main = cmd.index("net.minecraft.client.main.Main")
    assert cmd[main + 1:] == ["--username", "Steve", "--version", "1.21"]
    assert cmd.index("-cp") < main


def test_resolution_feature(monkeypatch):
    from zen_launcher import sysinfo
    monkeypatch.setattr(sysinfo, "os_name", lambda: "linux")
    cmd = build_command("java", MODERN, params(width=1280, height=720))
    assert cmd[-4:] == ["--width", "1280", "--height", "720"]


def test_legacy_arguments_and_default_jvm(monkeypatch):
    from zen_launcher import sysinfo
    monkeypatch.setattr(sysinfo, "os_name", lambda: "linux")
    legacy = {"id": "1.7.10", "mainClass": "net.minecraft.launchwrapper.Launch",
              "minecraftArguments": "--username ${auth_player_name} --uuid ${auth_uuid} --gameDir ${game_directory} --assetsDir ${game_assets}"}
    cmd = build_command("java", legacy, params(game_dir=Path("/with space/g")))
    assert f"-Djava.library.path={P('/g/n')}" in cmd and "-cp" in cmd
    tail = cmd[cmd.index("net.minecraft.launchwrapper.Launch") + 1:]
    assert tail == ["--username", "Steve", "--uuid", "u-u-i-d", "--gameDir", P("/with space/g"), "--assetsDir", P("/g/assets")]


def test_extra_jvm_args_come_before_main_class(monkeypatch):
    from zen_launcher import sysinfo
    monkeypatch.setattr(sysinfo, "os_name", lambda: "linux")
    cmd = build_command("java", MODERN, params(extra_jvm_args=["-XX:+UseG1GC"]))
    assert cmd.index("-XX:+UseG1GC") < cmd.index("net.minecraft.client.main.Main")
