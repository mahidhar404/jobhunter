#!/usr/bin/env python3
"""Side-by-side bench: legacy urllib(+pw) vs Scrapling cascade.

Same ~8 discovery URLs as the prior measurement. Never solves CAPTCHA.
Writes ``scripts/scrapling_bench_results.json``.

Usage:
  unset PLAYWRIGHT_BROWSERS_PATH   # or ~/Library/Caches/ms-playwright
  .venv/bin/python3 scripts/bench_scrapling_fetch.py
"""
from __future__ import annotations

import json
import os
import statistics
import sys
import time
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from pw_fetch_html import (  # noqa: E402
    ensure_playwright_browsers_path,
    fetch_html_playwright,
    is_thin_spa_shell,
    looks_like_challenge_page,
    looks_like_job_content,
)
from scrapling_fetch import (  # noqa: E402
    fetch_browser_scrapling,
    fetch_http_scrapling,
    scrapling_available,
    solve_cloudflare_enabled,
)

BENCH_URLS = [
    ("greenhouse", "https://boards.greenhouse.io/warp"),
    ("greenhouse", "https://boards.greenhouse.io/raft"),
    ("lever", "https://jobs.lever.co/zoox"),
    ("lever", "https://jobs.lever.co/shieldai"),
    ("ashby", "https://jobs.ashbyhq.com/ScribdInc"),
    ("ashby", "https://jobs.ashbyhq.com/Lambda"),
    ("builtin", "https://builtin.com/jobs"),
    ("workable", "https://apply.workable.com/tiger-analytics/"),
]

USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
)


def _score(html: str | None, *, status=None, backend: str, error=None, t0: float) -> dict:
    challenge = bool(html) and looks_like_challenge_page(html)
    thin = bool(html) and is_thin_spa_shell(html)
    job_like = bool(html) and looks_like_job_content(html) and not challenge
    # Thin SPA shells (Workable ~7k) are not discovery successes — need hydrate.
    success = bool(html) and not challenge and not thin and job_like
    return {
        "backend": backend,
        "success": success,
        "status": status,
        "error": error,
        "html_len": len(html or ""),
        "job_like": job_like,
        "challenge": challenge,
        "thin": thin,
        "latency_ms": int((time.perf_counter() - t0) * 1000),
    }


def legacy_fetch(url: str) -> dict:
    """urllib then Playwright — Scrapling disabled path."""
    t0 = time.perf_counter()
    try:
        req = Request(url, headers={"User-Agent": USER_AGENT})
        with urlopen(req, timeout=25) as resp:
            html = resp.read().decode("utf-8", errors="replace")
            status = getattr(resp, "status", 200) or 200
    except HTTPError as exc:
        return _score(None, status=exc.code, backend="urllib", error=str(exc), t0=t0)
    except URLError as exc:
        return _score(None, backend="urllib", error=str(exc), t0=t0)

    if looks_like_challenge_page(html) or is_thin_spa_shell(html):
        # Match prior bench: try PW on soft miss
        pw = fetch_html_playwright(url)
        if pw:
            out = _score(pw, status=200, backend="playwright", t0=t0)
            out["path"] = "legacy_urllib_then_pw"
            return out
        out = _score(html, status=status, backend="urllib_challenge", t0=t0)
        out["path"] = "legacy_urllib_then_pw"
        return out
    out = _score(html, status=status, backend="urllib", t0=t0)
    out["path"] = "legacy_urllib_then_pw"
    return out


