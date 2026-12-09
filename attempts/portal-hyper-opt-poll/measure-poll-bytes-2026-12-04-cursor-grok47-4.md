# measure-poll-bytes-2026-12-04-cursor-grok47-4

- **owner** — cursor:grok47/4
- **status** — closed
- **parent** — none
- **type** — measure
- **files** — none
- **since** — 2026-12-04T07:12-05:00

## Intent

Baseline idle live-poll request count and body-bytes/hour from current portal.js constants and syncAll path.

## Hypothesis

If the visible live path still dual-fetches `/api/u/catalog` + `/api/u/state` every 45s (90s after two stales) with 304 empty bodies, then estimated idle body-bytes/hour is ~0 but request count stays high (~80/h) and any missed ETag risks a full catalog download.

Belief this fork changes (forks only): n/a — root.

## Metric

- **name** — idle_poll_body_Bph and idle_poll_req_per_h
- **baseline** — this node is the baseline
- **target** — named gap (dual 304 vs stamp-first)
- **guardrail** — read-only; no product edit; never-submit
- **repeat** — inspect `LIVE_SYNC_*` + `runLiveSync`/`syncAll` in `dashboard/static/portal.js`; estimate cycles from intervals

## Change

none

## Evidence

pass. idle_poll_body_Bph=0 (304); idle_poll_req_per_h=80 at 90s dual; gap=stamp-first + longer idle backoff. Guardrail held.

Verdict: pass. idle_poll_req_per_h none → 80 (target named gap). Guardrail: held.

## Results (immutable)

Current `dashboard/static/portal.js` (2026-12-04):

- `LIVE_SYNC_MS=45000`, after `liveSyncStaleStreak>=2` delay=`90000`, `LIVE_SYNC_MAX_MS=180000`
- `runLiveSync` → `syncAll(false)` → parallel `fetchCatalog` + `fetchUserState` with `If-None-Match`
- Hidden: `visibilitychange` calls `stopLiveSync` (0 polls while hidden). `LIVE_SYNC_HIDDEN_MS=300000` still exists on the schedule path if `runLiveSync` sees hidden.
- Auth/me is boot/settings only (not on live poll). ~176 B JSON on 200; always re-issues Set-Cookie.

Idle visible estimate (both 304, steady after 2 stales):

| metric | value |
|--------|-------|
| steady interval | 90 s |
| cycles/h | 40 |
| requests/h | **80** (catalog+state) |
| response body B/h | **0** |
| miss risk | one bad catalog ETag → ~1.10 MB gzip |

Bottleneck named: dual round-trips every poll + catalog body risk; idle backoff only 2×; no coalesced stamp.

## Addendum
