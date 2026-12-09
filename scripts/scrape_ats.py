#!/usr/bin/env python3
"""Direct-to-ATS job scraper: Greenhouse, Lever, Ashby, Recruitee, Personio,
SmartRecruiters, Workable, Rippling, Breezy HR, BambooHR.

These platforms expose plain public APIs / JSON feeds per-company (no login,
no browser) - much faster and more reliable than scraping aggregators, and it
catches roles that never get syndicated to Indeed/LinkedIn at all. The
catch: there's no cross-company search - each fetch needs a company slug.

Deliberately excluded (and why):
  * Workday / iCIMS - Akamai bot-protection; never bypass CAPTCHA (PLAYBOOK).
  * Jobvite, Gem, Dover, Comeet - no reliable unauthenticated board JSON
    (Comeet needs a token; Gem/Dover are HTML SPAs; Jobvite HTML).
  * Teamtailor - supported via per-site /jobs.json JSON feeds.
  * ZipRecruiter / Glassdoor - aggregators, not employer boards; paid or
    anti-bot; out of scope same as LinkedIn guest scrape.
  * Taleo / SuccessFactors / Avature - no public cross-company board API.

This script keeps a persisted registry of known company slugs
(ats_companies.json at the workspace root) and self-expands it: point it at
one or more listings files (from scout.py or a prior run) and it will
extract any known-platform slugs it finds in apply_url/job_url and add
them to the registry, then fetch every company's *entire* board -
catching sibling roles the aggregator scrape never surfaced.

Usage:
  python3 scrape_ats.py [--out PATH] [--seed-from PATH ...] [--skip-urls PATH]

Writes a JSON array of listings (same schema as scout.py's output, plus
"source" already set to the ATS name) to --out (default:
../listings/<date>-ats.json).

--skip-urls skips known jobs (jobs.json / blocked / prior listing) so
detail-page fetches and duplicate rows are not repeated. Existing --out
content is seeded on resume.
"""
import argparse
import hashlib
import html
import json
import os
import re
import sys
import threading
import time
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, datetime
from pathlib import Path

from listings_write import write_listing_text
import http.client
from io import BytesIO
from urllib.parse import quote, unquote, urljoin, urlparse
from urllib.request import Request, urlopen

from bs4 import BeautifulSoup
from urllib.error import URLError, HTTPError

ROOT = Path(__file__).parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from jobhunter.platform.lock import LOCK_EX, LOCK_UN, flock  # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parent))
from ats_slug_patterns import SLUG_PATTERNS  # noqa: E402
from known_job_urls import load_skip_urls_file, url_is_known  # noqa: E402
from posting_identity import posting_identity_for_url  # noqa: E402

try:
    from http_backoff import BackoffState, MAX_429_RETRIES
except ImportError:
    BackoffState = None  # type: ignore[misc, assignment]
    MAX_429_RETRIES = 0

_HTML_BACKOFF = BackoffState() if BackoffState is not None else None

# Per-thread HTTP openers so sequential GETs to the same host reuse TCP.
_JSON_FETCH_HTTP = threading.local()


def _host_fetch_key(url: str) -> tuple[str, str, int]:
    parsed = urlparse(url)
    scheme = (parsed.scheme or "https").lower()
    host = (parsed.hostname or "").lower()
    port = parsed.port
    if port is None:
        port = 443 if scheme == "https" else 80
    return scheme, host, port


class _KeepaliveHTTPResponse:
    """http.client response wrapper with urlopen-compatible context manager."""

    def __init__(self, raw: http.client.HTTPResponse):
        self._raw = raw
        self.status = raw.status
        self.headers = raw.msg

    def read(self, amt: int | None = None) -> bytes:
        return self._raw.read(amt)

    def __enter__(self):
        return self

    def __exit__(self, *_exc) -> bool:
        try:
            self._raw.read()
        except Exception:
            pass
        return False


def _drop_keepalive_conn(key: tuple[str, str, int]) -> None:
    loc = _JSON_FETCH_HTTP
    conns: dict[tuple[str, str, int], http.client.HTTPConnection]
    if not hasattr(loc, "conns"):
        return
    conns = loc.conns
    conn = conns.pop(key, None)
    if conn is not None:
        try:
            conn.close()
        except Exception:
            pass


def _keepalive_urlopen(req: Request, timeout: float = 20):
    """Reuse one HTTP(S) connection per host within this thread."""
    url = req.full_url
    parsed = urlparse(url)
    scheme, host, port = _host_fetch_key(url)
    key = (scheme, host, port)
    loc = _JSON_FETCH_HTTP
    if not hasattr(loc, "conns"):
        loc.conns = {}
    conn = loc.conns.get(key)
    if conn is None:
        if scheme == "https":
            conn = http.client.HTTPSConnection(host, port, timeout=timeout)
        else:
            conn = http.client.HTTPConnection(host, port, timeout=timeout)
        loc.conns[key] = conn

    path = parsed.path or "/"
    if parsed.query:
        path = f"{path}?{parsed.query}"
    headers = {k: v for k, v in req.header_items()}
    try:
        conn.request(req.get_method(), path, body=req.data, headers=headers)
        raw = conn.getresponse()
    except (http.client.HTTPException, OSError, TimeoutError) as exc:
        _drop_keepalive_conn(key)
        raise URLError(exc) from exc

    if raw.status in (301, 302, 303, 307, 308) and req.get_method() in ("GET", "HEAD"):
        location = raw.msg.get("Location") if raw.msg is not None else None
        raw.read()
        _drop_keepalive_conn(key)
        hops = int(getattr(req, "_jh_redirects", 0) or 0)
        if location and hops < 5:
            nxt = urljoin(url, location.strip())
            parsed_next = urlparse(nxt)
            if parsed_next.scheme in ("http", "https") and parsed_next.hostname:
                method = "GET" if raw.status in (301, 302, 303) else req.get_method()
                fwd = {
                    k: v
                    for k, v in req.header_items()
                    if k.lower() not in ("host", "content-length")
                }
                nxt_req = Request(nxt, method=method, headers=fwd)
                nxt_req._jh_redirects = hops + 1  # type: ignore[attr-defined]
                return _keepalive_urlopen(nxt_req, timeout=timeout)
        body = b""
        raise HTTPError(url, raw.status, raw.reason, raw.msg, BytesIO(body))

    if raw.status >= 300:
        body = raw.read()
        _drop_keepalive_conn(key)
        raise HTTPError(
            url,
            raw.status,
            raw.reason,
            raw.msg,
            BytesIO(body),
        )

    return _KeepaliveHTTPResponse(raw)


def _reset_keepalive_openers_for_tests() -> None:
    """Drop cached connections so unit tests start from a clean connection pool."""
    loc = _JSON_FETCH_HTTP
    if not hasattr(loc, "conns"):
        return
    for key in list(loc.conns):
        _drop_keepalive_conn(key)


def _with_posting_key(row: dict) -> dict:
    """Stamp posting_key from URL when identity parser recognizes the board."""
    if row.get("posting_key"):
        return row
    for u in (row.get("job_url_direct"), row.get("job_url"), row.get("apply_url")):
        key, _org = posting_identity_for_url(u or "")
        if key:
            row["posting_key"] = key
            break
    return row

REGISTRY_FILE = ROOT / "ats_companies.json"
REGISTRY_LOCK_FILE = REGISTRY_FILE.with_suffix(".json.lock")
# Populated in main() from --skip-urls / jobs already on disk.
_SKIP_URL_KEYS: set[str] = set()
# Incremented when scrapers skip a known URL (esp. before detail fetches).
_SKIPPED_KNOWN: int = 0
_SKIP_LOCK = threading.Lock()


def _is_known_job_url(url: str | None) -> bool:
    return bool(url) and url_is_known(url, _SKIP_URL_KEYS)


def _skip_if_known(url: str | None) -> bool:
    """True when URL is known; increments skip counter (call before detail GET)."""
    global _SKIPPED_KNOWN
    if _is_known_job_url(url):
        with _SKIP_LOCK:
            _SKIPPED_KNOWN += 1
        return True
    return False

# Observed live: raising --max-guesses to 300 made nearly every Personio
# probe in a batch come back 429 (rate-limited) - a small delay between
# just Personio's own probes (the other platforms haven't shown this)
# trades a little time for actually getting real answers instead of
# transient failures.
PERSONIO_PROBE_DELAY_S = 0.5
# Only applied to fetching already-known-good slugs (the main scrape
# loop), never to guess_new_slugs' speculative probing - that one keeps
# its own sequential pacing (see PERSONIO_PROBE_DELAY_S) specifically to
# avoid rate-limiting on guesses that don't even correspond to a real
# company yet. A known-good slug's board is a company that's already
# confirmed to exist, so this is a much gentler load than probing.
DEFAULT_FETCH_WORKERS = 10
MAX_FETCH_WORKERS = 32
INCREMENTAL_SAVE_EVERY = 20



def ats_fetch_mode() -> str:
    """full (default) = all registry slugs; hot = allowlist ∪ seed-extracted only.

    After public-directory import, HOT Discover must not crawl 10k boards.
    Set JOBHUNTER_ATS_FETCH_MODE=hot (daily) or full (COLD nightly).
    Allowlist file: logs/ats_hot_allowlist.json (written by import_public_ats_slugs).
    """
    raw = (os.environ.get("JOBHUNTER_ATS_FETCH_MODE") or "full").strip().lower()
    return "hot" if raw in ("hot", "delta", "allowlist") else "full"


_SLUG_FILE_CACHE: dict[str, tuple[tuple[int, int] | None, dict[str, set[str]]]] = {}


def _slug_file_token(path: Path) -> tuple[int, int] | None:
    try:
        st = path.stat()
    except OSError:
        return None
    return (int(st.st_mtime_ns), int(st.st_size))


def load_hot_allowlist() -> dict[str, set[str]]:
    path = ROOT / "logs" / "ats_hot_allowlist.json"
    token = _slug_file_token(path)
    cached = _SLUG_FILE_CACHE.get("hot")
    if cached is not None and cached[0] == token:
        return cached[1]
    out: dict[str, set[str]] = {}
    if not path.exists():
        _SLUG_FILE_CACHE["hot"] = (token, out)
        return out
    try:
        data = json.loads(path.read_text())
    except (OSError, json.JSONDecodeError):
        _SLUG_FILE_CACHE["hot"] = (token, out)
        return out
    slugs = data.get("slugs") if isinstance(data, dict) else None
    if not isinstance(slugs, dict):
        return out
    for ats, rows in slugs.items():
        if not isinstance(rows, list):
            continue
        cleaned: set[str] = set()
        for s in rows:
            if not s:
                continue
            norm = str(s).strip().lower()
            if not norm:
                continue
            # Ashby-only: drop raw-whitespace board ids from hot rotation.
            if ats == "ashby" and not ashby_slug_is_pollable(norm):
                continue
            cleaned.add(norm)
        out.setdefault(ats, set()).update(cleaned)
    _SLUG_FILE_CACHE["hot"] = (token, out)
    return out


def select_hot_tasks(
    platforms: list[str],
    registry: dict,
    allow: dict[str, set[str]],
    pre_extract: dict[str, set[str]],
) -> list[tuple[str, str]]:
    """HOT mode: allowlist ∪ slugs newly extracted from seed URLs this run."""
    tasks: list[tuple[str, str]] = []
    for ats in platforms:
        pre = {str(s).strip().lower() for s in pre_extract.get(ats, set())}
        for slug in registry.get(ats, []):
            slug_n = str(slug).strip().lower()
            if slug_n in allow.get(ats, set()) or slug_n not in pre:
                tasks.append((ats, slug))
    return tasks


def cold_shard_from_env() -> tuple[int, int] | None:
    """JOBHUNTER_ATS_COLD_SHARD=i/N → (i, N) with 0 <= i < N; invalid → None."""
    raw = (os.environ.get("JOBHUNTER_ATS_COLD_SHARD") or "").strip()
    if not raw or "/" not in raw:
        return None
    left, right = raw.split("/", 1)
    try:
        i = int(left.strip())
        n = int(right.strip())
    except ValueError:
        return None
    if n <= 0 or i < 0 or i >= n:
        return None
    return i, n


def _cold_task_hash(ats: str, slug: str) -> int:
    digest = hashlib.sha256(f"{ats}:{slug}".encode()).digest()
    return int.from_bytes(digest[:8], "big")


