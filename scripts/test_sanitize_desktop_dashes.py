#!/usr/bin/env python3
"""Unit tests for sanitize_desktop_component dash behavior."""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
MOD_PATH = HERE / "sync_resumes_to_mac_desktop.py"


def _load():
    spec = importlib.util.spec_from_file_location("jh_mac_desktop_sync_dash", MOD_PATH)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules["jh_mac_desktop_sync_dash"] = mod
    spec.loader.exec_module(mod)
    return mod


def test_sanitize_glued_and_spaced_em_en():
    mod = _load()
    assert mod.sanitize_desktop_component("foo\u2014bar") == "foo bar"
    assert mod.sanitize_desktop_component("foo \u2013 bar") == "foo bar"
    assert mod.sanitize_desktop_component("Acme \u2014 ML") == "Acme ML"


def test_sanitize_preserves_ascii_hyphen():
    mod = _load()
    assert mod.sanitize_desktop_component("co-op") == "co-op"
    assert mod.sanitize_desktop_component("abc-cde") == "abc-cde"
    assert mod.sanitize_desktop_component("Company - Title") == "Company - Title"


if __name__ == "__main__":
    test_sanitize_glued_and_spaced_em_en()
    test_sanitize_preserves_ascii_hyphen()
    print("OK test_sanitize_desktop_dashes")
