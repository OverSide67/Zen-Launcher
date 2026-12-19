"""Evaluation of the ``rules`` arrays found in Mojang version JSON files."""
from __future__ import annotations

import re
from typing import Any, Mapping

from . import sysinfo


def _rule_matches(rule: Mapping[str, Any], features: Mapping[str, bool]) -> bool:
    os_cond = rule.get("os")
    if os_cond:
        if "name" in os_cond and os_cond["name"] != sysinfo.os_name():
            return False
        if "arch" in os_cond and os_cond["arch"] != sysinfo.os_arch():
            return False
        if "version" in os_cond and not re.search(os_cond["version"], sysinfo.os_version()):
            return False
    feats = rule.get("features")
    if feats:
        for key, wanted in feats.items():
            if bool(features.get(key, False)) != bool(wanted):
                return False
    return True


def is_allowed(rules: list[Mapping[str, Any]] | None, features: Mapping[str, bool] | None = None) -> bool:
    """No rules means allowed. Otherwise the last matching rule decides (default: deny)."""
    if not rules:
        return True
    features = features or {}
    allowed = False
    for rule in rules:
        if _rule_matches(rule, features):
            allowed = rule.get("action") == "allow"
    return allowed