def load_cold_tier1() -> dict[str, set[str]]:
    """Read logs/ats_cold_tier1.json nested slugs (like hot allowlist)."""
    path = ROOT / "logs" / "ats_cold_tier1.json"
    if not path.exists():
        from ats_cold_tier1 import ensure_cold_tier1_file

        ensure_cold_tier1_file()
    token = _slug_file_token(path)
    cached = _SLUG_FILE_CACHE.get("cold")
    if cached is not None and cached[0] == token:
        return cached[1]
    out: dict[str, set[str]] = {}
    if not path.exists():
        _SLUG_FILE_CACHE["cold"] = (token, out)
        return out
    try:
        data = json.loads(path.read_text())
    except (OSError, json.JSONDecodeError):
        _SLUG_FILE_CACHE["cold"] = (token, out)
        return out
    slugs = data.get("slugs") if isinstance(data, dict) else None
    if not isinstance(slugs, dict):
        return out
    for ats, rows in slugs.items():
        if not isinstance(rows, list):
            continue
        out.setdefault(ats, set()).update(
            str(s).strip().lower() for s in rows if s
        )
    _SLUG_FILE_CACHE["cold"] = (token, out)
    return out


def filter_cold_tasks(tasks: list[tuple[str, str]]) -> list[tuple[str, str]]:
    """COLD shard / tier1 filter with stable hashing and tier1-first ordering."""
    tier1 = load_cold_tier1()
    tier1_only = (os.environ.get("JOBHUNTER_ATS_COLD_TIER1_ONLY") or "").strip().lower() in (
        "1",
        "true",
        "yes",
    )
    shard = cold_shard_from_env()

    def is_tier1(ats: str, slug: str) -> bool:
        return slug in tier1.get(ats, set())

    def in_shard(ats: str, slug: str) -> bool:
        if shard is None:
            return True
        i, n = shard
        return _cold_task_hash(ats, slug) % n == i

    kept: list[tuple[str, str]] = []
    for ats, slug in tasks:
        slug_n = slug.strip().lower()
        if tier1_only and not is_tier1(ats, slug_n):
            continue
        if not in_shard(ats, slug_n):
            continue
        kept.append((ats, slug))

    if tier1_only:
        return kept

    tier1_tasks = [(a, s) for a, s in kept if is_tier1(a, s.strip().lower())]
    other_tasks = [(a, s) for a, s in kept if not is_tier1(a, s.strip().lower())]
    return tier1_tasks + other_tasks


def fetch_workers_from_env() -> int:
    raw = (os.environ.get("SCRAPE_ATS_FETCH_WORKERS") or "").strip()
    try:
        n = int(raw) if raw else DEFAULT_FETCH_WORKERS
    except ValueError:
        n = DEFAULT_FETCH_WORKERS
    return max(1, min(MAX_FETCH_WORKERS, n))


JSON_ATS = frozenset({
    "greenhouse",
    "lever",
    "ashby",
    "recruitee",
    "smartrecruiters",
    "workable",
    "rippling",
    "breezy",
    "teamtailor",
    "pinpoint",
})
HTML_ATS = frozenset({"bamboohr", "jazzhr"})


def ats_fetch_worker_class(ats: str) -> str:
    if ats in HTML_ATS:
        return "html"
    if ats == "personio":
        return "personio"
    if ats == "workable":
        # Workable's public widget 429s under the JSON board pool size.
        return "workable"
    if ats == "lever":
        # Megaboards (jobgether-class ~40MB) + VIP cadence — keep concurrency
        # low so a 429 storm does not thrash the whole Lever pool.
        return "lever"
    return "json"


def effective_fetch_workers(worker_class: str, base_workers: int | None = None) -> int:
    workers = base_workers if base_workers is not None else fetch_workers_from_env()
    if worker_class == "html":
        return min(6, workers)
    if worker_class == "personio":
        return min(4, workers)
    if worker_class == "workable":
        return min(4, workers)
    if worker_class == "lever":
        return min(4, workers)
    return min(workers, 16)


def _group_fetch_tasks(tasks: list[tuple[str, str]]) -> dict[str, list[tuple[str, str]]]:
    groups: dict[str, list[tuple[str, str]]] = {
        "json": [],
        "html": [],
        "personio": [],
        "workable": [],
        "lever": [],
    }
    for ats, slug in tasks:
        groups[ats_fetch_worker_class(ats)].append((ats, slug))
    return groups


# Lever host pause after 429 — process-local; never solves CAPTCHA.
_LEVER_HOST_PAUSE_UNTIL = 0.0
_LEVER_HOST_PAUSE_LOCK = threading.Lock()
LEVER_HOST_PAUSE_S = 120.0


def lever_host_paused() -> bool:
    return time.monotonic() < float(_LEVER_HOST_PAUSE_UNTIL)


def trip_lever_host_pause(seconds: float | None = None) -> None:
    """Back off all in-process Lever fetches after a blocker (429)."""
    global _LEVER_HOST_PAUSE_UNTIL
    wait = float(seconds if seconds is not None else LEVER_HOST_PAUSE_S)
    wait = max(30.0, min(900.0, wait))
    with _LEVER_HOST_PAUSE_LOCK:
        _LEVER_HOST_PAUSE_UNTIL = max(_LEVER_HOST_PAUSE_UNTIL, time.monotonic() + wait)


def reset_lever_host_pause_for_tests() -> None:
    global _LEVER_HOST_PAUSE_UNTIL
    with _LEVER_HOST_PAUSE_LOCK:
        _LEVER_HOST_PAUSE_UNTIL = 0.0


def log(msg: str, *, err: bool = False) -> None:
    ts = datetime.now().strftime("%H:%M:%S")
    print(f"[{ts}] {msg}", file=sys.stderr if err else sys.stdout, flush=True)

RELEVANT_KEYWORDS = [
    # Machine learning / AI - engineering & research
    "machine learning", "ml engineer", "mle", "ml ops", "mlops",
    "ml platform", "ml infrastructure", "ml research", "ai engineer",
    "ai infrastructure", "artificial intelligence", "ai researcher",
    "ai/ml", "applied scientist", "research scientist", "research engineer",
    "deep learning", "reinforcement learning", "computer vision",
    "nlp", "natural language processing", "llm", "generative ai", "genai",
    "prompt engineer", "conversational ai", "foundation model",
    "recommender system", "recommendation system", "ranking engineer",
    "search relevance", "speech recognition", "speech scientist",
    "ai safety", "responsible ai", "feature engineering",
    "perception engineer", "model training", "model deployment",
    "predictive analytics", "predictive model", "time series",
    "anomaly detection", "data annotation", "data labeling",

    # Data science / analysis
    "data scientist", "data science", "data analyst", "data analysis",
    "data analytics", "data and analytics", "analytics engineer",
    "statistician", "business intelligence",

    # Data engineering / infrastructure / integration / governance
    "data engineer", "data engineering", "data platform",
    "data infrastructure", "data pipeline", "data architect",
    "data warehouse", "data lake", "data modeling", "database engineer",
    "data integration", "data management", "data migration",
    "data remediation", "data reporting", "data services",
    "data collection", "master data", "reporting and analytics",
    "etl", "elt", "dataops", "big data", "data cleaning", "data quality",
    "data wrangling",
]

def ashby_slug_is_pollable(slug: str) -> bool:
    """True when an Ashby board id is safe to put in a listing URL.

    Literal whitespace breaks urllib (request status=0) and burns VIP slots —
    see ``ashby:p-1 ai``. Percent-encoded forms like ``edison%20scientific``
    are stored without raw spaces and remain pollable.
    """
    s = str(slug or "").strip().lower().strip("/")
    if not s:
        return False
    return not any(ch.isspace() for ch in s)


def ashby_board_url(slug: str) -> str:
    """Ashby job-board JSON URL with the slug percent-encoded.

    A raw space (``bioscope ai``) makes urllib reject the request. Decode
    first so ``edison%20scientific`` is not encoded twice. Poll still
    skips raw whitespace via ``ashby_slug_is_pollable``; description
    backfill calls this for those slugs.
    """
    raw = unquote(str(slug or "").strip().strip("/"))
    segment = quote(raw, safe="-._~")
    return f"https://api.ashbyhq.com/posting-api/job-board/{segment}"


def _normalize_slug_list(slugs: list) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for raw in slugs or []:
        if not raw:
            continue
        norm = str(raw).strip().lower().strip("/")
        if norm and norm not in seen:
            seen.add(norm)
            out.append(norm)
    return sorted(out)


def normalize_registry_slugs(reg: dict) -> dict:
    """Dedupe platform slug lists case-insensitively; lowercase and sort."""
    out = dict(reg)
    for ats in SLUG_PATTERNS:
        out[ats] = _normalize_slug_list(out.get(ats) or [])
    tried = out.get("tried_and_failed")
    if not isinstance(tried, dict):
        tried = {}
    out["tried_and_failed"] = {
        ats: _normalize_slug_list(tried.get(ats) or []) for ats in SLUG_PATTERNS
    }
    # Ashby-only: park raw-whitespace slugs in tried_and_failed (never re-hot).
    ashby = list(out.get("ashby") or [])
    keep: list[str] = []
    park: list[str] = []
    for slug in ashby:
        if ashby_slug_is_pollable(slug):
            keep.append(slug)
        else:
            park.append(slug)
    if park:
        out["ashby"] = keep
        taf_ashby = list(out["tried_and_failed"].get("ashby") or [])
        seen = set(taf_ashby)
        for slug in park:
            if slug not in seen:
                taf_ashby.append(slug)
                seen.add(slug)
        out["tried_and_failed"]["ashby"] = sorted(taf_ashby)
    return out


def load_registry() -> dict:
    """Handles both a missing file and an existing file that predates a
    newly-added platform (e.g. recruitee/personio added after
    ats_companies.json already existed with only greenhouse/lever/ashby
    keys) - either way, every key in SLUG_PATTERNS ends up present."""
    reg = json.loads(REGISTRY_FILE.read_text()) if REGISTRY_FILE.exists() else {}
    for ats in SLUG_PATTERNS:
        reg.setdefault(ats, [])
    reg.setdefault("tried_and_failed", {})
    for ats in SLUG_PATTERNS:
        reg["tried_and_failed"].setdefault(ats, [])
    return normalize_registry_slugs(reg)


def save_registry(reg: dict) -> None:
    normalized = normalize_registry_slugs(reg)
    REGISTRY_LOCK_FILE.parent.mkdir(parents=True, exist_ok=True)
    REGISTRY_LOCK_FILE.touch(exist_ok=True)
    with open(REGISTRY_LOCK_FILE, "r+") as lockfile:
        flock(lockfile, LOCK_EX)
        try:
            tmp = REGISTRY_FILE.with_suffix(".json.tmp")
            tmp.write_text(
                json.dumps(normalized, indent=2, sort_keys=True) + "\n",
                encoding="utf-8",
            )
            os.replace(tmp, REGISTRY_FILE)
        finally:
            flock(lockfile, LOCK_UN)


def is_poll_listing_path(path: Path) -> bool:
    """True for ``listings/poll/`` outputs — Discover must not ingest or seed from them."""
    return path.parent.name == "poll"


def discover_listing_seed_paths(explicit: list[Path] | None = None) -> list[Path]:
    """Listing files for ``extract_slugs``. Never includes ``listings/poll/``."""
    if explicit is not None:
        raw = [Path(p) for p in explicit]
    else:
        raw = sorted((ROOT / "listings").glob("*.json"))
    return [p for p in raw if not is_poll_listing_path(p)]


def extract_slugs(listings_paths: list[Path], registry: dict) -> int:
    added = 0
    for path in listings_paths:
        if not path.exists():
            continue
        try:
            listings = json.loads(path.read_text())
        except json.JSONDecodeError:
            continue
        for item in listings:
            if not isinstance(item, dict):
                continue  # this dir should only ever hold job-listing arrays, but be defensive
            for field in ("apply_url", "job_url", "job_url_direct"):
                url = item.get(field) or ""
                for ats, pattern in SLUG_PATTERNS.items():
                    m = pattern.search(url)
                    if m:
                        slug = m.group(1).strip().lower()
                        existing = {str(s).strip().lower() for s in registry[ats]}
                        if slug and slug not in existing:
                            registry[ats].append(slug)
                            added += 1
    return added


def is_relevant(title: str) -> bool:
    """Title relevance — delegates to listing_relevance (word-safe short KWs)."""
    try:
        from listing_relevance import is_relevant as _lr_relevant
        return bool(_lr_relevant(title))
    except ImportError:
        t = (title or "").lower()
        return any(kw in t for kw in RELEVANT_KEYWORDS)


def clean_html_content(raw: str) -> str:
    """Greenhouse's own API returns the job description as HTML-entity-
    escaped markup (verified live: the JSON string literally contains
    '&lt;p&gt;...&lt;/p&gt;' as characters, not real '<p>' tags) - a plain
    HTML parser sees escaped entities as inert text, not markup, so it
    never recognizes them as tags to strip unless they're decoded to real
    '<'/'>' characters first. Everything downstream (PartyRock tailoring,
    the dashboard's job-description panel) expects readable text, not
    HTML soup or literal escape sequences."""
    if not raw:
        return raw
    return BeautifulSoup(html.unescape(raw), "html.parser").get_text(separator="\n", strip=True)


