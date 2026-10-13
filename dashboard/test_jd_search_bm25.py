"""BM25 ranking tests for jd_search / jd_index."""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import jd_index  # noqa: E402
import jd_search  # noqa: E402


def test_bm25_ranks_relevant_job_first():
    jobs = [
        {
            "id": "a",
            "title": "Machine Learning Engineer",
            "company": "Acme",
            "job_description": "Build PyTorch training pipelines.",
        },
        {
            "id": "b",
            "title": "Office Manager",
            "company": "Acme",
            "job_description": "Schedule meetings and order snacks.",
        },
        {
            "id": "c",
            "title": "Software Engineer",
            "company": "Beta",
            "job_description": "General backend APIs.",
        },
    ]
    try:
        import bm25s  # noqa: F401
    except ImportError:
        return

    jd_index.rebuild_index(jobs)
    ranked = jd_index.search("pytorch machine learning", top_k=3)
    assert ranked, "expected bm25 hits"
    assert ranked[0] == "a"


def test_jd_search_merges_bm25_with_grep():
    jobs = [
        {
            "id": "a",
            "title": "Machine Learning Engineer",
            "company": "Acme",
            "job_description": "Build PyTorch machine learning training pipelines.",
        },
        {
            "id": "b",
            "title": "Chef",
            "company": "Kitchen",
            "job_description": "pytorch cake frosting techniques.",
        },
    ]

    def load_raw(job):
        return (job.get("job_description") or "", "preview")

    try:
        import bm25s  # noqa: F401
    except ImportError:
        hits = jd_search.search_jobs_jd_tokens(
            ["pytorch"], jobs=jobs, load_raw_description=load_raw
        )
        assert set(hits["pytorch"]) == {"a", "b"}
        return

    hits = jd_search.search_jobs_jd_tokens(
        ["pytorch", "machine", "learning"],
        jobs=jobs,
        load_raw_description=load_raw,
        timeout_s=5.0,
        limit=10,
    )
    assert hits["pytorch"][0] == "a"
    assert set(hits["pytorch"]) == {"a", "b"}


def test_rebuild_index_skips_unchanged_corpus():
    jobs = [
        {
            "id": "a",
            "title": "ML Engineer",
            "company": "Acme",
            "job_description": "Build PyTorch training pipelines.",
        }
    ]
    try:
        import bm25s  # noqa: F401
    except ImportError:
        return
    v1 = jd_index.rebuild_index(jobs)
    v2 = jd_index.rebuild_index(list(jobs))
    assert v1 == v2
    changed = [dict(jobs[0], job_description="Schedule meetings only.")]
    v3 = jd_index.rebuild_index(changed)
    assert v3 != v1


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print(f"ok {name}")
    print("OK test_jd_search_bm25")
