# Portal notice pills audit (2026-12-07)

- **question** — Do the floating pills above the /portal list ("N new since last visit", "N new jobs · Show", "List updated · Show", "Job list changed · Refresh") show accurate numbers and behave sensibly on Show, ×, reload, filters, hidden tab and user switch?
- **success** — scripted fixture scenario matrix (questions A–F): baseline from the first node; target 0 failing rows. In particular:
  - the chip number equals the rows that land after Show;
  - no job is counted twice;
  - the live chip and "since last visit" never contradict each other;
  - × only dismisses;
  - no stale pill after reload, sign-out or user switch;
  - CLS 0.
- **guardrails**
  - Request counts are unchanged: 14 at sign-in, 10 on reload.
  - No timers while the tab is hidden; no new console errors (the fixture `/api/session` 404 is known).
  - Last-deploy visuals are unchanged (red × on hover, green Show text on hover, inset focus rings, 20px pill).
  - JS and portal pytest suites add no new failures.
  - Deploy only changed files with a sha256 match; restart once only if Python changed.
  - PLAYBOOK rules: never submit, never CAPTCHA, never guess EEO, fixture/dummy data only (fixture `jobs.db` via `jobs_db`, dummy `@example.test` accounts in `/tmp`). No real PII or credentials.
  - Never hand-edit `jobs.json`; do not touch `list_search.js`; do not deploy `skills_extract.js` or the job-age-cap.
- **status** — done (matrix 62/8 → 72/0; deployed 2026-12-07 ~12:15 EST, see Deploy)

Rules: `AGENTS.md` (Attempt graph), `attempts/README.md`. Node body: copy `attempts/_NODE_TEMPLATE.md`.

## Claims

Append-only. Do not edit a line. The latest line for a node wins. A node is open when that line is **open**. Create the node file before the `open` line. At close, the owner fills their own node block and appends a matching `closed` line.

- `2026-12-07T10:05-05:00` **open** `cursor:grok47` node `pills-audit-2026-12-07-cursor-grok47` parent `eye-dim-tag-colors-deploy-2026-12-07-cursor-grok47` files: none
- `2026-12-07T10:44-05:00` **closed** `cursor:grok47` node `pills-audit-2026-12-07-cursor-grok47` evidence `pass`
- `2026-12-07T10:45-05:00` **open** `cursor:grok47` node `live-x-dismiss-2026-12-07-cursor-grok47` parent `pills-audit-2026-12-07-cursor-grok47` files: `dashboard/static/portal.js`, `dashboard/test_portal_pills.js`
- `2026-12-07T10:57-05:00` **closed** `cursor:grok47` node `live-x-dismiss-2026-12-07-cursor-grok47` evidence `pass`
- `2026-12-07T10:58-05:00` **open** `cursor:grok47` node `live-reset-signout-2026-12-07-cursor-grok47` parent `pills-audit-2026-12-07-cursor-grok47` files: `dashboard/static/portal.js`, `dashboard/test_portal_pills.js`
- `2026-12-07T11:11-05:00` **closed** `cursor:grok47` node `live-reset-signout-2026-12-07-cursor-grok47` evidence `pass`
- `2026-12-07T11:12-05:00` **open** `cursor:grok47` node `notice-reset-user-2026-12-07-cursor-grok47` parent `live-reset-signout-2026-12-07-cursor-grok47` files: `dashboard/static/portal_extras.js`, `dashboard/test_portal_pills.js`
- `2026-12-07T11:32-05:00` **closed** `cursor:grok47` node `notice-reset-user-2026-12-07-cursor-grok47` evidence `pass`
- `2026-12-07T11:33-05:00` **open** `cursor:grok47` node `live-count-top-2026-12-07-cursor-grok47` parent `pills-audit-2026-12-07-cursor-grok47` files: `dashboard/static/portal.js`, `dashboard/test_portal_pills.js`
- `2026-12-07T11:39-05:00` **closed** `cursor:grok47` node `live-count-top-2026-12-07-cursor-grok47` evidence `pass`
- `2026-12-07T11:40-05:00` **open** `cursor:grok47` node `count-format-2026-12-07-cursor-grok47` parent `pills-audit-2026-12-07-cursor-grok47` files: `dashboard/static/portal_extras.js`, `dashboard/static/portal.js`, `dashboard/test_portal_pills.js`
- `2026-12-07T11:45-05:00` **closed** `cursor:grok47` node `count-format-2026-12-07-cursor-grok47` evidence `pass`
- `2026-12-07T11:46-05:00` **open** `cursor:grok47` node `show-aria-name-2026-12-07-cursor-grok47` parent `pills-audit-2026-12-07-cursor-grok47` files: `dashboard/static/portal.js`, `dashboard/static/portal_extras.js`, `dashboard/test_portal_pills.js`
- `2026-12-07T11:55-05:00` **closed** `cursor:grok47` node `show-aria-name-2026-12-07-cursor-grok47` evidence `pass`
- `2026-12-07T11:56-05:00` **open** `cursor:grok47` node `return-catchup-2026-12-07-cursor-grok47` parent `pills-audit-2026-12-07-cursor-grok47` files: `dashboard/static/portal.js`, `dashboard/test_portal_pills.js`
- `2026-12-07T12:00-05:00` **closed** `cursor:grok47` node `return-catchup-2026-12-07-cursor-grok47` evidence `pass`
- `2026-12-07T12:01-05:00` **open** `cursor:grok47` node `pills-verify-2026-12-07-cursor-grok47` parent `return-catchup-2026-12-07-cursor-grok47` files: none
- `2026-12-07T12:12-05:00` **closed** `cursor:grok47` node `pills-verify-2026-12-07-cursor-grok47` evidence `pass`

