"""Установка модлоадеров в один клик через официальные метаданные и установщики."""
from __future__ import annotations

import json
import re
from html.parser import HTMLParser
from http.cookiejar import CookieJar
from urllib.parse import parse_qs, urljoin, urlparse
from urllib.request import HTTPCookieProcessor, build_opener
import shutil
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.request import Request, urlopen

from .config import Paths
from .net import Job, download_all, fetch_json


def _read(url: str) -> bytes:
    req = Request(url, headers={"User-Agent": "ZenLauncher/0.2"})
    with urlopen(req, timeout=30) as response:
        return response.read()


def _write_profile(paths: Paths, profile: dict) -> str:
    version_id = profile.get("id")
    if not version_id or not re.fullmatch(r"[A-Za-z0-9._-]+", version_id) or not profile.get("inheritsFrom"):
        raise ValueError("Сервер модлоадера вернул некорректный профиль.")
    folder = paths.versions / version_id
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{version_id}.json").write_text(
        json.dumps(profile, ensure_ascii=False, indent=2), "utf-8"
    )
    return version_id


def _fabric(paths: Paths, mc: str, cancel, progress) -> str:
    loaders = fetch_json(f"https://meta.fabricmc.net/v2/versions/loader/{mc}")
    if not loaders:
        raise RuntimeError(f"Fabric не поддерживает Minecraft {mc}.")
    loader = loaders[0]["loader"]["version"]
    profile = fetch_json(
        f"https://meta.fabricmc.net/v2/versions/loader/{mc}/{loader}/profile/json"
    )
    return _write_profile(paths, profile)


def _quilt(paths: Paths, mc: str, cancel, progress) -> str:
    loaders = fetch_json(f"https://meta.quiltmc.org/v3/versions/loader/{mc}")
    if not loaders:
        raise RuntimeError(f"Quilt не поддерживает Minecraft {mc}.")
    loader = loaders[0]["version"]
    profile = fetch_json(
        f"https://meta.quiltmc.org/v3/versions/loader/{mc}/{loader}/profile/json"
    )
    return _write_profile(paths, profile)


def _java_path(configured: str) -> str:
    candidate = configured.strip()
    if candidate and Path(candidate).is_file():
        return candidate
    found = shutil.which("java")
    if found:
        return found
    raise RuntimeError("Для установки Forge/NeoForge нужна Java. Укажи Java в настройках лаунчера.")


def _run_installer(paths: Paths, url: str, filename: str, java: str, cancel, progress) -> str:
    installer = paths.game / "installers" / filename
    # Forge-family installers expect the standard launcher profile file in the target directory.
    profile_file = paths.game / "launcher_profiles.json"
    if not profile_file.exists():
        profile_file.write_text(json.dumps({"profiles": {}, "selectedProfile": "(Default)"}), "utf-8")
    download_all([Job(url, installer)], progress, cancel)
    if cancel.is_set():
        from .net import Cancelled
        raise Cancelled()
    proc = subprocess.run(
        [java, "-jar", str(installer), "--installClient", str(paths.game)],
        cwd=str(paths.game), capture_output=True, text=True, timeout=600,
    )
    output = (proc.stdout or "") + "\n" + (proc.stderr or "")
    if proc.returncode:
        raise RuntimeError("Установщик завершился с ошибкой:\n" + output[-2500:])
    match = re.search(r"(?:Successfully installed client profile|Installed profile)\s*['\"]?([^\s'\"!]+)", output, re.I)
    if match:
        return match.group(1)
    # Installer normally writes a version JSON even when output wording changes.
    candidates = sorted(
        (p for p in paths.versions.iterdir() if p.is_dir() and (p / f"{p.name}.json").is_file()),
        key=lambda p: p.stat().st_mtime, reverse=True,
    ) if paths.versions.exists() else []
    if candidates:
        return candidates[0].name
    raise RuntimeError("Установщик не создал профиль Minecraft.\n" + output[-1800:])


def _forge(paths: Paths, mc: str, java: str, cancel, progress) -> str:
    promotions = fetch_json("https://files.minecraftforge.net/net/minecraftforge/forge/promotions_slim.json")
    promos = promotions.get(" promos", promotions.get("promos", {}))
    build = promos.get(f"{mc}-recommended") or promos.get(f"{mc}-latest")
    if not build:
        raise RuntimeError(f"Forge пока не публикует установщик для Minecraft {mc}.")
    version = f"{mc}-{build}"
    url = f"https://maven.minecraftforge.net/net/minecraftforge/forge/{version}/forge-{version}-installer.jar"
    return _run_installer(paths, url, f"forge-{version}-installer.jar", java, cancel, progress)


