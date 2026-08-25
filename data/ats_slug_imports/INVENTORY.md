# Public ATS slug directory scout (2026-08-25)

Exhaustive web scout of **public** Greenhouse / Lever / Ashby / other ATS slug
indexes. Goal: approach full coverage of public board slugs for
`ats_companies.json`, then probe-validate before commit.

Current registry baseline (this machine, pre-import): **~1,578 known** across
13 platforms + **~9,336** `tried_and_failed` entries.

## Inventory

| Source | ATS platforms | Approx slug count | License | Download / format | Freshness |
|--------|---------------|-------------------|---------|-------------------|-----------|
| **LastRound AI** (DataHub + Figshare DOI + GitHub mirror) | greenhouse, lever, ashby | **9,935** (GH 4,966 / Ashby 2,856 / Lever 2,113) | **CC BY 4.0** | CSV `ats_vendor,company_name,board_slug,last_crawled` — DataHub r-link, Figshare `10.6084/m9.figshare.33154145`, GitHub `fyrosofttech/lastroundai-hiring-data` | Crawled **2026-07-11 → 2026-08-01**; published Aug 2026 |
| **elliottdehn/open-jobs** `slugs.json` | 25 ATS keys (GH/Lever/Ashby/Workable/Personio/…); Common Crawl fused | **64,383** unique; GH 8,149 / Lever 3,597 / Ashby 3,890 (+ many others) | **CC0 1.0** | JSON `{ats: [slugs…], counts, crawl}` from GitHub raw | Crawl index `CC-MAIN-2026-21`; dataset parquet refreshed daily (slugs file is repo snapshot) |
| **open-jobs** `contributed-slugs.txt` | same family (`ats,slug` lines) | **0** community rows today (header-only template) | **CC0 1.0** | text | Ongoing PR contributions |
| **kalil0321/ats-scrapers** `ats-companies/*.csv` | 40+ ATS CSVs incl. GH/Lever/Ashby/Workable/BambooHR/JazzHR/… | GH 6,031 / Lever 2,402 / Ashby 3,448; **~36.5k** across our 13 registry platforms | **MIT** | `name,slug,url` CSV per ATS | Live package + hosted JobHive dataset; CSVs in repo |
| **Feashliaa/job-board-aggregator** `data/*_companies.json` | greenhouse, lever, ashby, bamboohr (+ icims/workday/paylocity not in our board scrape) | GH 8,333 / Lever 4,368 / Ashby 3,161 / BambooHR 11,316 | **MIT** | JSON arrays of slug strings; Common Crawl harvester (~95k claimed across patterns) | Daily Actions scrape; company lists in main |
| **Fantastic.jobs / RapidAPI Active Jobs DB** | broad ATS job index | Large commercial corpus | Proprietary / paid | RapidAPI | **Document only** — not on default path; requires Yogesh spend approval (`--allow-paid`) |
| **santifer/career-ops** | N/A (portal config, not a slug dump) | — | MIT | issues/docs | Useful **ghost / dead-portal** lessons: prune never-producing & rotten portals (`#2644`); companies stuck in search queries never feed scanners (`#2693`); `slug_gone` health streaks |

### Local cache (this scout)

```
data/ats_slug_imports/
  lastroundai-ats-company-directory-2026-08.csv   # 442 KB, 9935 rows
  lastround-LICENSE / lastround-ats-README.md / lastround-METHOD.txt
  open-jobs-slugs.json                            # ~1.9 MB, 64k unique
  open-jobs-contributed-slugs.txt
  open-jobs-LICENSE / open-jobs-README.md
  kalil-ats-companies/{greenhouse,lever,ashby,...}.csv
  kalil-LICENSE.txt / kalil-ats-companies-README.md
  feashliaa/{greenhouse,lever,ashby,bamboohr}_companies.json
  feashliaa/LICENSE.txt
  INVENTORY.md  (this file)
  OVERLAP_SUMMARY.json
```

## Overlap vs `ats_companies.json` (exact, case-normalized)

Computed 2026-08-25 against live registry. **NEW** = in source, not in known
list, and not in `tried_and_failed` (unless noted).

### Per source (GH / Lever / Ashby focus)

