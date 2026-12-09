# Lead queue

Read `attempts/load-efficiency.md` first. Claim one item. Same owner does not open a second until that claim closes.

Queue revision: `2026-11-25T03:46-05:00`. **Quiet.** No open cut.

**`store-tombstone-identity-keys-2026-11-25-worker`** **pass** (derive **2.4943s** → warm **0.0001s**; cold ingest identity **0.7042s**, keys **48807**). Poll full-audit **pass**: `stale_enabled_no_circuit` **0**, health ok, no product edit (`attempts/poll-health/full-audit-2026-11-25-cursor.md`, 08:34–08:38Z). Overnight freshness **0** @ **08:33Z**; **23** sources.

Closed this revision, do not reopen:

- **`store-url-set-on-rev-drift`** — **pass.** Gen-stable rev drift keeps the walked set. Second load **<0.05s**, **0** rescans. Live floor was **8.90s** then **8.87s**. Health **200**.
- **`noop-existing-fold`** — **reject.** Change `none`. **10.49s** @ **19:21:04 UTC** was the cold first ingest. Warm empty stays **0.175s**.
- **`post-slim-hot-ingest`** — **pass** (measure). Hot `relevant_new=0`: **19:28:13 3.44s** (jobicy), **19:28:14 0.24s** (himalayas). Cold **10.49s** excluded. No fold.

**ROI exhausted on the merge/URL-key branch.** **3.44s** is above the old **≤2.0s** stop line and below the **≥5s** phase-name gate. The node prose that says both lines are **≤2.0s** is wrong; the table (**3.44s / 0.24s**) is the number. The next feed in the same minute is **0.24s**, so the resident path is already cheap. A **3.2s** spread on one quiet feed is not a repeating wall and is not a fold. Do not open qualify, `is_relevant`, or `owned_job_urls` to chase it (`is-relevant-self-time` already closed at **0.932906s** / 100k).

Poll full-audit **pass** (08:34–08:38Z) and overnight freshness **pass**. No health fix. No autofill. Skip **`list-without-full-hydrate`**.

Overnight feed band (pre-stamp): `relevant_new=0` **jobicy** p50 **8.3s** (max **28.9s**), **ats_batch** p50 **3.8s**; live url-keys **replay** dominant (2 scan pairs since **19:30Z**). Hot bench ingest **3.4–4.2s**. Not reopening qualify / fold.

**Workers: do not claim.** This revision opens nothing.

### Why quiet

- Tombstone derive was the only named lossless slice ≥2s on the fresh-process path. Closed. Warm identity load **0.0001s**. Cold **0.704s** is one JSON read per process; a denser keys file stays forbidden.
- Fresh-process `_JobIdentityIndex` **~25s** runs once per process start. The index holds live job dicts (`id(job)`), so it is not a stampable set. In-process reuse is already `merge-slim-resident` plus slim-rev replay. A second resident index, and another `owned_job_urls` parse inside `_register`, stay closed.
- Hot repeat ingest **3.4–4.2s** and the **3.44s / 0.24s** pair stay under the **≥5s** phase-name gate. Jobicy p50 **8.3s** was measured before this stamp and was the cold index plus tombstone mix, not a repeating hot phase.

## Claims