## pills-audit-2026-12-07-cursor-grok47

- **status** — closed
- **owner** — cursor:grok47
- **files** — none
- **parent** — eye-dim-tag-colors-deploy-2026-12-07-cursor-grok47
- **type** — measure
- **intent** — Baseline every floating notice pill (count meaning, show/replace/dismiss/reset) and name each defect with a measured number.
- **hypothesis** — If the four pills are driven through a scripted fixture scenario matrix (batches of 1/3/40; filters, search, region; Show, ×, reload, hidden tab, user switch), then every mismatch between the chip number and the rows that land, and every stale or contradictory pill, shows up as a failing row with a number, with no product change.
- **metric** — matrix rows pass/fail; chip number vs rows added after Show; Open and "since last visit" counts before and after; pill text after reload, sign-out and user switch; CLS. This node is the baseline.
- **change** — none (measure; harness in `/tmp/portal-pills/`)
- **evidence** — pass: 70 rows, 62 pass and 8 fail.
  - "43 new jobs" was accurate: 3 + 40 gives 43, then +43 rows on Show, with 0 dupes.
  - Defects: × lands the jobs (C1a/C1c); the chip leaks across sign-out (D6a); an old arrival is called "new" (A8a); "1204" has no thousands separator (E2a); Show has no descriptive name (E3b); return catch-up takes the 2nd poll (D5b).
  - F4 was a harness filter bug.
- **results** — `attempts/portal-pills-audit-2026-12-07/pills-audit-2026-12-07-cursor-grok47.md` section Results
- **documents** — `attempts/portal-pills-audit-2026-12-07/pills-audit-2026-12-07-cursor-grok47.md`

## live-x-dismiss-2026-12-07-cursor-grok47

