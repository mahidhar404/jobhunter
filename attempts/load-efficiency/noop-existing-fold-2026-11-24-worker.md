# noop-existing-fold-2026-11-24-worker

- **owner** — cursor:worker
- **status** — closed
- **parent** — slim-rev-replay-2026-11-24-worker
- **type** — change
- **files** — `scripts/write_discovered_jobs.py`, `scripts/test_write_discovered_slim.py`
- **since** — 2026-11-24T14:27-05:00

## Intent

Skip full-row materialize and the unconditional `updated_at` write when an identity hit adds no URL, posting key, or better JD.

## Hypothesis

If `_materialize_merge_job` + `fold_discovered_urls` on duplicate-only identity hits is the **≥5s** slice while `_acquire_slim_merge_store` stays **<1s** after slim-rev replay, leaving the slim row untouched drops `done (total)` from **≥5s** to **≤2.0s** with the same `skipped_existing` count, URL set, and JD text.

## Metric

- **name** — Pi copy-db duplicate-only qualified chunk `done (total)` wall; parity of stats + stored URL/JD
- **baseline** — live post–slim-rev warm **`done (total)` 10.49s** (`relevant_new=0` @ 19:21:04 UTC); slim-rev bench acquire **0.045s**; poll band **8.09–11.58s** pre-restart
- **target** — **≤2.0s** with equal stats and URL/JD text vs pre-change run
- **guardrail** — no autofill; still materialize when incoming adds URL/longer JD or stub recovery; health 200
- **repeat** — Pi copy `jobs.db` one duplicate-only chunk; `grep done` poll log after `ActiveEnterTimestamp` **19:19:08 UTC**

## Change

none (lead: close reject, no patch)

## Evidence

Verdict: **reject**. **10.49s** @ 19:21:04 was cold first qualified ingest after **19:19:08** restart, not hot-resident duplicate fold. Warm empty ingest **0.175s**. Fold patch reverted; no deploy.

## Results (immutable)

**Claim:** `2026-11-24T14:27-05:00` **open** `cursor:worker`

**Live band judgment (post–slim-rev deploy, no product edit this node yet):**

| Anchor | Value |
|--------|-------|
| `jobhunter-prod` restart | **2026-11-24 19:19:08 UTC** (slim-rev-replay deploy) |
| Health | **200** |

**Post-restart poll (`jobhunter-poll.log`):**

| UTC | observation |
|-----|-------------|
| 19:19:21 | `url-keys scanned` **8.90s** `rev=3548` (1 cold scan after recycle) |
| 19:21:04 | `done (total **10.49s**)` `relevant_new=0` |
| 19:25:43 | `done (total **52.95s**)` `relevant_new=0` (ats_batch outlier) |

**`slim-rev replay`:** **0** lines in full log (no cross-process `meta.revision` bump observed live since 19:19:08; bench showed **0.045s** acquire).

**Fork gate (LEAD phase floor → `noop-existing-fold`):** slim-rev replay closed **pass** with acquire **0.045s** (**<1s**); live warm **`done (total)` ≥5s** (**10.49s** @ 19:21:04). Floor met → claim this node.

**Deploy this node:** none.

- `2026-11-24T14:33-05:00` **closed** `cursor:worker` node `noop-existing-fold-2026-11-24-worker` evidence `reject`

## Addendum