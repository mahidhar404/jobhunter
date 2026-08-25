# Discover + Cleanup Speed Ceiling Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Push Discover + Cleanup wall-clock to the safe maximum of this stack without deadlocks, HTTP pile-ups, 429 storms, SQLite lock storms, or dashboard UI freezes — including after registry grows to ~10k public slugs.

**Architecture:** Keep scrape parallelism where the network is the bottleneck (PRE_ATS batch, JSON ATS boards), keep sequential/paced paths where hosts rate-limit (Built In, Personio probes), and split **HOT daily Discover** (delta boards + no-guess + stamp-first Open) from **COLD coverage** (full/rotated registry). Cleanup becomes an idle-gated single-flight worker so it never contends with Discover or `/api/jobs` polls.

**Tech Stack:** `dashboard/server.py` (ThreadingHTTPServer), `scripts/scrape_ats.py` / `scrape_builtin.py` / `scout.py`, `write_discovered_jobs.py`, SQLite WAL (`jobs_db` + `jobs_lock`), `discovery_complete.py`, `resolve_apply_urls.py`.

## Global Constraints

- Never submit applications; no autofill work in this plan.
- Never solve CAPTCHA; never scrape Workday/iCIMS.
- Do **not** “just parallelize everything” — Built In and Personio probes have measured 429 cliffs.
- Do **not** enable `JOBHUNTER_DISCOVERY_INCREMENTAL_MERGE` for speed (more lock contention).
- Prefer short SQLite write windows (pattern from `ae10d56`); never hold write lock across network/JD Playwright.
- HOT Discover must stay fast after ~10k registry rows; COLD absorbs directory coverage.
- Dummy/fixture only for any fill-adjacent smoke; this plan is Discover/Cleanup only.

---

## Baseline (measured 2026-08-25, `cursor/jobs-sqlite`)

| Signal | Value |
|--------|-------|
| Jobs store | SQLite WAL `data/jobs.db` (~8885 jobs, rev ~6720) |
| Registry | **1578** slugs across platforms (`ats_companies.json`) |
| ATS workers | default **10** (`SCRAPE_ATS_FETCH_WORKERS`, hard max 32) |
| Greenhouse 346 boards | **~131s** wall |
| Ashby ~469 | **~101s** |
| Lever ~165 | **~125s** |
| JazzHR ~115 (HTML) | **~133s** |
| Built In | **~258s** sequential (`FETCH_DELAY_S=1.2`) |
| Guess phase | still on (80 guesses / 180s) — already spraying **Personio/Workable 429s** |
| Write prep | default **12** workers (max 16); lock only after prep |
| Completion | `backfill_jd` ‖ `resolve` (91612b1); serial via env |
| Last Discover | **failed / merge incomplete** (+1084, 12 listings not ingested) — speed work must not hide merge reliability |
| HOT mode | **code exists** (`JOBHUNTER_ATS_FETCH_MODE=hot`) but **default full**; dashboard still passes `--max-guesses 80` |

**10k extrapolation (full fetch, no HOT):** ~6× boards → ATS phase alone ~10–40+ min depending on platform mix (JazzHR/Bamboo HTML dominates). Daily Discover cannot fetch the full directory.

---

## 1. Hard limits — what “hanging” looks like + caps that prevent it