- **status** — closed
- **owner** — cursor:grok47
- **files** — `dashboard/static/portal.js`, `dashboard/test_portal_pills.js`
- **parent** — pills-audit-2026-12-07-cursor-grok47
- **type** — change
- **intent** — × on the live chip only hides it; the jobs stay pending and the chip returns with the full total when a job it did not show arrives.
- **hypothesis** — If `dismissLiveChip` remembers the shown ids instead of calling `applyPendingLive`, and paint stays hidden while every countable arrival is in that set, then C1a goes from 1271 to 1268 and C1c goes from "1 new job" to "4 new jobs", without breaking group A, CLS or C3b.
- **metric** — C1a list size after ×; C1c chip text. Baseline 1271 / "1 new job"; target 1268 / "4 new jobs".
- **change** — pure "Live chip model" block (`liveFreshIds`, `liveChipCovered`); × stores `liveDismissed`; paint honours it; cleared when a delta lands or the catalog refetches. New `test_portal_pills.js`.
- **evidence** — pass: C1a 1271 → 1268; C1c "1 new job" → "4 new jobs"; group A 55/5 → 57/3, with the remaining fails being open defects.
- **results** — `attempts/portal-pills-audit-2026-12-07/live-x-dismiss-2026-12-07-cursor-grok47.md` section Results
- **documents** — `attempts/portal-pills-audit-2026-12-07/live-x-dismiss-2026-12-07-cursor-grok47.md`

## live-reset-signout-2026-12-07-cursor-grok47

- **status** — open
- **owner** — cursor:grok47
- **files** — `dashboard/static/portal.js`, `dashboard/test_portal_pills.js`
- **parent** — pills-audit-2026-12-07-cursor-grok47
- **type** — change
- **intent** — Sign-out, expired session and user switch leave no live pill or pending delta from the previous user.
- **hypothesis** — If `resetPortalLists` also clears the live chip state and repaints, then D6a goes from "List updated" to none, without breaking D6b/D6c, F1/F2 or group A.
- **metric** — D6a chip right after user2 signs in; baseline "List updated"; target none.
- **change** — `resetPortalLists` clears the live delta, the chip flags, the dismissal and the revision keys, then repaints. Pinned in `test_portal_pills.js`.
- **evidence** — pass: D6a "List updated" → none; F1/F2 14/10 unchanged. Found: the notice leaks user1's count for about 150 ms (pre-existing; present in the `--orig` replay) → forked.
- **results** — `attempts/portal-pills-audit-2026-12-07/live-reset-signout-2026-12-07-cursor-grok47.md` section Results
- **documents** — `attempts/portal-pills-audit-2026-12-07/live-reset-signout-2026-12-07-cursor-grok47.md`
- forked-by: `notice-reset-user-2026-12-07-cursor-grok47`

## notice-reset-user-2026-12-07-cursor-grok47

- **status** — open
- **owner** — cursor:grok47
- **files** — `dashboard/static/portal_extras.js`, `dashboard/test_portal_pills.js`
- **parent** — live-reset-signout-2026-12-07-cursor-grok47
- **type** — change
- **intent** — After a user switch, the "since last visit" notice never shows the previous user's number.
- **hypothesis** — If `PortalExtras.start` clears `sinceMs` and `bannerDismissed` on a user-id change, then D6c early goes from 400 to none (with `/api/u/extras` delayed 1.5 s), late stays 202, and C2a–c and A0 hold.
- **metric** — D6c early / late notice count for user2; baseline 400 / 202 (`--orig`, same delay); target none / 202. Revised before the change, in the node doc: user1's notice painted at the auth → app reveal (MutationObserver), 3 runs.
- **change** — `PortalExtras.start` on a switch from a previous user: resets `sinceMs` and `bannerDismissed`, and removes `#ux-banner`.
- **evidence** — pass: user1's notice shown at reveal 2/3 → 0/3; stale 0 / 12.1 / 7.6 ms → 0 / 0 / 0 ms; user2's own 200 after the bundle loads.
- **results** — `attempts/portal-pills-audit-2026-12-07/notice-reset-user-2026-12-07-cursor-grok47.md` section Results
- **documents** — `attempts/portal-pills-audit-2026-12-07/notice-reset-user-2026-12-07-cursor-grok47.md`

## live-count-top-2026-12-07-cursor-grok47

