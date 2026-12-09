# seen-eye-2026-12-07-cursor-grok47

- **owner** — cursor:grok47
- **status** — closed
- **parent** — new-banner-2026-12-07-cursor-grok47 (`attempts/portal-filters-tags-2026-12-07/new-banner-2026-12-07-cursor-grok47.md`)
- **type** — change
- **files** — `dashboard/user_job_notes.py`, `dashboard/http_user_extras.py`, `dashboard/http_portal.py`, `dashboard/static/portal.js`, `dashboard/static/portal.css`, `dashboard/static/portal.html`, `dashboard/static/portal_extras.js`, `dashboard/test_portal_extras.js`, `dashboard/test_portal_seen.py` (new)
- **since** — 2026-12-07T06:45-05:00

## Intent

Yogesh: "jobs should have a seen as an eye symbol in green."

**Assumption:** a job that the signed-in user has already opened in the portal shows a small green eye icon in its row in the left list. The icon has no text label and no pill or tag background, so seen rows are distinguishable from unseen ones. "Opened" means the job's detail was shown (a click, keyboard selection, or a deep link `/portal?job=<id>`), not that the row was scrolled past or listed.

## Preflight (existing state)

- **The store already exists.** `user_hidden_jobs(user_id, job_id, kind IN ('seen','dismissed'))` lives in `dashboard/user_job_notes.py`. It is per user (`user_id` from the portal session) and travels in `GET /api/u/extras` (the bundle, up to 5000 rows). The "Hide opened" pref (`hide_seen`) reads it.
- **The current writer** is `portal_extras.js` `markSeen(id)`, called from `paintDetail`. It sends one immediate `POST /api/u/extras/hidden {kind:'seen'}` per opened job, with no dwell and no batching. The bundle arrives after first paint (extras load on idle), so icons drawn from it alone would pop in late.
- **Decision.** Reuse `user_hidden_jobs` with kind 'seen' (no new table) and keep `dismissed`-wins semantics. Add:
  1. `seen_ids()` and `mark_seen()` (batch) in `user_job_notes.py`;
  2. `POST /api/u/extras/seen {ids:[…]}` (same auth and scoping as hidden: `get_portal_user` session, origin check by the existing `/api/u/*` POST gate);
  3. `seen` ids (newest first, cap 2000) on the `/api/u/auth/me` and login user payloads, with a digest in the me ETag. First paint has the set, with no extra request and no flash.
  - The client keeps a `Set`. It merges bundle seen ids when the bundle lands, and keeps a localStorage mirror only as a fallback when the payload lacks `seen`.

## Dwell rule (decided)

- A job counts as opened when its detail stays the selected job for **1000 ms**.
- `renderDetail(job)` arms one timer per selection. Re-rendering the same job does not reset it, while selecting another job (or none) re-arms or clears it.
- A deep link counts the same way: the job is selected on load, then the 1 s dwell applies.
- Writes: newly marked ids queue up. At most one `POST /api/u/extras/seen` goes out per 2000 ms, carrying only the delta, capped at 100 ids per request. Nothing is sent when the queue is empty. Pending ids flush with `keepalive` on `pagehide` and before sign-out.

## Hypothesis

If the row HTML adds a green inline-SVG eye in `.row-trailing` for ids in a client `Set` seeded from the auth payload, and a 1 s dwell marks opened jobs, then the eye appears on exactly the opened rows without changing row geometry, persists across reload, sign-in and devices, stays per-user, and costs no extra load request and only batched writes:

- the opened row is patched in place (row cache invalidated for that id only, `__jhHtml` updated);
- marks are batched with a debounce;
- the eye is CSS `order` last in the column, so the time and `⋯` do not move.

## Metric

- **S1 load:** 0 `.row-seen` for a user with no seen rows.
- **S2 open A, dwell 1.2 s:** exactly 1 `.row-seen`, on A. A's row height and the position of its time and `⋯` are unchanged (Δ 0 px). CLS 0. Screenshot.
- **S3 reload, then sign-out/in:** A still has the eye on first paint, before the extras bundle.
- **S4 second dummy user:** 0 eyes.
- **S5 rapid arrow keys:** 6 jobs × 150 ms, then stop on the last one for 1.2 s. Only that last job is marked (and A from before).
- **S6 scroll the virtualized list** away and back: eyes are on the same ids (DOM ids ∩ seen set = eye ids).
- **S7 live-feed arrival, Show toggle, Clear all:** the eye id set is unchanged.
- **S8 deep link** `/portal?job=<id>`: eye present after 1.2 s, and after a reload.
- **S9 load requests:** count = baseline 12 (measured before the change on this fixture). Opening 3 jobs within 2 s produces ≤ 2 seen POSTs; no POST when nothing changed.
- **S10 CLS:** 0 for every mark. Load CLS ≤ baseline.
- **Themes:** screenshots in dark and light.
- **Suites:**
  - `node --check`; `test_portal_extras.js` (plus batching tests), `test_filter_drawer.js`, `test_jobs_map.js`, `test_list_search.js` (run only);
  - `pytest dashboard/test_portal*.py` plus the new `test_portal_seen.py` (store, endpoint 401, scoping, the me payload).
