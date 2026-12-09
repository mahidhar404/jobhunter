# url-keys-row-delta-2026-11-24-worker

- **owner** — cursor:worker-pi
- **status** — closed
- **parent** — url-edit-splice-2026-11-24-worker
- **type** — reject
- **files** — none
- **since** — 2026-11-24T13:45-05:00

## Intent

When URL columns change outside in-process splice, re-derive keys only for changed rows instead of full `url-keys scanned`.

## Hypothesis

If the resident cache keeps per-id URL fingerprints and key lists, a one-row `apply_url` bump (no punch) logs `url-keys delta` and finishes in ≤1.5s. Pre-change that mismatch load logs `url-keys scanned` ≥6s.

Belief this fork changes: n/a — gate failed before change.

## Metric

- **name** — Pi copy-db mismatch `load_existing_job_urls` after warm scan + one `update_job_fields` apply_url (bumps generation; no punch)
- **baseline** — floor **≥6s** `url-keys scanned` on mismatch load (record pre-patch)
- **target** — would be ≤1.5s `url-keys delta`, owned_job_urls ≤5, set equal cleared scan
- **guardrail** — no autofill; no `owned_job_urls` edit; no new on-disk key file; splice path unchanged
- **repeat** — Pi inline bench on `/tmp/jh-rowdelta-floor.db` (see Results)

## Change

none — mismatch load under floor after `url-edit-splice` + `owned-urls-parse-once`; row-delta not warranted.

## Evidence

reject. Mismatch `url-keys scanned` **4.7643s** < floor **≥6s** (warm **8.8397s** still ≥6s). No code edit. No deploy. Poll health ok, stale_enabled_no_circuit **0**.

## Results (immutable)

**Claim:** `2026-11-24T13:45-05:00` **open** → `2026-11-24T13:46-05:00` **closed** `cursor:worker-pi` evidence `reject`

**Floor check (post-`url-edit-splice` deployed, Pi `/tmp/jh-rowdelta-floor.db` from `data/jobs.db`):**

```
warm_wall=8.8397s url-keys scanned n=124587 rev=3432
one apply_url edit via update_job_fields (no punch); rev 3432→3433
mismatch_wall=4.7643s url-keys scanned n=124587 set_equal_ref=True
ref_full_clear_scan=4.9126s
jid=001-mstarinc-morningstar-legal-entity-business-analyst-individual-investor
```

**Verdict:** mismatch **4.76s** < **6s** floor → **reject**, no patch.

**Poll health (18:46Z):** `GET /api/health` ok=True, poll alive; `stale_enabled_no_circuit` **0**.

**Deploy:** none.

## Addendum