- **status** — open
- **owner** — cursor:grok47
- **files** — `dashboard/static/portal.js`, `dashboard/test_portal_pills.js`
- **parent** — pills-audit-2026-12-07-cursor-grok47
- **type** — change
- **intent** — "N new jobs" counts only arrivals that Show puts at the top; older resurfaced jobs are placed by date silently.
- **hypothesis** — If `liveFreshIds` also requires `created_at` ≥ the newest `created_at` in the list, then A8a goes from "1 new job" (landed at index 1259) to no chip with the job listed by date, and A8b and the other group-A counts hold.
- **metric** — A8a chip / landed index; baseline "1 new job" / 1259; target no chip / index ≥ 0.
- **change** — `liveFreshIds` adds a `newest` floor; `newVisibleIds` passes `state.catalog[0].created_at`.
- **evidence** — pass: A8a "1 new job" @1259 → no chip, job at 1259 by date; A8b 459 unchanged; group A 57/3 → 58/2.
- **results** — `attempts/portal-pills-audit-2026-12-07/live-count-top-2026-12-07-cursor-grok47.md` section Results
- **documents** — `attempts/portal-pills-audit-2026-12-07/live-count-top-2026-12-07-cursor-grok47.md`

## count-format-2026-12-07-cursor-grok47

- **status** — open
- **owner** — cursor:grok47
- **files** — `dashboard/static/portal_extras.js`, `dashboard/static/portal.js`, `dashboard/test_portal_pills.js`
- **parent** — pills-audit-2026-12-07-cursor-grok47
- **type** — change
- **intent** — Pill counts of 1,000 or more read with a thousands separator.
- **hypothesis** — If the counts use `toLocaleString("en-US")`, then E2a goes from "1204 new" to "1,204 new" with E1a–c unchanged.
- **metric** — E2a notice text; baseline "1204 new"; target "1,204 new".
- **change** — `countText()` in `portal_extras.js` (notice, note, bar button); `toLocaleString("en-US")` in the live label.
- **evidence** — pass: E2a "1204 new" → "1,204 new"; E1 "1 new" unchanged; tests ok.
- **results** — `attempts/portal-pills-audit-2026-12-07/count-format-2026-12-07-cursor-grok47.md` section Results
- **documents** — `attempts/portal-pills-audit-2026-12-07/count-format-2026-12-07-cursor-grok47.md`

## show-aria-name-2026-12-07-cursor-grok47

- **status** — open
- **owner** — cursor:grok47
- **files** — `dashboard/static/portal.js`, `dashboard/static/portal_extras.js`, `dashboard/test_portal_pills.js`
- **parent** — pills-audit-2026-12-07-cursor-grok47
- **type** — change
- **intent** — Pill buttons have accessible names that say what they show; the visible text is unchanged.
- **hypothesis** — If the live and notice buttons get `aria-label`s, then E3b goes from "Show" to "Show 2 new jobs" and E3d/E3e go to "Show only the N new jobs" / "Show all jobs", with E3a/E3c and CLS unchanged.
- **metric** — E3b, E3d and E3e accessible names; baseline from run `n6-before`; targets as in the hypothesis.
- **change** — `aria-label`s on the live Show/Refresh (`paintLiveChip`) and the notice toggle (`bannerModel.name`, `paintBanner`, `paintBannerLoading`); visible text unchanged.
- **evidence** — pass: E3b "Show" → "Show 2 new jobs"; E3d "Show" → "Show only the 459 new jobs"; E3e "Show all" → "Show all jobs"; group A 58/4 → 61/1; CLS 0.
- **results** — `attempts/portal-pills-audit-2026-12-07/show-aria-name-2026-12-07-cursor-grok47.md` section Results
- **documents** — `attempts/portal-pills-audit-2026-12-07/show-aria-name-2026-12-07-cursor-grok47.md`

## return-catchup-2026-12-07-cursor-grok47

