#!/usr/bin/env python3
"""Smart SERP rotation + block detection for batch reresolve (manual CLI only).

Includes Google CSE + Google HTML (batch-only; discovery default stays HTML-only
without Google). Never solves CAPTCHA — rotates VPN and/or switches backends.
"""
from __future__ import annotations

import os
import re
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Callable
from urllib.error import HTTPError, URLError
from urllib.parse import unquote, urlencode, urlparse
from urllib.request import Request, urlopen

import resolve_apply_urls as rau

_CAPTCHA_RE = re.compile(
    r"(unusual\s+traffic|are\s+you\s+a\s+robot|captcha|recaptcha|"
    r"verify\s+you\s+are\s+human|g-recaptcha|cf-challenge|"
    r"attention\s+required|access\s+denied|enable\s+javascript|/sorry/)",
    re.I,
)
_GOOGLE_SORRY_RE = re.compile(r"/sorry/|unusual traffic from your computer", re.I)


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, str(default)).strip())
    except (TypeError, ValueError):
        return default


def max_vpn_rotations_per_backend() -> int:
    return max(0, _env_int("NORDVPN_MAX_ROTATIONS", 3))


def google_cooldown_block_threshold() -> int:
    return max(1, _env_int("GOOGLE_COOLDOWN_BLOCKS", 3))


def google_cooldown_minutes() -> int:
    return max(5, _env_int("GOOGLE_COOLDOWN_MINUTES", 45))


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def parse_iso_ts(raw: str | None) -> datetime | None:
    if not raw:
        return None
    try:
        return datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None


def google_in_cooldown(state: dict[str, Any]) -> bool:
    until = parse_iso_ts(state.get("google_cooldown_until"))
    if until is None:
        return False
    return datetime.now(timezone.utc) < until


def record_google_block(state: dict[str, Any]) -> None:
    n = int(state.get("google_consecutive_blocks") or 0) + 1
    state["google_consecutive_blocks"] = n
    counts = state.setdefault("backend_block_counts", {})
    if isinstance(counts, dict):
        counts["google"] = int(counts.get("google") or 0) + 1
    if n >= google_cooldown_block_threshold():
        mins = google_cooldown_minutes()
        until = datetime.now(timezone.utc) + timedelta(minutes=mins)
        state["google_cooldown_until"] = until.isoformat()
        state["google_cooldown_reason"] = f"{n}_consecutive_blocks"
        state["google_consecutive_blocks"] = 0


def record_google_success(state: dict[str, Any]) -> None:
    state["google_consecutive_blocks"] = 0


def record_backend_block(state: dict[str, Any], backend: str) -> None:
    counts = state.setdefault("backend_block_counts", {})
    if isinstance(counts, dict):
        counts[backend] = int(counts.get(backend) or 0) + 1


def record_backend_success(state: dict[str, Any], backend: str) -> None:
    if backend in ("google_cse", "google_html", "google"):
        record_google_success(state)


@dataclass
class SerpAttempt:
    urls: list[str] = field(default_factory=list)
    blocked: bool = False
    block_reason: str | None = None
    http_status: int | None = None
    final_url: str | None = None


def detect_serp_block(
    html: str | None,
    *,
    http_status: int | None = None,
    final_url: str = "",
    backend: str = "",
) -> str | None:
    """Return block reason string or None if page looks usable."""
    if http_status in (403, 429):
        return f"http_{http_status}"
    url_l = (final_url or "").lower()
    backend_l = (backend or "").lower()

    if "google" in backend_l or "google." in url_l:
        if "/sorry/" in url_l or (html and _GOOGLE_SORRY_RE.search(html[:12000])):
            return "google_sorry"
        if "consent.google" in url_l:
            return "google_consent"

    if not html or len(html) < 80:
        return "empty"
    head = html[:12000]

    if _CAPTCHA_RE.search(head):
        return "captcha"
    if backend_l == "bing" and "captcha" in head.lower()[:8000]:
        return "captcha"
    if backend_l == "brave_html" and "rate limit" in head.lower()[:4000]:
        return "rate_limit"
    return None


