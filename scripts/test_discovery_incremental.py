#!/usr/bin/env python3
"""Incremental skip / early-stop tests for discovery scrapers (no network)."""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import scrape_expresskaam as se  # noqa: E402
import scrape_himalayas as sh  # noqa: E402
import scrape_internshala as si  # noqa: E402
import scrape_remoteok as sr  # noqa: E402
import scrape_rss_feeds as srf  # noqa: E402
import scrape_ats as sa  # noqa: E402
from known_job_urls import add_url_keys  # noqa: E402
from posting_identity import posting_identity_for_url, posting_key  # noqa: E402


class AggregatorIdentityTests(unittest.TestCase):
    def test_linkedin_view_and_slug_share_id(self):
        bare = "https://www.linkedin.com/jobs/view/1234567890?trk=x"
        slug = "https://www.linkedin.com/jobs/view/ml-engineer-at-acme-1234567890"
        self.assertEqual(
            posting_identity_for_url(bare)[0],
            "linkedin.com:1234567890",
        )
        self.assertEqual(posting_key({"job_url": bare}), posting_key({"job_url": slug}))

    def test_indeed_jk_identity(self):
        a = "https://www.indeed.com/viewjob?jk=abcdef1234567890"
        b = "https://www.indeed.com/rc/clk?jk=abcdef1234567890&from=x"
        self.assertEqual(posting_key({"job_url": a}), posting_key({"job_url": b}))
        self.assertTrue(posting_key({"job_url": a}).startswith("indeed:"))

    def test_builtin_numeric_id(self):
        url = "https://builtin.com/job/machine-learning-engineer/987654"
        self.assertEqual(
            posting_identity_for_url(url),
            ("builtin.com:987654", "builtin:jobs"),
        )

    def test_remoteok_and_remotive_ids(self):
        self.assertEqual(
            posting_identity_for_url("https://remoteok.com/remote-jobs/42")[0],
            "remoteok.com:42",
        )
        self.assertEqual(
            posting_identity_for_url(
                "https://remotive.com/remote-jobs/view/99/ml-engineer"
            )[0],
            "remotive.com:99",
        )

    def test_jobicy_numeric_id(self):
        a = "https://jobicy.com/jobs/123456-ai-agent-engineer"
        b = "https://jobicy.com/jobs/654321-sr-data-engineer"
        self.assertEqual(
            posting_identity_for_url(a),
            ("jobicy.com:123456", "jobicy:jobs"),
        )
        self.assertNotEqual(
            posting_identity_for_url(a)[0],
            posting_identity_for_url(b)[0],
        )
        self.assertIsNone(
            posting_identity_for_url("https://jobicy.com/jobs/not-an-id")[0]
        )