def scrapling_fetch(url: str) -> dict:
    t0 = time.perf_counter()
    http = fetch_http_scrapling(url, timeout=25.0)
    if http.ok and http.html:
        out = _score(http.html, status=http.status, backend=http.backend, t0=t0)
        out["path"] = "scrapling"
        return out
    if http.status in (404, 410):
        out = _score(None, status=http.status, backend=http.backend, error="not_found", t0=t0)
        out["path"] = "scrapling"
        return out
    browser = fetch_browser_scrapling(url, timeout_ms=40000)
    if browser.usable and browser.html:
        out = _score(
            browser.html,
            status=browser.status,
            backend=browser.backend,
            error=browser.error,
            t0=t0,
        )
        out["path"] = "scrapling"
        return out
    # Soft keep HTTP non-challenge
    if http.usable and http.html:
        out = _score(http.html, status=http.status, backend=http.backend, t0=t0)
        out["path"] = "scrapling"
        return out
    out = _score(
        None,
        status=browser.status or http.status,
        backend=browser.backend or http.backend,
        error=browser.error or http.error,
        t0=t0,
    )
    out["path"] = "scrapling"
    out["scrapling_failed"] = True
    out["challenge"] = bool(browser.challenge or http.challenge)
    return out


def main() -> None:
    ensure_playwright_browsers_path()
    # Force CAPTCHA off for the bench.
    os.environ.pop("JOBHUNTER_SCRAPLING_SOLVE_CF", None)

    camoufox = any(
        Path.home().joinpath(p).exists()
        for p in (
            "Library/Caches/camoufox",
            ".cache/camoufox",
            ".scrapling",
        )
    )
    meta = {
        "scrapling_available": scrapling_available(),
        "scrapling_install_camoufox": camoufox,
        "ms_playwright_cache": bool(
            (Path.home() / "Library/Caches/ms-playwright").is_dir()
            or (Path.home() / ".cache/ms-playwright").is_dir()
        ),
        "playwright_browsers_path": os.environ.get("PLAYWRIGHT_BROWSERS_PATH"),
        "solve_cloudflare": solve_cloudflare_enabled(),
        "note": "CAPTCHA solve disabled; concurrency=1",
    }

    rows = []
    for kind, url in BENCH_URLS:
        print(f"=== {kind} {url}", flush=True)
        legacy = legacy_fetch(url)
        print(
            f"  legacy  ok={legacy['success']} be={legacy['backend']} "
            f"ms={legacy['latency_ms']} len={legacy['html_len']}",
            flush=True,
        )
        scrap = scrapling_fetch(url)
        print(
            f"  scrapling ok={scrap['success']} be={scrap['backend']} "
            f"ms={scrap['latency_ms']} len={scrap['html_len']} err={scrap.get('error')}",
            flush=True,
        )
        rows.append({"kind": kind, "url": url, "legacy": legacy, "scrapling": scrap})

    leg_ok = sum(1 for r in rows if r["legacy"]["success"])
    sc_ok = sum(1 for r in rows if r["scrapling"]["success"])
    both = [
        r["scrapling"]["latency_ms"] - r["legacy"]["latency_ms"]
        for r in rows
        if r["legacy"]["success"] and r["scrapling"]["success"]
    ]
    scrapling_only = [
        r["url"] for r in rows if r["scrapling"]["success"] and not r["legacy"]["success"]
    ]
    legacy_only = [
        r["url"] for r in rows if r["legacy"]["success"] and not r["scrapling"]["success"]
    ]
    summary = {
        "n": len(rows),
        "legacy_success": leg_ok,
        "scrapling_success": sc_ok,
        "legacy_success_rate": leg_ok / len(rows),
        "scrapling_success_rate": sc_ok / len(rows),
        "legacy_median_ms": int(statistics.median(r["legacy"]["latency_ms"] for r in rows)),
        "scrapling_median_ms": int(
            statistics.median(r["scrapling"]["latency_ms"] for r in rows)
        ),
        "scrapling_minus_legacy_ms_when_both_ok": both,
        "scrapling_only_wins": scrapling_only,
        "legacy_only_wins": legacy_only,
    }
    out = {"meta": meta, "urls": rows, "summary": summary}
    path = ROOT / "scrapling_bench_results.json"
    path.write_text(json.dumps(out, indent=2) + "\n")
    print("\nSUMMARY", json.dumps(summary, indent=2))
    print(f"wrote {path}")


if __name__ == "__main__":
    main()