def _description_html_pair(raw: str) -> tuple[str, str]:
    """Sanitized fragment plus plain text derived from it.

    Empty html means the source had no structural tags; callers keep the
    existing plain extractor.
    """
    if not isinstance(raw, str) or not raw.strip():
        return "", ""
    try:
        from jd_html import description_html_or_blank, plain_from_fragment
    except ImportError:
        return "", clean_html_content(raw)
    fragment = description_html_or_blank(raw)
    if not fragment:
        return "", clean_html_content(raw)
    return fragment, plain_from_fragment(fragment)


def _lever_description_html(job: dict) -> str:
    """Lever intro HTML, list blocks, and additional HTML as one fragment."""
    if not isinstance(job, dict):
        return ""
    chunks: list[str] = []
    desc = job.get("description") or ""
    if isinstance(desc, str) and "<" in desc:
        chunks.append(desc)
    for item in job.get("lists") or []:
        if not isinstance(item, dict):
            continue
        title = str(item.get("text") or "").strip()
        content = item.get("content") or ""
        if title:
            chunks.append(f"<h3>{html.escape(title)}</h3>")
        if isinstance(content, str) and content.strip():
            chunks.append(content)
    additional = job.get("additional") or ""
    if isinstance(additional, str) and "<" in additional:
        chunks.append(additional)
    if not chunks:
        return ""
    fragment, _plain = _description_html_pair("".join(chunks))
    return fragment


def fetch_html(url: str) -> str | None:
    """HTML GET for boards that only expose JD text in the page (Breezy ld+json).

    Prefer Scrapling chrome-TLS (+ Stealthy/Dynamic on thin/challenge) when
    installed; else urllib with 429 backoff. Never solves CAPTCHA.
    Returns None on hard miss.
    """
    try:
        from scrapling_fetch import fetch_html_scrapling, scrapling_available

        if scrapling_available():
            html = fetch_html_scrapling(
                url,
                escalate=True,
                log=lambda m: log(f"scrapling: {m}", err=True),
            )
            if html:
                if _HTML_BACKOFF is not None:
                    _HTML_BACKOFF.record_success()
                return html
    except ImportError:
        pass

    req = Request(url, headers={
        "User-Agent": "Mozilla/5.0 (compatible; job-hunter-agent/1.0)",
        "Accept": "text/html,application/xhtml+xml",
        "Accept-Encoding": "gzip, deflate",
    })
    max_attempts = MAX_429_RETRIES + 1 if _HTML_BACKOFF is not None else 1

    for attempt in range(max_attempts):
        try:
            with urlopen(req, timeout=20) as resp:
                from http_decode import decode_http_body

                raw = decode_http_body(resp.read(), resp.headers.get("Content-Encoding"))
                html = raw.decode("utf-8", errors="replace")
                if _HTML_BACKOFF is not None:
                    _HTML_BACKOFF.record_success()
                return html
        except HTTPError as exc:
            if exc.code == 429 and _HTML_BACKOFF is not None:
                _HTML_BACKOFF.record_429()
                if _HTML_BACKOFF.should_retry(attempt):
                    wait_s = _HTML_BACKOFF.retry_wait_seconds(attempt)
                    log(
                        f"warn: HTML 429 for {url}, retrying in {wait_s}s "
                        f"(attempt {attempt + 1}/{MAX_429_RETRIES})",
                        err=True,
                    )
                    time.sleep(wait_s)
                    continue
                log(f"warn: HTML 429 exhausted for {url}", err=True)
                return None
            if exc.code in (404, 403):
                return None
            log(f"warn: transient HTML fetch failure for {url}: {exc}", err=True)
            return None
        except URLError as exc:
            log(f"warn: transient HTML fetch failure for {url}: {exc}", err=True)
            return None
    return None


def _iter_jobposting_nodes(data):
    """Yield schema.org JobPosting dicts from ld+json (@graph, lists, typed lists)."""
    if isinstance(data, list):
        for item in data:
            yield from _iter_jobposting_nodes(item)
        return
    if not isinstance(data, dict):
        return
    types = data.get("@type")
    type_names = types if isinstance(types, list) else [types]
    if "JobPosting" in type_names:
        yield data
    graph = data.get("@graph")
    if isinstance(graph, list):
        for item in graph:
            yield from _iter_jobposting_nodes(item)


def description_from_jobposting_ldjson(html_text: str) -> str:
    """Pull JobPosting.description from schema.org ld+json blocks."""
    if not html_text:
        return ""
    for block in re.findall(
        r'<script type="application/ld\+json"[^>]*>(.*?)</script>',
        html_text,
        re.S | re.I,
    ):
        try:
            data = json.loads(block.strip())
        except json.JSONDecodeError:
            continue
        for item in _iter_jobposting_nodes(data):
            text = clean_html_content(item.get("description") or "")
            if text.strip():
                return text
    return ""


def _location_from_jobposting(item: dict) -> str | None:
    """Format schema.org jobLocation into a short display string."""
    if not isinstance(item, dict):
        return None
    loc = item.get("jobLocation")
    nodes = loc if isinstance(loc, list) else [loc]
    parts: list[str] = []
    for node in nodes:
        if not isinstance(node, dict):
            continue
        addr = node.get("address") if isinstance(node.get("address"), dict) else node
        if not isinstance(addr, dict):
            continue
        chunk = ", ".join(
            p for p in (
                addr.get("addressLocality"),
                addr.get("addressRegion"),
                addr.get("addressCountry"),
            ) if p
        )
        if chunk:
            parts.append(chunk)
        elif node.get("name"):
            parts.append(str(node["name"]).strip())
    if not parts:
        return None
    # Dedupe while preserving order.
    seen: set[str] = set()
    out: list[str] = []
    for p in parts:
        if p not in seen:
            seen.add(p)
            out.append(p)
    return "; ".join(out)


def jobposting_fields_from_html(html_text: str) -> dict:
    """First JobPosting ld+json → date_posted / location (no description)."""
    out: dict = {"date_posted": None, "location": None}
    if not html_text:
        return out
    for block in re.findall(
        r'<script type="application/ld\+json"[^>]*>(.*?)</script>',
        html_text,
        re.S | re.I,
    ):
        try:
            data = json.loads(block.strip())
        except json.JSONDecodeError:
            continue
        for item in _iter_jobposting_nodes(data):
            raw_date = item.get("datePosted") or ""
            if isinstance(raw_date, str) and raw_date.strip():
                out["date_posted"] = raw_date.strip()[:10]
            loc = _location_from_jobposting(item)
            if loc:
                out["location"] = loc
            if out["date_posted"] or out["location"]:
                return out
    return out


def description_from_job_html(html_text: str) -> str:
    """Prefer the longer of JobPosting ld+json vs JazzHR #job-description HTML.

    Many applytojob.com pages only emit Organization schema, not JobPosting
    (verified live: Zealogics). Others emit a short JobPosting description
    while the full posting (responsibilities/requirements) is in the SSR
    ``#job-description`` body — taking ld+json first dropped those lists.
    """
    from_json = (description_from_jobposting_ldjson(html_text) or "").strip()
    soup = BeautifulSoup(html_text or "", "html.parser")
    node = soup.find(id="job-description")
    if node is None:
        node = soup.select_one(".job-details .job-description")
    from_html = clean_html_content(str(node)) if node is not None else ""
    from_html = from_html.strip()
    if len(from_html) > len(from_json) + 40:
        return from_html
    return from_json or from_html


def _lever_plain_intro(job: dict) -> str:
    plain = (job.get("descriptionPlain") or "").strip()
    if plain:
        return plain
    html_desc = job.get("description") or ""
    if isinstance(html_desc, str) and html_desc.strip():
        return clean_html_content(html_desc)
    parts: list[str] = []
    for key in ("openingPlain", "descriptionBodyPlain"):
        val = (job.get(key) or "").strip()
        if not val:
            raw = job.get(key.replace("Plain", "")) or ""
            if isinstance(raw, str) and raw.strip():
                val = clean_html_content(raw)
        if val:
            parts.append(val)
    return "\n\n".join(parts).strip()


def _lever_lists_and_additional(job: dict) -> list[str]:
    parts: list[str] = []
    for item in job.get("lists") or []:
        if not isinstance(item, dict):
            continue
        title = (item.get("text") or "").strip()
        content = clean_html_content(item.get("content") or "")
        if title and content:
            parts.append(f"{title}\n{content}")
        elif content:
            parts.append(content)
        elif title:
            parts.append(title)
    additional = (job.get("additionalPlain") or "").strip()
    if not additional:
        additional = clean_html_content(job.get("additional") or "")
    if additional:
        parts.append(additional)
    return parts


def workable_compose_description(detail: dict) -> str:
    """Workable v2 job payload: intro HTML plus requirements/benefits."""
    if not isinstance(detail, dict):
        return ""
    parts: list[str] = []
    intro = clean_html_content(detail.get("description") or "")
    if intro:
        parts.append(intro)
    for key, heading in (
        ("requirements", "Requirements"),
        ("benefits", "Benefits"),
    ):
        text = clean_html_content(detail.get(key) or "")
        if not text:
            continue
        if heading.lower() not in text[:80].lower():
            parts.append(f"{heading}\n{text}")
        else:
            parts.append(text)
    return "\n\n".join(p for p in parts if p).strip()


def pinpoint_compose_description(item: dict) -> str:
    """Pinpoint postings.json: description plus responsibilities/skills/benefits."""
    if not isinstance(item, dict):
        return ""
    parts: list[str] = []
    intro = clean_html_content(item.get("description") or "")
    if intro:
        parts.append(intro)
    for body_key, header_key, fallback in (
        ("key_responsibilities", "key_responsibilities_header", "Key responsibilities"),
        (
            "skills_knowledge_expertise",
            "skills_knowledge_expertise_header",
            "Skills, knowledge and expertise",
        ),
        ("benefits", "benefits_header", "Benefits"),
    ):
        text = clean_html_content(item.get(body_key) or "")
        if not text:
            continue
        heading = (item.get(header_key) or fallback).strip()
        parts.append(f"{heading}\n{text}" if heading else text)
    return "\n\n".join(p for p in parts if p).strip()


def lever_compose_description(job: dict) -> str:
    """Full Lever posting: intro + lists[] + additionalPlain.

    The hosted page renders descriptionPlain as the intro and ``lists`` as
    responsibilities/requirements. Returning descriptionPlain alone (when
    non-empty) dropped those HTML lists — verified live: nextgenfed Senior
    Statistician stored only the company blurb + location.
    """
    parts: list[str] = []
    intro = _lever_plain_intro(job)
    if intro:
        parts.append(intro)
    parts.extend(_lever_lists_and_additional(job))
    return "\n\n".join(p for p in parts if p).strip()


def smartrecruiters_description_from_detail(detail: dict) -> str:
    """Detail GET jobAd.sections — list endpoint has no description."""
    sections = ((detail.get("jobAd") or {}).get("sections") or {})
    if not isinstance(sections, dict):
        return ""
    preferred = (
        "jobDescription",
        "qualifications",
        "companyDescription",
        "additionalInformation",
    )
    parts: list[str] = []
    seen: set[str] = set()
    for key in preferred:
        block = sections.get(key)
        if not isinstance(block, dict):
            continue
        seen.add(key)
        title = (block.get("title") or "").strip()
        text = clean_html_content(block.get("text") or "")
        if not text:
            continue
        parts.append(f"{title}\n{text}".strip() if title else text)
    for key, block in sections.items():
        if key in seen or not isinstance(block, dict):
            continue
        title = (block.get("title") or "").strip()
        text = clean_html_content(block.get("text") or "")
        if not text:
            continue
        parts.append(f"{title}\n{text}".strip() if title else text)
    return "\n\n".join(parts).strip()


_SR_API_ID_RE = re.compile(r"^(\d{6,})")


def smartrecruiters_api_posting_id(value: str | None) -> str | None:
    """Map list id / public path segment to SmartRecruiters postings API id.

    Public ``jobs.smartrecruiters.com/{slug}/{id}-{seo}`` paths and legacy
    ``REF…`` refs must not be sent to ``/postings/{id}`` (API returns 400).
    Accept bare digits or a leading numeric id before ``-``.
    """
    raw = (value or "").strip()
    if not raw:
        return None
    if raw.isdigit():
        return raw
    m = _SR_API_ID_RE.match(raw)
    if m:
        return m.group(1)
    return None


