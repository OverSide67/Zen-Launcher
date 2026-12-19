"""Offline-mode player identity."""
from __future__ import annotations

import hashlib
import re
import uuid

_USERNAME_RE = re.compile(r"^[A-Za-z0-9_]{3,16}$")


def validate_username(name: str) -> bool:
    """Minecraft nicknames: 3-16 characters, letters, digits and underscore."""
    return bool(_USERNAME_RE.match(name or ""))


def offline_uuid(name: str) -> str:
    """The UUID a vanilla server in offline mode assigns to ``name``.

    It is Java's ``UUID.nameUUIDFromBytes("OfflinePlayer:" + name)``, i.e. a
    version-3 UUID built from the MD5 of that string. The name is case-sensitive.
    """
    digest = bytearray(hashlib.md5(f"OfflinePlayer:{name}".encode("utf-8")).digest())
    digest[6] = (digest[6] & 0x0F) | 0x30
    digest[8] = (digest[8] & 0x3F) | 0x80
    return str(uuid.UUID(bytes=bytes(digest)))
