#!/usr/bin/env python3
"""Unit tests for scrape_builtin consecutive-empty early-stop (mocked HTTP)."""
from __future__ import annotations

import sys
import json
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import scrape_builtin as sb  # noqa: E402


def _html_with_jobs(*paths: str) -> str:
    if not paths:
        # Must be truthy: fetch_html returning ""/None means fetch failure.
        return "<html><body>no jobs</body></html>"
    return "\n".join(f'<a href="{p}">job</a>' for p in paths)


def _page_from_url(url: str) -> int:
    """Built In pages use ?page=N; page 1 omits the param."""
    qs = parse_qs(urlparse(url).query)
    return int(qs.get("page", ["1"])[0])


class CollectJobUrlsEarlyStopTests(unittest.TestCase):
    def test_days_since_updated_window(self):
        self.assertEqual(sb.DEFAULT_DAYS_SINCE_UPDATED, 7)
        self.assertIn(sb.DAYS_SINCE_UPDATED, sb.SUPPORTED_DAYS_SINCE_UPDATED)
        self.assertEqual(len(sb.SEARCH_TERMS), 12)
        self.assertEqual(sb.CONSECUTIVE_EMPTY_PAGES_STOP, 2)

    def test_pagination_uses_query_param_not_path_segment(self):
        seen: list[str] = []

        def fake_fetch(url: str) -> str | None:
            seen.append(url)
            return _html_with_jobs("/job/a/1") if _page_from_url(url) == 1 else _html_with_jobs()

        with (
            mock.patch.object(sb, "SEARCH_TERMS", ["data scientist"]),
            mock.patch.object(sb, "fetch_search_html", side_effect=fake_fetch),
            mock.patch.object(sb, "SEARCH_PAGE_DELAY_S", 0),
            mock.patch.object(sb, "log"),
        ):
            sb.collect_job_urls(max_pages_per_term=5)

        # Page 2+ must use ?page=N; a /N path segment re-serves page 1.
        self.assertTrue(all(not u.split("?", 1)[0].rstrip("/").endswith("/2") for u in seen))
        page2 = [u for u in seen if _page_from_url(u) == 2]
        self.assertTrue(page2)
        self.assertTrue(all("&page=2" in u for u in page2))
        self.assertTrue(all("country=USA" in u for u in seen))

    def test_early_stop_on_empty_page_not_partial(self):
        # page1: new; page2: partial page of new URLs must continue; page3: empty → stop
        pages = {
            1: _html_with_jobs("/job/a/1", "/job/b/2"),
            2: _html_with_jobs(*[f"/job/p/{i}" for i in range(10)]),  # partial, all new
            3: _html_with_jobs(),  # empty
            4: _html_with_jobs("/job/c/3"),  # must not be fetched
        }
        fetched_pages: list[int] = []

        def fake_fetch(url: str) -> str | None:
            page = _page_from_url(url)
            fetched_pages.append(page)
            return pages.get(page, _html_with_jobs())

        with (
            mock.patch.object(sb, "SEARCH_TERMS", ["data scientist"]),
            mock.patch.object(sb, "fetch_search_html", side_effect=fake_fetch),
            mock.patch.object(sb, "SEARCH_PAGE_DELAY_S", 0),
            mock.patch.object(sb, "log"),
        ):
            urls = sb.collect_job_urls(max_pages_per_term=15)

        self.assertEqual(fetched_pages, [1, 2, 3])
        self.assertIn(f"{sb.BASE}/job/a/1", urls)
        self.assertIn(f"{sb.BASE}/job/p/0", urls)
        self.assertNotIn(f"{sb.BASE}/job/c/3", urls)

    def test_early_stop_after_two_consecutive_no_new_pages(self):
        pages = {
            1: _html_with_jobs("/job/a/1", "/job/b/2"),
            2: _html_with_jobs("/job/a/1"),  # duplicate
            3: _html_with_jobs("/job/b/2"),  # duplicate → 2nd consecutive no-new
            4: _html_with_jobs("/job/c/3"),  # must not be fetched
        }
        fetched_pages: list[int] = []

        def fake_fetch(url: str) -> str | None:
            page = _page_from_url(url)
            fetched_pages.append(page)
            self.assertIn("daysSinceUpdated=", url)
            self.assertIn("country=USA", url)
            return pages.get(page, _html_with_jobs())

        with (
            mock.patch.object(sb, "SEARCH_TERMS", ["data scientist"]),
            mock.patch.object(sb, "fetch_search_html", side_effect=fake_fetch),
            mock.patch.object(sb, "SEARCH_PAGE_DELAY_S", 0),
            mock.patch.object(sb, "log"),
        ):
            urls = sb.collect_job_urls(max_pages_per_term=15)

        self.assertEqual(fetched_pages, [1, 2, 3])
        self.assertEqual(
            set(urls),
            {f"{sb.BASE}/job/a/1", f"{sb.BASE}/job/b/2"},
        )

    def test_new_urls_reset_consecutive_empty_counter(self):
        pages = {
            1: _html_with_jobs("/job/a/1"),
            2: _html_with_jobs("/job/a/1"),  # no-new
            3: _html_with_jobs("/job/b/2"),  # new → reset streak
            4: _html_with_jobs("/job/b/2"),  # no-new
            5: _html_with_jobs("/job/b/2"),  # 2nd consecutive no-new → stop
            6: _html_with_jobs("/job/c/3"),  # must not be fetched
        }
        fetched_pages: list[int] = []

        def fake_fetch(url: str) -> str | None:
            page = _page_from_url(url)
            fetched_pages.append(page)
            return pages.get(page, _html_with_jobs())

        with (
            mock.patch.object(sb, "SEARCH_TERMS", ["ai engineer"]),
            mock.patch.object(sb, "fetch_search_html", side_effect=fake_fetch),
            mock.patch.object(sb, "SEARCH_PAGE_DELAY_S", 0),
            mock.patch.object(sb, "log"),
        ):
            urls = sb.collect_job_urls(max_pages_per_term=15)

        self.assertEqual(fetched_pages, [1, 2, 3, 4, 5])
        self.assertEqual(
            set(urls),
            {f"{sb.BASE}/job/a/1", f"{sb.BASE}/job/b/2"},
        )

    def test_fetch_failure_counts_toward_consecutive_stop(self):
        call_count = {"n": 0}

        def fake_fetch(url: str) -> str | None:
            call_count["n"] += 1
            if call_count["n"] == 1:
                return _html_with_jobs("/job/a/1")
            return None  # fail on subsequent pages

        with (
            mock.patch.object(sb, "SEARCH_TERMS", ["data engineer"]),
            mock.patch.object(sb, "fetch_search_html", side_effect=fake_fetch),
            mock.patch.object(sb, "SEARCH_PAGE_DELAY_S", 0),
            mock.patch.object(sb, "log"),
        ):
            urls = sb.collect_job_urls(max_pages_per_term=15)

        self.assertEqual(call_count["n"], 1 + sb.CONSECUTIVE_EMPTY_PAGES_STOP)
        self.assertEqual(set(urls), {f"{sb.BASE}/job/a/1"})


