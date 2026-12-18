"""Host platform helpers, using the names that Mojang's version JSON uses."""
from __future__ import annotations

import platform
import sys


def os_name() -> str:
    if sys.platform.startswith("win"):
        return "windows"
    if sys.platform == "darwin":
        return "osx"
    return "linux"


def os_arch() -> str:
    machine = platform.machine().lower()
    if machine in ("amd64", "x86_64", "x64"):
        return "x86_64"
    if machine in ("arm64", "aarch64"):
        return "arm64"
    if machine in ("i386", "i686", "x86"):
        return "x86"
    return machine


def os_version() -> str:
    return platform.version() if os_name() == "windows" else platform.release()


def classpath_separator() -> str:
    return ";" if os_name() == "windows" else ":"


def bitness() -> str:
    return "32" if os_arch() == "x86" else "64"