class HimalayasEarlyStopTests(unittest.TestCase):
    def test_early_stop_on_latest_feed_only(self):
        known: set[str] = set()
        add_url_keys(known, "https://himalayas.app/companies/a/jobs/old-1")
        add_url_keys(known, "https://himalayas.app/companies/a/jobs/old-2")
        pages = [
            {
                "jobs": [{
                    "title": "Machine Learning Engineer",
                    "companyName": "A",
                    "locationRestrictions": ["United States"],
                    "applicationLink": "https://himalayas.app/companies/a/jobs/old-1",
                    "guid": "https://himalayas.app/companies/a/jobs/old-1",
                    "description": "PyTorch",
                    "pubDate": 1,
                }],
                "nextCursor": "c2",
            },
            {
                "jobs": [{
                    "title": "Data Scientist",
                    "companyName": "A",
                    "locationRestrictions": ["United States"],
                    "applicationLink": "https://himalayas.app/companies/a/jobs/old-2",
                    "guid": "https://himalayas.app/companies/a/jobs/old-2",
                    "description": "Pandas",
                    "pubDate": 2,
                }],
                "nextCursor": "c3",
            },
            {
                "jobs": [{
                    "title": "ML Platform Engineer",
                    "companyName": "NewCo",
                    "locationRestrictions": ["United States"],
                    "applicationLink": "https://himalayas.app/companies/n/jobs/new",
                    "guid": "https://himalayas.app/companies/n/jobs/new",
                    "description": "Kubernetes",
                    "pubDate": 3,
                }],
                "nextCursor": None,
            },
        ]
        calls = {"n": 0}

        def fake_fetch(url: str, *, query: str):
            idx = calls["n"]
            calls["n"] += 1
            return pages[min(idx, len(pages) - 1)], 200, None

        with mock.patch.object(sh, "_fetch_api_page", side_effect=fake_fetch), \
             mock.patch.object(sh, "CONSECUTIVE_NO_NEW_STOP", 2), \
             mock.patch.object(sh, "MAX_PAGES", 3), \
             mock.patch.object(sh, "SEARCH_QUERIES", ()):
            jobs = sh.scrape(skip_keys=known)
        self.assertEqual(calls["n"], 2)  # stopped before page with "new"
        self.assertEqual(jobs, [])

    def test_keeps_unknown_on_mixed_page(self):
        known: set[str] = set()
        add_url_keys(known, "https://himalayas.app/companies/a/jobs/old")
        payload = {
            "jobs": [
                {
                    "title": "Machine Learning Engineer",
                    "companyName": "A",
                    "locationRestrictions": ["United States"],
                    "applicationLink": "https://himalayas.app/companies/a/jobs/old",
                    "guid": "https://himalayas.app/companies/a/jobs/old",
                    "description": "PyTorch",
                    "pubDate": 1,
                },
                {
                    "title": "Data Engineer",
                    "companyName": "B",
                    "locationRestrictions": ["United States"],
                    "applicationLink": "https://himalayas.app/companies/b/jobs/fresh",
                    "guid": "https://himalayas.app/companies/b/jobs/fresh",
                    "description": "Spark",
                    "pubDate": 2,
                },
            ],
            "nextCursor": None,
        }
        with mock.patch.object(
            sh, "_fetch_api_page", return_value=(payload, 200, None),
        ), mock.patch.object(sh, "MAX_PAGES", 1), \
             mock.patch.object(sh, "SEARCH_QUERIES", ()):
            jobs = sh.scrape(skip_keys=known)
        self.assertEqual(len(jobs), 1)
        self.assertIn("fresh", jobs[0]["job_url"])

    def test_q_search_does_not_early_stop(self):
        """Relevance-ranked ``q=`` walks must keep paging past all-known pages."""
        known: set[str] = set()
        add_url_keys(known, "https://himalayas.app/companies/a/jobs/old")
        page_known = {
            "jobs": [{
                "title": "X",
                "applicationLink": "https://himalayas.app/companies/a/jobs/old",
                "guid": "https://himalayas.app/companies/a/jobs/old",
            }],
            "nextCursor": "more",
        }
        page_new = {
            "jobs": [{
                "title": "Machine Learning Engineer",
                "companyName": "B",
                "locationRestrictions": ["United States"],
                "applicationLink": "https://himalayas.app/companies/b/jobs/deep",
                "guid": "https://himalayas.app/companies/b/jobs/deep",
                "description": "PyTorch",
                "pubDate": 9,
            }],
            "nextCursor": None,
        }
        calls: list[str] = []

        def fake_fetch(url: str, *, query: str):
            calls.append(url)
            if "cursor=" in url:
                return page_new, 200, None
            return page_known, 200, None

        with mock.patch.object(sh, "_fetch_api_page", side_effect=fake_fetch), \
             mock.patch.object(sh, "MAX_PAGES", 2), \
             mock.patch.object(sh, "SEARCH_QUERIES", ("machine learning",)):
            rows, _, _ = sh._fetch_cursor_pages(
                q="machine learning", skip_keys=known, early_stop=False,
            )
        self.assertEqual(len(calls), 2)
        jobs = sh.normalize_jobs(rows)
        self.assertEqual(len(jobs), 1)
        self.assertIn("deep", jobs[0]["job_url"])

    def test_error_object_is_not_a_listing_payload(self):
        body = b'{"message":"blocked"}'

        class Resp:
            status = 200
            headers: dict = {}

            def getcode(self):
                return 200

            def read(self):
                return body

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        with mock.patch("urllib.request.urlopen", return_value=Resp()):
            data, _status, err = sh._fetch_api_page(
                "https://example.test/jobs", query="latest",
            )
        self.assertIsNone(data)
        self.assertIn("jobs", err or "")
        with mock.patch.object(
            sh, "_fetch_api_page", return_value=(None, 200, "missing jobs array"),
        ):
            with self.assertRaises(sh.HimalayasFetchError):
                sh.fetch_pages()


