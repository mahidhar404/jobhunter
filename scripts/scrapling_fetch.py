#!/usr/bin/env python3
"""Optional Scrapling-backed HTML fetch for discovery / JD extract.

Tries Scrapling first when installed (``pip install "scrapling[fetchers]"``),
then callers fall back to urllib / ``pw_fetch_html``. Never enables Cloudflare
CAPTCHA solving unless ``JOBHUNTER_SCRAPLING_SOLVE_CF=1``.

Env:
  JOBHUNTER_SCRAPLING=0              disable Scrapling (legacy only)
  JOBHUNTER_SCRAPLING_SOLVE_CF=1     allow StealthyFetcher solve_cloudflare
                                     (DEFAULT OFF — PLAYBOOK: never solve CAPTCHA)
  JOBHUNTER_SCRAPLING_BROWSER=stealth|dynamic|auto
                                     browser escalate mode (default: auto)

Usage:
  from scrapling_fetch import fetch_html_scrapling, scrapling_available
  html = fetch_html_scrapling(url)  # None if unavailable / failed
"""
from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from typing import Callable

# Reuse challenge / SPA heuristics from Playwright helper when available.
try:
    from pw_fetch_html import (
        ensure_playwright_browsers_path,
        is_thin_spa_shell,
        looks_like_challenge_page,
        looks_like_job_content,
    )
except ImportError:  # pragma: no cover - same package dir in production

    def looks_like_challenge_page(html: str | None) -> bool:  # type: ignore[misc]
        if not html or len(html) < 50:
            return True
        blob = html[:8000].lower()
        return any(
            m in blob
            for m in (
                "cf-browser-verification",
                "challenge-platform",
                "attention required",
                "just a moment",
            )
        )

    def looks_like_job_content(html: str | None) -> bool:  # type: ignore[misc]
        if not html:
            return False
        low = html[:20000].lower()
        return any(s in low for s in ("jobposting", "ashbyhq", "greenhouse", "opening"))

    def is_thin_spa_shell(html: str | None) -> bool:  # type: ignore[misc]
        return not html or (len(html) < 10000 and not looks_like_job_content(html))

    def ensure_playwright_browsers_path() -> str | None:  # type: ignore[misc]
        return None


LogFn = Callable[[str], None]


@dataclass
class FetchResult:
    """HTML plus soft metadata for pacing / fallback decisions."""

    html: str | None = None
    status: int | None = None
    backend: str = "none"
    challenge: bool = False
    thin: bool = False
    error: str | None = None
    url: str | None = None  # final URL when the fetcher reports one

    @property
    def ok(self) -> bool:
        return bool(self.html) and not self.challenge and not self.thin

    @property
    def usable(self) -> bool:
        """HTML present and not a hard challenge wall (thin SPA may still count)."""
        return bool(self.html) and not self.challenge


def scrapling_available() -> bool:
    """True when Scrapling fetchers import and are not env-disabled."""
    flag = (os.environ.get("JOBHUNTER_SCRAPLING") or "1").strip().lower()
    if flag in ("0", "false", "no", "off"):
        return False
    try:
        from scrapling.fetchers import Fetcher  # noqa: F401

        return True
    except ImportError:
        return False


def solve_cloudflare_enabled() -> bool:
    """CAPTCHA / Turnstile solving — OFF unless explicitly opted in."""
    flag = (os.environ.get("JOBHUNTER_SCRAPLING_SOLVE_CF") or "").strip().lower()
    return flag in ("1", "true", "yes", "on")


def _browser_mode() -> str:
    mode = (os.environ.get("JOBHUNTER_SCRAPLING_BROWSER") or "auto").strip().lower()
    if mode in ("stealth", "dynamic", "auto"):
        return mode
    return "auto"


def _log_default(msg: str) -> None:
    print(f"scrapling_fetch: {msg}", file=sys.stderr, flush=True)