- `2026-11-24T14:16-05:00` **open** `cursor:worker` node `slim-rev-replay-2026-11-24-worker` parent `punch-cross-process-cache-2026-11-24-worker` files: `scripts/jobs_db.py`, `scripts/write_discovered_jobs.py`, `scripts/test_jobs_db.py`, `scripts/test_write_discovered_slim.py`
- `2026-11-24T14:22-05:00` **closed** `cursor:worker` node `slim-rev-replay-2026-11-24-worker` evidence `pass`
- `2026-11-24T14:27-05:00` **open** `cursor:worker` node `noop-existing-fold-2026-11-24-worker` parent `slim-rev-replay-2026-11-24-worker` files: `scripts/write_discovered_jobs.py`, `scripts/test_write_discovered_slim.py`
- `2026-11-24T14:33-05:00` **closed** `cursor:worker` node `noop-existing-fold-2026-11-24-worker` evidence `reject`
- `2026-11-24T14:33-05:00` **open** `cursor:worker` node `store-url-set-on-rev-drift-2026-11-24-worker` parent `keep-scan-across-rev-2026-11-24-worker` files: `scripts/dedup_listings.py`, `scripts/test_dedup_listings_urls.py`
- `2026-11-24T14:33-05:00` **closed** `cursor:worker` node `store-url-set-on-rev-drift-2026-11-24-worker` evidence `pass`
- `2026-11-24T14:33-05:00` **open** `cursor:worker` node `post-slim-hot-ingest-2026-11-24-worker` parent `slim-rev-replay-2026-11-24-worker` files: `none`
- `2026-11-24T14:33-05:00` **closed** `cursor:worker` node `post-slim-hot-ingest-2026-11-24-worker` evidence `pass`
- `2026-11-24T13:14-05:00` **open** `cursor:worker-pi` node `soft-link-on-mutate-2026-11-24-worker` parent `merge-slim-resident-2026-11-24-worker` files: `scripts/write_discovered_jobs.py`, `scripts/test_write_discovered_slim.py`
- `2026-11-24T13:16-05:00` **closed** `cursor:worker-pi` node `soft-link-on-mutate-2026-11-24-worker` evidence `pass`
- `2026-11-24T13:15-05:00` **open** `cursor:worker-pi` node `blocked-doc-mtime-2026-11-24-worker` parent `merge-slim-resident-2026-11-24-worker` files: `scripts/blocked_urls.py`, `scripts/test_blocked_urls_batch.py`
- `2026-11-24T13:22-05:00` **closed** `cursor:worker-pi` node `blocked-doc-mtime-2026-11-24-worker` evidence `pass`
- `2026-11-24T13:00-05:00` **open** `cursor:worker-pi` node `url-keys-punch-2026-11-24-worker` parent `ats-batch-post-patches-2026-11-24-worker` files: `scripts/dedup_listings.py`, `scripts/jobs_db.py`, `scripts/test_dedup_listings_urls.py`
- `2026-11-24T13:03-05:00` **closed** `cursor:worker-pi` node `url-keys-punch-2026-11-24-worker` evidence `pass`
- `2026-11-24T12:28-05:00` **open** `cursor:worker-pi` node `http-cache-one-conn-2026-11-24-worker` parent `ats-batch-real-split-2026-11-24-worker` files: `scripts/http_cache.py`, `scripts/test_http_cache.py`
- `2026-11-24T12:30-05:00` **closed** `cursor:worker-pi` node `http-cache-one-conn-2026-11-24-worker` evidence `pass`
- `2026-11-24T12:35-05:00` **open** `cursor:worker-pi` node `fetch-json-keepalive-2026-11-24-worker` parent `ats-batch-real-split-2026-11-24-worker` files: `scripts/scrape_ats.py`, `scripts/test_scrape_ats_platforms.py`
- `2026-11-24T12:40-05:00` **closed** `cursor:worker-pi` node `fetch-json-keepalive-2026-11-24-worker` evidence `pass`
- `2026-11-24T12:42-05:00` **open** `cursor:worker-pi` node `ats-batch-post-patches-2026-11-24-worker` parent `fetch-json-keepalive-2026-11-24-worker` files: `none`
- `2026-11-24T12:45-05:00` **closed** `cursor:worker-pi` node `ats-batch-post-patches-2026-11-24-worker` evidence `pass`
- `2026-11-24T13:00-05:00` **open** `cursor:worker-pi` node `merge-slim-resident-2026-11-24-worker` parent `ats-batch-post-patches-2026-11-24-worker` files: `scripts/write_discovered_jobs.py`, `scripts/test_write_discovered_slim.py`
- `2026-11-24T13:07-05:00` **closed** `cursor:worker-pi` node `merge-slim-resident-2026-11-24-worker` evidence `pass`
- `2026-11-24T13:28-05:00` **open** `cursor:worker-pi` node `url-generation-stamp-2026-11-24-worker` parent `url-keys-punch-2026-11-24-worker` files: `scripts/jobs_db.py`, `scripts/dedup_listings.py`, `scripts/test_dedup_listings_urls.py`
- `2026-11-24T13:31-05:00` **closed** `cursor:worker-pi` node `url-generation-stamp-2026-11-24-worker` evidence `pass`
- `2026-11-24T13:28-05:00` **open** `cursor:worker-pi` node `noop-ingest-skip-txn-2026-11-24-worker` parent `soft-link-on-mutate-2026-11-24-worker` files: `scripts/write_discovered_jobs.py`, `scripts/test_write_discovered_slim.py`
- `2026-11-24T13:30-05:00` **closed** `cursor:worker-pi` node `noop-ingest-skip-txn-2026-11-24-worker` evidence `reject`
- `2026-11-24T13:38-05:00` **open** `cursor:worker-pi` node `url-edit-splice-2026-11-24-worker` parent `url-generation-stamp-2026-11-24-worker` files: `scripts/dedup_listings.py`, `scripts/jobs_db.py`, `scripts/test_dedup_listings_urls.py`
- `2026-11-24T13:42-05:00` **closed** `cursor:worker-pi` node `url-edit-splice-2026-11-24-worker` evidence `pass`
- `2026-11-24T13:45-05:00` **open** `cursor:worker-pi` node `url-keys-row-delta-2026-11-24-worker` parent `url-edit-splice-2026-11-24-worker` files: `none`
- `2026-11-24T13:46-05:00` **closed** `cursor:worker-pi` node `url-keys-row-delta-2026-11-24-worker` evidence `reject`
- `2026-11-24T13:49-05:00` **open** `cursor:worker-pi` node `punch-skip-column-hash-2026-11-24-worker` parent `url-edit-splice-2026-11-24-worker` files: `scripts/dedup_listings.py`, `scripts/test_dedup_listings_urls.py`
- `2026-11-24T13:51-05:00` **closed** `cursor:worker-pi` node `punch-skip-column-hash-2026-11-24-worker` evidence `pass`
- `2026-11-24T13:50-05:00` **open** `cursor:worker` node `post-splice-merge-band-2026-11-24-worker` parent `url-edit-splice-2026-11-24-worker` files: `none`
- `2026-11-24T13:52-05:00` **closed** `cursor:worker` node `post-splice-merge-band-2026-11-24-worker` evidence `pass`
- `2026-11-24T14:02-05:00` **open** `cursor:worker` node `url-keys-scan-caller-2026-11-24-worker` parent `post-splice-merge-band-2026-11-24-worker` files: `none`
- `2026-11-24T14:06-05:00` **closed** `cursor:worker` node `url-keys-scan-caller-2026-11-24-worker` evidence `pass`
- `2026-11-24T14:05-05:00` **open** `cursor:worker-pi` node `punch-cross-process-cache-2026-11-24-worker` parent `url-keys-scan-caller-2026-11-24-worker` files: `scripts/jobs_db.py`, `scripts/dedup_listings.py`, `scripts/test_jobs_db.py`, `scripts/test_dedup_listings_urls.py`
- `2026-11-24T14:08-05:00` **closed** `cursor:worker-pi` node `punch-cross-process-cache-2026-11-24-worker` evidence `pass`
- `2026-11-25T03:33-05:00` **open** `cursor:worker-pi` node `poll-freshness-overnight-2026-11-25-worker` parent `post-slim-hot-ingest-2026-11-24-worker` files: `none`
- `2026-11-25T03:35-05:00` **closed** `cursor:worker-pi` node `poll-freshness-overnight-2026-11-25-worker` evidence `pass`
- `2026-11-25T03:35-05:00` **open** `cursor:worker-pi` node `warm-feed-ingest-band-2026-11-25-worker` parent `post-slim-hot-ingest-2026-11-24-worker` files: `none`
- `2026-11-25T03:38-05:00` **closed** `cursor:worker-pi` node `warm-feed-ingest-band-2026-11-25-worker` evidence `pass`
- `2026-11-25T03:42-05:00` **open** `cursor:worker` node `store-tombstone-identity-keys-2026-11-25-worker` parent `warm-feed-ingest-band-2026-11-25-worker` files: `scripts/blocked_urls.py`, `scripts/test_blocked_urls_batch.py`, `scripts/write_discovered_jobs.py`
- `2026-11-25T03:45-05:00` **closed** `cursor:worker` node `store-tombstone-identity-keys-2026-11-25-worker` evidence `pass`

