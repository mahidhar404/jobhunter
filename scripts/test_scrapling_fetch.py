#!/usr/bin/env python3
"""Unit tests for scrapling_fetch adapter (no live network / no CAPTCHA)."""
from __future__ import annotations

import os
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parent))

import pw_fetch_html as pw  # noqa: E402
import scrapling_fetch as sf  # noqa: E402


def test_solve_cloudflare_default_off() -> None:
    with patch.dict(os.environ, {}, clear=False):
        os.environ.pop("JOBHUNTER_SCRAPLING_SOLVE_CF", None)
        assert sf.solve_cloudflare_enabled() is False


def test_solve_cloudflare_opt_in() -> None:
    with patch.dict(os.environ, {"JOBHUNTER_SCRAPLING_SOLVE_CF": "1"}):
        assert sf.solve_cloudflare_enabled() is True


def test_scrapling_disabled_via_env() -> None:
    with patch.dict(os.environ, {"JOBHUNTER_SCRAPLING": "0"}):
        assert sf.scrapling_available() is False


def test_fetch_http_unavailable_soft() -> None:
    with patch.dict(os.environ, {"JOBHUNTER_SCRAPLING": "0"}):
        result = sf.fetch_http_scrapling("https://example.com/")
    assert result.html is None
    assert result.error == "unavailable"


def test_fetch_http_ok_mocked() -> None:
    body = (
        "<html><body><h1>Current Openings</h1>"
        '<script type="application/ld+json">{"@type":"JobPosting"}</script>'
        + ("job listing apply now " * 800)
        + "</body></html>"
    )
    fake = SimpleNamespace(
        status=200,
        html_content=body,
        body=b"",
        url="https://example.com/final",
    )
    mock_fetcher = MagicMock()
    mock_fetcher.get.return_value = fake
    fake_mod = MagicMock()
    fake_mod.Fetcher = mock_fetcher

    with patch.object(sf, "scrapling_available", return_value=True):
        with patch.dict(sys.modules, {"scrapling.fetchers": fake_mod}):
            result = sf.fetch_http_scrapling("https://example.com/")
    assert result.ok
    assert result.backend == "scrapling_http"
    assert result.html and "JobPosting" in result.html
    assert result.url == "https://example.com/final"


def test_fetch_http_forwards_cookies_and_headers() -> None:
    fake = SimpleNamespace(
        status=200,
        html_content="<html><body>" + ("job apply openings " * 800) + "</body></html>",
        body=b"",
        url="https://www.linkedin.com/jobs/view/1",
    )
    mock_fetcher = MagicMock()
    mock_fetcher.get.return_value = fake
    fake_mod = MagicMock()
    fake_mod.Fetcher = mock_fetcher

    with patch.object(sf, "scrapling_available", return_value=True):
        with patch.dict(sys.modules, {"scrapling.fetchers": fake_mod}):
            sf.fetch_http_scrapling(
                "https://www.linkedin.com/jobs/view/1",
                cookies={"li_at": "dummy"},
                headers={"csrf-token": "ajax:1"},
            )
    kwargs = mock_fetcher.get.call_args.kwargs
    assert kwargs.get("cookies") == {"li_at": "dummy"}
    assert kwargs.get("headers", {}).get("csrf-token") == "ajax:1"


def test_browser_passes_solve_cloudflare_false_by_default() -> None:
    calls: list[dict] = []

    class FakeStealthy:
        @staticmethod
        def fetch(url, **kwargs):
            calls.append(kwargs)
            return SimpleNamespace(
                status=200,
                html_content=(
                    "<html><body><h1>Current Openings</h1>"
                    + ("job apply " * 800)
                    + "</body></html>"
                ),
                body=b"",
            )

    class FakeDynamic:
        @staticmethod
        def fetch(url, **kwargs):
            return SimpleNamespace(
                status=200,
                html_content=(
                    "<html><body><h1>Current Openings</h1>"
                    + ("job apply " * 800)
                    + "</body></html>"
                ),
                body=b"",
            )
    fake_mod = MagicMock()
    fake_mod.StealthyFetcher = FakeStealthy
    fake_mod.DynamicFetcher = FakeDynamic

    env = {
        "JOBHUNTER_SCRAPLING": "1",
        "JOBHUNTER_SCRAPLING_BROWSER": "stealth",
    }
    with patch.dict(os.environ, env, clear=False):
        os.environ.pop("JOBHUNTER_SCRAPLING_SOLVE_CF", None)
        with patch.object(sf, "scrapling_available", return_value=True):
            with patch.dict(sys.modules, {"scrapling.fetchers": fake_mod}):
                result = sf.fetch_browser_scrapling("https://example.com/")
    assert result.usable
    assert calls and calls[0].get("solve_cloudflare") is False


def test_grecaptcha_badge_not_challenge() -> None:
    """Ashby boards hide .grecaptcha-badge — must not count as a wall."""
    html = (
        "<html><head><style>.grecaptcha-badge { visibility: hidden; }</style></head>"
        "<body><script type='application/ld+json'>{\"@type\":\"JobPosting\"}</script>"
        + ("job listing " * 2000)
        + "</body></html>"
    )
    assert pw.looks_like_challenge_page(html) is False
    assert pw.looks_like_job_content(html) is True


def test_cf_challenge_still_detected() -> None:
    html = (
        "<html><head><title>Just a moment...</title></head>"
        "<body>cf-browser-verification /cdn-cgi/challenge-platform/h/b/orchestrate</body></html>"
    )
    assert pw.looks_like_challenge_page(html) is True


def test_cf_jsd_script_not_challenge_with_jobs() -> None:
    """Cloudflare JSD probe on a real Workable shell is not a wall."""
    html = (
        "<html><head><title>Tiger Analytics Inc. - Current Openings</title></head>"
        "<body><script src='/cdn-cgi/challenge-platform/scripts/jsd/main.js'></script>"
        "apply.workable.com current openings "
        + ("job " * 200)
        + "</body></html>"
    )
    assert pw.looks_like_challenge_page(html) is False


def test_thin_spa_shell_detected() -> None:
    html = '<html><body><div id="root"></div><script>window.__APP__={}</script></body></html>'
    assert pw.is_thin_spa_shell(html) is True


def test_http_thin_triggers_escalate_flag() -> None:
    thin = '<html><body><div id="root"></div>' + ("x" * 500) + "</body></html>"
    fake = SimpleNamespace(status=200, html_content=thin, body=b"")
    mock_fetcher = MagicMock()
    mock_fetcher.get.return_value = fake
    fake_mod = MagicMock()
    fake_mod.Fetcher = mock_fetcher
    with patch.object(sf, "scrapling_available", return_value=True):
        with patch.dict(sys.modules, {"scrapling.fetchers": fake_mod}):
            result = sf.fetch_http_scrapling("https://apply.workable.com/x/")
    assert result.usable
    assert result.thin is True
    assert result.ok is False


if __name__ == "__main__":
    test_solve_cloudflare_default_off()
    test_solve_cloudflare_opt_in()
    test_scrapling_disabled_via_env()
    test_fetch_http_unavailable_soft()
    test_fetch_http_ok_mocked()
    test_browser_passes_solve_cloudflare_false_by_default()
    test_grecaptcha_badge_not_challenge()
    test_cf_challenge_still_detected()
    test_cf_jsd_script_not_challenge_with_jobs()
    test_thin_spa_shell_detected()
    test_http_thin_triggers_escalate_flag()
    print("ok")
