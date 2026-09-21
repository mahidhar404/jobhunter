#!/usr/bin/env python3
"""Fixture tests for scrape_adzuna (no network)."""
from __future__ import annotations

import json
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import scrape_adzuna as sa  # noqa: E402
from known_job_urls import add_url_keys, url_is_known  # noqa: E402
from posting_identity import posting_identity_for_url, posting_key  # noqa: E402


class NormalizeTests(unittest.TestCase):
    def test_normalize_results(self):
        data = {
            "results": [
                {
                    "title": "Machine Learning Engineer",
                    "company": {"display_name": "Acme India"},
                    "location": {"display_name": "Bengaluru, Karnataka"},
                    "created": "2026-08-01T10:00:00Z",
                    "redirect_url": "https://www.adzuna.in/details/123",
                    "description": "Build ML systems in India.",
                },
                {"title": "No URL", "company": {}, "location": {}},  # dropped: no url
            ]
        }
        jobs = sa.normalize_results(data, search_term="machine learning")
        self.assertEqual(len(jobs), 1)
        j = jobs[0]
        self.assertEqual(j["site"], "adzuna")
        self.assertEqual(j["company"], "Acme India")
        self.assertEqual(j["location"], "Bengaluru, Karnataka")
        self.assertEqual(j["date_posted"], "2026-08-01")
        self.assertEqual(j["job_url"], "https://www.adzuna.in/details/123")
        self.assertTrue(j["search_term"].startswith("india:adzuna"))

    def test_normalize_adzuna_description_strips_html(self):
        raw = "Build &amp; ship <b>ML</b> systems.\n\nMore   text."
        self.assertEqual(
            sa.normalize_adzuna_description(raw),
            "Build & ship ML systems. More text.",
        )

    def test_normalize_results_stores_adzuna_id_and_cleaned_description(self):
        data = {
            "results": [{
                "id": 5857140767,
                "title": "ML Engineer",
                "company": {"display_name": "Acme"},
                "location": {"display_name": "Remote"},
                "created": "2026-08-01T10:00:00Z",
                "redirect_url": "https://www.adzuna.com/land/ad/5857140767",
                "description": "Ship models &amp; pipelines…",
            }]
        }
        jobs = sa.normalize_results(data, search_term="ml", country="us")
        self.assertEqual(jobs[0]["adzuna_id"], "5857140767")
        self.assertEqual(jobs[0]["description"], "Ship models & pipelines…")

    def test_normalize_us_results(self):
        data = {
            "results": [{
                "title": "Data Engineer",
                "company": {"display_name": "Acme US"},
                "location": {"display_name": "San Francisco, CA"},
                "created": "2026-08-02T12:00:00Z",
                "redirect_url": "https://www.adzuna.com/details/456",
                "description": "US data pipelines.",
            }]
        }
        jobs = sa.normalize_results(data, search_term="data engineer", country="us")
        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0]["search_term"], "us:adzuna:data engineer")
        self.assertEqual(jobs[0]["company"], "Acme US")

    def test_normalize_bad_input(self):
        self.assertEqual(sa.normalize_results(None), [])
        self.assertEqual(sa.normalize_results({}), [])
        self.assertEqual(sa.normalize_results({"results": []}), [])


class AdzunaIdentityTests(unittest.TestCase):
    def test_land_and_details_share_posting_key(self):
        land = "https://www.adzuna.com/land/ad/5860462080?se=abc&v=xyz"
        details = "https://www.adzuna.com/details/5860462080?utm_medium=api"
        self.assertEqual(
            posting_identity_for_url(land),
            ("adzuna.com:5860462080", "adzuna:adzuna.com"),
        )
        self.assertEqual(
            posting_identity_for_url(details)[0],
            "adzuna.com:5860462080",
        )
        self.assertEqual(
            posting_key({"job_url": land}),
            posting_key({"job_url": details}),
        )

    def test_skip_urls_match_across_land_and_details(self):
        known: set[str] = set()
        add_url_keys(known, "https://www.adzuna.com/details/5860462080?utm_medium=api")
        self.assertTrue(
            url_is_known(
                "https://www.adzuna.com/land/ad/5860462080?se=NEW&v=NEW",
                known,
            )
        )

    def test_india_host_identity(self):
        key, org = posting_identity_for_url("https://www.adzuna.in/details/99")
        self.assertEqual(key, "adzuna.in:99")
        self.assertEqual(org, "adzuna:adzuna.in")


