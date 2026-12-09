"""Title keyword density — LLM-free title unigrams."""

from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import title_keyword_density as tkd  # noqa: E402


def _job(title: str, **kw) -> dict:
    j = {"id": "j1", "company": "Co", "title": title, "status": "discovered"}
    j.update(kw)
    return j


def test_density_counts_document_frequency():
    jobs = [
        _job("Senior Machine Learning Engineer"),
        _job("Machine Learning Scientist"),
        _job("Data Engineer"),
    ]
    out = tkd.build_title_keyword_density(jobs, prepared=True, min_count=1)
    by_tok = {r["token"]: r["doc_count"] for r in out["keywords"]}
    assert by_tok.get("machine") == 2
    assert by_tok.get("learning") == 2
    assert out["titles_in_scope"] == 3
    assert out["llm_free"] is True


def test_export_csv_shape():
    out = tkd.build_title_keyword_density(
        [_job("Python Developer"), _job("Python Analyst")], prepared=True, min_count=1
    )
    csv = tkd.title_keyword_density_export_csv(out, scope="active")
    assert "unigram" in csv
    assert "python" in csv.lower()


def test_cached_payload_respects_scope(monkeypatch):
    import market_stats as ms

    tkd.reset_cache()
    jobs = [
        _job("Alpha", status="discovered"),
        _job("Beta", status="deleted"),
    ]
    monkeypatch.setattr(
        ms,
        "load_market_data",
        lambda read_jobs=None: ms.load_from_job_dicts(jobs),
    )
    p = tkd.cached_payload(scope="active", clock=lambda: 1000.0)
    assert p["titles_in_scope"] == 1
    tkd.reset_cache()
