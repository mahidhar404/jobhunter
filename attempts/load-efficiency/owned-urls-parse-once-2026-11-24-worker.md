# owned-urls-parse-once-2026-11-24-worker

- **owner** — cursor:worker-pi
- **status** — closed
- **parent** — measure-merge-wall-2026-11-24
- **type** — change
- **files** — `scripts/posting_identity.py`, `scripts/test_ashby_owned_urls.py`
- **since** — 2026-11-24T12:52-05:00

## Intent

Parse each URL once per `owned_job_urls` call so a full column scan does not run `posting_identity_for_url` twice per URL.

## Hypothesis

If `owned_job_urls` computes `(posting_key, org)` once per URL and reuses that pair for the org walk and the sibling filter, a read-only replay of `load_existing_job_urls` after `clear_existing_url_cache()` drops `owned_job_urls` cumulative time from 21.39s to ≤12s, and the Ashby sibling fixture returns the same URL list.

Belief this fork changes: n/a — root change node.

## Metric

- **name** — Pi cProfile `owned_job_urls` cumulative seconds on read-only replay
- **baseline** — 21.39s (`measure-merge-wall`)
- **target** — ≤12s cumulative; `scripts/test_ashby_owned_urls.py` pass; health 200; jobs not down
- **guardrail** — no autofill; no `_existing_url_cache` key change; same sibling-drop semantics; description extraction unchanged
- **repeat** — Pi cProfile script in Results

## Change

`owned_job_urls`: one `collect_all_urls` pass; build per-URL identity map; `_posting_key_from_identities` / `_ats_org_key_from_identities` replace `posting_key`+`ats_org_key` inside this path. `is_foreign_ats_sibling_url` accepts optional `url_identity` to skip re-parse. No `_existing_url_cache` change.

## Evidence

partial. `owned_job_urls` cum **21.483s → 12.496s** (2nd run 12.577s); target ≤12s miss by ~0.5s. `posting_identity_for_url` calls **227076 → 153771**. `test_ashby_owned_urls` ok on Pi. health 200. rev 3298 unchanged.

## Results (immutable)

**Claim:** `cursor:worker-pi` `owned-urls-parse-once-2026-11-24-worker` parent `measure-merge-wall-2026-11-24`.

**Deploy:** rsync `scripts/posting_identity.py` → `/home/yoges/job-hunter-staging/scripts/` (no prod restart).

**Before (Pi, pre-patch):**

```text
url-keys scanned n=124517 rev=3298 42.29s
owned_job_urls 37614 calls cum 21.483s
posting_identity_for_url 227076 calls cum 10.470s
```

**After (Pi, post-patch):**

```text
url-keys scanned n=124517 rev=3298 32.94s
owned_job_urls 37614 calls cum 12.496s
posting_identity_for_url 153771 calls cum 7.196s
repeat owned_job_urls cum 12.577s
```

**Tests:** `python3 -m unittest test_ashby_owned_urls` — 4 ok (Mac + Pi).

**Health:** HTTP 200 `http://127.0.0.1:8788/api/health`.

**Command:**

```bash
cd /home/yoges/job-hunter-staging/scripts && clear_existing_url_cache; cProfile load_existing_job_urls()
```

## Addendum