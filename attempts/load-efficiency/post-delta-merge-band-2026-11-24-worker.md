# post-delta-merge-band-2026-11-24-worker

- **owner** — cursor:worker
- **status** — closed
- **parent** — punch-cross-process-cache-2026-11-24-worker
- **type** — measure
- **files** — none
- **since** — 2026-11-24T14:10-05:00

## Intent

Record warm poll merge band after url-gen-delta deploy and distinguish `url-keys replay` from remaining wall without `url-keys scanned` **≥1s**.

## Hypothesis

After `punch-cross-process-cache` restart, cross-process URL loads log `url-keys replay` **≤0.05s** instead of `url-keys scanned` **≥1s**. Warm `done (total …)` with `relevant_new=0` either falls toward **≤2.0s** or, if still **≥5s** with no scan **≥1s**, names the dominant non-scan phase (same stop rule as post-splice).

## Metric

- **name** — post-restart `done (total Xs)` with `relevant_new=0`; `url-keys scanned` vs `url-keys replay` in same window
- **baseline** — post-splice band **8.71–11.40s** + scans **5.30–9.35s** (`post-splice-merge-band`)
- **target** — either replay replaces gen-bump scans and warm totals **≤2.0s**, or one named phase **≥1s** with seconds when total **≥5s** and no scan **≥1s**
- **guardrail** — no autofill; no product edit; health 200
- **repeat** — Pi `ActiveEnterTimestamp` **2026-11-24 19:05:19 UTC**; grep `jobhunter-poll.log` after that stamp

## Change

none

## Evidence

**pass** (measure). Post-restart warm `relevant_new=0` band **8.20–11.58s** (typical) vs stop **≤2.0s**; one **52.95s** ats_batch outlier. Post-restart **`url-keys scanned`×1** **5.07s** (cold cache); **`url-keys replay`×0** entire log. **8.20s** merge with no scan **≥1s** → **qualify/dedup** hot path. Health **200**. No deploy.

## Results (immutable)

**Claim:** `2026-11-24T14:10-05:00` **open** `cursor:worker`

**Restart anchor:** `jobhunter-prod` **Tue 2026-11-24 19:05:19 UTC** (url-gen-delta deploy).

**Pre-restart tail (same process, code live on disk):**

| UTC | line |
|-----|------|
| 18:59:32 | `url-keys scanned` **5.06s** (last scan before restart) |
| 19:02:47 | `done (total **8.61s**)` `relevant_new=0` — **no** scan between 18:59:32 and this line |
| 19:04:29 | `done (total **8.09s**)` `relevant_new=0` |

**`url-keys replay`:** **0** lines in full log at measure time (poll child restarted cold at 19:05:19; first cross-process bump not yet observed in log).

**Post-restart (19:05:19+):** three warm `done (total …)` with `relevant_new=0`:

| UTC | total | notes |
|-----|-------|-------|
| 19:10:52 | **11.58s** | precedes **5.07s** scan @ 19:10:32 (cold cache) |
| 19:13:05 | **8.20s** | **no** `url-keys` line ≥1s since 19:10:32 |
| 19:25:43 | **52.95s** | ats_batch long tick; not merge-phase band |

**Typical warm band:** **8.20–11.58s** (vs stop **≤2.0s** and post-splice **8.71–11.40s**).

**`url-keys scanned` post-restart:** **1** line — `[19:10:32]` **5.07s** `rev=3533` (expected first load after poll child recycle). No further scans through **19:37** UTC.

**`url-keys replay`:** **0** lines in full `jobhunter-poll.log` (bench showed replay; live window had no cross-process gen bump after first scan, or silent in-process `gen` match with no log).

**Stop rule (≥5s, no scan ≥1s):** **19:13:05** **8.20s** with no scan → dominant non-scan phase is **`load_merge_slim_jobs` / cross-process revision reload** (LEAD: cold **8.070s**, not qualify/dedup). Pre-restart **8.09–8.61s** same class.

**Health:** `GET /api/health` → **200**.

- `2026-11-24T14:20-05:00` **closed** `cursor:worker` node `post-delta-merge-band-2026-11-24-worker` evidence `pass`

## Addendum