| Failure mode | What it looks like | Cap / invariant |
|--------------|--------------------|-----------------|
| **GIL / ThreadingHTTPServer** | Yellow status bar frozen; `/api/status` or `/api/jobs` multi-second; UI “dead” while scrapes run | Keep request handlers stamp-only + cached; never parse JD / full `load_all` on poll path; heavy work in child processes or bounded threads; prewarm list on boot (`_wait_jobs_list_boot`) |
| **SQLite write contention** | `database is locked`, pollers wait ≤`busy_timeout=60000`, overlapping RMW | One long writer at a time; mutate **outside** `BEGIN IMMEDIATE`; `apply_rmw_diff` short; never network under write lock; avoid concurrent `write_discovered` + tag sweep + resolve writes |
| **JSON flock fallback** | Entire Discover + Cleanup serialized on `jobs.json.lock` | Stay on SQLite for HOT; `JOBS_JSON_EXPORT` off during speed runs |
| **JobSpy child hang** | Scout term stuck forever | Already: process + `PER_CALL_TIMEOUT_S=90`; do not raise without soak; soft-fail → source `failed` for resume |
| **Built In 429 storm** | Adaptive delay → 8s cap; empty yield | **Concurrency = 1** for detail fetches forever; floor delay ≥1.0s; never raise workers |
| **Personio / guess probe storm** | Logs fill with Personio 429; guesses wasted | HOT: `--no-guess`; COLD guesses: keep `PERSONIO_PROBE_DELAY_S≥0.5`, `max-guesses≤80`, budget ≤180s; never cache 429 as `tried_and_failed` |
| **ATS worker overload** | Platform 429s, connection resets, GIL thrash from too many threads in one scraper | Global fetch workers **≤20** for JSON boards; HTML platforms (JazzHR/Bamboo detail) **≤6**; Personio known-slug fetch **≤4** |
| **Write JD Playwright pile-up** | Chrome/CfT spawn spam, keychain prompts, dashboard lag | Prep workers ≤16; Playwright **semaphore ≤2** inside prep; stamp-first path skips Playwright on HOT Open |
| **Cleanup vs Discover** | Cleanup sets `discovery.running`; Discover blocked; dual writers | Single-flight cleanup queue; idle-gated; never parallel with scrape; soft-fail if Discover starts |
| **Request pile-up** | Many `/api/jobs` rebuilds during write storms | Revision+ETag cache (`jobs_list.py`); If-None-Match; never `INCREMENTAL_MERGE` for “feel faster” |
| **Chrome keychain spam** | macOS Keychain dialogs while Scrapling/CfT/LinkedIn CDP overlap | Cap concurrent Chromium users: Built In scrapling only on 429/challenge; LinkedIn resolve CDP ≤2–3; no cleanup Playwright while Discover Built In runs |
| **PRE∥ATS without catch-up** | Miss same-run sibling boards | If `PARALLEL_ATS_WITH_PRE`, always run `_ats_seed_catchup_from_pre` |
| **Full 10k HOT** | Multi-hour Discover, incomplete merge | `JOBHUNTER_ATS_FETCH_MODE=hot` mandatory for daily; COLD separate |

---

## 2. Speed levers ranked

Each lever: **current → max safe → why not higher → expected wall-clock win** (order of magnitude on today’s machine; re-measure after HOT import).

| Rank | Lever | Current | Max safe | Why not higher | Expected win |
|------|-------|---------|----------|----------------|--------------|
| **1** | **HOT ATS fetch mode** (`JOBHUNTER_ATS_FETCH_MODE=hot`) | `full` (all ~1.6k; will be ~10k) | HOT daily; FULL only COLD | Fetching 10k boards daily blows timeout + merge | **Dominant** at 10k: hours → minutes (fetch ~baseline∪seeds only, ~1.5–3k boards worst case early, then shrink with rotate) |
| **2** | **`--no-guess` on HOT** | Dashboard always `--max-guesses 80` | HOT: 0 guesses; COLD: 80/180s | Guesses already 429 Personio/Workable; steal wall after fetch | **2–3 min** off ATS phase + fewer 429s (today’s guess tail ~30–90s + noise) |
| **3** | **PRE∥ATS** (`JOBHUNTER_DISCOVERY_PARALLEL_ATS_WITH_PRE=1`) | Off (ATS after PRE) | On for HOT when US-only | More CPU/net; need catch-up; India+US may overload | Overlap Built In+scout (~4–8 min) with ATS (~2–3 min) → **~2–5 min** wall save |
| **4** | **`SCRAPE_ATS_FETCH_WORKERS`** | 10 (max 32) | **16** JSON default; per-platform caps (see §5) | >20 → 429s + thread overhead; JazzHR HTML ≠ Greenhouse JSON | **~20–35%** ATS fetch time on GH/Ashby/Lever (~30–45s of ~130s) |
| **5** | **Stamp-first Open + defer JD Playwright** | Prep may Playwright under 12 workers before lock | HOT Open: ingest stamps / listing JD only; Playwright JD → Cleanup/backfill | Skipping JD quality too aggressively raises incomplete stamps | Merge/write phase **minutes → seconds** when listings lack full JD; Open usable immediately |
| **6** | **`WRITE_DISCOVERED_WORKERS`** | 12 (max 16) | **16** with Playwright sem ≤2 | >16 little gain (GIL + HTTP); Playwright storm | **10–25%** on JD-heavy merges only |
| **7** | **Phase-batch merge (keep default)** | On | Keep | Incremental merge is slower overall | Avoids multi-lock tax; reliability > perceived speed |
| **8** | **Parallel completion** (already default) | `backfill` ‖ `resolve` | Keep; serial only debug | Higher than 2 writers → lock storms | Already saving **serial sum**; don’t regress |
| **9** | **Scout `JOBHUNTER_SCOUT_RESULTS_PER_TERM`** | 60 | 40–60 HOT; 60–80 recall days | Higher → longer JobSpy + dedup noise | Lower to 40: **~1–3 min** scout; trade recall |
| **10** | **Built In pages/terms** | 15 pages/term, 12 terms, seq | Keep delay; maybe pin days=2–3 (already) | Parallel detail = 429 cliff (280/369 @ 4 workers) | Only win is **fewer URLs** via skip-urls + early-stop (already) — don’t “speed” via concurrency |
| **11** | **Cleanup idle worker** | Manual blocking `running=True` | Queue + idle gate (§4) | Background always-on fights Discover | Removes **human wait** + avoids dual-writer hangs; wall-clock of Discover unchanged |
| **12** | **COLD rotate / active-only** | N/A (full every run) | Nightly shard §5 | Fetching all 10k nightly still heavy | Keeps COLD ≤ ATS timeout (1800s/platform) without killing machine |

