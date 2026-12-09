# skip-url-atomic-delta-2026-11-24

- **owner** — cursor:grok-4.7
- **status** — closed
- **parent** — post-merge-skip-urls-2026-11-24
- **type** — change
- **files** — `scripts/known_job_urls.py`, `scripts/test_known_job_urls.py`
- **since** — 2026-11-24T06:15-05:00

Code edit started before claim lines existed. This claim is the lock for the close.

## Intent

Keep the same skip-key set without rewriting the multi-megabyte base file on every few new keys, and publish the base with an atomic replace.

## Hypothesis

If new keys append to a sibling delta and `load_skip_urls_file` returns base ∪ delta, then an append leaves the base byte string unchanged and still reports the new keys, without a torn JSON read.

Belief this fork changes: n/a — root under the new record. Parent shipped the incremental merge; this node only changes how those keys are stored.

## Metric

- **name** — base file bytes across an append, plus key membership
- **baseline** — Pi skip file 18,874,986 bytes, 280,568 keys. `json.loads` 0.114s, `json.dumps` 0.122s. `write_text` replaced in place.
- **target** — `test_append_skip_urls_from_job_ids_merges_losslessly` keeps the base text identical after the first append and writes `skip.json.delta`; `compact_at_bytes=0` removes the delta and `url_is_known` is true for the new job. `test_skip_delta_unions_and_replace_clears_it` passes.
- **guardrail** — existing key `https://example.com/existing` still loads; health 200; no autofill
- **repeat** — `.venv/bin/python3 -m unittest scripts.test_known_job_urls.KnownJobUrlsTests.test_append_skip_urls_from_job_ids_merges_losslessly scripts.test_known_job_urls.KnownJobUrlsTests.test_skip_delta_unions_and_replace_clears_it`

## Change

`write_skip_urls_file` uses `os.replace`. `append_skip_urls_from_job_ids` appends new keys to `name.delta` until 256KB, then compacts. Load unions the delta after a successful base parse.

No further product edit in this close.

## Evidence

pass. Both named tests ok. Guardrail health 200. Live Pi has no `.delta` yet (no append since the new code); that does not miss the declared test target.

## Results (immutable)

2026-11-24T06:35-05:00.

Repeat: `.venv/bin/python3 -m unittest scripts.test_known_job_urls.KnownJobUrlsTests.test_append_skip_urls_from_job_ids_merges_losslessly scripts.test_known_job_urls.KnownJobUrlsTests.test_skip_delta_unions_and_replace_clears_it -v`

```text
test_append_skip_urls_from_job_ids_merges_losslessly ... ok
test_skip_delta_unions_and_replace_clears_it ... ok
Ran 2 tests in 0.016s
OK
```

The append test asserts the base text is unchanged and `skip.json.delta` exists, then `compact_at_bytes=0` removes the delta and `url_is_known` is true for the new URL. The union test asserts the delta key loads and `os.replace` drops it.

Pi after the restart: `logs/continuous_poll_skip_urls.json` 18,875,281 bytes, mtime 2026-11-24 11:24:43Z (before this process). `continuous_poll_skip_urls.json.delta` absent. No live append has exercised the delta yet. `GET /api/health` 200. No autofill.

## Addendum
