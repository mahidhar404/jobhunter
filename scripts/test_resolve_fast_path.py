"""Success-path Resolve & Fetch must not add waits after the HTTP body has the data."""

from __future__ import annotations

import sys
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import adzuna_auto_enrich as aae  # noqa: E402
import linkedin_resolve_apply as lra  # noqa: E402


_JD = (
    "About the role\n"
    + ("Build production data pipelines with Python, SQL, and Airflow. " * 20)
)


class AdzunaHtmlAlreadyHasApplyTests(unittest.TestCase):
    def test_one_get_then_stop(self) -> None:
        details = "https://www.adzuna.com/details/1"
        dest = "https://boards.greenhouse.io/acme/jobs/42"
        html = f"""
        <html><head>
        <script type="application/ld+json">
        {{"@type":"JobPosting","description":"<p>{_JD}</p>"}}
        </script></head><body>
        <a href="{dest}" data-js="apply">Apply</a>
        </body></html>
        """
        calls: list[str] = []

        def fetch(url: str):
            calls.append(url)
            return details, html

        t0 = time.perf_counter()
        listing = aae.extract_adzuna_listing(
            {
                "id": "az-fast",
                "company": "Acme",
                "title": "Data Engineer",
                "source": "adzuna",
                "apply_url": details,
                "job_url": details,
            },
            allow_playwright=True,
            board_search_fn=lambda *_a: (_ for _ in ()).throw(
                AssertionError("board search after HTML hit")
            ),
            fetch_follow_fn=fetch,
            playwright_unwrap_fn=lambda *_a, **_k: (_ for _ in ()).throw(
                AssertionError("playwright after HTML hit")
            ),
        )
        elapsed = time.perf_counter() - t0
        self.assertEqual(listing.get("apply_url"), dest)
        self.assertEqual(calls, [details])
        self.assertLess(elapsed, 0.5)
        self.assertGreater(len(listing.get("jd_text") or ""), 200)


class LinkedInGuestAlreadyHasBothTests(unittest.TestCase):
    def test_guest_html_does_not_fetch_again(self) -> None:
        url = "https://www.linkedin.com/jobs/view/1234567890"
        html = (
            "<html><body><div class='description'>"
            + _JD
            + "</div>"
            f'<a href="https://boards.greenhouse.io/acme/jobs/9">Apply</a>'
            "</body></html>"
        )

        def boom(*_a, **_k):
            raise AssertionError("auth/CDP fetch after guest HTML already had the link")

        t0 = time.perf_counter()
        with mock.patch.object(
            lra, "_http_fetch_linkedin_guest", return_value={"ok": True, "html": html}
        ), mock.patch.object(lra, "http_fetch_linkedin_job", side_effect=boom), mock.patch.object(
            lra, "profile_session_ready", return_value=False
        ), mock.patch.object(
            lra, "extract_linkedin_job_description", return_value=_JD
        ):
            listing = lra.extract_linkedin_listing(url, allow_cdp=False, prefer_http=True)
        elapsed = time.perf_counter() - t0
        self.assertEqual(
            listing.get("apply_url"), "https://boards.greenhouse.io/acme/jobs/9"
        )
        self.assertGreater(len(listing.get("jd_text") or ""), 200)
        self.assertLess(elapsed, 0.5)


class AlreadyCompleteSkipsNetworkTests(unittest.TestCase):
    def test_run_enrich_returns_without_extract(self) -> None:
        from jobhunter import tasks

        snap = {
            "id": "done-1",
            "apply_url": "https://boards.greenhouse.io/acme/jobs/1",
            "job_url": "https://boards.greenhouse.io/acme/jobs/1",
            "job_description": _JD,
            "jd_incomplete": False,
        }
        with mock.patch.object(tasks, "_read_job", return_value=dict(snap)), mock.patch(
            "linkedin_resolve_apply.extract_linkedin_listing",
            side_effect=AssertionError("listing extract"),
        ), mock.patch(
            "adzuna_auto_enrich.extract_adzuna_listing",
            side_effect=AssertionError("adzuna extract"),
        ), mock.patch.object(tasks, "run_resolve", side_effect=AssertionError("resolve")), mock.patch.object(
            tasks, "run_fetch_jd", side_effect=AssertionError("fetch")
        ), mock.patch("backfill_missing_jds.needs_jd", return_value=False), mock.patch.object(
            tasks, "job_needs_enrich_resolve", return_value=False
        ):
            t0 = time.perf_counter()
            code, body = tasks.run_enrich("done-1", {"force": False})
            elapsed = time.perf_counter() - t0
        self.assertEqual(code, 200)
        self.assertIn("already", (body.get("message") or "").lower())
        self.assertLess(elapsed, 0.5)


if __name__ == "__main__":
    unittest.main()
