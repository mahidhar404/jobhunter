# Coverage + Speed Master Plan (2026-08-25)

> **Approve this** before long COLD probes / registry expansion. Implements free
> coverage-by-all-means + HOT/COLD speed ceiling without hanging the laptop.
> Companion detail: `2026-08-25-discover-cleanup-speed-ceiling.md`.

**Branch:** `cursor/jobs-sqlite`  
**Scope:** Discover / Cleanup / ATS registry only — no autofill.

---

## Verdict (what was wrong with prior dual-track drafts)

| Hand-wavy claim | Reality |
|-----------------|--------|
| “Import 10k then Discover stays fast” | Only if HOT allowlist is snapshotted **before** expand and dashboard passes `--no-guess` + `FETCH_MODE=hot`. Neither was wired until this plan’s P0. |
| “Parallelize everything” | Built In + Personio probes 429; Completing while Discover writes → SQLite + UI freeze. Caps matter more than more threads. |
| “Merge incomplete is just resume” | Root causes were **all-or-nothing batch write** + **`OSError` File name too long** on job ids — one bad row stranded ~12 listings. |
| “RapidAPI / Fantastic.jobs” | Paid — **out** unless Yogesh `--allow-paid`. Free dirs already cover ~67k union. |

---

## Already shipped (do not reinvent)

| Commit / artifact | What |
|-------------------|------|
| `3912aa6` | Scout cache: LastRound +9.2k GH/Lever/Ashby; free union ~67k / 13 platforms in `data/ats_slug_imports/` |
| `aab5229` | `import_public_ats_slugs.py`, `JOBHUNTER_ATS_FETCH_MODE=hot\|full`, HOT allowlist |
| `91612b1` | Parallel completion (`backfill` ‖ `resolve`) |
| slugscout | P0 corpus: `data/ats_slug_imports/slugscout/`; `--sources slugscout_ai` / `slugscout_live` |
| expresskaam + SQLite + filter eval | PRE_ATS path; stamp-only `/api/jobs`; title-or-JD relevance |
| Speed ceiling doc | Hang modes + lever ranking |

**Registry today:** ~1,578 slugs in `ats_companies.json`; HOT allowlist snapshotted at **~1,552**
(`logs/ats_hot_allowlist.json`, append-only — never re-snapshot after expand).

**Coverage metric:** boards **fetched** + **Open jobs** — not registry row count alone.

**P0 slug corpus (desktop scout):** `data/ats_slug_imports/slugscout/` CSVs;
import via `--sources slugscout_ai` / `slugscout_live` (pre-verified, probe skipped).

**Out of scope:** Workday/iCIMS adapters; RapidAPI / Fantastic.jobs (paid);
`JOBHUNTER_ATS_FETCH_MODE=full` on daily HOT Discover.

---

## Operating profiles (exact)

### HOT — daily Discover (default launch)

```bash
# launch_dashboard.sh now defaults these when unset:
export JOBS_STORE=sqlite
export JOBHUNTER_ATS_FETCH_MODE=hot
export JOBHUNTER_DISCOVERY_PARALLEL_ATS_WITH_PRE=1
export SCRAPE_ATS_FETCH_WORKERS=16          # hard ceiling ≤16 for daily; never >20
export WRITE_DISCOVERED_WORKERS=16
export JOBHUNTER_SCOUT_RESULTS_PER_TERM=50  # 40=faster, 60=more recall
export JOBHUNTER_MERGE_WRITE_CHUNK=4        # merge resilience
export WRITE_DISCOVERED_STAMP_FIRST=1       # launch_dashboard.sh default
# never: JOBHUNTER_DISCOVERY_INCREMENTAL_MERGE=1
# never: JOBS_JSON_EXPORT=1 during HOT

# Dashboard Discover: HOT → --no-guess automatically
# (or force any mode: JOBHUNTER_ATS_NO_GUESS=1)

./dashboard/launch_dashboard.sh
# then Discover (US sources)
```

**HOT fetches:** `logs/ats_hot_allowlist.json` ∪ PRE_ATS URL seeds ∪ same-run catch-up.  
**HOT does not:** crawl full 10k–67k registry; guess Personio/Workable; parallel Built In detail.

### COLD — nightly / weekend coverage