class ExpresskaamMidSkipTests(unittest.TestCase):
    def test_lookback_floor_is_three_days(self):
        self.assertEqual(se.effective_lookback_days(2), 3)
        self.assertEqual(se.effective_lookback_days(7), 7)
        start, end = se.date_range(se.effective_lookback_days(2))
        from datetime import date, timedelta
        self.assertEqual(end, date.today().isoformat())
        self.assertEqual(start, (date.today() - timedelta(days=2)).isoformat())

    def test_skips_known_keeps_new(self):
        known: set[str] = set()
        add_url_keys(known, "https://boards.greenhouse.io/acme/jobs/1")
        page = {
            "total": 2,
            "totalPages": 1,
            "jobs": [
                {
                    "id": "1",
                    "title": "Machine Learning Engineer",
                    "url": "https://boards.greenhouse.io/acme/jobs/1",
                    "description": "Build ML systems with PyTorch",
                    "source_name": "Acme",
                    "posted_date": "2026-08-30",
                    "locations": ["Remote"],
                    "country": "USA",
                },
                {
                    "id": "2",
                    "title": "Data Scientist",
                    "url": "https://boards.greenhouse.io/acme/jobs/2",
                    "description": "Analyze data with Python",
                    "source_name": "Acme",
                    "posted_date": "2026-08-30",
                    "locations": ["Remote"],
                    "country": "USA",
                },
            ],
        }
        with mock.patch.object(se, "fetch_json", return_value=page), \
             mock.patch.object(se, "polite_sleep"):
            listings, stats = se.scrape(
                country="USA", days=7, max_pages=1, skip_keys=known,
            )
        self.assertEqual(stats["skipped_known"], 1)
        self.assertEqual(len(listings), 1)
        self.assertTrue(listings[0]["job_url"].endswith("/2"))

    def test_paginates_all_known_until_total_pages(self):
        """All-known pages must not early-stop; walk every API totalPages."""
        known: set[str] = set()
        add_url_keys(known, "https://boards.greenhouse.io/acme/jobs/1")
        add_url_keys(known, "https://boards.greenhouse.io/acme/jobs/2")
        page1 = {
            "total": 3,
            "totalPages": 3,
            "jobs": [{
                "id": "1",
                "title": "Machine Learning Engineer",
                "url": "https://boards.greenhouse.io/acme/jobs/1",
                "description": "Build ML systems with PyTorch",
                "source_name": "Acme",
                "posted_date": "2026-08-30",
                "locations": ["Remote"],
                "country": "USA",
            }],
        }
        page2 = {
            "total": 3,
            "totalPages": 3,
            "jobs": [{
                "id": "2",
                "title": "Data Scientist",
                "url": "https://boards.greenhouse.io/acme/jobs/2",
                "description": "Analyze data with Python",
                "source_name": "Acme",
                "posted_date": "2026-08-30",
                "locations": ["Remote"],
                "country": "USA",
            }],
        }
        page3 = {
            "total": 3,
            "totalPages": 3,
            "jobs": [{
                "id": "3",
                "title": "MLOps Engineer",
                "url": "https://boards.greenhouse.io/acme/jobs/3",
                "description": "Ship models with Kubernetes",
                "source_name": "Acme",
                "posted_date": "2026-08-30",
                "locations": ["Remote"],
                "country": "USA",
            }],
        }
        calls: list[str] = []

        def fake_fetch(url: str, headers=None):
            calls.append(url)
            if "page=2" in url:
                return page2
            if "page=3" in url:
                return page3
            return page1

        with mock.patch.object(se, "fetch_json", side_effect=fake_fetch), \
             mock.patch.object(se, "polite_sleep"):
            listings, stats = se.scrape(
                country="USA", days=7, max_pages=None, skip_keys=known,
            )
        self.assertEqual(stats["pages_fetched"], 3)
        self.assertEqual(stats["api_total_pages"], 3)
        self.assertEqual(len(listings), 1)
        self.assertTrue(listings[0]["job_url"].endswith("/3"))
        self.assertEqual(len(calls), 3)

    def test_error_body_is_soft_fail_not_empty_success(self):
        """A message/error object must not look like a quiet empty window."""
        with mock.patch.object(se, "fetch_json", return_value={"message": "blocked"}), \
             mock.patch.object(se, "polite_sleep"):
            listings, stats = se.scrape(
                country="USA", days=3, max_pages=1, skip_keys=set(),
            )
        self.assertEqual(listings, [])
        self.assertEqual(stats["pages_fetched"], 0)
        self.assertTrue(stats["fetch_failed"])

    def test_empty_jobs_array_is_not_a_fetch_failure(self):
        page = {"total": 0, "totalPages": 0, "jobs": []}
        with mock.patch.object(se, "fetch_json", return_value=page), \
             mock.patch.object(se, "polite_sleep"):
            listings, stats = se.scrape(
                country="USA", days=3, max_pages=1, skip_keys=set(),
            )
        self.assertEqual(listings, [])
        self.assertGreaterEqual(stats["pages_fetched"], 1)
        self.assertFalse(stats["fetch_failed"])


