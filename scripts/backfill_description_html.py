#!/usr/bin/env python3
"""Backfill sanitized JD HTML for open Greenhouse, Lever, and Ashby jobs.

Reads ``data/jobs.db`` read-only. Writes ``resumes/<id>/jd_html.txt`` through
``write_description_html`` (the pilot sanitizer). When ``jd_full.txt`` is
missing, also writes plain text from that fragment. Does not update other
job fields or ``jobs.db``.

Existing sidecars are skipped, so re-running continues. Postings that return
no structural HTML are listed in ``logs/description_html_backfill_miss.txt``
and skipped on the next run (``--retry-misses`` clears that).

Public board JSON only. Never submits, never solves a CAPTCHA, never reads
profile or credentials.

  .venv/bin/python3 scripts/backfill_description_html.py --limit 50 --delay 0.7
"""
from __future__ import annotations

import argparse
import sqlite3
import sys
import time
from pathlib import Path
from urllib.parse import quote, unquote

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

from posting_identity import posting_identity_for_url  # noqa: E402
from write_discovered_jobs import (  # noqa: E402
    RESUMES_DIR,
    write_description_html,
    write_full_description,
)

# Match scripts/jobs_db.py queue "open" (status not in this set).
_NON_OPEN = (
    "applied",
    "blocked_captcha",
    "deleted",
    "filling",
    "navigating",
    "ready_for_review",
    "resume_ready",
    "resuming",
    "skipped_contract",
    "skipped_duplicate",
    "skipped_easy_apply",
    "skipped_manual",
    "stuck",
    "tailoring",
)
_ATS_PREFIX = {
    "greenhouse": "greenhouse",
    "lever": "lever",
    "ashby": "ashby",
}
MISS_PATH = ROOT / "logs" / "description_html_backfill_miss.txt"
JOBS_DB = ROOT / "data" / "jobs.db"
_MIN_DELAY_S = 0.4


def connect_ro(path: Path) -> sqlite3.Connection:
    """Open SQLite read-only so this backfill cannot write jobs.db."""
    uri = path.resolve().as_uri() + "?mode=ro"
    conn = sqlite3.connect(uri, uri=True)
    conn.row_factory = sqlite3.Row
    return conn


def ats_target(*urls: str) -> tuple[str, str, str] | None:
    """Return ``(ats, slug, posting_id)`` for a supported public board URL."""
    for url in urls:
        if not url or not isinstance(url, str):
            continue
        key, org = posting_identity_for_url(url.strip())
        if not key or not org or ":" not in key or ":" not in org:
            continue
        ats, slug = org.split(":", 1)
        posting_id = key.split(":", 1)[1]
        if ats not in _ATS_PREFIX or not slug or not posting_id:
            continue
        if slug in ("jobs", "embed"):
            continue
        return ats, slug, posting_id
    return None


def _safe_job_id(job_id: str) -> bool:
    if not job_id or "/" in job_id or "\\" in job_id or ".." in job_id:
        return False
    return len(job_id) <= 180


def sidecar_path(job_id: str) -> Path:
    return RESUMES_DIR / job_id / "jd_html.txt"


def has_sidecar(job_id: str) -> bool:
    path = sidecar_path(job_id)
    try:
        return path.is_file() and path.stat().st_size > 0
    except OSError:
        return False


def load_misses(path: Path) -> set[str]:
    if not path.is_file():
        return set()
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return set()
    return {line.strip() for line in text.splitlines() if line.strip()}


