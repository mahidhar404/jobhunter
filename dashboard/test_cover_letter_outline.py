"""Tests for deterministic LLM-free cover-letter outlines."""

from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import cover_letter_outline as clo  # noqa: E402


def test_keyword_extraction_is_deterministic_and_ranked():
    kws = clo.extract_title_keywords("Senior Machine Learning Engineer - Python / AWS")
    assert kws[:4] == ["Machine Learning", "Python", "Cloud", "AWS"]
    assert "Senior" not in kws


def test_keyword_extraction_fallback_when_title_sparse():
    kws = clo.extract_title_keywords("II")
    assert kws == ["Data", "Engineering", "Impact"]


def test_outline_payload_has_dummy_templates_and_text():
    payload = clo.outline_payload("Data Engineer", company="Acme")
    assert payload["ok"] is True
    assert payload["llm_free"] is True
    assert payload["company"] == "Acme"
    text = payload["outline_text"]
    assert "COVER LETTER OUTLINE (LLM-FREE, TEMPLATE ONLY)" in text
    assert "[DUMMY_METRIC]" in text
    assert "Role title: Data Engineer" in text
    assert text.endswith("\n")


def test_export_filename_is_safe_slug():
    assert clo.export_filename("Sr. Data/ML Engineer #42") == "cover_letter_outline_sr_data_ml_engineer_42.txt"
