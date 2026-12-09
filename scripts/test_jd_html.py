"""Sanitized JD HTML sidecar. Dummy fixtures only — does not read jobs.db."""

from __future__ import annotations

import unittest
from pathlib import Path
from unittest import mock

import jd_html
import scrape_ats as sa
import write_discovered_jobs as wdj

GREENHOUSE = (
    "&lt;h2&gt;About the Role&lt;/h2&gt;&lt;p&gt;Train models.&lt;/p&gt;"
    "&lt;ul&gt;&lt;li&gt;Python&lt;/li&gt;&lt;li&gt;SQL&lt;/li&gt;&lt;/ul&gt;"
    "&lt;script&gt;alert(1)&lt;/script&gt;"
    "&lt;img src=x onerror=&quot;alert(1)&quot;&gt;"
    "&lt;p onclick=&quot;alert(2)&quot;&gt;Safe&lt;/p&gt;"
)


class JdHtmlTests(unittest.TestCase):
    def test_greenhouse_entities_become_allowlisted_fragment(self):
        frag = jd_html.description_html_or_blank(GREENHOUSE)
        self.assertIn("<h2>About the Role</h2>", frag)
        self.assertIn("<li>Python</li>", frag)
        self.assertIn("<li>SQL</li>", frag)
        self.assertIn("<p>Safe</p>", frag)
        self.assertNotIn("<script", frag.lower())
        self.assertNotIn("onerror", frag.lower())
        self.assertNotIn("onclick", frag.lower())
        self.assertNotIn("<img", frag.lower())
        plain = jd_html.plain_from_fragment(frag)
        self.assertIn("About the Role", plain)
        self.assertIn("Python", plain)
        self.assertNotIn("alert(1)", plain)

    def test_cap(self):
        raw = "<p>" + ("x" * 90_000) + "</p>"
        frag = jd_html.sanitize_description_html(raw)
        self.assertLessEqual(len(frag), jd_html.MAX_HTML)
        self.assertNotIn("<script", frag.lower())

    def test_greenhouse_row_stores_html_and_plain(self):
        jobs = sa._greenhouse_rows_from_jobs(
            [{
                "title": "Machine Learning Engineer",
                "absolute_url": "https://boards.greenhouse.io/acme/jobs/1",
                "content": GREENHOUSE,
                "location": {"name": "Remote"},
            }],
            "acme",
            with_content=True,
        )
        self.assertEqual(len(jobs), 1)
        self.assertIn("<li>Python</li>", jobs[0]["description_html"])
        self.assertNotIn("<script", jobs[0]["description_html"].lower())
        self.assertIn("Python", jobs[0]["description"])
        self.assertNotIn("<", jobs[0]["description"])

    def test_sidecar_write_does_not_touch_other_files(self):
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with mock.patch.object(wdj, "RESUMES_DIR", root):
                wdj.write_description_html(
                    "job-1",
                    "<p>Hi</p><script>alert(1)</script>",
                )
            text = (root / "job-1" / "jd_html.txt").read_text(encoding="utf-8")
            self.assertIn("<p>Hi</p>", text)
            self.assertNotIn("script", text.lower())
            self.assertEqual(list((root / "job-1").iterdir()), [root / "job-1" / "jd_html.txt"])


if __name__ == "__main__":
    unittest.main()