def rippling_description_from_detail(detail: dict) -> str:
    """Rippling detail `description` is often a dict of HTML sections
    (company/role/...), not a plain string."""
    desc = detail.get("description")
    if isinstance(desc, str):
        return clean_html_content(desc)
    if isinstance(desc, dict):
        preferred = ("company", "role", "responsibilities", "requirements", "benefits")
        parts: list[str] = []
        seen: set[str] = set()
        for key in preferred:
            raw = desc.get(key)
            if isinstance(raw, str) and raw.strip():
                seen.add(key)
                parts.append(clean_html_content(raw))
        for key, raw in desc.items():
            if key in seen or not isinstance(raw, str) or not raw.strip():
                continue
            parts.append(clean_html_content(raw))
        return "\n\n".join(parts).strip()
    return ""


def slug_candidates(company: str) -> list[str]:
    base = re.sub(r"\b(inc|llc|corp|corporation|ltd|co|company)\b\.?", "", company.lower())
    base = re.sub(r"[^a-z0-9\s-]", "", base).strip()
    no_space = re.sub(r"\s+", "", base)
    hyphenated = re.sub(r"\s+", "-", base)
    candidates = [no_space]
    if hyphenated != no_space:
        candidates.append(hyphenated)
    return [c for c in candidates if c]


def guess_new_slugs(
    listings_paths: list[Path],
    registry: dict,
    max_probes: int,
    *,
    deadline_monotonic: float | None = None,
) -> tuple[int, int]:
    """Known slugs so far only cover companies whose Indeed/LinkedIn listing
    happened to link straight to a Greenhouse/Lever/Ashby URL. Most
    companies on these ATSs never show that in an aggregator listing at
    all - guessing a slug from the company name and probing it directly
    catches those too. Failed guesses are cached permanently
    (tried_and_failed) so the same non-match is never re-probed.

    ``deadline_monotonic`` (``time.monotonic()``) stops probing so guesses
    cannot steal the known-slug fetch budget when this runs *after* fetch.
    """
    known = {ats: set(registry[ats]) for ats in SLUG_PATTERNS}
    tried = {ats: set(registry["tried_and_failed"][ats]) for ats in SLUG_PATTERNS}

    companies = set()
    for path in listings_paths:
        if not path.exists():
            continue
        try:
            listings = json.loads(path.read_text())
        except json.JSONDecodeError:
            continue
        for item in listings:
            if not isinstance(item, dict):
                continue
            c = item.get("company")
            if c and str(c).lower() != "nan":
                companies.add(str(c))

    added, probed, rate_limited = 0, 0, 0
    for company in companies:
        if probed >= max_probes:
            break
        if deadline_monotonic is not None and time.monotonic() >= deadline_monotonic:
            log("guess budget exhausted — stopping speculative probes")
            break
        for ats in SLUG_PATTERNS:
            if probed >= max_probes:
                break
            if deadline_monotonic is not None and time.monotonic() >= deadline_monotonic:
                break
            for slug in slug_candidates(company):
                if slug in known[ats] or slug in tried[ats]:
                    continue
                if deadline_monotonic is not None and time.monotonic() >= deadline_monotonic:
                    break
                probed += 1
                if ats == "personio":
                    time.sleep(PERSONIO_PROBE_DELAY_S)
                try:
                    found = probe_slug(ats, slug)
                except TransientFetchError:
                    # Rate-limited/server error, not a genuine "doesn't
                    # exist" - skip without caching either way, so it gets
                    # a fair retry on a future run instead of being
                    # permanently blacklisted for a transient hiccup.
                    rate_limited += 1
                    continue
                if found:
                    registry[ats].append(slug)
                    known[ats].add(slug)
                    added += 1
                    break  # found the right variant for this company/ATS, stop trying others
                else:
                    registry["tried_and_failed"][ats].append(slug)
                    tried[ats].add(slug)
    if rate_limited:
        log(f"skipped {rate_limited} probe(s) due to rate-limit/server errors (not cached, will retry later)")
    return added, probed


class TransientFetchError(Exception):
    """Rate-limited, server error, or timeout - NOT the same as a genuine
    404 'this slug doesn't exist'. Observed live: raising max-guesses to
    300 made guess_new_slugs hit Personio's rate limit on nearly every
    probe in a batch - if that gets treated the same as a 404, a perfectly
    valid company slug gets permanently blacklisted in tried_and_failed
    just because we asked too fast, never to be probed again."""


class SlugNotFound(Exception):
    """Listing URL returned HTTP 404/410 — the board slug is gone."""


class ListingNotModified(Exception):
    """Conditional GET 304 — listing body unchanged."""


def listing_board_outcome(
    *,
    got_n: int,
    added_ids: int,
    not_modified: bool = False,
) -> str:
    """Sidecar outcome: 304 / pending relevant rows / newly seen rows.

    ``added_ids`` counts rows newly inserted into the batch ``seen`` map.
    ``got_n`` counts rows the scraper emitted (already unknown to skip-urls).
    Continuous poll reuses a daily listing file that seeds ``seen``, so a
    Lever (or other ATS) board can re-emit skip-unknown jobs with
    ``got_n > 0`` and ``added_ids == 0``. Treat that as ``changed`` so merge
    runs — otherwise rows park in the listing forever while the unit stays
    ``unchanged`` and ``relevant_new`` stays 0.
    """
    if not_modified:
        return "skipped_304"
    if int(added_ids or 0) > 0 or int(got_n or 0) > 0:
        return "changed"
    return "unchanged"


def fetch_json(
    url: str,
    method: str = "GET",
    body: bytes | None = None,
    *,
    not_found_codes: tuple[int, ...] = (404,),
    require_json_content_type: bool = False,
    headers: dict | None = None,
    max_retries: int = 3,
    url_class: str = "detail",
    enable_404_circuit: bool = False,
) -> dict | list | None:
    if enable_404_circuit:
        try:
            from http_cache import should_skip_detail_404

            if should_skip_detail_404(url):
                return None
        except Exception:
            pass
    # Detail circuit also treats HTTP 400 as a terminal miss (SmartRecruiters
    # REF/SEO-slug ids) so poll/backfill stop re-hammering dead posting URLs.
    effective_not_found = tuple(not_found_codes)
    if enable_404_circuit and 400 not in effective_not_found:
        effective_not_found = effective_not_found + (400,)
    hdrs = {
        "User-Agent": "Mozilla/5.0 (compatible; job-hunter-agent/1.0)",
        "Accept": "application/json",
        "Accept-Encoding": "gzip, deflate",
    }
    if headers:
        hdrs.update(headers)
    last_exc: Exception | None = None
    for attempt in range(max(1, int(max_retries))):
        req = Request(url, data=body, method=method, headers=hdrs)
        try:
            with _keepalive_urlopen(req, timeout=20) as resp:
                resp_etag = (resp.headers.get("ETag") or "").strip() or None
                resp_lm = (resp.headers.get("Last-Modified") or "").strip() or None
                raw = resp.read()
                from http_decode import decode_http_body

                raw = decode_http_body(raw, resp.headers.get("Content-Encoding"))
                if require_json_content_type:
                    ct = (resp.headers.get("Content-Type") or "").lower()
                    # BambooHR returns HTML 200 (marketing homepage) for unknown
                    # tenants instead of 404 - treat non-JSON as "slug missing".
                    if "json" not in ct:
                        return None
                # Seed listing validators even on the plain fetch_json path so a
                # later JOBHUNTER_LISTING_CONDITIONAL pass can send If-None-Match.
                if str(url_class or "").startswith("listing") and (resp_etag or resp_lm):
                    try:
                        from http_cache import body_hash as _body_hash
                        from http_cache import update_validators

                        update_validators(
                            url,
                            etag=resp_etag,
                            last_modified=resp_lm,
                            body_hash_val=_body_hash(raw),
                        )
                    except Exception:
                        pass
                if enable_404_circuit:
                    try:
                        from http_cache import clear_detail_404

                        clear_detail_404(url)
                    except Exception:
                        pass
                return json.loads(raw)
        except HTTPError as exc:
            listing_gone = (
                str(url_class or "") in ("listing_peek", "listing")
                and exc.code in (404, 410)
            )
            if listing_gone or exc.code in effective_not_found:
                try:
                    from poll_log import log_fetch_error

                    log_fetch_error(url, exc, status=exc.code, url_class=url_class)
                except Exception:
                    pass
                if enable_404_circuit and exc.code in (404, 400, 410):
                    try:
                        from http_cache import record_detail_404

                        record_detail_404(url, status=exc.code)
                    except Exception:
                        pass
                if listing_gone or (
                    str(url_class or "") in ("listing_peek", "listing")
                    and exc.code in (404, 410)
                ):
                    raise SlugNotFound(url) from exc
                return None
            last_exc = exc
            from poll_backoff import http_should_retry, sleep_http_backoff

            if http_should_retry(exc.code, attempt):
                sleep_http_backoff(exc.headers, attempt, url=url)
                continue
            log(f"warn: transient fetch failure for {url}: {exc}", err=True)
            try:
                from poll_log import log_fetch_error

                log_fetch_error(url, exc, status=exc.code, url_class="detail")
            except Exception:
                pass
            raise TransientFetchError(str(exc)) from exc
        except json.JSONDecodeError as exc:
            # Non-JSON body with a 200 (BambooHR unknown tenant, etc.)
            if require_json_content_type:
                return None
            log(f"warn: transient fetch failure for {url}: non-JSON body", err=True)
            try:
                from poll_log import log_fetch_error

                log_fetch_error(url, exc, url_class="detail", status=200)
            except Exception:
                pass
            raise TransientFetchError(f"non-JSON body from {url}")
        except URLError as exc:
            last_exc = exc
            log(f"warn: transient fetch failure for {url}: {exc}", err=True)
            try:
                from poll_log import log_fetch_error

                log_fetch_error(url, exc, url_class="detail")
            except Exception:
                pass
            raise TransientFetchError(str(exc)) from exc
    if last_exc is not None:
        raise TransientFetchError(str(last_exc)) from last_exc
    return None


def _listing_fetch_json(
    url: str,
    *,
    platform: str | None = None,
    unit_id: str | None = None,
    url_class: str = "listing_peek",
    **kwargs,
) -> dict | list | None:
    """Listing board fetch — conditional GET when JOBHUNTER_LISTING_CONDITIONAL=1."""
    try:
        from http_client import fetch_listing_json, listing_conditional_enabled

        if listing_conditional_enabled():
            data = fetch_listing_json(
                url,
                url_class=url_class,
                platform=platform,
                unit_id=unit_id or platform,
                headers=kwargs.get("headers"),
            )
            if isinstance(data, dict) and data.get("__not_modified__"):
                raise ListingNotModified()
            return data
    except ListingNotModified:
        raise
    except SlugNotFound:
        raise
    except Exception as exc:
        try:
            log(f"warn: listing conditional fetch failed for {url}: {exc}", err=True)
        except Exception:
            pass
    kwargs.pop("url_class", None)
    kwargs.pop("enable_404_circuit", None)
    return fetch_json(url, url_class=url_class, enable_404_circuit=False, **kwargs)


def _record_board_listing_fingerprint(
    platform: str,
    slug: str,
    url: str,
    ids: list,
) -> tuple[str, bool]:
    """Persist listing-id fingerprint; return (fp, unchanged_vs_prior)."""
    from incremental_scrape import listings_fingerprint

    fp = listings_fingerprint(ids)
    unchanged = False
    try:
        from ats_board_activity import board_listings_unchanged, record_listings_fingerprint

        unchanged = board_listings_unchanged(platform, slug, fp)
        record_listings_fingerprint(platform, slug, fp)
    except Exception:
        pass
    try:
        from http_cache import set_pending_fingerprint

        set_pending_fingerprint(url, fp)
    except Exception:
        pass
    return fp, unchanged


def board_outcomes_path(listing_path: Path) -> Path:
    """Sidecar JSON of per-board poll outcomes next to an ATS listing file."""
    return listing_path.with_name(listing_path.stem + ".board_outcomes.json")


def fingerprint_gate_enabled() -> bool:
    """When on, unchanged listing-id fingerprints short-circuit board scrapes.

    Default OFF (FINAL_PLAN B2): always record pending fingerprints + promote
    after successful poll checks; do not skip scrape on fp match until logs
    justify enabling ``JOBHUNTER_FINGERPRINT_GATE=1``.
    """
    raw = (os.environ.get("JOBHUNTER_FINGERPRINT_GATE") or "").strip().lower()
    return raw in ("1", "true", "yes", "on")


