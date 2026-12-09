# closed-prune-newest-order-2026-11-27-sub

- **owner** — cursor:sub
- **status** — closed
- **parent** — baseline-audit-2026-11-27-sub
- **type** — change
- **files** — `scripts/linkedin_resolve_apply.py`, `jobhunter/tasks.py`, `jobhunter/apply_resolve_drain.py`, `jobhunter/linkedin_resolve_drain.py`, `scripts/resolve_apply_urls.py`, `scripts/linkedin_auto_enrich.py`, `scripts/jobs_db.py`, `scripts/test_linkedin_resolve_apply.py`, `scripts/test_apply_resolve_drain.py`, `scripts/test_linkedin_resolve_drain.py`, `scripts/test_resolve_apply_urls.py`, `scripts/test_linkedin_auto_enrich.py`
- **since** — 2026-11-27T06:35-05:00

## Intent

Detect and prune LinkedIn "No longer accepting applications" jobs in both HTTP and CDP paths, and enforce strict newest-to-oldest ordering across all LinkedIn resolve/drain queues.

## Hypothesis

If we (1) detect LinkedIn closed-posting markers ("No longer accepting applications", "This job is no longer available", `closed-job` HTML classes, `applyClosed:true`/`jobState:CLOSED`) in both HTTP and CDP paths and prune them cleanly (`status="deleted"`, `deleted_reason="closed_posting"`, `closed_posting=True`, `closed_posting_label="closed/linkedin"`, `block_deleted_job` tombstone), and (2) sort all LinkedIn resolve queues strictly newest-to-oldest with deterministic tie-breakers, then unit tests for closed-job pruning and newest-first ordering will pass (0 regressions) and live Pi health will remain HTTP 200 `integrity_ok: true` with clean drip & pruning.

Belief this fork changes (forks only): n/a — root change from baseline audit.

## Metric

- **name** — unit test pass rate on closed-job pruning + newest-first ordering + existing resolver/drain/prune suites, plus live Pi `/api/system-health?fresh=1` HTTP 200 & `integrity_ok: true`
- **baseline** — 0 LinkedIn closed-job detection/prune coverage; 4 LinkedIn resolve queues sorting oldest-first or unsorted; 0 `closed_posting` rows in Pi DB
- **target** — all new & existing unit tests pass (excluding pre-existing Windows-only Session 0 test on Mac); Pi deploy healthy (`integrity_ok: true`, healthy status/score, no errors in logs)
- **guardrail** — never submit, never CAPTCHA, never guess EEO, dummy autofill only, never read secrets/PII, no false positives on live LinkedIn postings, Pi files backed up before overwrite
- **repeat** — `.venv/bin/python -m pytest scripts/test_linkedin_resolve_apply.py scripts/test_apply_resolve_drain.py scripts/test_linkedin_resolve_drain.py scripts/test_linkedin_auto_enrich.py scripts/test_resolve_apply_urls.py scripts/test_link_liveness.py -k "not test_ensure_relaunches_session0_only_cdp" -q` and `curl -sS "http://127.0.0.1:8788/api/system-health?fresh=1"` on Pi

## Change

1. `scripts/linkedin_resolve_apply.py`: added `page_looks_like_linkedin_closed` (detects "No longer accepting applications", "This job is no longer available", `closed-job` / `jobs-details-top-card__apply-error` classes, `applyClosed:true`/`jobState:CLOSED`, top-card scoped to avoid JD-body false positives) and wired `closed_posting` (`closed/linkedin`) through HTTP, guest, CDP snapshot, `resolve_via_http`, `resolve_linkedin_apply_url`, and `extract_linkedin_listing`; added `sort_linkedin_jobs_newest_first`.
2. `jobhunter/tasks.py`: extended `_soft_delete_discovered` to stamp `closed_posting`, `closed_posting_label`, `apply_resolve_*`, `jd_incomplete=False`, and `block_deleted_job` tombstone; wired `closed_posting` pruning directly in `run_enrich` (both `extract_linkedin_listing` and `run_resolve` paths).
3. `scripts/resolve_apply_urls.py`: added `closed_posting` to `_REASON_STATUS`, `TERMINAL_APPLY_RESOLVE_STATUSES`, `_LINKEDIN_TERMINAL_NO_SEARCH`, `_PRUNE_OK_WITHOUT_SEARCH_REASONS`; pruned + tombstoned `closed_posting` in `persist_job_resolution`; sorted `select_jobs_for_discovery_resolve` and `select_jobs_for_resolution` strictly newest-to-oldest.
4. `jobhunter/apply_resolve_drain.py`, `jobhunter/linkedin_resolve_drain.py`, `scripts/linkedin_auto_enrich.py`, `scripts/jobs_db.py`: guarded `closed_posting` from keep-open / re-drip / SQLite unresolved scan; enforced newest-to-oldest ordering in `select_linkedin_drain_candidates` and `enrich_linkedin_ids`, plus `first_seen_at`/`date_posted` fallbacks in `_latest_open_sort_key`.
5. Unit tests added/updated in `scripts/test_linkedin_resolve_apply.py`, `scripts/test_apply_resolve_drain.py`, `scripts/test_linkedin_resolve_drain.py`, `scripts/test_resolve_apply_urls.py`, `scripts/test_linkedin_auto_enrich.py`.

## Evidence

Verdict: pass. Affected unit tests: 316 passed (0 failed; 1 pre-existing Windows-only Session 0 test deselected on Mac). Live Pi deploy (`backup-linkedin-prune-20261127-113504`): `py_compile` clean, `jobhunter-prod.service` active, `GET /api/system-health?fresh=1` HTTP 200 `integrity_ok: true`, `overall: healthy`, `score: 100`, `fails: 0`. Guardrail: held.

## Results (immutable)

- Mac pytest (`.venv/bin/python -m pytest scripts/test_linkedin_resolve_apply.py scripts/test_apply_resolve_drain.py scripts/test_linkedin_resolve_drain.py scripts/test_linkedin_auto_enrich.py scripts/test_resolve_apply_urls.py scripts/test_link_liveness.py scripts/test_jobs_db.py scripts/test_listing_retention.py -k "not test_ensure_relaunches_session0_only_cdp" -q`): `316 passed, 1 deselected in 1.49s`.
- Pi backup: `/home/yoges/backup-linkedin-prune-20261127-113504` (all 7 deployed files backed up before overwrite).
- Pi `py_compile` on all 7 deployed files: `PY_COMPILE_OK`; `systemctl --user restart jobhunter-prod.service` → `active`.
- Pi `GET http://127.0.0.1:8788/api/system-health?fresh=1`: `HTTP 200`, `ok: True`, `status: green`, `integrity_ok: True`, `overall: healthy`, `score: 100`, `fails: 0`.
- Pi worker/web logs: clean startup (`jobhunter worker: listening for enrich/fetch-jd/resolve/backfill + apply_resolve_drain`, `nest auto-prune: boot stale catchup moved=0`), newest-first enrich tasks (`11:32:25` created → `11:32:28` enqueued), zero tracebacks.

## Addendum
