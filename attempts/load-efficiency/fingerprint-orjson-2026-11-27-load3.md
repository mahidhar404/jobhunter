# fingerprint-orjson-2026-11-27-load3

- **owner** — cursor:load3
- **status** — closed
- **parent** — measure-outside-poll-2026-11-27-load3
- **type** — change
- **files** — `scripts/jobs_db.py`, `scripts/test_jobs_db.py`, `requirements.txt`
- **since** — 2026-11-27T07:24-05:00

## Intent

Fingerprint the same canonical job JSON in less wall time on the merge RMW path.

## Hypothesis

If `_fingerprint` uses `orjson` with sort keys and falls back to stdlib `json.dumps` on encode errors, a full-store fingerprint drops from 2.081s to ≤ 0.60s and every string still equals the stdlib canonical form.

Belief this fork changes (forks only): n/a — root.

## Metric

- **name** — wall seconds of one `_fingerprint` pass over every live job payload, and mismatch count versus stdlib canonical JSON
- **baseline** — 2.081s on 39577 jobs, stdlib `json.dumps(sort_keys=True, separators=(",", ":"), ensure_ascii=False)`
- **target** — ≤ 0.60s and mismatch 0
- **guardrail** — health 200, `integrity_ok` true, job count not down, poll still running, same canonical strings so dedup and RMW upserts do not change
- **repeat** — readonly load of `payload_json`, time `jobs_db._fingerprint` on each dict, compare to stdlib dumps

## Change

`_fingerprint` uses `orjson` (`OPT_SORT_KEYS | OPT_NON_STR_KEYS`) and falls back to stdlib `json.dumps` on `TypeError` or `ValueError`. `orjson==3.13.0` is pinned in `requirements.txt` and installed in the Pi venv. No other function changed.

## Evidence

pass. Full-store `_fingerprint` **2.081s → 0.594s** (second pass 0.506s) on 39577 jobs. Mismatch versus stdlib canonical JSON **0**. Jobs 39577 before and after. tests 18/18.

Verdict: pass. fingerprint **2.081s → 0.594s** (target ≤ 0.60s, mismatch 0). Guardrail: held.

## Results (immutable)

Pi after one `systemctl --user restart jobhunter-prod.service`. Backup: `scripts/jobs_db.py.bak-20261127-load3`. `orjson` 3.13.0 in `/home/yoges/job-hunter-staging/.venv`.

Same bench as the baseline (sum of `len(_fingerprint(job))` over every `payload_json`, loads excluded): pass1 **0.594s**, pass2 **0.506s**, n=39577, chars=107219513. Separate compare to `json.dumps(..., sort_keys=True, separators=(",", ":"), ensure_ascii=False)`: mismatch **0**.

`SELECT COUNT(*) FROM jobs` 39577 before restart and 39577 after the bench. Health `GET /api/system-health?fresh=1` http=200 ok=True status=green integrity_ok=True. Poll pid 98742 running (`scripts/continuous_poll.py`), web 98740, worker 98743. NRestarts=0, ActiveState=active, SubState=running.

Mac: `.venv/bin/python -m pytest scripts/test_jobs_db.py -q` → 18 passed in 0.63s.

## Addendum