def fetch_xml(url: str) -> ET.Element | None:
    """Personio's feed is XML, not JSON - everything else here is JSON, so
    this is kept separate rather than overloading fetch_json."""
    req = Request(url, headers={
        "User-Agent": "Mozilla/5.0 (compatible; job-hunter-agent/1.0)",
        "Accept": "application/xml",
        "Accept-Encoding": "gzip, deflate",
    })
    try:
        with urlopen(req, timeout=20) as resp:
            from http_decode import decode_http_body

            raw = decode_http_body(resp.read(), resp.headers.get("Content-Encoding"))
            return ET.fromstring(raw)
    except HTTPError as exc:
        if exc.code == 404:
            return None
        log(f"warn: transient fetch failure for {url}: {exc}", err=True)
        raise TransientFetchError(str(exc)) from exc
    except (URLError, ET.ParseError) as exc:
        log(f"warn: transient fetch failure for {url}: {exc}", err=True)
        raise TransientFetchError(str(exc)) from exc


PROBE_URLS = {
    "greenhouse": "https://boards-api.greenhouse.io/v1/boards/{slug}/jobs",
    "lever": "https://api.lever.co/v0/postings/{slug}?mode=json",
    "ashby": "https://api.ashbyhq.com/posting-api/job-board/{slug}",
    "recruitee": "https://{slug}.recruitee.com/api/offers/",
    "personio": "https://{slug}.jobs.personio.de/xml?language=en",
    "workable": "https://apply.workable.com/api/v1/widget/accounts/{slug}",
    "smartrecruiters": "https://api.smartrecruiters.com/v1/companies/{slug}/postings?limit=100&offset=0",
    "rippling": "https://ats.rippling.com/api/v1/board/{slug}/jobs",
    "breezy": "https://{slug}.breezy.hr/json",
    "bamboohr": "https://{slug}.bamboohr.com/careers/list",
    "teamtailor": "https://{slug}/jobs.json",
    "jazzhr": "https://{slug}.applytojob.com/apply",
    "pinpoint": "https://{slug}.pinpointhq.com/postings.json",
}


def teamtailor_board_host(slug: str) -> str:
    """Careers hostname for a Teamtailor board.

    Most registry rows are the subdomain (``grouponede``). A few HOT boards
    store the full host (``spokeo.na.teamtailor.com``). Listing URLs are
    ``https://{host}/jobs.json`` — a bare slug must not become
    ``https://grouponede/jobs.json`` (that DNS miss tripped flaky circuits).
    """
    s = str(slug or "").strip().lower().strip("/")
    if not s:
        return s
    if s == "teamtailor.com" or s.endswith(".teamtailor.com"):
        return s
    return f"{s}.teamtailor.com"


def probe_slug(ats: str, slug: str) -> bool:
    """Lightweight existence check - a real board, whether or not it
    currently has any AI/ML-relevant openings (a company with zero
    matching jobs right now is still a valid slug worth keeping for next
    time, so this deliberately doesn't filter by title relevance).

    Exceptions where an empty board is indistinguishable from a missing
    slug (SmartRecruiters returns 200 + empty content for unknowns) -
    require at least one posting so guess_new_slugs doesn't pollute the
    registry. URL extraction still adds those slugs without probing.
    """
    url = PROBE_URLS[ats].format(slug=slug)
    if ats == "teamtailor":
        url = f"https://{teamtailor_board_host(slug)}/jobs.json"
    if ats == "personio":
        for tld in ("de", "com"):
            root = fetch_xml(
                f"https://{slug}.jobs.personio.{tld}/xml?language=en"
            )
            if root is not None and root.tag == "workzag-jobs":
                return True
        return False
    if ats == "jazzhr":
        html_text = fetch_html(url)
        return bool(html_text and re.search(r"/apply/[A-Za-z0-9]+/", html_text))
    if ats == "breezy":
        # Unknown Breezy tenants return Akamai/CDN 403 HTML, not 404.
        data = fetch_json(url, not_found_codes=(404, 403))
    elif ats == "bamboohr":
        data = fetch_json(url, require_json_content_type=True)
    elif ats == "pinpoint":
        data = fetch_json(
            url,
            headers={
                "Accept": "application/json, text/javascript, */*; q=0.01",
                "X-Requested-With": "XMLHttpRequest",
            },
        )
    else:
        data = fetch_json(url)
    if data is None:
        return False
    if ats == "lever":
        return isinstance(data, list)
    if ats == "rippling":
        return isinstance(data, list)
    if ats == "breezy":
        return isinstance(data, list)
    if ats == "recruitee":
        return isinstance(data.get("offers"), list) if isinstance(data, dict) else False
    if ats == "workable":
        return isinstance(data.get("jobs"), list) if isinstance(data, dict) else False
    if ats == "smartrecruiters":
        # Invalid company identifiers also return 200 + empty content —
        # only treat as real when the board actually has postings.
        if not isinstance(data, dict):
            return False
        return int(data.get("totalFound") or 0) > 0 or bool(data.get("content"))
    if ats == "bamboohr":
        return isinstance(data.get("result"), list) if isinstance(data, dict) else False
    if ats == "teamtailor":
        return isinstance(data.get("items"), list) if isinstance(data, dict) else False
    if ats == "pinpoint":
        return isinstance(data.get("data"), list) if isinstance(data, dict) else False
    return isinstance(data.get("jobs"), list) if isinstance(data, dict) else False



def _greenhouse_rows_from_jobs(
    jobs: list,
    slug: str,
    *,
    with_content: bool,
) -> list[dict]:
    """Build Greenhouse listing rows from light or content job dicts."""
    out: list[dict] = []
    for job in jobs or []:
        if not isinstance(job, dict):
            continue
        title = job.get("title", "")
        if not is_relevant(title):
            continue
        job_url = job.get("absolute_url")
        if _skip_if_known(job_url):
            continue
        content = job.get("content") if with_content else ""
        fragment, plain = _description_html_pair(content) if content else ("", "")
        if content and not plain:
            plain = clean_html_content(content)
        row = {
            "title": title,
            "company": slug,
            "site": "greenhouse",
            "job_url": job_url,
            "job_url_direct": job_url,
            "description": plain,
            "date_posted": (
                (job.get("first_published") or job.get("updated_at") or "")[:10]
                or None
            ),
            "job_type": "fulltime",
            "location": (job.get("location") or {}).get("name"),
            "search_term": "ats:greenhouse",
        }
        if fragment:
            row["description_html"] = fragment
        out.append(_with_posting_key(row))
    return out


def _greenhouse_fetch_one(slug: str, job_id) -> dict | None:
    """One Greenhouse job, not the board ``?content=true`` payload."""
    jid = str(job_id).strip()
    if not slug or not jid:
        return None
    url = f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs/{jid}"
    try:
        data = fetch_json(
            url,
            url_class="detail",
            enable_404_circuit=True,
            max_retries=2,
        )
    except Exception as exc:
        try:
            log(
                f"warn: greenhouse job {slug}/{jid} fetch failed; "
                f"using light list: {exc}",
                err=True,
            )
        except Exception:
            pass
        return None
    if not isinstance(data, dict) or data.get("__not_modified__"):
        return None
    return data


def scrape_greenhouse(slug: str) -> list[dict]:
    """Greenhouse board scrape: light list, then per-job content for new ids.

    Warm boards (all relevant URLs already known) skip detail fetches.
    New relevant ids use ``/jobs/{id}`` only — never the full-board
    ``?content=true`` payload. A failed detail fetch keeps the light row.
    ``JOBHUNTER_FINGERPRINT_GATE`` stays off unless the operator sets it.
    """
    list_url = f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs"
    light = _listing_fetch_json(
        list_url,
        platform="greenhouse", unit_id=slug,
    )
    if isinstance(light, dict) and light.get("__not_modified__"):
        raise ListingNotModified()
    if not light:
        return []
    light_jobs = light.get("jobs") or []
    if not isinstance(light_jobs, list):
        return []

    ids = [j.get("id") for j in light_jobs if isinstance(j, dict)]
    _fp, fp_unchanged = _record_board_listing_fingerprint(
        "greenhouse", slug, list_url, ids,
    )
    if fp_unchanged and fingerprint_gate_enabled():
        # Id-set unchanged → no new postings; skip content payload.
        return []

    pending: list[dict] = []
    for job in light_jobs:
        if not isinstance(job, dict):
            continue
        title = job.get("title", "")
        if not is_relevant(title):
            continue
        job_url = job.get("absolute_url")
        if _skip_if_known(job_url):
            continue
        pending.append(job)

    if not pending:
        return []

    detailed: list[dict] = []
    light_only: list[dict] = []
    for job in pending:
        jid = job.get("id")
        one = _greenhouse_fetch_one(slug, jid) if jid is not None else None
        if isinstance(one, dict) and (
            one.get("title") or one.get("absolute_url") or one.get("content")
        ):
            detailed.append(one)
        else:
            light_only.append(job)
    out: list[dict] = []
    if detailed:
        out.extend(_greenhouse_rows_from_jobs(detailed, slug, with_content=True))
    if light_only:
        out.extend(_greenhouse_rows_from_jobs(light_only, slug, with_content=False))
    return out


def _lever_date_posted(job: dict) -> str | None:
    """Lever postings expose ``createdAt`` as ms epoch (sometimes ISO string)."""
    created = job.get("createdAt")
    if isinstance(created, (int, float)) and created:
        try:
            return datetime.utcfromtimestamp(created / 1000).strftime("%Y-%m-%d")
        except (OverflowError, OSError, ValueError):
            return None
    if isinstance(created, str) and created.strip():
        return created.strip()[:10]
    return None


def _lever_recency_key(job: dict) -> tuple[float, float]:
    """Sort key: newest ``createdAt`` first (API order is not recency)."""
    created = job.get("createdAt")
    updated = job.get("updatedAt")
    c = float(created) if isinstance(created, (int, float)) else 0.0
    u = float(updated) if isinstance(updated, (int, float)) else 0.0
    return (c, u)


def scrape_lever(slug: str) -> list[dict]:
    """Lever board scrape — full listing (coverage) + newest-first emit.

    Uses the unlimited ``?mode=json`` URL so If-None-Match / ETag stays a
    single board validator (page-0 peek is unsafe: Lever's default order is
    not by ``createdAt``, so new roles can appear off page 0). On 200, sort
    by ``createdAt`` desc so relevant new rows surface as best-recency first.
    Host pause after 429 backs off remaining in-process Lever boards.
    """
    if lever_host_paused():
        raise TransientFetchError("lever.co host pause after 429")
    list_url = f"https://api.lever.co/v0/postings/{slug}?mode=json"
    try:
        data = _listing_fetch_json(list_url, platform="lever", unit_id=slug)
    except TransientFetchError as exc:
        err_l = str(exc).lower()
        if "429" in err_l or "too many requests" in err_l:
            trip_lever_host_pause()
        raise
    if isinstance(data, dict) and data.get("__not_modified__"):
        raise ListingNotModified()
    if not data:
        return []
    if not isinstance(data, list):
        return []
    jobs = [j for j in data if isinstance(j, dict)]
    ids = [j.get("id") for j in jobs]
    _fp, fp_unchanged = _record_board_listing_fingerprint(
        "lever", slug, list_url, ids,
    )
    if fp_unchanged and fingerprint_gate_enabled():
        return []
    # Newest first — Lever's API order is not chronological.
    jobs.sort(key=_lever_recency_key, reverse=True)
    out = []
    for job in jobs:
        title = job.get("text", "")
        if not is_relevant(title):
            continue
        job_url = job.get("hostedUrl")
        apply_url = job.get("applyUrl")
        if _skip_if_known(job_url or apply_url):
            continue
        cat = job.get("categories") or {}
        lever_row = {
            "title": title,
            "company": slug,
            "site": "lever",
            "job_url": job_url,
            "job_url_direct": apply_url or job_url,
            "description": lever_compose_description(job),
            "date_posted": _lever_date_posted(job),
            "job_type": "fulltime",
            "location": cat.get("location"),
            "search_term": "ats:lever",
        }
        lever_html = _lever_description_html(job)
        if lever_html:
            lever_row["description_html"] = lever_html
        out.append(_with_posting_key(lever_row))
    return out


