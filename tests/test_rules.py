from zen_launcher import rules, sysinfo


def test_no_rules_allowed():
    assert rules.is_allowed(None)
    assert rules.is_allowed([])


def test_os_rules(monkeypatch):
    monkeypatch.setattr(sysinfo, "os_name", lambda: "linux")
    only_osx = [{"action": "allow", "os": {"name": "osx"}}]
    not_osx = [{"action": "allow"}, {"action": "disallow", "os": {"name": "osx"}}]
    assert not rules.is_allowed(only_osx)
    assert rules.is_allowed(not_osx)
    monkeypatch.setattr(sysinfo, "os_name", lambda: "osx")
    assert rules.is_allowed(only_osx)
    assert not rules.is_allowed(not_osx)


def test_arch_rule(monkeypatch):
    monkeypatch.setattr(sysinfo, "os_name", lambda: "windows")
    monkeypatch.setattr(sysinfo, "os_arch", lambda: "x86_64")
    x86_only = [{"action": "allow", "os": {"name": "windows", "arch": "x86"}}]
    assert not rules.is_allowed(x86_only)


def test_features():
    r = [{"action": "allow", "features": {"has_custom_resolution": True}}]
    assert not rules.is_allowed(r, {})
    assert rules.is_allowed(r, {"has_custom_resolution": True})
    demo = [{"action": "allow", "features": {"is_demo_user": True}}]
    assert not rules.is_allowed(demo, {"has_custom_resolution": True})