```bash
# Snapshot once BEFORE first expand (idempotent if file exists):
.venv/bin/python3 scripts/import_public_ats_slugs.py --snapshot-only

# LastRound probe-commit (plan only until Yogesh asks — do NOT run full 9k casually):
.venv/bin/python3 scripts/import_public_ats_slugs.py \
  --sources lastround --platforms greenhouse lever ashby \
  --cache-dir data/ats_slug_imports \
  --probe --workers 6 --commit

# Optional small smoke (safe):
.venv/bin/python3 scripts/import_public_ats_slugs.py \
  --sources lastround --platforms greenhouse \
  --cache-dir data/ats_slug_imports \
  --probe --workers 4 --max-new 25 --commit

# Broader free dirs — COLD only, batch + probe queue:
.venv/bin/python3 scripts/import_public_ats_slugs.py \
  --sources openjobs_slugs_json,kalil,feashliaa \
  --cache-dir data/ats_slug_imports \
  --probe --workers 4 --max-new 500 --commit

# COLD board fetch (full registry or future shard):
JOBHUNTER_ATS_FETCH_MODE=full \
SCRAPE_ATS_FETCH_WORKERS=12 \
  .venv/bin/python3 scripts/scrape_ats.py --platforms greenhouse --no-guess \
  --out listings/$(date +%F)-ats-greenhouse-cold.json

# Resolve backlog drain (idle, capped):
.venv/bin/python3 scripts/resolve_apply_urls.py --reliable-only --limit 40 --concurrency 12

# Cleanup when Discover idle (dashboard Cleanup, or):
.venv/bin/python3 scripts/discovery_complete.py
```

**COLD absorbs:** directory probe, full/rotated board fetch, Built In `days=10`, scout-cap recall days, Adzuna if keys present.

---

## Coverage expansion — free means only (ordered)

| # | Lever | Cadence | Command / note | Effort |
|---|-------|---------|----------------|--------|
| 1 | **HOT allowlist snapshot** | Once before expand | `--snapshot-only` or Discover auto-snapshot; **never re-snapshot** after expand | S — **done** |
| 1b | **Slugscout P0 corpus** | COLD import | `--sources slugscout_ai,slugscout_live --cache-dir data/ats_slug_imports` | S — **done** (code); commit Yogesh-gated |
| 2 | **LastRound probe-commit** | COLD, Yogesh-gated | `--sources lastround --probe --commit` (~9.2k new) | M (hours wall, gentle workers=6) |
| 3 | **open-jobs / kalil / Feashliaa** | COLD batches | `--max-new 500` loops; drain `logs/ats_slug_probe_queue.json` | L |
| 4 | **Harvest slugs from jobs store** | After HOT merges | `harvest_ats_slugs_from_jobs.py` → registry + promote HOT | M — **Done** |
| 5 | **Miss detection** | Weekly | Compare Open+relevant vs aggregator samples; list boards never yielding hits | M — TODO |
| 6 | **Adzuna keys check** | Ops | Env or `web_keys.json`; if missing, US Adzuna stays skipped (status already fails loud) | S — verify keys with Yogesh |
| 7 | **Scout-cap eval** | Before changing recall | `scripts/eval_discovery_filters.py --scout-cap 40\|50\|60` | S |
| 8 | **Built In 10d COLD** | Gap days / weekly | Unpin or set `builtin_days_since_updated=10` for one COLD Discover | S |
| 9 | **Resolve backlog** | Idle Cleanup | `--limit 40` batches; never `--limit 0` on HOT | S |
| 10 | **Paid RapidAPI** | — | **Flagged only** — requires `--allow-paid` + spend OK | — |

Attribution: LastRound CC BY 4.0 (keep METHOD/README); open-jobs CC0; kalil/Feashliaa MIT.

---

## Speed — hard hang preventers (10k–67k registry)

| Cap | Value | Why |
|-----|-------|-----|
| HOT daily fetch | allowlist ∪ seeds only | Full crawl = multi-hour + merge risk |
| ATS JSON workers | ≤16 HOT (env); HTML JazzHR/Bamboo ≤6; Personio ≤4 | 429 + GIL |
| Guesses on HOT | **off** (`--no-guess`) | Personio/Workable probe storms |
| Built In detail | concurrency **1**, delay ≥1.2s | Measured 429 cliff |
| Write prep workers | ≤16; Playwright sem ≤2 (P1 stamp-first) | Chrome keychain spam |
| Merge write chunk | 4 qualified files; per-file retry | One bad JD path must not strand phase |
| Job id path length | ≤180 chars | Fixes `Errno 63 File name too long` |
| Cleanup | idle single-flight (P1); not parallel with Discover scrape | Dual writers |
| `/api/jobs` | stamp + ETag only | UI freeze |
| JobSpy | `PER_CALL_TIMEOUT_S=90` soft-fail | Scout hang |
| SQLite | short write windows; no network under lock | `database is locked` |
| PRE∥ATS | on for HOT US; always run seed catch-up | Wall-clock win without missing boards |