def remember_miss(path: Path, job_id: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(job_id + "\n")


def load_candidates(conn: sqlite3.Connection, *, prefer: str) -> list[dict]:
    """Open jobs whose job or apply URL is Greenhouse, Lever, or Ashby."""
    placeholders = ",".join("?" * len(_NON_OPEN))
    sql = f"""
        SELECT id, company, title, status, updated_at, job_url, apply_url
        FROM jobs
        WHERE (status IS NULL OR status NOT IN ({placeholders}))
          AND (
            instr(lower(COALESCE(job_url, '') || ' ' || COALESCE(apply_url, '')), 'greenhouse.io') > 0
            OR instr(lower(COALESCE(job_url, '') || ' ' || COALESCE(apply_url, '')), 'lever.co') > 0
            OR instr(lower(COALESCE(job_url, '') || ' ' || COALESCE(apply_url, '')), 'ashbyhq.com') > 0
          )
    """
    rows: list[dict] = []
    for row in conn.execute(sql, _NON_OPEN):
        job_id = str(row["id"] or "")
        if not _safe_job_id(job_id):
            continue
        target = ats_target(row["job_url"], row["apply_url"])
        if target is None:
            continue
        ats, slug, posting_id = target
        rows.append({
            "id": job_id,
            "company": str(row["company"] or ""),
            "title": str(row["title"] or ""),
            "updated_at": str(row["updated_at"] or ""),
            "ats": ats,
            "slug": slug,
            "posting_id": posting_id,
        })
    prefer_l = (prefer or "").strip().lower()
    rows.sort(key=lambda r: r["updated_at"], reverse=True)
    rows.sort(key=lambda r: 0 if r["ats"] == "greenhouse" else 1)
    if prefer_l:
        rows.sort(
            key=lambda r: 0 if prefer_l in r["company"].lower() else 1,
        )
    return rows


class Pace:
    """Sleep so successive public ATS calls stay at least ``delay`` apart."""

    def __init__(self, delay_s: float, sleep=time.sleep) -> None:
        self.delay_s = max(_MIN_DELAY_S, float(delay_s))
        self._sleep = sleep
        self._last = 0.0

    def wait(self) -> None:
        now = time.monotonic()
        gap = self.delay_s - (now - self._last) if self._last else 0.0
        if gap > 0:
            self._sleep(gap)
        self._last = time.monotonic()


def _ats_module():
    import scrape_ats as sa
    return sa


def _find_job(items, posting_id: str) -> dict | None:
    want = posting_id.lower()
    for job in items or []:
        if isinstance(job, dict) and str(job.get("id") or "").lower() == want:
            return job
    return None


def fetch_fragment(
    row: dict,
    *,
    pace: Pace,
    cache: dict,
) -> tuple[str, str]:
    """Return ``(sanitized_fragment, plain)`` using scrape_ats helpers.

    ``plain`` is text from the fragment. Callers write it only when
    ``jd_full.txt`` is missing.
    """
    sa = _ats_module()
    from jd_html import plain_from_fragment

    ats = row["ats"]
    slug = row["slug"]
    posting_id = row["posting_id"]
    if ats == "greenhouse":
        pace.wait()
        url = (
            "https://boards-api.greenhouse.io/v1/boards/"
            f"{slug}/jobs/{posting_id}"
        )
        data = sa.fetch_json(
            url,
            url_class="detail",
            enable_404_circuit=True,
            max_retries=2,
        )
        if not isinstance(data, dict):
            return "", ""
        fragment, plain = sa._description_html_pair(data.get("content") or "")
        if fragment and not plain:
            plain = plain_from_fragment(fragment)
        return fragment, plain
    key = (ats, slug)
    cached = cache.get(key)
    if isinstance(cached, BaseException):
        raise cached
    if key not in cache:
        pace.wait()
        if ats == "lever":
            url = f"https://api.lever.co/v0/postings/{slug}?mode=json"
        else:
            url = ashby_board_url(slug)
        try:
            data = sa.fetch_json(url, max_retries=2, url_class="detail")
        except Exception as exc:
            if permanent_failure(exc):
                cache[key] = exc
            raise
        cache[key] = data
    data = cache[key]
    if ats == "lever":
        items = data if isinstance(data, list) else []
        job = _find_job(items, posting_id)
        if job is None:
            return "", ""
        fragment = sa._lever_description_html(job)
        plain = plain_from_fragment(fragment) if fragment else ""
        return fragment, plain
    jobs = data.get("jobs") if isinstance(data, dict) else []
    job = _find_job(jobs, posting_id)
    if job is None:
        return "", ""
    fragment, plain = sa._description_html_pair(job.get("descriptionHtml") or "")
    if fragment and not plain:
        plain = plain_from_fragment(fragment)
    return fragment, plain


def permanent_failure(exc: BaseException) -> bool:
    """True when retrying the same id cannot succeed.

    Rate limits and timeouts stay retryable. Invalid URLs and gone boards
    are recorded as misses so they leave the pending queue.
    """
    if isinstance(exc, ValueError):
        return True
    if type(exc).__name__ == "SlugNotFound":
        return True
    text = str(exc).lower()
    if "control character" in text or "invalid url" in text:
        return True
    if type(exc).__name__ != "TransientFetchError":
        return False
    if "429" in text or "too many" in text:
        return False
    return any(
        token in text
        for token in (
            "http error 400",
            "http error 401",
            "http error 403",
            "http error 404",
            "http error 410",
        )
    )


def ashby_board_url(slug: str) -> str:
    """Ashby job-board JSON URL. Spaces become ``%20``; encoded slugs stay single-encoded."""
    raw = unquote(str(slug or "").strip().strip("/"))
    segment = quote(raw, safe="-._~")
    return f"https://api.ashbyhq.com/posting-api/job-board/{segment}"


def _fragment_ok(fragment: str) -> bool:
    low = fragment.lower()
    if "<script" in low or "onerror" in low or "onclick" in low:
        return False
    return "<" in fragment


def apply_one(row: dict, *, pace: Pace, cache: dict, miss_path: Path) -> str:
    """Write one sidecar. Returns wrote, miss, or raises on rate-limit."""
    fragment, plain = fetch_fragment(row, pace=pace, cache=cache)
    if not _fragment_ok(fragment):
        remember_miss(miss_path, row["id"])
        return "miss"
    write_description_html(row["id"], fragment)
    if not has_sidecar(row["id"]):
        remember_miss(miss_path, row["id"])
        return "miss"
    text = sidecar_path(row["id"]).read_text(encoding="utf-8", errors="replace")
    if not _fragment_ok(text):
        try:
            sidecar_path(row["id"]).unlink()
        except OSError:
            pass
        remember_miss(miss_path, row["id"])
        return "miss"
    full = RESUMES_DIR / row["id"] / "jd_full.txt"
    if plain and not full.is_file():
        write_full_description(row["id"], plain)
    return "wrote"


def run(
    *,
    db_path: Path,
    limit: int,
    delay_s: float,
    prefer: str,
    dry_run: bool,
    retry_misses: bool,
    miss_path: Path = MISS_PATH,
) -> dict:
    if not db_path.is_file():
        raise SystemExit(f"jobs db missing: {db_path}")
    db_mtime = db_path.stat().st_mtime
    conn = connect_ro(db_path)
    try:
        ranked = load_candidates(conn, prefer=prefer)
    finally:
        conn.close()
    misses = set() if retry_misses else load_misses(miss_path)
    pending = [
        row for row in ranked
        if row["id"] not in misses and not has_sidecar(row["id"])
    ]
    batch = pending[: max(0, limit)]
    counts = {
        "open_ats": len(ranked),
        "pending": len(pending),
        "attempted": 0,
        "wrote": 0,
        "miss": 0,
        "error": 0,
        "stopped": "",
        "remaining": max(0, len(pending) - len(batch)),
        "db_mtime_same": True,
    }
    outcomes: dict[str, str] = {}
    if dry_run:
        for row in batch:
            outcomes[row["id"]] = "dry-run"
            print(
                f"dry-run {row['ats']} {row['company'][:40]} {row['id']} "
                f"{row['slug']}/{row['posting_id']}"
            )
        counts["twilio"] = _twilio_lines(ranked, outcomes)
        counts["db_mtime_same"] = db_path.stat().st_mtime == db_mtime
        return counts
    pace = Pace(delay_s)
    cache: dict = {}
    sa = _ats_module()
    for row in batch:
        counts["attempted"] += 1
        try:
            outcome = apply_one(row, pace=pace, cache=cache, miss_path=miss_path)
        except sa.TransientFetchError as exc:
            err = str(exc).lower()
            if "429" in err or "too many" in err:
                counts["error"] += 1
                outcomes[row["id"]] = "error"
                counts["stopped"] = "429"
                counts["remaining"] = len(pending) - counts["attempted"]
                break
            if permanent_failure(exc):
                remember_miss(miss_path, row["id"])
                counts["miss"] += 1
                outcomes[row["id"]] = "miss"
                print(f"miss {row['ats']} {row['company'][:40]} {row['id']}")
                continue
            counts["error"] += 1
            outcomes[row["id"]] = "error"
            continue
        except Exception as exc:  # noqa: BLE001 — one bad board must not kill the log
            if permanent_failure(exc):
                remember_miss(miss_path, row["id"])
                counts["miss"] += 1
                outcomes[row["id"]] = "miss"
                print(f"miss {row['ats']} {row['company'][:40]} {row['id']}")
                continue
            counts["error"] += 1
            outcomes[row["id"]] = f"error:{type(exc).__name__}"
            print(
                f"error {row['ats']} {row['slug']} {row['id']}: {type(exc).__name__}",
                file=sys.stderr,
            )
            continue
        outcomes[row["id"]] = outcome
        counts[outcome] = counts.get(outcome, 0) + 1
        print(f"{outcome} {row['ats']} {row['company'][:40]} {row['id']}")
    counts["twilio"] = _twilio_lines(ranked, outcomes)
    counts["db_mtime_same"] = db_path.stat().st_mtime == db_mtime
    return counts


def _twilio_lines(ranked: list[dict], outcomes: dict[str, str]) -> list[str]:
    lines = []
    for row in ranked:
        if "twilio" not in row["company"].lower() and row["slug"] != "twilio":
            continue
        if row["id"] in outcomes:
            state = outcomes[row["id"]]
        elif has_sidecar(row["id"]):
            state = "already"
        else:
            state = "queued"
        lines.append(f"{row['id']} {row['ats']} {state}")
    return lines


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int, default=50)
    parser.add_argument("--delay", type=float, default=0.7)
    parser.add_argument(
        "--prefer",
        default="twilio",
        help="company substring sorted to the front of the batch (default twilio)",
    )
    parser.add_argument("--db", type=Path, default=JOBS_DB)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--retry-misses", action="store_true")
    args = parser.parse_args(argv)
    if args.limit < 1 or args.limit > 100:
        parser.error("--limit must be from 1 to 100")
    counts = run(
        db_path=args.db,
        limit=args.limit,
        delay_s=args.delay,
        prefer=args.prefer,
        dry_run=args.dry_run,
        retry_misses=args.retry_misses,
    )
    print(
        "backfill "
        f"wrote={counts['wrote']} miss={counts['miss']} error={counts['error']} "
        f"attempted={counts['attempted']} pending={counts['pending']} "
        f"remaining={counts['remaining']} open_ats={counts['open_ats']} "
        f"db_mtime_same={int(bool(counts['db_mtime_same']))} "
        f"stopped={counts['stopped'] or '-'}"
    )
    twilio = counts.get("twilio") or []
    if twilio:
        print("twilio " + " | ".join(twilio))
    else:
        print("twilio none")
    if counts["remaining"] or counts["stopped"]:
        print(
            "continue: .venv/bin/python3 scripts/backfill_description_html.py "
            "--limit 50 --delay 0.7",
            file=sys.stderr,
        )
    if not counts["db_mtime_same"]:
        print(
            "note: jobs.db mtime changed; this process opened it mode=ro",
            file=sys.stderr,
        )
    return 0 if not counts["stopped"] else 3


if __name__ == "__main__":
    raise SystemExit(main())
