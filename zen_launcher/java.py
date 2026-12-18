"""Finding installed Java runtimes."""
from __future__ import annotations

import glob
import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

from . import sysinfo

_EXE = "java.exe" if sys.platform.startswith("win") else "java"


@dataclass(frozen=True)
class JavaInfo:
    path: Path
    major: int
    version: str


def parse_major(output: str) -> int | None:
    """``java -version`` prints e.g. ``openjdk version "21.0.1"`` or ``java version "1.8.0_392"``."""
    m = re.search(r'version "(\d+)(?:\.(\d+))?', output)
    if m:
        first, second = int(m.group(1)), m.group(2)
        return int(second) if first == 1 and second is not None else first
    m = re.search(r"(?:openjdk|java)\s+(\d+)", output)
    return int(m.group(1)) if m else None


def probe(path: Path | str) -> JavaInfo | None:
    kwargs = {}
    if sys.platform.startswith("win"):
        kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW
    try:
        res = subprocess.run([str(path), "-version"], capture_output=True, text=True, timeout=15, **kwargs)
    except (OSError, subprocess.SubprocessError):
        return None
    text = (res.stderr or "") + (res.stdout or "")
    major = parse_major(text)
    if major is None:
        return None
    m = re.search(r'version "([^"]+)"', text)
    return JavaInfo(Path(path), major, m.group(1) if m else str(major))


def _globs(patterns: Iterable[str]) -> list[Path]:
    found: list[Path] = []
    for pattern in patterns:
        found.extend(Path(p) for p in sorted(glob.glob(pattern)))
    return found


def candidates(runtime_dir: Path | None = None) -> list[Path]:
    paths: list[Path] = []
    home = os.environ.get("JAVA_HOME")
    if home:
        paths.append(Path(home) / "bin" / _EXE)
    which = shutil.which("java")
    if which:
        paths.append(Path(which))

    name = sysinfo.os_name()
    if name == "windows":
        roots = [os.environ.get(v) for v in ("ProgramFiles", "ProgramFiles(x86)", "ProgramW6432", "LOCALAPPDATA")]
        subdirs = ["Java", "Eclipse Adoptium", "Microsoft", "Zulu", "BellSoft", "Amazon Corretto", "Semeru", "Temurin"]
        patterns = [str(Path(r) / s / "*" / "bin" / _EXE) for r in roots if r for s in subdirs]
    elif name == "osx":
        patterns = [
            "/Library/Java/JavaVirtualMachines/*/Contents/Home/bin/java",
            str(Path.home() / "Library/Java/JavaVirtualMachines/*/Contents/Home/bin/java"),
            "/opt/homebrew/opt/openjdk*/bin/java",
        ]
    else:
        patterns = [
            "/usr/lib/jvm/*/bin/java",
            "/usr/java/*/bin/java",
            str(Path.home() / ".sdkman/candidates/java/*/bin/java"),
        ]
    paths.extend(_globs(patterns))

    if runtime_dir is not None:
        r = str(runtime_dir)
        paths.extend(_globs([f"{r}/*/*/*/bin/{_EXE}", f"{r}/*/*/*/jre.bundle/Contents/Home/bin/java"]))
    return paths


def find_installed(runtime_dir: Path | None = None) -> list[JavaInfo]:
    seen: set[str] = set()
    infos: list[JavaInfo] = []
    for p in candidates(runtime_dir):
        if not p.is_file():
            continue
        key = str(p.resolve())
        if key in seen:
            continue
        seen.add(key)
        info = probe(p)
        if info:
            infos.append(info)
    return infos