- **status** — open
- **owner** — cursor:grok47
- **files** — `dashboard/static/portal.js`, `dashboard/test_portal_pills.js`
- **parent** — pills-audit-2026-12-07-cursor-grok47
- **type** — change
- **intent** — Pills catch up within seconds when the tab becomes visible again.
- **hypothesis** — If the return from hidden resets the idle streak and allows two quick stamp rechecks (2 s, 6 s) while the stamp is unchanged (the server serves a stale stamp while it rebuilds), then D5b goes from 5.14 s to ≤ 3 s, with D5a 0 requests, F1/F2 14/10 and CLS 0 holding.
- **metric** — D5b seconds to chip; baseline 5.14 s; target ≤ 3 s.
- **change** — `LIVE_RETURN_RECHECK_MS` [2000, 6000] burst armed on visible-return (streak reset); `runLiveSync` rechecks instead of idling while the stamp is unchanged.
- **evidence** — pass: D5b 5.14 s → 2.06 s; D5a 0; F1 14; F2 10; CLS 0; A+F 65/0.
- **results** — `attempts/portal-pills-audit-2026-12-07/return-catchup-2026-12-07-cursor-grok47.md` section Results
- **documents** — `attempts/portal-pills-audit-2026-12-07/return-catchup-2026-12-07-cursor-grok47.md`

## pills-verify-2026-12-07-cursor-grok47

- **status** — open
- **owner** — cursor:grok47
- **files** — none
- **parent** — return-catchup-2026-12-07-cursor-grok47
- **type** — measure
- **intent** — Full matrix plus screenshots on the final code before deploy.
- **hypothesis** — If the five fixes hold together, every matrix row passes (baseline 62/8), with F1 14 / F2 10 and CLS 0.
- **metric** — matrix pass/fail; baseline 62/8; target all pass.
- **change** — none
- **evidence** — pass: 72 pass / 0 fail; F1 14, F2 10; CLS 0; F4 0 errors; JS suites ok (4 known failures unchanged); portal pytest 70 passed.
- **results** — `attempts/portal-pills-audit-2026-12-07/pills-verify-2026-12-07-cursor-grok47.md` section Results
- **documents** — `attempts/portal-pills-audit-2026-12-07/pills-verify-2026-12-07-cursor-grok47.md`

## Stopped

Append the reason when status becomes `done`, `stopped`, or `blocked`. Leave empty while exploring.

## Deploy (2026-12-07 ~12:15 EST, cursor:grok47)

- **Pre-check:** the Pi copies equalled the Mac baselines (portal.js `0f006376…`, portal_extras.js `63f0ea8a…`, portal.html `5b026e56…`).
- **Backup:** `/home/yoges/job-hunter-staging/backup-pre-pills-audit-2026-12-07/` (the same 3 hashes).
- **scp:** `dashboard/static/{portal.js,portal_extras.js,portal.html}`. sha256 on Pi = Mac:
  - portal.js `7761991477b5be3453e768884a2e9bc8d7c5b7aa2db8cc77471a0b3fbc476d5d`
  - portal_extras.js `5a14b39f14a9f1f4713f237c159a433609c382eda9d35c0cc53077af9784805f`
  - portal.html `f10f166c2e06686f793e1b7154a6fdacc27a873915ae583b7964a3aa464b4c17`
- **Stamps:** `pa=pills-audit-1` on the portal.js script tag and on the portal_extras.js loader.
- **Restart:** none (no Python changed; `jobhunter-prod` ActiveEnterTimestamp still 13:53:34 UTC).
- **Live checks:**
  - `/portal` 200 with the stamp; served portal.js has `LIVE_RETURN_RECHECK_MS`; served portal_extras.js has `countText`.
  - `/api/u/auth/me` 401 and `/api/u/jobs/delta` 401 without a cookie.
  - `/api/stats` 200 on loopback; `/api/system-health?fresh=1` integrity_ok True.
  - Tailscale `/portal` 200 from the Mac.
  - The delta route was untouched, so no ETag check.
- **Cleanup:** fixture server :8801 stopped; fixture snapshots `data/portal_catalog_snap/r779039-*` trashed.