class SkipWithoutKeysTests(unittest.TestCase):
    def test_main_skips_cleanly_without_keys(self):
        out = ROOT / "listings" / "_test_adzuna_skip.json"
        argv = ["scrape_adzuna.py", "--out", str(out)]
        env = {k: v for k, v in os.environ.items()
               if k not in ("ADZUNA_APP_ID", "ADZUNA_APP_KEY")}
        try:
            with mock.patch.object(sys, "argv", argv), \
                 mock.patch.dict(os.environ, env, clear=True), \
                 mock.patch.object(sa, "load_web_keys", return_value={}), \
                 mock.patch.object(sa, "fetch_json") as fj:
                sa.main()
                fj.assert_not_called()  # never hit the network without keys
            self.assertTrue(out.exists())
            self.assertEqual(json.loads(out.read_text()), [])
        finally:
            if out.exists():
                out.unlink()

    def test_resolve_keys_prefers_env(self):
        with mock.patch.dict(os.environ,
                             {"ADZUNA_APP_ID": "eid", "ADZUNA_APP_KEY": "ekey"}), \
             mock.patch.object(sa, "load_web_keys",
                               return_value={"adzuna_app_id": "fid"}):
            self.assertEqual(sa._resolve_keys(), ("eid", "ekey"))
        with mock.patch.dict(os.environ,
                             {k: v for k, v in os.environ.items()
                              if k not in ("ADZUNA_APP_ID", "ADZUNA_APP_KEY")},
                             clear=True), \
             mock.patch.object(sa, "load_web_keys",
                               return_value={"adzuna_app_id": "fid",
                                             "adzuna_app_key": "fkey"}):
            self.assertEqual(sa._resolve_keys(), ("fid", "fkey"))


class PaginationDefaultsTests(unittest.TestCase):
    def test_us_defaults_to_three_pages_india_one(self):
        self.assertEqual(sa.resolve_max_pages("us", None), 3)
        self.assertEqual(sa.resolve_max_pages("in", None), 1)
        self.assertEqual(sa.resolve_max_pages("us", 99), sa.ADZUNA_MAX_PAGES_CAP)
        self.assertEqual(sa.resolve_max_pages("us", 2), 2)

    def test_us_scrape_requests_multiple_pages(self):
        page_payload = {
            "results": [{
                "title": "Data Engineer",
                "company": {"display_name": "Acme"},
                "location": {"display_name": "Remote"},
                "created": "2026-08-02T12:00:00Z",
                "redirect_url": "https://www.adzuna.com/details/1",
            }]
        }
        calls = []

        def fake_fetch(url: str):
            calls.append(url)
            return page_payload

        with mock.patch.object(sa, "US_SEARCH_TERMS", ["data engineer"]), \
             mock.patch.object(sa, "fetch_adzuna_json", side_effect=fake_fetch), \
             mock.patch.object(sa, "polite_sleep"):
            jobs = sa.scrape("id", "key", country="us",
                             results_per_term=50, max_pages=3)
        self.assertEqual(len(jobs), 1)
        self.assertEqual(len(calls), 3)
        self.assertTrue(any("/1?" in u for u in calls))
        self.assertTrue(any("/3?" in u for u in calls))
        self.assertTrue(all("sort_by=date" in u for u in calls))

    def test_max_days_query_param(self):
        calls: list[str] = []

        def fake_fetch(url: str):
            calls.append(url)
            return {"results": []}

        with mock.patch.object(sa, "US_SEARCH_TERMS", ["data engineer"]), \
             mock.patch.object(sa, "fetch_adzuna_json", side_effect=fake_fetch), \
             mock.patch.object(sa, "polite_sleep"):
            sa.scrape("id", "key", country="us",
                      results_per_term=50, max_pages=1, max_days=7)
        self.assertTrue(calls)
        self.assertIn("max_days_old=7", calls[0])
        self.assertNotIn("max_days=7", calls[0])
        self.assertIn("sort_by=date", calls[0])