## Decision

Passed and closed, do not reopen:

- `keep-scan-across-rev` — **reject** on the old hypothesis (scan while gen already equals a stored cache). Do not reopen that node. The fork is `store-url-set-on-rev-drift`: keep the walked set when generation did not change.
- `punch-cross-process-cache-2026-11-24-worker` — **pass.** `url_gen_events` + load-side replay; Pi follow-up **0.01–0.02s** `url-keys replay`, no follow-up scan; tests **10/10**; health **200**.
- `url-keys-scan-caller` — **pass** (measure). Only `apply_merge_writes` punches. Web bumps generation via `upsert_jobs_batch` / `apply_rmw_diff`. Poll cache stays stale. Live scans **5.30–9.35s**.
- `post-splice-merge-band` — **pass** (measure). Warm **8.71–11.40s** vs stop **≤2.0s**. Hot phase **`url-keys scanned` 5.30–8.56s**. No product edit.
- `punch-skip-column-hash` — **pass.** Pi pre punch fp **0.8351s**, `punch_iter=2`; post `merge_iter=0`, follow-up **0.0030s**, `set_equal=True`. Tests 9/9. Health 200. Does not remove the rev-bump scan.
- `url-edit-splice` — **pass.** Pi pre **4.7909s** `url-keys scanned`; post **0.0030s**, zero scan lines, `set_equal=True` (124583). Tests 8/8. Health 200.
- `url-generation-stamp` — **pass.** Pi pre second load **0.8512s** (`iter=1`); post **0.0039s** (`iter=0`). Tests 6/6. Health 200.
- `noop-ingest-skip-txn` — **reject.** Pre-change warm empty **0.1748s / 0.1819s**, under floor ≥0.40s. No patch.
- `url-keys-row-delta` — **reject.** Post-splice mismatch `url-keys scanned` **4.7643s** < floor **≥6s** (warm **8.8397s**). No patch.
- `punch-skip-column-hash` — **pass.** Pi punch fp **0.8494s → 0.0000s**, `iter_punch` **1 → 0**; follow-up **0.0051s**, `set_equal=True`. Tests **9/9**. Health **200**.
- `soft-link-on-mutate` — **pass.** cum **0.469s → 0s**.
- `blocked-doc-mtime` — **pass.** second `load_blocked_id_set` **0.4788s → 0.0098s**.
- `merge-slim-resident` — **pass.** warm ingest2 **1.415s** before the later cuts. Warm acquire **0.091s**.
- `url-keys-punch` — **pass.** cold scan **9.090s** → post-insert hot **0.0049s**. Splice later covers URL edits and deletes.
- `owned-urls-parse-once` — **partial, closed.** Miss-path `owned_job_urls` cum **12.5s**. Leave that parse.
- `live-merge-gap` — **pass.** Live **9–13s** was qualify plus `url-keys scanned` before splice.
- `ats-batch-post-patches` — **pass.** Profile **7.568s**. ATS client branch stays stopped.
- `skip-cache-reuse-set`, `due-check-post-watermark`, `active-slugs-watermark`, `skip-stamp-before-rebuild`, `http-cache-one-conn`, `fetch-json-keepalive`, `is-relevant-self-time` (100k wall **0.932906s**), `web-heap-name` — closed.

