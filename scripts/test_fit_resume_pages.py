#!/usr/bin/env python3
"""Unit tests for fit_resume_pages dash normalization."""
from __future__ import annotations

import importlib.util
from pathlib import Path

HERE = Path(__file__).resolve().parent


def _load():
    path = HERE / "fit_resume_pages.py"
    spec = importlib.util.spec_from_file_location("jh_fit_resume_pages", path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_strip_latex_dashes_em_en_and_unicode():
    mod = _load()
    src = (
        "Led X---Y team; shipped A--B; "
        "unicode em \u2014 en \u2013 minus \u2212 done."
    )
    out, n = mod.strip_latex_dashes(src)
    assert "---" not in out
    assert "--" not in out
    assert "\u2014" not in out
    assert "\u2013" not in out
    assert "\u2212" not in out
    assert "-" not in out.split(";")[0]  # no hyphen inserted for --- / --
    # Glued ligatures leave a space (not concatenate to XY / AB).
    assert "Led X Y team; shipped A B;" in out
    assert "unicode em en minus done." in out
    assert n >= 5


def test_strip_latex_dashes_glued_and_spaced_unicode():
    mod = _load()
    glued, n1 = mod.strip_latex_dashes("abc\u2014cde abc\u2013cde abc\u2212cde")
    assert glued == "abc cde abc cde abc cde"
    assert n1 == 3
    spaced, n2 = mod.strip_latex_dashes("abc \u2014 cde abc \u2013 cde")
    assert spaced == "abc cde abc cde"
    assert n2 == 2


def test_strip_latex_dashes_preserves_ascii_hyphen():
    mod = _load()
    src = "co-op and abc-cde and Company - Title"
    out, n = mod.strip_latex_dashes(src)
    assert out == src
    assert n == 0


def test_strip_latex_dashes_idempotent():
    mod = _load()
    src = "plain-hyphen already fine -- wait en --- and em"
    once, n1 = mod.strip_latex_dashes(src)
    twice, n2 = mod.strip_latex_dashes(once)
    assert once == twice
    assert n2 == 0
    assert n1 >= 2
    # ASCII hyphen preserved; em/en ligatures deleted (glued → space).
    assert once == "plain-hyphen already fine wait en and em"


if __name__ == "__main__":
    test_strip_latex_dashes_em_en_and_unicode()
    test_strip_latex_dashes_glued_and_spaced_unicode()
    test_strip_latex_dashes_preserves_ascii_hyphen()
    test_strip_latex_dashes_idempotent()
    print("OK test_fit_resume_pages")