| Source | GH new | Lever new | Ashby new | Notes |
|--------|--------|-----------|-----------|-------|
| LastRound alone | **4,671** | **1,962** | **2,568** | **9,201** total new; only ~729 already known |
| open-jobs `slugs.json` | 7,802 | 3,431 | 3,450 | + huge Workable/Personio/Breezy/… |
| kalil CSVs | 5,705 | 2,241 | 3,120 | Strong BambooHR/JazzHR/Teamtailor too |
| Feashliaa JSON | 7,990 | 4,195 | 2,899 | BambooHR **11,273** new (CC-derived → probe hard) |

### Union (recommended import pool)

| Scope | Union size | NEW (excl tried_and_failed) |
|-------|------------|-----------------------------|
| LR ∪ OJ ∪ kalil ∪ Feashliaa — **GH+Lever+Ashby** | ~19.9k | **~19.0k** |
| Same ∪ other registry platforms | ~57k–67k | **~55.9k–66.8k** |

Headline: importing **LastRound alone** nearly **6×** our GH/Lever/Ashby known
set (~981 → ~10k after probe). Full free union can add **tens of thousands**
of candidate boards — **probe is mandatory** (Common Crawl / directory ghosts).

Our known registry still has some slugs **only we have** (not in any public
index) — keep those; sources are incomplete by design (LastRound README
limitation #3).

## Import pipeline design

```
normalize(platform, slug)
  → lowercase slug; alias platform names; drop unsupported ATS
merge
  → union sources; first-source wins for provenance tag
dedupe vs registry
  → skip known (case-insensitive)
classify vs tried_and_failed
  → still candidate; live probe can *resurrect*
probe-validate (gentle concurrency)
  → live: commit
  → 404/ghost: drop (do NOT blacklist directory ghosts into tried_and_failed)
  → 429 / timeout / 5xx: TransientFetchError → retry queue (never permanent fail)
write
  → snapshot HOT allowlist once → expand ats_companies.json → import log
```

CLI: `scripts/import_public_ats_slugs.py`

```bash
# Offline dry-run against scout cache (all free sources)
.venv/bin/python3 scripts/import_public_ats_slugs.py --dry-run \
  --sources lastround,openjobs_slugs_json,kalil,feashliaa \
  --cache-dir data/ats_slug_imports

# Safe first write: LastRound only + probe
.venv/bin/python3 scripts/import_public_ats_slugs.py --sources lastround \
  --platforms greenhouse lever ashby --probe --workers 6 --commit
```

## HOT / COLD fetch strategy (registry 10k+)

After directory import, **daily Discover must not fetch every board**.

| Track | Cadence | Board set |
|-------|---------|-----------|
| **HOT** | Daily Discover | `logs/ats_hot_allowlist.json` (pre-import baseline, snapshotted by importer) ∪ URL seeds extracted this run; `JOBHUNTER_ATS_FETCH_MODE=hot`; prefer `--no-guess` |
| **COLD** | Nightly / continuous | Full `ats_companies.json`; drain `logs/ats_slug_probe_queue.json`; relevance filter; resolve backlog |

Implemented in `scripts/scrape_ats.py` (`ats_fetch_mode`, `load_hot_allowlist`).
Doctrine also in `TOOLS.md` § Coverage doctrine.

## career-ops lessons (ghosts)

- Persistently dead portals (`slug_gone` health streaks) should be pruned from
  the *active fetch set*, not forever forgotten if a directory later confirms
  them live again.
- Directory / CC-derived slugs have material ghost rates — never treat “listed”
  as “live” without probe.
- 429 ≠ dead board.

## Fantastic.jobs (paid)

RapidAPI **Active Jobs DB** / Fantastic.jobs is a commercial job+company index.
**Do not enable** without Yogesh approval. Script gate:
`--include-paid-fantastic` requires `--allow-paid` and currently exits
unimplemented.

## Recommended next steps

1. Commit cache + importer (this scout).
2. `--commit --probe` LastRound GH/Lever/Ashby first (highest quality, crawled
   recently, CC BY attribution in METHOD/README).
3. Batch-probe open-jobs + kalil + Feashliaa on COLD with retry queue.
4. Keep HOT daily on allowlist ∪ URL seeds only.
