from zen_launcher.java import parse_major


def test_parse_major():
    assert parse_major('openjdk version "21.0.1" 2023-10-17') == 21
    assert parse_major('java version "1.8.0_392"') == 8
    assert parse_major('openjdk version "17" 2021-09-14') == 17
    assert parse_major("openjdk 25 2025-09-16") == 25
    assert parse_major("command not found") is None
