"""Манифест версий, version.json и наследование (inheritsFrom) для Fabric/Forge и т.п."""
from __future__ import annotations

import json

from .config import Paths
from .net import Job, download_all, fetch_json

MANIFEST_URL = "https://piston-meta.mojang.com/mc/game/version_manifest_v2.json"


def fetch_manifest() -> dict:
    return fetch_json(MANIFEST_URL)


def local_versions(paths: Paths) -> list[str]:
    if not paths.versions.is_dir():
        return []
    return [d.name for d in sorted(paths.versions.iterdir()) if (d / f"{d.name}.json").is_file()]


def merge(parent: dict, child: dict) -> dict:
    res = {**parent, **{k: v for k, v in child.items() if k not in ("libraries", "arguments", "inheritsFrom")}}
    res["libraries"] = child.get("libraries", []) + parent.get("libraries", [])
    if "arguments" in parent or "arguments" in child:
        pa, ca = parent.get("arguments", {}), child.get("arguments", {})
        res["arguments"] = {k: pa.get(k, []) + ca.get(k, []) for k in ("game", "jvm")}
    return res


def resolve(paths: Paths, vid: str, index: dict | None = None, _depth: int = 0) -> dict:
    """Возвращает итоговый version.json; недостающее скачивает по манифесту."""
    if _depth > 5:
        raise ValueError("Цикл в inheritsFrom")
    f = paths.versions / vid / f"{vid}.json"
    if not f.is_file():
        entry = (index or {}).get(vid)
        if not entry:
            raise FileNotFoundError(f"Версия {vid} не найдена (нет связи с серверами Mojang?)")
        download_all([Job(entry["url"], f, entry.get("sha1"))])
    data = json.loads(f.read_text("utf-8"))
    parent_id = data.get("inheritsFrom")
    if parent_id:
        parent = resolve(paths, parent_id, index, _depth + 1)
        jar = data.get("jar") or parent["_jar"]
        data = merge(parent, data)
    else:
        jar = data.get("jar") or vid
    data["_jar"] = jar
    return data