**Anti-levers (do not use for speed):** `INCREMENTAL_MERGE`, raising Built In concurrency, raising Personio probe rate, unbounded resolve `--limit 0`, `JOBS_JSON_EXPORT=1` during HOT, tagging while holding write lock over full JD reads.

---

## 3. Discover HOT profile (exact)

### Env (launch / shell before dashboard)

```bash
export JOBS_STORE=sqlite
export JOBHUNTER_ATS_FETCH_MODE=hot          # allowlist ∪ URL seeds only
export JOBHUNTER_DISCOVERY_PARALLEL_ATS_WITH_PRE=1
# leave JOBHUNTER_DISCOVERY_INCREMENTAL_MERGE unset/0
# leave JOBHUNTER_DISCOVERY_SERIAL_COMPLETION unset/0  # keep backfill ‖ resolve
export SCRAPE_ATS_FETCH_WORKERS=16           # JSON-heavy; see per-platform follow-up
export WRITE_DISCOVERED_WORKERS=16
export JOBHUNTER_SCOUT_RESULTS_PER_TERM=50   # 40=faster, 60=more recall
# Cleanup stays manual unless you want idle drain:
# export JOBHUNTER_DISCOVERY_AUTO_MAINTENANCE=0   # default
# Optional later: JOBHUNTER_CLEANUP_IDLE=1 (new flag from §4)
```

### Dashboard wiring gaps to close (code)

- [ ] `_ats_scrape_cmd`: when `ats_fetch_mode()=="hot"`, pass `--no-guess` (or `--max-guesses 0`) instead of `ATS_MAX_GUESSES=80`.
- [ ] Ensure child scrapers inherit `JOBHUNTER_ATS_FETCH_MODE` (already via `os.environ` on Popen — document in launch script).
- [ ] Before first HOT after slug import: run `import_public_ats_slugs` once so `logs/ats_hot_allowlist.json` snapshots baseline (file missing today).
- [ ] Stamp-first: HOT merge path sets `allow_playwright=False` in prep (or env `WRITE_DISCOVERED_STAMP_FIRST=1`); JD Playwright only in Cleanup/`backfill_missing_jds`.

### Source set (US HOT default)

**On:** indeed, linkedin, builtin, expresskaam, greenhouse, lever, ashby, recruitee, personio, smartrecruiters, workable, rippling, breezy, bamboohr, teamtailor, jazzhr, pinpoint, remoteok, remotive, jobicy, rss_feeds, adzuna_us (if keys).

