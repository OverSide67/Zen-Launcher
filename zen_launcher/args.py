"""Building the java command line from a version JSON."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping

from . import LAUNCHER_NAME, __version__, sysinfo
from .rules import is_allowed


@dataclass
class LaunchParams:
    username: str
    uuid: str
    game_dir: Path
    classpath: list[Path]
    natives_dir: Path
    assets_index: str
    game_assets: Path
    memory_mb: int = 2048
    extra_jvm_args: list[str] = field(default_factory=list)
    width: int | None = None
    height: int | None = None
    log_config: Path | None = None
    access_token: str = "0"
    user_type: str = "msa"


def _flatten(args: list[Any], features: Mapping[str, bool]) -> list[str]:
    out: list[str] = []
    for a in args:
        if isinstance(a, str):
            out.append(a)
        elif is_allowed(a.get("rules"), features):
            value = a["value"]
            out.extend([value] if isinstance(value, str) else value)
    return out


def substitute(arg: str, variables: Mapping[str, str]) -> str:
    return re.sub(r"\$\{(\w+)\}", lambda m: variables.get(m.group(1), m.group(0)), arg)


def build_command(java: Path | str, version: Mapping[str, Any], p: LaunchParams) -> list[str]:
    sep = sysinfo.classpath_separator()
    features = {"has_custom_resolution": bool(p.width and p.height)}
    variables = {
        "auth_player_name": p.username,
        "auth_uuid": p.uuid,
        "auth_access_token": p.access_token,
        "auth_session": p.access_token,
        "auth_xuid": "0",
        "clientid": "0",
        "user_type": p.user_type,
        "user_properties": "{}",
        "version_name": version["id"],
        "version_type": version.get("type", "release"),
        "game_directory": str(p.game_dir),
        "assets_root": str(p.game_dir / "assets"),
        "assets_index_name": p.assets_index,
        "game_assets": str(p.game_assets),
        "natives_directory": str(p.natives_dir),
        "library_directory": str(p.game_dir / "libraries"),
        "classpath": sep.join(str(x) for x in p.classpath),
        "classpath_separator": sep,
        "launcher_name": LAUNCHER_NAME,
        "launcher_version": __version__,
        "resolution_width": str(p.width or ""),
        "resolution_height": str(p.height or ""),
    }

    arguments = version.get("arguments")
    if arguments:
        jvm = _flatten(arguments.get("jvm", []), features)
        game = _flatten(arguments.get("game", []), features)
    else:  # pre-1.13: a single space separated string
        jvm = []
        game = version.get("minecraftArguments", "").split()
    if not any("${classpath}" in a for a in jvm):
        jvm += ["-cp", "${classpath}"]
    if not any("java.library.path" in a for a in jvm):
        jvm.insert(0, "-Djava.library.path=${natives_directory}")

    log_arg: list[str] = []
    logging_cfg = (version.get("logging") or {}).get("client")
    if p.log_config and logging_cfg:
        log_arg = [logging_cfg["argument"].replace("${path}", str(p.log_config))]

    if p.width and p.height and not arguments:  # legacy versions have no resolution rule
        game += ["--width", str(p.width), "--height", str(p.height)]

    memory = [f"-Xmx{p.memory_mb}M", f"-Xms{min(512, p.memory_mb)}M"]
    cmd = [str(java), *memory, *p.extra_jvm_args, *(substitute(a, variables) for a in jvm), *log_arg]
    cmd.append(version["mainClass"])
    cmd.extend(substitute(a, variables) for a in game)
    return cmd
