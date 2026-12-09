"""Portal case-detail tags, JD highlight, and the 3-state status control.

Dummy fixtures only. Does not open jobs.db and does not submit.
"""

from __future__ import annotations

import json
import sqlite3
import subprocess
from pathlib import Path

from portal_catalog import project_public_job, read_public_jobs_ro

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "dashboard" / "static"
JS = STATIC / "jd_format.js"

MARKERS = (
    "jd-copy-btn",
    "status-seg",
    "portal-open-apply",
    "highlightJdPlain",
    'class="search-hit"',
    "clearance",
    "us-person",
    "staffing-agency",
    "visa-sponsorship",
    "incomplete-jd",
    "unresolved-url",
    "closed-posting",
    "source-chips",
    'pushTag(tags, "region"',
)

_NODE = r"""
const fs = require("fs");
let buf = "";
process.stdin.on("data", (d) => { buf += d; });
process.stdin.on("end", () => {
  const payload = JSON.parse(buf);
  const { formatJdHtml, highlightJdPlain } = require(payload.js);
  const sample = "We need 5 years of Python. Remote role. Pay is $180k.";
  const html = highlightJdPlain(sample, { needles: ["python"], keywords: true });
  const xss = highlightJdPlain('<script>alert(1)</script> python', {
    needles: ["python"],
    keywords: true,
  });
  const plain = formatJdHtml('<script>alert(1)</script>');
  process.stdout.write(JSON.stringify({
    html,
    xss,
    plain,
    stable: highlightJdPlain(sample, { needles: ["python"], keywords: true }) === html,
  }));
});
"""


def test_detail_markers_and_no_admin_controls():
    src = (STATIC / "portal.js").read_text(encoding="utf-8")
    missing = [m for m in MARKERS if m not in src]
    assert not missing, missing
    assert len(MARKERS) == 14
    for gone in ("Copy link", "Copy JD", "status-pill", "portal-copy-link", "portal-copy-jd"):
        assert gone not in src
    css = (STATIC / "portal.css").read_text(encoding="utf-8")
    assert "#portal-app .job-row .meta-line" in css
    assert "#dossier .id-band .detail-tags" in css
    assert "gap: 6px 10px" in css
    assert "#dossier .id-band .source-chips" in css
    assert "margin-top: 16px" in css
    shell = (STATIC / "omnidex-shell.css").read_text(encoding="utf-8")
    assert ".job-row .meta-line {\n    display: flex;\n    flex-wrap: wrap;\n    gap: 4px;" in shell
    for banned in ("keyword-gap", "cartJob", "enrichJob", "deleteJob", "openJdEditor"):
        assert banned not in src
    html = (STATIC / "portal.html").read_text(encoding="utf-8")
    assert "profile-popover" in html
    assert "portal-nostuck-1" in html
    assert "theme.css" in html
    assert "jd_format.js" in src  # deferred boot via portal.js, not a static <script> in html


def test_other_roles_is_a_scroll_table():
    src = (STATIC / "portal.js").read_text(encoding="utf-8")
    for marker in (
        "portal-roles-toggle",
        "portal-roles-table",
        "portal-roles-scroll",
        "portal-roles-chevron",
        "<th>Title</th><th>Posted</th><th>Location</th><th>Pay</th><th>YOE</th><th>Mode</th><th>Region</th><th>Source</th>",
        "ROLES_PAGE_SIZE = 10",
        'data-act="roles-page"',
        "Page ",
        "portal-roles-pager",
        "Move to Open",
        "portal-roles-empty",
        "status-seg",
        "portal-open-apply",
    ):
        assert marker in src, marker
    assert "portal-same-co-list" not in src
    assert "same-co-link" not in src
    css = (STATIC / "portal.css").read_text(encoding="utf-8")
    assert "#dossier .portal-roles-box" in css
    assert "border-radius: 12px" in css
    assert "max-height: calc(28px + 14 * 32px)" in css
    assert "gap: 6px 10px" in css
    assert "margin-top: 16px" in css
    html = (STATIC / "portal.html").read_text(encoding="utf-8")
    assert "portal-roles-3" in html
    assert "#dossier .portal-roles-table td.portal-roles-title" in css
    assert "color: var(--blue, #3b9eff)" in css
    assert "white-space: nowrap;\n  width: 1%;" in css
    assert "portal-status-1" in html
    assert "detail-meta-1" in html
    assert "status-now" not in src
    assert "#dossier .id-band .id-meta" in css
    assert "text-overflow: ellipsis" in css
    assert "status-now" not in css