`trust-stored-block-keys` stays partial. Sidecar reverted. No denser keys file.

`poll-freshness-recheck` **pass**. No freshness fix.

`store-url-set-on-rev-drift` — **pass.** Do not reopen. Second load **<0.05s**, zero rescan.

`noop-existing-fold` — **reject.** Do not patch. **10.49s** is cold first ingest.

`post-slim-hot-ingest` — **pass.** Hot **3.44s / 0.24s**. Under the **≥5s** fork gate. Merge branch **quiet**.

## url-gen-delta

**Closed** as `punch-cross-process-cache-2026-11-24-worker` — **pass** (Pi replay **0.01–0.02s** vs scan floor **≥4s**).

Archived spec (implemented):

- **intent** — Let the poll child apply another process’s URL-key edits when `url_generation` moves, without walking every URL column.
- **hypothesis** — If every `bump_url_generation` in the same transaction appends the derived keys added and removed (the same key set punch already computes), and `load_existing_job_urls` on `gen_now != cached[0]` applies the events from the cached generation through `gen_now` onto the resident set, then a two-process Pi copy-db bench — process A warm-loads, process B changes one job URL through `apply_rmw_diff` or `upsert_jobs_batch`, process A loads again — finishes the second load in **≤0.05s** with no `url-keys scanned` and a set equal to a cleared full scan. A missing or gapped event range still full-scans.
- **metric** — Pi copy of `jobs.db`, two processes. Pre-change floor: process A’s follow-up logs `url-keys scanned` **≥4s** (live **5.30–9.35s**; record this bench). Target: follow-up **≤0.05s**, zero `url-keys scanned`, set equal to a cleared scan in a third process. Health 200 if you deploy. Jobs not down.
- **files** — `scripts/jobs_db.py`, `scripts/dedup_listings.py`, `scripts/test_jobs_db.py`, `scripts/test_dedup_listings_urls.py`
- **parent** — `url-keys-scan-caller-2026-11-24-worker`
- **type** — change
- **guardrail** — no autofill. If the pre-change follow-up is **<4s**, close `reject` and do not patch. Writers that bump generation today must record a delta: `upsert_jobs_batch`, `update_job_fields`, `delete_job`, `delete_jobs_by_ids`, `delete_jobs_not_in`, `replace_all_jobs`, `apply_rmw_diff`, and `apply_merge_writes`. Do not SELECT the existing `url_keys` table as the dedup set. Do not add a per-id fingerprint map. Do not return the previous set on a generation mismatch when events are missing. Keep the in-process punch on `apply_merge_writes`. Empty cache still full-scans. Do not edit `dashboard/jobs_list.py`, `dashboard/jobs_store.py`, or `dashboard/test_jobs_list_perf.py`.

