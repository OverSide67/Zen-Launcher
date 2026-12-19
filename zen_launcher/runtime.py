"""Downloading Mojang's own Java runtimes (the ones the official launcher uses)."""
from __future__ import annotations

import json
import os
import stat
import sys
import threading
from pathlib import Path
from typing import Any

from . import sysinfo
from .downloader import ProgressFn, Task, download_all, fetch_bytes

RUNTIME_INDEX_URL = (
    "https://launchermeta.mojang.com/v1/products/java-runtime/"
    "2ec0cc96c44e5a76b9c8b7c39df7210883d12871/all.json"
)


class RuntimeUnavailable(Exception):
    pass


def platform_key() -> str:
    name, arch = sysinfo.os_name(), sysinfo.os_arch()
    if name == "windows":
        return {"x86": "windows-x86", "arm64": "windows-arm64"}.get(arch, "windows-x64")
    if name == "osx":
        return "mac-os-arm64" if arch == "arm64" else "mac-os"
    return "linux-i386" if arch == "x86" else "linux"


def java_executable(root: Path) -> Path | None:
    for rel in ("bin/java.exe", "bin/java", "jre.bundle/Contents/Home/bin/java"):
        p = root / rel
        if p.is_file():
            return p
    return None


def ensure_runtime(
    runtime_dir: Path,
    component: str,
    progress: ProgressFn | None = None,
    cancel: threading.Event | None = None,
) -> Path:
    """Install (or reuse) a Mojang runtime such as ``java-runtime-delta``; returns the java binary."""
    key = platform_key()
    root = runtime_dir / component / key / component
    existing = java_executable(root)
    if existing and (root / ".zen-complete").is_file():
        return existing

    index: dict[str, Any] = json.loads(fetch_bytes(RUNTIME_INDEX_URL))
    entries = (index.get(key) or {}).get(component) or []
    if not entries:
        raise RuntimeUnavailable(f"Mojang has no runtime '{component}' for {key}")
    manifest = json.loads(fetch_bytes(entries[0]["manifest"]["url"]))

    tasks: list[Task] = []
    executables: list[Path] = []
    links: list[tuple[Path, str]] = []
    for rel, info in manifest["files"].items():
        dest = root / rel
        kind = info["type"]
        if kind == "directory":
            dest.mkdir(parents=True, exist_ok=True)
        elif kind == "file":
            raw = info["downloads"]["raw"]
            tasks.append(Task(raw["url"], dest, raw.get("sha1"), raw.get("size")))
            if info.get("executable"):
                executables.append(dest)
        elif kind == "link":
            links.append((dest, info["target"]))

    download_all(tasks, progress=progress, cancel=cancel)

    if not sys.platform.startswith("win"):
        for exe in executables:
            exe.chmod(exe.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        for dest, target in links:
            if not dest.exists() and not dest.is_symlink():
                dest.parent.mkdir(parents=True, exist_ok=True)
                os.symlink(target, dest)

    java = java_executable(root)
    if java is None:
        raise RuntimeUnavailable(f"Runtime '{component}' installed but no java executable was found")
    (root / ".zen-complete").write_text("ok", encoding="utf-8")
    return java
