"""Поиск Java и автоматическая загрузка Java-рантайма Mojang."""
from __future__ import annotations

import glob
import os
import re
import shutil
import subprocess
import sys
import threading
from pathlib import Path

from .config import Paths
from .net import Cancelled, Job, download_all, fetch_json

RUNTIME_URL = ("https://launchermeta.mojang.com/v1/products/java-runtime/"
               "2ec0cc96c44e5a76b9c8b7c39df7210883d12871/all.json")
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
_VER = re.compile(r'version "(\d+)(?:\.(\d+))?')
_VENDORS = ["Java", "Eclipse Adoptium", "Microsoft", "Zulu", "BellSoft", "Amazon Corretto", "Semeru", "Eclipse Foundation"]


def exe_name() -> str:
    return "java.exe" if sys.platform == "win32" else "java"


def parse_java_version(text: str) -> int | None:
    m = _VER.search(text)
    if not m:
        return None
    first = int(m.group(1))
    return int(m.group(2) or 0) if first == 1 else first  # 1.8.0 -> 8


def java_major(exe: Path) -> int | None:
    try:
        r = subprocess.run([str(exe), "-version"], capture_output=True, text=True, timeout=15, creationflags=NOWIN)
    except Exception:  # noqa: BLE001
        return None
    return parse_java_version(r.stderr + r.stdout)


def platform_key() -> str:
    arm = os.uname().machine in ("arm64", "aarch64") if hasattr(os, "uname") else False
    if sys.platform == "win32":
        import platform
        m = platform.machine().lower()
        return "windows-arm64" if m == "arm64" else ("windows-x64" if sys.maxsize > 2**32 else "windows-x86")
    if sys.platform == "darwin":
        return "mac-os-arm64" if arm else "mac-os"
    return "linux" if sys.maxsize > 2**32 else "linux-i386"


def runtime_exe(paths: Paths, component: str) -> Path | None:
    d = paths.runtime / component
    if not (d / ".complete").exists():
        return None
    for p in [d / "bin" / exe_name(), *d.glob(f"**/bin/{exe_name()}")]:
        if p.is_file():
            return p
    return None


def candidates(paths: Paths) -> list[Path]:
    found: list[Path] = []

    def add(p: Path) -> None:
        if p.is_file() and p.resolve() not in [x.resolve() for x in found]:
            found.append(p)

    if os.environ.get("JAVA_HOME"):
        add(Path(os.environ["JAVA_HOME"]) / "bin" / exe_name())
    if shutil.which("java"):
        add(Path(shutil.which("java")))
    patterns: list[str] = []
    if sys.platform == "win32":
        for env in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
            if os.environ.get(env):
                patterns += [os.path.join(os.environ[env], v, "*", "bin", "java.exe") for v in _VENDORS]
        if os.environ.get("APPDATA"):
            patterns.append(os.path.join(os.environ["APPDATA"], ".minecraft", "runtime", "*", "*", "*", "bin", "java.exe"))
    elif sys.platform == "darwin":
        patterns.append("/Library/Java/JavaVirtualMachines/*/Contents/Home/bin/java")
    else:
        patterns += ["/usr/lib/jvm/*/bin/java", os.path.expanduser("~/.sdkman/candidates/java/*/bin/java")]
    for pat in patterns:
        for p in sorted(glob.glob(pat)):
            add(Path(p))
    return found


def ensure_runtime(paths: Paths, component: str, progress=None, cancel: threading.Event | None = None) -> Path:
    exe = runtime_exe(paths, component)
    if exe:
        return exe
    entries = fetch_json(RUNTIME_URL).get(platform_key(), {}).get(component) or []
    if not entries:
        raise RuntimeError(f"Mojang не предоставляет {component} для {platform_key()}")
    manifest = fetch_json(entries[0]["manifest"]["url"])
    dest = paths.runtime / component
    jobs = []
    for rel, info in manifest["files"].items():
        if info.get("type") == "directory":
            (dest / rel).mkdir(parents=True, exist_ok=True)
        elif info.get("type") == "file":
            raw = info["downloads"]["raw"]
            jobs.append(Job(raw["url"], dest / rel, raw.get("sha1"), raw.get("size", 0), bool(info.get("executable"))))
    download_all(jobs, progress, cancel)
    (dest / ".complete").write_text("ok")
    exe = runtime_exe(paths, component)
    if not exe:
        raise RuntimeError("Java скачана, но java не найден")
    return exe


def select(paths: Paths, custom: str, version: dict, progress=None, cancel=None, stage=lambda t: None) -> Path:
    """Выбор Java: указанная вручную -> рантайм Mojang -> подходящая системная -> скачать рантайм."""
    if custom:
        p = Path(custom)
        if not p.is_file():
            raise RuntimeError(f"Указанный Java не найден: {custom}")
        return p
    jv = version.get("javaVersion") or {}
    need = int(jv.get("majorVersion", 8))
    comp = jv.get("component", "jre-legacy")
    exe = runtime_exe(paths, comp)
    if exe:
        return exe
    stage("Поиск Java…")
    found = [(p, m) for p in candidates(paths) if (m := java_major(p))]
    for p, m in found:
        if m == need:
            return p
    err: Exception | None = None
    try:
        stage(f"Скачивание Java {need}…")
        return ensure_runtime(paths, comp, progress, cancel)
    except Cancelled:
        raise
    except Exception as e:  # noqa: BLE001
        err = e
    newer = sorted((m, str(p)) for p, m in found if m > need)
    if newer:
        return Path(newer[0][1])
    raise RuntimeError(f"Нужна Java {need}, но найти или скачать её не удалось: {err}")
