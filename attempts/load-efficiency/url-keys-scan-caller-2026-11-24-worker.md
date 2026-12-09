# url-keys-scan-caller-2026-11-24-worker

- **owner** — cursor:worker
- **status** — closed
- **parent** — post-splice-merge-band-2026-11-24-worker
- **type** — measure
- **files** — none
- **since** — 2026-11-24T14:02-05:00

## Intent

Name why live poll still logs `url-keys scanned` (5–9s) after stamp, splice, and punch-skip: which write paths bump `meta.url_generation` or clear the in-process cache without `punch_existing_url_cache_after_merge`.

## Hypothesis

If stamp+splice+punch only refresh `_existing_url_cache` inside the poll child after `apply_merge_writes`, then any `url_generation` bump or full cache drop from another caller or process forces the next `load_existing_job_urls` down the full-scan path even when the poll merge itself spliced correctly.

## Metric

- **name** — static map: every `bump_url_generation` / `clear_existing_url_cache` caller vs whether it calls punch; plus live poll log sample after punch-skip deploy
- **baseline** — post-splice band **8.71–11.40s**; **`url-keys scanned` 5.30–8.56s** on rev bumps (`post-splice-merge-band`)
- **target** — one named primary cause (caller list or cross-process split) that explains ≥5s scans on warm merges with `relevant_new=0`
- **guardrail** — no autofill; `change: none`; no poll restart for sampling; health 200
- **repeat** — repo grep + Pi `grep url-keys logs/jobhunter-poll.log`; `md5sum scripts/dedup_listings.py` vs Mac

## Change

none

## Evidence

Verdict: **pass** (measure). Primary cause: **`url_generation` bumps on non–`apply_merge_writes` paths never call `punch_existing_url_cache_after_merge`; poll and web are separate processes**, so the poll child’s `_existing_url_cache` stays on an old generation until `load_existing_job_urls` full-scans. Secondary: **`load_existing_job_urls` rev match (lines 385–386) returns the cached set without a generation check** when stamp hit fails — safe only if every generation bump is paired with punch or a scan in-process.

Guardrail: health **200**; `change: none`; no restart.

## Results (immutable)

**Claim:** `2026-11-24T14:02-05:00` **open** → `2026-11-24T14:06-05:00` **closed** `cursor:worker`

**Deploy (verify only):** Pi `scripts/dedup_listings.py` md5 **d5cd828fdc4e20debd605aa72e4db163** matches Mac; `_URL_GEN_PUNCH_FP` present; health **200**. No rsync (punch-skip already live).

**Before (post–post-splice-merge-band baseline):** warm `done (total …)` **8.71–11.40s**; `url-keys scanned` **5.30–8.56s** on post-restart rev bumps.

**After (same live window extended + static audit):** scans still **5.30–9.35s** (e.g. 18:48–18:51 UTC); `relevant_new=0` merges still **8.71–11.40s**.

**`bump_url_generation` in `jobs_db.py` — punch wired?**

| Writer | Calls `bump_url_generation` | Calls `punch_existing_url_cache_after_merge` |
|--------|----------------------------|-----------------------------------------------|
| `apply_merge_writes` | yes (URL insert/edit/delete) | **yes** (only callsite in repo) |
| `upsert_jobs_batch` | yes (new/URL change) | no |
| `update_job_fields` | yes (URL columns) | no |
| `delete_job` / `delete_jobs_by_ids` | yes | no |
| `replace_all_jobs` / `apply_rmw_diff` | yes | no |
| `delete_jobs_not_in` | yes | no |

**Production callers without punch (poll-adjacent):**

- `scripts/write_discovered_jobs.py` → `apply_merge_writes` (poll merge path) — **punched**
- `dashboard/discovery_engine.py` → `upsert_jobs_batch` (web child)
- `scripts/jobs_lock.py` locked RMW → `apply_rmw_diff` (dashboard / API writes)

**`clear_existing_url_cache` (in-process only):** `dedup_listings.load_existing_job_urls` (revision race mid-scan), `punch_existing_url_cache_after_merge` (`invalidate=True`, fingerprint errors, empty punch with failed fp). Tests only otherwise.

**Process split:** `jobhunter/supervisor.py` runs **web** and **poll** as separate children (`ROLES = web, poll, worker`). Web URL writes bump `meta.url_generation` in SQLite; poll’s module-global `_existing_url_cache` is not updated until qualify runs `load_existing_job_urls`.

**Load decision tree (why scan fires after stamp+splice+punch in poll-only tests but not live):**

1. **Cold cache** (`_existing_url_cache is None`) → scan (first load after restart; expected once).
2. **`gen_now != cached[0]`** and **`rev_now != cached[1]`** → full scan (cross-process gen bump without punch is the live case).
3. **`gen_now is None`** → hash reuse or scan (`url-keys reused` lines with **~0.85–1.38s** are `_fingerprint_url_columns` on the legacy path, not generation stamp).
4. **Stamp hit** (`gen_now is not None` and `cached[0] == gen_now`) → silent return (**no log line**); poll logs therefore imply gen mismatch or cold cache, not a failed splice inside the same process.

**Pi live sample (post punch-skip):** `meta url_generation=16`, `revision=3512`. Last scans: `rev=3447..3470`, **5.57–9.35s**, between warm `relevant_new=0` merges **8.71–11.40s**.

**Named cause for lead:** warm merges still pay **5–9s `url-keys scanned`** because **URL-generation bumps from the web/dashboard path (and any non–`apply_merge_writes` script) do not punch the poll process cache**; stamp+splice+punch only cover the in-process merge writer. Next fix fork (not opened here): punch or generation-notify on `upsert_jobs_batch` / `apply_rmw_diff`, or generation-only fast path that does not require in-process punch.

## Addendum