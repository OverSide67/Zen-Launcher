"""Turning a version's ``libraries`` list into files to download, classpath entries and natives."""
from __future__ import annotations

import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping

from . import sysinfo
from .downloader import Task
from .rules import is_allowed

DEFAULT_MAVEN = "https://libraries.minecraft.net/"
_NATIVE_SUFFIXES = (".dll", ".so", ".dylib", ".jnilib")


@dataclass
class LibFile:
    path: str  # relative to <game>/libraries
    url: str
    sha1: str | None = None
    size: int | None = None
    on_classpath: bool = True
    extract: bool = False
    flatten: bool = False  # new-style natives jars: keep only the native binaries
    exclude: list[str] = field(default_factory=lambda: ["META-INF/"])


def maven_path(name: str) -> str:
    ext = "jar"
    if "@" in name:
        name, ext = name.split("@", 1)
    parts = name.split(":")
    group, artifact, version = parts[0], parts[1], parts[2]
    classifier = parts[3] if len(parts) > 3 else None
    filename = f"{artifact}-{version}" + (f"-{classifier}" if classifier else "") + f".{ext}"
    return f"{group.replace('.', '/')}/{artifact}/{version}/{filename}"


def _dedupe_key(name: str) -> str:
    parts = name.split("@", 1)[0].split(":")
    return ":".join([parts[0], parts[1], *parts[3:]])


def resolve_libraries(version: Mapping[str, Any], features: Mapping[str, bool] | None = None) -> list[LibFile]:
    out: list[LibFile] = []
    seen: set[str] = set()
    for lib in version.get("libraries", []):
        if not is_allowed(lib.get("rules"), features):
            continue
        name = lib["name"]
        downloads = lib.get("downloads") or {}
        natives = lib.get("natives")

        if natives:  # pre-1.19 style: separate classifier jar, extracted, not on the classpath
            classifier = natives.get(sysinfo.os_name())
            if not classifier:
                continue
            classifier = classifier.replace("${arch}", sysinfo.bitness())
            art = (downloads.get("classifiers") or {}).get(classifier)
            if art:
                path, url, sha1, size = art["path"], art.get("url", ""), art.get("sha1"), art.get("size")
            else:
                path = maven_path(f"{name}:{classifier}")
                url, sha1, size = lib.get("url", DEFAULT_MAVEN).rstrip("/") + "/" + path, None, None
            exclude = (lib.get("extract") or {}).get("exclude", ["META-INF/"])
            out.append(LibFile(path, url, sha1, size, on_classpath=False, extract=True, exclude=exclude))
            continue

        key = _dedupe_key(name)
        if key in seen:
            continue
        seen.add(key)

        art = downloads.get("artifact")
        if art:
            path, url, sha1, size = art.get("path") or maven_path(name), art.get("url", ""), art.get("sha1"), art.get("size")
        else:  # Fabric/Quilt style: only a name and a maven base URL
            path = maven_path(name)
            url = lib.get("url", DEFAULT_MAVEN).rstrip("/") + "/" + path
            sha1, size = lib.get("sha1"), lib.get("size")
        is_native_jar = ":natives-" in name
        out.append(LibFile(path, url, sha1, size, on_classpath=True, extract=is_native_jar, flatten=is_native_jar))
    return out


def download_tasks(libs: list[LibFile], libraries_dir: Path) -> list[Task]:
    # An empty URL means "provided by an installer"; the file just has to exist.
    return [Task(lib.url, libraries_dir / lib.path, lib.sha1, lib.size) for lib in libs if lib.url]


def classpath_entries(libs: list[LibFile], libraries_dir: Path) -> list[Path]:
    return [libraries_dir / lib.path for lib in libs if lib.on_classpath]


def extract_natives(libs: list[LibFile], libraries_dir: Path, natives_dir: Path) -> int:
    """Unpack native libraries into ``natives_dir``. Returns the number of files written."""
    natives_dir.mkdir(parents=True, exist_ok=True)
    written = 0
    for lib in libs:
        if not lib.extract:
            continue
        jar = libraries_dir / lib.path
        if not jar.is_file():
            continue
        with zipfile.ZipFile(jar) as zf:
            for info in zf.infolist():
                if info.is_dir() or any(info.filename.startswith(x) for x in lib.exclude):
                    continue
                if lib.flatten:
                    base = Path(info.filename).name
                    if not base.endswith(_NATIVE_SUFFIXES):
                        continue
                    target = natives_dir / base
                else:
                    target = natives_dir / info.filename
                if target.is_file() and target.stat().st_size == info.file_size:
                    continue  # already extracted (and possibly locked by a running game)
                target.parent.mkdir(parents=True, exist_ok=True)
                try:
                    target.write_bytes(zf.read(info))
                    written += 1
                except PermissionError:
                    pass
    return written
