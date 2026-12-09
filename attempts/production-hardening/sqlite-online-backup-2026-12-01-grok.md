# sqlite-online-backup-2026-12-01-grok

- **owner** — cursor:grok-backup
- **status** — closed
- **parent** — none
- **type** — change
- **files** — scripts/backup_sqlite.py, scripts/test_backup_sqlite.py
- **since** — 2026-12-01T12:21-05:00

## Intent

Back up a live WAL SQLite database with the online backup API, refuse filesystem copies and destinations inside `data/` unless asked, and fail the process when `PRAGMA quick_check` is not ok.

## Hypothesis

If `scripts/backup_sqlite.py` copies only through `sqlite3.Connection.backup()`, writes a timestamped file under the directory argument (or an explicit dest path), refuses `-wal`/`-shm` sources and a destination inside `data/` unless `--allow-data-dest`, and exits non-zero unless `PRAGMA quick_check` is `ok`, then pytest on `scripts/test_backup_sqlite.py` goes from a missing-module failure to 0 failed, a row committed only in the WAL is present in the backup, and the source database and WAL bytes stay unchanged.

Belief this fork changes (forks only): n/a — root.

## Metric

- **name** — pytest failures, plus WAL-only row present in the backup
- **baseline** — `scripts/backup_sqlite.py` absent (this node is the baseline)
- **target** — `.venv/bin/python -m pytest -q scripts/test_backup_sqlite.py` exit 0; backup contains the uncheckpointed row; `quick_check` is `ok`; refusal and failed-check paths exit non-zero
- **guardrail** — temp databases only; do not open real `data/jobs.db` or `data/user_portal.db`; do not edit `continuous_poll.py`, `ats_board_activity.py`, `jobs_db.py`, `scrape_ats.py`, or dashboard files; never submit, never CAPTCHA, never guess EEO, dummy autofill only
- **repeat** — `.venv/bin/python -m pytest -q scripts/test_backup_sqlite.py`

## Change

Added `scripts/backup_sqlite.py` (sqlite3.Connection.backup(), timestamped dest under `--dest-dir` or an explicit `--dest`, refuse sidecar sources and `data/` unless `--allow-data-dest`) and `scripts/test_backup_sqlite.py`.

## Evidence

Verdict: pass. pytest 4 passed, exit 0 (baseline: module absent). WAL-only row present in the backup; `quick_check` ok. Guardrail: held (temp databases only).

## Results (immutable)

Baseline before the script existed: `scripts/backup_sqlite.py` was absent at 2026-12-01T12:21-05:00. Collection then failed with `ModuleNotFoundError: No module named 'backup_sqlite'` (1 error).

After the script: `.venv/bin/python -m pytest -q scripts/test_backup_sqlite.py` → `4 passed in 0.04s`, exit 0. `test_wal_snapshot_keeps_uncheckpointed_row_and_source_bytes` saw backup values `base`, `wal-only` while a filesystem copy of the main file alone saw only `base`. Source database bytes and WAL bytes were unchanged. Failed `quick_check` path exited 1 and left no dest file. Sidecar and `data/` destinations exited non-zero. Real `data/jobs.db` and `data/user_portal.db` were not opened.

## Addendum