**Off for HOT wall-clock:** India sources (`internshala`, `hirist`, `cutshort`, `adzuna`) unless explicitly needed — they add PRE_ATS width without helping US Open.

### Open UX

- Stamp-only `GET /api/jobs` (already law in `jobs_list.py`) — keep.
- After HOT merge, Open list must refresh via revision/ETag without waiting Cleanup.
- Yellow bar: scrape phases only; Cleanup uses separate quiet indicator (queued/running) so Discover doesn’t look “stuck completing” for idle drains.

---

## 4. Cleanup as non-blocking worker

### Current pain

`POST /api/discover/cleanup` → `_begin_cleanup()` sets **`discovery.running=True`** for the full pipeline (merge → dedup → backfill ‖ resolve → tag → prune). That blocks Discover, Resolve-links, and looks like a Discover hang. Tag sweep currently holds `locked_jobs_for_write` while reading JD text for every `discovered` job — long critical section risk.

### Target design

```
                 ┌─────────────────────────┐
  triggers ───►  │ cleanup_queue (depth 1) │ ───► single worker thread
                 └─────────────────────────┘
 triggers: popover Cleanup | optional idle timer | post-Discover enqueue(deferred)
```

**Queue rules**

| Rule | Value |
|------|-------|
| Depth | **1** (coalesce duplicate requests) |
| Single-flight | Only one cleanup pipeline |
| Idle gate | Start only if `not discovery.scrape_running` and no `protect_from_abort` write and `/api/jobs` cache build not in progress |
| Discover starts mid-cleanup | Soft-cancel at phase boundary; checkpoint completion flags; never kill mid-`apply_rmw_diff` |
| Concurrency ceilings | backfill: keep `limit=20` × `max_batches=5`; resolve reliable-only concurrency **≤20**; tag: chunked writes (N jobs per transaction); prune: rule-only (no HTTP) |
| Auto maintenance | Remain **off** by default; if on, interval ≥1800s and same idle gate |
| UI | `cleanup_only` status **without** owning Discover yellow “scrape” semantics; Discover button enabled when scrape idle even if cleanup queued |

### Implementation sketch (files)

- `dashboard/server.py`: `_cleanup_queue_state`, `_enqueue_cleanup(reason)`, `_cleanup_worker_loop`, idle predicate.
- `scripts/discovery_complete.py`: no change to phase order; caller becomes queue.
- Tag sweep: read JD outside lock → build patch list → short `locked_jobs_for_write` apply (same pattern as jobs RMW shorten).

### Checklist

- [ ] Queue + coalesce API.
- [ ] Idle gating + Discover preemption at phase boundaries.
- [ ] Chunk tag/prune writes.
- [ ] Post-Discover optional `enqueue(cleanup)` instead of inline blocking completion when `JOBHUNTER_DISCOVERY_ASYNC_CLEANUP=1` (opt-in; default keep inline completion for reliability until soak passes).

---

## 5. When registry is ~10k slugs

### Split tracks (already in TOOLS doctrine; enforce in ops)

| Track | Cadence | Fetch set | Guesses |
|-------|---------|-----------|---------|
| **HOT** | Daily Discover | `ats_hot_allowlist.json` ∪ URL-extracted seeds ∪ PRE∥ATS catch-up | **Off** |
| **COLD** | Nightly / continuous | Rotating shards of full `ats_companies.json` | On, budgeted |

### Delta / rotate / active-only

1. **Snapshot once** on import (`snapshot_hot_allowlist`) — required before HOT.
2. **Promote to HOT allowlist** when a board yields relevant hits or appears in PRE_ATS URLs (append-only JSON; atomic write).
3. **Demote / rotate COLD:** partition registry by `(platform, slug_hash % N)` into N daily shards so each COLD run ≤ ~1500–2000 boards (~ATS timeout headroom at workers=16).
4. **Active-only (COLD optimization):** maintain `logs/ats_board_activity.json` — last_success_at, last_relevant_count, last_http_status. Prefer boards with activity in 30d; probe quiet boards at lower rate.
5. **Optional etag/If-None-Match** (L size): Greenhouse/Ashby board GETs that support validators — skip parse when 304 (new code; measure before relying).
6. **Never** set HOT=`full` after import “just to be sure.”