def _neoforge(paths: Paths, mc: str, java: str, cancel, progress) -> str:
    raw = _read("https://maven.neoforged.net/releases/net/neoforged/neoforge/maven-metadata.xml")
    root = ET.fromstring(raw)
    versions = [v.text for v in root.findall(".//version") if v.text]
    # NeoForge versions encode MC major/minor in the first component (e.g. 21.1.x -> MC 1.21.1).
    parts = mc.split(".")
    if len(parts) < 2:
        raise RuntimeError("Некорректная версия Minecraft.")
    prefix = ".".join(parts[1:]) + "."
    matches = [v for v in versions if v.startswith(prefix)]
    if not matches:
        raise RuntimeError(f"NeoForge не найден для Minecraft {mc}.")
    version = matches[-1]
    url = f"https://maven.neoforged.net/releases/net/neoforged/neoforge/{version}/neoforge-{version}-installer.jar"
    return _run_installer(paths, url, f"neoforge-{version}-installer.jar", java, cancel, progress)



class _OptiFineLinks(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag.lower() != "a":
            return
        href = dict(attrs).get("href", "")
        if ("downloadx?" in href or "adloadx?" in href) and "f=" in href:
            self.links.append(urljoin("https://optifine.net/", href))


def _optifine(paths: Paths, mc: str, cancel, progress) -> str:
    parser = _OptiFineLinks()
    parser.feed(_read("https://optifine.net/downloads").decode("utf-8", "replace"))
    matches = []
    for link in parser.links:
        filename = parse_qs(urlparse(link).query).get("f", [""])[0]
        if filename.startswith(f"OptiFine_{mc}_") and filename.lower().endswith(".jar"):
            matches.append((filename, link))
    if not matches:
        raise RuntimeError(f"На официальном сайте OptiFine нет сборки для Minecraft {mc}.")
    filename, landing_url = matches[0]
    if cancel.is_set():
        from .net import Cancelled
        raise Cancelled()
    opener = build_opener(HTTPCookieProcessor(CookieJar()))
    opener.addheaders = [("User-Agent", "ZenLauncher/0.2"), ("Referer", "https://optifine.net/downloads")]
    landing = opener.open(landing_url, timeout=30).read().decode("utf-8", "replace")
    direct_parser = _OptiFineLinks()
    direct_parser.feed(landing)
    direct = next((u for u in direct_parser.links if "downloadx?" in u), None)
    if not direct:
        raise RuntimeError("OptiFine не предоставил прямую ссылку на файл. Попробуй позже.")
    target = paths.game / "mods" / filename
    target.parent.mkdir(parents=True, exist_ok=True)
    with opener.open(direct, timeout=60) as response, target.open("wb") as output:
        while True:
            if cancel.is_set():
                from .net import Cancelled
                raise Cancelled()
            chunk = response.read(1 << 16)
            if not chunk:
                break
            output.write(chunk)
    import zipfile
    if not zipfile.is_zipfile(target):
        target.unlink(missing_ok=True)
        raise RuntimeError("Официальный сервер OptiFine вернул не JAR-файл.")
    return f"{filename} (папка mods)"


def install_loader(game_dir: Path, minecraft_version: str, loader: str, java_path: str = "",
                   cancel=None, progress=None) -> str:
    """Устанавливает Fabric, Quilt, Forge или NeoForge в каталог игры."""
    import threading
    cancel = cancel or threading.Event()
    paths = Paths(Path(game_dir))
    paths.game.mkdir(parents=True, exist_ok=True)
    paths.versions.mkdir(parents=True, exist_ok=True)
    if not re.fullmatch(r"\d+\.\d+(?:\.\d+)?", minecraft_version):
        raise ValueError("Выбери корректную версию Minecraft.")
    key = loader.strip().lower()
    if key == "fabric":
        return _fabric(paths, minecraft_version, cancel, progress)
    if key == "quilt":
        return _quilt(paths, minecraft_version, cancel, progress)
    if key == "optifine":
        return _optifine(paths, minecraft_version, cancel, progress)
    java = _java_path(java_path)
    if key == "forge":
        return _forge(paths, minecraft_version, java, cancel, progress)
    if key in ("neoforge", "neo forge"):
        return _neoforge(paths, minecraft_version, java, cancel, progress)
    raise ValueError(f"Неизвестный загрузчик: {loader}")
