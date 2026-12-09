# notice-reset-user-2026-12-07-cursor-grok47

- **owner** — cursor:grok47
- **status** — closed
- **parent** — live-reset-signout-2026-12-07-cursor-grok47
- **type** — change
- **files** — `dashboard/static/portal_extras.js`, `dashboard/test_portal_pills.js`
- **since** — 2026-12-07T11:12-05:00

## Intent

After a user switch, the "N new since last visit" notice never shows the previous user's number. It stays away until the new user's own last-visit mark has loaded.

## Hypothesis

If `PortalExtras.start` clears `sinceMs` and `bannerDismissed` when the user id changes (as it already does for `onlyNew`), then D6c's first reading after user2 signs in goes from user1's "400" to none, measured under the original timing where it leaked (forced by delaying `/api/u/extras` 1.5 s in the harness). The later reading stays user2's own count (202), without breaking C2a–c (notice × and its reset) or group A.

Belief this fork changes: the D6c leak is in `portal_extras.js` state kept across users, not in `portal.js` (the parent fixed the live chip only).

## Metric

- **name** — D6c early (150 ms after the rows paint) and late notice count for user2. The `/api/u/extras` response is delayed 1.5 s by the harness, so the race is deterministic.
- **baseline** — early 400 (user1's number), late 202; measured in this node with `--orig` under the same delay.
- **target** — early none; late 202.
- **guardrail** — C2a–c pass; A0 = 400 for user1; tests pass.
- **repeat** — `reset.sh && matrix.py n3-notice --no-shots --only D6 --slow-extras` (with `--orig` for the baseline)

### Metric revision (11:24, before any code change)

Holding `/api/u/extras` did not reproduce the leak (`n3-baseline.log`: early none with `--orig-extras --slow-extras`).

A 50 ms sampler (`probe_switch.py`) shows the real mechanism. User1's leftover `#ux-banner` element is still in the slot when `showAppView` reveals the app for user2. It stays painted until the first render for the new user, which clears it because the catalog is empty or partial.

The revised metric is measured by a MutationObserver from the auth → app reveal:
- `shown_at_reveal` (is user1's "400 new" visible?);
- `stale_user1_notice_ms`.

The node uses 3 runs each way.
- **Baseline** (`probe_switch.py --orig-extras` ×3): stale 0.0 / 12.1 / 7.6 ms; shown at reveal 2 of 3.
- **Target**: 0 of 3 shown, 0 ms, and user2's own count (200) once the bundle loads.
- **Change**: `start()` also clears `sinceMs` and `bannerDismissed`, and removes `#ux-banner` when the user id changes. `start()` runs inside `showAppView`, in the same task as the reveal, so the stale element is never painted.
- **Repeat**: `reset.sh && probe_switch.py` ×3.

## Change

`portal_extras.js` `start()`: on a switch from a previous signed-in user id (`!!startedFor` and a different uid), it now also resets `sinceMs = null` and `bannerDismissed = false`, and removes `#ux-banner`. The first start of a page (no previous user) is unchanged, so `test_portal_extras.js` keeps its contract. `test_portal_pills.js` pins it (`freshTotal` is 1 for user1 → 1 on re-entry → 0 for user2, plus the source check).

## Evidence

Verdict: pass. Shown at reveal 2/3 → 0/3; stale ms 0.0 / 12.1 / 7.6 → 0.0 / 0.0 / 0.0 (target 0/3, 0 ms). User2's own "200 new" appears once the bundle loads, in all 3 runs. Guardrail held: `test_portal_extras.js` and `test_portal_pills.js` pass. C2a–c and A0 are re-run in the final matrix.

## Results (immutable)

Baseline (`probe_switch.py --orig-extras`, current `portal.js`):

```
transitions after reveal: [[6259, 'app|-'], [10349.5, 'app|200 new']]                          stale 0.0  shown False
transitions after reveal: [[6184.4, 'app|400 new'], [6196.5, 'app|-'], [10281.4, 'app|200 new']] stale 12.1 shown True
transitions after reveal: [[6173.8, 'app|400 new'], [6181.4, 'app|-'], [10267, 'app|200 new']]   stale 7.6  shown True
```

After (`probe_switch.py`):

```
transitions after reveal: [[6233.4, 'app|-'], [10324.2, 'app|200 new']]  stale 0.0 shown False
transitions after reveal: [[6149.7, 'app|-'], [10232.6, 'app|200 new']]  stale 0.0 shown False
transitions after reveal: [[6181.3, 'app|-'], [10250.5, 'app|200 new']]  stale 0.0 shown False
```

`node --check static/portal_extras.js` OK; `test_portal_pills.js` ok; `test_portal_extras.js` "portal extras ok".

(The first draft reset on every first `start()` and broke `test_portal_extras.js:364`, which sets the mark before the first start. It was narrowed to real switches before these after-runs.)

## Addendum