### Per-platform worker caps (implement as dict in `scrape_ats.py`)

| Platform class | Safe workers |
|----------------|--------------|
| greenhouse, lever, ashby, smartrecruiters, workable widget JSON | 16–20 |
| rippling, breezy, pinpoint, recruitee, teamtailor | 12–16 |
| bamboohr / jazzhr (per-job HTML) | 4–6 |
| personio (known slugs) | 2–4 + existing probe delay for guesses |

---

## 6. 14-day speed implementation checklist

### S — Small (days 1–3): config + wiring, low risk

- [ ] Document HOT env in launch path / TOOLS (this plan + short TOOLS section).
- [ ] Snapshot `logs/ats_hot_allowlist.json` if missing (run import snapshot or copy current registry baseline **before** expanding to 10k).
- [ ] Dashboard: HOT → `--no-guess`; inherit `JOBHUNTER_ATS_FETCH_MODE`.
- [ ] Default bump only after one soak: `SCRAPE_ATS_FETCH_WORKERS` 10→12 **or** leave 10 and set 16 via HOT env only (prefer env-only).
- [ ] Fix today’s **merge incomplete** resume path before celebrating speed (12 listings stranded) — speed without ingest is false progress.
- [ ] US-only HOT source checklist in Discover popover defaults.

### M — Medium (days 4–8): architecture

- [ ] `WRITE_DISCOVERED_STAMP_FIRST=1` for HOT (no Playwright in prep).
- [ ] Playwright semaphore ≤2 when stamp-first off.
- [ ] Cleanup queue + idle gate + chunked tag writes.
- [ ] Enable `PARALLEL_ATS_WITH_PRE` in HOT profile; verify catch-up slug count >0 when PRE finds new boards.
- [ ] Per-platform ATS worker caps.
- [ ] COLD shard script/cron sketch (`scripts/ats_cold_shard_fetch.py` or env `JOBHUNTER_ATS_COLD_SHARD=i/N`).
- [ ] HOT allowlist promote-on-hit.

### L — Large (days 9–14): ceiling + proof

- [ ] Activity DB + active-only COLD prioritization.
- [ ] Optional board validators / 304 short-circuit for top platforms.
- [ ] Opt-in async cleanup after Discover (`JOBHUNTER_DISCOVERY_ASYNC_CLEANUP`).
- [ ] Full soak checklist (§7) green on HOT + one COLD shard.
- [ ] Re-tune numbers from soak; freeze ceilings in TOOLS.md.

---

## 7. Load-test / soak checklist (“doesn’t hang”)

Run on real dashboard (`127.0.0.1:8787`), SQLite store, US HOT profile. Duration: **≥2 full HOT Discovers** + **1 Cleanup** + **1 COLD shard** overlapping light UI use.

### Pass/fail signals

| Check | Pass | Fail |
|-------|------|------|
| Yellow Discover bar | Updates ≤2s; phases advance | Frozen >10s while `/api/status` slow |
| `/api/jobs` poll | ETag 304s common; rebuild <500ms cached, <3s cold @ ~9k jobs | Multi-second every poll; browser tab jank |
| SQLite | No sustained `database is locked` in logs | busy_timeout storms / writers piled |
| Built In | 429s rare; delay recovers to ~1.2s | Delay stuck at cap; mass fetch failures |
| Personio/guess | HOT: no guess probes | Guess 429 floods |
| ATS workers=16 | Platform error rate ≈ baseline@10 | Error rate ≫ baseline |
| Chrome keychain | Zero or rare prompts | Prompt spam (Scrapling+CfT+LinkedIn overlap) |
| Cleanup | Discover can start after cancel/idle; queue coalesces | Dual `running` writers; Discover dead until Cleanup ends |
| Merge | All nonempty `listings/<day>-*.json` ingested or marked failed with resume | “Merge incomplete” with silent drop |
| JobSpy | Soft-fail marks source failed; run continues | Scout blocks >90s×terms without progress |
| Memory / CPU | Laptop usable | Load avg pegged; fans + UI spin |

### Suggested commands