def scrape_ashby(slug: str) -> list[dict]:
    if not ashby_slug_is_pollable(slug):
        raise SlugNotFound(f"ashby invalid slug: {slug!r}")
    list_url = ashby_board_url(slug)
    data = _listing_fetch_json(list_url, platform="ashby", unit_id=slug)
    if isinstance(data, dict) and data.get("__not_modified__"):
        raise ListingNotModified()
    if not data:
        return []
    jobs = data.get("jobs", []) if isinstance(data, dict) else []
    if not isinstance(jobs, list):
        return []
    ids = [j.get("id") for j in jobs if isinstance(j, dict)]
    _fp, fp_unchanged = _record_board_listing_fingerprint(
        "ashby", slug, list_url, ids,
    )
    if fp_unchanged and fingerprint_gate_enabled():
        return []
    out = []
    for job in jobs:
        title = job.get("title", "")
        if not is_relevant(title):
            continue
        job_url = job.get("jobUrl") or job.get("applyUrl")
        if _skip_if_known(job_url):
            continue
        ashby_plain = job.get("descriptionPlain") or ""
        ashby_html, ashby_from_html = _description_html_pair(
            job.get("descriptionHtml") or ""
        )
        if not ashby_plain and ashby_from_html:
            ashby_plain = ashby_from_html
        ashby_row = {
            "title": title,
            "company": slug,
            "site": "ashby",
            "job_url": job_url,
            "job_url_direct": job.get("applyUrl") or job.get("jobUrl"),
            "description": ashby_plain,
            "date_posted": (job.get("publishedAt") or "")[:10] or None,
            "job_type": "fulltime",
            "location": job.get("location"),
            "search_term": "ats:ashby",
        }
        if ashby_html:
            ashby_row["description_html"] = ashby_html
        out.append(_with_posting_key(ashby_row))
    return out


def _recruitee_location(job: dict) -> str:
    """Prefer the board location string; append ISO country when missing.

    Dutch boards often emit endonyms (``…, Nederland``) without ``, NL``.
    Appending ``country_code`` gives discovery_filters a reliable non-US cue
    even when the free-text country name is unfamiliar.
    """
    loc = str(job.get("location") or "").strip()
    cc = str(job.get("country_code") or "").strip()
    if not cc or len(cc) != 2:
        return loc
    if re.search(rf"(?:,\s*)?{re.escape(cc)}\s*$", loc, re.I):
        return loc
    return f"{loc}, {cc.upper()}" if loc else cc.upper()


def scrape_recruitee(slug: str) -> list[dict]:
    data = fetch_json(f"https://{slug}.recruitee.com/api/offers/")
    if not data:
        return []
    out = []
    for job in data.get("offers", []):
        title = job.get("title", "")
        if not is_relevant(title):
            continue
        job_url = job.get("careers_url")
        if _skip_if_known(job_url):
            continue
        out.append({
            "title": title,
            "company": job.get("company_name") or slug,
            "site": "recruitee",
            "job_url": job_url,
            "job_url_direct": job.get("careers_apply_url") or job_url,
            "description": job.get("description"),
            "date_posted": (job.get("published_at") or "")[:10] or None,
            "job_type": "fulltime",
            "location": _recruitee_location(job),
            "search_term": "ats:recruitee",
        })
    return out


def scrape_personio(slug: str) -> list[dict]:
    """Personio XML board — prefer ``.de``, fall back to ``.com`` on miss.

    429/5xx from ``fetch_xml`` raise ``TransientFetchError`` (do not flip TLD).
    """
    root = fetch_xml(f"https://{slug}.jobs.personio.de/xml?language=en")
    tld = "de"
    if root is None:
        root = fetch_xml(f"https://{slug}.jobs.personio.com/xml?language=en")
        tld = "com"
    if root is None:
        return []
    out = []
    # Prefer /job/<id> deep links (verified live 2026-08). Fragment-only
    # careers URLs were a fallback when deep links looked unreliable; they
    # still work but detail enrichment needs the real job page.
    careers_url = f"https://{slug}.jobs.personio.{tld}/?language=en"
    for pos in root.findall("position"):
        title = pos.findtext("name") or ""
        if not is_relevant(title):
            continue
        descriptions = []
        for jd in pos.findall("jobDescriptions/jobDescription"):
            name = jd.findtext("name") or ""
            value = jd.findtext("value") or ""
            descriptions.append(f"{name}\n{value}" if name else value)
        pos_id = pos.findtext("id") or ""
        if pos_id:
            job_url = f"https://{slug}.jobs.personio.{tld}/job/{pos_id}?language=en"
        else:
            job_url = careers_url
        if _skip_if_known(job_url):
            continue
        description = "\n\n".join(d for d in descriptions if d).strip()
        # Some boards ship empty jobDescriptions in XML; detail HTML still
        # has .jb-description-item / .detail-block-description bodies.
        if len(description) < 40 and pos_id:
            page = fetch_html(job_url)
            if page:
                description = personio_description_from_html(page) or description
        if len(description.strip()) < 40:
            # Empty JD is not useful for triage — skip rather than store stubs.
            continue
        out.append({
            "title": title,
            "company": pos.findtext("subcompany") or slug,
            "site": "personio",
            "job_url": job_url,
            "job_url_direct": job_url,
            "description": description,
            "date_posted": (pos.findtext("createdAt") or "")[:10] or None,
            "job_type": "fulltime",
            "location": pos.findtext("office"),
            "search_term": "ats:personio",
        })
    return out


def personio_description_from_html(html_text: str) -> str:
    """Personio hosted job page: compose .jb-description-item blocks."""
    if not html_text:
        return ""
    soup = BeautifulSoup(html_text, "html.parser")
    parts: list[str] = []
    items = soup.select(".jb-description-item") or soup.select(".detail-block-description")
    for node in items:
        text = clean_html_content(str(node))
        if text.strip():
            parts.append(text.strip())
    if parts:
        # Dedupe near-identical rich-text duplicates Personio nests.
        uniq: list[str] = []
        seen: set[str] = set()
        for p in parts:
            key = re.sub(r"\s+", " ", p).strip().lower()
            if key in seen:
                continue
            seen.add(key)
            uniq.append(p)
        return "\n\n".join(uniq).strip()
    return description_from_job_html(html_text)

def _released_day_is_stale(raw: str | None) -> bool:
    """True when a listing date is at least the stale-listing window old.

    Missing or unparseable stamps are not stale — those rows stay eligible
    so a board is not dropped just because the feed omitted a date.
    """
    day = (raw or "")[:10]
    if not day:
        return False
    try:
        from discovery_filters import is_stale_posted_date

        return bool(is_stale_posted_date(day))
    except Exception:
        return False


def smartrecruiters_peek_ids(data: dict) -> list:
    """Fingerprint tokens for a page-0 peek: ``totalFound`` plus first-page ids.

    AbbVie-class boards (``totalFound=1854``) must not full-paginate when the
    peek set is unchanged. Including ``tf:N`` catches adds beyond offset 100
    that leave page-0 ids alone.
    """
    total = int(data.get("totalFound") or 0)
    ids: list = [f"tf:{total}"]
    for job in data.get("content") or []:
        if isinstance(job, dict) and job.get("id") is not None:
            ids.append(job.get("id"))
    return ids


def scrape_smartrecruiters(slug: str) -> list[dict]:
    """api.smartrecruiters.com public postings API - no auth. Paginated.

    List payload has titles/locations but no JD body; for title-relevant
    roles only, pull sections from the per-posting detail endpoint (same
    pattern as Workable/BambooHR).

    Coverage poll: page-0 peek for every SR board (not a ≤80 VIP lane).
    Full offset + detail N+1 only when ``(totalFound, page-0 ids)`` changed
    (or the listing GET was not 304). An unchanged peek still emits fresh
    page-0 roles that are not already known — a prior ingest miss must not
    wait for the id set to change. Stale page-0 roles are not re-fetched.
    """
    out = []
    offset = 0
    peek_unchanged = False
    list_base = f"https://api.smartrecruiters.com/v1/companies/{slug}/postings"
    for _ in range(30):  # hard cap: 3000 postings
        list_url = f"{list_base}?limit=100&offset={offset}"
        if offset == 0:
            data = _listing_fetch_json(
                list_url, platform="smartrecruiters", unit_id=slug,
            )
            if isinstance(data, dict) and data.get("__not_modified__"):
                raise ListingNotModified()
        else:
            data = fetch_json(list_url, url_class="listing_page")
        if not data or not isinstance(data, dict):
            break
        if offset == 0:
            ids = smartrecruiters_peek_ids(data)
            _fp, fp_unchanged = _record_board_listing_fingerprint(
                "smartrecruiters", slug, list_url, ids,
            )
            if fp_unchanged:
                peek_unchanged = True
                total = int(data.get("totalFound") or 0)
                log(
                    f"  smartrecruiters/{slug}: page-0 peek unchanged "
                    f"(totalFound={total}), skip paginate; "
                    f"still emit fresh unknown page-0 roles"
                )
        content = data.get("content") or []
        for job in content:
            if job.get("visibility") not in (None, "PUBLIC"):
                continue
            title = job.get("name") or ""
            if not is_relevant(title):
                continue
            loc = job.get("location") or {}
            location = ", ".join(
                p for p in (loc.get("city"), loc.get("region"), loc.get("country")) if p
            )
            job_id = smartrecruiters_api_posting_id(job.get("id")) or ""
            job_url = (
                job.get("postingUrl")
                or f"https://jobs.smartrecruiters.com/{slug}/{job_id}"
            )
            if _skip_if_known(job_url):
                continue
            if peek_unchanged and _released_day_is_stale(job.get("releasedDate")):
                continue
            description = ""
            company_name = slug
            if job_id:
                try:
                    detail = fetch_json(
                        f"https://api.smartrecruiters.com/v1/companies/{slug}/postings/{job_id}",
                        enable_404_circuit=True,
                    )
                except TransientFetchError:
                    detail = None
                if isinstance(detail, dict):
                    description = smartrecruiters_description_from_detail(detail)
                    company = detail.get("company") or {}
                    if isinstance(company, dict) and company.get("name"):
                        company_name = company["name"]
                    job_url = detail.get("postingUrl") or job_url
            out.append(_with_posting_key({
                "title": title,
                "company": company_name,
                "site": "smartrecruiters",
                "job_url": job_url,
                "job_url_direct": job_url,
                "description": description,
                "date_posted": (job.get("releasedDate") or "")[:10] or None,
                "job_type": "fulltime",
                "location": location or None,
                "search_term": "ats:smartrecruiters",
            }))
        if peek_unchanged:
            break
        if len(content) < 100 or offset + 100 >= int(data.get("totalFound") or 0):
            break
        offset += 100
    return out


def scrape_workable(slug: str) -> list[dict]:
    """apply.workable.com public widget JSON - no auth.

    List payload has titles/locations but not full HTML descriptions; for
    title-relevant roles only, pull description from the v2 job endpoint
    (one extra GET per match - boards after title filter are small).
    """
    data = fetch_json(f"https://apply.workable.com/api/v1/widget/accounts/{slug}")
    if not data or not isinstance(data, dict):
        return []
    company_name = data.get("name") or slug
    out = []
    for job in data.get("jobs") or []:
        title = job.get("title") or ""
        if not is_relevant(title):
            continue
        shortcode = job.get("shortcode") or ""
        job_url = (
            job.get("application_url")
            or job.get("url")
            or job.get("shortlink")
            or (f"https://apply.workable.com/j/{shortcode}" if shortcode else None)
        )
        location = ", ".join(
            p for p in (job.get("city"), job.get("state"), job.get("country")) if p
        )
        if _skip_if_known(job_url):
            continue
        description = ""
        if shortcode:
            detail = fetch_json(
                f"https://apply.workable.com/api/v2/accounts/{slug}/jobs/{shortcode}",
                enable_404_circuit=True,
            )
            if isinstance(detail, dict):
                description = workable_compose_description(detail)
        out.append(_with_posting_key({
            "title": title,
            "company": company_name,
            "site": "workable",
            "job_url": job_url,
            "job_url_direct": job_url,
            "description": description,
            "date_posted": (job.get("published_on") or job.get("created_at") or "")[:10] or None,
            "job_type": "fulltime",
            "location": location or None,
            "search_term": "ats:workable",
        }))
    return out


def scrape_rippling(slug: str) -> list[dict]:
    """ats.rippling.com public board JSON - no auth.

    List payload has titles/locations but not descriptions; detail GET
    ``/api/v1/board/{slug}/jobs/{uuid}`` includes the JD body.
    """
    data = fetch_json(f"https://ats.rippling.com/api/v1/board/{slug}/jobs")
    if not isinstance(data, list):
        return []
    out = []
    for job in data:
        title = job.get("name") or ""
        if not is_relevant(title):
            continue
        uuid = job.get("uuid") or ""
        job_url = job.get("url") or (
            f"https://ats.rippling.com/{slug}/jobs/{uuid}" if uuid else None
        )
        loc = job.get("workLocation") or {}
        if _skip_if_known(job_url):
            continue
        description = ""
        company_name = slug
        date_posted = None
        if uuid:
            try:
                detail = fetch_json(
                    f"https://ats.rippling.com/api/v1/board/{slug}/jobs/{uuid}",
                    enable_404_circuit=True,
                )
            except TransientFetchError:
                detail = None
            if isinstance(detail, dict):
                description = rippling_description_from_detail(detail)
                company_name = detail.get("companyName") or company_name
                job_url = detail.get("url") or job_url
                created = detail.get("createdOn") or ""
                if isinstance(created, str) and created:
                    date_posted = created[:10]
                elif isinstance(created, (int, float)) and created:
                    # ms epoch in some payloads
                    try:
                        date_posted = datetime.utcfromtimestamp(created / 1000).strftime("%Y-%m-%d")
                    except (OverflowError, OSError, ValueError):
                        date_posted = None
        out.append(_with_posting_key({
            "title": title,
            "company": company_name,
            "site": "rippling",
            "job_url": job_url,
            "job_url_direct": job_url,
            "description": description,
            "date_posted": date_posted,
            "job_type": "fulltime",
            "location": loc.get("label") if isinstance(loc, dict) else None,
            "search_term": "ats:rippling",
        }))
    return out


