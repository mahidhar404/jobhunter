#!/usr/bin/env python3
"""Fixture tests for scrape_jobright (no browser, no profile)."""
from __future__ import annotations

import json
import sys
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import scrape_jobright as sj  # noqa: E402

TODAY = date(2026, 12, 8)
DATASITE = (
    "44 minutes ago 5 school alumni Early applicant "
    "Senior AI Engineer, Production & Integrations (NY Hybrid) "
    "Datasite / FinTech · Software · Late Stage New York, NY Full-time "
    "$119K/yr - $207K/yr Hybrid · 3 days in office Senior Level 6+ years exp "
    "Why This Job Is A Match Datasite is hiring a Senior AI Engineer"
)
AMAZON = (
    "https://www.amazon.jobs/en/jobs/10620020/applied-scientist"
    "?jr_id=6b11947ba7230599b17d91a1"
)


class JobrightParseTests(unittest.TestCase):
    def test_external_original_is_direct_apply(self):
        cleaned = sj.external_apply_url(AMAZON)
        self.assertEqual(
            cleaned,
            "https://www.amazon.jobs/en/jobs/10620020/applied-scientist",
        )
        stamped = sj.stamp_apply(AMAZON, autofill=True)
        self.assertEqual(stamped["apply_kind"], "direct")
        self.assertFalse(stamped["easy_apply"])
        self.assertNotIn("jobright.ai", stamped["job_url_direct"])

    def test_jobright_href_is_not_an_original_apply_url(self):
        self.assertIsNone(
            sj.external_apply_url("https://jobright.ai/jobs/info/abc?jr_id=abc")
        )

    def test_autofill_without_original_is_kept(self):
        stamped = sj.stamp_apply(None, autofill=True)
        self.assertEqual(stamped["apply_kind"], "easy_apply")
        self.assertTrue(stamped["easy_apply"])
        self.assertEqual(stamped["apply_resolve_reason"], "jobright_original_missing")

    def test_missing_original_without_autofill_stays_blank(self):
        stamped = sj.stamp_apply("", autofill=False)
        self.assertNotIn("apply_kind", stamped)
        self.assertTrue(stamped["unresolved_apply_url"])

    def test_card_blob_fields(self):
        parsed = sj.parse_card_blob(
            DATASITE,
            "Senior AI Engineer, Production & Integrations (NY Hybrid)",
            today=TODAY,
        )
        self.assertEqual(parsed["company"], "Datasite")
        self.assertEqual(parsed["location"], "New York, NY")
        self.assertEqual(parsed["salary"], "$119K/yr - $207K/yr")
        self.assertEqual(parsed["work_mode"], "Hybrid")
        self.assertEqual(parsed["seniority"], "Senior Level")
        self.assertEqual(parsed["job_type"], "fulltime")
        self.assertEqual(parsed["date_posted"], "2026-12-08")
        self.assertIn("Datasite is hiring", parsed["description"])

    def test_listing_uses_original_link_as_apply_url(self):
        row = sj.listing_from_card(
            {
                "href": "/jobs/info/6b11947ba7230599b17d91a1",
                "title": "Applied Scientist",
                "text": (
                    "Reposted 1 hour ago Early applicant Applied Scientist "
                    "Amazon / Advertising · Public Company Dallas, TX Full-time "
                    "$143K/yr - $193K/yr Onsite Mid Level 3+ years exp "
                    "Why This Job Is A Match Amazon Web Services is hiring"
                ),
                "autofill": True,
            },
            original_url=AMAZON,
            autofill=True,
        )
        self.assertEqual(row["site"], "jobright")
        self.assertEqual(
            row["job_url"],
            "https://jobright.ai/jobs/info/6b11947ba7230599b17d91a1",
        )
        self.assertEqual(
            row["job_url_direct"],
            "https://www.amazon.jobs/en/jobs/10620020/applied-scientist",
        )
        self.assertEqual(row["company"], "Amazon")
        self.assertEqual(row["location"], "Dallas, TX")
        self.assertEqual(row["apply_kind"], "direct")

    def test_session_block_does_not_fire_when_cards_exist(self):
        self.assertIsNone(
            sj.session_block_reason(
                url="https://jobright.ai/jobs/recommend",
                title="Job Recommendations | Jobright AI",
                body_sample="Security check should be ignored once cards exist",
                card_count=3,
            )
        )
        self.assertEqual(
            sj.session_block_reason(
                url="https://jobright.ai/recommend",
                title="",
                body_sample="Page Not Found",
                card_count=0,
            ),
            "not_found",
        )

    def test_profile_lock_error_detects_singleton(self):
        self.assertTrue(
            sj.profile_lock_error(RuntimeError(
                "Failed to create a ProcessSingleton for your profile directory"
            ))
        )
        self.assertFalse(sj.profile_lock_error(RuntimeError("net timeout")))

    def test_main_skips_dead_session_without_crashing(self):
        import tempfile

        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "jobright.json"
            argv = ["scrape_jobright.py", "--out", str(out), "--poll-mode"]
            with (
                mock.patch.object(sj, "scrape", return_value=([], 0, 1)),
                mock.patch.object(sys, "argv", argv),
            ):
                sj.main()
            self.assertEqual(json.loads(out.read_text(encoding="utf-8")), [])


if __name__ == "__main__":
    ok = unittest.main(exit=False).result.wasSuccessful()
    sys.exit(0 if ok else 1)
