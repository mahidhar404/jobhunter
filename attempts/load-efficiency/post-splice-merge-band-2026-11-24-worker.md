# post-splice-merge-band-2026-11-24-worker

- **owner** — cursor:worker
- **status** — closed
- **parent** — url-edit-splice-2026-11-24-worker
- **type** — measure
- **files** — none
- **since** — 2026-11-24T13:50-05:00

## Intent

Record the warm poll merge band after the splice deploy and name any remaining phase ≥1s.

## Hypothesis

If stamp and splice hold in the poll child, three warm merges after the first post-restart scan log no `url-keys scanned` and `done (total …)` is ≤2.0s when `relevant_new=0`. A warm total still ≥5s names one log phase with its seconds.

## Metric

- **name** — three post-restart warm `done (total Xs)` with `relevant_new=0`; `url-keys scanned` lines in same window
- **baseline** — **9–13s** with scan (pre-splice)
- **target** — either three warm totals **≤2.0s** and scanned only on first load after restart, or one named phase **≥1s** with seconds
- **guardrail** — no autofill; no product edit; no poll restart; health 200
- **repeat** — Pi: `ActiveEnterTimestamp` of `jobhunter-prod`; `grep -E "done \\(total|url-keys scanned" logs/jobhunter-poll.log` after restart UTC 18:41:32

## Change

none

## Evidence

Verdict: **pass** (measure). Warm band **8.71–11.40s** vs stop **≤2.0s**; later `url-keys scanned` **5.30–6.31s**. Guardrail: health **200**, no edit.

**results** — section Results below

## Results (immutable)

**Restart anchor:** `systemctl --user show jobhunter-prod -p ActiveEnterTimestamp` → **Tue 2026-11-24 18:41:32 UTC** (splice deploy).

**`url-keys scanned` after restart (window through 18:50:01 UTC):**

| time (UTC) | seconds |
|------------|---------|
| 18:43:03 | 8.56 (first post-restart; expected cold scan) |
| 18:48:25 | 5.57 |
| 18:49:15 | 5.30 |
| 18:50:01 | 6.31 |

**Three warm `done (total …)` with `relevant_new=0` after first scan:**

| time (UTC) | total |
|------------|-------|
| 18:43:14 | **11.40s** |
| 18:48:35 | **8.71s** |
| 18:49:25 | **9.27s** |

**Band:** **8.71–11.40s** (median warm **9.27s**). Baseline 9–13s not met for ≤2.0s stop.

**Health:** `curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:8788/api/health` → **200**.

**Named hot path for lead:** post-first-scan merges still pay **`url-keys scanned` on DB revision bump** (**5.30–8.56s** per line; dominant ≥1s phase). Warm empty merge wall remainder (~3–4s) is qualify/dedup after scan, not slim reload.

**Stop rule:** not satisfied — later `url-keys scanned` lines all **≥1s**; no ≤2.0s warm trio.

## Addendum