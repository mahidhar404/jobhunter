# Test sweep notes — 2026-11-27 (cursor subagent)

Scope: `scripts/test_*.py` excluding dashboard, fastfill, partyrock, linkedin resolve, fill_worker.
Runner: `.venv/bin/python -m pytest scripts/ --ignore=scripts/fastfill --ignore-glob='*partyrock*' --ignore-glob='*linkedin*' --ignore=scripts/test_fill_worker.py`

## Fixed (jobhunter / tests owned here)

1. **`jobhunter/platform/spawn.py`** — `hidden_child_kwargs()` on POSIX Python no longer raises when `os.name` is `nt` but `subprocess.STARTUPINFO` is absent; use `getattr(subprocess, "STARTUPINFO", None)`.
2. **`scripts/test_jobhunter_runtime.py`** — `SpawnAdapterTests.test_hidden_child_kwargs_hides_windows_console` fakes `STARTUPINFO` on non-Windows interpreters.
3. **`scripts/conftest.py`** (new) — import `scout` during collection before Playwright lands in `sys.modules`, so `PollTermCoverageTests.test_scout_poll_terms_match_discover_set` does not hit `scout.py`’s browser gate.

## Post-fix sweep (after items 1–3)

```bash
.venv/bin/python -m pytest scripts/ \
  --ignore=scripts/fastfill \
  --ignore-glob='*partyrock*' \
  --ignore-glob='*linkedin*' \
  --ignore=scripts/test_fill_worker.py -q --tb=no
```

**1284 passed, 4 skipped** (1288 collected) ×3 consecutive runs. Earlier failures in this session were often **order-dependent** (playwright in `sys.modules` before `import scout`; write_discovered tests reaching live fetch after unrelated modules). Spot-checked previously red tests pass in isolation after fixes.

## Intermittent / scripts product (Grok — watch in CI)

If full-suite red returns without conftest:

### `scripts/test_discovery_incremental.py`

- `DiscoverSeedAndGzipTests.test_fetch_json_sends_accept_encoding_and_decodes_gzip` — patches `scrape_ats.urlopen` but `fetch_json()` uses `_keepalive_urlopen`; mock never runs → returns `None`.

### `scripts/test_poll_units.py`

- `ActiveSlugsWatermarkTests.test_watermark_incremental_matches_full_scan` — incremental slug scan omits `('greenhouse', 'acme')` vs full scan (fails in isolation on this Mac; not introduced by conftest).

### `scripts/test_resolve_apply_urls.py` (5 tests)

- `TestApplyResolvePersistence::*` — persistence leaves `unresolved_apply_url` / wrong `apply_resolve_status` for jobright hop, success path, chip-off case, tag-without-delete.
- `TestSearchBeforePrune::test_mock_company_careers_search_hit_prevents_prune` — prune not blocked when search hit exists.

Likely files: `resolve_apply_urls.py`, `apply_resolve_drain.py` (scripts), not `jobhunter/linkedin_resolve_*`.

### `scripts/test_write_discovered_jd.py`

- `PostedDateAndDescriptionHardeningTests.test_contract_job_type_kept_with_c2c_tag` — C2C contract listings not kept with `c2c` tag as expected.

### `scripts/test_write_discovered_tombstone.py` (9 tests)

All show `added=0 pruned=1` for listings that tests expect to add or tombstone selectively (`keep_listing_still_discovered`, stale/dead URL handling, staffing/c2c tags). Some cases hit live Playwright/scrapling fallback against greenhouse mocks (404 → pw_fetch succeeds), suggesting ingest path over-prunes or JD fetch side effects changed in `write_discovered_jobs.py` / related filters.

Files: `write_discovered_jobs.py`, `discovery_filters.py`, `extract_job_posting.py` (mocking network in tests may be insufficient).

## Environment note

Several tombstone failures log missing Playwright browser at `ms-playwright/chromium-1234` on this Mac; tests are written for offline mocks but code path may still reach real fetch tiers.