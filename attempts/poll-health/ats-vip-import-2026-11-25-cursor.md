# ats-vip-import-2026-11-25-cursor

- **owner** — cursor:poll-sub
- **status** — closed
- **parent** — workable-source-interval-2026-11-25-poll
- **type** — change
- **files** — `scripts/continuous_poll.py`
- **since** — 2026-11-25T04:20-05:00

## Intent

Stop ATS family tick NameError after coverage interval rollup in `run_ats_batch`.

## Hypothesis

If `ATS_VIP_PLATFORMS` is imported where `run_ats_batch` stamps coverage platforms, ATS ticks complete without `ats tick error` and platform `last_checked` updates.

## Metric

- **name** — `ats tick error` lines in poll log post-deploy; ATS source ages
- **baseline** — 18+ `name 'ATS_VIP_PLATFORMS' is not defined` since 09:13Z restart
- **target** — 0 new errors over 90s soak; ats_batch completes with mark_checked
- **guardrail** — never-submit; VIP GH/Lever/Ashby schedule unchanged
- **repeat** — `grep ats.tick.error jobhunter-poll.log` after soak

## Change

Import `ATS_VIP_PLATFORMS` + `coverage_platform_source_interval_s` once before platform stamp loop in `run_ats_batch`.

## Evidence

Verdict: **pass**. Post-restart (`09:18:13Z`) **0** new `ats tick error` lines (lines >11159 clean); ats_batch + merge writer advancing. Guardrail: held.

## Results (immutable)

**Root cause:** `run_ats_batch` platform stamp loop referenced `ATS_VIP_PLATFORMS` before import (regression from workable interval rollup).

**Fix:** Single `from poll_units import ATS_VIP_PLATFORMS, coverage_platform_source_interval_s` before the loop.

**Deploy:** rsync `continuous_poll.py` (md5 `003c0433…`); `systemctl --user restart jobhunter-prod` @ 09:18:13Z.

**Soak (~75s post-deploy):** `ERR_AFTER=0`; health `ok=True`, `degraded_reasons=[]`; merge `ats_batch ok` lines present.