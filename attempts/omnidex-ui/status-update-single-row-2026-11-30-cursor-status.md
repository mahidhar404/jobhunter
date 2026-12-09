# status-update-single-row-2026-11-30-cursor-status

- **owner** — cursor:status
- **status** — blocked
- **parent** — none
- **type** — change
- **files** — dashboard/server.py, dashboard/http_jobs.py, dashboard/test_status_single_row.py, dashboard/test_applied_address.py
- **since** — 2026-11-30T20:20-05:00

## Intent

A dashboard status update (Mark applied, Restore, Cart, Applied edit) reads and writes only its one job row, so the write path finishes in well under a second on the Pi.

## Hypothesis

If the status handlers use a single-row read-modify-write (`jobs_db.get_job` + one-row `apply_rmw_diff`, `_lock` held only for the list-cache invalidation) instead of `_locked_job`'s full `load_all_as_dict` + 2x `fingerprint_jobs` under `_lock`, then the status write path on the Pi moves from ~5.7 s to under 200 ms, with exactly one revision bump, the same slim_rev / url_generation / url_keys / job_search side effects for that row, and no change to what the poll pipeline writes.

Belief this fork changes (forks only): n/a — root.

## Metric

- **name** — wall time of the status write path (RMW open → commit) on the Pi, ms
- **baseline** — 5.7 s, measured read-only by the capacity worker (`load_all_as_dict` ~3.6 s + 2x `fingerprint_jobs` ~1.8 s + gc ~0.3 s on 41,576 jobs)
- **target** — < 200 ms on the Pi, measured before and after on the same job
- **guardrail** — revision bumps exactly once per changed status; other rows untouched; submitted side effects unchanged (fill stop, tracker.py `update-status --company --role`, PartyRock tab close, profile wipe, timeline, applied_address/email stamp); restore still calls `unblock_job`; no edits to autofill/fastfill/PartyRock/LinkedIn resolve/chrome; no PRAGMA/poll/dedup/prune changes; `GET /api/system-health?fresh=1` 200, integrity_ok true, score 100, internal poll running, LinkedIn Chromium active
- **repeat** — `.venv/bin/python -m pytest dashboard/test_status_single_row.py dashboard/test_applied_address.py scripts/test_jobs_db.py -q`; Pi timing script in Results

## Change

New `Handler._locked_job_row(job_id)` in `dashboard/server.py`: SQLite store → `write_serial()` + `jobs_db.get_job(id)` + one-row `fingerprint_jobs` before/after + `apply_rmw_diff({id: fp}, [job])` (same optimistic conflict check, single `bump_revision` with `slim_replaced`, url_keys insert, job_search sync, url_generation delta as the full path), then `maybe_export_jobs_json()` and `_invalidate_jobs_list_cache()` under `_lock` only. JSON store falls back to `_locked_job`. `dashboard/http_jobs.py`: `_handle_mark_submitted`, `_handle_restore`, `_handle_cart`, `_handle_edit_applied` use it (none read sibling jobs from `data`). Every other `_locked_job` caller (skip/duplicate merge, resume publish, fill start, cancel, fetch-jd, enrich, resolve) is unchanged. `scripts/jobs_lock.py` / `scripts/jobs_db.py` unchanged, so pipeline writes are untouched. `test_applied_address.py`: 5 JSON-fixture tests now pin `_jl_use_jobs_db=False` so they keep using the fake store instead of the Mac's real `jobs.db`.

Side effects preserved (all outside the RMW, unchanged code): Mark applied → fill_gen bump, applied_at/updated_at, applied_address + applied_email stamp, `applied` timeline entry, graceful fill stop + gateway abort, `_release_fill_job`, `clear_fill_activity`, native HUD stop, fill-profile wipe, `tracker.py update-status --company --status Submitted --role`, PartyRock tab close. Restore → `unblock_job` (tombstone removal) after commit. Skip/tombstone (`block_deleted_job`) path not changed.