class IncrementalSkipTests(unittest.TestCase):
    def _page(self, ad_id: str, *, land: bool = True) -> dict:
        path = f"land/ad/{ad_id}" if land else f"details/{ad_id}"
        return {
            "results": [{
                "title": f"Job {ad_id}",
                "company": {"display_name": "Acme"},
                "location": {"display_name": "Remote"},
                "created": "2026-08-30T12:00:00Z",
                "redirect_url": f"https://www.adzuna.com/{path}?se=x&v=y",
            }]
        }

    def test_early_stop_when_pages_are_all_known(self):
        """Two consecutive all-known pages stop the term before max_pages."""
        known: set[str] = set()
        add_url_keys(known, "https://www.adzuna.com/details/100")
        add_url_keys(known, "https://www.adzuna.com/details/200")
        calls: list[str] = []

        def fake_fetch(url: str):
            calls.append(url)
            if "/1?" in url:
                return self._page("100", land=True)
            if "/2?" in url:
                return self._page("200", land=True)
            return self._page("999", land=True)  # would be new — must not reach

        with mock.patch.object(sa, "US_SEARCH_TERMS", ["data engineer"]), \
             mock.patch.object(sa, "fetch_adzuna_json", side_effect=fake_fetch), \
             mock.patch.object(sa, "polite_sleep"), \
             mock.patch.object(sa, "CONSECUTIVE_NO_NEW_STOP", 2):
            jobs = sa.scrape(
                "id", "key", country="us",
                results_per_term=50, max_pages=3, skip_keys=known,
            )
        self.assertEqual(jobs, [])
        self.assertEqual(len(calls), 2)
        self.assertFalse(any("/3?" in u for u in calls))

    def test_keeps_unknown_and_continues_when_mixed(self):
        known: set[str] = set()
        add_url_keys(known, "https://www.adzuna.com/details/100")
        calls: list[str] = []

        def fake_fetch(url: str):
            calls.append(url)
            if "/1?" in url:
                return self._page("100")
            if "/2?" in url:
                return self._page("777")  # new
            return self._page("888")

        with mock.patch.object(sa, "US_SEARCH_TERMS", ["data engineer"]), \
             mock.patch.object(sa, "fetch_adzuna_json", side_effect=fake_fetch), \
             mock.patch.object(sa, "polite_sleep"), \
             mock.patch.object(sa, "CONSECUTIVE_NO_NEW_STOP", 2):
            jobs = sa.scrape(
                "id", "key", country="us",
                results_per_term=50, max_pages=3, skip_keys=known,
            )
        self.assertEqual(len(jobs), 2)
        self.assertEqual(len(calls), 3)
        self.assertTrue(any("777" in (j["job_url"] or "") for j in jobs))
        self.assertTrue(any("888" in (j["job_url"] or "") for j in jobs))
        self.assertFalse(any("100" in (j["job_url"] or "") for j in jobs))

    def test_without_skip_keys_still_fetches_all_pages(self):
        calls: list[str] = []

        def fake_fetch(url: str):
            calls.append(url)
            return self._page("1")

        with mock.patch.object(sa, "US_SEARCH_TERMS", ["data engineer"]), \
             mock.patch.object(sa, "fetch_adzuna_json", side_effect=fake_fetch), \
             mock.patch.object(sa, "polite_sleep"):
            jobs = sa.scrape(
                "id", "key", country="us",
                results_per_term=50, max_pages=3, skip_keys=None,
            )
        self.assertEqual(len(calls), 3)
        self.assertEqual(len(jobs), 1)

    def test_transient_backoff_is_exponential(self):
        from urllib.error import HTTPError

        sleeps: list[float] = []
        attempts = {"n": 0}

        def fake_fetch(_url: str):
            attempts["n"] += 1
            if attempts["n"] < 3:
                raise HTTPError(_url, 503, "Unavailable", hdrs=None, fp=None)
            return self._page("1")

        with mock.patch.object(sa, "US_SEARCH_TERMS", ["data engineer"]), \
             mock.patch.object(sa, "fetch_adzuna_json", side_effect=fake_fetch), \
             mock.patch.object(sa, "polite_sleep", side_effect=lambda s: sleeps.append(s)):
            jobs = sa.scrape(
                "id", "key", country="us",
                results_per_term=50, max_pages=1, skip_keys=None,
            )
        self.assertEqual(len(jobs), 1)
        # retries use 1s then 2s; plus polite inter-page delay not needed (1 page)
        self.assertEqual(sleeps[:2], [1.0, 2.0])

    def test_timeout_retries_then_raises(self):
        from urllib.error import URLError

        sleeps: list[float] = []
        attempts = {"n": 0}

        def fake_fetch(_url: str):
            attempts["n"] += 1
            raise URLError("timed out")

        with mock.patch.object(sa, "US_SEARCH_TERMS", ["data engineer"]), \
             mock.patch.object(sa, "fetch_adzuna_json", side_effect=fake_fetch), \
             mock.patch.object(sa, "polite_sleep", side_effect=lambda s: sleeps.append(s)):
            with self.assertRaises(sa.AdzunaTransientError) as ctx:
                sa.scrape(
                    "id", "key", country="us",
                    results_per_term=50, max_pages=2, skip_keys=None,
                )
        self.assertEqual(attempts["n"], 3)
        self.assertEqual(sleeps, [1.0, 2.0])
        self.assertEqual(ctx.exception.status, 0)
        self.assertIn("URLError", str(ctx.exception))

    def test_none_response_does_not_empty_short_circuit(self):
        """Hard failure → None must not look like end-of-results on page 1."""
        calls: list[str] = []

        def fake_fetch(url: str):
            calls.append(url)
            return None

        with mock.patch.object(sa, "US_SEARCH_TERMS", ["data engineer"]), \
             mock.patch.object(sa, "fetch_adzuna_json", side_effect=fake_fetch), \
             mock.patch.object(sa, "polite_sleep"):
            with self.assertRaises(sa.AdzunaTransientError) as ctx:
                sa.scrape(
                    "id", "key", country="us",
                    results_per_term=50, max_pages=3, skip_keys=None,
                )
        self.assertEqual(len(calls), 1)
        self.assertIn("empty_response", str(ctx.exception))

    def test_http_502_retries_like_503(self):
        from urllib.error import HTTPError

        attempts = {"n": 0}

        def fake_fetch(_url: str):
            attempts["n"] += 1
            if attempts["n"] < 2:
                raise HTTPError(_url, 502, "Bad Gateway", hdrs=None, fp=None)
            return self._page("42")

        with mock.patch.object(sa, "US_SEARCH_TERMS", ["data engineer"]), \
             mock.patch.object(sa, "fetch_adzuna_json", side_effect=fake_fetch), \
             mock.patch.object(sa, "polite_sleep"):
            jobs = sa.scrape(
                "id", "key", country="us",
                results_per_term=50, max_pages=1, skip_keys=None,
            )
        self.assertEqual(len(jobs), 1)
        self.assertEqual(attempts["n"], 2)

    def test_retry_backoff_helper(self):
        self.assertEqual(sa.adzuna_retry_backoff_s(0), 1.0)
        self.assertEqual(sa.adzuna_retry_backoff_s(1), 2.0)
        self.assertEqual(sa.adzuna_retry_backoff_s(2), 4.0)


if __name__ == "__main__":
    ok = unittest.main(exit=False).result.wasSuccessful()
    sys.exit(0 if ok else 1)