```bash
# HOT Discover (dashboard UI or)
JOBHUNTER_ATS_FETCH_MODE=hot \
JOBHUNTER_DISCOVERY_PARALLEL_ATS_WITH_PRE=1 \
SCRAPE_ATS_FETCH_WORKERS=16 \
WRITE_DISCOVERED_WORKERS=16 \
WRITE_DISCOVERED_STAMP_FIRST=1 \
  # start dashboard / click Discover (US)

# Watch locks / status (separate terminal)
curl -sN http://127.0.0.1:8787/api/status | head
curl -sI http://127.0.0.1:8787/api/jobs | rg -i 'etag|http/'

# Cleanup soak
curl -s -X POST http://127.0.0.1:8787/api/discover/cleanup

# COLD shard (after import) — example once implemented
JOBHUNTER_ATS_FETCH_MODE=full JOBHUNTER_ATS_COLD_SHARD=0/5 \
  .venv/bin/python3 scripts/scrape_ats.py --platforms greenhouse --no-guess ...
```

### Evidence to keep

- `logs/scrape_ats_*.log` totals + 429 counts
- `logs/scrape_builtin.log` total + delay bumps
- `dashboard/discovery_last_run.json` outcome
- Note wall-clock: PRE_ATS end, ATS end, merge end, completion end

---

## File map (for implementers)

| File | Responsibility |
|------|----------------|
| `dashboard/server.py` | HOT `--no-guess`, PARALLEL_ATS env, cleanup queue, async cleanup opt-in |
| `dashboard/discovery_sources.py` | HOT default source sets |
| `scripts/scrape_ats.py` | HOT filter, per-platform workers, cold shard, activity hooks |
| `scripts/import_public_ats_slugs.py` | Allowlist snapshot (exists) |
| `scripts/write_discovered_jobs.py` | Stamp-first + Playwright semaphore |
| `scripts/jobs_lock.py` / `jobs_db.py` | Keep short write windows; no behavior regress |
| `dashboard/jobs_list.py` | Stamp-only poll invariant |
| `scripts/discovery_complete.py` | Phase contract; CLI headless cleanup |
| `TOOLS.md` | Speed ceiling section (ops) |
| `dashboard/launch_dashboard.sh` / supervised | Optional HOT env defaults |

---

## Task 1: Wire HOT Discover (S)

**Files:** `dashboard/server.py` (`_ats_scrape_cmd`), `TOOLS.md`, launch env

- [ ] When `JOBHUNTER_ATS_FETCH_MODE` ∈ {hot,delta,allowlist}, pass `--no-guess` to `scrape_ats.py`.
- [ ] Ensure allowlist file exists or log loud warning at Discover start.
- [ ] Manual test: one Greenhouse-only HOT run logs `HOT fetch mode: N/M board(s)` with N≪M after fake-large registry or allowlist subset.

## Task 2: Stamp-first write path (M)

**Files:** `scripts/write_discovered_jobs.py`, tests in `scripts/test_write_discovered_jd.py`

- [ ] Env `WRITE_DISCOVERED_STAMP_FIRST=1` → `allow_playwright=False` in prep.
- [ ] Optional global Playwright semaphore (2) when stamp-first off.
- [ ] Test: prep does not call Playwright when env set.

## Task 3: Cleanup queue (M)

**Files:** `dashboard/server.py`, dashboard status JSON consumers

- [ ] Single-flight queue + idle gate.
- [ ] Chunk tag sweep writes.
- [ ] Test: Cleanup while scrape running returns busy/queued; Discover abort semantics unchanged.

## Task 4: COLD shard + allowlist promote (L)

**Files:** `scripts/scrape_ats.py`, small helper under `scripts/`

- [ ] `JOBHUNTER_ATS_COLD_SHARD=i/N` filters tasks.
- [ ] Promote boards with relevant hits into hot allowlist atomically.
- [ ] Soak one shard under 1800s timeout.

---

## Done when

1. HOT Discover wall-clock dominated by Built In + scout + HOT board set — **not** full registry size.
2. Cleanup never freezes `/api/jobs` or deadlocks Discover.
3. Soak checklist green; ceilings documented in TOOLS.md.
4. 10k import can proceed without making daily Discover a multi-hour full crawl.
