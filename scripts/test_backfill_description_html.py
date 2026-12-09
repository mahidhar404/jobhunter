"""Backfill URL targeting and sidecar writes. No network, no jobs.db writes."""

from __future__ import annotations

import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import backfill_description_html as bf


class BackfillHtmlTests(unittest.TestCase):
    def test_ats_target_hosts(self):
        self.assertEqual(
            bf.ats_target("https://job-boards.greenhouse.io/twilio/jobs/4242"),
            ("greenhouse", "twilio", "4242"),
        )
        self.assertEqual(
            bf.ats_target("https://boards.greenhouse.io/embed/job_app?for=twilio&token=99"),
            ("greenhouse", "twilio", "99"),
        )
        lever = (
            "https://jobs.lever.co/acme/"
            "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee/apply"
        )
        self.assertEqual(
            bf.ats_target(lever),
            ("lever", "acme", "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"),
        )
        ashby = (
            "https://jobs.ashbyhq.com/acme/"
            "11111111-2222-3333-4444-555555555555/application"
        )
        self.assertEqual(
            bf.ats_target(ashby),
            ("ashby", "acme", "11111111-2222-3333-4444-555555555555"),
        )
        self.assertIsNone(bf.ats_target("https://www.linkedin.com/jobs/view/1"))

    def test_ashby_slug_with_space_is_percent_encoded(self):
        import scrape_ats as sa

        url = bf.ashby_board_url("bioscope ai")
        self.assertEqual(url, sa.ashby_board_url("bioscope ai"))
        self.assertEqual(
            url,
            "https://api.ashbyhq.com/posting-api/job-board/bioscope%20ai",
        )
        self.assertNotIn(" ", url)
        self.assertEqual(
            bf.ashby_board_url("edison%20scientific"),
            "https://api.ashbyhq.com/posting-api/job-board/edison%20scientific",
        )
        row = {
            "id": "job-space",
            "ats": "ashby",
            "slug": "grindr llc",
            "posting_id": "11111111-2222-3333-4444-555555555555",
        }
        payload = {
            "jobs": [{
                "id": row["posting_id"],
                "descriptionHtml": "<p>Role</p><ul><li>Python</li></ul>",
            }],
        }
        with mock.patch("scrape_ats.fetch_json", return_value=payload) as fetch:
            fragment, _plain = bf.fetch_fragment(
                row, pace=bf.Pace(0.4, sleep=lambda _s: None), cache={},
            )
        called = fetch.call_args.args[0]
        self.assertIn("/grindr%20llc", called)
        self.assertNotIn(" ", called)
        self.assertIn("<li>", fragment)

    def test_permanent_url_error_is_miss(self):
        self.assertTrue(bf.permanent_failure(
            ValueError("URL can't contain control characters"),
        ))
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            db = root / "jobs.db"
            conn = sqlite3.connect(db)
            conn.execute(
                "CREATE TABLE jobs ("
                "id TEXT, company TEXT, title TEXT, status TEXT, "
                "updated_at TEXT, job_url TEXT, apply_url TEXT)"
            )
            conn.execute(
                "INSERT INTO jobs VALUES (?,?,?,?,?,?,?)",
                (
                    "job-space",
                    "Bioscope AI",
                    "ML",
                    "new",
                    "2026-12-01",
                    "https://jobs.ashbyhq.com/bioscope%20ai/"
                    "11111111-2222-3333-4444-555555555555",
                    None,
                ),
            )
            conn.commit()
            conn.close()
            miss = root / "miss.txt"
            with mock.patch.object(bf, "RESUMES_DIR", root / "resumes"), \
                    mock.patch.object(
                        bf,
                        "fetch_fragment",
                        side_effect=ValueError(
                            "URL can't contain control characters"
                        ),
                    ):
                counts = bf.run(
                    db_path=db,
                    limit=5,
                    delay_s=0.4,
                    prefer="",
                    dry_run=False,
                    retry_misses=False,
                    miss_path=miss,
                )
            self.assertEqual(counts["error"], 0)
            self.assertEqual(counts["miss"], 1)
            self.assertIn("job-space", miss.read_text(encoding="utf-8"))

    def test_connect_ro_rejects_writes(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "jobs.db"
            conn = sqlite3.connect(path)
            conn.execute("CREATE TABLE jobs (id TEXT)")
            conn.commit()
            conn.close()
            before = path.stat().st_mtime_ns
            ro = bf.connect_ro(path)
            with self.assertRaises(sqlite3.OperationalError):
                ro.execute("INSERT INTO jobs (id) VALUES ('x')")
            ro.close()
            self.assertEqual(path.stat().st_mtime_ns, before)

    def test_apply_one_writes_sidecar_only(self):
        row = {
            "id": "job-1",
            "company": "Twilio",
            "title": "ML",
            "updated_at": "2026-12-01",
            "ats": "greenhouse",
            "slug": "twilio",
            "posting_id": "1",
        }
        html = "<h2>About</h2><ul><li>Python</li></ul>"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            miss = root / "miss.txt"
            with mock.patch.object(bf, "RESUMES_DIR", root / "resumes"), \
                    mock.patch("backfill_description_html.write_description_html") as write_html, \
                    mock.patch("backfill_description_html.write_full_description") as write_full, \
                    mock.patch.object(bf, "fetch_fragment", return_value=(html, "About\nPython")):
                # Use the real writer against the patched resumes dir.
                import write_discovered_jobs as wdj
                write_html.side_effect = wdj.write_description_html
                write_full.side_effect = wdj.write_full_description
                with mock.patch.object(wdj, "RESUMES_DIR", root / "resumes"):
                    outcome = bf.apply_one(
                        row, pace=bf.Pace(0.4, sleep=lambda _s: None),
                        cache={}, miss_path=miss,
                    )
            self.assertEqual(outcome, "wrote")
            text = (root / "resumes" / "job-1" / "jd_html.txt").read_text(encoding="utf-8")
            self.assertIn("<li>Python</li>", text)
            self.assertNotIn("<script", text.lower())
            plain = (root / "resumes" / "job-1" / "jd_full.txt").read_text(encoding="utf-8")
            self.assertIn("Python", plain)
            self.assertFalse(miss.exists())


if __name__ == "__main__":
    unittest.main()
