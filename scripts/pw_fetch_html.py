#!/usr/bin/env python3
"""Headless Chromium HTML fetch for JS-rendered / rate-limited pages.

Used as a fallback after plain HTTP fails (Built In 429s, thin JS career
pages). Prefer ``scripts/scrapling_fetch.py`` (Stealthy/Dynamic) when Scrapling
is installed; this module remains the Playwright last resort. Never solves
CAPTCHA; never touches Workday/iCIMS bypass.

Usage:
  from pw_fetch_html import fetch_html_playwright
  html = fetch_html_playwright(url)
"""
from __future__ import annotations

import os
import platform
import re
import sys
from pathlib import Path

# Challenge / block heuristics live in block_page.py (shared with JD backfill).
try:
    from block_page import (  # noqa: E402
        classify_page_content,
        looks_like_challenge_page as _block_page_looks_like_challenge,
        looks_like_job_content as _block_page_looks_like_job,
    )
except ImportError:  # pragma: no cover — same package dir in production
    classify_page_content = None  # type: ignore[assignment]
    _block_page_looks_like_challenge = None  # type: ignore[assignment]
    _block_page_looks_like_job = None  # type: ignore[assignment]

# Fallback regexes if block_page is unavailable (tests / partial checkout).
_STRONG_CHALLENGE_RE = re.compile(
    r"(cf-browser-verification"
    r"|/cdn-cgi/challenge-platform/(?!scripts/jsd/)"
    r"|cf-turnstile\b"
    r"|attention\s+required|access\s+denied|suspicious\s+activity"
    r"|unusual\s+traffic"
    r"|just\s+a\s+moment\.{0,3}\s*</title>"
    r"|checking\s+your\s+browser(\s+before\s+accessing)?"
    r"|enable\s+javascript\s+and\s+cookies\s+to\s+continue"
    r"|ddos-guard|sucuri\s+website\s+firewall"
    r"|please\s+verify\s+you\s+are\s+a\s+human"
    r"|<title[^>]*>\s*robot\s+check)",
    re.I,
)

_FALSE_POSITIVE_RE = re.compile(
    r"\.grecaptcha-badge\s*\{[^}]*\}"
    r"|grecaptcha-badge"
    r"|www\.google\.com/recaptcha/api\.js"
    r"|recaptcha/releases/"
    r"|/cdn-cgi/challenge-platform/scripts/jsd/"
    r"|wjb_acp_turnstile_captcha_enabled"
    r"|\"recaptcha\"\s*:\s*false",
    re.I,
)

_JOB_SIGNAL_RE = re.compile(
    r"(jobposting|job[_-]?listing|job[_-]?post"
    r"|current\s+openings|view\s+jobs|all\s+jobs"
    r"|boards\.greenhouse|jobs\.lever\.co|jobs\.ashbyhq"
    r"|apply\.workable|smartrecruiters|greenhouse\.io"
    r"|data-job|job-title|opening-title"
    r"|\"@type\"\s*:\s*\"JobPosting\")",
    re.I,
)


