# top-5-lossless-wins-2026-11-24

Branched from `post-merge-skip-urls-2026-11-24` / system-wide brainstorm. Autofill paths explicitly excluded.

## Intent

Cut web/API CPU and latency on Pi without losing coverage: single-row open, chip list columns, on-open JD only, FTS search side table, per-job Greenhouse detail fetch.

## Hypothesis

Full-store `read_jobs()` and full-blob list parses were the dashboard hot path; slim SQL + FTS + targeted scrapes would lower RSS/CPU while job count and poll coverage unchanged.

## Change

Mac repo then Pi deploy (`/home/yoges/job-hunter-staging`):

1. **Single-row open** — `dashboard/jobs_store.py`, `dashboard/http_jobs.py`: open/copy-kit/resume/JD fallback via `get_job` / `_http_load_job_stamp`, not `read_jobs()`
2. **Chip columns** — list path `chips_only=True` (stamp + 2000-char JD head)
3. **Warm on open only** — `dashboard/static/app.js`: `JD_PREFETCH_AHEAD=1`, `BEHIND=0`; no 16× viewport prefetch
4. **Search index** — `scripts/jobs_db.py`: `job_search` + FTS5; sync on write; scan fallback until warm
5. **Per-job Greenhouse** — `scripts/scrape_ats.py` / greenhouse path: `/jobs/{id}` not full board `?content=true`

Later same session: `jobs_db` until-lag=0 indexer fix (80-batch kick limit removed on disk); web reload so fix live; manual backfill warmed index.

## Evidence

pass for deploy, index warm, and open/list path. partial on default search latency at unlimited limit: warm `analyst` at full id return is 6.7s (expected cost of thousands of hits); UI limit fix landed in do-soon #6–9.

## Results (immutable)

Pi after deploy (agent 45b8b483, 2026-11-24 ~05:00 ET):

- `jobhunter-prod` health 200, `NRestarts=0`, only `:8788`
- Jobs / index: **37,343 / 37,343** (`job_search`, FTS) after warm (~3.4 min manual backfill when auto warmer stalled ~6k short)
- Mid-warm sample: job_search ~12,347 vs jobs 37,338 at 60s; later ~31,259 vs ~37,343 before manual finish
- Search sample (session): `analyst` **818 hits / 356ms** cold payload scan (2.5s cap, index not warm) → **3713 hits / 6.7s** index warm (FTS reaches rows capped scan missed)
- Greenhouse: per-id GET for new relevant ids; fingerprint gate still off
- Post mid-pipeline restart: DB integrity ok, **37,338** jobs, single stack

Local tests cited before deploy: `scripts/test_jobs_db.py` (16), `dashboard/test_jd_instant_load.py`, `dashboard/test_list_snappy.js`, stamp list `chips_only=True`.

Autofill: not touched.

## Documents

This file is the full record for the node.