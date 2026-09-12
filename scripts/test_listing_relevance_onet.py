#!/usr/bin/env python3
"""Tests for O*NET keyword merge and skill tag matching."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

import listing_relevance as lr  # noqa: E402


def test_onet_keywords_loaded():
    assert lr._ONET_KEYWORDS
    assert "vector database" in lr.RELEVANT_KEYWORDS
    assert "retrieval augmented generation" in lr.RELEVANT_KEYWORDS


def test_match_skill_tags_top_three():
    tags = lr.match_skill_tags(
        "Senior ML Engineer",
        "Work on large language models, NLP, and our feature store.",
    )
    assert len(tags) <= 3
    assert any("language model" in t or t == "nlp" for t in tags)


def test_match_skill_tags_prefers_longer_phrases():
    tags = lr.match_skill_tags(
        "Data Engineer",
        "Build data pipeline and data warehouse with dbt.",
    )
    assert "data pipeline" in tags or "data warehouse" in tags


def test_eval_titles_jsonl_labels():
    path = ROOT.parent / "data" / "onet" / "eval_titles.jsonl"
    assert path.exists()
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        rows.append(json.loads(line))
    assert len(rows) == 20
    for row in rows:
        pred = lr.is_relevant_listing(row["title"], row.get("description") or "")
        assert pred == row["relevant"], row["title"]
