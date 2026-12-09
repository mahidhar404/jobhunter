# keep-scan-across-rev-2026-11-24-worker

- **owner** — cursor:worker
- **status** — closed
- **parent** — punch-cross-process-cache-2026-11-24-worker
- **type** — reject
- **files** — none
- **since** — 2026-11-24T14:10-05:00

## Intent

Decide whether to store URL-key cache across revision bumps when generation already matches poll cache.

## Hypothesis

If post–url-gen-delta live poll still logs `url-keys scanned` **≥1s** while poll `_existing_url_cache[0]` already equals DB `url_generation`, then retaining `(gen, rev, fp, keys)` after a full walk despite `rev_after != rev_now` removes those scans. If scans are gone or still tied to generation mismatch, do not open this cut.

## Metric

- **name** — Pi `jobhunter-poll.log` pairing of `url-keys scanned` vs prior-cache generation equality (infer from scan-caller + post-delta window)
- **baseline** — `url-keys scanned` **5.30–9.35s** on cross-process bumps (`url-keys-scan-caller` pass)
- **target** — open change only if scans **≥1s** with generation already matched; else **reject**
- **guardrail** — no autofill; no product edit on reject
- **repeat** — `grep -E "url-keys (scanned|replay)|done \\(total" /home/yoges/job-hunter-staging/logs/jobhunter-poll.log`

## Change

none

## Evidence

Verdict: **reject**. Pre-restart scans through **18:59:32 UTC** (**5.06s**) align with **cross-process `url_generation` bumps** (parent `url-keys-scan-caller`), not gen-equal rev-discard. **Zero** live `url-keys replay` lines before restart; bench replay **0.01–0.02s** only post-deploy. LEAD open condition (scan **≥1s** while generation already equals poll cache) **not met** — wrong fork after `punch-cross-process-cache` pass. Guardrail: no patch.

## Results (immutable)

**Claim:** `2026-11-24T14:10-05:00` **open** → `2026-11-24T14:10-05:00` **closed** `cursor:worker`

**LEAD_QUEUE** `keep-scan-across-rev`: declined; `url-gen-delta` closed pass.

**Live scan tail (pre url-gen-delta restart 19:05:19 UTC):** last `url-keys scanned` **18:59:32** **5.06s** `rev=3526`; band **5.30–9.35s** in window 18:48–18:59.

**`url-keys replay`:** none in `jobhunter-poll.log` (expected until cross-process bump hits replay path post-restart).

**Immediate pre-restart warm merges without new scan line:** `done (total **8.61s**)` 19:02:47; `done (total **8.09s**)` 19:04:29 — both `relevant_new=0` (names non–rev-discard phase, not keep-scan).

**Deploy:** none (reject).

## Addendum