class ParseJobPageDateTests(unittest.TestCase):
    def _page(self, *, date_posted_snippet: str, apply_field: str | None = None) -> str:
        if apply_field is None:
            apply_field = (
                '"howToApply":"https://boards.greenhouse.io/acme/jobs/1",'
                '"applyUrl":""'
            )
        job = (
            '{"job":{"companyName":"Acme","title":"Data Engineer",'
            f"{apply_field},"
            '"isEasyApply":false}}'
        )
        return (
            "<html><head>"
            '<meta name="description" content="Acme is hiring for a Data Engineer '
            'in Austin, TX. Find more details here.">'
            f"{date_posted_snippet}"
            "</head><body>"
            '<a href="/company/acme">Acme</a>'
            f"<script>Builtin.jobPostInit({job})</script>"
            '<div class="bg-midnight">The Role</div>'
            "<div>Build pipelines. What you'll do: things.</div>"
            "</body></html>"
        )

    def test_extracts_iso_date_posted(self):
        html = self._page(
            date_posted_snippet='<script type="application/ld+json">'
            '{"@type":"JobPosting","datePosted":"2026-08-04"}</script>'
        )
        with mock.patch.object(sb, "fetch_html", return_value=html):
            job = sb.parse_job_page("https://builtin.com/job/x/1", "data engineer")
        self.assertIsNotNone(job)
        self.assertEqual(job["date_posted"], "2026-08-04")

    def test_normalizes_iso_datetime(self):
        html = self._page(
            date_posted_snippet='{"datePosted":"2026-08-04T09:00:00Z"}'
        )
        with mock.patch.object(sb, "fetch_html", return_value=html):
            job = sb.parse_job_page("https://builtin.com/job/x/1", "data engineer")
        self.assertEqual(job["date_posted"], "2026-08-04")

    def test_none_when_absent(self):
        html = self._page(date_posted_snippet="")
        with mock.patch.object(sb, "fetch_html", return_value=html):
            job = sb.parse_job_page("https://builtin.com/job/x/1", "data engineer")
        self.assertIsNone(job["date_posted"])
        self.assertIsNone(job["date_posted_fallback"])

    def test_relative_string_fills_fallback_only(self):
        """"Posted 2 Days Ago" is day-granular chrome - approximate, not exact."""
        html = self._page(date_posted_snippet='<span>Posted 2 Days Ago</span>')
        with mock.patch.object(sb, "fetch_html", return_value=html):
            job = sb.parse_job_page("https://builtin.com/job/x/1", "data engineer")
        expected = (
            datetime.now(timezone.utc).date() - timedelta(days=2)
        ).isoformat()
        self.assertIsNone(job["date_posted"])
        self.assertEqual(job["date_posted_fallback"], expected)

    def test_exact_date_wins_over_relative_string(self):
        html = self._page(
            date_posted_snippet='{"datePosted":"2026-08-04"}<span>Posted 2 Days Ago</span>'
        )
        with mock.patch.object(sb, "fetch_html", return_value=html):
            job = sb.parse_job_page("https://builtin.com/job/x/1", "data engineer")
        self.assertEqual(job["date_posted"], "2026-08-04")
        self.assertIsNone(job["date_posted_fallback"])

    def test_apply_url_field_accepted_when_how_to_apply_missing(self):
        html = self._page(
            date_posted_snippet="",
            apply_field='"howToApply":"","applyUrl":"https://jobs.lever.co/acme/abc"',
        )
        with mock.patch.object(sb, "fetch_html", return_value=html):
            job = sb.parse_job_page("https://builtin.com/job/x/1", "data engineer")
        self.assertIsNotNone(job)
        self.assertEqual(job["job_url_direct"], "https://jobs.lever.co/acme/abc")

    def test_apply_redirect_resolved_via_company_ats_title_match(self):
        html = self._page(
            date_posted_snippet="",
            apply_field=(
                '"howToApply":"",'
                '"applyUrl":"/job/x/1?handler=ApplyRedirect"'
            ),
        )
        with (
            mock.patch.object(sb, "fetch_html", return_value=html),
            mock.patch.object(
                sb,
                "resolve_external_apply_url",
                return_value="https://boards.greenhouse.io/acme/jobs/99",
            ) as resolve,
        ):
            job = sb.parse_job_page("https://builtin.com/job/x/1", "data engineer")
        self.assertIsNotNone(job)
        self.assertEqual(
            job["job_url_direct"], "https://boards.greenhouse.io/acme/jobs/99"
        )
        resolve.assert_called_once()
        self.assertEqual(
            resolve.call_args.kwargs["embedded_apply"],
            "/job/x/1?handler=ApplyRedirect",
        )

    def test_unresolved_apply_redirect_drops_job(self):
        html = self._page(
            date_posted_snippet="",
            apply_field='"howToApply":"","applyUrl":"/job/x/1?handler=ApplyRedirect"',
        )
        with (
            mock.patch.object(sb, "fetch_html", return_value=html),
            mock.patch.object(sb, "resolve_external_apply_url", return_value=None),
        ):
            job = sb.parse_job_page("https://builtin.com/job/x/1", "data engineer")
        self.assertIsNone(job)


