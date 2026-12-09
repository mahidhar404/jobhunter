"""ICS export of business-day follow-up checkpoints. No send."""

from __future__ import annotations

import ast
import io
import sys
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import follow_up_ics as ics  # noqa: E402
import follow_up_plan as fp  # noqa: E402
import http_applicant  # noqa: E402


def test_three_all_day_events_and_stable_uids():
    plan = fp.plan_follow_ups("2026-10-16", now="2026-10-30")
    body = ics.render_ics(plan, company="Acme, Inc.", title="ML Engineer")
    assert body.startswith("BEGIN:VCALENDAR\r\n")
    assert body.endswith("END:VCALENDAR\r\n")
    assert body.count("BEGIN:VEVENT") == 3
    assert "UID:jh-followup-2026-10-16-3@job-hunter.local" in body
    assert "DTSTART;VALUE=DATE:20261021" in body
    assert "DTEND;VALUE=DATE:20261022" in body
    assert "Acme\\, Inc." in body
    assert "ATTENDEE" not in body
    assert "mailto" not in body.lower()
    assert ics.render_ics(plan, company="Acme, Inc.", title="ML Engineer") == body
    assert ics.ics_filename(plan["applied_on"]) == "follow-ups-2026-10-16.ics"


def test_long_summary_is_folded_and_newlines_stripped():
    plan = fp.plan_follow_ups("2026-10-16", now="2026-10-30", checkpoints=(3,))
    company = "A" * 80
    body = ics.render_ics(plan, company=company, title="Line\nTwo")
    assert "\r\n " in body
    assert "Line Two" in body
    assert "\nTwo" not in body.split("SUMMARY:", 1)[1].split("DESCRIPTION:", 1)[0]


def test_ics_for_applied_matches_plan_dates():
    body = ics.ics_for_applied("2026-10-16", now="2026-10-30")
    assert "DTSTART;VALUE=DATE:20261021" in body
    assert "DTSTART;VALUE=DATE:20261027" in body
    assert "No email." in body


def test_rejects_empty_plan_and_blocks_mail_imports():
    try:
        ics.render_ics({"checkpoints": []})
    except ValueError:
        pass
    else:
        raise AssertionError("expected ValueError")
    src = (HERE / "follow_up_ics.py").read_text(encoding="utf-8").lower()
    tree = ast.parse(src)
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(a.name.split(".")[0] for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module.split(".")[0])
    assert imported <= {"__future__", "re", "datetime", "typing", "follow_up_plan"}
    for banned in ("smtplib", "profile.json", "jobs.db", "requests"):
        assert banned not in src


class _H:
    def __init__(self, authed=True):
        self.authed = authed
        self.json_calls = []
        self.status = None
        self.headers = []
        self.wfile = io.BytesIO()

    def _reject_if_unauthenticated(self):
        if not self.authed:
            self._send_json({"error": "login required"}, 401)
            return True
        return False

    def _send_json(self, body, status=200):
        self.json_calls.append((status, body))

    def send_response(self, status):
        self.status = status

    def send_header(self, name, value):
        self.headers.append((name, value))

    def end_headers(self):
        return None

    def _flush_session_cookie_header(self):
        return None


def test_http_ics_download_and_missing_date():
    h = _H()
    assert http_applicant.try_handle_get(
        h,
        ["api", "applicant", "follow-up-plan.ics"],
        mock.Mock(query="applied_on=2026-10-16&now=2026-10-30&company=Acme"),
        static_dir=HERE / "static",
    )
    assert h.status == 200
    raw = h.wfile.getvalue().decode("utf-8")
    assert "BEGIN:VCALENDAR" in raw
    types = dict(h.headers)
    assert types["Content-Type"].startswith("text/calendar")
    assert 'filename="follow-ups-2026-10-16.ics"' in types["Content-Disposition"]

    h2 = _H()
    http_applicant.try_handle_get(
        h2, ["api", "applicant", "follow-up-plan.ics"], mock.Mock(query=""), static_dir=HERE / "static"
    )
    assert h2.json_calls[0][0] == 400
    assert h2.status is None

    locked = _H(authed=False)
    http_applicant.try_handle_get(
        locked,
        ["api", "applicant", "follow-up-plan.ics"],
        mock.Mock(query="applied_on=2026-10-16"),
        static_dir=HERE / "static",
    )
    assert locked.json_calls[0][0] == 401
