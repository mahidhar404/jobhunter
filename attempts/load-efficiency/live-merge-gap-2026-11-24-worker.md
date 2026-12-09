# live-merge-gap-2026-11-24-worker

- **owner** — cursor:worker-pi
- **status** — closed
- **parent** — merge-slim-resident-2026-11-24-worker
- **type** — measure
- **files** — none
- **since** — 2026-11-24T13:12-05:00

## Intent

Name why live qualified ingest stays ~8–12s while the post-deploy warm empty ingest bench is ~1.4s.

## Hypothesis

If we split one live poll `done (total …)` merge from poll logs and compare wall to the in-process warm-empty bench, the delta concentrates in dedup/qualify (URL scans, blocked keys, owned URLs) rather than slim reload.

Belief this fork changes: n/a — measure only.

## Metric

- **name** — live merge `done (total Xs)` vs warm-empty ingest wall; named sub-phase from logs
- **baseline** — warm empty ingest **1.415s** (`merge-slim-resident` Pi bench); live band **8–12s** (LEAD_QUEUE Decision + recent poll lines)
- **target** — one falsifiable gap statement: which phase accounts for ≥5s of the live−warm delta
- **guardrail** — no autofill; no product edit; no recycle; health 200
- **repeat** — Pi poll log grep; optional read-only cProfile on one saved listing chunk

Declare before change. This node is measure-only (`change: none`).

## Change

none

## Evidence

Verdict: **pass**. **Gap:** warm bench times only `run_ingest_qualified([])` (~**1.42s**); live poll always runs **`qualify_listing_files` first**. The **8–12s** band is **`qualify_listing_files` + URL-key derive** when revision bumps (`url-keys scanned` **6.87–10.47s** on poll log) or **~8s** blocked-key/owned-url work on the one-off cold qualify path—not slim resident reload (**~0.09s** warm). Post-patch live lows **1.54s** match bench when both caches hot. No product edit.

## Results (immutable)

**Queue:** LEAD_QUEUE rev 12:55 had no NEW open cuts (`merge-slim-resident`, `url-keys-punch` closed). Opened this measure node instead.

**Before (live poll, pre/post patch mix)** — `logs/jobhunter-poll.log`:
- Slim-resident baseline: `done (total 17.56s)` 17:51:10Z, `17.73s` 17:52:57Z (`relevant_new=0`)
- Post-deploy band: `12.04s` @18:07:20 (after `url-keys scanned` 9.01s), `9.54s` @18:08:16, `9.75s` @18:09:26, `1.54s` @18:08:31 (both caches hot), `10.56s` @18:10:12 (`relevant_new=3`)

**After (read-only Pi benches, same process, `/home/yoges/job-hunter-staging/scripts`, rev 3330):**

| Step | Wall |
|------|------|
| Cold `run_ingest_qualified([])` (slim cold) | 13.314s |
| Cold qualify 4-listing ATS chunk (url-keys scan 8.75s) | 8.781s |
| Warm `run_ingest_qualified([])` | **1.422s** |
| Warm qualify same chunk (url-keys hot) | **0.041–0.044s** |
| Warm empty ingest again | 1.649s |

**Cold one-off cProfile** (`qualify_listing_files`, 4 listings): wall 40.1s; top cum `load_existing_job_urls` **34.45s**, `owned_job_urls` **12.94s**, `block_keys_for_url` **15.38s** (spawned process, not poll child).

**Named gap (≥5s):** **Empty warm bench omits qualify.** Live merges pay **qualify first**; **`url-keys scanned` (~7–10s)** on revision change explains **17–18s** totals; with **`url-keys reused` (~1s)**, remaining **~8–10s** merges are **per-listing dedup evaluation** (blocked keys / owned URLs) when qualified output reaches ingest—not reload of slim store.

**Deploy:** No rsync this node (`files: none`). Pi already has `write_discovered_jobs.py` @18:06Z, `dedup_listings.py` @17:59Z. Health `ok: true`.

**Proposed next cut (lead confirm before product edit):** measure whether poll merge can skip or share qualify URL/blocked caches across back-to-back items without a revision bump—or shorten qualify when chunk listings all fail early after hot caches—not another slim-resident tweak.

## Addendum