def test_highlight_is_escape_safe_and_marks_search_and_keywords():
    proc = subprocess.run(
        ["node", "-e", _NODE],
        input=json.dumps({"js": str(JS)}),
        text=True,
        capture_output=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    out = json.loads(proc.stdout)
    html = out["html"]
    assert out["stable"] is True
    assert '<mark class="search-hit">Python</mark>' in html
    assert '<mark class="jd-prune-hit">Remote</mark>' in html
    assert '<mark class="jd-prune-hit">5 years</mark>' in html
    assert "$180k" in html and "jd-prune-hit" in html
    assert "<script" not in out["xss"]
    assert "&lt;script&gt;" in out["xss"]
    assert '<mark class="search-hit">python</mark>' in out["xss"]
    assert "<script" not in out["plain"]
    assert "&lt;script&gt;" in out["plain"]


def test_public_catalog_keeps_case_tags_and_drops_private_fields(tmp_path):
    raw = {
        "id": "job-tags",
        "company": "Fixture AI",
        "title": "ML Engineer",
        "status": "discovered",
        "location": "Remote, US",
        "region": "us",
        "work_mode": "remote",
        "source": "greenhouse",
        "apply_url": "https://boards.example.test/fixture/1",
        "job_url": "https://www.linkedin.com/jobs/view/1",
        "salary_min": 150000,
        "salary_max": 180000,
        "min_yoe": 3,
        "visa_sponsorship": "no",
        "skill_tags": ["python", "sql"],
        "clearance": True,
        "us_person": False,
        "staffing_agency": True,
        "c2c": False,
        "easy_apply": False,
        "unresolved_apply_url": True,
        "closed_posting": False,
        "jd_incomplete": True,
        "multi_opening": True,
        "resume_path": "resumes/secret.pdf",
        "session_key": "agent:secret",
        "qa_log": [{"q": "x", "a": "y"}],
        "applied_email": "private@example.com",
    }
    projected = project_public_job(raw)
    assert projected["multi_opening"] is True
    assert projected["clearance"] is True
    assert projected["jd_incomplete"] is True
    assert projected["skill_tags"] == ["python", "sql"]
    assert projected["visa_sponsorship"] == "no"
    for private in ("resume_path", "session_key", "qa_log", "applied_email", "status"):
        assert private not in projected

    db = tmp_path / "jobs.db"
    conn = sqlite3.connect(db)
    conn.execute(
        """
        CREATE TABLE jobs (
          id TEXT PRIMARY KEY, company TEXT, title TEXT, status TEXT,
          location TEXT, source TEXT, date_posted TEXT, date_posted_fallback TEXT,
          created_at TEXT, updated_at TEXT, apply_url TEXT, job_url TEXT,
          salary_min REAL, salary_max REAL, salary_min_fallback REAL,
          salary_max_fallback REAL, source_names_json TEXT, payload_json TEXT
        )
        """
    )
    conn.execute(
        "INSERT INTO jobs (id, company, title, status, location, source, created_at,"
        " apply_url, job_url, salary_min, salary_max, source_names_json, payload_json)"
        " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (
            "job-tags",
            "Fixture AI",
            "ML Engineer",
            "discovered",
            "Remote, US",
            "greenhouse",
            "2026-11-30T10:00:00+00:00",
            "https://boards.example.test/fixture/1",
            "https://www.linkedin.com/jobs/view/1",
            150000,
            180000,
            '["greenhouse"]',
            json.dumps(raw),
        ),
    )
    conn.commit()
    conn.close()
    rows = read_public_jobs_ro(db)
    assert len(rows) == 1
    assert rows[0]["multi_opening"] is True
    assert rows[0]["clearance"] is True
    assert "resume_path" not in rows[0]
