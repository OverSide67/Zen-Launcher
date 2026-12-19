"""Install everything a version needs and start the game."""
from __future__ import annotations

import shlex
import subprocess
import sys
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from . import assets, java, libraries, runtime
from .args import LaunchParams, build_command
from .config import LATEST_RELEASE
from .downloader import Cancelled, Task, download_all
from .manifest import fetch_manifest, latest_release, load_version, version_dir
from .offline import offline_uuid, validate_username

LogFn = Callable[[str], None]
StageFn = Callable[[str, int, int], None]


class LaunchError(Exception):
    pass


@dataclass
class LaunchOptions:
    username: str
    version_id: str
    game_dir: Path
    runtime_dir: Path
    memory_mb: int = 2048
    java_path: str = ""
    extra_jvm_args: str = ""
    width: int | None = None
    height: int | None = None


class Launcher:
    def __init__(self, log: LogFn | None = None, progress: StageFn | None = None, cancel: threading.Event | None = None):
        self._log = log or (lambda msg: None)
        self._progress = progress or (lambda stage, done, total: None)
        self.cancel = cancel

    def _stage(self, name: str):
        self._log(name)
        return lambda done, total: self._progress(name, done, total)

    def _check_cancel(self) -> None:
        if self.cancel is not None and self.cancel.is_set():
            raise Cancelled()

    # -- Java ---------------------------------------------------------------

    def _resolve_java(self, opts: LaunchOptions, version: dict) -> Path:
        jv = version.get("javaVersion") or {"component": "jre-legacy", "majorVersion": 8}
        need, component = int(jv["majorVersion"]), jv["component"]

        if opts.java_path:
            info = java.probe(opts.java_path)
            if info is None:
                raise LaunchError(f"The Java you selected does not work: {opts.java_path}")
            if info.major < need:
                self._log(f"Warning: this version wants Java {need}, you selected Java {info.major}")
            return info.path

        installed = java.find_installed(opts.runtime_dir)
        for info in installed:
            if info.major == need:
                self._log(f"Using Java {info.version} ({info.path})")
                return info.path

        self._log(f"Java {need} not found, downloading Mojang's runtime ({component})")
        try:
            return runtime.ensure_runtime(opts.runtime_dir, component, self._stage("Java runtime"), self.cancel)
        except Cancelled:
            raise
        except Exception as e:  # network down, unsupported platform, ...
            self._log(f"Could not download the runtime: {e}")

        newer = sorted((i for i in installed if i.major > need), key=lambda i: i.major)
        if newer:
            self._log(f"Falling back to Java {newer[0].version}; the game may not work correctly")
            return newer[0].path
        raise LaunchError(f"Java {need} is required but was not found and could not be downloaded. Install it or set the path in Settings.")

    # -- main ---------------------------------------------------------------

    def prepare(self, opts: LaunchOptions) -> tuple[list[str], Path]:
        """Download whatever is missing and return ``(command, working_directory)``."""
        if not validate_username(opts.username):
            raise LaunchError("Nickname must be 3-16 characters: letters, digits or underscore.")
        game_dir = opts.game_dir
        game_dir.mkdir(parents=True, exist_ok=True)

        manifest = None
        version_id = opts.version_id
        if version_id == LATEST_RELEASE:
            self._log("Checking the latest release")
            manifest = fetch_manifest()
            version_id = latest_release(manifest)
        self._log(f"Version: {version_id}")
        version = load_version(game_dir, version_id, manifest)
        self._check_cancel()

        # client jar + libraries
        jar_id = version["_jar_id"]
        jar_path = version_dir(game_dir, jar_id) / f"{jar_id}.jar"
        tasks: list[Task] = []
        client = (version.get("downloads") or {}).get("client")
        if client:
            tasks.append(Task(client["url"], jar_path, client.get("sha1"), client.get("size")))
        elif not jar_path.is_file():
            raise LaunchError(f"Client jar is missing: {jar_path}")
        libs = libraries.resolve_libraries(version)
        libs_dir = game_dir / "libraries"
        tasks += libraries.download_tasks(libs, libs_dir)
        download_all(tasks, self._stage("Libraries"), cancel=self.cancel)
        self._check_cancel()

        # assets
        self._log("Assets")
        index_id, index = assets.fetch_index(game_dir, version)
        download_all(assets.object_tasks(game_dir, index), self._stage("Assets"), cancel=self.cancel)
        game_assets = assets.materialize_legacy(game_dir, index_id, index)
        self._check_cancel()

        # logging config (silences the log4j issues of older versions)
        log_config = None
        log_file = ((version.get("logging") or {}).get("client") or {}).get("file")
        if log_file and log_file.get("url"):
            log_config = game_dir / "assets" / "log_configs" / log_file["id"]
            download_all([Task(log_file["url"], log_config, log_file.get("sha1"), log_file.get("size"))])

        # natives
        natives_dir = version_dir(game_dir, version["id"]) / "natives"
        libraries.extract_natives(libs, libs_dir, natives_dir)

        java_path = self._resolve_java(opts, version)
        self._check_cancel()

        params = LaunchParams(
            username=opts.username,
            uuid=offline_uuid(opts.username),
            game_dir=game_dir,
            classpath=libraries.classpath_entries(libs, libs_dir) + [jar_path],
            natives_dir=natives_dir,
            assets_index=index_id,
            game_assets=game_assets,
            memory_mb=opts.memory_mb,
            extra_jvm_args=shlex.split(opts.extra_jvm_args, posix=not sys.platform.startswith("win")) if opts.extra_jvm_args else [],
            width=opts.width,
            height=opts.height,
            log_config=log_config,
        )
        return build_command(java_path, version, params), game_dir

    @staticmethod
    def start(cmd: list[str], cwd: Path) -> subprocess.Popen:
        kwargs: dict = {}
        if sys.platform.startswith("win"):
            kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW
        return subprocess.Popen(
            cmd,
            cwd=cwd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
            **kwargs,
        )