def _response_html(resp) -> str | None:
    """Extract HTML string from a Scrapling Response."""
    if resp is None:
        return None
    html_content = getattr(resp, "html_content", None)
    if html_content is not None:
        text = str(html_content)
        if text.strip():
            return text
    body = getattr(resp, "body", None)
    if isinstance(body, bytes) and body:
        return body.decode("utf-8", errors="replace")
    if isinstance(body, str) and body.strip():
        return body
    return None


def _response_status(resp) -> int | None:
    status = getattr(resp, "status", None)
    if status is None:
        status = getattr(resp, "status_code", None)
    try:
        return int(status) if status is not None else None
    except (TypeError, ValueError):
        return None


def _classify_html(html: str | None, *, status: int | None, backend: str) -> FetchResult:
    """Apply challenge / thin-SPA heuristics; keep usable job HTML."""
    if not html:
        return FetchResult(html=None, status=status, backend=backend, error="empty")
    if looks_like_challenge_page(html):
        return FetchResult(
            html=None,
            status=status,
            backend=backend,
            challenge=True,
        )
    thin = is_thin_spa_shell(html)
    # Prefer keeping rich job HTML even if borderline thin.
    if thin and looks_like_job_content(html) and len(html) >= 15000:
        thin = False
    return FetchResult(
        html=html,
        status=status or 200,
        backend=backend,
        thin=thin,
    )


def fetch_http_scrapling(
    url: str,
    *,
    timeout: float = 20.0,
    cookies: dict[str, str] | None = None,
    headers: dict[str, str] | None = None,
    log: LogFn | None = None,
) -> FetchResult:
    """Fast HTTP via Scrapling ``Fetcher`` (chrome TLS impersonation).

    Optional ``cookies`` / ``headers`` (e.g. LinkedIn ``li_at``) are forwarded
    to Fetcher.get. Never log cookie values.
    """
    _log = log or _log_default
    if not url or not str(url).startswith(("http://", "https://")):
        return FetchResult(error="bad_url")
    if not scrapling_available():
        return FetchResult(error="unavailable")

    try:
        from scrapling.fetchers import Fetcher
    except ImportError:
        return FetchResult(error="unavailable")

    kwargs: dict = {
        "impersonate": "chrome",
        "stealthy_headers": True,
        "timeout": timeout,
    }
    if cookies:
        kwargs["cookies"] = dict(cookies)
    if headers:
        kwargs["headers"] = dict(headers)

    try:
        resp = Fetcher.get(url, **kwargs)
    except Exception as exc:
        _log(f"http failed for {url}: {exc}")
        return FetchResult(backend="scrapling_http", error=str(exc))

    status = _response_status(resp)
    html = _response_html(resp)
    final_url = str(getattr(resp, "url", None) or url)
    if status == 429:
        _log(f"http 429 for {url}")
        return FetchResult(html=None, status=429, backend="scrapling_http", url=final_url)
    if status is not None and status >= 400:
        _log(f"http status {status} for {url}")
        return FetchResult(html=None, status=status, backend="scrapling_http", url=final_url)
    result = _classify_html(html, status=status, backend="scrapling_http")
    result.url = final_url
    if result.challenge:
        _log(f"challenge page via http for {url}")
    elif result.thin:
        _log(f"thin SPA shell via http for {url} ({len(html or '')} chars)")
    elif result.html:
        _log(f"http ok {url} ({len(result.html)} chars)")
    return result


