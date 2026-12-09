"""Optional job-market headlines from FREE public RSS/Atom feeds. Fails soft.

* No API keys, no paid services, no profile/credential reads.
* Read-only HTTP GET of public feeds (cached 30 min). **Off by default**
  (ask-before-outbound). Enable only with ``JH_MARKET_NEWS=1`` after approval.
* Hardened parsing: size cap, DOCTYPE/ENTITY rejected (no XML bombs), only
  http(s) links survive, all text is tag-stripped.
* Headlines are *signals*, not facts: Phase 2 may use ``signals`` to suggest
  discovery tweaks; nothing here changes scoring or scout automatically.
"""

from __future__ import annotations

import html
import os
import re
import threading
import time
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any, Callable
from urllib.parse import quote_plus, urlparse

CACHE_TTL_S = 1800.0
MAX_BYTES = 1_000_000
FETCH_TIMEOUT_S = 6.0
MAX_ITEMS = 40
PER_FEED_CAP = 12
USER_AGENT = "job-hunter-market/1.0 (+local dashboard; read-only RSS)"


def _gn(query: str) -> str:
    return f"https://news.google.com/rss/search?q={quote_plus(query)}&hl=en-US&gl=US&ceid=US:en"


FEEDS: tuple[dict[str, str], ...] = (
    {"id": "gn-ai-hiring", "label": "AI / ML hiring", "category": "demand",
     "url": _gn('"machine learning" OR "AI engineer" hiring jobs when:14d')},
    {"id": "gn-data-jobs", "label": "Data jobs market", "category": "demand",
     "url": _gn('"data engineer" OR "data scientist" job market when:14d')},
    {"id": "gn-layoffs", "label": "Tech layoffs", "category": "risk",
     "url": _gn("tech layoffs when:14d")},
    {"id": "gn-skills", "label": "Skills in demand", "category": "skills",
     "url": _gn('"skills in demand" AI OR data when:30d')},
    {"id": "bls-empsit", "label": "BLS Employment Situation", "category": "macro",
     "url": "https://www.bls.gov/feed/empsit.rss"},
)

THEMES: dict[str, re.Pattern] = {
    name: re.compile(rx, re.I)
    for name, rx in {
        "layoffs": r"\blay[- ]?offs?\b|\bjob cuts?\b|\bcuts? jobs\b|\bredundanc",
        "hiring surge": r"\bhiring (?:surge|spree|boom|rebound)|\bboost(?:s|ing)? hiring|\bhiring (?:more|up)\b|\bjob growth\b",
        "hiring freeze": r"hiring freeze|freeze hiring|pause hiring|slow(?:s|ing)? hiring|hiring slowdown",
        "AI adoption": r"\bgen(?:erative)? ?ai\b|\bartificial intelligence\b|\bai agents?\b|\bllms?\b|\bai adoption",
        "automation risk": r"automat(?:e|ion|ing)\b.{0,30}\bjobs?\b|\bai (?:replac|taking)",
        "remote / RTO": r"return[- ]to[- ]office|\brto\b|remote work|hybrid work",
        "visa / H-1B": r"\bh-?1b\b|\bvisa\b|\bimmigration\b",
        "salary / pay": r"\bsalar(?:y|ies)\b|\bpay (?:raise|cut|gap)|\bcompensation\b|\bwages?\b",
        "unemployment": r"unemployment rate|jobless|payrolls?|nonfarm",
    }.items()
}

_state_lock = threading.Lock()
_state: dict[str, Any] = {"t": 0.0, "payload": None}


def enabled() -> bool:
    """True only when Yogesh explicitly opts in (default off)."""
    return os.environ.get("JH_MARKET_NEWS", "0").strip().lower() in ("1", "true", "on", "yes")


def outbound_feed_urls() -> tuple[str, ...]:
    """Public RSS endpoints fetched when ``enabled()`` (for docs / tests)."""
    return tuple(f["url"] for f in FEEDS)


def _strip(text: str | None, limit: int = 240) -> str:
    if not text:
        return ""
    t = html.unescape(re.sub(r"<[^>]+>", " ", html.unescape(text)))
    t = re.sub(r"\s+", " ", t).strip()
    return t[: limit - 1] + "…" if len(t) > limit else t


def _safe_link(url: str | None) -> str | None:
    if not url:
        return None
    url = url.strip()
    try:
        p = urlparse(url)
    except ValueError:
        return None
    if p.scheme not in ("http", "https") or not p.netloc:
        return None
    return url


def _parse_date(text: str | None) -> str | None:
    if not text:
        return None
    text = text.strip()
    try:
        dt = parsedate_to_datetime(text)
    except (TypeError, ValueError, IndexError):
        try:
            dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
        except ValueError:
            return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).isoformat(timespec="seconds")


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def parse_feed(xml_bytes: bytes, *, feed_id: str = "", label: str = "") -> list[dict[str, Any]]:
    """RSS 2.0 / Atom → items. Raises ValueError on hostile/invalid input."""
    if len(xml_bytes) > MAX_BYTES:
        raise ValueError("feed too large")
    head = xml_bytes[:4096].lower()
    if b"<!doctype" in head or b"<!entity" in xml_bytes[:65536].lower():
        raise ValueError("DOCTYPE/ENTITY not allowed")
    try:
        root = ET.fromstring(xml_bytes)
    except ET.ParseError as exc:
        raise ValueError(f"bad xml: {exc}") from exc
    items: list[dict[str, Any]] = []
    for el in root.iter():
        name = _local(el.tag)
        if name not in ("item", "entry"):
            continue
        fields: dict[str, str] = {}
        link = None
        for ch in el:
            cn = _local(ch.tag)
            if cn == "link":
                href = ch.get("href")
                if href:  # Atom: only the alternate link is the article
                    if ch.get("rel") in (None, "alternate") and link is None:
                        link = href
                elif link is None and (ch.text or "").strip():
                    link = ch.text.strip()  # RSS 2.0
            elif cn in ("title", "description", "summary", "pubDate", "published", "updated", "source"):
                fields.setdefault(cn, (ch.text or ""))
        title = _strip(fields.get("title"), 200)
        safe = _safe_link(link)
        if not title or not safe:
            continue
        items.append(
            {
                "title": title,
                "link": safe,
                "published": _parse_date(fields.get("pubDate") or fields.get("published") or fields.get("updated")),
                "summary": _strip(fields.get("description") or fields.get("summary"), 220),
                "publisher": _strip(fields.get("source"), 60),
                "feed": feed_id,
                "feed_label": label,
            }
        )
    return items


