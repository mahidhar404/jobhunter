#!/usr/bin/env python3
"""HTTP client for listing conditional GET + eTLD+1 rate buckets."""
from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen

from http_cache import body_hash, get_entry, normalize_url, update_validators
from http_decode import ACCEPT_ENCODING, decode_http_body
from poll_backoff import (
    http_should_retry,
    is_permanent_http_status,
    sleep_http_backoff,
)

USER_AGENT = "Mozilla/5.0 (compatible; job-hunter-agent/1.0)"
WWR_ETAG_DISABLE_AFTER = 3


@dataclass
class FetchResult:
    status: int
    body: bytes | None
    was_304: bool
    etag: str | None = None
    last_modified: str | None = None
    bytes_wire: int = 0
    bytes_plain: int = 0
    content_encoding: str | None = None
    duration_ms: int = 0
    validator_sent: bool = False
    validator_type: str = "none"
    etag_changed: bool = False
    body_hash_changed: bool = False
    etag_useless_streak: int = 0


def listing_conditional_enabled() -> bool:
    raw = (os.environ.get("JOBHUNTER_LISTING_CONDITIONAL") or "").strip().lower()
    return raw in ("1", "true", "yes", "on")


def etld1(host: str) -> str:
    """Registrable domain for rate buckets."""
    if not host:
        return ""
    host = host.lower().strip(".")
    parts = host.split(".")
    if len(parts) <= 2:
        return host
    # Common multi-part TLDs
    if parts[-2] in ("co", "com", "org", "net") and parts[-1] in ("uk", "jp", "au"):
        return ".".join(parts[-3:])
    return ".".join(parts[-2:])


# Per eTLD+1 token buckets (tokens per minute)
BUCKET_RATES: dict[str, float] = {
    "greenhouse.io": 60.0,
    # Lever megaboards (jobgether-class) are heavy; stay below GH concurrency.
    "lever.co": 30.0,
    "ashbyhq.com": 60.0,
    "smartrecruiters.com": 60.0,
    "recruitee.com": 10.0,
    "personio.de": 10.0,
    "breezy.hr": 10.0,
    "bamboohr.com": 10.0,
    "applytojob.com": 10.0,
    "pinpointhq.com": 10.0,
    "teamtailor.com": 10.0,
    "remoteok.com": 1.0,  # ~1/s crawl-delay
}


class TokenBucket:
    """Simple token bucket keyed by eTLD+1."""

    def __init__(self) -> None:
        self._tokens: dict[str, float] = {}
        self._last: dict[str, float] = {}

    def _rate(self, key: str) -> float:
        return BUCKET_RATES.get(key, 30.0)

    def try_acquire(self, key: str) -> bool:
        now = time.monotonic()
        rate = self._rate(key)
        cap = max(rate, 1.0)
        last = self._last.get(key, now)
        tokens = min(cap, self._tokens.get(key, cap) + (now - last) * (rate / 60.0))
        self._last[key] = now
        if tokens >= 1.0:
            self._tokens[key] = tokens - 1.0
            return True
        self._tokens[key] = tokens
        return False

    def wait_ms_for(self, key: str) -> int:
        if self.try_acquire(key):
            return 0
        rate = self._rate(key)
        wait_s = 60.0 / max(rate, 0.1)
        return int(wait_s * 1000)


_GLOBAL_BUCKET = TokenBucket()


def get_bucket() -> TokenBucket:
    return _GLOBAL_BUCKET


def _decompress(raw: bytes, encoding: str | None) -> bytes:
    return decode_http_body(raw, encoding)



def _body_is_listing_feed(body: bytes, content_type: str | None) -> bool:
    """True when a listing response is JSON or an XML/RSS job feed.

    HTML career shells (Webflow on a Teamtailor host, bot interstitials)
    must not be stored as ETags. A later 304 would treat that shell as a
    fully synced empty board.
    """
    ctype = (content_type or "").lower()
    if "html" in ctype:
        return False
    sample = (body or b"").lstrip()[:800].lower()
    if not sample:
        return False
    if sample[:1] in (b"{", b"["):
        return True
    if sample[:1] != b"<":
        return False
    return (
        sample.startswith(b"<?xml")
        or b"<rss" in sample
        or b"<feed" in sample
        or b"<workzag-jobs" in sample
        or b"<positions" in sample
        or b"<position>" in sample
    )


def _note_listing_304(url: str, entry: dict) -> None:
    """Count listing 304s so a sticky ETag eventually forces a body GET.

    Greenhouse started this heal. The same weak-ETag pattern shows up on
    Pinpoint, Teamtailor, Lever, and Ashby: the board stays
    ``skipped_304`` while a relevant posting never lands in jobs.db.
    """
    try:
        streak = int((entry or {}).get("etag_useless_streak") or 0) + 1
    except (TypeError, ValueError):
        streak = 1
    try:
        update_validators(url, etag_useless_streak=streak)
    except Exception:
        pass


