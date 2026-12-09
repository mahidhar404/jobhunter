# live-reset-signout-2026-12-07-cursor-grok47

- **owner** — cursor:grok47
- **status** — closed
- **parent** — pills-audit-2026-12-07-cursor-grok47
- **type** — change
- **files** — `dashboard/static/portal.js`, `dashboard/test_portal_pills.js`
- **since** — 2026-12-07T10:58-05:00

## Intent

Sign-out, an expired session and a user switch leave no live pill, pending delta or dismissal from the previous user.

## Hypothesis

If `resetPortalLists` also clears the live chip state (`liveDelta`, `liveRefresh`, `liveDismissed`, `liveDismissedRev`, `liveInvalidRev`) and repaints the chip, then matrix D6a (chip right after user2 signs in) goes from "List updated" to none, without breaking D6b/D6c, the request counts F1/F2 or group A.

Belief this fork changes (forks only): n/a — change node from the measure node.

## Metric

- **name** — D6a chip text right after user2 signs in, in the same tab where user1 signed out with "2 new jobs" up.
- **baseline** — "List updated" (pills-audit Results).
- **target** — none; D6b none; D6c user2's own count.
- **guardrail** — F1 = 14, F2 = 10; group A pass count unchanged from n1 (57); tests pass.
- **repeat** — `reset.sh && matrix.py n2-reset --no-shots --only F,D6`

## Change

`portal.js` `resetPortalLists` (run by sign-out, by the expired-session path in `runLiveSync`, and by `adoptSignedInUser` on a user switch) now also clears `liveDelta`, `liveRefresh`, `liveDismissed`, `liveDismissedRev` and `liveInvalidRev`, then calls `paintLiveChip()`. `test_portal_pills.js` pins it.

## Evidence

Verdict: pass. D6a: "List updated" → none (target none). D6b none. F1 14 / F2 10 / F3 0 unchanged. Guardrail held.

New finding, not caused by this node: D6c is timing-dependent. In the baseline replay with the original JS (`--orig`), user2 also sees user1's notice ("400 new") for about 150 ms before user2's bundle loads (`baseline-fd6.log`: `[400, 202, 400]`). The original baseline run passed it only because the leaked live chip covered the notice. This becomes the next node, `notice-reset-user-2026-12-07-cursor-grok47` (`portal_extras.js` keeps `sinceMs` / `bannerDismissed` across a user switch).

## Results (immutable)

`reset.sh && matrix.py n2-reset --no-shots --only F,D6`:

```
PASS F1 | requests at sign-in (form) | exp 14 | got 14
PASS F2 | requests on reload | exp 10 | got 10
PASS F3 | reload CLS | exp 0 | got 0
PASS D6a | user switch: no live chip from user1 right after sign-in | exp None | got None
PASS D6b | user switch: no live chip from user1 after load | exp None | got None
PASS D6c | ... | got [None, 202, 400]      (first n2 run: [400, 202, 400], same as the --orig replay)
```

Baseline replay with the original JS (`matrix.py baseline-fd6 --orig --only F,D6`): D6a "List updated" (fail), D6c `[400, 202, 400]` (fail), F1 14, F2 10.

Console and HTTP errors are identical in both runs:
- fixture `/api/session` 404 ×3 and `/favicon.ico` 404;
- the signed-out 401s on `/api/u/auth/me` (sign-in page), `/api/u/onboarding` and `/api/u/onboarding/options` (after sign-out).

So F4 is scored against that known set; harness corrected.

`node --check static/portal.js` OK; `node test_portal_pills.js` ok.

## Addendum
