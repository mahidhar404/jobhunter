#!/usr/bin/env python3
"""Tests for block / challenge page detection (never CAPTCHA solve)."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

import block_page as bp  # noqa: E402
import jd_quality as jq  # noqa: E402
import backfill_missing_jds as bf  # noqa: E402


CF_CHALLENGE = (
    "<html><head><title>Just a moment...</title></head>"
    "<body>cf-browser-verification checking your browser</body></html>"
)
SUSPICIOUS = (
    "<html><title>Access Denied</title>"
    "<body>We've detected suspicious activity from your network. "
    "Unusual traffic has been blocked.</body></html>"
)
REAL_JD = (
    "<html><head><title>Senior Data Engineer</title></head><body>"
    '<script type="application/ld+json">{"@type":"JobPosting"}</script>'
    + ("<p>Build data pipelines with Spark and Python. " * 40)
    + "<h2>Requirements</h2><p>5+ years experience.</p>"
    + "</body></html>"
)
GREEK_BADGE_BOARD = (
    "<html><head><title>Current Openings</title>"
    "<style>.grecaptcha-badge { visibility: hidden; }</style></head>"
    "<body>"
    + ('<div class="job-listing" data-job="1">Software Engineer</div>' * 30)
    + ("boards.greenhouse.io " * 20)
    + ("x" * 8000)
    + "</body></html>"
)


class ClassifyPageTests(unittest.TestCase):
    def test_empty_is_empty_not_blocked(self):
        self.assertEqual(bp.classify_page_content(None), "empty")
        self.assertEqual(bp.classify_page_content(""), "empty")
        self.assertEqual(bp.classify_page_content("short"), "empty")

    def test_cloudflare_is_challenge(self):
        self.assertEqual(bp.classify_page_content(CF_CHALLENGE), "challenge")
        self.assertTrue(bp.looks_like_challenge_page(CF_CHALLENGE))

    def test_suspicious_activity_is_blocked(self):
        self.assertEqual(bp.classify_page_content(SUSPICIOUS), "blocked")
        self.assertTrue(bp.looks_like_block_or_challenge_text(SUSPICIOUS))

    def test_plain_text_unusual_traffic(self):
        text = (
            "Our systems have detected unusual traffic from your computer network. "
            "Please try again later."
        )
        self.assertEqual(bp.classify_page_content(text), "blocked")
        self.assertFalse(bp.is_usable_jd_text(text))

    def test_real_jd_is_ok(self):
        self.assertEqual(bp.classify_page_content(REAL_JD), "ok")
        security_jd = (
            "Requirements\n"
            + "Investigate access denied events and rate limit alerts. " * 50
            + "\nResponsibilities\nOwn detection content for the data platform.\n"
        )
        self.assertGreaterEqual(len(security_jd), 2500)
        self.assertEqual(bp.classify_page_content(security_jd), "ok")
        self.assertFalse(jq.looks_like_block_or_challenge_text(security_jd))
        self.assertTrue(bp.is_usable_jd_text("Requirements\n" + ("SQL experience. " * 20)))

    def test_long_rate_limit_prose_is_not_a_wall(self):
        """Greenhouse plain text can say rate limit without Requirements."""
        text = (
            "About the role\n"
            "Design partner APIs and document rate limit behavior for clients. "
            * 80
        )
        self.assertGreaterEqual(len(text), 4000)
        self.assertGreaterEqual(len(text.split()), 400)
        self.assertNotIn("requirements", text.lower())
        self.assertEqual(bp.classify_page_content(text), "ok")
        self.assertEqual(jq.classify_jd_text(text), "ok")
        self.assertFalse(bp.looks_like_block_or_challenge_text(text))

    def test_long_challenge_page_stays_challenge(self):
        padded = CF_CHALLENGE + (" checking your browser " * 500)
        self.assertGreaterEqual(len(padded), 4000)
        self.assertEqual(bp.classify_page_content(padded), "challenge")

    def test_grecaptcha_badge_not_challenge(self):
        # Cosmetic badge on a substantial board must not trip the wall detector.
        self.assertFalse(bp.looks_like_challenge_page(GREEK_BADGE_BOARD))
        self.assertEqual(bp.classify_page_content(GREEK_BADGE_BOARD), "ok")


class JdQualityBlockTests(unittest.TestCase):
    def test_block_page_text_is_truncated_not_complete(self):
        wall = (
            "We've detected suspicious activity. Access denied. "
            "Please complete the captcha to continue."
        )
        self.assertTrue(jq.looks_truncated_jd(wall))
        self.assertTrue(jq.looks_like_block_or_challenge_text(wall))

    def test_real_requirements_jd_not_block(self):
        text = (
            "About the role\nBuild ML systems.\n\nRequirements\n"
            + ("Python and Spark experience. " * 40)
        )
        self.assertFalse(jq.looks_like_block_or_challenge_text(text))
        self.assertFalse(jq.looks_truncated_jd(text))

    def test_adzuna_api_snippet_looks_truncated(self):
        # Official Adzuna search descriptions are ~500 chars ending in ellipsis.
        snippet = (
            "Machine Learning Engineer - Hybrid. We are seeking an engineer to "
            "build models and productionize pipelines across the platform. "
            "You will partner with product and infra teams. "
        )
        snippet = (snippet * 3)[:499] + "…"
        self.assertEqual(len(snippet), 500)
        self.assertTrue(jq.looks_truncated_jd(snippet))

    def test_ibegin_spa_template_garbage_is_rejected(self):
        garbage = (
            ": {{job.dateApplyBy}}x{{(4 newIndex) + 1}} "
            "{{4 (newIndex + 1) > savedJobsList.length ? savedJobsList.length "
            ": 4 * (newIndex + 1)}} {{savedJobsList.length}}"
        )
        self.assertTrue(jq.looks_like_unrendered_template(garbage))
        self.assertTrue(jq.looks_truncated_jd(garbage))
        # Long SPA shell must not pass the 1800-char "complete JD" shortcut.
        long_shell = (garbage + "\n") * 20
        self.assertGreater(len(long_shell), 1800)
        self.assertTrue(jq.looks_like_unrendered_template(long_shell))
        self.assertTrue(jq.looks_truncated_jd(long_shell))

    def test_normal_jd_paragraph_is_not_template_garbage(self):
        para = (
            "About the role\n"
            "Tata Consultancy Services is hiring a Gen AI Developer to design "
            "and ship production LLM applications for US clients.\n\n"
            "Requirements\n"
            + ("Experience with Python, RAG pipelines, and evaluation. " * 40)
        )
        self.assertFalse(jq.looks_like_unrendered_template(para))
        self.assertFalse(jq.looks_truncated_jd(para))


class BackfillBlockTests(unittest.TestCase):
    def test_is_upgrade_rejects_block_page(self):
        wall = "Suspicious activity detected. Access denied."
        self.assertFalse(bf.is_upgrade("", wall + (" padding" * 20)))

    def test_fetch_stops_on_challenge_html(self):
        job = {
            "id": "blk-1",
            "source": "greenhouse",
            "job_description": "",
            "apply_url": "https://boards.greenhouse.io/acme/jobs/1",
        }
        with mock.patch.object(bf, "fetch_via_source_api", return_value=""):
            with mock.patch.object(bf, "extract_posting", return_value=None):
                with mock.patch.object(bf, "fetch_html", return_value=CF_CHALLENGE):
                    with mock.patch.object(bf.time, "sleep"):
                        text, method = bf.fetch_description_for_job(
                            job, retry_on_block=True, retry_delay_s=0
                        )
        self.assertEqual(text, "")
        self.assertIn(method, ("skip:challenge", "skip:blocked", "skip:captcha"))

    def test_fetch_keeps_long_rate_limit_body(self):
        body = (
            "About the role\n"
            "Document rate limit defaults for the data platform. " * 90
        )
        job = {
            "id": "rate-1",
            "source": "greenhouse",
            "job_description": "",
            "apply_url": "https://boards.greenhouse.io/acme/jobs/77",
        }
        with mock.patch.object(bf, "fetch_via_source_api", return_value=body):
            with mock.patch.object(bf, "extract_posting") as extract:
                text, method = bf.fetch_description_for_job(job, retry_on_block=False)
        self.assertEqual(method, "api")
        self.assertGreaterEqual(len(text), 4000)
        self.assertEqual(jq.classify_jd_text(text), "ok")
        extract.assert_not_called()

    def test_stamp_jd_fetch_blocked(self):
        job = {"id": "x", "status": "discovered", "jd_incomplete": True}
        bf.stamp_jd_fetch_blocked(job, "blocked")
        self.assertEqual(job["jd_fetch_status"], "blocked")
        self.assertEqual(job["jd_fetch_reason"], "jd_fetch_blocked")
        self.assertIn("suspicious", job["jd_fetch_message"].lower())
        self.assertTrue(job["jd_incomplete"])

    def test_fetch_jd_record_marks_stamp_blocked(self):
        job = {
            "id": "blk-2",
            "source": "ashby",
            "job_description": "",
            "apply_url": "https://jobs.ashbyhq.com/acme/abc",
        }
        with mock.patch.object(
            bf,
            "fetch_description_for_job",
            return_value=("", "skip:blocked"),
        ):
            out = bf.fetch_jd_for_job_record(job, force=True)
        self.assertFalse(out["ok"])
        self.assertTrue(out.get("stamp_blocked"))
        self.assertEqual(out["reason"], "blocked")


if __name__ == "__main__":
    unittest.main()
