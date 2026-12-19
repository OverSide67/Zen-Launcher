"""Офлайн-профиль: UUID считается так же, как в ванильном сервере (Java nameUUIDFromBytes)."""
from __future__ import annotations

import hashlib
import re
import uuid

NICK_RE = re.compile(r"^[A-Za-z0-9_]{3,16}$")


def valid_nickname(name: str) -> bool:
    return bool(NICK_RE.match(name))


def offline_uuid(name: str) -> str:
    digest = hashlib.md5(f"OfflinePlayer:{name}".encode("utf-8")).digest()
    return str(uuid.UUID(bytes=digest, version=3))