def fetch_browser_scrapling(
    url: str,
    *,
    timeout_ms: int = 25000,
    log: LogFn | None = None,
) -> FetchResult:
    """Escalate to StealthyFetcher / DynamicFetcher (no CAPTCHA by default).

    Requires ``scrapling install`` browser binaries. Soft-fails if missing.
    """
    _log = log or _log_default
    if not url or not str(url).startswith(("http://", "https://")):
        return FetchResult(error="bad_url")
    if not scrapling_available():
        return FetchResult(error="unavailable")

    ensure_playwright_browsers_path()
    mode = _browser_mode()
    solve_cf = solve_cloudflare_enabled()

    order: list[str] = []
    if mode == "stealth":
        order = ["stealth"]
    elif mode == "dynamic":
        order = ["dynamic"]
    else:
        # auto: Dynamic first for SPA boards (Ashby/Workable), then Stealthy
        # for soft-blocked pages. Stealthy alone often returns thin shells.
        order = ["dynamic", "stealth"]

    last = FetchResult(error="no_backend")
    for name in order:
        try:
            if name == "stealth":
                from scrapling.fetchers import StealthyFetcher

                kwargs = {
                    "headless": True,
                    "network_idle": True,
                    "timeout": int(timeout_ms),
                    "solve_cloudflare": bool(solve_cf),
                }
                if solve_cf:
                    _log(
                        "WARNING: JOBHUNTER_SCRAPLING_SOLVE_CF=1 — "
                        "Cloudflare solve enabled (CAPTCHA path)"
                    )
                resp = StealthyFetcher.fetch(url, **kwargs)
                backend = "scrapling_stealth"
            else:
                from scrapling.fetchers import DynamicFetcher

                resp = DynamicFetcher.fetch(
                    url,
                    headless=True,
                    network_idle=True,
                    timeout=int(timeout_ms),
                )
                backend = "scrapling_dynamic"
        except ImportError:
            last = FetchResult(error="unavailable")
            continue
        except Exception as exc:
            _log(f"{name} failed for {url}: {exc}")
            last = FetchResult(backend=f"scrapling_{name}", error=str(exc))
            continue

        status = _response_status(resp)
        html = _response_html(resp)
        result = _classify_html(html, status=status, backend=backend)
        # Browser already rendered — accept non-challenge HTML even if "thin"
        # relative to HTTP thresholds (rendered boards can be compact).
        if result.challenge or not result.html:
            _log(f"{name} challenge/empty for {url}")
            last = FetchResult(
                html=None,
                status=status,
                backend=backend,
                challenge=True,
                error=result.error,
            )
            continue
        # Prefer richer result: if still thin after Dynamic, try next backend.
        if result.thin and name != order[-1]:
            _log(f"{name} still thin for {url} ({len(result.html)} chars); trying next")
            last = result
            continue
        _log(f"{name} ok {url} ({len(result.html)} chars)")
        result.thin = False
        return result

    # Best effort: return last non-challenge HTML even if thin.
    if last.usable and last.html:
        last.thin = False
        return last
    return last


def fetch_html_scrapling(
    url: str,
    *,
    escalate: bool = True,
    timeout: float = 20.0,
    timeout_ms: int = 25000,
    log: LogFn | None = None,
) -> str | None:
    """Convenience: HTTP Scrapling, optionally escalate to browser fetchers.

    Returns HTML string or None. Does not call urllib / Playwright — wire those
    in the caller so existing pacing and CLI paths stay intact.
    """
    result = fetch_http_scrapling(url, timeout=timeout, log=log)
    if result.ok and result.html:
        return result.html
    if not escalate:
        # Keep usable non-challenge HTML even when thin if escalate is off.
        return result.html if result.usable else None
    # Escalate on empty, challenge, thin SPA, or rate-limit — not on hard 404.
    if result.status in (404, 410):
        return None
    browser = fetch_browser_scrapling(url, timeout_ms=timeout_ms, log=log)
    if browser.usable and browser.html:
        return browser.html
    # Soft keep: HTTP had usable (non-challenge) HTML but browser failed.
    if result.usable and result.html:
        return result.html
    return None


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("usage: scrapling_fetch.py URL", file=sys.stderr)
        sys.exit(2)
    out = fetch_html_scrapling(sys.argv[1])
    if out is None:
        sys.exit(1)
    sys.stdout.write(out)
