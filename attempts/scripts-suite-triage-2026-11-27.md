# Scripts Suite Triage (2026-11-27)

- **question** — Why did 18 tests fail in the filtered `scripts/` pytest suite, and which failures are real bugs vs stale tests or environment-specific?
- **success** — Filtered `scripts/` pytest failures from 18 (1276 passed) to 0 without hiding real regressions.
- **guardrails** — Never touch autofill, fastfill, PartyRock, or LinkedIn link-resolution code paths; never read `.env`/`credentials.json`/`profile.json`/`web_keys.json`/`resumes/`/`listings/`/`logs/`; never submit applications or solve CAPTCHAs; never run real polls or write `data/jobs.db`; do not weaken assertions to hide real regressions.
- **status** — done

Rules: `AGENTS.md` (Attempt graph), `attempts/README.md`. Node body: copy `attempts/_NODE_TEMPLATE.md`.

## Claims

Append-only. Do not edit a line. The latest line for a node wins. A node is open when that line is **open**. Create the node file before the `open` line. At close, the owner fills their own node block and appends a matching `closed` line.

- `2026-11-27T05:03-05:00` **open** `cursor:sub` node `fix-stale-tests-2026-11-27-cursor-sub` parent `none` files: `scripts/test_discovery_incremental.py`, `scripts/test_resolve_apply_urls.py`, `scripts/test_write_discovered_jd.py`, `scripts/test_write_discovered_tombstone.py`
- `2026-11-27T05:05-05:00` **closed** `cursor:sub` node `fix-stale-tests-2026-11-27-cursor-sub` evidence `pass`

## fix-stale-tests-2026-11-27-cursor-sub

- **status** — closed
- **owner** — cursor:sub
- **files** — `scripts/test_discovery_incremental.py`, `scripts/test_resolve_apply_urls.py`, `scripts/test_write_discovered_jd.py`, `scripts/test_write_discovered_tombstone.py`
- **parent** — none
- **type** — change
- **intent** — Fix the 16 remaining stale-test failures across 4 test files (keep-alive urlopen mock, SQLite `_sqlite_jobs` mock, stale hardcoded `date_posted`, and `SILENT_PRUNE_REASONS` expectations).
- **hypothesis** — If we update (1) `test_fetch_json_sends_accept_encoding_and_decodes_gzip` to patch `sa._keepalive_urlopen`, (2) the 6 `persist_job_resolution` tests in `test_resolve_apply_urls.py` to patch `rau._sqlite_jobs` to `False`, (3) hardcoded `2026-09-08` fixture dates in `test_write_discovered_jd.py` and `test_write_discovered_tombstone.py` to dynamic recent dates, and (4) the 3 `SILENT_PRUNE_REASONS` tests in `test_write_discovered_tombstone.py` to assert the intended silent-prune drop+block contract, then failing tests in the filtered `scripts/` suite drop from 18 to 0 without touching production code or hiding regressions.
- **metric** — failing test count in filtered `scripts/` pytest suite; baseline 18; target 0; guardrail no real regression masked and no `data/jobs.db` writes
- **change** — Updated stale mocks (`_keepalive_urlopen`, `_sqlite_jobs`), replaced hardcoded `2026-09-08` fixture dates with UTC today, updated 3 `SILENT_PRUNE_REASONS` assertions, and mocked `extract_posting`/`write_full_description` in `StaffingAgencyTagTests`/`C2cTagTests`.
- **evidence** — pass; 18 → 0 failures (1284 passed, 4 skipped in 31.89s)
- **results** — `attempts/scripts-suite-triage-2026-11-27/fix-stale-tests-2026-11-27-cursor-sub.md` section Results
- **documents** — `attempts/scripts-suite-triage-2026-11-27/fix-stale-tests-2026-11-27-cursor-sub.md`

## Stopped

Append the reason when status becomes `done`, `stopped`, or `blocked`. Leave empty while exploring.

- 2026-11-27 — done — stop rule 1 (success metric met: 0 failures, all guardrails held) — 0 failed, 1284 passed, 4 skipped
