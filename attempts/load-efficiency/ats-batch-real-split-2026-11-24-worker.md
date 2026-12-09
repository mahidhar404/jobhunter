# ats-batch-real-split-2026-11-24-worker

- **owner** — cursor:worker-pi
- **status** — closed
- **parent** — ats-tick-http-2026-11-24
- **type** — measure
- **files** — none
- **since** — 2026-11-24T12:14-05:00

## Intent

Name the seconds inside one live ATS batch child; probe `latency_ms` is arithmetic, not socket time.

## Hypothesis

If one read-only cProfile of `scrape_ats --slug-file` runs on Pi, at least one cumulative function ≥1s is not probe `latency_ms`, and child wall matches real CPU/HTTP split.

Belief this fork changes: n/a — measure only.

## Metric

- **name** — Child wall; top 5 cumulative functions; HTTP-client cumulative if present
- **baseline** — Family tick 5911ms; probe split http 0.243s / local 5.668s (`ats-tick-http`)
- **target** — Recorded on one current batch; ≥1 function ≥1s not probe math; health 200; jobs not down
- **guardrail** — no product edit; no autofill
- **repeat** — Pi `cProfile` on `scrape_ats --slug-file` with live skip + slug batch

## Change

none

## Evidence

pass. Child wall 28.068s (24 boards). cProfile: `fetch_board_listings` 26.8s, `urlopen` 60.4s cum (parallel), `is_relevant` 69s cum, `load_skip_urls` 0.24s — not probe `latency_ms` arithmetic. Health 200.

## Results (immutable)

```text
Pi 2026-11-24T17:15-17:16Z read-only cProfile
slug: 24 active boards from active_slugs_from_db(7)
child_wall=28.068s  cProfile_total=27.423s  exit=0  listings=138

top cumulative (strip_dirs):
  scrape_ats.py:546 is_relevant          cum 69.095s  (parallel inflate)
  request.py:138 urlopen                 cum 60.378s  nc=154
  scrape_ats.py:2325 fetch_board_listings cum 26.815s
  threading.py:641 wait                   cum 28.693s
  known_job_urls.py:527 load_skip_urls_file cum 0.243s
  scrape_ats.py:1063 fetch_json            cum 19.451s
  http_cache.py:22 _connect              cum 9.973s

HTTP-client: urlopen cum 60.378s (not batch_latency/len(tasks))

Contrast ats-tick-http: probe max_latency_ms=243 implied 4.1% HTTP on 5911ms tick — arithmetic only.

4-board sanity: wall=2.560s urlopen cum 0.628s load_skip 0.238s

health ok=True degraded=[]
jobs.db unchanged writer poll alive
```

## Addendum

2026-11-24T17:23Z `cursor:worker-pi` — live 5-board sanity (poll slug batch JSON).

```text
slug batch n=5 from logs/continuous_poll_slug_batch.json
child_wall=5.367s cProfile_total=4.965s exit=0 listings=19
urlopen cum 3.311s (nc=24) | load_skip_urls_file cum 0.241s | fetch_board_listings 4.391s
is_relevant cum 1.366s | fetch_json cum 1.858s
Confirms child wall tracks real HTTP + relevance CPU, not probe latency_ms arithmetic.
health ok=True
```