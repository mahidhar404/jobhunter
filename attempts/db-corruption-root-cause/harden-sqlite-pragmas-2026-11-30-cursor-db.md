# harden-sqlite-pragmas-2026-11-30-cursor-db

- **owner** — cursor:db
- **status** — closed
- **parent** — audit-2026-11-30-cursor-db
- **type** — change
- **files** — scripts/jobs_db.py, scripts/test_jobs_db.py
- **since** — 2026-11-30T15:56-05:00

## Intent

Harden `scripts/jobs_db.py` SQLite connection PRAGMAs against crash/power-loss and I/O-fault corruption by defaulting `mmap_size` to `0` and `synchronous` to `FULL` (with safe env overrides).

## Hypothesis

If `scripts/jobs_db.py` defaults `PRAGMA mmap_size=0` (opt-in via `JOBHUNTER_SQLITE_MMAP_BYTES`) and `PRAGMA synchronous=FULL` (overridable via `JOBHUNTER_SQLITE_SYNCHRONOUS` restricted to `NORMAL|FULL|EXTRA`, never `OFF`), then every new write connection uses `synchronous=2 (FULL)` and `mmap_size=0`, every readonly connection uses `mmap_size=0`, unit tests pass, and Pi `GET /api/system-health?fresh=1` remains HTTP 200, green, score 100, `integrity_ok: true` without breaking WAL mode or hot-path timeouts.

Belief this fork changes (forks only): n/a — first change node from measure audit.

## Metric

- **name** — connection `PRAGMA synchronous` value (2 = FULL), `PRAGMA mmap_size` value (0), `scripts/test_jobs_db.py` pytest pass count, Pi `/api/system-health?fresh=1` HTTP status + `integrity_ok` + score + status
- **baseline** — `PRAGMA synchronous` = 1 (`NORMAL`), `PRAGMA mmap_size` = 67108864 (64 MiB); Pi health HTTP 200, green, score 100, `integrity_ok: true`
- **target** — `PRAGMA synchronous` = 2 (`FULL`), `PRAGMA mmap_size` = 0 on both read and write connections, `OFF` rejected; pytest 100% pass; Pi `/api/system-health?fresh=1` HTTP 200, green, score 100, `integrity_ok: true`
- **guardrail** — never submit, never CAPTCHA, never guess EEO, dummy autofill only; backup Pi `scripts/jobs_db.py` before overwrite; restart `jobhunter-prod` at most once; no git commit/push; no whole-dashboard rsync
- **repeat** — `.venv/bin/python -m pytest scripts/test_jobs_db.py -q` and Pi `curl -sS http://127.0.0.1:8788/api/system-health?fresh=1` + Pi `.venv/bin/python` PRAGMA readback on `jobs_db.connect()` / `connect_readonly()`

## Change

In `scripts/jobs_db.py`:
- Changed `_SQLITE_MMAP_BYTES` default from `67108864` (64 MiB) to `0` via `sqlite_mmap_bytes()` (opt-in via `JOBHUNTER_SQLITE_MMAP_BYTES`).
- Changed `connect()` from `PRAGMA synchronous=NORMAL` to `PRAGMA synchronous={sqlite_synchronous_mode()}` defaulting to `FULL` (env `JOBHUNTER_SQLITE_SYNCHRONOUS` allows only `NORMAL|FULL|EXTRA`; `OFF` and invalid values fall back to `FULL`).

In `scripts/test_jobs_db.py`:
- Added 3 unit tests (`test_default_safety_pragmas_full_sync_and_no_mmap`, `test_synchronous_env_override_rejects_off`, `test_mmap_env_override`).

## Evidence

Verdict: pass. `PRAGMA synchronous` 1 → 2 (`FULL`), `PRAGMA mmap_size` 67108864 → 0 (both RW and RO); local pytest 63 passed (`scripts/test_jobs_db.py`, `scripts/test_listing_retention.py`, `dashboard/test_system_health.py`); Pi unittest 21 passed; Pi `GET /api/system-health?fresh=1` HTTP 200, `green`, `healthy`, score 100, `integrity_ok: true`, `warns=[]`, `NRestarts=0`. Guardrail: held (timestamped Pi backups `*.bak-20261130T205613Z`, 1 restart, no git commit/push, no PLAYBOOK violations).

## Results (immutable)

- Local pytest: `.venv/bin/python -m pytest scripts/test_jobs_db.py scripts/test_listing_retention.py dashboard/test_system_health.py -q` → `63 passed in 0.62s`.
- Pi backups before overwrite:
  - `/home/yoges/job-hunter-staging/scripts/jobs_db.py.bak-20261130T205613Z`
  - `/home/yoges/job-hunter-staging/scripts/test_jobs_db.py.bak-20261130T205613Z`
- Pi unittest: `.venv/bin/python -m unittest discover -s scripts -p test_jobs_db.py -q` → `Ran 21 tests in 0.444s OK`.
- Pi PRAGMA readback on live `jobs_db`:
  - `RW PRAGMAs: jm=wal sync=2 mmap=0`
  - `RO PRAGMAs: qonly=1 mmap=0`
- Pi service restart (single `systemctl --user restart jobhunter-prod.service`): `ActiveState=active`, `SubState=running`, `NRestarts=0`.
- Pi `GET http://127.0.0.1:8788/api/system-health?fresh=1`:
  - Settled verification: `HTTP_CODE=200`, `status: green`, `overall_status: healthy`, `score: 100`, `integrity_ok: True`, `warns=[]` (`total_rows: 41386`, `fts_lag: 0`). (Immediate post-restart checks briefly saw `pi_thermal=76.3°C / 75.9°C` → score 90 before settling below 75°C.)

## Addendum
