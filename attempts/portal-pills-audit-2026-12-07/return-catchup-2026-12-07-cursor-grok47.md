# return-catchup-2026-12-07-cursor-grok47

- **owner** — cursor:grok47
- **status** — closed
- **parent** — pills-audit-2026-12-07-cursor-grok47
- **type** — change
- **files** — `dashboard/static/portal.js`, `dashboard/test_portal_pills.js`
- **since** — 2026-12-07T11:56-05:00

## Intent

When the tab becomes visible again, the pills catch up within a few seconds instead of one idle-backoff interval later (up to `LIVE_SYNC_MAX_MS` = 300 s in prod).

## Cause (from the measure node and code read)

- `visibilitychange` → `runLiveSync()` polls `/api/u/stamp` once.
- `PortalCatalogCache.get_snapshot` (portal_catalog.py) serves the previous snapshot while it rebuilds in the background (stale-while-revalidate), so that first stamp still has the old revision.
- `runLiveSync` treats the poll as "unchanged", adds 1 to `liveSyncStaleStreak`, and waits `idleLiveSyncDelay(streak)`: 5 s in the fixture (streak 1, poll 2.5 s) and 120–300 s in prod.
- The hidden time also never resets the streak.

## Hypothesis

If the return from hidden resets the idle streak and allows two quick stamp rechecks (2 s, then 6 s) while the stamp is still unchanged, then D5b goes from "2 new jobs" after 5.14 s to "2 new jobs" in ≤ 3 s. The guardrails hold: D5a (0 requests while hidden), F1/F2 (14/10), CLS 0, group A otherwise unchanged. A change, an error or a hide ends the burst.

## Metric

- **name** — D5b: seconds from visible to chip after +2 arrived while hidden.
- **baseline** — 5.14 s (n6-after; 5.15 s in pills-audit).
- **target** — ≤ 3 s, chip "2 new jobs".
- **guardrail** — D5a 0 requests; F1 14, F2 10; CLS 0; other group-A rows pass. Cost: at most 2 extra 304 stamp requests per tab return.
- **repeat** — `reset.sh && matrix.py n7-return --no-shots --only A,F`

## Change

`portal.js`:
- New `LIVE_RETURN_RECHECK_MS = [2000, 6000]` and `liveReturnStep`.
- The `visibilitychange` return resets `liveSyncStaleStreak` and `liveSyncDelay` and arms the burst (`liveReturnStep = 0`) before `runLiveSync()`.
- In `runLiveSync`, an unchanged stamp during the burst schedules the next recheck instead of an idle backoff. A change or an error ends the burst.
- `armLiveSync` (sign-in) starts with no burst.
- No server change.

`test_portal_pills.js` pins the constants, the order and the burst end.

## Evidence

Verdict: pass.
- D5b 5.14 s → 2.06 s, chip "2 new jobs" (target ≤ 3 s).
- Guardrails held: D5a 0 requests while hidden; F1 14; F2 10; F3 CLS 0; F4 0 errors; groups A+F 65/0.
- Prod effect: a tab return catches up within about 2–6 s instead of up to one idle interval (120–300 s). The cost is at most 2 extra 304 stamp requests per return.

## Results (immutable)

`reset.sh && matrix.py n7-return --no-shots --only A,F` → `/tmp/portal-pills/n7-return.log`:

```
PASS F1 | requests at sign-in (form) | exp 14 | got 14
PASS F2 | requests on reload | exp 10 | got 10
PASS F3 | reload CLS | exp 0 | got 0
PASS D5a | hidden tab: no requests (no timers) | exp 0 | got 0
PASS D5b | visible again: chip catches up at once | exp ['2 new jobs', '<= 3 s'] | got ['2 new jobs', 2.06]
PASS F4 | console errors beyond the baseline-known set | exp 0 | got []
TOTAL pass 65 fail 0
```

Baseline (`n6-after`): `FAIL D5b ... got ['2 new jobs', 5.14]`.

## Addendum