def scrape_breezy(slug: str) -> list[dict]:
    """{slug}.breezy.hr/json public feed - no auth.

    List JSON has no JD; the public posting page embeds schema.org
    JobPosting ld+json with the full description (verified live).
    """
    list_url = f"https://{slug}.breezy.hr/json"
    data = _listing_fetch_json(
        list_url, platform="breezy", unit_id=slug,
        not_found_codes=(404, 403),
    )
    if isinstance(data, dict) and data.get("__not_modified__"):
        raise ListingNotModified()
    if not isinstance(data, list):
        return []
    ids = [j.get("id") for j in data if isinstance(j, dict)]
    _fp, fp_unchanged = _record_board_listing_fingerprint(
        "breezy", slug, list_url, ids,
    )
    if fp_unchanged and fingerprint_gate_enabled():
        return []
    out = []
    for job in data:
        title = job.get("name") or ""
        if not is_relevant(title):
            continue
        company = job.get("company") or {}
        company_name = (
            company.get("name") if isinstance(company, dict) else None
        ) or slug
        loc = job.get("location") or {}
        location = loc.get("name") if isinstance(loc, dict) else None
        job_url = job.get("url") or (
            f"https://{slug}.breezy.hr/p/{job.get('friendly_id') or job.get('id', '')}"
        )
        if _skip_if_known(job_url):
            continue
        description = ""
        if job_url:
            html_text = fetch_html(job_url)
            if html_text:
                description = description_from_jobposting_ldjson(html_text)
        out.append({
            "title": title,
            "company": company_name,
            "site": "breezy",
            "job_url": job_url,
            "job_url_direct": job_url,
            "description": description,
            "date_posted": (job.get("published_date") or "")[:10] or None,
            "job_type": "fulltime",
            "location": location,
            "search_term": "ats:breezy",
        })
    return out


def scrape_bamboohr(slug: str) -> list[dict]:
    """{slug}.bamboohr.com/careers/list (+ /detail for descriptions)."""
    data = fetch_json(
        f"https://{slug}.bamboohr.com/careers/list",
        require_json_content_type=True,
    )
    if not data or not isinstance(data, dict):
        return []
    out = []
    for job in data.get("result") or []:
        title = job.get("jobOpeningName") or ""
        if not is_relevant(title):
            continue
        jid = job.get("id")
        job_url = f"https://{slug}.bamboohr.com/careers/{jid}" if jid else None
        if _skip_if_known(job_url):
            continue
        loc = job.get("location") or {}
        location = None
        if isinstance(loc, dict):
            location = ", ".join(
                p for p in (loc.get("city"), loc.get("state")) if p
            ) or None
        description = ""
        date_posted = None
        if jid:
            detail = fetch_json(
                f"https://{slug}.bamboohr.com/careers/{jid}/detail",
                require_json_content_type=True,
                enable_404_circuit=True,
            )
            if isinstance(detail, dict):
                opening = (detail.get("result") or {}).get("jobOpening") or {}
                description = clean_html_content(opening.get("description") or "")
                date_posted = (opening.get("datePosted") or "")[:10] or None
                job_url = opening.get("jobOpeningShareUrl") or job_url
        out.append({
            "title": title,
            "company": slug,
            "site": "bamboohr",
            "job_url": job_url,
            "job_url_direct": job_url,
            "description": description,
            "date_posted": date_posted,
            "job_type": "fulltime",
            "location": location,
            "search_term": "ats:bamboohr",
        })
    return out


_JAZZHR_APPLY_RE = re.compile(r"/apply/([A-Za-z0-9]+)/([^/?#]+)")


def _jazzhr_company_name(html_text: str, slug: str) -> str:
    m = re.search(
        r'<meta property="og:description" content="Explore open job opportunities at ([^".]+)',
        html_text or "",
    )
    if m:
        return m.group(1).strip()
    m = re.search(r"<title>([^<]+) - Career Page</title>", html_text or "", re.I)
    if m:
        return m.group(1).strip()
    return slug


def scrape_jazzhr(slug: str) -> list[dict]:
    """JazzHR / applytojob.com SSR board at {slug}.applytojob.com/apply."""
    board_url = f"https://{slug}.applytojob.com/apply"
    html_text = fetch_html(board_url)
    if not html_text:
        return []
    company = _jazzhr_company_name(html_text, slug)
    soup = BeautifulSoup(html_text, "html.parser")
    seen_ids: set[str] = set()
    stubs: list[tuple[str, str, str]] = []
    for anchor in soup.find_all("a", href=True):
        href = anchor["href"]
        m = _JAZZHR_APPLY_RE.search(href)
        if not m:
            continue
        job_id, title_slug = m.group(1), m.group(2)
        if job_id in seen_ids:
            continue
        title = anchor.get_text(" ", strip=True)
        if not title:
            title = title_slug.replace("-", " ")
        seen_ids.add(job_id)
        if href.startswith("http"):
            job_url = href.split("?")[0]
        else:
            job_url = f"https://{slug}.applytojob.com/apply/{job_id}/{title_slug}"
        stubs.append((title, job_url, job_id))

    out: list[dict] = []
    for title, job_url, _job_id in stubs:
        if not is_relevant(title):
            continue
        if _skip_if_known(job_url):
            continue
        description = ""
        date_posted = None
        location = None
        page = fetch_html(job_url)
        if page:
            description = description_from_job_html(page)
            meta = jobposting_fields_from_html(page)
            date_posted = meta.get("date_posted")
            location = meta.get("location")
        out.append({
            "title": title,
            "company": company,
            "site": "jazzhr",
            "job_url": job_url,
            "job_url_direct": job_url,
            "description": description,
            "date_posted": date_posted,
            "job_type": "fulltime",
            "location": location,
            "search_term": "ats:jazzhr",
        })
    return out


def scrape_pinpoint(slug: str) -> list[dict]:
    list_url = f"https://{slug}.pinpointhq.com/postings.json"
    data = _listing_fetch_json(
        list_url,
        platform="pinpoint",
        unit_id=slug,
        headers={
            "Accept": "application/json, text/javascript, */*; q=0.01",
            "X-Requested-With": "XMLHttpRequest",
        },
    )
    if isinstance(data, dict) and data.get("__not_modified__"):
        raise ListingNotModified()
    if not isinstance(data, dict):
        return []
    items = data.get("data") or []
    ids = [i.get("id") for i in items if isinstance(i, dict)]
    _fp, fp_unchanged = _record_board_listing_fingerprint(
        "pinpoint", slug, list_url, ids,
    )
    if fp_unchanged and fingerprint_gate_enabled():
        return []
    company = slug
    out: list[dict] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        title = item.get("title") or ""
        if not is_relevant(title):
            continue
        job_url = item.get("url")
        if not job_url:
            continue
        if _skip_if_known(job_url):
            continue
        location = None
        loc = item.get("location")
        if isinstance(loc, dict):
            location = loc.get("name") or None
        description = pinpoint_compose_description(item)
        # Prefer created/published — deadline_at is application close, not post date.
        # postings.json often omits created_at (verified thoughtlogic 2026-08);
        # fall back to JobPosting datePosted on the hosted HTML page.
        created = (
            item.get("created_at")
            or item.get("published_at")
            or item.get("updated_at")
            or ""
        )
        date_posted = created[:10] if isinstance(created, str) and created else None
        if not date_posted and job_url:
            page = fetch_html(job_url)
            if page:
                meta = jobposting_fields_from_html(page)
                date_posted = meta.get("date_posted")
                if not location and meta.get("location"):
                    location = meta["location"]
        out.append({
            "title": title,
            "company": company,
            "site": "pinpoint",
            "job_url": job_url,
            "job_url_direct": job_url,
            "description": description,
            "date_posted": date_posted,
            "job_type": (item.get("employment_type") or "fulltime").replace("_", ""),
            "location": location,
            "search_term": "ats:pinpoint",
        })
    return out


def scrape_teamtailor(slug: str) -> list[dict]:
    """slug is a subdomain or full host, e.g. grouponede / spokeo.na.teamtailor.com."""
    list_url = f"https://{teamtailor_board_host(slug)}/jobs.json"
    data = _listing_fetch_json(list_url, platform="teamtailor", unit_id=slug)
    if isinstance(data, dict) and data.get("__not_modified__"):
        raise ListingNotModified()
    if not isinstance(data, dict):
        log(f"  teamtailor/{slug}: jobs.json was not a job feed")
        return []
    items = data.get("items") or []
    ids = [i.get("id") for i in items if isinstance(i, dict)]
    _fp, fp_unchanged = _record_board_listing_fingerprint(
        "teamtailor", slug, list_url, ids,
    )
    if fp_unchanged and fingerprint_gate_enabled():
        return []
    company = data.get("title") or slug.split(".")[0]
    out = []
    for item in items:
        if not isinstance(item, dict):
            continue
        title = item.get("title") or ""
        if not is_relevant(title):
            continue
        job_url = item.get("url")
        if not job_url:
            continue
        if _skip_if_known(job_url):
            continue
        published = item.get("date_published") or ""
        out.append({
            "title": title,
            "company": company,
            "site": "teamtailor",
            "job_url": job_url,
            "job_url_direct": job_url,
            "description": clean_html_content(item.get("content_html") or ""),
            "date_posted": published[:10] if isinstance(published, str) and published else None,
            "job_type": "fulltime",
            "location": None,
            "search_term": "ats:teamtailor",
        })
    return out


# Fetch known boards first; speculative slug probes run afterward with a
# time cap so --max-guesses cannot starve Greenhouse/Ashby fetches.
SCRAPE_PHASE_ORDER = ("extract", "fetch_known", "guess", "fetch_guessed")
DEFAULT_MAX_GUESSES = 80
DEFAULT_GUESS_BUDGET_S = 180


def _seed_seen_from_out(out_path: Path) -> dict[str, dict]:
    seen: dict[str, dict] = {}
    if not (out_path.exists() and out_path.stat().st_size > 0):
        return seen
    try:
        prior = json.loads(out_path.read_text())
    except (json.JSONDecodeError, OSError):
        return seen
    if not isinstance(prior, list):
        return seen
    for j in prior:
        if not isinstance(j, dict):
            continue
        url = j.get("job_url")
        key = f"{url}|{j.get('title')}"
        if url and key not in seen:
            seen[key] = j
    if seen:
        log(f"seeded {len(seen)} listing(s) from existing {out_path.name}")
    return seen