class ResolveExternalApplyTests(unittest.TestCase):
    def test_legacy_absolute_how_to_apply(self):
        url = sb.resolve_external_apply_url(
            title="X",
            html='<a href="/company/acme">c</a>',
            embedded_apply="https://boards.greenhouse.io/acme/jobs/1",
        )
        self.assertEqual(url, "https://boards.greenhouse.io/acme/jobs/1")

    def test_greenhouse_title_match(self):
        html = '<a href="/company/nextdoor">Nextdoor</a>'
        with (
            mock.patch.object(
                sb,
                "fetch_company_ats_details",
                return_value={"atsType": "greenhouse", "atsUrl": "nextdoor"},
            ),
            mock.patch.object(
                sb,
                "_load_greenhouse_titles",
                return_value={
                    sb.normalize_title_key("Data Scientist - Ads Marketplace"): (
                        "https://about.nextdoor.com/careers-list/?gh_jid=1"
                    ),
                },
            ),
        ):
            url = sb.resolve_external_apply_url(
                title="Data Scientist - Ads Marketplace",
                html=html,
                embedded_apply="/job/x/1?handler=ApplyRedirect",
            )
        self.assertEqual(url, "https://about.nextdoor.com/careers-list/?gh_jid=1")

    def test_aspentech_xml_title_match_unwraps_doubleclick(self):
        html = '<a href="/company/optum">Optum</a>'
        feed_map = {
            sb.normalize_title_key("Data Scientist, Applied Analytics"): (
                "https://careers.example.com/job/1"
            ),
        }
        with (
            mock.patch.object(
                sb,
                "fetch_company_ats_details",
                return_value={
                    "atsType": "aspentech",
                    "atsUrl": "https://account.webspidermount.com/download/post/abc/",
                },
            ),
            mock.patch.object(sb, "_load_aspentech_xml_titles", return_value=feed_map),
        ):
            url = sb.resolve_external_apply_url(
                title="Data Scientist, Applied Analytics",
                html=html,
                embedded_apply="/job/x/1?handler=ApplyRedirect",
            )
        self.assertEqual(url, "https://careers.example.com/job/1")