def parse_google_html(html: str) -> list[str]:
    found: list[str] = []
    seen: set[str] = set()

    def _add(raw: str) -> None:
        u = unquote(str(raw or "").strip())
        if not u.startswith("http"):
            return
        host = (urlparse(u).hostname or "").lower()
        if not host or any(
            x in host
            for x in ("google.", "gstatic.", "youtube.com", "schema.org", "w3.org")
        ):
            return
        if "/search" in u and "google" in host:
            return
        key = u.split("#")[0].lower()
        if key in seen:
            return
        seen.add(key)
        found.append(u)

    for m in re.finditer(r"/url\?q=([^&\"']+)", html or ""):
        _add(m.group(1))
    for m in re.finditer(r"[?&]url=(https?[^&\"']+)", html or ""):
        _add(m.group(1))
    for m in re.finditer(r'<a[^>]+href="(https?://[^"]+)"[^>]*>', html or "", re.I):
        _add(m.group(1))
    return found


def _http_get_meta(url: str, *, timeout: int = 20) -> tuple[str, str, int | None]:
    hdrs = {"User-Agent": rau.USER_AGENT, "Accept": "text/html"}
    req = Request(url, headers=hdrs)
    try:
        with urlopen(req, timeout=timeout) as resp:
            html = resp.read().decode("utf-8", errors="replace")
            final = resp.geturl() or url
            code = getattr(resp, "status", None) or 200
            return html, final, code
    except HTTPError as e:
        body = ""
        try:
            body = e.read().decode("utf-8", errors="replace")
        except Exception:
            pass
        return body, url, getattr(e, "code", None)
    except (URLError, TimeoutError, OSError, ValueError):
        return "", url, None


def fetch_google_html(query: str) -> SerpAttempt:
    url = "https://www.google.com/search?" + urlencode(
        {"q": query, "hl": "en", "num": "10"}
    )
    html, final_url, code = _http_get_meta(url, timeout=18)
    block = detect_serp_block(html, http_status=code, final_url=final_url, backend="google_html")
    if block:
        return SerpAttempt(blocked=True, block_reason=block, http_status=code, final_url=final_url)
    urls = parse_google_html(html)
    if not urls:
        return SerpAttempt(
            blocked=True,
            block_reason="empty_results",
            http_status=code,
            final_url=final_url,
        )
    return SerpAttempt(urls=urls, http_status=code, final_url=final_url)


def fetch_bing_html(query: str) -> SerpAttempt:
    url = "https://www.bing.com/search?" + urlencode({"q": query, "count": "10"})
    html, final_url, code = _http_get_meta(url, timeout=15)
    block = detect_serp_block(html, http_status=code, final_url=final_url, backend="bing")
    if block:
        return SerpAttempt(blocked=True, block_reason=block, http_status=code, final_url=final_url)
    urls = rau.search_bing_html(query)
    if not urls:
        return SerpAttempt(blocked=True, block_reason="empty_results", http_status=code)
    return SerpAttempt(urls=urls, http_status=code)


def fetch_brave_html(query: str) -> SerpAttempt:
    url = "https://search.brave.com/search?" + urlencode({"q": query})
    html, final_url, code = _http_get_meta(url, timeout=15)
    block = detect_serp_block(html, http_status=code, final_url=final_url, backend="brave_html")
    if block:
        return SerpAttempt(blocked=True, block_reason=block, http_status=code, final_url=final_url)
    urls = rau.search_brave_html(query)
    if not urls:
        return SerpAttempt(blocked=True, block_reason="empty_results", http_status=code)
    return SerpAttempt(urls=urls, http_status=code)


def fetch_duckduckgo(query: str) -> SerpAttempt:
    urls = rau.search_duckduckgo(query)
    if not urls:
        return SerpAttempt(blocked=True, block_reason="empty_results")
    return SerpAttempt(urls=urls)


def fetch_google_cse(query: str) -> SerpAttempt:
    keys = rau.load_search_keys()
    cse_keys = keys.get("google_cse_keys") or (
        [keys["google_cse_key"]] if keys.get("google_cse_key") else []
    )
    cx = keys.get("google_cse_cx")
    if not cse_keys or not cx or rau._CSE_QUOTA_EXHAUSTED:
        return SerpAttempt(blocked=True, block_reason="cse_unavailable")
    before = rau._CSE_QUOTA_EXHAUSTED
    urls = rau.search_google_cse(query, cse_keys, cx)
    if rau._CSE_QUOTA_EXHAUSTED and not before:
        return SerpAttempt(blocked=True, block_reason="cse_quota")
    if not urls:
        return SerpAttempt(blocked=True, block_reason="empty_results")
    return SerpAttempt(urls=urls)


def fetch_brave_api(query: str) -> SerpAttempt:
    keys = rau.load_search_keys()
    api_key = keys.get("brave")
    if not api_key:
        return SerpAttempt(blocked=True, block_reason="no_key")
    urls = rau.search_brave(query, api_key)
    if not urls:
        return SerpAttempt(blocked=True, block_reason="empty_results")
    return SerpAttempt(urls=urls)