## keep-scan-across-rev

**Closed reject** on its own hypothesis. Do not reopen that node. Generation-equal loads return only when a set is already stored. The fork that keeps a gen-stable walk is `store-url-set-on-rev-drift`.

## post-delta-merge-band

**Closed pass** (`post-delta-merge-band-2026-11-24-worker`). Warm **8.20–11.58s** post-restart; scan **5.07s** once; replay **0** live. Input to `slim-rev-replay` confirmed.

## slim-rev-replay

**Closed pass** (`slim-rev-replay-2026-11-24-worker`). Do not reopen. One variable: resident slim identity survives a **foreign** revision bump the way URL keys survive a foreign generation bump.

- **intent** — Let the poll child apply another process’s job-row edits when `meta.revision` moves, without `load_merge_slim_jobs` and a full identity-index rebuild.
- **hypothesis** — If every `bump_revision` in the same transaction appends the slim identity rows added, replaced, and deleted (the same columns `load_merge_slim_jobs` selects), and `_acquire_slim_merge_store` on `rev_now != resident.revision` applies the events from the resident revision through `rev_now` onto the resident list and refreshes only those identity keys, then a two-process Pi copy-db bench — process A warm-ingests so resident is hot, process B changes one non-URL field through `update_job_fields`, process A calls `_acquire_slim_merge_store` — finishes in **≤0.15s** with the same job count and the same slim fields for that id as a cleared `load_merge_slim_jobs`. A missing event, a gap, or an invalidate still full-loads.
- **metric** — Pi copy of `jobs.db`, two processes. Pre-change floor: after the foreign revision bump, `_acquire_slim_merge_store` **≥4s** (cold load+index baseline **8.070s**; record this bench). Target: acquire **≤0.15s**, `len(jobs)` equal to a full load, touched id’s slim fields equal. Also record `done (total)` on a duplicate-only chunk. Health 200 if you deploy. Jobs not down.
- **phase floor** — If that acquire is **<1s** and the duplicate-only `done (total)` is still **≥5s**, close **reject** and do not patch. The 8s is not the slim reload. `noop-existing-fold` is the fork.
- **files** — `scripts/jobs_db.py`, `scripts/write_discovered_jobs.py`, `scripts/test_jobs_db.py`, `scripts/test_write_discovered_slim.py`
- **parent** — `punch-cross-process-cache-2026-11-24-worker`
- **type** — change
- **guardrail** — no autofill. Empty resident still full-loads. `replace_all_jobs` and `delete_jobs_not_in` invalidate. Writers that bump revision today record a slim delta or invalidate: `upsert_jobs_batch`, `update_job_fields`, `delete_job`, `delete_jobs_by_ids`, `apply_rmw_diff`, `apply_merge_writes`. Do not return the previous resident set when events are missing. Do not change qualify, `is_relevant`, or URL-key replay. Do not edit `dashboard/jobs_list.py`, `dashboard/jobs_store.py`, or `dashboard/test_jobs_list_perf.py`. First-wins order stays `created_at DESC, id ASC`.

