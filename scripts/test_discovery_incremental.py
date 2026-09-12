#!/usr/bin/env python3
"""Incremental skip / early-stop tests for discovery scrapers (no network)."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import scrape_cutshort as sc  # noqa: E402
import scrape_himalayas as sh  # noqa: E402
import scrape_hirist as shi  # noqa: E402
import scrape_internshala as si  # noqa: E402
import scrape_remoteok as sr  # noqa: E402
import scrape_rss_feeds as srf  # noqa: E402
import scrape_ats as sa  # noqa: E402
from known_job_urls import add_url_keys  # noqa: E402
from posting_identity import posting_identity_for_url, posting_key  # noqa: E402


from datetime import date, timedelta

# Fixture dates must stay inside each scraper's recency window
# (DEFAULT_MAX_DAYS = 21). Hardcoded literals silently expire: these passed in
# August and returned 0 rows in September with no code change.
RECENT_ISO = (date.today() - timedelta(days=3)).isoformat()
RECENT_ISO2 = (date.today() - timedelta(days=2)).isoformat()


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

        def fake_fetch(url: str):
            idx = calls["n"]
            calls["n"] += 1
            return pages[min(idx, len(pages) - 1)]

        with mock.patch.object(sh, "fetch_json", side_effect=fake_fetch), \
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
        with mock.patch.object(sh, "fetch_json", return_value=payload), \
             mock.patch.object(sh, "MAX_PAGES", 1), \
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

        def fake_fetch(url: str):
            calls.append(url)
            if "cursor=" in url:
                return page_new
            return page_known

        with mock.patch.object(sh, "fetch_json", side_effect=fake_fetch), \
             mock.patch.object(sh, "MAX_PAGES", 2), \
             mock.patch.object(sh, "SEARCH_QUERIES", ("machine learning",)), \
             mock.patch.object(sh, "_fetch_cursor_pages", wraps=sh._fetch_cursor_pages):
            # Only exercise the q= walk (skip latest by patching fetch_pages body).
            rows = sh._fetch_cursor_pages(
                q="machine learning", skip_keys=known, early_stop=False,
            )
        self.assertEqual(len(calls), 2)
        jobs = sh.normalize_jobs(rows)
        self.assertEqual(len(jobs), 1)
        self.assertIn("deep", jobs[0]["job_url"])


class IndiaMidSkipTests(unittest.TestCase):
    def test_cutshort_skips_known_keeps_new(self):
        known: set[str] = set()
        add_url_keys(known, "https://cutshort.io/job/old")

        def fake_fetch(url: str, headers=None):
            return {
                "jobs": [
                    {"title": "ML Engineer", "url": "https://cutshort.io/job/old"},
                    {"title": "Data Engineer", "url": "https://cutshort.io/job/new"},
                ]
            }

        with mock.patch.object(sc, "SEARCH_TERMS", ["ml"]), \
             mock.patch.object(sc, "_api_key", return_value="test-key"), \
             mock.patch.object(sc, "fetch_json", side_effect=fake_fetch), \
             mock.patch.object(sc, "polite_sleep"):
            listings = sc.scrape(max_pages=1, skip_keys=known)
        self.assertEqual(len(listings), 1)
        self.assertIn("/new", listings[0]["job_url"])

    def test_hirist_skips_known_keeps_new(self):
        known: set[str] = set()
        add_url_keys(known, "https://www.hirist.tech/job/old")

        def fake_fetch(url: str, headers=None):
            return {
                "jobs": [
                    {"title": "Backend", "url": "https://www.hirist.tech/job/old"},
                    {"title": "ML Engineer", "url": "https://www.hirist.tech/job/new"},
                ]
            }

        with mock.patch.object(shi, "SEARCH_TERMS", ["ml"]), \
             mock.patch.object(shi, "fetch_json", side_effect=fake_fetch), \
             mock.patch.object(shi, "scrape_job_sitemap", return_value=[]), \
             mock.patch.object(shi, "polite_sleep"):
            listings = shi.scrape(max_pages=1, skip_keys=known)
        self.assertEqual(len(listings), 1)
        self.assertIn("/new", listings[0]["job_url"])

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
             "description": "x", "date": RECENT_ISO},
            {"id": 2, "position": "Data Scientist",
             "url": "https://remoteok.com/remote-jobs/2", "company": "B",
             "description": "y", "date": RECENT_ISO2},
        ]
        jobs = sr.normalize_jobs(rows, skip_keys=known)
        self.assertEqual(len(jobs), 1)
        self.assertIn("/2", jobs[0]["job_url"])

    def test_rss_scrape_skips_known(self):
        known: set[str] = set()
        add_url_keys(known, "https://weworkremotely.com/jobs/old")
        xml = f"""<?xml version="1.0"?>
        <rss><channel>
          <item>
            <title>Acme: Machine Learning Engineer</title>
            <link>https://weworkremotely.com/jobs/old</link>
            <description>PyTorch</description>
            <pubDate>{RECENT_ISO}</pubDate>
          </item>
          <item>
            <title>Beta: Data Scientist</title>
            <link>https://weworkremotely.com/jobs/new</link>
            <description>Pandas</description>
            <pubDate>{RECENT_ISO2}</pubDate>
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


if __name__ == "__main__":
    unittest.main()
