"""Настройки лаунчера и пути к данным."""
from __future__ import annotations

import json
import os
import sys
from dataclasses import asdict, dataclass, fields
from pathlib import Path


def data_root() -> Path:
    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA") or Path.home())
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    return base / "ZenLauncher"


def total_ram_mb() -> int:
    try:
        if sys.platform == "win32":
            import ctypes

            class MemStatus(ctypes.Structure):
                _fields_ = [
                    ("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("sullAvailExtendedVirtual", ctypes.c_ulonglong),
                ]

            m = MemStatus()
            m.dwLength = ctypes.sizeof(m)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
            return int(m.ullTotalPhys // 2**20)
        return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") // 2**20
    except Exception:
        return 8192


class Paths:
    """Раскладка папок как в .minecraft: versions, libraries, assets, runtime."""

    def __init__(self, game: Path):
        self.game = Path(game)
        self.versions = self.game / "versions"
        self.libraries = self.game / "libraries"
        self.assets = self.game / "assets"
        self.runtime = self.game / "runtime"


@dataclass
class Settings:
    nickname: str = ""
    version: str = ""
    channel: str = "Релизы"
    ram_mb: int = 2048
    java_path: str = ""
    jvm_args: str = ""
    game_dir: str = ""
    keep_open: bool = True
    accent: str = "#9b6cff"

    @property
    def game_path(self) -> Path:
        return Path(self.game_dir) if self.game_dir else data_root() / "game"

    @classmethod
    def load(cls) -> "Settings":
        try:
            raw = json.loads((data_root() / "settings.json").read_text("utf-8"))
        except (OSError, ValueError):
            raw = {}
        names = {f.name for f in fields(cls)}
        s = cls(**{k: v for k, v in raw.items() if k in names})
        s.ram_mb = max(512, int(s.ram_mb or 2048))
        return s

    def save(self) -> None:
        root = data_root()
        root.mkdir(parents=True, exist_ok=True)
        tmp = root / "settings.json.tmp"
        tmp.write_text(json.dumps(asdict(self), ensure_ascii=False, indent=2), "utf-8")
        os.replace(tmp, root / "settings.json")