def fetch_jsearch(query: str) -> SerpAttempt:
    keys = rau.load_search_keys()
    api_key = keys.get("jsearch")
    if not api_key:
        return SerpAttempt(blocked=True, block_reason="no_key")
    urls = rau.search_jsearch(query, api_key)
    if not urls:
        return SerpAttempt(blocked=True, block_reason="empty_results")
    return SerpAttempt(urls=urls)


BACKEND_FETCHERS: dict[str, Callable[[str], SerpAttempt]] = {
    "google_cse": fetch_google_cse,
    "google_html": fetch_google_html,
    "brave_html": fetch_brave_html,
    "bing": fetch_bing_html,
    "duckduckgo": fetch_duckduckgo,
    "brave": fetch_brave_api,
    "jsearch": fetch_jsearch,
}


def smart_backend_order(
    *,
    html_only: bool,
    include_google: bool,
    state: dict[str, Any],
) -> list[str]:
    """Backend order for Nord+Google batch mode."""
    keys = rau.load_search_keys()
    order: list[str] = []

    google_ok = include_google and not google_in_cooldown(state)
    if google_ok:
        cse_keys = keys.get("google_cse_keys") or (
            [keys["google_cse_key"]] if keys.get("google_cse_key") else []
        )
        if cse_keys and keys.get("google_cse_cx") and not rau._CSE_QUOTA_EXHAUSTED:
            order.append("google_cse")
        order.append("google_html")

    for name in ("brave_html", "bing", "duckduckgo"):
        order.append(name)

    if not html_only:
        if keys.get("brave"):
            order.append("brave")
        if keys.get("jsearch"):
            order.append("jsearch")

    # Dedupe while preserving order
    seen: set[str] = set()
    out: list[str] = []
    for n in order:
        if n in seen:
            continue
        seen.add(n)
        out.append(n)
    return out


def make_smart_rotating_search(
    *,
    html_only: bool,
    include_google: bool,
    state: dict[str, Any],
    rotator: Any | None,
    meta: dict[str, Any] | None = None,
    on_state_change: Callable[[], None] | None = None,
):
    """Build search fn with VPN rotation + Google cooldown (batch only)."""
    order = smart_backend_order(
        html_only=html_only,
        include_google=include_google,
        state=state,
    )
    max_rotations = max_vpn_rotations_per_backend()

    def _persist() -> None:
        if on_state_change:
            on_state_change()

    def _rotate_vpn() -> str | None:
        if rotator is None:
            return None
        country = rotator.rotate()
        if country and meta is not None:
            meta.setdefault("vpn_rotations", []).append(country)
            state["last_vpn_country"] = country
            state["vpn_rotation_idx"] = getattr(rotator, "index", 0)
        _persist()
        return country

    def _run_backend(name: str, query: str) -> SerpAttempt:
        fn = BACKEND_FETCHERS.get(name)
        if fn is None:
            return SerpAttempt(blocked=True, block_reason="unknown_backend")
        return fn(query)

    def search(query: str) -> list[str]:
        collected: list[str] = []
        if meta is not None:
            meta.setdefault("backends_tried", [])
            meta.setdefault("blocks", [])

        for name in order:
            if name in ("google_cse", "google_html") and google_in_cooldown(state):
                if meta is not None:
                    meta.setdefault("skipped_backends", []).append(
                        {"backend": name, "reason": "google_cooldown"}
                    )
                continue
            if name == "duckduckgo" and collected:
                continue

            rotations = 0
            while True:
                if meta is not None:
                    meta["last_backend"] = name
                attempt = _run_backend(name, query)
                if meta is not None:
                    meta["backends_tried"].append(name)

                if not attempt.blocked and attempt.urls:
                    record_backend_success(state, name)
                    _persist()
                    collected.extend(attempt.urls)
                    if rau.filter_candidate_urls(collected):
                        if meta is not None:
                            meta["winning_backend"] = name
                        return collected
                    break

                reason = attempt.block_reason or "blocked"
                if meta is not None:
                    meta["blocks"].append({"backend": name, "reason": reason})
                record_backend_block(state, name)
                if name in ("google_cse", "google_html"):
                    record_google_block(state)
                    _persist()

                if rotator is not None and rotations < max_rotations:
                    country = _rotate_vpn()
                    if country:
                        rotations += 1
                        time.sleep(1.5)
                        continue
                break

        return collected

    return search