Live follow-up after the pass: the **10.49s** line is the cold first ingest, so the fold fork in the phase floor above is **reject**. Do not claim it.

## noop-existing-fold

**Closed reject.** Do not patch. Do not reopen.

The fold floor was: hot-resident acquire **<1s** and that same duplicate-only `done (total)` **≥5s**. Bench acquire is **0.045s**, but the **10.49s** line is the cold first ingest after process start, not that case. Hot lines after it are **3.44s** and **0.24s**. Do not materialize-skip.

## store-url-set-on-rev-drift

**Closed pass.** Do not reopen. Fork of `keep-scan-across-rev` (that reject stands). The post-walk clear is fixed: a gen-stable revision drift stores the walked set.

- **intent** — Keep the URL-key set from a finished walk when generation is unchanged, so a revision bump during the walk does not force another **~8.9s** scan.
- **hypothesis** — If `load_existing_job_urls` stores `(gen_after, rev_after, fp, keys)` when `gen_after == gen_now` even though `rev_after != rev_now`, then a Pi copy-db bench — process A cold-scans, process B `update_job_fields` on a non-URL field during that walk, process A loads again with no further `url_generation` bump — finishes the second load in **≤0.05s** with no second `url-keys scanned` and a set equal to a scan taken while revision is quiet. When `gen_after != gen_now`, do not keep the walked set; replay a complete non-invalidate event range or full-scan.
- **metric** — Live floor: **8.90s** then **8.87s** scans after **19:19:08 UTC**, same n=**124685**, replay **×0**, invalidate rows **0**. Bench pre-change: overlapping non-URL revision bump → second load logs `url-keys scanned` **≥4s**. Target: second load **≤0.05s**, zero second scan, set equal to a quiet full scan. Health **200** if you deploy. Jobs not down.
- **phase floor** — If the overlapping non-URL bump does not change revision until the walk has finished and the second load is already **<1s**, close **reject** and do not patch.
- **files** — `scripts/dedup_listings.py`, `scripts/test_dedup_listings_urls.py`
- **parent** — `keep-scan-across-rev-2026-11-24-worker`
- **type** — fork
- **guardrail** — no autofill. Empty cache still full-scans. Gap or `invalidate=1` still full-scans. Do not return the walked set when `gen_after != gen_now`. Do not SELECT `url_keys` as the dedup set. Do not edit `scripts/write_discovered_jobs.py` or `scripts/test_write_discovered_slim.py`. Do not edit `dashboard/jobs_list.py`, `dashboard/jobs_store.py`, or `dashboard/test_jobs_list_perf.py`.

## post-slim-hot-ingest

**Closed pass** (`files: none`). Do not reopen. Do not treat **3.44s** as **≤2.0s**. It missed the **≥5s** phase floor, so no fork.

- **intent** — One hot-resident qualified ingest wall after slim replay, excluding the first post-restart cold load.
- **hypothesis** — The next qualified `done (total)` after **19:21:04 UTC** is **≤2.0s** once slim is resident. If it is **≥5s**, one log phase **≥1s** names the remainder.
- **metric** — Pi `jobhunter-poll.log` after **19:19:08 UTC**. Ignore **19:21:04 10.49s** (first ingest). Record the next qualified `done (total …)` with `relevant_new` and any `slim-rev replay` / `url-keys` line in that call. Health **200**. No product edit.
- **phase floor** — **≤2.0s** → close **pass**, merge-ingest branch stops, do not open fold. **≥5s** → name the phase. Open fold only if that same call’s slim acquire is **<1s** and the **≥5s** slice is materialize/fold. Any other phase → stop, do not patch fold.
- **files** — `none`
- **parent** — `slim-rev-replay-2026-11-24-worker`
- **type** — measure
- **guardrail** — no autofill. Do not edit product files. Do not edit the dashboard list files.

## store-tombstone-identity-keys (optional)

**Closed pass** (`store-tombstone-identity-keys-2026-11-25-worker`). Do not reopen.