def default_fetch(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/rss+xml, application/xml, text/xml, */*"})
    with urllib.request.urlopen(req, timeout=FETCH_TIMEOUT_S) as resp:  # noqa: S310 - fixed https feeds
        return resp.read(MAX_BYTES + 1)


def _norm_title(title: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", title.lower()).strip()[:90]


def summarize_signals(items: list[dict[str, Any]]) -> dict[str, Any]:
    from market_stats import extract_skills  # local import: avoid cycle at import time

    theme_counts: dict[str, int] = {k: 0 for k in THEMES}
    skill_counts: dict[str, int] = {}
    for it in items:
        text = f"{it['title']} {it.get('summary', '')}"
        for name, rx in THEMES.items():
            if rx.search(text):
                theme_counts[name] += 1
        for sk in extract_skills(text):
            skill_counts[sk] = skill_counts.get(sk, 0) + 1
    themes = [{"theme": k, "headlines": v} for k, v in sorted(theme_counts.items(), key=lambda kv: -kv[1]) if v]
    skills = [{"skill": k, "headlines": v} for k, v in sorted(skill_counts.items(), key=lambda kv: -kv[1])[:12]]
    return {
        "n_headlines": len(items),
        "themes": themes,
        "skills_mentioned": skills,
        "note": "Keyword counts over headline text. Directional signal only — never auto-applied to scoring.",
    }


def build_payload(
    fetch: Callable[[str], bytes] = default_fetch,
    *,
    feeds: tuple[dict[str, str], ...] = FEEDS,
    now: datetime | None = None,
) -> dict[str, Any]:
    now = now or datetime.now(timezone.utc)
    if not enabled():
        return {"ok": True, "enabled": False, "items": [], "feeds": [], "signals": summarize_signals([]),
                "fetched_at": now.isoformat(timespec="seconds"),
                "note": "News disabled (default). Set JH_MARKET_NEWS=1 to enable free public RSS after approval. Local data only."}

    def one(feed: dict[str, str]) -> tuple[dict[str, str], list[dict[str, Any]], str | None]:
        try:
            items = parse_feed(fetch(feed["url"]), feed_id=feed["id"], label=feed["label"])
            return feed, items, None
        except Exception as exc:  # noqa: BLE001 - fail soft per feed
            return feed, [], f"{type(exc).__name__}: {str(exc)[:120]}"

    results: list[tuple[dict[str, str], list[dict[str, Any]], str | None]] = []
    with ThreadPoolExecutor(max_workers=min(5, max(1, len(feeds)))) as pool:
        results = list(pool.map(one, feeds))
    merged: list[dict[str, Any]] = []
    seen: set[str] = set()
    feed_status = []
    for feed, items, err in results:
        # balance feeds: a noisy search feed must not crowd out the macro/skills ones
        items = sorted(items, key=lambda i: i.get("published") or "", reverse=True)[:PER_FEED_CAP]
        feed_status.append({"id": feed["id"], "label": feed["label"], "category": feed["category"],
                            "ok": err is None, "items": len(items), "error": err})
        for it in items:
            key = _norm_title(it["title"])
            if key in seen:
                continue
            seen.add(key)
            it["category"] = feed["category"]
            merged.append(it)
    merged.sort(key=lambda i: i.get("published") or "", reverse=True)
    merged = merged[:MAX_ITEMS]
    ok_feeds = sum(1 for f in feed_status if f["ok"])
    return {
        "ok": True,
        "enabled": True,
        "fetched_at": now.isoformat(timespec="seconds"),
        "feeds": feed_status,
        "feeds_ok": ok_feeds,
        "items": merged,
        "signals": summarize_signals(merged),
        "degraded": ok_feeds < len(feeds),
        "note": "Free public RSS (Google News search, BLS). Third-party headlines; verify before acting.",
    }


def cached_payload(
    fetch: Callable[[str], bytes] = default_fetch,
    *,
    force: bool = False,
    ttl: float = CACHE_TTL_S,
    clock: Callable[[], float] = time.time,
) -> dict[str, Any]:
    now = clock()
    with _state_lock:
        hit = _state["payload"]
        if hit is not None and not force and now - _state["t"] < ttl:
            return hit
    payload = build_payload(fetch)
    with _state_lock:
        prev = _state["payload"]
        if payload.get("enabled") and payload.get("feeds_ok", 0) == 0 and prev and prev.get("items"):
            # every feed failed: keep serving the last good copy, flagged stale
            stale = {**prev, "stale": True, "stale_error": "all feeds failed on refresh"}
            _state["t"] = now - ttl + 120  # retry in ~2 min
            return stale
        _state["payload"] = payload
        _state["t"] = now
    return payload


def reset_cache() -> None:
    with _state_lock:
        _state["payload"] = None
        _state["t"] = 0.0