def fetch_board_listings(
    tasks: list[tuple[str, str]],
    seen: dict[str, dict],
    out_path: Path,
) -> dict[str, str]:
    """Fetch known (ats, slug) boards into ``seen``.

    Returns per-board outcomes ``{platform:slug: changed|unchanged|failed}``
    and writes the same map to ``board_outcomes_path(out_path)`` so continuous
    poll can back off quiet boards independently of batch listing emptiness.
    """
    outcomes: dict[str, str] = {}
    if not tasks:
        return outcomes
    completed = 0
    rate_limited_boards = 0
    seen_lock = threading.Lock()
    total_n = len(tasks)
    base_workers = fetch_workers_from_env()
    groups = _group_fetch_tasks(tasks)

    def write_partial() -> None:
        with seen_lock:
            snapshot = list(seen.values())
        write_listing_text(out_path, json.dumps(snapshot, indent=2, default=str))

    def drain_pool(
        pool: ThreadPoolExecutor,
        future_to_task: dict,
    ) -> None:
        nonlocal completed, rate_limited_boards
        for future in as_completed(future_to_task):
            ats, slug = future_to_task[future]
            board_key = f"{ats}:{slug}"
            try:
                jobs = future.result()
            except ListingNotModified:
                with seen_lock:
                    outcomes[board_key] = "skipped_304"
                log(f"  skipped_304 {ats}/{slug}")
                completed += 1
                continue
            except SlugNotFound:
                with seen_lock:
                    outcomes[board_key] = "http_404"
                log(f"warn: board gone (404/410) for {ats}/{slug}", err=True)
                continue
            except Exception as exc:
                log(f"warn: fetch failed for {ats}/{slug}: {exc}", err=True)
                err_l = str(exc).lower()
                if "429" in str(exc) or "Too Many Requests" in str(exc):
                    rate_limited_boards += 1
                with seen_lock:
                    # Ashby-only: rate/challenge markers → challenge (long circuit).
                    if ats == "ashby" and (
                        "429" in err_l
                        or "too many requests" in err_l
                        or "captcha" in err_l
                        or "challenge" in err_l
                    ):
                        outcomes[board_key] = "challenge"
                    elif ats == "lever" and (
                        "429" in err_l
                        or "too many requests" in err_l
                        or "host pause" in err_l
                    ):
                        # Lever unit circuit + host pause — never family-wide.
                        trip_lever_host_pause()
                        outcomes[board_key] = "http_429"
                    elif "429" in err_l or "too many requests" in err_l:
                        # Per-board 429 for GH + coverage ATS (personio/workable/…).
                        # Never family-wide — poll_units opens a unit circuit.
                        outcomes[board_key] = "http_429"
                    else:
                        outcomes[board_key] = "failed"
                continue

            with seen_lock:
                added_n = 0
                for j in jobs:
                    # Keyed by url+title, not url alone - Personio has no
                    # per-job URL, so every job at one company shares the same
                    # careers-page link, and url-only dedup would collapse
                    # them into a single entry.
                    url = j.get("job_url")
                    # Scrapers already skip known URLs before detail fetches;
                    # keep a safety net here without re-counting.
                    if _is_known_job_url(url):
                        continue
                    key = f"{url}|{j.get('title')}"
                    if url and key not in seen:
                        seen[key] = j
                        added_n += 1
                completed += 1
                done_n = completed
                got_n = len(jobs)
                outcomes[board_key] = listing_board_outcome(
                    got_n=got_n, added_ids=added_n, not_modified=False,
                )
            log(f"  got {got_n} relevant results from {ats}/{slug} ({done_n}/{total_n} done)")
            try:
                from ats_board_activity import record_fetch

                record_fetch(ats, slug, got_n)
            except Exception:
                pass
            if got_n > 0:
                try:
                    from ats_hot_allowlist_promote import promote_slug, promote_on_hit_enabled, log_promotions

                    if promote_on_hit_enabled():
                        if promote_slug(ats, slug):
                            log_promotions([(ats, slug)])
                except Exception:
                    pass
            if done_n % INCREMENTAL_SAVE_EVERY == 0:
                write_partial()

    try:
        from ats_board_activity import batch_activity
    except Exception:
        batch_activity = None

    from contextlib import nullcontext
    batch_ctx = batch_activity() if batch_activity is not None else nullcontext()

    with batch_ctx:
        for worker_class in ("json", "lever", "workable", "html", "personio"):
            group = groups[worker_class]
            if not group:
                continue
            effective = effective_fetch_workers(worker_class, base_workers)
            log(
                f"fetch pool {worker_class}: {len(group)} board(s), "
                f"workers={effective} (base={base_workers})"
            )
            with ThreadPoolExecutor(max_workers=effective) as pool:
                future_to_task = {
                    pool.submit(SCRAPERS[ats], slug): (ats, slug) for ats, slug in group
                }
                drain_pool(pool, future_to_task)

    with seen_lock:
        final = list(seen.values())
        outcomes_snap = dict(outcomes)
    write_listing_text(out_path, json.dumps(final, indent=2, default=str))
    try:
        write_listing_text(board_outcomes_path(out_path),
            json.dumps(outcomes_snap, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
    except (OSError, TypeError) as exc:
        log(f"warn: could not write board outcomes sidecar: {exc}", err=True)
    if rate_limited_boards:
        # Soft-fail signal for discovery finalize/resume — do not treat a
        # partial Workable run as fully done when boards were rate-limited.
        log(
            f"soft-fail: {rate_limited_boards} board fetch(es) rate-limited/transient",
            err=True,
        )
    return outcomes_snap


SCRAPERS = {
    "greenhouse": scrape_greenhouse,
    "lever": scrape_lever,
    "ashby": scrape_ashby,
    "recruitee": scrape_recruitee,
    "personio": scrape_personio,
    "smartrecruiters": scrape_smartrecruiters,
    "workable": scrape_workable,
    "rippling": scrape_rippling,
    "breezy": scrape_breezy,
    "bamboohr": scrape_bamboohr,
    "teamtailor": scrape_teamtailor,
    "jazzhr": scrape_jazzhr,
    "pinpoint": scrape_pinpoint,
}


def main() -> None:
    global _SKIP_URL_KEYS, _SKIPPED_KNOWN
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default=None)
    parser.add_argument("--seed-from", nargs="*", default=None,
                         help="Listings files to scan for new company slugs (default: all listings/*.json)")
    parser.add_argument("--max-guesses", type=int, default=DEFAULT_MAX_GUESSES,
                         help="Cap on speculative slug probes after known boards are fetched "
                              f"(default {DEFAULT_MAX_GUESSES}; 0 is the same as --no-guess).")
    parser.add_argument("--guess-budget-s", type=int, default=DEFAULT_GUESS_BUDGET_S,
                         help="Seconds allowed for speculative probes AFTER known-slug fetch "
                              f"(default {DEFAULT_GUESS_BUDGET_S}).")
    parser.add_argument("--no-guess", action="store_true",
                         help="Skip proactive slug-guessing, only use slugs found in listing URLs")
    parser.add_argument(
        "--platforms", nargs="+", choices=sorted(SLUG_PATTERNS), default=None,
        help="Subset of ATS platforms to scrape (default: all).",
    )
    parser.add_argument(
        "--skip-urls", default=None,
        help="JSON array of URL keys to skip (jobs.json / blocked / prior listing)",
    )
    parser.add_argument(
        "--slug-file", default=None,
        help="JSON list of platform:slug pairs — exact poll fetch; skips extract/guess/cold",
    )
    args = parser.parse_args()

    if args.slug_file:
        for env_name in ("JOBHUNTER_ATS_COLD_SHARD", "JOBHUNTER_ATS_COLD_TIER1_ONLY"):
            if (os.environ.get(env_name) or "").strip():
                raise SystemExit(
                    f"--slug-file incompatible with {env_name} "
                    "(poll must fetch exact slug list)"
                )
        slug_path = Path(args.slug_file)
        try:
            raw = json.loads(slug_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise SystemExit(f"invalid --slug-file: {exc}") from exc
        tasks: list[tuple[str, str]] = []
        if isinstance(raw, list):
            for row in raw:
                if isinstance(row, str) and ":" in row:
                    ats, slug = row.split(":", 1)
                    tasks.append((ats.strip(), slug.strip()))
                elif isinstance(row, dict) and row.get("platform") and row.get("slug"):
                    tasks.append((str(row["platform"]).strip(), str(row["slug"]).strip()))
        if not tasks:
            raise SystemExit("--slug-file empty or unparseable")
        platforms = sorted({t[0] for t in tasks})
        out_path = Path(args.out) if args.out else Path(__file__).parent.parent / "listings" / "poll" / f"{date.today().isoformat()}-ats-slugfile.json"
        out_path.parent.mkdir(parents=True, exist_ok=True)
        _SKIP_URL_KEYS = load_skip_urls_file(Path(args.skip_urls) if args.skip_urls else None)
        _SKIPPED_KNOWN = 0
        if _SKIP_URL_KEYS:
            log(f"skip-urls: {len(_SKIP_URL_KEYS)} known key(s)")
        seen = _seed_seen_from_out(out_path)
        log(f"--slug-file: fetching {len(tasks)} exact board(s) (no extract_slugs)")
        fetch_board_listings(tasks, seen, out_path)
        if _SKIPPED_KNOWN:
            log(f"skipped {_SKIPPED_KNOWN} already-known URL(s)")
        write_listing_text(out_path, json.dumps(list(seen.values()), indent=2, default=str))
        log(f"wrote {len(seen)} listings -> {out_path}")
        return

    platforms = list(args.platforms) if args.platforms else list(SLUG_PATTERNS)
    if not platforms:
        raise SystemExit("no --platforms selected")

    run_start = time.monotonic()
    out_path = Path(args.out) if args.out else Path(__file__).parent.parent / "listings" / f"{date.today().isoformat()}-ats.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)

    registry = load_registry()
    seed_paths = discover_listing_seed_paths(
        [Path(p) for p in args.seed_from] if args.seed_from else None,
    )
    # Snapshot before URL extract so HOT mode can include only new seeds.
    pre_extract = {ats: set(registry.get(ats) or []) for ats in platforms}
    # Phase: extract — listing URLs only; never Workday.
    added = extract_slugs(seed_paths, registry)
    if added:
        log(f"discovered {added} new company slug(s) from listing URLs in {len(seed_paths)} file(s)")
        save_registry(registry)

    _SKIP_URL_KEYS = load_skip_urls_file(Path(args.skip_urls) if args.skip_urls else None)
    _SKIPPED_KNOWN = 0
    if _SKIP_URL_KEYS:
        log(f"skip-urls: {len(_SKIP_URL_KEYS)} known key(s)")

    seen = _seed_seen_from_out(out_path)
    known_before = {ats: set(registry.get(ats) or []) for ats in platforms}
    mode = ats_fetch_mode()
    allow = load_hot_allowlist() if mode == "hot" else {}
    if mode == "hot":
        tasks = select_hot_tasks(platforms, registry, allow, pre_extract)
    else:
        tasks = [
            (ats, slug)
            for ats in platforms
            for slug in registry.get(ats, [])
        ]
    if mode == "hot":
        full_n = sum(len(registry.get(ats) or []) for ats in platforms)
        log(
            f"HOT fetch mode: {len(tasks)}/{full_n} board(s) "
            f"(allowlist ∪ URL seeds; set JOBHUNTER_ATS_FETCH_MODE=full for COLD)"
        )
        if not any(allow.values()) and full_n >= 100:
            log(
                f"warn: ats_hot_allowlist.json empty/missing — HOT only fetches "
                f"URL-extracted seeds ({len(tasks)}/{full_n} boards this run); "
                "run import_public_ats_slugs once to snapshot the baseline allowlist",
                err=True,
            )
    if mode == "hot":
        shard = cold_shard_from_env()
        if shard is not None:
            log(
                f"warn: HOT mode ignores JOBHUNTER_ATS_COLD_SHARD "
                f"({shard[0]}/{shard[1]}); unset for COLD nightly runs",
                err=True,
            )
    if mode != "hot":
        total = len(tasks)
        tier1 = load_cold_tier1()
        tasks = filter_cold_tasks(tasks)
        tier1_n = sum(
            1 for ats, slug in tasks if slug.strip().lower() in tier1.get(ats, set())
        )
        shard = cold_shard_from_env()
        if shard is not None:
            i, n = shard
            log(f"COLD shard {i}/{n}: kept {len(tasks)}/{total}")
        if tier1_n:
            log(f"tier1 preferred: {tier1_n} boards")
    # Phase: fetch_known — spend the timeout on boards we already have.
    fetch_board_listings(tasks, seen, out_path)

    do_guess = (
        mode != "hot"
        and (not args.no_guess)
        and args.max_guesses > 0
        and args.guess_budget_s > 0
    )
    if mode == "hot" and (not args.no_guess) and args.max_guesses > 0 and args.guess_budget_s > 0:
        log("HOT fetch mode: skipping speculative slug-guess phase")
    guessed = probed = 0
    if do_guess:
        # Phase: guess — leftover time only; does not run before fetch.
        deadline = time.monotonic() + max(1, int(args.guess_budget_s))
        guessed, probed = guess_new_slugs(
            seed_paths, registry, args.max_guesses, deadline_monotonic=deadline,
        )
        if probed:
            log(f"probed {probed} speculative slug(s), {guessed} were real company boards")
        if guessed:
            save_registry(registry)
            extra = [
                (ats, slug)
                for ats in platforms
                for slug in registry.get(ats, [])
                if slug not in known_before.get(ats, set())
            ]
            if extra:
                log(f"fetching {len(extra)} newly guessed board(s)")
                fetch_board_listings(extra, seen, out_path)

    if _SKIPPED_KNOWN:
        log(f"skipped {_SKIPPED_KNOWN} already-known URL(s)")
    write_listing_text(out_path, json.dumps(list(seen.values()), indent=2, default=str))
    log(f"wrote {len(seen)} listings -> {out_path} (total {time.monotonic() - run_start:.1f}s)")


if __name__ == "__main__":
    main()