def _note_greenhouse_304(url: str, platform: str | None, entry: dict) -> None:
    """Greenhouse-only wrapper kept for callers that have not moved yet."""
    if (platform or "").strip().lower() != "greenhouse":
        return
    _note_listing_304(url, entry)


def fetch_conditional(
    url: str,
    *,
    url_class: str = "listing_peek",
    platform: str | None = None,
    source_id: str | None = None,
    unit_id: str | None = None,
    force_body: bool = False,
    headers_extra: dict | None = None,
) -> FetchResult:
    """Listing-only conditional GET. Returns body bytes (None on 304)."""
    t0 = time.monotonic()
    key = normalize_url(url)
    parsed = urlparse(url)
    host = parsed.hostname or ""
    bucket_key = etld1(host)

    # Lever-only: honor eTLD+1 token bucket so megaboard GETs do not stampede.
    if platform == "lever" or bucket_key == "lever.co":
        wait_ms = get_bucket().wait_ms_for("lever.co")
        if wait_ms > 0:
            time.sleep(min(2.0, wait_ms / 1000.0))
            # Re-acquire after sleep so the token is consumed.
            get_bucket().try_acquire("lever.co")

    entry = get_entry(key) or {}
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "application/json, application/xml, text/xml, */*",
        "Accept-Encoding": ACCEPT_ENCODING,
    }
    if headers_extra:
        headers.update(headers_extra)
    validator_type = "none"
    validator_sent = False
    # SQLite stores disable_etag as 0/1; treat any truthy value as disabled.
    etag_disabled = bool(entry.get("disable_etag"))
    # Every ATS listing, not only Greenhouse. Pending fingerprint != promoted
    # means the last body never finished ingest. A long 304 streak means the
    # validator may be hiding new postings.
    if not force_body:
        try:
            from poll_greenhouse import should_force_listing_body

            if should_force_listing_body(entry):
                force_body = True
        except Exception:
            pass
    if not force_body and not etag_disabled:
        etag = (entry.get("etag") or "").strip()
        last_mod = (entry.get("last_modified") or "").strip()
        if etag:
            headers["If-None-Match"] = etag
            validator_type = "etag"
            validator_sent = True
        elif last_mod:
            headers["If-Modified-Since"] = last_mod
            validator_type = "last_modified"
            validator_sent = True
        elif entry.get("body_hash"):
            validator_type = "body_hash"

    req = Request(url, headers=headers)
    status = 0
    raw = b""
    enc = None
    resp_etag = None
    resp_lm = None
    resp_ct = None
    last_http_error: HTTPError | None = None
    for attempt in range(5):
        try:
            with urlopen(req, timeout=25) as resp:
                status = resp.status
                enc = resp.headers.get("Content-Encoding")
                resp_etag = resp.headers.get("ETag")
                resp_lm = resp.headers.get("Last-Modified")
                resp_ct = resp.headers.get("Content-Type")
                if status == 304:
                    duration_ms = int((time.monotonic() - t0) * 1000)
                    _note_listing_304(url, entry)
                    _log_request(
                        url, host, bucket_key, url_class, platform, source_id, unit_id,
                        status=304, bytes_wire=0, bytes_plain=0, was_304=True,
                        validator_sent=validator_sent, validator_type=validator_type,
                        duration_ms=duration_ms, content_encoding=enc,
                    )
                    return FetchResult(
                        status=304, body=None, was_304=True,
                        bytes_wire=0, bytes_plain=0,
                        duration_ms=duration_ms,
                        validator_sent=validator_sent,
                        validator_type=validator_type,
                    )
                raw = resp.read()
                last_http_error = None
                break
        except HTTPError as exc:
            if exc.code == 304:
                duration_ms = int((time.monotonic() - t0) * 1000)
                _note_listing_304(url, entry)
                _log_request(
                    url, host, bucket_key, url_class, platform, source_id, unit_id,
                    status=304, bytes_wire=0, bytes_plain=0, was_304=True,
                    validator_sent=validator_sent, validator_type=validator_type,
                    duration_ms=duration_ms,
                )
                return FetchResult(
                    status=304, body=None, was_304=True, duration_ms=duration_ms,
                    validator_sent=validator_sent, validator_type=validator_type,
                )
            if is_permanent_http_status(exc.code):
                raise
            if http_should_retry(exc.code, attempt):
                sleep_http_backoff(exc.headers, attempt, url=url)
                last_http_error = exc
                continue
            raise
        except URLError:
            raise
    if last_http_error is not None:
        raise last_http_error

    wire = len(raw)
    plain = _decompress(raw, enc)
    plain_len = len(plain)
    bh = body_hash(plain)
    prev_bh = entry.get("body_hash")
    bh_changed = bool(prev_bh and prev_bh != bh)
    resp_etag = (resp_etag or "").strip() or None
    resp_lm = (resp_lm or "").strip() or None
    etag_changed = bool(entry.get("etag") and resp_etag and entry.get("etag") != resp_etag)
    useless = int(entry.get("etag_useless_streak") or 0)
    disable_etag = bool(entry.get("disable_etag"))
    feed_ok = _body_is_listing_feed(plain, resp_ct)
    if status == 200 and not feed_ok:
        # HTML shell or other non-feed. Forget the validator so the next
        # poll does not 304-lock an empty sync.
        disable_etag = True
        useless = 0
    elif status == 200 and "weworkremotely" in host and validator_sent and not bh_changed:
        useless += 1
        if useless >= WWR_ETAG_DISABLE_AFTER:
            disable_etag = True
    elif status == 200:
        # Body obtained — clear the 304 streak. Same ETag with a new body
        # is a sticky validator; stop sending it.
        if entry.get("etag") and resp_etag and entry.get("etag") == resp_etag and bh_changed:
            disable_etag = True
        useless = 0

    update_validators(
        key,
        etag=resp_etag,
        last_modified=resp_lm,
        body_hash_val=bh,
        etag_useless_streak=useless,
        disable_etag=disable_etag,
    )
    duration_ms = int((time.monotonic() - t0) * 1000)
    _log_request(
        url, host, bucket_key, url_class, platform, source_id, unit_id,
        status=status, bytes_wire=wire, bytes_plain=plain_len, was_304=False,
        validator_sent=validator_sent, validator_type=validator_type,
        duration_ms=duration_ms, content_encoding=enc,
        etag_changed=etag_changed, body_hash_changed=bh_changed,
        etag_useless_streak=useless,
    )
    return FetchResult(
        status=status, body=plain, was_304=False,
        etag=resp_etag, last_modified=resp_lm,
        bytes_wire=wire, bytes_plain=plain_len,
        content_encoding=enc, duration_ms=duration_ms,
        validator_sent=validator_sent, validator_type=validator_type,
        etag_changed=etag_changed, body_hash_changed=bh_changed,
        etag_useless_streak=useless,
    )


