"""Правила Mojang (rules) для библиотек и аргументов."""
from __future__ import annotations

import platform
import re
import sys


def os_name() -> str:
    return {"win32": "windows", "darwin": "osx"}.get(sys.platform, "linux")


def arch() -> str:
    if platform.machine().lower() in ("arm64", "aarch64"):
        return "arm64"
    return "x86" if sys.maxsize <= 2**32 else "x86_64"


def is_64bit() -> bool:
    return sys.maxsize > 2**32


def _os_matches(cond: dict) -> bool:
    if "name" in cond and cond["name"] != os_name():
        return False
    if "arch" in cond and cond["arch"] != arch():
        return False
    if "version" in cond and not re.search(cond["version"], platform.version()):
        return False
    return True


def allowed(rules, features: dict | None = None) -> bool:
    if not rules:
        return True
    features = features or {}
    ok = False
    for rule in rules:
        match = True
        if "os" in rule:
            match = match and _os_matches(rule["os"])
        if "features" in rule:
            match = match and all(features.get(k, False) == v for k, v in rule["features"].items())
        if match:
            ok = rule.get("action") == "allow"
    return ok