- **baseline** — measured in Results, "Measure", on fixture `/tmp/portal-seen`.
- **guardrail:**
  - never submit; fixture/dummy only (`seen1@example.test`, `seen2@example.test`); `list_search.js` untouched;
  - no new table (reuses `user_hidden_jobs`); `data/jobs.db` untouched;
  - deploy only changed files with sha256 match; one restart after a read-only quick_check because Python changes.

## Change

- **`user_job_notes.py`:**
  - `seen_ids()` returns kind 'seen' ids, newest first, capped at 2000.
  - `seen_digest()`.
  - `mark_seen()` takes a list, at most 100 ids. It validates with `clean_job_id`, dedupes, writes `INSERT … ON CONFLICT DO NOTHING` in one `_write` transaction, and does no write for an empty list.
  - No new table.
- **`http_user_extras.py`:** `POST /api/u/extras/seen {ids}`, using the same session and 401 path as hidden. The origin gate comes from `try_handle_post`.
- **`http_portal.py`:**
  - `_user_seen()`; `_user_payload(user, ui_filters, seen)` adds `seen` to the `/api/u/auth/me` and login payloads.
  - The me ETag gains `-s<digest>`, placed before `-f…` so the existing ETag-suffix test is unchanged.
- **`portal.js`:**
  - A seen module (`seenIds` Set, `restoreSeen`, `armSeenDwell`, `markJobSeen`, `mergeSeen`, `paintSeenIds`, `scheduleSeenFlush`, `flushSeen`, `clearSeenState`, `readSeenLocal` / `writeSeenLocal` fallback).
  - `jobRowHtml`: a seen flag in the cache key plus `.row-seen` in `.row-trailing`. `renderDetail` arms the dwell and appends `.id-seen` at the end of `.id-meta`.
  - `restoreSeen` runs at boot and sign-in before first paint. Sign-out flushes and then clears; `pagehide` and hidden visibility flush with `keepalive`.
  - Bridge: `isSeen`, `mergeSeen`. The extras stamp adds `seen=seen-eye-1`.
- **`portal_extras.js`:** `paintDetail` no longer POSTs `/api/u/extras/hidden {kind:'seen'}` per open. `noteSeen()` is a local-only model upsert for "Hide opened". `seenIdsOf()`, and the bundle seen ids merge via `bridge.mergeSeen`.
- **`portal.css`:**
  - `.row-trailing { position: relative }`.
  - `.row-seen` is absolute (top 34px, right 4.5px, 13×13, `color: var(--green)`), centred under the `⋯` slot, so it never moves the age, the `⋯` or the row.
  - `.id-seen` is inline 13px.
- **`portal.html`:** `seen=seen-eye-1` on the portal.css and portal.js stamps.
- **Tests:** `test_portal_seen.py` (new) and `test_portal_extras.js` (seen block).

## Evidence

pass. S1–S10 on target:
- eyes only on opened rows; 0 px geometry change; CLS 0 per mark;
- 13 load requests (same as baseline); 2 batched POSTs for 3 opens; 0 idle POSTs;
- per-user scoping holds.

Suites green, except app.js tests that were already failing. 7 files deployed with sha256 match; one restart after an ok `quick_check`.

## Results (immutable)

### Measure (before, `/tmp/portal-seen/before.json`, fixture `seen1@example.test`)

- **Load:** 13 `/api/` requests (12 GET + `POST /api/u/extras/visit`). This is the request-count baseline in this harness; the "12" in the brief counts GETs. Nothing is selected at load. Load CLS 0.001.
- **No eye anywhere.** `.row-seen` count is 0 in every scenario.
- **Writer:** each open sent one immediate `POST /api/u/extras/hidden {kind:'seen'}`.
  - 3 opens → 3 POSTs.
  - Rapid `j` ×6 at 150 ms → 6 POSTs, and all 6 jobs were marked.
  - A deep link was marked immediately.
- **Row geometry:** a selected row is +1 px (pre-existing selection border; job row h 97.48 → 98.48).
- **S7 CLS** over Show, region, Clear all, search and live: 0.050 (pre-existing filter and live re-layout).

### After (`/tmp/portal-seen/after.json`, run `measure_seen.py after`)

