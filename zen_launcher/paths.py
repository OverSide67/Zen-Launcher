"""Where the launcher keeps its files."""
from __future__ import annotations

import os
import sys
from pathlib import Path

from . import LAUNCHER_NAME


def data_dir() -> Path:
    if sys.platform.startswith("win"):
        base = Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming")
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    return base / LAUNCHER_NAME


def default_game_dir() -> Path:
    return data_dir() / "minecraft"


def runtime_dir() -> Path:
    return data_dir() / "runtime"


def config_file() -> Path:
    return data_dir() / "config.json"
