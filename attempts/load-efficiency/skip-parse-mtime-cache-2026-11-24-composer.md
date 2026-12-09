# skip-parse-mtime-cache-2026-11-24-composer

- **owner** — cursor:composer/2
- **status** — closed
- **parent** — measure-next-cuts-2026-11-24-grok2
- **type** — change
- **files** — `scripts/known_job_urls.py`, `scripts/test_known_job_urls.py`
- **since** — 2026-11-24T11:58-05:00

## Intent

Reuse the parsed skip-url set when base and delta mtimes are unchanged.

## Hypothesis

If `load_skip_urls_file` caches on `(path, base_mtime, delta_mtime)`, two loads in one scout tick drop disk reads from 2 to 1 without missing new delta keys.

Belief this fork changes: every subprocess re-parsed the ~280k-key JSON on each `load_skip_urls_file` call.

## Metric

- **name** — unit test read count; Pi paired `load_skip_urls_file` wall on live skip file
- **baseline** — 2 `read_text` per double load (no cache)
- **target** — test `reads == 1`; Pi second load ≤ 0.002s; health 200
- **guardrail** — no autofill; delta append still visible after mtime bump
- **repeat** — `test_load_skip_urls_file_reuses_mtime_cache`; Pi micro-bench

## Change

`_SKIP_FILE_CACHE` + `clear_skip_urls_file_cache` on full rewrite.

## Evidence

pass (unit). partial (Pi second-call latency). Tests: `reads == 1`. Pi: skip_first_s **0.2385** → skip_second_s **0.029006** (target ≤0.002; set copy on 269624 keys dominates). health ok, jobs 37537.

## Results (immutable)

Mac: `test_load_skip_urls_file_reuses_mtime_cache` OK.

Pi `logs/continuous_poll_skip_urls.json`:

```text
skip_first_s 0.2385  skip_second_s 0.029006  keys 269624  equal True
```

Rsync `known_job_urls.py`; `systemctl --user restart jobhunter-prod.service`; health ok.

## Addendum