| scenario | result |
|---|---|
| S1 load | 0 eyes; 13 requests (= baseline); load CLS 0.0005 |
| S2 open A (`job-hf`) | 0 eyes at 300 ms; exactly `[job-hf]` after 1.3 s |
| S2 geometry, A selected, before → after mark | h 98.48 → 98.48; age [309.7,6] → same; ⋯ [304,18.8] → same; eye [308.5,40,13,13] |
| S2 eye | `aria-label`/`title` "Seen"; dark rgb(61,191,138), light rgb(20,101,44) (theme `--green`) |
| S2 CLS (click and mark), detail eye | 0 / 0; detail eye present, meta still 1 line |
| S9 batch: 3 opens with 1.1 s dwell | 2 POSTs `{"ids":["job-multi","job-kitchen"]}`, `{"ids":["job-0"]}`; CLS 0; idle 2.5 s → 0 POSTs |
| S5 rapid `j` ×6 at 150 ms | path job-1120…job-700; newly seen = `[job-700]` only; 1 POST |
| S6 virtualized scroll | deep row `job-7` marked; eyes = rendered ∩ seen at deep, top, and deep again (ok ×3) |
| S7 Show / Show all / region / Clear all / search / live arrival | eyes = rendered ∩ seen in all 6 states; the live row is present and has no eye |
| S3 reload | first frame with rows (before extras loaded) already shows all 6 eyes = expected; settled ok |
| S3 sign-out / in | eyes correct 300 ms after rows appear, and after 5 s |
| S4 second user (`seen2`) | 0 eyes; server `seen` = []; 13 requests |
| S8 deep link `/portal?job=job-777` | detail eye after the dwell; server has it; one seen POST. After reload: detail eye from the auth payload. The row is off-screen in the virtual list (the list does not scroll to deep links, pre-existing). |
| S9 load with seen rows | 13 requests; no seen POST on load; first frame has the eyes |
| S10 CLS per mark | 0 (S2 mark 0, S9 batch 0) |
| S7 CLS (filter sequence) | 0.041 (baseline 0.050, same sources: rows and `stat-open` re-layout from filtering, not the eye) |

- **First-run note.** The first after-run put the detail eye right after the company name, which logged a 0.0002 `#text` shift per mark. Moving it to the end of the one-line meta gave 0 (the run above).
- **Screenshots:** `/tmp/portal-seen/after-s2-dark.png`, `after-s2-light.png`, `after-s3-signin.png`, `after-s8-deeplink-light.png`.

### Suites

- `node --check` passes on portal.js and portal_extras.js.
- `test_portal_extras.js`: ok (plus the seen block). `test_filter_drawer.js`: pass 32. `test_jobs_map.js`: 80 checks. `test_list_search.js` (run only): pass 51.
- `pytest dashboard/test_portal*.py`: 70 passed (including the new `test_portal_seen.py`: store batching, dedupe and dismissed-wins; 400/401; per-user; me ETag 200 → 304; login payload).
- Other `dashboard/test_*.js` pass, except `test_jobs_paging.js`, `test_list_seen_label.js`, `test_list_tag_dedupe.js` and `test_source_filter_catalog.js`. All four were failing before this change and read `static/app.js` or other untouched files (undefined `hideClearanceFilter` / `jobShowsUnresolvedUrlBadge`).
- `list_search.js` untouched.

### Deploy

- **Pi baselines.**
  - portal.js `4d08be25…`, portal.html `95669197…`, portal_extras.js `3f70f185…` and portal.css `48789f68…` equal the recorded Mac baselines.
  - `user_job_notes.py` `1ac09dd4…`, `http_user_extras.py` `13639f67…` and `http_portal.py` `af153a63…`: the diff of each Pi copy against the Mac copy is exactly this node's additions.
- **Backup:** `/home/yoges/job-hunter-staging/backup-pre-seen-eye-2026-12-07/dashboard/` (3 .py plus 4 static files, hashes = baseline).
- **Deployed sha256, Mac = Pi:**
  - `user_job_notes.py` `82b50062…`, `http_user_extras.py` `28c1d13d…`, `http_portal.py` `4e7ad395…`
  - `static/portal.js` `eb761d8c…`, `static/portal.css` `8a03cdb9…`, `static/portal.html` `b39af865…`, `static/portal_extras.js` `fe99a385…`
  - `py_compile` ok on the Pi.
- **Restart:** read-only `PRAGMA quick_check` gave `data/jobs.db` ok and `data/user_portal.db` ok. Then one `systemctl --user restart jobhunter-prod`; active since 11:54:38 UTC; 0 traceback/error lines in the journal for the last 3 min.
- **Checks:**
  - /portal 200 with 2 `seen=seen-eye-1` stamps; served portal.js carries the extras stamp; served asset hashes match.
  - `/api/u/auth/me` 401; `POST /api/u/extras/seen` 401 without a cookie; `/api/stats` 200; `/api/system-health?fresh=1` integrity_ok True; Tailscale /portal 200.
- **Cleanup:** fixture server stopped. `data/portal_catalog_snap/r772904-*`, `r42-*` (pytest) and `data/jd_work_mode_cache.json` (job-NNN keys) moved to the trash.

## Addendum