class IndiaMidSkipTests(unittest.TestCase):
    def test_internshala_skips_known_keeps_new(self):
        known: set[str] = set()
        add_url_keys(known, "https://internshala.com/job/detail/old")
        html = """
        <div class="individual_internship" data-href="/job/detail/old">
          <h3 class="job-internship-name">ML Intern</h3>
          <p class="company-name">OldCo</p>
          <a class="job-title-href" href="/job/detail/old">view</a>
        </div>
        <div class="individual_internship" data-href="/job/detail/new">
          <h3 class="job-internship-name">Data Science</h3>
          <p class="company-name">NewCo</p>
          <a class="job-title-href" href="/job/detail/new">view</a>
        </div>
        """
        with mock.patch.object(si, "CATEGORY_SLUGS", ["data-science"]), \
             mock.patch.object(si, "fetch_html", return_value=html), \
             mock.patch.object(si, "polite_sleep"):
            listings = si.scrape(max_pages=1, skip_keys=known)
        self.assertEqual(len(listings), 1)
        self.assertIn("/new", listings[0]["job_url"])


class FeedMidSkipTests(unittest.TestCase):
    def test_remoteok_normalize_skips_known(self):
        known: set[str] = set()
        add_url_keys(known, "https://remoteok.com/remote-jobs/1")
        rows = [
            {"id": 1, "position": "Machine Learning Engineer",
             "url": "https://remoteok.com/remote-jobs/1", "company": "A",
             "description": "x", "date": "2026-08-01"},
            {"id": 2, "position": "Data Scientist",
             "url": "https://remoteok.com/remote-jobs/2", "company": "B",
             "description": "y", "date": "2026-08-02"},
        ]
        jobs = sr.normalize_jobs(rows, skip_keys=known)
        self.assertEqual(len(jobs), 1)
        self.assertIn("/2", jobs[0]["job_url"])

    def test_rss_scrape_skips_known(self):
        known: set[str] = set()
        add_url_keys(known, "https://weworkremotely.com/jobs/old")
        xml = """<?xml version="1.0"?>
        <rss><channel>
          <item>
            <title>Acme: Machine Learning Engineer</title>
            <link>https://weworkremotely.com/jobs/old</link>
            <description>PyTorch</description>
            <pubDate>2026-08-01</pubDate>
          </item>
          <item>
            <title>Beta: Data Scientist</title>
            <link>https://weworkremotely.com/jobs/new</link>
            <description>Pandas</description>
            <pubDate>2026-08-02</pubDate>
          </item>
        </channel></rss>
        """
        import xml.etree.ElementTree as ET
        root = ET.fromstring(xml)
        with mock.patch.object(srf, "FEEDS", [
                ("weworkremotely", "https://example/feed", "wwr-test")
             ]), \
             mock.patch.object(srf, "fetch_rss", return_value=root):
            jobs = srf.scrape(skip_keys=known)
        self.assertEqual(len(jobs), 1)
        self.assertIn("/new", jobs[0]["job_url"])


