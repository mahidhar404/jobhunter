#!/usr/bin/env python3
"""Unit tests for authenticated LinkedIn → offsite apply URL capture.

No real LinkedIn, no live browser, no applicant PII. Browser I/O is mocked.

Run:
  python3 scripts/test_linkedin_resolve_apply.py
"""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))

import linkedin_resolve_apply as lra  # noqa: E402
import linkedin_resolve_profile as lrp  # noqa: E402


LINKEDIN_JOB = "https://www.linkedin.com/jobs/view/4452248501"
GREENHOUSE = "https://boards.greenhouse.io/acme/jobs/12345"
LEVER = "https://jobs.lever.co/acme/aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"


class TestUrlHelpers(unittest.TestCase):
    def test_is_linkedin_job_url(self):
        self.assertTrue(lra.is_linkedin_job_url(LINKEDIN_JOB))
        self.assertTrue(lra.is_linkedin_job_url("https://linkedin.com/jobs/view/1/"))
        self.assertFalse(lra.is_linkedin_job_url(GREENHOUSE))
        self.assertFalse(lra.is_linkedin_job_url("https://www.indeed.com/viewjob?jk=1"))

    def test_is_acceptable_offsite_apply(self):
        self.assertTrue(lra.is_acceptable_offsite_apply(GREENHOUSE))
        self.assertTrue(lra.is_acceptable_offsite_apply(LEVER))
        self.assertTrue(
            lra.is_acceptable_offsite_apply("https://careers.acme.com/jobs/ml-engineer")
        )
        self.assertFalse(lra.is_acceptable_offsite_apply(LINKEDIN_JOB))
        # Apply hop may land on Dice / Indeed / Jooble — keep as apply_url.
        self.assertTrue(lra.is_acceptable_offsite_apply("https://www.indeed.com/viewjob?jk=1"))
        self.assertTrue(lra.is_acceptable_offsite_apply("https://www.dice.com/job-detail/abc"))
        self.assertTrue(lra.is_acceptable_offsite_apply("https://jooble.org/desc/123"))
        # Workday/iCIMS: valid apply_url (store link); JD fetch remains gated.
        self.assertTrue(
            lra.is_acceptable_offsite_apply(
                "https://acme.wd5.myworkdayjobs.com/en-US/careers/job/x"
            )
        )

    def test_page_signals_captcha(self):
        self.assertTrue(lra.page_looks_like_captcha("Please complete the captcha to continue"))
        self.assertTrue(lra.page_looks_like_captcha("hCaptcha challenge iframe"))
        self.assertFalse(lra.page_looks_like_captcha("Apply on company website"))

    def test_page_signals_signin(self):
        self.assertTrue(
            lra.page_looks_like_signin_wall(
                "Sign in to view jobs", "https://www.linkedin.com/login"
            )
        )
        self.assertTrue(
            lra.page_looks_like_signin_wall(
                "", "https://www.linkedin.com/checkpoint/lg/login"
            )
        )
        self.assertFalse(lra.page_looks_like_signin_wall("Senior ML Engineer", LINKEDIN_JOB))

    def test_classify_apply_button(self):
        self.assertEqual(lra.classify_apply_control("Easy Apply"), "easy_apply")
        self.assertEqual(lra.classify_apply_control("Apply"), "external_or_unknown")
        self.assertEqual(lra.classify_apply_control("Apply on company website"), "external")
        self.assertEqual(lra.classify_apply_control("Continue to application"), "external")


class TestApplyHrefExtraction(unittest.TestCase):
    def test_direct_external_anchor(self):
        html = (
            '<div class="jobs-apply-button">'
            f'<a href="{GREENHOUSE}">Apply on company website</a>'
            "</div>"
        )
        cands = lra.extract_apply_href_candidates_from_html(html)
        self.assertEqual(lra.pick_offsite_apply_href(cands), GREENHOUSE)

    def test_nested_anchor_under_button(self):
        html = (
            "<button aria-label=\"Apply\">"
            f'<a href="{LEVER}">Apply</a>'
            "</button>"
        )
        self.assertEqual(
            lra.pick_offsite_apply_href(lra.extract_apply_href_candidates_from_html(html)),
            LEVER,
        )

    def test_data_url_attribute(self):
        html = (
            f'<button data-url="{GREENHOUSE}" data-control-name="jobdetails_topcard_inapply">'
            "Apply on company website</button>"
        )
        self.assertEqual(
            lra.pick_offsite_apply_href(lra.extract_apply_href_candidates_from_html(html)),
            GREENHOUSE,
        )

    def test_linkedin_href_and_js_void_ignored(self):
        html = (
            f'<a href="{LINKEDIN_JOB}">Apply</a>'
            '<a href="javascript:void(0)">Apply on company website</a>'
            '<button data-control-name="easy_apply_button">Easy Apply</button>'
        )
        self.assertIsNone(
            lra.pick_offsite_apply_href(lra.extract_apply_href_candidates_from_html(html))
        )
        self.assertTrue(lra.is_useless_apply_href(LINKEDIN_JOB))
        self.assertTrue(lra.is_useless_apply_href("javascript:void(0)"))

    def test_unwrap_linkedin_redirect_query(self):
        wrapped = (
            "https://www.linkedin.com/redir/redirect?"
            f"url={GREENHOUSE.replace(':', '%3A').replace('/', '%2F')}&urlhash=x"
        )
        # parse_qs will unquote; helper should return greenhouse
        self.assertEqual(lra.unwrap_linkedin_redirect_url(wrapped), GREENHOUSE)
        self.assertEqual(
            lra.pick_offsite_apply_href([{"label": "Apply", "href": wrapped}]),
            GREENHOUSE,
        )

    def test_unwrap_linkedin_safety_go(self):
        """Live LinkedIn offsite Apply uses /safety/go/?url=…"""
        dest = "https://careers.activision.com/job/ACPUUSR027920EXTERNAL/Analytics-Engineer"
        from urllib.parse import quote

        wrapped = (
            "https://www.linkedin.com/safety/go/?url="
            + quote(dest, safe="")
            + "&urlhash=v_KC&isSdui=true"
        )
        self.assertEqual(lra.unwrap_linkedin_redirect_url(wrapped), dest)
        picked = lra.pick_offsite_apply_href(
            [{"label": "Apply", "href": wrapped, "source": "href"}]
        )
        self.assertTrue(picked)
        self.assertIn("careers.activision.com", picked)
        self.assertNotIn("linkedin.com", picked)

    def test_embedded_company_apply_url_json(self):
        html = (
            '<code style="display:none">'
            f'{{"companyApplyUrl":"{GREENHOUSE}","easyApply":false}}'
            "</code>"
        )
        self.assertEqual(
            lra.pick_offsite_apply_href(lra.extract_apply_href_candidates_from_html(html)),
            GREENHOUSE,
        )

    def test_workday_href_is_picked(self):
        wd = "https://acme.wd5.myworkdayjobs.com/en-US/careers/job/x"
        html = f'<a href="{wd}">Apply on company website</a>'
        picked = lra.pick_offsite_apply_href(lra.extract_apply_href_candidates_from_html(html))
        self.assertEqual(picked, lra.normalize_url(wd) or wd.lower())

    def test_offsite_apply_url_json_extracted(self):
        wd = "https://umb.wd1.myworkdayjobs.com/UMBExternal/job/Kansas-City-MO/AI-Cloud-Data-Scientist_R-9399"
        html = (
            '<script type="application/json">'
            f'{{"offsiteApplyUrl":"{wd}","applicantTrackingSystemName":"Workday"}}'
            "</script>"
        )
        self.assertIn(wd, lra.extract_embedded_apply_urls(html))
        picked = lra.pick_offsite_apply_href(lra.extract_apply_href_candidates_from_html(html))
        self.assertEqual(picked, lra.normalize_url(wd) or wd.lower())

    def test_decide_prefers_href_over_click(self):
        out = lra.decide_from_snapshot(
            job_url=LINKEDIN_JOB,
            current_url=LINKEDIN_JOB,
            page_text="Apply on company website",
            apply_labels=["Apply on company website"],
            profile_ready=True,
            apply_href_candidates=[{"label": "Apply on company website", "href": GREENHOUSE}],
        )
        self.assertEqual(out["reason"], "linkedin_apply_href")
        self.assertEqual(out["url"], GREENHOUSE)
        self.assertEqual(out["confidence"], "high")
        self.assertNotIn("action", out)

    def test_resolve_uses_href_without_click(self):
        calls = {"n": 0}

        def session_fn(job_url, profile_dir, *, click_label=None):
            calls["n"] += 1
            if click_label:
                raise AssertionError("click should not run when href is offsite")
            return {
                "current_url": LINKEDIN_JOB,
                "page_text": "Apply on company website",
                "apply_labels": ["Apply on company website"],
                "apply_href_candidates": [
                    {"label": "Apply on company website", "href": GREENHOUSE}
                ],
            }

        result = lra.resolve_linkedin_apply_url(
            LINKEDIN_JOB,
            profile_dir=Path("/tmp/fake-li-profile"),
            profile_ready=True,
            session_fn=session_fn,
            prefer_http=False,
        )
        self.assertEqual(result["reason"], "linkedin_apply_href")
        self.assertEqual(result["url"], GREENHOUSE)
        self.assertEqual(calls["n"], 1)