Pi deploy prepared but not run: `/tmp/status_row_patch.py` (idempotent, anchor-asserting hunk patch for the Pi's own `server.py`/`http_jobs.py`, no whole-file copy) and `/tmp/status_measure.py` (POST `/cart` on the oldest Open job, time it, then `jobs_db.upsert_job(prior_row)` only if the only changed keys are status/status_detail/updated_at/fill_gen/timeline).

## Evidence

Verdict: blocked. Pi status write 5.7 s → not measured (target <200 ms): Tailscale SSH to `yoges@100.126.51.72` returns "Tailscale SSH requires an additional check" (browser approval) for >12 min; only Yogesh can approve. Local proxy on a 21,294-job copy: 724–1264 ms → 3.9–4.4 ms, 1 revision bump per write, 0 full loads. Guardrail: held locally (tests); Pi health not checked.

## Results (immutable)

- `2026-11-30T20:24-05:00` tests: `.venv/bin/python -m pytest dashboard/test_status_single_row.py dashboard/test_applied_address.py -q` → 27 passed. New tests: mark-submitted persists + reads back, revision +1 exactly, slim_rev_events replaced=[id] only, other two rows' `payload_json` byte-identical, fill stop / gateway abort / release / clear_activity / PartyRock close / tracker cmd `update-status --company Fixture Co --status Submitted --role Fixture ML Engineer` all called; missing id → 404, no revision bump, no tracker; restore → discovered, deleted_* cleared, `unblock_job` called once, revision +1; cart + applied edit → revision +1 each; `_lock` not held inside the row RMW; concurrent writer mid-yield → `RuntimeError: jobs RMW conflict` and the other writer's row survives; unchanged row → no bump. `load_all_as_dict`, `locked_jobs_for_write`, `_jl_locked_jobs_for_write` patched to raise in every new test (never called).
- `2026-11-30T20:26-05:00` regression: `pytest scripts/test_jobs_db.py dashboard/test_dashboard_bugs.py dashboard/test_http_routes.py dashboard/test_resume_only.py dashboard/test_ready_announcement.py dashboard/test_prune_controls.py dashboard/test_fetch_jd.py dashboard/test_jd_incomplete.py dashboard/test_status_single_row.py dashboard/test_applied_address.py -q` → 271 passed, 7 failed. Same 7 fail with this node's two product edits reverted (pre-existing, from other uncommitted work): `test_app_js_surfaces_applied_after_mark_submitted` (app.js `_pollSeq`), `test_ensure_partyrock_passes_mode_url`, `test_leaving_ready_rearms_announcement`, 2× `test_fetch_jd`, 2× `test_jd_incomplete` enrich.
- `2026-11-30T20:28-05:00` local benchmark (`/tmp/status_bench_local.py`, sqlite backup copy of Mac `data/jobs.db` in /tmp, 21,294 jobs, 4 status flips each): old `_locked_job` ms [1263.6, 995.7, 939.9, 724.2], rev bumps [1,1,1,1], load_all calls 4; new `_locked_job_row` ms [4.4, 3.9, 3.9, 4.3], rev bumps [1,1,1,1], load_all calls 0.
- `2026-11-30T20:15–20:30-05:00` Pi: `ssh yoges@100.126.51.72` → "# Tailscale SSH requires an additional check. To authenticate, visit https://login.tailscale.com/a/…" (three attempts, >12 min). No Pi file read, backed up, or changed; service not restarted; Pi before/after timing and `/api/system-health?fresh=1` not taken.

## Addendum

- `2026-12-01T12:11-05:00` **Pi deploy:** Deployed `dashboard/server.py` (`_locked_job_row`) and `dashboard/http_jobs.py` (4 status handlers) to `/home/yoges/job-hunter-staging` as part of the unified Pi deploy (backup at `/home/yoges/backup-unified-deploy-20261201-121022/`, `py_compile` ok, `jobhunter-prod.service` restarted once). Live checks on `127.0.0.1:8788`: `GET /api/system-health?fresh=1` HTTP 200 (`PRAGMA quick_check: ok`, `fail_count: 0`, `score: 90` with transient post-restart `pi_thermal max_temp_c=76.6`), `jobhunter-prod` + `jobhunter-linkedin-chrome` both `active`, `26/26` poll sources enabled. Live Pi single-row write timing still not separately benchmarked on prod DB.
