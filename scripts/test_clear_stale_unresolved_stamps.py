"""clear_stale_unresolved_stamps only clears concrete employer/ATS stamps."""
from __future__ import annotations

import json
import sqlite3
import sys
from pathlib import Path

import clear_stale_unresolved_stamps as mod

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))


def _make_db(tmp_path: Path, jobs: list[dict]) -> Path:
    db = tmp_path / "jobs.db"
    conn = sqlite3.connect(db)
    conn.execute(
        """
        CREATE TABLE jobs (
          id TEXT PRIMARY KEY,
          company TEXT,
          title TEXT,
          status TEXT,
          location TEXT,
          source TEXT,
          date_posted TEXT,
          date_posted_fallback TEXT,
          date_posted_source TEXT,
          created_at TEXT,
          updated_at TEXT,
          apply_url TEXT,
          job_url TEXT,
          company_key TEXT,
          salary_min REAL,
          salary_max REAL,
          salary_min_fallback REAL,
          salary_max_fallback REAL,
          source_names_json TEXT,
          payload_json TEXT,
          region_list TEXT
        )
        """
    )
    for job in jobs:
        conn.execute(
            "INSERT INTO jobs (id, company, title, status, apply_url, job_url, payload_json) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                job["id"],
                job.get("company"),
                job.get("title"),
                job.get("status", "discovered"),
                job.get("apply_url"),
                job.get("job_url"),
                json.dumps(job),
            ),
        )
    conn.commit()
    conn.close()
    return db


def test_dry_run_counts_concrete_only(tmp_path, monkeypatch, capsys):
    db = _make_db(
        tmp_path,
        [
            {
                "id": "employer",
                "company": "Acme",
                "title": "ML",
                "status": "discovered",
                "apply_url": "https://jobs.scotiabank.com/job/1",
                "unresolved_apply_url": True,
            },
            {
                "id": "li",
                "company": "Acme",
                "title": "ML2",
                "status": "discovered",
                "apply_url": "https://www.linkedin.com/jobs/view/1",
                "unresolved_apply_url": True,
            },
        ],
    )
    monkeypatch.setattr(mod, "DB", db)
    assert mod.main([]) == 0
    out = capsys.readouterr().out
    assert "clearable=1" in out
    assert "keep_aggregator=1" in out