class TestHttpCookieFastPath(unittest.TestCase):
    """Cookie + HTTP HTML parse — no Playwright / no live LinkedIn."""

    def test_decide_from_http_html_safety_go(self):
        from urllib.parse import quote

        dest = GREENHOUSE
        wrapped = (
            "https://www.linkedin.com/safety/go/?url="
            + quote(dest, safe="")
            + "&urlhash=abc"
        )
        html = (
            f"<html><title>ML Engineer | Acme | LinkedIn</title><body>"
            f'<a href="{wrapped}">Apply on company website</a>'
            f'<!-- recaptcha script src should not block href parse -->'
            f"</body></html>"
        )
        out = lra.decide_from_http_html(job_url=LINKEDIN_JOB, html=html, final_url=LINKEDIN_JOB)
        self.assertEqual(out.get("confidence"), "high")
        self.assertEqual(out.get("reason"), "linkedin_apply_href")
        self.assertEqual(out.get("url"), GREENHOUSE)
        self.assertEqual(out.get("method"), "linkedin_http")
        self.assertFalse(out.get("captcha"))

    def test_decide_from_http_html_extracts_date_posted(self):
        html = (
            "<html><body>"
            f'<a href="{GREENHOUSE}">Apply on company website</a>'
            '<script type="application/ld+json">'
            '{"@type":"JobPosting","datePosted":"2026-08-12"}'
            "</script>"
            "</body></html>"
        )
        out = lra.decide_from_http_html(job_url=LINKEDIN_JOB, html=html, final_url=LINKEDIN_JOB)
        self.assertEqual(out.get("date_posted"), "2026-08-12")
        self.assertEqual(out.get("date_posted_source"), "linkedin_http")
        self.assertNotIn("date_posted_fallback", out)

    def test_decide_from_http_html_relative_posted_fallback(self):
        html = (
            "<html><body>"
            f'<a href="{GREENHOUSE}">Apply on company website</a>'
            "<span>Reposted 3 Days Ago</span>"
            "</body></html>"
        )
        out = lra.decide_from_http_html(job_url=LINKEDIN_JOB, html=html, final_url=LINKEDIN_JOB)
        self.assertNotIn("date_posted", out)
        self.assertRegex(str(out.get("date_posted_fallback") or ""), r"^\d{4}-\d{2}-\d{2}$")
        self.assertEqual(out.get("date_posted_source"), "linkedin_http")

    def test_decide_from_http_html_relative_hours_iso(self):
        html = (
            "<html><body>"
            f'<a href="{GREENHOUSE}">Apply on company website</a>'
            "<span>Posted 2 hours ago</span>"
            "</body></html>"
        )
        out = lra.decide_from_http_html(job_url=LINKEDIN_JOB, html=html, final_url=LINKEDIN_JOB)
        self.assertNotIn("date_posted", out)
        fb = str(out.get("date_posted_fallback") or "")
        self.assertRegex(fb, r"^\d{4}-\d{2}-\d{2}T")
        self.assertEqual(out.get("date_posted_source"), "linkedin_http")

    def test_decide_from_http_html_easy_apply_only(self):
        html = (
            "<html><body>"
            '<button data-control-name="easy_apply_button">Easy Apply</button>'
            "</body></html>"
        )
        out = lra.decide_from_http_html(job_url=LINKEDIN_JOB, html=html, final_url=LINKEDIN_JOB)
        self.assertEqual(out.get("reason"), "easy_apply")
        self.assertEqual(out.get("method"), "linkedin_http")
        self.assertIsNone(out.get("url"))

    def test_decide_from_http_html_authwall(self):
        html = "<html><body>Sign in to LinkedIn Join now email password</body></html>"
        out = lra.decide_from_http_html(
            job_url=LINKEDIN_JOB,
            html=html,
            final_url="https://www.linkedin.com/authwall",
        )
        self.assertEqual(out.get("reason"), "not_logged_in")

    def test_resolve_prefers_http_over_browser(self):
        """Happy path: HTTP parse wins; session_fn / CDP never called."""

        def boom_session(*_a, **_k):
            raise AssertionError("browser session must not run when HTTP succeeds")

        html = (
            f'<a href="{GREENHOUSE}">Apply on company website</a>'
        )
        with patch.object(
            lra,
            "http_fetch_linkedin_job",
            return_value={
                "ok": True,
                "html": html,
                "final_url": LINKEDIN_JOB,
                "status_code": 200,
            },
        ):
            result = lra.resolve_linkedin_apply_url(
                LINKEDIN_JOB,
                profile_dir=Path("/tmp/fake-li-profile"),
                profile_ready=True,
                session_fn=boom_session,
                prefer_http=True,
            )
        self.assertEqual(result.get("url"), GREENHOUSE)
        self.assertEqual(result.get("method"), "linkedin_http")
        self.assertEqual(result.get("reason"), "linkedin_apply_href")

    def test_resolve_falls_back_to_session_when_http_authwall(self):
        calls = {"n": 0}

        def session_fn(job_url, profile_dir, *, click_label=None):
            calls["n"] += 1
            return {
                "current_url": LINKEDIN_JOB,
                "page_text": "Apply on company website",
                "apply_labels": ["Apply on company website"],
                "apply_href_candidates": [
                    {"label": "Apply on company website", "href": LEVER}
                ],
            }

        with patch.object(
            lra,
            "http_fetch_linkedin_job",
            return_value={
                "ok": True,
                "html": "Sign in Join now",
                "final_url": "https://www.linkedin.com/login",
                "status_code": 200,
                "authwall": True,
            },
        ):
            result = lra.resolve_linkedin_apply_url(
                LINKEDIN_JOB,
                profile_dir=Path("/tmp/fake-li-profile"),
                profile_ready=True,
                session_fn=session_fn,
                prefer_http=True,
            )
        self.assertEqual(calls["n"], 1)
        self.assertEqual(result.get("url"), LEVER)

    def test_cookie_loader_returns_li_at_without_logging_value(self):
        """load_linkedin_cookies returns dict; public helpers never print values."""
        import inspect

        src = inspect.getsource(lrp.load_linkedin_cookies)
        self.assertNotIn("print(", src)
        # Structure: name->str mapping; empty when no db (and CDP not providing).
        with tempfile.TemporaryDirectory() as td:
            with patch.object(lrp, "cdp_linkedin_cookies", return_value={}):
                cookies = lrp.load_linkedin_cookies(Path(td))
            self.assertEqual(cookies, {})

    def test_cdp_fallback_skips_networkidle(self):
        import inspect

        src = inspect.getsource(lra.playwright_session_fn)
        self.assertNotIn('"networkidle"', src)
        self.assertNotIn("'networkidle'", src)
        self.assertIn("domcontentloaded", src)

    def test_resolve_concurrency_clamp(self):
        self.assertEqual(lra.clamp_resolve_concurrency(10), 3)
        self.assertEqual(lra.clamp_resolve_concurrency(0), 1)
        self.assertEqual(lra.clamp_resolve_concurrency(2), 2)
        with patch.dict(os.environ, {"LINKEDIN_RESOLVE_CONCURRENCY": "99"}):
            self.assertEqual(lra.resolve_concurrency_from_env(), 3)
        with patch.dict(os.environ, {"LINKEDIN_RESOLVE_CONCURRENCY": "1"}):
            self.assertEqual(lra.resolve_concurrency_from_env(), 1)

    def test_http_concurrency_clamp(self):
        self.assertEqual(lra.clamp_http_concurrency(100), 40)
        self.assertEqual(lra.clamp_http_concurrency(0), 1)
        self.assertEqual(lra.clamp_http_concurrency(20), 20)
        self.assertEqual(lra.clamp_http_concurrency(36), 36)
        self.assertEqual(lra.DEFAULT_HTTP_CONCURRENCY, 36)
        with patch.dict(os.environ, {"LINKEDIN_HTTP_CONCURRENCY": "50"}):
            self.assertEqual(lra.http_concurrency_from_env(), 40)
        with patch.dict(os.environ, {"LINKEDIN_HTTP_CONCURRENCY": "32"}):
            self.assertEqual(lra.http_concurrency_from_env(), 32)
        with patch.dict(os.environ, {"LINKEDIN_HTTP_CONCURRENCY": ""}):
            self.assertEqual(lra.http_concurrency_from_env(), 36)

    def test_http_many_reuses_session_no_cdp(self):
        """Parallel HTTP uses shared session; never touches Playwright."""
        calls = {"session": None, "n": 0}

        def fake_resolve_via_http(url, *, profile_dir=None, cookies=None, session=None, timeout_s=25.0):
            calls["n"] += 1
            if calls["session"] is None:
                calls["session"] = session
            else:
                self.assertIs(session, calls["session"])
            return {
                "confidence": "high",
                "url": GREENHOUSE,
                "reason": "linkedin_apply_href",
                "method": "linkedin_http",
                "needs_cdp": False,
                "score": 1.0,
            }

        with patch.object(lra, "build_linkedin_http_session", return_value=(object(), {"li_at": "x"})), \
             patch.object(lra, "resolve_via_http", side_effect=fake_resolve_via_http), \
             patch.object(lra, "playwright_session_fn") as pw:
            out = lra.resolve_linkedin_http_many(
                [("j1", LINKEDIN_JOB), ("j2", LINKEDIN_JOB)],
                concurrency=4,
            )
        self.assertEqual(len(out), 2)
        self.assertEqual(calls["n"], 2)
        pw.assert_not_called()
        self.assertTrue(all(x.get("url") == GREENHOUSE for x in out))

    def test_resolve_http_high_never_calls_playwright(self):
        with patch.object(
            lra,
            "resolve_via_http",
            return_value={
                "confidence": "high",
                "url": GREENHOUSE,
                "reason": "linkedin_apply_href",
                "method": "linkedin_http",
                "needs_cdp": False,
            },
        ), patch.object(lra, "playwright_session_fn") as pw:
            result = lra.resolve_linkedin_apply_url(
                LINKEDIN_JOB,
                profile_dir=Path("/tmp/fake-li-profile"),
                profile_ready=True,
            )
        self.assertEqual(result.get("url"), GREENHOUSE)
        pw.assert_not_called()

    def test_http_only_skips_cdp_on_needs_cdp(self):
        with patch.object(
            lra,
            "resolve_via_http",
            return_value={
                "confidence": "low",
                "url": None,
                "reason": "http_error",
                "method": "linkedin_http",
                "needs_cdp": True,
                "message": "timeout",
            },
        ), patch.object(lra, "playwright_session_fn") as pw:
            result = lra.resolve_linkedin_apply_url(
                LINKEDIN_JOB,
                profile_dir=Path("/tmp/fake-li-profile"),
                profile_ready=True,
                allow_cdp=False,
            )
        pw.assert_not_called()
        self.assertEqual(result.get("reason"), "http_error")

    def test_allow_cdp_defaults_off_unless_env(self):
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("LINKEDIN_ALLOW_CDP", None)
            self.assertFalse(lra.linkedin_allow_cdp_from_env())
        with patch.dict(os.environ, {"LINKEDIN_ALLOW_CDP": "1"}):
            self.assertTrue(lra.linkedin_allow_cdp_from_env())
        with patch.dict(os.environ, {"LINKEDIN_ALLOW_CDP": "0"}):
            self.assertFalse(lra.linkedin_allow_cdp_from_env())

    def test_session_ready_requires_cdp_li_at_not_just_port(self):
        """CDP listening on the login page must not count as logged in."""
        with patch.object(lrp, "profile_cookies_readable", return_value=False), patch.object(
            lrp, "cdp_port_open", return_value=True
        ), patch.object(lrp, "profile_looks_initialized", return_value=True), patch.object(
            lrp, "cdp_has_li_at", return_value=False
        ):
            self.assertFalse(lrp.profile_session_ready(allow_cdp=True))
        with patch.object(lrp, "profile_cookies_readable", return_value=False), patch.object(
            lrp, "cdp_has_li_at", return_value=True
        ):
            self.assertTrue(lrp.profile_session_ready(allow_cdp=True))

    def test_load_cookies_falls_back_to_cdp_when_disk_undecryptable(self):
        with patch.object(lrp, "_chromium_master_key_windows", return_value=None), patch.object(
            lrp, "_chromium_safe_storage_password", return_value=None
        ), patch.object(
            lrp,
            "cdp_linkedin_cookies",
            return_value={"li_at": "dummy-session", "JSESSIONID": "x"},
        ):
            jar = lrp.load_linkedin_cookies(Path("/tmp/fake-li-profile"))
        self.assertEqual(jar.get("li_at"), "dummy-session")
        self.assertIn("JSESSIONID", jar)

    def test_cdp_up_without_readable_li_at_still_resolves(self):
        """Locked Windows cookie DB must not block CDP when browser is running."""
        with patch.dict(os.environ, {"LINKEDIN_ALLOW_CDP": "1"}), patch.object(
            lra, "profile_session_ready", return_value=True
        ), patch.object(
            lra,
            "resolve_via_http",
            return_value={
                "confidence": "low",
                "url": None,
                "reason": "not_logged_in",
                "method": "linkedin_http",
                "message": "no_li_at_cookie",
            },
        ), patch.object(
            lra,
            "playwright_session_fn",
            return_value={
                "current_url": GREENHOUSE,
                "page_text": "apply",
                "apply_labels": [],
                "apply_href_candidates": [],
                "page_html": "",
            },
        ) as pw:
            result = lra.resolve_linkedin_apply_url(
                LINKEDIN_JOB,
                profile_dir=Path("/tmp/fake-li-profile"),
                allow_cdp=True,
            )
        pw.assert_called_once()
        self.assertEqual(result.get("url"), GREENHOUSE)

    def test_default_http_only_skips_playwright_on_authwall(self):
        """No Playwright when env is off and Resolve Chrome is not live.

        Product attaches on LINKEDIN_ALLOW_CDP=1, cdp_has_li_at, or
        cdp_port_open (cookie DB often locked). Live-CDP cases are pinned
        separately; this test holds port/li_at closed.
        """
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("LINKEDIN_ALLOW_CDP", None)
            with patch.object(
                lra,
                "resolve_via_http",
                return_value={
                    "confidence": "low",
                    "url": None,
                    "reason": "authwall",
                    "method": "linkedin_http",
                    "needs_cdp": True,
                    "message": "authwall",
                },
            ), patch.object(lra, "cdp_has_li_at", return_value=False), patch.object(
                lra, "cdp_port_open", return_value=False
            ), patch.object(
                lra, "playwright_session_fn"
            ) as pw:
                result = lra.resolve_linkedin_apply_url(
                    LINKEDIN_JOB,
                    profile_dir=Path("/tmp/fake-li-profile"),
                    profile_ready=True,
                )
        pw.assert_not_called()
        self.assertEqual(result.get("reason"), "not_logged_in")
        msg = (result.get("message") or "").lower()
        self.assertTrue(
            "open_linkedin_resolve" in msg or "open_linkedin_windows" in msg,
            msg,
        )

    def test_live_cdp_li_at_enables_attach_without_env(self):
        """Open logged-in ChromeLinkedInResolve must allow CDP attach (env off)."""
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("LINKEDIN_ALLOW_CDP", None)
            with patch.object(lra, "cdp_has_li_at", return_value=True), patch.object(
                lra,
                "resolve_via_http",
                return_value={
                    "confidence": "low",
                    "url": None,
                    "reason": "authwall",
                    "method": "linkedin_http",
                    "needs_cdp": True,
                    "message": "authwall",
                },
            ), patch.object(
                lra,
                "playwright_session_fn",
                return_value={
                    "current_url": GREENHOUSE,
                    "page_text": "apply",
                    "apply_labels": [],
                    "apply_href_candidates": [],
                    "page_html": "",
                },
            ) as pw:
                result = lra.resolve_linkedin_apply_url(
                    LINKEDIN_JOB,
                    profile_dir=Path("/tmp/fake-li-profile"),
                    profile_ready=True,
                )
        pw.assert_called_once()
        self.assertEqual(result.get("url"), GREENHOUSE)

    def test_cdp_port_open_enables_attach_without_li_at(self):
        """Visible ChromeLinkedInResolve (CDP up, cookie DB locked) still attaches."""
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("LINKEDIN_ALLOW_CDP", None)
            with patch.object(lra, "cdp_has_li_at", return_value=False), patch.object(
                lra, "cdp_port_open", return_value=True
            ), patch.object(
                lra,
                "resolve_via_http",
                return_value={
                    "confidence": "low",
                    "url": None,
                    "reason": "authwall",
                    "method": "linkedin_http",
                    "needs_cdp": True,
                    "message": "authwall",
                },
            ), patch.object(
                lra,
                "playwright_session_fn",
                return_value={
                    "current_url": "https://www.dice.com/job-detail/abc",
                    "page_text": "apply",
                    "apply_labels": [],
                    "apply_href_candidates": [],
                    "page_html": "",
                },
            ) as pw:
                result = lra.resolve_linkedin_apply_url(
                    LINKEDIN_JOB,
                    profile_dir=Path("/tmp/fake-li-profile"),
                    profile_ready=True,
                )
        pw.assert_called_once()
        self.assertIn("dice.com/job-detail/abc", str(result.get("url") or ""))
        self.assertEqual(result.get("confidence"), "high")

    def test_cdp_attach_fail_keeps_http_no_external(self):
        """Playwright CDP timeout must not overwrite authenticated HTTP no_external."""
        with patch.dict(os.environ, {"LINKEDIN_ALLOW_CDP": "1"}), patch.object(
            lra,
            "resolve_via_http",
            return_value={
                "confidence": "low",
                "url": None,
                "reason": "no_external_apply",
                "method": "linkedin_http",
                "needs_cdp": True,
                "message": "Apply control needs click",
                "captcha": False,
            },
        ), patch.object(
            lra,
            "playwright_session_fn",
            return_value={
                "current_url": "",
                "page_text": "",
                "apply_labels": [],
                "error": "Chrome not attached: Timeout",
                "reason": "chrome_not_attached",
            },
        ):
            result = lra.resolve_linkedin_apply_url(
                LINKEDIN_JOB,
                profile_dir=Path("/tmp/fake-li-profile"),
                profile_ready=True,
            )
        self.assertEqual(result.get("reason"), "no_external_apply")
        self.assertEqual(result.get("method"), "linkedin_http")
        self.assertNotEqual(result.get("reason"), "not_logged_in")

    def test_http_timeout_default_is_snappy(self):
        self.assertGreaterEqual(lra.DEFAULT_HTTP_TIMEOUT_S, 8.0)
        self.assertLessEqual(lra.DEFAULT_HTTP_TIMEOUT_S, 12.0)
        import inspect

        sig = inspect.signature(lra.http_fetch_linkedin_job)
        self.assertEqual(sig.parameters["timeout_s"].default, lra.DEFAULT_HTTP_TIMEOUT_S)

    def test_scrapling_linkedin_opt_out(self):
        with patch.dict(os.environ, {"JOBHUNTER_SCRAPLING_LINKEDIN": "0"}):
            self.assertFalse(lra.scrapling_linkedin_http_enabled())

    def test_http_fetch_guest_when_no_li_at(self):
        """Without cookies, try public guest fetch before not_logged_in."""
        html = (
            '<div class="jobs-description__content">'
            + ("About the role. " * 40)
            + "</div>"
            + f'<a href="{GREENHOUSE}">Apply on company website</a>'
        )
        with patch.object(lra, "load_linkedin_cookies", return_value={}), patch.object(
            lra,
            "_http_fetch_linkedin_guest",
            return_value={
                "ok": True,
                "html": html,
                "final_url": LINKEDIN_JOB,
                "status_code": 200,
                "authwall": False,
                "error": None,
                "backend": "linkedin_guest_api",
            },
        ) as guest:
            out = lra.http_fetch_linkedin_job(LINKEDIN_JOB, profile_dir=Path("/tmp/fake"))
        guest.assert_called_once()
        self.assertTrue(out.get("ok"))
        self.assertEqual(out.get("backend"), "linkedin_guest_api")

    def test_guest_api_keeps_jd_despite_signin_chrome(self):
        """jobs-guest HTML often has Sign in + full JD — do not discard as authwall."""
        html = (
            "<html><body><a href='/login'>Sign in</a>"
            '<div class="show-more-less-html__markup">'
            + ("Build agentic AI platforms with Slalom clients. " * 25)
            + "</div></body></html>"
        )
        with patch("requests.get") as req_get:
            resp = mock.Mock()
            resp.status_code = 200
            resp.text = html
            resp.url = (
                "https://www.linkedin.com/jobs-guest/jobs/api/jobPosting/4452248501"
            )
            req_get.return_value = resp
            with patch.object(lra, "page_looks_like_signin_wall", return_value=True), patch.object(
                lra, "page_looks_like_captcha", return_value=False
            ):
                out = lra._http_fetch_linkedin_guest(LINKEDIN_JOB)
                jd, method, posted = lra._linkedin_jd_from_guest(LINKEDIN_JOB)
        self.assertIsNotNone(out)
        self.assertTrue(out.get("ok"))
        self.assertIn("agentic AI", out.get("html") or "")
        self.assertEqual(method, "linkedin_guest")
        self.assertGreaterEqual(len(jd), lra._LINKEDIN_DESC_MIN_CHARS)
        self.assertIn("Slalom", jd)
        self.assertIsInstance(posted, dict)
    def test_http_fetch_prefers_scrapling_then_falls_back(self):
        """Scrapling success short-circuits requests; empty Scrapling falls through."""
        html = f'<a href="{GREENHOUSE}">Apply on company website</a>'
        with patch.object(lra, "scrapling_linkedin_http_enabled", return_value=True), patch.object(
            lra,
            "_http_fetch_linkedin_via_scrapling",
            return_value={
                "ok": True,
                "html": html,
                "final_url": LINKEDIN_JOB,
                "status_code": 200,
                "authwall": False,
                "error": None,
                "backend": "scrapling_http",
            },
        ), patch.object(lra, "load_linkedin_cookies", return_value={"li_at": "x"}):
            out = lra.http_fetch_linkedin_job(LINKEDIN_JOB, profile_dir=Path("/tmp/fake"))
        self.assertEqual(out.get("backend"), "scrapling_http")
        self.assertTrue(out.get("ok"))

        with patch.object(lra, "scrapling_linkedin_http_enabled", return_value=True), patch.object(
            lra,
            "_http_fetch_linkedin_via_scrapling",
            return_value=None,
        ), patch.object(lra, "load_linkedin_cookies", return_value={"li_at": "x"}), patch(
            "requests.get"
        ) as req_get:
            resp = mock.Mock()
            resp.status_code = 200
            resp.text = html
            resp.url = LINKEDIN_JOB
            req_get.return_value = resp
            out2 = lra.http_fetch_linkedin_job(LINKEDIN_JOB, profile_dir=Path("/tmp/fake"))
        self.assertEqual(out2.get("backend"), "requests")
        req_get.assert_called_once()


