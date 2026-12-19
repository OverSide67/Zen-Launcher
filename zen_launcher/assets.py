"""Asset index and asset objects."""
from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

from .downloader import Task, download_all

RESOURCES_URL = "https://resources.download.minecraft.net/"


def fetch_index(game_dir: Path, version: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    ai = version["assetIndex"]
    path = game_dir / "assets" / "indexes" / f"{ai['id']}.json"
    download_all([Task(ai["url"], path, ai.get("sha1"), ai.get("size"))])
    return ai["id"], json.loads(path.read_text(encoding="utf-8"))


def object_tasks(game_dir: Path, index: dict[str, Any]) -> list[Task]:
    tasks = []
    for obj in index["objects"].values():
        h = obj["hash"]
        tasks.append(Task(f"{RESOURCES_URL}{h[:2]}/{h}", game_dir / "assets" / "objects" / h[:2] / h, h, obj.get("size")))
    return tasks


def materialize_legacy(game_dir: Path, index_id: str, index: dict[str, Any]) -> Path:
    """Old versions read assets by their real file names rather than by hash.

    Returns the directory to pass as ``game_assets``.
    """
    if index.get("map_to_resources"):
        target = game_dir / "resources"
    elif index.get("virtual"):
        target = game_dir / "assets" / "virtual" / index_id
    else:
        return game_dir / "assets"
    for name, obj in index["objects"].items():
        dest = target / name
        if dest.exists():
            continue
        h = obj["hash"]
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(game_dir / "assets" / "objects" / h[:2] / h, dest)
    return target
