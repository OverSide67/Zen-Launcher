"""Persistent launcher settings."""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, fields
from pathlib import Path

from . import paths

LATEST_RELEASE = "Latest release"


@dataclass
class Settings:
    username: str = ""
    version: str = LATEST_RELEASE
    show_snapshots: bool = False
    memory_mb: int = 2048
    java_path: str = ""
    game_dir: str = ""
    extra_jvm_args: str = ""

    def game_path(self) -> Path:
        return Path(self.game_dir) if self.game_dir else paths.default_game_dir()

    @classmethod
    def load(cls, path: Path | None = None) -> "Settings":
        path = path or paths.config_file()
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return cls()
        if not isinstance(raw, dict):
            return cls()
        known = {f.name: f for f in fields(cls)}
        clean = {}
        for key, value in raw.items():
            f = known.get(key)
            if f is not None and isinstance(value, type(getattr(cls(), key))):
                clean[key] = value
        return cls(**clean)

    def save(self, path: Path | None = None) -> None:
        path = path or paths.config_file()
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(asdict(self), indent=2, ensure_ascii=False), encoding="utf-8")
        tmp.replace(path)
