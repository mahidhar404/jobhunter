# health-integrity-lock-2026-11-27-cursor-sub

- **owner** — cursor:sub
- **status** — closed
- **parent** — health-adzuna-inflow-alias-2026-11-27-cursor-sub
- **type** — change
- **files** — dashboard/system_health.py, dashboard/test_system_health.py
- **since** — 2026-11-27T04:31-05:00

## Intent

Treat transient SQLite lock during restart as integrity unknown/skipped, not corruption; no score-0 critical from lock alone.

## Hypothesis

If quick_check retries 2–3 times on lock/busy then sets ok=None/skipped without integrity_ok false, then Pi restart window score stays ≥85 without hiding real btree errors.

## Metric

- **name** — pytest lock tests; Pi fresh health after deploy (not score 0 from lock)
- **baseline** — restart briefly integrity_ok false, score 0, message database is locked
- **target** — skipped on lock; real errors still critical; Pi live fields per user request
- **guardrail** — never-submit/CAPTCHA/EEO; dashboard/system_health only
- **repeat** — `pytest dashboard/test_system_health.py`; deploy + `GET /api/system-health?fresh=1`

## Change

Lock retry + skipped status; integrity_ok true only when ok; no db_integrity fail when skipped.

## Evidence

Verdict: pass. pytest 20/20; Pi post-deploy overall degraded score 95; integrity_ok true; adzuna_us db_6h=24; high_vol warning lever,ashby only.

## Results (immutable)

**2026-11-27 ~09:33Z** Mac: `pytest dashboard/test_system_health.py` — 20 passed.

**Pi:** `scp` `dashboard/system_health.py`; `systemctl --user restart jobhunter-prod`; sleep 20; `GET http://127.0.0.1:8788/api/system-health?fresh=1`:

| field | value |
| --- | --- |
| overall.status | degraded |
| overall.score | 95 |
| integrity_ok | true |
| integrity | ok / status ok |
| adzuna_us db_6h | 24 |
| adzuna_us db_24h | 60 |
| poll_zero_db_inflow | warning: `high_vol_zero_db_6h=2 (lever,ashby) no_merge_stall; sparse_ok_zero_db_24h=9` |