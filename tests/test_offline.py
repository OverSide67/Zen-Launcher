import hashlib
import uuid

from zen_launcher.offline import offline_uuid, validate_username


def test_uuid_is_version3_and_deterministic():
    a = offline_uuid("Steve")
    assert a == offline_uuid("Steve")
    u = uuid.UUID(a)
    assert u.version == 3 and u.variant == uuid.RFC_4122


def test_uuid_matches_java_name_uuid_from_bytes():
    raw = bytearray(hashlib.md5(b"OfflinePlayer:Alex").digest())
    raw[6] = raw[6] & 0x0F | 0x30
    raw[8] = raw[8] & 0x3F | 0x80
    assert offline_uuid("Alex") == str(uuid.UUID(bytes=bytes(raw)))


def test_uuid_is_case_sensitive():
    assert offline_uuid("steve") != offline_uuid("Steve")


def test_username_validation():
    assert validate_username("Steve_01")
    assert not validate_username("ab")
    assert not validate_username("a" * 17)
    assert not validate_username("bad name")
    assert not validate_username("имя123")
    assert not validate_username("")