class GreenhouseLightFirstTests(unittest.TestCase):
    def setUp(self):
        self._env = mock.patch.dict(os.environ, {
            "JOBHUNTER_LISTING_CONDITIONAL": "0",
            "JOBHUNTER_FINGERPRINT_GATE": "0",
        })
        self._env.start()

    def tearDown(self):
        self._env.stop()

    def test_skips_content_fetch_when_all_relevant_known(self):
        known_url = "https://boards.greenhouse.io/acme/jobs/1"
        sa._SKIP_URL_KEYS = set()
        add_url_keys(sa._SKIP_URL_KEYS, known_url)
        sa._SKIPPED_KNOWN = 0
        light = {
            "jobs": [{
                "id": 1,
                "title": "Machine Learning Engineer",
                "absolute_url": known_url,
                "location": {"name": "Remote"},
            }]
        }
        calls: list[str] = []

        def fake_fetch(url: str, **kwargs):
            calls.append(url)
            if "content=true" in url:
                self.fail("must not fetch content when all relevant known")
            return light

        with mock.patch.object(sa, "fetch_json", side_effect=fake_fetch), \
             mock.patch("ats_board_activity.record_listings_fingerprint", return_value={}):
            out = sa.scrape_greenhouse("acme")
        self.assertEqual(out, [])
        self.assertEqual(len(calls), 1)
        self.assertNotIn("content=true", calls[0])

    def test_fetches_per_job_content_not_full_board(self):
        sa._SKIP_URL_KEYS = set()
        sa._SKIPPED_KNOWN = 0
        light = {
            "jobs": [
                {
                    "id": 9,
                    "title": "Machine Learning Engineer",
                    "absolute_url": "https://boards.greenhouse.io/acme/jobs/9",
                    "location": {"name": "Remote"},
                },
                {
                    "id": 10,
                    "title": "Office Manager",
                    "absolute_url": "https://boards.greenhouse.io/acme/jobs/10",
                    "location": {"name": "Remote"},
                },
            ]
        }
        one = {
            "id": 9,
            "title": "Machine Learning Engineer",
            "absolute_url": "https://boards.greenhouse.io/acme/jobs/9",
            "location": {"name": "Remote"},
            "content": "<p>PyTorch</p>",
            "first_published": "2026-08-01T00:00:00Z",
        }
        calls: list[str] = []

        def fake_fetch(url: str, **kwargs):
            calls.append(url)
            if "jobs?content=true" in url or "content=true" in url:
                self.fail(f"must not fetch full board content: {url}")
            if url.rstrip("/").endswith("/jobs/9"):
                return one
            return light

        with mock.patch.object(sa, "fetch_json", side_effect=fake_fetch), \
             mock.patch("ats_board_activity.record_listings_fingerprint", return_value={}):
            out = sa.scrape_greenhouse("acme")
        self.assertEqual(len(out), 1)
        self.assertTrue(any(u.rstrip("/").endswith("/jobs/9") for u in calls))
        self.assertFalse(any(u.rstrip("/").endswith("/jobs/10") for u in calls))
        self.assertFalse(any("content=true" in u for u in calls))
        self.assertIn("PyTorch", out[0].get("description") or "")


class DiscoverSeedAndGzipTests(unittest.TestCase):
    def test_seed_paths_exclude_poll_dir(self):
        with tempfile.TemporaryDirectory() as td:
            listings = Path(td)
            poll = listings / "poll"
            poll.mkdir()
            keep = listings / "2026-09-01-builtin.json"
            keep.write_text("[]")
            drop = poll / "2026-09-01-greenhouse.json"
            drop.write_text("[]")
            out = sa.discover_listing_seed_paths([keep, drop])
            self.assertEqual(out, [keep])
            self.assertTrue(sa.is_poll_listing_path(drop))
            self.assertFalse(sa.is_poll_listing_path(keep))

    def test_fetch_json_sends_accept_encoding_and_decodes_gzip(self):
        import gzip

        captured: dict[str, str | None] = {}

        class FakeResp:
            headers = {"Content-Encoding": "gzip"}

            def read(self):
                return gzip.compress(b'{"jobs":[]}')

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

        def fake_urlopen(req, timeout=None):
            captured["ae"] = req.get_header("Accept-encoding")
            return FakeResp()

        with mock.patch.object(sa, "_keepalive_urlopen", side_effect=fake_urlopen):
            data = sa.fetch_json("https://example.com/jobs")
        self.assertEqual(data, {"jobs": []})
        self.assertIn("gzip", (captured.get("ae") or "").lower())


if __name__ == "__main__":
    unittest.main()
