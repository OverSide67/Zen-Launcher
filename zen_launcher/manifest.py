"""Mojang's version manifest and per-version JSON files (including ``inheritsFrom``)."""
from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

from .downloader import Task, download_one, fetch_bytes

MANIFEST_URL = "https://piston-meta.mojang.com/mc/game/version_manifest_v2.json"


class VersionNotFound(Exception):
    pass


def fetch_manifest() -> dict[str, Any]:
    return json.loads(fetch_bytes(MANIFEST_URL))


def latest_release(manifest: dict[str, Any]) -> str:
    return manifest["latest"]["release"]


def list_remote(manifest: dict[str, Any], include_snapshots: bool = False) -> list[str]:
    kinds = {"release", "snapshot", "old_beta", "old_alpha"} if include_snapshots else {"release"}
    return [v["id"] for v in manifest["versions"] if v.get("type") in kinds]


def version_dir(game_dir: Path, version_id: str) -> Path:
    return game_dir / "versions" / version_id


def local_versions(game_dir: Path) -> list[str]:
    root = game_dir / "versions"
    if not root.is_dir():
        return []
    return sorted(p.name for p in root.iterdir() if (p / f"{p.name}.json").is_file())


def _read(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def ensure_version_json(game_dir: Path, version_id: str, manifest: dict[str, Any] | None = None) -> dict[str, Any]:
    path = version_dir(game_dir, version_id) / f"{version_id}.json"
    if path.is_file():
        return _read(path)
    manifest = manifest or fetch_manifest()
    entry = next((v for v in manifest["versions"] if v["id"] == version_id), None)
    if entry is None:
        raise VersionNotFound(f"Unknown Minecraft version: {version_id}")
    download_one(Task(entry["url"], path, entry.get("sha1")))
    return _read(path)


def merge_versions(parent: dict[str, Any], child: dict[str, Any]) -> dict[str, Any]:
    """Combine a modded profile (Fabric, Forge, ...) with the vanilla version it extends."""
    merged = copy.deepcopy(parent)
    for key, value in child.items():
        if key == "libraries":
            merged["libraries"] = list(value) + merged.get("libraries", [])
        elif key == "arguments":
            args = merged.setdefault("arguments", {"game": [], "jvm": []})
            for kind in ("game", "jvm"):
                args[kind] = list(args.get(kind, [])) + list(value.get(kind, []))
        elif key in ("inheritsFrom", "jar"):
            continue
        else:
            merged[key] = value
    merged["_jar_id"] = child.get("jar") or parent["_jar_id"]
    return merged


def load_version(
    game_dir: Path, version_id: str, manifest: dict[str, Any] | None = None, _depth: int = 0
) -> dict[str, Any]:
    """Load a version, downloading its JSON if needed and resolving ``inheritsFrom``."""
    data = ensure_version_json(game_dir, version_id, manifest)
    parent_id = data.get("inheritsFrom")
    if not parent_id:
        data["_jar_id"] = data.get("jar") or version_id
        return data
    if _depth > 5:
        raise VersionNotFound(f"inheritsFrom chain too deep at {version_id}")
    parent = load_version(game_dir, parent_id, manifest, _depth + 1)
    return merge_versions(parent, data)
