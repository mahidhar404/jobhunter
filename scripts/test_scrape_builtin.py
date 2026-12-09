#!/usr/bin/env python3
"""Unit tests for scrape_builtin consecutive-empty early-stop (mocked HTTP)."""
from __future__ import annotations

import sys
import json
import tempfile
import time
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
        self.assertEqual(sb.DEFAULT_DAYS_SINCE_UPDATED, 30)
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
        self.assertEqual(job["date_posted"], "2026-08-04T09:00:00Z")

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

    def test_date_only_exact_keeps_relative_hours_fallback(self):
        html = self._page(
            date_posted_snippet='{"datePosted":"2026-09-17"}<span>Posted 3 Hours Ago</span>'
        )
        with mock.patch.object(sb, "fetch_html", return_value=html):
            with mock.patch.object(
                sb,
                "extract_date_posted",
                return_value=("2026-09-17", "2026-09-17T15:00:00Z"),
            ):
                job = sb.parse_job_page("https://builtin.com/job/x/1", "data engineer")
        self.assertEqual(job["date_posted"], "2026-09-17")
        self.assertEqual(job["date_posted_fallback"], "2026-09-17T15:00:00Z")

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

    def test_unresolved_apply_redirect_stays_ingestible(self):
        html = self._page(
            date_posted_snippet="",
            apply_field='"howToApply":"","applyUrl":"/job/x/1?handler=ApplyRedirect"',
        )
        with (
            mock.patch.object(sb, "fetch_html", return_value=html),
            mock.patch.object(sb, "resolve_external_apply_url", return_value=None),
        ):
            job = sb.parse_job_page("https://builtin.com/job/x/1", "data engineer")
        self.assertIsNotNone(job)
        self.assertTrue(job.get("unresolved_apply_url"))
        self.assertEqual(job.get("apply_resolve_reason"), "builtin_apply_unresolved")
        self.assertEqual(job["job_url"], "https://builtin.com/job/x/1")
        self.assertNotIn("ApplyRedirect", job.get("job_url_direct") or "")
        self.assertNotIn("apply_kind", job)

    def test_easy_apply_is_kept_and_tagged(self):
        html = self._page(date_posted_snippet="").replace(
            '"isEasyApply":false', '"isEasyApply":true'
        )
        with mock.patch.object(sb, "fetch_html", return_value=html):
            job = sb.parse_job_page("https://builtin.com/job/x/1", "data engineer")
        self.assertIsNotNone(job)
        self.assertTrue(job.get("easy_apply"))
        self.assertEqual(job.get("apply_kind"), "easy_apply")
        self.assertEqual(job["job_url"], "https://builtin.com/job/x/1")

    def test_external_apply_is_tagged_direct(self):
        html = self._page(date_posted_snippet="")
        with mock.patch.object(sb, "fetch_html", return_value=html):
            job = sb.parse_job_page("https://builtin.com/job/x/1", "data engineer")
        self.assertEqual(job.get("apply_kind"), "direct")
        self.assertFalse(job.get("easy_apply"))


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

    def test_icims_public_title_match(self):
        html = '<a href="/company/healthedge">HealthEdge</a>'
        feed_map = {
            sb.normalize_title_key("Machine Learning Engineer"): (
                "https://careers-healthedge.icims.com/jobs/8601/machine-learning-engineer/job"
            ),
        }
        with (
            mock.patch.object(
                sb,
                "fetch_company_ats_details",
                return_value={"atsType": "icims_public", "atsUrl": "careers-healthedge"},
            ),
            mock.patch.object(sb, "_load_icims_titles", return_value=feed_map) as load,
        ):
            url = sb.resolve_external_apply_url(
                title="Machine Learning Engineer",
                html=html,
                embedded_apply="/job/x/1?handler=ApplyRedirect",
            )
        self.assertEqual(
            url,
            "https://careers-healthedge.icims.com/jobs/8601/machine-learning-engineer/job",
        )
        load.assert_called_once_with("careers-healthedge", "Machine Learning Engineer")

    def test_icims_portal_base_and_title_normalize(self):
        self.assertEqual(
            sb._icims_portal_base("careers-healthedge"),
            "https://careers-healthedge.icims.com",
        )
        self.assertEqual(
            sb._normalize_icims_job_title("8601 - Machine Learning Engineer"),
            "Machine Learning Engineer",
        )

    def test_load_icims_titles_parses_search_html(self):
        sample = (
            '<a href="https://careers-healthedge.icims.com/jobs/8601/'
            'machine-learning-engineer/job?in_iframe=1" '
            'title="8601 - Machine Learning Engineer">x</a>'
        )

        class _Resp:
            def read(self):
                return sample.encode("utf-8")

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        with mock.patch.object(sb, "urlopen", return_value=_Resp()):
            mapping = sb._load_icims_titles(
                "careers-healthedge", "Machine Learning Engineer"
            )
        self.assertEqual(
            mapping.get(sb.normalize_title_key("Machine Learning Engineer")),
            "https://careers-healthedge.icims.com/jobs/8601/machine-learning-engineer/job",
        )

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
        from datetime import datetime, timedelta, timezone

        now = datetime(2026, 9, 17, 18, 0, 0, tzinfo=timezone.utc)
        day_cases = {
            "Posted Today": 0,
            "Posted Yesterday": 1,
            "Posted 3 Days Ago": 3,
            "Reposted 2 Weeks Ago": 14,
            "Posted 30+ Days Ago": 30,
        }
        for text, days in day_cases.items():
            with self.subTest(text=text):
                exact, approx = sb.extract_date_posted(f"<span>{text}</span>", now=now)
                self.assertIsNone(exact)
                self.assertEqual(approx, (now.date() - timedelta(days=days)).isoformat())

        exact, approx = sb.extract_date_posted("<span>Posted 5 Hours Ago</span>", now=now)
        self.assertIsNone(exact)
        self.assertEqual(approx, "2026-09-17T13:00:00Z")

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
            fp_out = Path(td) / "builtin_search_fp.json"
            argv = [
                "scrape_builtin.py",
                "--out", str(out),
                "--terms", "data scientist",
                "--prev-fingerprint", fp,
                "--search-fp-out", str(fp_out),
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
            done = sb.read_detail_done_record(fp_out)
            self.assertEqual(done["search_fingerprint"], fp)
            self.assertEqual(done["listing_count"], 1)

    def test_hash_skip_keeps_empty_when_detail_already_exhausted(self):
        """No empty-detail thrash: second pass with same FP skips detail."""
        import tempfile

        urls = {f"{sb.BASE}/job/a/1": "data scientist"}
        fp = sb.search_url_fingerprint(urls)
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "builtin.json"
            out.write_text("[]\n", encoding="utf-8")
            fp_out = Path(td) / "builtin_search_fp.json"
            sb.write_detail_done_fp(fp, listing_count=0, search_fp_out=fp_out)
            argv = [
                "scrape_builtin.py",
                "--out", str(out),
                "--terms", "data scientist",
                "--prev-fingerprint", fp,
                "--search-fp-out", str(fp_out),
            ]
            with (
                mock.patch.object(sb, "collect_job_urls", return_value=urls),
                mock.patch.object(sb, "parse_job_page") as parse,
                mock.patch.object(sys, "argv", argv),
                mock.patch.object(sb, "log"),
            ):
                sb.main()
            parse.assert_not_called()
            self.assertEqual(out.read_text(encoding="utf-8").strip(), "[]")


class BuiltinBlockerTests(unittest.TestCase):
    def test_login_wall_detected(self):
        html = "<html><title>Sign in to continue</title><body>Log in to apply</body></html>"
        self.assertEqual(sb.looks_like_builtin_blocker(html), "login_wall")

    def test_challenge_detected(self):
        html = "<html><title>Just a moment...</title><div>checking your browser</div></html>"
        self.assertEqual(sb.looks_like_builtin_blocker(html), "challenge")

    def test_normal_job_page_not_blocker(self):
        html = '<html><body>Builtin.jobPostInit({"job":{"title":"X"}})</body></html>'
        self.assertIsNone(sb.looks_like_builtin_blocker(html))

    def test_parse_job_raises_on_login_wall(self):
        html = "<html><title>Sign in to continue</title>Log in to apply</html>"
        with mock.patch.object(sb, "fetch_html", return_value=html):
            with self.assertRaises(RuntimeError) as ctx:
                sb.parse_job_page("https://builtin.com/job/x/1", "data engineer")
        self.assertIn("builtin_blocker:login_wall", str(ctx.exception))


class DetailRetryTests(unittest.TestCase):
    def setUp(self):
        sb._exhausted_429_hits = 0
        sb._abort_on_429 = False

    def tearDown(self):
        sb._exhausted_429_hits = 0
        sb._abort_on_429 = False

    def test_due_urls_respect_backoff_and_cap(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "retry.json"
            urls = [f"https://builtin.com/job/a/{i}" for i in range(3)]
            with mock.patch.object(sb, "detail_retry_path", return_value=path):
                sb.save_detail_retry(urls, now=1_000.0)
                self.assertEqual(
                    sb.due_detail_retry_urls(now=1_000.0 + sb.DETAIL_RETRY_BACKOFF_S - 1),
                    [],
                )
                got = sb.due_detail_retry_urls(
                    now=1_000.0 + sb.DETAIL_RETRY_BACKOFF_S,
                    limit=2,
                )
            self.assertEqual(got, urls[:2])

    def test_429_abort_keeps_parsed_listings_and_queues_the_rest(self):
        import tempfile

        urls = {
            f"{sb.BASE}/job/a/{i}": "ai engineer" for i in range(3)
        }

        def parse(url, _term):
            if url.endswith("/0"):
                return {
                    "title": "Data Analyst",
                    "company": "Acme",
                    "site": "builtin",
                    "job_url": url,
                    "job_url_direct": "https://example.com/apply/0",
                    "description": "Role text",
                }
            sb._exhausted_429_hits = sb.MAX_EXHAUSTED_429_PER_RUN
            sb._abort_on_429 = True
            return None

        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "builtin.json"
            retry = Path(td) / "builtin_detail_retry.json"
            fp_out = Path(td) / "fp.json"
            argv = [
                "scrape_builtin.py",
                "--out", str(out),
                "--terms", "ai engineer",
                "--search-fp-out", str(fp_out),
            ]
            with (
                mock.patch.object(sb, "collect_job_urls", return_value=urls),
                mock.patch.object(sb, "parse_job_page", side_effect=parse),
                mock.patch.object(sb, "load_persisted_pacing"),
                mock.patch.object(sb, "save_persisted_pacing"),
                mock.patch.object(sb, "detail_retry_path", return_value=retry),
                mock.patch.object(sys, "argv", argv),
                mock.patch("poll_log.emit_metrics"),
            ):
                sb.main()
            rows = json.loads(out.read_text(encoding="utf-8"))
            self.assertEqual([r["job_url"] for r in rows], [f"{sb.BASE}/job/a/0"])
            queued = json.loads(retry.read_text(encoding="utf-8"))
            self.assertEqual(
                queued["urls"],
                [f"{sb.BASE}/job/a/1", f"{sb.BASE}/job/a/2"],
            )
            self.assertEqual(queued["reason"], "http_429")
            self.assertGreater(queued["not_before"], time.time())

    def test_hash_skip_still_drains_due_429_retries(self):
        import tempfile

        kept = f"{sb.BASE}/job/a/1"
        retry_url = f"{sb.BASE}/job/retry/9"
        urls = {kept: "machine learning engineer"}
        fp = sb.search_url_fingerprint(urls)
        seen = []

        def parse(url, _term):
            seen.append(url)
            return {
                "title": "Machine Learning Engineer",
                "company": "Comcast",
                "site": "builtin",
                "job_url": url,
                "job_url_direct": "https://jobs.comcast.com/job/ml",
                "description": "Role text",
            }

        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "builtin.json"
            out.write_text(json.dumps([{"job_url": kept, "title": "kept"}]), encoding="utf-8")
            retry = Path(td) / "builtin_detail_retry.json"
            fp_out = Path(td) / "fp.json"
            argv = [
                "scrape_builtin.py",
                "--out", str(out),
                "--terms", "machine learning engineer",
                "--prev-fingerprint", fp,
                "--search-fp-out", str(fp_out),
            ]
            with (
                mock.patch.object(sb, "collect_job_urls", return_value=urls),
                mock.patch.object(sb, "parse_job_page", side_effect=parse),
                mock.patch.object(sb, "load_persisted_pacing"),
                mock.patch.object(sb, "save_persisted_pacing"),
                mock.patch.object(sb, "detail_retry_path", return_value=retry),
                mock.patch.object(sys, "argv", argv),
                mock.patch("poll_log.emit_metrics"),
            ):
                sb.save_detail_retry([retry_url], now=0.0)
                sb.main()
            self.assertEqual(seen, [retry_url])
            rows = json.loads(out.read_text(encoding="utf-8"))
            self.assertIn(retry_url, [r["job_url"] for r in rows])
            self.assertFalse(retry.exists())


if __name__ == "__main__":
    unittest.main()