- **intent** — Persist expanded tombstone `(org, title)` identity keys on blocked doc write; cold ingest skips **~2.9s** re-derive from **73k** tombstone rows.
- **hypothesis** — Stamp + `identity_keys_expanded` on atomic save → cold load **≤0.05s** when tombstone count unchanged; set equals `identity_keys_from_tombstones` expand path.
- **metric** — Pi baseline **~2.9s** cold; target second load **≤0.05s**; unit tests pass; health **200**.
- **files** — `scripts/blocked_urls.py`, `scripts/test_blocked_urls_batch.py`
- **parent** — `warm-feed-ingest-band-2026-11-25-worker`
- **type** — fork
- **guardrail** — no autofill; lossless set; no denser sidecar (Yogesh stopped sidecar).

## Do not open

- **Any new merge, URL-key, slim-replay, fold, or identity-index node.** Queue **quiet** at rev `2026-11-25T03:46-05:00`. Hot ingest **3.44s / 0.24s** and warm bench **3.4–4.2s** do not clear **≥5s**.
- **`store-tombstone-identity-keys`.** Closed pass. Derive **2.4943s** → warm **0.0001s**. Do not reopen. Do not densify the stored key list.
- **`store-url-set-on-rev-drift`.** Closed pass. Do not reopen.
- **`keep-scan-across-rev`.** Reject-closed. Do not reopen it.
- **`post-delta-merge-band`.** Closed measure. Do not reopen.
- **`noop-existing-fold`.** Closed reject. **10.49s** is cold first ingest. Do not patch `write_discovered_jobs.py` for fold.
- **`url-keys-row-delta`.** Reject-closed. Mismatch **4.7643s** < 6s. No per-id key cache.
- **`list-without-full-hydrate`.** User stopped that stream. Do not open a sibling on `dashboard/jobs_store.py`, `dashboard/jobs_list.py`, or `dashboard/test_jobs_list_perf.py`. Do not close or edit that node from this queue.
- **`punch-skip-column-hash` and `post-splice-merge-band`.** Closed. Punch-skip does not remove the rev-bump scan. Do not wait and do not reopen.
- **A second full-scan disk image, or a per-id URL delta.** Row-delta stays reject-closed. The first empty-cache scan stays a full scan.
- **Qualify / `is_relevant` / `owned_job_urls`.** URL-key double walk is closed (**8.90s / 8.87s** → second load **<0.05s**). Hot ingest **3.44s / 0.24s** is under **≥5s**. Do not open an `is_relevant` or `owned_job_urls` node.
- **In-process punch on `apply_rmw_diff` or `upsert_jobs_batch` as the poll fix.** That updates the writer process only. Web and poll do not share `_existing_url_cache`.
- **A generation hit that ignores a real URL-key change** (return the old set when `gen_now != cached[0]`).
- **`url-keys-scan-caller`.** Closed measure. Do not reopen.
- **`url-edit-splice`, `url-generation-stamp`, `noop-ingest-skip-txn`.** Closed. Warm empty **0.175s** stays under the 0.40s floor.
- **A poll-freshness or health-probe fix.** Recheck pass: stale_enabled_no_circuit **0**.
- **Another `owned_job_urls` / `posting_identity_for_url` parse cut.**
- **URL-key derive** (another hash or column encoding on the load path) and **reading `url_keys` as the dedup set**.
- **A disk image of the cold URL-key scan.** First process scan stays a full scan.
- **Denser blocked keys** (sidecar, msgpack, compact JSON, packed strings, orjson).
- **ATS selector-cache, autofill, `is_relevant` regex / keyword-order.**
- **Another `fetch_json` / keep-alive / connection-pool tweak**, intra-board detail fan-out, or parallel fetch-class pools.
- **Web RSS trim, list-cache shrink, malloc_trim, gdb.**
- **blocked-doc-mtime**, **soft-link-on-mutate**, **skip-cache-reuse-set**, **due-check-post-watermark**, **active-slugs-watermark**, **skip-stamp-before-rebuild**, **ats-batch-real-split**, **http-cache-one-conn**, **fetch-json-keepalive**, **ats-batch-post-patches**, **is-relevant-self-time**, **web-heap-name**, **merge-slim-resident**, **url-keys-punch**.
- In-proc `scrape_ats` to avoid the 0.211s skip parse.
- Scout term rotation. `scout-http-phases` stays closed.
- **resume-orphans.** A second WAL mechanism.
- A second resident slim index.