---

## Implementation backlog

### P0 — reliability + HOT wiring (this pass)

| Item | Effort | Status |
|------|--------|--------|
| Dashboard HOT → `--no-guess` (+ `JOBHUNTER_ATS_NO_GUESS`) | S | **Done** |
| Launch defaults: `FETCH_MODE=hot`, PRE∥ATS, workers=16 | S | **Done** |
| `--snapshot-only` + Discover auto-snapshot if allowlist missing | S | **Done** |
| Cap job ids + soft-fail `jd_full` OSError | S | **Done** |
| Chunked merge write + per-file retry; completion merge retry before fail | M | **Done** |
| TOOLS + this master plan | S | **Done** |
| Drain today’s stranded unmerged via Cleanup / completion | Ops | **TODO (Yogesh click Cleanup)** |

### P1 — speed architecture (this sprint)

| Item | Effort | Status |
|------|--------|--------|
| `WRITE_DISCOVERED_STAMP_FIRST=1` HOT path | M | **Done** (env + `launch_dashboard.sh` default) |
| Per-platform ATS worker caps in `scrape_ats.py` | S | **Done** (`json`≤16, `html`≤6, `personio`≤4) |
| Idle Cleanup queue (don’t block Discover for tag/backfill) | M | **Done** (queue when busy; full idle gate pending) |
| HOT allowlist promote-on-hit (append-only) | M | **Done** |
| Harvest ATS slugs from jobs DB apply URLs | M | **Done** (`harvest_ats_slugs_from_jobs.py`) |
| `drain_ats_slug_probe_queue.py` | S | **Done** (`scripts/drain_ats_slug_probe_queue.py`) |
| US-only HOT source checklist defaults in popover | S | TODO |

### P2 — scale / proof

| Item | Effort | Status |
|------|--------|--------|
| `JOBHUNTER_ATS_COLD_SHARD=i/N` + `ats_cold_shard_fetch.py` | M | **Done** (`ats_cold_tier1.json` ~3700 tier1 slugs) |
| Board activity DB + active-only COLD | L | TODO |
| Optional 304/ETag board short-circuit | L | TODO |
| Full soak (§ speed-ceiling §7) green | M | TODO |
| Miss-detection report script | M | TODO |

---

## Critique checklist (before calling it “done”)

- [x] HOT Discover wall-clock **independent** of registry size (allowlist ~1552 + seeds; not full registry)
- [ ] No `Merge incomplete` after chunked write + id cap (or resume clears via Cleanup)
- [ ] COLD LastRound probe-commit approved and run once
- [x] Allowlist exists under `logs/ats_hot_allowlist.json` (~1552 slugs; no re-snapshot after expand)
- [ ] Adzuna: keys present or accepted skip
- [ ] Cleanup never blocks Discover for > phase boundary
- [ ] Soak: 2× HOT + 1× Cleanup + 1× COLD shard while UI usable

---

## Exact next commands (Yogesh)

```bash
cd /Users/job/Projects/job-hunter
git checkout cursor/jobs-sqlite

# 1) Snapshot HOT baseline (safe, fast)
.venv/bin/python3 scripts/import_public_ats_slugs.py --snapshot-only

# 2) Relunch dashboard so HOT env defaults apply
./dashboard/launch_dashboard.sh

# 3) Drain stranded listings from last failed Discover
#    UI: Discovery → Cleanup
#    or completion-only resume on reopen

# 4) When ready for coverage (NOT automatic):
# .venv/bin/python3 scripts/import_public_ats_slugs.py \
#   --sources lastround --platforms greenhouse lever ashby \
#   --cache-dir data/ats_slug_imports --probe --workers 6 --commit

# 5) Optional scout-cap evidence before changing recall:
# .venv/bin/python3 scripts/eval_discovery_filters.py --scout-cap 50 --json-out /tmp/scout_cap.json
```

**Do not** run full 9k probe-commit unless explicitly asked.  
**Do not** enable unpaid RapidAPI.  
**Do not** set HOT=`full` “just to be sure” after import.
