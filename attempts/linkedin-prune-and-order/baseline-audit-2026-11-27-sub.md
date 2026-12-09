# baseline-audit-2026-11-27-sub

- **owner** — cursor:sub
- **status** — closed
- **parent** — none
- **type** — measure
- **files** — none
- **since** — 2026-11-27T06:25-05:00

## Intent

Measure baseline behavior of LinkedIn closed-job pruning, newest-to-oldest resolve ordering, and Pi pruning health before editing code.

## Hypothesis

If we audit `linkedin_resolve_apply.py`, `apply_resolve_drain.py`, `linkedin_resolve_drain.py`, `resolve_apply_urls.py`, `tasks.py`, `linkedin_auto_enrich.py`, and live Pi `jobs.db`/logs (read-only), then we will identify the exact gaps preventing closed LinkedIn pruning, newest-first ordering, and full pruning health without breaking PLAYBOOK guardrails.

Belief this fork changes (forks only): n/a — root.

## Metric

- **name** — baseline defect count across (1) LinkedIn closed-job detection/pruning, (2) newest-to-oldest LinkedIn resolve ordering, (3) Pi overall pruning health
- **baseline** — this node is the baseline
- **target** — all three subsystems audited with exact code locations and live Pi DB counts
- **guardrail** — read-only audit; never submit, never CAPTCHA, never read secrets/PII, never touch autofill/fastfill/PartyRock
- **repeat** — inspect code + read-only SQLite query on Pi `data/jobs.db` + `GET /api/prune/settings` + `GET /api/system-health?fresh=1`

## Change

none

## Evidence

Verdict: pass. Baseline measured across all three subsystems: (1) LinkedIn closed-job detection/pruning completely absent (0 `closed_posting` rows in Pi `jobs.db`, 500 open LinkedIn rows stamped `no_external_apply`), (2) `apply_resolve_drain.py` is newest-first by `created_at`, but `linkedin_resolve_drain.py`, `resolve_apply_urls.py` (`select_jobs_for_discovery_resolve` & `select_jobs_for_resolution`), and `linkedin_auto_enrich.py` (`enrich_linkedin_ids`) sort oldest-first or unsorted, (3) Pi ingest prune, daily stale_listing prune, and listing file retention are running cleanly (last 24h: 965 `stale_listing`, 105 `repost`, 34 `clearance_or_intel`, 30 `excessive_yoe`, 29 `easy_apply`, 5 `not_relevant`, 5 `citizenship_or_greencard`), while `closed_posting` has 0 rows because soft Nest `interval_s=0` and LinkedIn closed-job detection does not exist. Guardrail: held.

## Results (immutable)

Live Pi (`yoges@100.126.51.72`, `jobhunter-prod.service` active on `:8788`, `JOBHUNTER_DESKTOP_CHROME=1`, `JOBHUNTER_LINKEDIN_KEEP_OPEN=1`, `JOBHUNTER_LINKEDIN_DRIP=1`):
- `GET /api/system-health?fresh=1`: HTTP 200, `status: "green"`, `integrity_ok: true`, `overall: {status: "healthy", score: 100, fail_count: 0, warn_count: 0}`.
- `data/jobs.db` status counts: `deleted=26459`, `discovered=12983`, `applied=57`, `active=1`.
- `data/jobs.db` deleted_reason totals: `stale_listing=25424`, `repost=501`, `excessive_yoe=197`, `easy_apply=170`, `clearance_or_intel=134`, `citizenship_or_greencard=22`, `not_relevant=11`, `closed_posting=0`.
- Last 24h deleted: `stale_listing=965`, `repost=105`, `clearance_or_intel=34`, `excessive_yoe=30`, `easy_apply=29`, `not_relevant=5`, `citizenship_or_greencard=5`.
- Open LinkedIn rows with `apply_url LIKE '%linkedin.com%'`: `1208` (oldest `2026-08-17`, newest `2026-11-27`); breakdown: `skipped/not_logged_in=552`, `no_external/no_external_apply=500`, `None/None=86`, `failed/low_confidence=35`, `ok/linkedin_apply_href=21`, `ok/board_unwrap=14`.
- Open jobs with `date_posted < 2026-10-28`: `0` (daily stale prune is working).
- `GET /api/prune/settings`: `{"interval_s": 0, "reasons": ["management_track", "not_relevant", "non_us_location", "clearance_or_intel", "excessive_yoe", "citizenship_or_greencard", "stale_listing", "closed_posting"]}`.
- `logs/jobhunter-web.log`: `nest auto-prune: boot stale catchup moved=0 by_reason={}`, `sleeping 3600s (soft_interval=off, next_midnight_et)`.
- `logs/jobhunter-poll.log`: `continuous_poll: pruned N listing files` running regularly.
- `logs/apply_resolve_drain.json`: `enabled: true, session_ready: true, linkedin_drip: true, pending_estimate: 1334, linkedin_waiting_session: 811, enqueued: 3`.

Code gaps found:
1. `scripts/linkedin_resolve_apply.py`: no detection for LinkedIn closed postings ("No longer accepting applications", "This job is no longer available", `closed-job` markers, `applyClosed:true`/`jobState:CLOSED`) in `decide_from_snapshot`, `decide_from_http_html`, `_http_fetch_linkedin_guest`, `resolve_via_http`, `resolve_linkedin_apply_url`, or `extract_linkedin_listing`.
2. `jobhunter/tasks.py` & `scripts/resolve_apply_urls.py`: `run_enrich` does not prune `closed_posting` returned by `extract_linkedin_listing` or `run_resolve`; `resolve_apply_urls.py` does not include `closed_posting` in `_REASON_STATUS`, `_LINKEDIN_TERMINAL_NO_SEARCH`, `_PRUNE_OK_WITHOUT_SEARCH_REASONS`, `TERMINAL_APPLY_RESOLVE_STATUSES`, or prune it in `persist_job_resolution`.
3. Ordering: `jobhunter/linkedin_resolve_drain.py` (`select_linkedin_drain_candidates`) sorts oldest-first only when `len(out) > limit`; `scripts/resolve_apply_urls.py` (`select_jobs_for_discovery_resolve`) sorts oldest-first only when `len(out) > limit`; `select_jobs_for_resolution` (`--all`) is unsorted; `scripts/linkedin_auto_enrich.py` (`enrich_linkedin_ids`) is unsorted; `jobhunter/apply_resolve_drain.py` `_latest_open_sort_key` is newest-first by `created_at`/`discovered_at`/`first_seen` (missing `first_seen_at`/`date_posted` fallbacks).

## Addendum