class ExtractCompanyAliasTests(unittest.TestCase):
    def test_skips_faq_subpaths(self):
        html = (
            '<a href="/company/nextdoor/faq/culture">faq</a>'
            '<a href="/company/nextdoor">main</a>'
        )
        # First plain alias wins when present; FAQ paths are ignored.
        self.assertEqual(sb.extract_company_alias(html), "nextdoor")



class ExtractDatePostedTests(unittest.TestCase):
    def _days_ago(self, n: int) -> str:
        return (datetime.now(timezone.utc).date() - timedelta(days=n)).isoformat()

    def test_relative_variants(self):
        cases = {
            "Posted Today": 0,
            "Posted Yesterday": 1,
            "Posted 5 Hours Ago": 0,
            "Posted 3 Days Ago": 3,
            "Reposted 2 Weeks Ago": 14,
            "Posted 30+ Days Ago": 30,
        }
        for text, days in cases.items():
            with self.subTest(text=text):
                exact, approx = sb.extract_date_posted(f"<span>{text}</span>")
                self.assertIsNone(exact)
                self.assertEqual(approx, self._days_ago(days))

    def test_no_date_anywhere(self):
        self.assertEqual(sb.extract_date_posted("<html>nothing</html>"), (None, None))


class SearchCollectStatusTests(unittest.TestCase):
    def test_empty_urls_are_failed_not_hash_skip(self):
        self.assertEqual(sb.search_collect_status({}, None), "failed")
        self.assertEqual(sb.search_collect_status({}, "abc"), "failed")

    def test_new_urls_are_ok(self):
        urls = {f"{sb.BASE}/job/a/1": "data scientist"}
        self.assertEqual(sb.search_collect_status(urls, None), "ok")
        self.assertEqual(sb.search_collect_status(urls, "not-the-fp"), "ok")


class EmptySearchMainTests(unittest.TestCase):
    def test_main_empty_search_exits_2_skips_detail_crawl(self):
        import tempfile

        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "builtin.json"
            argv = ["scrape_builtin.py", "--out", str(out), "--terms", "data scientist"]
            with (
                mock.patch.object(sb, "collect_job_urls", return_value={}),
                mock.patch.object(sb, "parse_job_page") as parse,
                mock.patch.object(sys, "argv", argv),
                mock.patch.object(sb, "log"),
            ):
                with self.assertRaises(SystemExit) as ctx:
                    sb.main()
            self.assertEqual(ctx.exception.code, 2)
            parse.assert_not_called()
            self.assertEqual(out.read_text(encoding="utf-8").strip(), "[]")

    def test_hash_skip_suppressed_when_listing_empty(self):
        import tempfile

        urls = {f"{sb.BASE}/job/a/1": "data scientist"}
        fp = sb.search_url_fingerprint(urls)
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "builtin.json"
            out.write_text("[]\n", encoding="utf-8")
            argv = [
                "scrape_builtin.py",
                "--out", str(out),
                "--terms", "data scientist",
                "--prev-fingerprint", fp,
            ]
            with (
                mock.patch.object(sb, "collect_job_urls", return_value=urls),
                mock.patch.object(
                    sb,
                    "parse_job_page",
                    return_value={
                        "title": "A",
                        "company": "Acme",
                        "site": "builtin",
                        "job_url": f"{sb.BASE}/job/a/1",
                        "job_url_direct": "https://boards.greenhouse.io/acme/1",
                        "description": "Role text",
                        "date_posted": None,
                        "date_posted_fallback": None,
                        "job_type": "fulltime",
                        "location": None,
                        "search_term": "data scientist",
                    },
                ) as parse,
                mock.patch.object(sb, "adaptive_sleep"),
                mock.patch.object(sys, "argv", argv),
                mock.patch.object(sb, "log"),
            ):
                sb.main()
            parse.assert_called()
            rows = json.loads(out.read_text(encoding="utf-8"))
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["job_url_direct"], "https://boards.greenhouse.io/acme/1")


if __name__ == "__main__":
    unittest.main()
