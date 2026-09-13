#!/usr/bin/env python3
"""JD quality fixtures — reject walls/shells, accept a real posting.

Dummy text only. No applicant PII, no live HTTP.
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

import jd_quality as jq  # noqa: E402


REAL_JD = (
    "About the role\n"
    "We are hiring a Senior Machine Learning Engineer to design and ship "
    "production LLM applications for US clients. You will own retrieval, "
    "evaluation, and serving quality.\n\n"
    "Responsibilities\n"
    "- Partner with product to scope model work.\n"
    "- Build RAG pipelines and offline eval.\n\n"
    "Requirements\n"
    + ("Experience with Python, Spark, and production ML systems. " * 40)
)

TCS_SPA = (
    ": {{job.dateApplyBy}}x{{(4 newIndex) + 1}} "
    "{{4 (newIndex + 1) > savedJobsList.length ? savedJobsList.length "
    ": 4 * (newIndex + 1)}} {{savedJobsList.length}}"
)

VUE_SPA = (
    '<div v-if="job">{{ job.title }}</div>\n'
    '<ul v-for="item in savedJobsList">{{ item.name }}</ul>\n'
    + ("{{job.description}} " * 30)
)

LOGIN_WALL = (
    "Sign in to view this job\n"
    "Please log in to continue and see the full posting.\n"
    "Create an account to apply. Authentication required.\n"
    + ("Sign in with Google or email to continue. " * 20)
)

COOKIE_WALL = (
    "We use cookies\n"
    "Accept all cookies to continue to this site.\n"
    "This site uses cookies to improve your experience. "
    "Manage cookie preferences or agree to our cookies before viewing content.\n"
    + ("Cookie consent is required. " * 25)
)

HEADING_ONLY = (
    "Senior Data Engineer\n\n"
    "About the role\n\n"
    "Responsibilities\n\n"
    "Requirements\n\n"
    "Qualifications\n\n"
    "Benefits\n\n"
    "How to apply\n"
)

# Long enough to trip the old 1800-char "complete" shortcut if headings-only
# is not detected.
PADDED_HEADING_SHELL = (HEADING_ONLY + "\n") * 40


class ClassifyJdTextTests(unittest.TestCase):
    def test_real_jd_is_ok(self):
        self.assertEqual(jq.classify_jd_text(REAL_JD), "ok")
        self.assertFalse(jq.looks_truncated_jd(REAL_JD))
        self.assertFalse(jq.looks_like_unrendered_template(REAL_JD))
        self.assertFalse(jq.looks_like_login_wall(REAL_JD))
        self.assertFalse(jq.looks_like_cookie_wall(REAL_JD))
        self.assertFalse(jq.looks_like_heading_only_shell(REAL_JD))

    def test_empty_is_incomplete(self):
        self.assertEqual(jq.classify_jd_text(""), "incomplete")
        self.assertEqual(jq.classify_jd_text(None), "incomplete")
        self.assertTrue(jq.looks_truncated_jd(""))

    def test_tcs_spa_tokens_are_template(self):
        self.assertTrue(jq.looks_like_unrendered_template(TCS_SPA))
        self.assertEqual(jq.classify_jd_text(TCS_SPA), "template")
        self.assertTrue(jq.looks_truncated_jd(TCS_SPA))

    def test_vue_mustache_spa_is_template(self):
        self.assertTrue(jq.looks_like_unrendered_template(VUE_SPA))
        self.assertEqual(jq.classify_jd_text(VUE_SPA), "template")
        self.assertTrue(jq.looks_truncated_jd(VUE_SPA))
        self.assertGreater(len(VUE_SPA), 200)

    def test_login_wall_is_blocked(self):
        self.assertTrue(jq.looks_like_login_wall(LOGIN_WALL))
        self.assertEqual(jq.classify_jd_text(LOGIN_WALL), "blocked")
        self.assertTrue(jq.looks_truncated_jd(LOGIN_WALL))

    def test_cookie_wall_is_blocked(self):
        self.assertTrue(jq.looks_like_cookie_wall(COOKIE_WALL))
        self.assertEqual(jq.classify_jd_text(COOKIE_WALL), "blocked")
        self.assertTrue(jq.looks_truncated_jd(COOKIE_WALL))

    def test_heading_only_shell_is_incomplete(self):
        self.assertTrue(jq.looks_like_heading_only_shell(HEADING_ONLY))
        self.assertEqual(jq.classify_jd_text(HEADING_ONLY), "incomplete")
        self.assertTrue(jq.looks_truncated_jd(HEADING_ONLY))

    def test_padded_heading_shell_not_complete_via_length(self):
        self.assertGreater(len(PADDED_HEADING_SHELL), 1800)
        self.assertTrue(jq.looks_like_heading_only_shell(PADDED_HEADING_SHELL))
        self.assertEqual(jq.classify_jd_text(PADDED_HEADING_SHELL), "incomplete")
        self.assertTrue(jq.looks_truncated_jd(PADDED_HEADING_SHELL))

    def test_real_jd_mentioning_login_portal_stays_ok(self):
        text = (
            REAL_JD
            + "\n\nBenefits\nLog in to our benefits portal after you start. "
            "We use cookies to remember your job-alert preferences.\n"
        )
        self.assertEqual(jq.classify_jd_text(text), "ok")
        self.assertFalse(jq.looks_like_login_wall(text))
        self.assertFalse(jq.looks_like_cookie_wall(text))


class StampStatusTests(unittest.TestCase):
    def test_classify_kinds_match_schema_values(self):
        kinds = {
            jq.classify_jd_text(REAL_JD),
            jq.classify_jd_text(""),
            jq.classify_jd_text(TCS_SPA),
            jq.classify_jd_text(LOGIN_WALL),
        }
        self.assertEqual(kinds, {"ok", "incomplete", "template", "blocked"})


if __name__ == "__main__":
    unittest.main()