class TestProfilePaths(unittest.TestCase):
    def test_default_profile_under_workspace(self):
        path = lrp.linkedin_resolve_profile_dir()
        if sys.platform == "win32":
            self.assertIn("ChromeLinkedInResolve", str(path))
            self.assertIn("JobHunter", str(path))
        else:
            self.assertTrue(str(path).endswith("linkedin_resolve_profile"))
            self.assertIn("job-hunter", str(path))

    def test_env_override(self):
        with tempfile.TemporaryDirectory() as td:
            with patch.dict("os.environ", {"JOB_HUNTER_LINKEDIN_RESOLVE_PROFILE": td}):
                self.assertEqual(
                    lrp.linkedin_resolve_profile_dir(),
                    Path(td).expanduser().resolve(),
                )

    def test_login_hint_mentions_cli(self):
        hint = lrp.login_required_message()
        self.assertIn("linkedin_resolve_profile.py --login", hint)
        if sys.platform == "win32":
            self.assertIn("open_linkedin_windows.ps1", hint)
        else:
            self.assertIn("open_linkedin_resolve.sh", hint)
        self.assertIn(str(lrp.linkedin_resolve_profile_dir()), hint)

    def test_profile_in_use_message(self):
        msg = lrp.profile_in_use_message(Path("/tmp/fake-li-profile"))
        self.assertIn("without CDP", msg)
        self.assertIn("open_linkedin_resolve.sh", msg)
        self.assertIn(str(Path("/tmp/fake-li-profile")), msg)

    def test_cdp_port_default(self):
        with patch.dict("os.environ", {}, clear=False):
            os.environ.pop("JOB_HUNTER_LINKEDIN_RESOLVE_CDP_PORT", None)
            self.assertEqual(lrp.linkedin_resolve_cdp_port(), 18801)
            self.assertEqual(lrp.linkedin_resolve_cdp_http(), "http://127.0.0.1:18801")

    def test_wait_for_profile_unlock_when_idle(self):
        with tempfile.TemporaryDirectory() as td:
            self.assertTrue(lrp.wait_for_profile_unlock(Path(td), timeout_s=0.2))

    def test_profile_looks_initialized(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self.assertFalse(lrp.profile_looks_initialized(root))
            (root / "Default").mkdir()
            (root / "Default" / "Preferences").write_text("{}", encoding="utf-8")
            self.assertTrue(lrp.profile_looks_initialized(root))

    def test_pgrep_uses_double_dash_separator(self):
        """macOS pgrep treats ``--user-data-dir=`` as a flag without ``--``."""
        import inspect

        src = inspect.getsource(lrp._pgrep_user_data_dir)
        # Must be ``pgrep -f -- <pattern>``, never ``pgrep -f --user-data-dir=...``.
        self.assertIn('"/usr/bin/pgrep"', src)
        self.assertRegex(src, r'\["/usr/bin/pgrep",\s*"-f",\s*"--",\s*pattern\]')
        self.assertIn("--user-data-dir=", src)

    def test_login_browser_cmd_headed_persistent_with_cdp(self):
        with tempfile.TemporaryDirectory() as td:
            profile = Path(td)
            cft = Path("/fake/cft")
            cmd = lrp.login_browser_cmd(cft, profile, url="https://www.linkedin.com/login")
        self.assertEqual(cmd[0], str(cft))
        joined = " ".join(cmd)
        self.assertIn(f"--user-data-dir={profile}", joined)
        self.assertIn("--remote-debugging-port=", joined)
        self.assertNotIn("--headless", joined)
        self.assertNotIn("--incognito", joined)

    def test_ensure_refuses_live_browser_without_cdp(self):
        with patch.object(lrp, "profile_has_live_browser", return_value=True):
            with patch.object(lrp, "cdp_port_open", return_value=False):
                with patch(
                    "chrome_for_testing.resolve_chrome_for_testing",
                    return_value=Path("/usr/bin/true"),
                ):
                    with patch("chrome_for_testing.is_daily_google_chrome", return_value=False):
                        out = lrp.ensure_linkedin_resolve_browser()
        self.assertFalse(out.get("ok"))
        self.assertTrue(out.get("already_open_no_cdp"))
        self.assertIn("without CDP", out.get("error") or "")

    def test_ensure_reuses_running_cdp(self):
        with patch.object(lrp, "profile_has_live_browser", return_value=True):
            with patch.object(lrp, "cdp_port_open", return_value=True):
                with patch.object(lrp, "open_url_via_cdp", return_value=True) as open_fn:
                    with patch(
                        "chrome_for_testing.resolve_chrome_for_testing",
                        return_value=Path("/usr/bin/true"),
                    ):
                        with patch(
                            "chrome_for_testing.is_daily_google_chrome", return_value=False
                        ):
                            with patch(
                                "chrome_ondemand.linkedin_is_session0_only",
                                return_value=False,
                            ):
                                out = lrp.ensure_linkedin_resolve_browser(
                                    url="https://www.linkedin.com/login"
                                )
        self.assertTrue(out.get("ok"))
        self.assertEqual(out.get("via"), "already_running")
        open_fn.assert_called_once()

    def test_ensure_relaunches_session0_only_cdp(self):
        with patch.object(lrp, "profile_has_live_browser", return_value=True):
            with patch.object(lrp, "cdp_port_open", return_value=True):
                with patch(
                    "chrome_for_testing.resolve_chrome_for_testing",
                    return_value=Path("/usr/bin/true"),
                ):
                    with patch(
                        "chrome_for_testing.is_daily_google_chrome", return_value=False
                    ):
                        with patch(
                            "chrome_ondemand.linkedin_is_session0_only",
                            return_value=True,
                        ):
                            with patch(
                                "chrome_ondemand.start_linkedin_noschtask",
                                return_value={"ok": True, "via": "noschtask"},
                            ) as start:
                                out = lrp.ensure_linkedin_resolve_browser()
        start.assert_called_once()
        self.assertTrue(out.get("ok"))
        self.assertEqual(out.get("via"), "noschtask")

    def test_launch_login_default_uses_ensure(self):
        with patch.object(
            lrp,
            "ensure_linkedin_resolve_browser",
            return_value={"ok": True, "via": "cft_direct", "li_at": False},
        ) as ensure_fn:
            out = lrp.launch_login_browser(wait=False)
        ensure_fn.assert_called_once()
        self.assertTrue(out.get("ok"))

    def test_clear_stale_singleton_skipped_while_live(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            lock = root / "SingletonLock"
            lock.write_text("x", encoding="utf-8")
            with patch.object(lrp, "profile_has_live_browser", return_value=True):
                lrp._clear_stale_singleton(root)
            self.assertTrue(lock.is_file())

    def test_clear_stale_singleton_when_idle(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            lock = root / "SingletonLock"
            lock.write_text("x", encoding="utf-8")
            with patch.object(lrp, "profile_has_live_browser", return_value=False):
                lrp._clear_stale_singleton(root)
            self.assertFalse(lock.is_file())

    def test_profile_ok_cli_prints_yes_or_no(self):
        import io
        from contextlib import redirect_stdout

        buf = io.StringIO()
        with patch.object(lrp, "profile_is_logged_in", return_value=True):
            with redirect_stdout(buf):
                rc = lrp.main(["--profile-ok"])
        self.assertEqual(rc, 0)
        self.assertEqual(buf.getvalue().strip(), "yes")

        buf2 = io.StringIO()
        with patch.object(lrp, "profile_is_logged_in", return_value=False):
            with redirect_stdout(buf2):
                rc2 = lrp.main(["--profile-ok"])
        self.assertEqual(rc2, 1)
        self.assertEqual(buf2.getvalue().strip(), "no")

class TestDecideFromSnapshot(unittest.TestCase):
    def test_missing_profile(self):
        out = lra.decide_from_snapshot(
            job_url=LINKEDIN_JOB,
            current_url="",
            page_text="",
            apply_labels=[],
            profile_ready=False,
        )
        self.assertEqual(out["reason"], "not_logged_in")
        self.assertIn("--login", out.get("message") or "")

    def test_captcha(self):
        out = lra.decide_from_snapshot(
            job_url=LINKEDIN_JOB,
            current_url=LINKEDIN_JOB,
            page_text="Please complete the captcha to continue",
            apply_labels=[],
            profile_ready=True,
        )
        self.assertEqual(out["reason"], "blocked_captcha")
        self.assertTrue(out["captcha"])

    def test_signin_wall(self):
        out = lra.decide_from_snapshot(
            job_url=LINKEDIN_JOB,
            current_url="https://www.linkedin.com/login",
            page_text="Sign in",
            apply_labels=[],
            profile_ready=True,
        )
        self.assertEqual(out["reason"], "not_logged_in")

    def test_already_on_ats_after_redirect(self):
        out = lra.decide_from_snapshot(
            job_url=LINKEDIN_JOB,
            current_url=GREENHOUSE,
            page_text="Apply for ML Engineer",
            apply_labels=[],
            profile_ready=True,
        )
        self.assertEqual(out["confidence"], "high")
        self.assertEqual(out["url"], GREENHOUSE)
        self.assertEqual(out["reason"], "linkedin_external_redirect")

    def test_easy_apply_only(self):
        out = lra.decide_from_snapshot(
            job_url=LINKEDIN_JOB,
            current_url=LINKEDIN_JOB,
            page_text="Easy Apply to this role",
            apply_labels=["Easy Apply"],
            profile_ready=True,
        )
        self.assertEqual(out["reason"], "easy_apply")
        self.assertIsNone(out.get("url"))

    def test_needs_click_external(self):
        out = lra.decide_from_snapshot(
            job_url=LINKEDIN_JOB,
            current_url=LINKEDIN_JOB,
            page_text="Apply on company website",
            apply_labels=["Apply on company website"],
            profile_ready=True,
        )
        self.assertEqual(out.get("action"), "click_external_apply")
        self.assertEqual(out.get("click_label"), "Apply on company website")

    def test_workday_offsite_accepted(self):
        wd = "https://acme.wd5.myworkdayjobs.com/en-US/careers/job/x"
        out = lra.decide_from_snapshot(
            job_url=LINKEDIN_JOB,
            current_url=wd,
            page_text="Workday",
            apply_labels=[],
            profile_ready=True,
        )
        self.assertEqual(out["reason"], "linkedin_external_redirect")
        self.assertEqual(out["confidence"], "high")
        self.assertEqual(out["url"], lra.normalize_url(wd) or wd.lower())


class TestResolveWithSessionFn(unittest.TestCase):
    def test_external_redirect_via_session_fn(self):
        def session_fn(job_url, profile_dir):
            return {
                "current_url": GREENHOUSE,
                "page_text": "Greenhouse application",
                "apply_labels": [],
            }

        result = lra.resolve_linkedin_apply_url(
            LINKEDIN_JOB,
            profile_dir=Path("/tmp/fake-li-profile"),
            profile_ready=True,
            session_fn=session_fn,
            prefer_http=False,
            allow_cdp=True,
        )
        self.assertEqual(result["confidence"], "high")
        self.assertEqual(result["url"], GREENHOUSE)

    def test_click_then_redirect(self):
        calls = {"n": 0}

        def session_fn(job_url, profile_dir, *, click_label=None):
            calls["n"] += 1
            if click_label:
                return {
                    "current_url": GREENHOUSE,
                    "page_text": "ATS form",
                    "apply_labels": [],
                }
            return {
                "current_url": LINKEDIN_JOB,
                "page_text": "Apply on company website",
                "apply_labels": ["Apply on company website"],
            }

        result = lra.resolve_linkedin_apply_url(
            LINKEDIN_JOB,
            profile_dir=Path("/tmp/fake-li-profile"),
            profile_ready=True,
            session_fn=session_fn,
            prefer_http=False,
            allow_cdp=True,
        )
        self.assertEqual(result["confidence"], "high")
        self.assertEqual(result["url"], GREENHOUSE)
        self.assertGreaterEqual(calls["n"], 2)

    def test_easy_apply_via_session(self):
        def session_fn(job_url, profile_dir, **_kw):
            return {
                "current_url": LINKEDIN_JOB,
                "page_text": "Easy Apply",
                "apply_labels": ["Easy Apply"],
            }

        result = lra.resolve_linkedin_apply_url(
            LINKEDIN_JOB,
            profile_dir=Path("/tmp/fake-li-profile"),
            profile_ready=True,
            session_fn=session_fn,
            prefer_http=False,
            allow_cdp=True,
        )
        self.assertEqual(result["reason"], "easy_apply")

    def test_missing_profile_no_session(self):
        result = lra.resolve_linkedin_apply_url(
            LINKEDIN_JOB,
            profile_dir=Path("/tmp/missing-li-profile-xyz"),
            profile_ready=False,
        )
        self.assertEqual(result["reason"], "not_logged_in")

    def test_session_resolve_defaults_headed(self):
        import inspect

        sig = inspect.signature(lra.playwright_session_fn)
        self.assertFalse(sig.parameters["headless"].default)
        sig2 = inspect.signature(lra.resolve_linkedin_apply_url)
        self.assertFalse(sig2.parameters["headless"].default)

    def test_profile_in_use_surfaces_clear_error(self):
        def session_fn(job_url, profile_dir, **_kw):
            return {
                "current_url": "",
                "page_text": "",
                "apply_labels": [],
                "error": lrp.profile_in_use_message(Path(profile_dir)),
                "reason": "profile_in_use",
            }

        result = lra.resolve_linkedin_apply_url(
            LINKEDIN_JOB,
            profile_dir=Path("/tmp/fake-li-profile"),
            profile_ready=True,
            session_fn=session_fn,
            prefer_http=False,
        )
        self.assertEqual(result["reason"], "profile_in_use")
        self.assertIn("without CDP", result.get("message") or "")

    def test_headless_true_coerced_false_on_live_path(self):
        seen = {}

        def fake_pw(job_url, profile_dir, *, click_label=None, headless=False, timeout_ms=0):
            seen["headless"] = headless
            return {
                "current_url": GREENHOUSE,
                "page_text": "ok",
                "apply_labels": [],
            }

        with patch.dict(os.environ, {"LINKEDIN_ALLOW_CDP": "1"}), patch.object(
            lra, "playwright_session_fn", side_effect=fake_pw
        ):
            result = lra.resolve_linkedin_apply_url(
                LINKEDIN_JOB,
                profile_dir=Path("/tmp/fake-li-profile"),
                profile_ready=True,
                headless=True,
                prefer_http=False,
                allow_cdp=True,
            )
        self.assertFalse(seen.get("headless"))
        self.assertEqual(result.get("url"), GREENHOUSE)

    def test_playwright_session_errors_when_non_cdp_browser_holds_profile(self):
        """Non-CDP Chromium on the profile blocks attach — never kill it."""
        with patch.object(lra, "cdp_http_ready", return_value=False), patch.object(
            lra, "cdp_port_open", return_value=False
        ), patch.object(lra, "profile_has_live_browser", return_value=True):
            snap = lra.playwright_session_fn(
                LINKEDIN_JOB,
                Path("/tmp/fake-li-locked"),
            )
        self.assertEqual(snap.get("reason"), "profile_in_use")
        self.assertIn("without CDP", snap.get("error") or "")

    def test_playwright_session_fails_fast_when_chrome_not_attached(self):
        """Dead CDP must not launch Chrome or hang on connect — fail in ~1s."""
        with patch.object(lra, "cdp_http_ready", return_value=False), patch.object(
            lra, "cdp_port_open", return_value=False
        ), patch.object(lra, "profile_has_live_browser", return_value=False):
            snap = lra.playwright_session_fn(
                LINKEDIN_JOB,
                Path("/tmp/fake-li-missing"),
            )
        self.assertEqual(snap.get("reason"), "chrome_not_attached")
        self.assertIn("Chrome not attached", snap.get("error") or "")

    def test_cdp_tab_timeouts_are_hard_capped(self):
        """On-demand LinkedIn CDP must fail in 8–15s, not wait 30–120s."""
        import inspect

        self.assertLessEqual(lra.CDP_CONNECT_TIMEOUT_MS, 8_000)
        self.assertGreaterEqual(lra.CDP_CONNECT_TIMEOUT_MS, 5_000)
        self.assertGreaterEqual(lra.EXTRACT_NAV_TIMEOUT_MS, 8_000)
        self.assertLessEqual(lra.EXTRACT_NAV_TIMEOUT_MS, 15_000)
        self.assertLessEqual(lra.CDP_SEMA_WAIT_S, 5.0)
        src = inspect.getsource(lra.playwright_session_fn)
        self.assertIn("CDP_CONNECT_TIMEOUT_MS", src)
        self.assertIn("chrome_not_attached", src)
        self.assertIn("cdp_http_ready", src)
        self.assertNotIn("timeout=120", src)

    def test_playwright_session_uses_cdp_ensure(self):
        """Live path must attach over CDP — never launch_persistent_context."""
        import inspect

        src = inspect.getsource(lra.playwright_session_fn)
        self.assertIn("connect_over_cdp", src)
        self.assertIn("cdp_http_ready", src)
        self.assertIn("CDP_CONNECT_TIMEOUT_MS", src)
        self.assertNotIn(".launch_persistent_context(", src)
        self.assertNotIn("browser.close(", src)
        self.assertIn("_close_resolve_tabs", src)
        self.assertIn("pages_before", src)
        self.assertIn("_open_job_page_background", src)
        self.assertNotIn("bring_to_front", src)
        self.assertNotIn("osascript", src)
        bg_src = inspect.getsource(lra._open_job_page_background)
        self.assertIn("Target.createTarget", bg_src)
        self.assertIn("background", bg_src)
        self.assertNotIn("bring_to_front", bg_src)

    def test_close_resolve_tabs_closes_owned_not_preexisting(self):
        """Per-job tab (+ spawned) closed; feed/blank tabs left alone. Never browser.close."""
        feed = mock.Mock(name="feed")
        owned = mock.Mock(name="owned")
        spawned = mock.Mock(name="spawned")
        ctx = mock.Mock()
        ctx.pages = [feed, owned, spawned]
        lra._close_resolve_tabs(ctx, pages_before=[feed])
        owned.close.assert_called_once_with()
        spawned.close.assert_called_once_with()
        feed.close.assert_not_called()

    def test_close_resolve_tabs_noop_on_none_context(self):
        lra._close_resolve_tabs(None, pages_before=[])

    def test_open_job_page_background_uses_cdp_create_target(self):
        """Background Target.createTarget — no new_page / no bring_to_front."""
        owned = mock.Mock(name="owned")
        session = mock.Mock()
        session.send.return_value = {"targetId": "T1"}
        browser = mock.Mock()
        browser.contexts = [mock.Mock(pages=[])]
        browser.new_browser_cdp_session.return_value = session

        # First poll: empty; second: owned appears
        feed = mock.Mock(name="feed")
        browser.contexts[0].pages = [feed]
        calls = {"n": 0}

        def pages_side():
            calls["n"] += 1
            if calls["n"] < 2:
                return [feed]
            return [feed, owned]

        with patch.object(lra, "_pages_in_browser", side_effect=lambda _b: pages_side()):
            page = lra._open_job_page_background(
                browser, browser.contexts[0], LINKEDIN_JOB, timeout_ms=2000
            )
        self.assertIs(page, owned)
        session.send.assert_called_once()
        args, kwargs = session.send.call_args
        self.assertEqual(args[0], "Target.createTarget")
        self.assertTrue((args[1] or {}).get("background"))
        browser.contexts[0].new_page.assert_not_called()

    def test_resolve_ensure_never_steals_focus(self):
        """Dashboard resolve path must not launch/activate Chrome."""
        import inspect

        src = inspect.getsource(lra.playwright_session_fn)
        self.assertNotIn("steal_focus=True", src)
        self.assertNotIn("bring_to_front", src)
        self.assertIn("cdp_http_ready", src)

    def test_extract_leaves_linkedin_chrome_for_idle_close(self):
        import inspect

        src = inspect.getsource(lra.extract_linkedin_listing)
        self.assertIn("role_end(LINKEDIN, close=False)", src)
        self.assertNotIn("role_end(LINKEDIN, close=True)", src)


class TestResolveProfileNoActivate(unittest.TestCase):
    def test_profile_module_has_no_osascript_activate(self):
        from pathlib import Path

        src = Path(lrp.__file__).read_text(encoding="utf-8")
        # Executable patterns only (docstrings may say "never osascript")
        self.assertNotIn('["osascript"', src)
        self.assertNotIn("'/usr/bin/osascript'", src)
        self.assertNotIn('"/usr/bin/osascript"', src)
        self.assertNotIn("set frontmost", src)
        self.assertNotIn("tell application", src)

    def test_open_url_via_cdp_defaults_background(self):
        import inspect

        sig = inspect.signature(lrp.open_url_via_cdp)
        self.assertTrue(sig.parameters["background"].default)

    def test_reuse_linkedin_session_tab_does_not_create_when_tab_exists(self):
        feed = {
            "id": "FEED1",
            "type": "page",
            "url": "https://www.linkedin.com/feed/",
        }
        extra = {
            "id": "FEED2",
            "type": "page",
            "url": "https://www.linkedin.com/feed/",
        }
        with patch("partyrock_tabs.list_page_targets", return_value=[feed, extra]), patch(
            "partyrock_tabs.create_tab"
        ) as create, patch("partyrock_tabs.close_tab", return_value=True) as close, patch(
            "partyrock_tabs.cdp_json", return_value="Target activated"
        ) as cdp_json:
            out = lrp.reuse_linkedin_session_tab(
                url="https://www.linkedin.com/feed/",
                create_if_missing=True,
            )
        self.assertTrue(out.get("ok"))
        self.assertTrue(out.get("reused"))
        self.assertFalse(out.get("created"))
        self.assertEqual(out.get("kept_id"), "FEED1")
        self.assertIn("FEED2", out.get("closed") or [])
        create.assert_not_called()
        close.assert_called()
        activate_paths = [
            str(c.args[0])
            for c in cdp_json.call_args_list
            if c.args
        ]
        self.assertTrue(any("/json/activate/" in p for p in activate_paths))

    def test_open_url_via_cdp_reuses_existing_linkedin_tab(self):
        feed = {
            "id": "FEED1",
            "type": "page",
            "url": "https://www.linkedin.com/feed/",
        }
        with patch.object(
            lrp,
            "reuse_linkedin_session_tab",
            return_value={"ok": True, "reused": True, "created": False, "kept_id": "FEED1"},
        ) as reuse, patch("partyrock_tabs.create_tab") as create:
            ok = lrp.open_url_via_cdp("https://www.linkedin.com/login")
        self.assertTrue(ok)
        reuse.assert_called_once()
        create.assert_not_called()

    def test_ps1_already_up_reuses_list_not_json_new(self):
        src = Path(__file__).resolve().parent.joinpath("open_linkedin_windows.ps1").read_text(
            encoding="utf-8"
        )
        self.assertIn("/json/list", src)
        self.assertIn("Reuse-LinkedInSessionTab", src)
        # Already-up path must not Start-Process a login URL (that opens a tab).
        cdp_block = src.split("if ($cdpUp)")[1].split("Write-Host \"Opening LinkedIn login")[0]
        self.assertNotIn("Start-Process", cdp_block)
        self.assertIn("Reuse-LinkedInSessionTab", cdp_block)

    def test_ensure_defaults_no_steal_focus(self):
        import inspect

        sig = inspect.signature(lrp.ensure_linkedin_resolve_browser)
        self.assertFalse(sig.parameters["steal_focus"].default)

    def test_login_browser_requests_focus(self):
        import inspect

        src = inspect.getsource(lrp.launch_login_browser)
        self.assertIn("steal_focus=True", src)


class TestResolveJobIntegration(unittest.TestCase):
    def test_resolve_job_prefers_linkedin_session_when_available(self):
        import resolve_apply_urls as rau

        job = {
            "id": "li-1",
            "company": "Acme",
            "title": "ML Engineer",
            "apply_url": LINKEDIN_JOB,
            "job_url": LINKEDIN_JOB,
            "status": "discovered",
        }
        li_hit = {
            "confidence": "high",
            "url": GREENHOUSE,
            "reason": "linkedin_external_redirect",
            "score": 1.0,
            "method": "linkedin_session",
        }

        def boom_search(_q):
            raise AssertionError("search should not run after LinkedIn session hit")

        with patch.object(rau, "try_linkedin_session_resolve", return_value=li_hit):
            result = rau.resolve_job(
                job, search_fn=boom_search, fetch_fn=lambda u: None, write=False
            )
        self.assertEqual(result.get("confidence"), "high")
        self.assertEqual(result.get("url"), GREENHOUSE)
        self.assertEqual(result.get("method"), "linkedin_session")

    def test_resolve_job_falls_back_to_search_when_session_misses(self):
        import resolve_apply_urls as rau

        job = {
            "id": "li-2",
            "company": "Acme",
            "title": "ML Engineer",
            "apply_url": LINKEDIN_JOB,
            "job_url": LINKEDIN_JOB,
            "job_description": (
                "Unique Acme ML Engineer role with tensor widgets and flux "
                "capacitors for model serving."
            ),
            "status": "discovered",
        }
        page = {
            "title": "ML Engineer",
            "company": "Acme",
            "description": (
                "Unique Acme ML Engineer role with tensor widgets and flux "
                "capacitors for model serving. "
            )
            * 4,
        }
        with patch.object(
            rau,
            "try_linkedin_session_resolve",
            return_value={"confidence": "low", "url": None, "reason": "no_external_apply"},
        ):
            result = rau.resolve_job(
                job,
                search_fn=lambda q: [GREENHOUSE],
                fetch_fn=lambda u: page,
                write=False,
            )
        self.assertIn(result.get("confidence"), ("high", "medium"))
        self.assertEqual(result.get("url"), GREENHOUSE)

    def test_not_logged_in_surfaces_when_search_also_empty(self):
        import resolve_apply_urls as rau

        job = {
            "id": "li-3",
            "company": "Acme",
            "title": "ML Engineer",
            "apply_url": LINKEDIN_JOB,
            "job_url": LINKEDIN_JOB,
            "status": "discovered",
        }
        with patch.object(
            rau,
            "try_linkedin_session_resolve",
            return_value={
                "confidence": "low",
                "url": None,
                "reason": "not_logged_in",
                "message": lrp.login_required_message(),
            },
        ):
            result = rau.resolve_job(
                job,
                search_fn=lambda q: [],
                fetch_fn=lambda u: None,
                write=False,
            )
        self.assertEqual(result.get("reason"), "not_logged_in")
        self.assertIn("--login", result.get("message") or "")
        self.assertFalse(result.get("search_attempted"))

    def test_easy_apply_from_session_short_circuits(self):
        import resolve_apply_urls as rau

        job = {
            "id": "li-4",
            "company": "Acme",
            "title": "ML Engineer",
            "apply_url": LINKEDIN_JOB,
            "job_url": LINKEDIN_JOB,
            "status": "discovered",
        }

        def boom_search(_q):
            raise AssertionError("search should not run for Easy Apply")

        with patch.object(
            rau,
            "try_linkedin_session_resolve",
            return_value={
                "confidence": "low",
                "url": None,
                "reason": "easy_apply",
                "method": "linkedin_session",
            },
        ):
            result = rau.resolve_job(
                job, search_fn=boom_search, fetch_fn=lambda u: None, write=False
            )
        self.assertEqual(result.get("reason"), "easy_apply")

    def test_try_linkedin_session_resolve_defaults_headed(self):
        import inspect
        import resolve_apply_urls as rau

        sig = inspect.signature(rau.try_linkedin_session_resolve)
        self.assertFalse(sig.parameters["headless"].default)

    def test_profile_in_use_short_circuits(self):
        import resolve_apply_urls as rau

        job = {
            "id": "li-5",
            "company": "Acme",
            "title": "ML Engineer",
            "apply_url": LINKEDIN_JOB,
            "job_url": LINKEDIN_JOB,
            "status": "discovered",
        }

        def boom_search(_q):
            raise AssertionError("search should not run while profile locked")

        with patch.object(
            rau,
            "try_linkedin_session_resolve",
            return_value={
                "confidence": "low",
                "url": None,
                "reason": "profile_in_use",
                "message": lrp.profile_in_use_message(),
                "method": "linkedin_session",
            },
        ):
            result = rau.resolve_job(
                job, search_fn=boom_search, fetch_fn=lambda u: None, write=False
            )
        self.assertEqual(result.get("reason"), "profile_in_use")


class TestLinkedInJdExtract(unittest.TestCase):
    def test_extract_from_ldjson(self):
        html = """
        <html><body>
        <script type="application/ld+json">
        {"@type":"JobPosting","description":"<p>Build ML platforms at scale.</p>"}
        </script>
        </body></html>
        """
        text = lra.extract_linkedin_job_description(html)
        self.assertIn("ML platforms", text)

    def test_extract_from_page_text_marker(self):
        page_text = (
            "Capital One\nApplied Researcher I\nAbout the job\n"
            + ("Design trustworthy AI systems for banking. " * 20)
            + "\nShow less\nApply"
        )
        text = lra.extract_linkedin_job_description("", page_text=page_text)
        self.assertIn("trustworthy AI systems", text)

    def test_extract_from_guest_show_more_markup(self):
        html = (
            '<div class="show-more-less-html__markup">'
            + ("<p>Co-create agentic AI systems with clients. </p>" * 20)
            + "</div>"
        )
        text = lra.extract_linkedin_job_description(html)
        self.assertIn("agentic AI systems", text)
        self.assertGreaterEqual(len(text), lra._LINKEDIN_DESC_MIN_CHARS)

    def test_listing_uses_guest_jd_when_auth_sdui_has_no_description(self):
        """SDUI /jobs/view often has apply href but no JD — guest API supplies JD first."""
        sdui_html = (
            '<html><body data-sdui-screen="JobDetails">'
            f'<a href="{GREENHOUSE}">Apply on company website</a>'
            "</body></html>"
        )
        with patch.object(
            lra,
            "_linkedin_jd_from_guest",
            return_value=(
                ("Who you will work with at Slalom on agentic AI. " * 30).strip(),
                "linkedin_guest",
                {},
            ),
        ) as guest_jd, patch.object(
            lra,
            "http_fetch_linkedin_job",
            return_value={
                "ok": True,
                "html": sdui_html,
                "final_url": LINKEDIN_JOB,
                "status_code": 200,
                "authwall": False,
                "error": None,
                "backend": "requests",
            },
        ), patch.object(lra, "effective_linkedin_allow_cdp", return_value=False), patch.object(
            lra, "profile_session_ready", return_value=True
        ):
            out = lra.extract_linkedin_listing(
                LINKEDIN_JOB,
                profile_dir=Path("/tmp/fake-li-profile"),
                allow_cdp=False,
                follow_ats=False,
            )
        guest_jd.assert_called_once()
        self.assertTrue(out.get("jd_text"))
        self.assertIn("Slalom", out.get("jd_text") or "")
        self.assertEqual(out.get("jd_method"), "linkedin_guest")
        self.assertEqual(out.get("apply_url"), GREENHOUSE)
        self.assertEqual(out.get("confidence"), "high")
        # Guest JD must be accepted without CDP / ATS crawl.
        self.assertFalse(out.get("followed_ats"))

    def test_html_easy_apply_markers_text_control_and_sdui(self):
        self.assertTrue(
            lra.html_has_easy_apply_markers(
                '<button data-control-name="easy_apply_button">Easy Apply</button>'
            )
        )
        self.assertTrue(
            lra.html_has_easy_apply_markers(
                '<button data-control-name="easy_apply_button"></button>'
            )
        )
        self.assertTrue(
            lra.html_has_easy_apply_markers('{"easyApply":true,"companyApplyUrl":null}')
        )
        self.assertFalse(
            lra.html_has_easy_apply_markers("<button>Apply</button>")
        )
        self.assertEqual(lra.classify_apply_control("Apply"), "external_or_unknown")

    def test_decide_sdui_easy_apply_json_without_button_text(self):
        html = (
            "<html><body data-sdui-screen=\"JobDetails\">"
            '<script type="application/json">{"easyApply":true}</script>'
            "<button>Apply</button>"
            "</body></html>"
        )
        out = lra.decide_from_http_html(
            job_url=LINKEDIN_JOB, html=html, final_url=LINKEDIN_JOB
        )
        self.assertEqual(out.get("reason"), "easy_apply")
        self.assertIsNone(out.get("url"))

    def test_decide_guest_apply_label_alone_is_not_easy_apply(self):
        """Signed-out pages show plain Apply — must not prune as Easy Apply."""
        html = "<html><body><button>Apply</button></body></html>"
        out = lra.decide_from_http_html(
            job_url=LINKEDIN_JOB, html=html, final_url=LINKEDIN_JOB
        )
        self.assertNotEqual(out.get("reason"), "easy_apply")

    def test_listing_auth_easy_apply_skips_jd_and_returns_reason(self):
        auth_html = (
            "<html><body>"
            '<button data-control-name="easy_apply_button">Easy Apply</button>'
            "</body></html>"
        )
        with patch.object(
            lra,
            "_linkedin_jd_from_guest",
            return_value=(
                ("Guest description that must not leave Incomplete JD. " * 20).strip(),
                "linkedin_guest",
                {},
            ),
        ), patch.object(
            lra,
            "http_fetch_linkedin_job",
            return_value={
                "ok": True,
                "html": auth_html,
                "final_url": LINKEDIN_JOB,
                "status_code": 200,
                "authwall": False,
                "error": None,
                "backend": "requests",
            },
        ), patch.object(lra, "effective_linkedin_allow_cdp", return_value=False), patch.object(
            lra, "profile_session_ready", return_value=True
        ):
            out = lra.extract_linkedin_listing(
                LINKEDIN_JOB,
                profile_dir=Path("/tmp/fake-li-profile"),
                allow_cdp=False,
                follow_ats=False,
            )
        self.assertEqual(out.get("reason"), "easy_apply")
        self.assertFalse(out.get("jd_text"))
        self.assertIsNone(out.get("apply_url"))

    def test_listing_guest_fetch_does_not_prune_easy_apply(self):
        """jobs-guest backend must not classify Easy Apply even if JSON says so."""
        guest_html = (
            "<html><body>"
            '<script>{"easyApply":true}</script>'
            "<button>Apply</button>"
            '<div class="show-more-less-html__markup">'
            + ("<p>About the job guest description text. </p>" * 30)
            + "</div></body></html>"
        )
        with patch.object(
            lra, "_linkedin_jd_from_guest", return_value=("", None, {})
        ), patch.object(
            lra,
            "http_fetch_linkedin_job",
            return_value={
                "ok": True,
                "html": guest_html,
                "final_url": LINKEDIN_JOB,
                "status_code": 200,
                "authwall": False,
                "error": None,
                "backend": "linkedin_guest_api",
            },
        ), patch.object(lra, "effective_linkedin_allow_cdp", return_value=False), patch.object(
            lra, "profile_session_ready", return_value=False
        ):
            out = lra.extract_linkedin_listing(
                LINKEDIN_JOB,
                profile_dir=Path("/tmp/fake-li-profile"),
                allow_cdp=False,
                follow_ats=False,
            )
        self.assertNotEqual(out.get("reason"), "easy_apply")
        self.assertTrue(out.get("jd_text"))
        self.assertIn("guest description", (out.get("jd_text") or "").lower())

    def test_resolve_via_http_strips_easy_apply_from_guest_backend(self):
        guest_html = (
            '<button data-control-name="easy_apply_button">Easy Apply</button>'
        )
        with patch.object(
            lra,
            "http_fetch_linkedin_job",
            return_value={
                "ok": True,
                "html": guest_html,
                "final_url": LINKEDIN_JOB,
                "status_code": 200,
                "backend": "linkedin_guest_api",
            },
        ):
            out = lra.resolve_via_http(LINKEDIN_JOB)
        self.assertNotEqual(out.get("reason"), "easy_apply")
        self.assertTrue(out.get("needs_cdp"))


class TestListingExtractNoAtsHop(unittest.TestCase):
    """LinkedIn CDP listing extract must not follow amazon.jobs as a required hop."""

    AMAZON_JOBS = "https://www.amazon.jobs/en/jobs/3078901"

    def test_follow_ats_false_does_not_click(self):
        calls = []

        def session_fn(job_url, profile_dir, *, click_label=None):
            calls.append(click_label)
            if click_label:
                raise AssertionError("must not click through to ATS when follow_ats=False")
            return {
                "current_url": LINKEDIN_JOB,
                "page_text": "Apply on company website",
                "apply_labels": ["Apply on company website"],
            }

        result = lra.resolve_linkedin_apply_url(
            LINKEDIN_JOB,
            profile_dir=Path("/tmp/fake-li-profile"),
            profile_ready=True,
            session_fn=session_fn,
            prefer_http=False,
            allow_cdp=True,
            follow_ats=False,
        )
        self.assertEqual(calls, [None])
        self.assertNotEqual(result.get("reason"), "linkedin_external_redirect")
        self.assertIsNone(result.get("url"))

    def test_extract_listing_uses_href_without_ats_navigation(self):
        calls = []
        page_text = (
            "Amazon\nApplied Scientist, Amazon Stores Finance Science\nAbout the job\n"
            + ("Build forecasting models for retail finance. " * 25)
            + "\nShow less\nApply"
        )

        def session_fn(job_url, profile_dir, *, click_label=None):
            calls.append({"url": job_url, "click": click_label})
            if click_label:
                raise AssertionError("listing extract must not click Apply")
            if "amazon.jobs" in (job_url or ""):
                raise AssertionError("must not open amazon.jobs as a second hop")
            return {
                "current_url": LINKEDIN_JOB,
                "page_text": page_text,
                "apply_labels": ["Apply on company website"],
                "apply_href_candidates": [
                    {"label": "Apply on company website", "href": self.AMAZON_JOBS}
                ],
                "page_html": (
                    f'<a href="{self.AMAZON_JOBS}">Apply on company website</a>'
                    f"<div>About the job</div><p>{page_text}</p>"
                ),
            }

        out = lra.extract_linkedin_listing(
            LINKEDIN_JOB,
            allow_cdp=True,
            follow_ats=False,
            session_fn=session_fn,
            profile_ready=True,
            prefer_http=False,
        )
        self.assertEqual(len(calls), 1)
        self.assertIsNone(calls[0]["click"])
        self.assertFalse(out.get("followed_ats"))
        self.assertTrue(str(out.get("apply_url") or "").endswith("amazon.jobs/en/jobs/3078901"))
        self.assertIn("amazon.jobs", out.get("apply_url") or "")
        self.assertIn("forecasting models", out.get("jd_text") or "")
        self.assertEqual(out.get("jd_method"), "linkedin_cdp")
        self.assertEqual(out.get("confidence"), "high")

    def test_extract_listing_without_href_still_skips_click(self):
        calls = []
        page_text = (
            "About the job\n" + ("Own causal inference for marketplace search. " * 20)
        )

        def session_fn(job_url, profile_dir, *, click_label=None):
            calls.append(click_label)
            if click_label:
                raise AssertionError("follow_ats=False must not click even without href")
            return {
                "current_url": LINKEDIN_JOB,
                "page_text": page_text,
                "apply_labels": ["Apply on company website"],
                "apply_href_candidates": [],
                "page_html": "",
            }

        out = lra.extract_linkedin_listing(
            LINKEDIN_JOB,
            allow_cdp=True,
            follow_ats=False,
            session_fn=session_fn,
            profile_ready=True,
            prefer_http=False,
        )
        self.assertEqual(calls, [None])
        self.assertFalse(out.get("followed_ats"))
        self.assertIsNone(out.get("apply_url"))
        self.assertIn("causal inference", out.get("jd_text") or "")

    def test_http_closed_job_no_longer_accepting_applications_detected(self):
        html = (
            "<html><head><title>ML Engineer | LinkedIn</title></head><body>"
            "<figcaption class='closed-job__flavor--closed'>"
            "No longer accepting applications"
            "</figcaption>"
            "<script>{\"companyApplyUrl\":\"https://boards.greenhouse.io/acme/jobs/99\"}</script>"
            "</body></html>"
        )
        dec = lra.decide_from_http_html(job_url=LINKEDIN_JOB, html=html)
        self.assertEqual(dec["reason"], "closed_posting")
        self.assertTrue(dec.get("closed_posting"))
        self.assertEqual(dec.get("closed_posting_label"), "closed/linkedin")
        self.assertIsNone(dec["url"])

    def test_http_closed_job_json_flag_and_unavailable_text(self):
        html_json = '<html><body><div>ML Role</div><script>{"applyClosed":true}</script></body></html>'
        dec_json = lra.decide_from_http_html(job_url=LINKEDIN_JOB, html=html_json)
        self.assertEqual(dec_json["reason"], "closed_posting")

        html_unavail = (
            "<html><body><h1>This job is no longer available</h1>"
            "<p>Check out other roles.</p></body></html>"
        )
        dec_unavail = lra.decide_from_http_html(job_url=LINKEDIN_JOB, html=html_unavail)
        self.assertEqual(dec_unavail["reason"], "closed_posting")

    def test_live_posting_body_mention_does_not_false_positive_closed(self):
        html = (
            "<html><body>"
            "<h1>Senior ML Engineer</h1>"
            "<a href='https://boards.greenhouse.io/acme/jobs/123'>Apply on company website</a>"
            "<h2>About the job</h2>"
            "<p>Note: our older intern posting is no longer accepting applications, "
            "but this full-time role is open.</p>"
            "</body></html>"
        )
        dec = lra.decide_from_http_html(job_url=LINKEDIN_JOB, html=html)
        self.assertEqual(dec["confidence"], "high")
        self.assertEqual(dec["url"], "https://boards.greenhouse.io/acme/jobs/123")
        self.assertNotEqual(dec["reason"], "closed_posting")

    def test_cdp_extract_listing_prunes_closed_posting(self):
        def session_fn(job_url, profile_dir, *, click_label=None):
            return {
                "current_url": LINKEDIN_JOB,
                "page_text": "Senior ML Engineer at Acme\nNo longer accepting applications\nAbout the job\n...",
                "apply_labels": [],
                "apply_href_candidates": [],
                "page_html": "<div class='jobs-details-top-card__apply-error'>No longer accepting applications</div>",
            }

        out = lra.extract_linkedin_listing(
            LINKEDIN_JOB,
            allow_cdp=True,
            follow_ats=False,
            session_fn=session_fn,
            profile_ready=True,
            prefer_http=False,
        )
        self.assertEqual(out.get("reason"), "closed_posting")
        self.assertTrue(out.get("closed_posting"))
        self.assertEqual(out.get("closed_posting_label"), "closed/linkedin")
        self.assertIsNone(out.get("apply_url"))

    def test_sort_linkedin_jobs_newest_first(self):
        jobs = [
            {"id": "oldest", "created_at": "2026-08-01T00:00:00+00:00"},
            {"id": "newest", "created_at": "2026-11-27T00:00:00+00:00"},
            {"id": "mid-b", "discovered_at": "2026-10-15T00:00:00+00:00"},
            {"id": "mid-a", "first_seen_at": "2026-10-15T00:00:00+00:00"},
            {"id": "date-only", "date_posted": "2026-09-01"},
            {"id": "no-ts"},
        ]
        ordered = lra.sort_linkedin_jobs_newest_first(jobs)
        self.assertEqual(
            [j["id"] for j in ordered],
            ["newest", "mid-a", "mid-b", "date-only", "oldest", "no-ts"],
        )


if __name__ == "__main__":
    unittest.main()