def resolve_chromium_executable() -> str | None:
    """Prefer an existing Chromium / Chrome-for-Testing / system Chrome binary."""
    env = (os.environ.get("PLAYWRIGHT_CHROMIUM_EXECUTABLE") or "").strip()
    if env and Path(env).exists():
        return env

    machine = platform.machine().lower()
    prefer = ["arm64", "x64"] if machine in ("arm64", "aarch64") else ["x64", "arm64"]

    search_roots: list[Path] = []
    env_browsers = (os.environ.get("PLAYWRIGHT_BROWSERS_PATH") or "").strip()
    if env_browsers:
        search_roots.append(Path(env_browsers).expanduser())
    for default in (
        Path.home() / "Library/Caches/ms-playwright",
        Path.home() / ".cache/ms-playwright",
        Path.home() / "AppData/Local/ms-playwright",
    ):
        if default not in search_roots:
            search_roots.append(default)

    candidates: list[tuple[str, Path]] = []
    for browsers in search_roots:
        if not browsers.is_dir():
            continue
        roots = sorted(browsers.glob("chromium-*"), reverse=True)
        for arch in prefer:
            for root in roots:
                cand = (
                    root
                    / f"chrome-mac-{arch}"
                    / "Google Chrome for Testing.app"
                    / "Contents"
                    / "MacOS"
                    / "Google Chrome for Testing"
                )
                if cand.is_file():
                    candidates.append((arch, cand))
                for linux_name in (f"chrome-linux-{arch}", "chrome-linux"):
                    linux_cand = root / linux_name / "chrome"
                    if linux_cand.is_file():
                        candidates.append(
                            (arch if "arm" in linux_name else "x64", linux_cand)
                        )
                for win_name in (f"chrome-win64", "chrome-win", f"chrome-win-{arch}"):
                    win_cand = root / win_name / "chrome.exe"
                    if win_cand.is_file():
                        candidates.append(("x64", win_cand))

    for arch in prefer:
        for a, cand in candidates:
            if a == arch:
                return str(cand)

    # System Chrome / Chromium. Orange Pi prod has /usr/bin/chromium and no
    # Playwright browser cache; executable_path avoids the missing-browser banner.
    for system in (
        Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe"),
        Path(r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe"),
        Path.home() / "AppData/Local/Google/Chrome/Application/chrome.exe",
        Path("/usr/bin/chromium"),
        Path("/usr/bin/chromium-browser"),
        Path("/usr/bin/google-chrome"),
        Path("/usr/bin/google-chrome-stable"),
    ):
        if system.is_file():
            return str(system)

    try:
        from playwright.sync_api import sync_playwright

        with sync_playwright() as p:
            exe = p.chromium.executable_path
            if exe and Path(exe).exists():
                if machine in ("arm64", "aarch64") and "chrome-mac-x64" in str(exe):
                    return None
                return exe
    except Exception:
        pass
    return None


def ensure_playwright_browsers_path() -> str | None:
    """Point PLAYWRIGHT_BROWSERS_PATH at a cache that has Chromium.

    Cursor sandboxes sometimes set a temp cache missing chromium-1234 after a
    Playwright 1.62 bump. Prefer the user cache when the env path is empty or
    broken so Scrapling Dynamic/Stealthy and pw_fetch can launch.
    """
    candidates: list[Path] = []
    env = (os.environ.get("PLAYWRIGHT_BROWSERS_PATH") or "").strip()
    if env:
        candidates.append(Path(env).expanduser())
    for default in (
        Path.home() / "Library/Caches/ms-playwright",
        Path.home() / ".cache/ms-playwright",
    ):
        if default not in candidates:
            candidates.append(default)

    def _has_chromium(root: Path) -> bool:
        if not root.is_dir():
            return False
        return any(root.glob("chromium-*/**/Google Chrome for Testing")) or any(
            root.glob("chromium-*/chrome-linux*/chrome")
        )

    for root in candidates:
        if _has_chromium(root):
            os.environ["PLAYWRIGHT_BROWSERS_PATH"] = str(root)
            return str(root)

    # Fall back to first existing dir so install tips stay coherent.
    for root in candidates:
        if root.is_dir():
            os.environ["PLAYWRIGHT_BROWSERS_PATH"] = str(root)
            return str(root)
    return None


def looks_like_job_content(html: str | None) -> bool:
    """True when HTML has ATS/job-board signals worth keeping."""
    if _block_page_looks_like_job is not None:
        return bool(_block_page_looks_like_job(html))
    if not html or len(html) < 200:
        return False
    return bool(_JOB_SIGNAL_RE.search(html[:50000]))


def looks_like_challenge_page(html: str | None) -> bool:
    """True for bot walls / interstitials — not cosmetic reCAPTCHA badges."""
    if _block_page_looks_like_challenge is not None:
        return bool(_block_page_looks_like_challenge(html))
    if not html or len(html) < 50:
        return True
    cleaned = _FALSE_POSITIVE_RE.sub(" ", html)
    head = cleaned[:12000]
    if not _STRONG_CHALLENGE_RE.search(head):
        return False
    # Strong marker + substantial job content → keep (widget on real board).
    if len(html) >= 12000 and looks_like_job_content(html):
        return False
    return True


def is_thin_spa_shell(html: str | None) -> bool:
    """True when HTML looks like an unhydrated SPA shell (needs browser)."""
    if not html:
        return True
    n = len(html)
    if n >= 40000 and looks_like_job_content(html):
        return False
    if n >= 20000 and looks_like_job_content(html):
        return False
    # Sub-12k responses are almost always unhydrated ATS shells
    # (Workable ~7k) even when the title says "Current Openings".
    if n < 12000:
        return True
    low = html[:20000].lower()
    spa_markers = (
        'id="root"',
        "id='root'",
        'id="app"',
        "id='app'",
        'id="__next"',
        "__next_data__",
        "window.__",
        "ng-app",
        "data-reactroot",
    )
    has_spa = any(m in low for m in spa_markers)
    if has_spa and n < 20000 and not looks_like_job_content(html):
        return True
    if has_spa and n < 16000:
        return True
    return False


def fetch_html_playwright(
    url: str,
    *,
    timeout_ms: int = 25000,
    log=None,
) -> str | None:
    """Return rendered page HTML, or None on failure / challenge page.

    Launches one headless Chromium context per call and always closes it.
    """
    _log = log or (lambda msg: print(f"pw_fetch: {msg}", file=sys.stderr, flush=True))
    if not url or not str(url).startswith(("http://", "https://")):
        return None

    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        _log("playwright not installed")
        return None

    ensure_playwright_browsers_path()
    exe = resolve_chromium_executable()
    try:
        with sync_playwright() as p:
            launch_kwargs: dict = {
                "headless": True,
                "args": ["--disable-blink-features=AutomationControlled"],
            }
            if exe:
                launch_kwargs["executable_path"] = exe
            browser = p.chromium.launch(**launch_kwargs)
            try:
                context = browser.new_context(
                    user_agent=(
                        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                        "AppleWebKit/537.36 (KHTML, like Gecko) "
                        "Chrome/120.0.0.0 Safari/537.36"
                    ),
                    viewport={"width": 1280, "height": 900},
                )
                try:
                    page = context.new_page()
                    page.set_default_timeout(timeout_ms)
                    page.goto(url, wait_until="domcontentloaded", timeout=timeout_ms)
                    try:
                        page.wait_for_load_state(
                            "networkidle", timeout=min(8000, timeout_ms)
                        )
                    except Exception:
                        pass  # networkidle often never settles; DOM is enough
                    html = page.content()
                finally:
                    context.close()
            finally:
                browser.close()

            if looks_like_challenge_page(html):
                _log(f"challenge/interstitial detected for {url}")
                return None
            _log(f"ok {url} ({len(html)} chars)")
            return html
    except Exception as exc:
        _log(f"failed for {url}: {exc}")
        return None


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("usage: pw_fetch_html.py URL", file=sys.stderr)
        sys.exit(2)
    out = fetch_html_playwright(sys.argv[1])
    if out is None:
        sys.exit(1)
    sys.stdout.write(out)
