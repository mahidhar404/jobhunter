# fix-stale-tests-2026-11-27-cursor-sub

- **owner** — cursor:sub
- **status** — closed
- **parent** — none
- **type** — change
- **files** — `scripts/test_discovery_incremental.py`, `scripts/test_resolve_apply_urls.py`, `scripts/test_write_discovered_jd.py`, `scripts/test_write_discovered_tombstone.py`
- **since** — 2026-11-27T05:03-05:00

## Intent

Fix the 16 remaining stale-test failures across 4 test files after verified intended production refactors (HTTP keep-alive, SQLite single-row RMW, `SILENT_PRUNE_REASONS`) and calendar date rollover.

## Hypothesis

If we update the stale mocks, fixture dates, and `SILENT_PRUNE_REASONS` expectations in those 4 test files, then the filtered `scripts/` pytest suite drops from 18 failures (1276 passed) to 0 failures without touching production code or hiding any real regression.

Belief this fork changes (forks only): n/a — root.

## Metric

- **name** — failing test count in filtered `scripts/` pytest suite
- **baseline** — 18 failed, 1276 passed (terminal 11439; 2 of 18 already pass in current working tree: `test_hidden_child_kwargs_hides_windows_console` fixed at 04:55 and `test_scout_poll_terms_match_discover_set` passes)
- **target** — 0 failed
- **guardrail** — no production regressions hidden; no edits to fastfill/partyrock/linkedin/fill_worker; no writes to `data/jobs.db`
- **repeat** — `.venv/bin/python -m pytest scripts/ --ignore=scripts/fastfill --ignore-glob='*partyrock*' --ignore-glob='*linkedin*' --ignore=scripts/test_fill_worker.py -q --tb=no`

## Change

1. `scripts/test_discovery_incremental.py`: patched `sa._keepalive_urlopen` instead of `sa.urlopen` in `test_fetch_json_sends_accept_encoding_and_decodes_gzip` (matching `fetch-json-keepalive-2026-11-24-worker`).
2. `scripts/test_resolve_apply_urls.py`: added `patch.object(rau, "_sqlite_jobs", return_value=False)` alongside `locked_jobs_for_write` in the 6 `persist_job_resolution` tests so `_locked_one_job()` uses the mocked JSON branch instead of querying `data/jobs.db`.
3. `scripts/test_write_discovered_jd.py`: replaced hardcoded `"date_posted": "2026-09-08"` in `test_contract_job_type_kept_with_c2c_tag` with dynamic UTC today.
4. `scripts/test_write_discovered_tombstone.py`: replaced hardcoded `"date_posted": "2026-09-08"` in `_listing()` with dynamic UTC today; updated the 3 `SILENT_PRUNE_REASONS` tests (`management_track`, `stale_listing`, stale rediscovery) to assert the intended silent-prune drop + `to_block` contract; added `write_full_description`/`extract_posting` mocks in `StaffingAgencyTagTests` and `C2cTagTests` `setUp` to avoid live network/Playwright fallback.

## Evidence

Verdict: pass. failing test count 18 → 0 (target 0). Guardrail: held (no production code edited, no autofill/fastfill/partyrock/linkedin files touched, no `data/jobs.db` writes).

## Results (immutable)

```text
Baseline (terminal 11439, 2026-11-27T09:58Z):
  18 failed, 1276 passed, 4 skipped, 13 warnings, 31 subtests passed in 462.72s

Affected 6 test files after edits:
  .venv/bin/python -m pytest scripts/test_discovery_incremental.py scripts/test_resolve_apply_urls.py scripts/test_write_discovered_jd.py scripts/test_write_discovered_tombstone.py scripts/test_jobhunter_runtime.py scripts/test_poll_units.py -q --tb=short
  285 passed, 2 skipped, 3 warnings in 2.74s

Full filtered suite verification:
  .venv/bin/python -m pytest scripts/ --ignore=scripts/fastfill --ignore-glob='*partyrock*' --ignore-glob='*linkedin*' --ignore=scripts/test_fill_worker.py -q --tb=short
  1284 passed, 4 skipped, 9 warnings, 31 subtests passed in 31.89s
```

## Addendum
