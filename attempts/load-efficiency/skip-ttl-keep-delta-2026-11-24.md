# skip-ttl-keep-delta-2026-11-24

- **owner** — cursor:composer-lead
- **status** — closed
- **parent** — skip-url-atomic-delta-2026-11-24
- **type** — change
- **files** — `scripts/known_job_urls.py`, `scripts/continuous_poll.py`, `scripts/test_known_job_urls.py`
- **since** — 2026-11-24T12:10-05:00

## Intent

A 15-minute skip-file refresh must not replace the 18MB base or unlink `.delta` when `url_keys` was not rebuilt.

## Hypothesis

If `refresh_skip_url_cache` returns before `write_skip_urls_file` when `url_keys` count and `url_keys_rev` match the stamp from the last full write, a second refresh does not change base bytes and leaves `.delta` in place.

Belief this fork changes: n/a — stamp short-circuit on TTL refresh.

## Metric

- **name** — base bytes and `.delta` presence after second refresh; live base mtime unchanged across one TTL with no rebuild
- **baseline** — `logs/continuous_poll_skip_urls.json` 18132314 bytes, mtime 16:31Z, no `.delta`; TTL 900s; 269624 keys
- **target** — unit test: second refresh keeps base bytes and `.delta`; live stamp match → second refresh avoids rewrite; keys ≥ 269624
- **guardrail** — health 200, loaded key count ≥ 269624, jobs not down
- **repeat** — `test_refresh_skip_ttl_keeps_base_and_delta`; Pi double `refresh_skip_url_cache`

## Change

`skip_build_stamp_path`, `_read/_write_skip_build_stamp`, early return in `refresh_skip_url_cache` when DB stamp matches sidecar; stamp written on `write_skip_urls_file`.

## Evidence

pass. Unit test ok. Pi stamp (281167, rev 3154) match: second refresh 0.096s (no full rewrite). keys 281167. health 200. Next fork: skip `rebuild_store_url_keys` before stamp check when stamp already matches.

## Results (immutable)

Unit: `.venv/bin/python3 -m unittest scripts.test_known_job_urls.KnownJobUrlsTests.test_refresh_skip_ttl_keeps_base_and_delta` ok.

Pi after rsync `known_job_urls.py`:

```text
before_stamp count=281167 rev=3154 (matches DB)
refresh 0 5.47s (rebuild still runs; no rewrite — stamp unchanged)
refresh 1 0.10s
keys load 281167
```

Guardrail: health 200.

## Addendum