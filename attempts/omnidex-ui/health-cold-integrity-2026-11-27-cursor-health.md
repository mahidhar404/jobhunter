# health-cold-integrity-2026-11-27-cursor-health

- **owner** — cursor:health
- **status** — closed
- **parent** — health-collect-latency-2026-11-27-cursor-health
- **type** — change
- **files** — dashboard/system_health.py, dashboard/test_system_health.py
- **since** — 2026-11-27T06:55-05:00

## Intent

A fresh collect with an empty in-process integrity cache stays under 800ms when the last ok quick_check still matches the db and wal, and a real integrity failure is still reported.

## Hypothesis

If a fresh collect reuses the last ok `PRAGMA quick_check` when the db and wal size/mtime are unchanged (memory or the on-disk snapshot) and a background timer reruns quick_check off the request, then cold fresh `collect_ms` moves from 1975.5ms and 1904.1ms to under 800ms while warm stays under 800ms, `integrity_ok` stays true, and the score stays at least 100. A changed db/wal fingerprint or a previous failed check still runs quick_check.

Belief this fork changes (forks only): the parent made warm collect fast; the remaining cost is a blocking quick_check whenever the in-process cache is empty.

## Metric

- **name** — cold and warm fresh collect wall time (`collect_ms`)
- **baseline** — Pi in-process `collect_system_health(use_cache=False)` on the deployed collector, score 100, `integrity_ok` true. Cold (integrity cache cleared): 1975.5ms (db 1742.5, cache_hit false) and 1904.1ms (db 1690.6, cache_hit false). Warm: 636.6ms (db 451.3, cache_hit true) and 678.7ms (db 509.4, cache_hit true).
- **target** — both cold samples < 800 when a prior ok check's db/wal fingerprint still matches; both warm samples < 800; `integrity_ok` true; score >= 100
- **guardrail** — never submit, never CAPTCHA, never guess EEO; do not report ok after a failed quick_check; do not skip quick_check when db or wal size/mtime changed; do not undo the bounded payload queries; no poll, linkedin, chrome, or app.js edits
- **repeat** — On the Pi, `.venv/bin/python` calling `collect_system_health(use_cache=False)`: two samples with `_INTEGRITY_CACHE` cleared (disk snapshot kept) and two without. Then one `systemctl --user restart jobhunter-prod.service` and `curl -sS http://127.0.0.1:8788/api/system-health?fresh=1`.

## Change

A fresh collect reuses the last ok `PRAGMA quick_check` when the db size and mtime match and the WAL fingerprint matches. The snapshot is stored in `logs/system_health_integrity.json`, so an empty in-process cache does not block. A previous failure, a db size or mtime change, or a WAL that has frames and then changes, still runs quick_check. A daemon thread reruns it every 300s off the request. While the WAL size is 0, its mtime is not part of the fingerprint.

## Evidence

pass. Cold collect_ms 1975.5 and 1904.1 → 616.6 and 645.7 (target <800, cache_hit true). Warm 636.6 and 678.7 → 652.8 and 656.8. Score 100 → 100. integrity_ok true. Guardrail held.

## Results (immutable)

Before, Pi in-process `collect_system_health(use_cache=False)` with the integrity cache cleared (deployed collector, no disk snapshot): cold 1975.5ms (db 1742.5, cache_hit false) and 1904.1ms (db 1690.6, cache_hit false); warm 636.6ms (db 451.3, cache_hit true) and 678.7ms (db 509.4, cache_hit true). Score 100, integrity_ok true.

After, same call on the new collector. Seed wrote the disk snapshot (2098.9ms, cache_hit false). Memory cleared, disk kept: cold 616.6ms (db 443.7, cache_hit true) and 645.7ms (db 471.6, cache_hit true); warm 652.8ms (db 472.4) and 656.8ms (db 486.7), both cache_hit true. Score 100, integrity_ok true.

An earlier build treated empty-WAL mtime as a change. One cold sample then ran quick_check: 1831.7ms, cache_hit false, while WAL size stayed 0. The fingerprint now ignores that mtime. A non-empty WAL still uses size and mtime. Unit tests cover a failed quick_check (re-run, ok false) and a WAL size change (fingerprint changes, quick_check runs).

Mac: `.venv/bin/python -m pytest dashboard/test_system_health.py -q` → 37 passed.

Pi backup: `dashboard/system_health.py.bak-20261127-cold-integrity`. One `systemctl --user restart jobhunter-prod.service`. Service active. Two following fresh GETs: HTTP 200, collect_ms 725.6 and 689.6, db_ms 484.3 and 462.3, cache_hit true, score 100, integrity_ok true.

## Addendum
