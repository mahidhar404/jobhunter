# Community adaptations design (2026-08-26)

Design summary for importing and validating free/community ATS slug sources,
parser improvements, and discovery pipeline changes. Companion gate checklist:
`2026-08-26-adaptation-gates.md`.

**Scope:** Discover / Cleanup / ATS registry only — **no autofill changes**.

**Branch context:** Builds on `2026-08-25-coverage-speed-master.md` (HOT/COLD
profiles, slugscout corpus, SQLite jobs store).

---

## Problem

Daily HOT Discover must stay fast (~minutes, not hours) while COLD runs expand
coverage from public slug directories (LastRound, slugscout, open-jobs, etc.).
Adaptations from community sources must not:

- Collapse Open job count or admit more staffing noise
- Rewrite HOT baselines or blacklist transient 429s
- Break existing parser/filter behavior on known goldens

---

## Phased rollout

### Phase A — Parser / filter layer

**Changes:** Salary extraction (strict + fallback), region stamping (location +
JD geo cues), YOE display-only fallback, staffing/C2C tags, clearance/US-person
gates.

**Constraints:**

- Salary and fallback YOE are **display-only** — never prune
- Region mismatch prunes only under explicit region gates (US-only default)
- Extend `discovery_filters.py`; keep dashboard filter chips in sync

**Gates:** `parser_golden.jsonl`, `test_discovery_filters.py`,
`test_prune_tag_goldens.py`.

### Phase B — Registry / HOT / COLD

**Changes:** Import public slug CSVs into `ats_companies.json`; snapshot HOT
allowlist once; append-only promotion on hits; tier1 schedule from slugscout
AI/ML/DS USA CSV; COLD shard fetch.

**Constraints:**

- HOT allowlist is **append-only** (`ats_hot_allowlist_promote.py`)
- Snapshot before first expand (`import_public_ats_slugs.py --snapshot-only`)
- 404/ghost → drop; 429 → retry queue, **never** `tried_and_failed`
- Daily Discover: `JOBHUNTER_ATS_FETCH_MODE=hot`, no Personio guess storm

**Gates:** hot promote tests, cold shard tests, scrape_ats platform unit tests.

**Tier1 → HOT promotion:** `promote_tier1_to_hot.py` fills gaps between
`logs/ats_cold_tier1.json` and `logs/ats_hot_allowlist.json` (platform-priority
batch, default max 500, dry-run first).

### Phase C — Ingest / merge / liveness

**Changes:** Chunked merge writes, tombstone rules for pruned listings, apply
URL resolution, dead-link detection before delete.

**Constraints:**

- Never hand-edit `jobs.json` — use `jobs_lock`
- Stamp-first writes under HOT (`WRITE_DISCOVERED_STAMP_FIRST=1`)
- Merge chunk size capped (`JOBHUNTER_MERGE_WRITE_CHUNK`)

**Gates:** write_discovered tombstone tests, resolve_apply_urls tests,
link_liveness tests (soak-eligible).

---

## Validation harness

`scripts/validate_adaptations.py` (+ shell wrapper) provides:

| Flag | Purpose |
|------|---------|
| `--phase {A,B,C,all}` | Run pytest subset for phase |
| `--capture-baseline` | Save jobs-store metrics to `logs/adaptation_baseline.json` |
| `--compare-baseline` | Fail if Open non-staffing drops >5% or staffing_pct +>3pp |
| `--json-out PATH` | CI report with per-check pass/fail |
| `--skip-soak` | Skip Phase C link_liveness soak |

Baseline metrics: `open_jobs`, `open_non_staffing`, `staffing_pct`,
`salary_stamped_pct`, `region_stamped_pct`, `hot_allowlist_count`,
`registry_slug_count`, `tier1_count`, `tier1_hot_overlap`.

---

## Non-goals

- Workday / iCIMS full adapters (deferred)
- Paid APIs (RapidAPI, Fantastic.jobs) without explicit approval
- Autofill / fastfill Phase A–E changes
- Auto-submit or CAPTCHA handling

---

## Operating profiles (unchanged)

**HOT (daily):** sqlite jobs store, hot fetch mode, allowlist + URL seeds,
parallel PRE_ATS capped, no full registry crawl.

**COLD (nightly/weekend):** full or sharded registry fetch, probe-import batches,
tier1-only shard option, refresh tier1 from slugscout when CSV updates.

See `TOOLS.md` and `2026-08-25-discover-cleanup-speed-ceiling.md` for env vars
and command examples.