def fetch_listing_json(
    url: str,
    *,
    url_class: str = "listing_peek",
    platform: str | None = None,
    unit_id: str | None = None,
    headers: dict | None = None,
) -> dict | list | None:
    """Use conditional GET when enabled; else plain fetch_json from scrape_ats."""
    if listing_conditional_enabled():
        try:
            result = fetch_conditional(
                url, url_class=url_class, platform=platform, unit_id=unit_id,
                headers_extra=headers,
            )
            if result.was_304:
                return {"__not_modified__": True}
            if result.body is None:
                return None
            try:
                return json.loads(result.body)
            except json.JSONDecodeError:
                # HTML or other non-JSON already disabled the ETag in
                # fetch_conditional. A second GET would just download it again.
                return None
        except Exception as exc:
            # Do not silently discard validators: log and fall through to body GET.
            try:
                from poll_log import emit_metrics, redact_url
                from urllib.parse import urlparse

                parsed = urlparse(url)
                emit_metrics({
                    "type": "request",
                    "url_redacted": redact_url(url),
                    "host": parsed.hostname or "",
                    "url_class": url_class,
                    "platform": platform,
                    "unit_id": unit_id,
                    "status": 0,
                    "was_304": False,
                    "validator_sent": False,
                    "error_type": "conditional_fallback",
                    "error_detail": str(exc)[:200],
                })
            except Exception:
                pass
    from scrape_ats import fetch_json
    return fetch_json(url, url_class=url_class, enable_404_circuit=False, headers=headers)


def _log_request(
    url: str,
    host: str,
    etld1_key: str,
    url_class: str,
    platform: str | None,
    source_id: str | None,
    unit_id: str | None,
    *,
    status: int,
    bytes_wire: int,
    bytes_plain: int,
    was_304: bool,
    validator_sent: bool,
    validator_type: str,
    duration_ms: int,
    content_encoding: str | None = None,
    etag_changed: bool = False,
    body_hash_changed: bool = False,
    etag_useless_streak: int = 0,
) -> None:
    try:
        from poll_log import emit_metrics, redact_url

        emit_metrics({
            "type": "request",
            "url_redacted": redact_url(url),
            "host": host,
            "etld1": etld1_key,
            "url_class": url_class,
            "platform": platform,
            "source_id": source_id,
            "unit_id": unit_id,
            "status": status,
            "bytes_wire": bytes_wire,
            "bytes_plain": bytes_plain,
            "content_encoding": content_encoding,
            "duration_ms": duration_ms,
            "was_304": was_304,
            "validator_sent": validator_sent,
            "validator_type": validator_type,
            "etag_changed": etag_changed,
            "body_hash_changed": body_hash_changed,
            "etag_useless_streak": etag_useless_streak,
            "error_type": "none",
        })
    except Exception:
        pass
