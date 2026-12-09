# open-jd-miss-rank-2026-11-27-cursor-enrich

- **owner** — cursor:enrich
- **status** — closed
- **parent** — none
- **type** — change
- **files** — scripts/backfill_missing_jds.py, scripts/test_backfill_missing_jds.py
- **since** — 2026-11-27T06:56-05:00

## Intent

Spend each missing-JD batch on untried open jobs, and record an empty fetch so that miss is not first in line again.

## Hypothesis

If selection skips non-open rows and sorts a prior `jd_fetch_status` behind untried rows, and an empty batch fetch is stamped `fetch_failed`, then the fixture limit-1 target moves from the deleted id to the untried open id, the failed open job remains eligible when alone, and the 300s interval is unchanged.

Belief this fork changes (forks only): n/a — root.

## Metric

- **name** — fixture limit-1 backfill target id, plus empty-miss stamp kind
- **baseline** — deleted id wins; live eligible rows with preview under 1800 chars: deleted 1853, discovered 453 (resume files not read). Last Pi report: attempted 5, filled 0, methods `none` 2 (batch does not stamp those), `skip:blocked` 3. `jd_incomplete_open` 934.
- **target** — limit-1 id is the untried open job; the failed open job is still selected when it is the only open row; `batch_fetch_miss_stamp` on an empty `none` result is `fetch_failed`
- **guardrail** — open untried rows stay eligible; worker `_BACKFILL_INTERVAL_S` stays 300; no open-job deletes
- **repeat** — `.venv/bin/python -m pytest scripts/test_backfill_missing_jds.py -q -k "OpenJdBackfill or batch_fetch_miss"`

Declare this block before the change. A target written after you see the result cannot support `pass`.

## Change

`scripts/backfill_missing_jds.py`: skip `deleted` / `merged` / `applied` / `blocked_captcha` during candidate selection. `backfill_target_rank` sorts a prior `jd_fetch_status` after untried rows, then older `jd_fetch_at` first. Empty and non-upgrade batch fetches call `note_batch_fetch_miss` so they persist as `fetch_failed` (or blocked/template when the body is a wall). Worker backfill interval left at 300s. No restart: the worker runs this file as a subprocess.

## Evidence

pass. Fixture limit-1 target `aaa-deleted` → `zzz-fresh-open`. Failed open id still selected when it is the only open row. `batch_fetch_miss_stamp("none", "")` is `fetch_failed`. `.venv/bin/python -m pytest scripts/test_backfill_missing_jds.py -q` → 36 passed. Guardrail: held (open rows stay eligible, interval 300s, `jd_incomplete_open` still 934).

Verdict: pass. Fixture limit-1 `aaa-deleted` → `zzz-fresh-open` (target untried open id). Guardrail: held.

## Results (immutable)

Baseline (before the code change), Pi read-only `data/jobs.db` and `logs/missing_jd_backfill_report.json` at 2026-11-27T11:49:36Z:

- Report: `attempted=5`, `filled=0`, `failed=2`, `methods={"none": 2, "skip:blocked": 3}`, `failed_by_source` jazzhr 1 and linkedin 1. `before_total=2710`.
- `jd_incomplete=1`: deleted 2036, discovered 934, applied 1. Discovered incomplete fetch stamps: none 801, fetch_failed 99, blocked 34.
- Selector probe (prod venv, `backfill_target_rank` with empty file sizes, preview length under 1800, skip_reason applied, resume files not opened): eligible 2308 = deleted 1853, discovered 453, applied 1, active 1. Top 5 under that rank included 3 deleted rows.
- Code: `main` counts an empty description as `none` and does not add `blocked_stamps`. `_passes_backfill_filters` does not read status. `backfill_target_rank` is `(tier, nextgenfed, size, id)`.
- Worker `_BACKFILL_INTERVAL_S` is 300.0. Health at the same window: HTTP 200, `integrity_ok` true, score 100.

## Addendum

2026-11-27T06:59-05:00 — After deploy (Pi backup `scripts/backfill_missing_jds.py.bak-enrich-20261127`). Same empty-size probe as the baseline, resume files not opened: limit 5 statuses were all `discovered`, stamped 0, deleted_in_limit5 0 (baseline top 5 included 3 deleted). `not_open` skips were applied. `/api/system-health?fresh=1` HTTP 200, `integrity_ok` true, score 100, `jd_incomplete_open` 934, `needs_url_total` 1678. Unit `jobhunter-prod` ActiveState=active SubState=running NRestarts=0. Not restarted; the next backfill subprocess loads the new file. Pre-change pytest of the new tests: 3 failed (`aaa-deleted` won limit 1; `batch_fetch_miss_stamp` missing).
