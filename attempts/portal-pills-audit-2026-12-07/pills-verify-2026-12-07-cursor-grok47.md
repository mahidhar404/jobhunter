# pills-verify-2026-12-07-cursor-grok47

- **owner** — cursor:grok47
- **status** — closed
- **parent** — return-catchup-2026-12-07-cursor-grok47
- **type** — measure
- **files** — none (fixture harness in `/tmp/portal-pills/` only)
- **since** — 2026-12-07T12:01-05:00

## Intent

Full scenario matrix (groups F, A, D6, D9, E plus screenshots) on the final code, after all five change nodes, before deploy.

## Hypothesis

If the five fixes hold together, then the full matrix (the 70 baseline rows plus E3d/E3e) passes every row. The changes are nodes 1–5: live-x-dismiss, live-reset-signout, notice-reset-user, live-count-top, count-format, show-aria-name and return-catchup. CLS is 0 everywhere, F1 14 / F2 10, and the screenshots show the last-deploy visuals unchanged.

## Metric

- **name** — matrix pass/fail count; F1/F2 requests; CLS.
- **baseline** — pills-audit: 62 pass / 8 fail (70 rows).
- **target** — all pass; F1 14, F2 10, CLS 0.
- **guardrail** — never submit, fixture users only (pills1/pills2@example.test), no outbound comms.
- **repeat** — `reset.sh && matrix.py after` → `/tmp/portal-pills/after.{log,json}`, `/tmp/portal-pills/after-*.png`

## Change

none

## Evidence

Verdict: pass.
- Full matrix: **72 pass / 0 fail**. Baseline 62 pass / 8 fail of 70; E3d/E3e were added by show-aria-name.
- F1 14 requests at sign-in; F2 10 on reload; CLS 0 on every measured row (F3, A1e, A2f, B1b).
- F4: 0 console errors beyond the known fixture set.
- The 16 screenshots `/tmp/portal-pills/after-{1440,800}_{dark,light}-{notice,live,updated,changed}.png` match the pre-change `baseline-rest-*` crops: same 20px pill, green count, Show button, ×. Only the counts and ages differ.

## Results (immutable)

`/tmp/portal-pills/reset.sh && .venv/bin/python3 /tmp/portal-pills/matrix.py after` → `/tmp/portal-pills/after.log` / `after.json`, exit 0, `TOTAL pass 72 fail 0`.

| id | scenario | expected | actual | verdict |
|---|---|---|---|---|
| F1 | requests at sign-in (form) | 14 | 14 | pass |
| F2 | requests on reload | 10 | 10 | pass |
| F3 | reload CLS | 0 | 0 | pass |
| A0 | load: 'N new since last visit' = Open jobs created after last visit | 400 | 400 | pass |
| A0b | load: one pill visible | 1 | 1 | pass |
| A1a | +1 job: chip label | 1 new job | 1 new job | pass |
| A1b | +1 job: banner hidden while chip shows (one pill) | 1 | 1 | pass |
| A1c | +1 job Show: list grows by exactly 1, job on top | [1201, 'live-8682536-0'] | [1201, 'live-8682536-0'] | pass |
| A1d | +1 job Show: chip gone, 'since last visit' +1 | [None, 401] | [None, 401] | pass |
| A1e | +1 job Show: CLS | 0 | 0 | pass |
| A2a | +3 jobs: chip label | 3 new jobs | 3 new jobs | pass |
| A2b | +40 more in a later poll: chip accumulates | 43 new jobs | 43 new jobs | pass |
| A2c | 3 more polls with no change: no double count | 43 new jobs | 43 new jobs | pass |
| A2d | Show: list grows by exactly 43, all 43 on top, no dupes | [1244, 43, 0] | [1244, 43, 0] | pass |
| A2e | Show: 'since last visit' +43 (live jobs count in both, once) | 444 | 444 | pass |
| A2f | Show: CLS | 0 | 0 | pass |
| A2g | after Show, 2 polls: no phantom chip | None | None | pass |
| A3a | +2 then one edited while waiting: counted once each | 2 new jobs | 2 new jobs | pass |
| A3b | Show: +2 rows, edited title shown | [1246, 'RETITLED'] | [1246, 'Edited Arrival Engineer RETITLED'] | pass |
| A4a | +2 then one deleted while waiting: chip drops to 1 | 1 new job | 1 new job | pass |
| A4b | Show: +1 row, deleted job absent | [1247, False] | [1247, False] | pass |
| A5a | region=India, 3 US + 2 India arrive: chip counts the 2 that match | 2 new jobs | 2 new jobs | pass |
| A5b | Show under region=India: list grows by exactly 2 | 181 | 181 | pass |
| A5c | clear region: the 3 US arrivals are in the list too | 1252 | 1252 | pass |
| A6a | search 'Zebra', 2 matching + 3 other arrive: chip counts 2 | 2 new jobs | 2 new jobs | pass |
| A6b | Show under search: list grows by exactly 2 | 2 | 2 | pass |
| A6c | clear search: all 5 arrivals listed | 1257 | 1257 | pass |
| A7a | region=India, 2 US arrive: no chip, list unchanged | [None, 183] | [None, 183] | pass |
| A7b | clear region: the 2 hidden arrivals are listed | 1259 | 1259 | pass |
| A8a | old-created arrival (before last visit): not announced as a new job at the top | no '1 new job' chip; job listed by date | [None, 1259] | pass |
| A8b | old-created arrival: 'since last visit' unchanged | 459 | 459 | pass |
| E3d | notice Show has a clear accessible name | Show only the 459 new jobs | Show only the 459 new jobs | pass |
| A9a | notice Show filters to the new jobs | 459 | 459 | pass |
| A9b | new-only on, +2 arrive: chip | 2 new jobs | 2 new jobs | pass |
| A9c | Show: new-only list +2, 'since last visit' +2 | [461, 461] | [461, 461] | pass |
| A9d | notice button reads 'Show all' while filtered | Show all | Show all | pass |
| E3e | notice 'Show all' accessible name | Show all jobs | Show all jobs | pass |
| A9e | Show all restores the full list | 1262 | 1262 | pass |
| B1a | Show while scrolled mid-list: anchor row does not move; +3 | [0, 1265] | [0.0, 1265] | pass |
| B1b | Show while scrolled: CLS | 0 | 0 | pass |
| B2 | double-click Show: exactly +3, no dupes | [1268, 0] | [1268, 0] | pass |
| C1a | × on '3 new jobs': only dismisses (list unchanged, jobs not added) | [None, 1268] | [None, 1268] | pass |
| C1b | after ×, polls with no new jobs: chip stays away | None | None | pass |
| C1c | after ×, 1 more arrives: chip returns with the updated total | 4 new jobs | 4 new jobs | pass |
| C1d | Show after ×: all 4 land | 1272 | 1272 | pass |
| D3a | edit of a visible row: 'List updated · Show' | ['List updated', 'Show'] | ['List updated', 'Show'] | pass |
| D3b | Show applies the edit; list size unchanged | ['Visible Row RETITLED', 1272] | ['Visible Row RETITLED', 1272] | pass |
| C3a | invalidate: 'Job list changed · Refresh' | ['Job list changed', 'Refresh'] | ['Job list changed', 'Refresh'] | pass |
| C3b | × on 'Job list changed': stays away for the same revision | None | None | pass |
| C3c | a newer invalidate brings it back | Job list changed | Job list changed | pass |
| C3d | Refresh: one full catalog request, chip gone | [1, None] | [1, None] | pass |
| D2a | pending '2 new jobs' then invalidate: replaced by 'Job list changed' (one pill) | ['Job list changed', 1] | ['Job list changed', 1] | pass |
| D2b | Refresh lands the 2 pending jobs | 1274 | 1274 | pass |
| D5a | hidden tab: no requests (no timers) | 0 | 0 | pass |
| D5b | visible again: chip catches up at once | ['2 new jobs', '<= 3 s'] | ['2 new jobs', 2.06] | pass |
| E3a | live chip role=status (polite), × named 'Dismiss' | ['status', 'Dismiss'] | ['status', 'Dismiss'] | pass |
| E3b | Show has a clear accessible name (says what it shows) | Show 2 new jobs | Show 2 new jobs | pass |
| E3c | Tab order Show then ×; Enter on Show lands the jobs | ['dismiss', 1276, None] | ['dismiss', 1276, None] | pass |
| D8 | theme switch keeps the chip and its count | 1 new job | 1 new job | pass |
| D7 | 800px: chip still one pill, inside the list column, 20px | ['1 new job', True, 20] | ['1 new job', True, 20] | pass |
| D4 | reload with '1 new job' pending: job is in the list, no chip for it | [True, None] | [True, None] | pass |
| C2a | notice ×: pill gone, filter off, full list back | [False, 1277] | [False, 1277] | pass |
| C2b | notice × survives a reload in the same visit | False | False | pass |
| C2c | notice returns on the next visit (new session) | True | True | pass |
| D6a | user switch: no live chip from user1 right after sign-in | None | None | pass |
| D6b | user switch: no live chip from user1 after load | None | None | pass |
| D6c | user switch: notice uses user2's last visit (not user1's) | user2 count (< user1 count) | [None, 278, 476] | pass |
| D9 | ?job= deep link: at most one pill, no live chip | [1, None] | [1, None] | pass |
| D10 | back/forward: at most one pill, no stale chip | [1, None, 1, None] | [0, None, 1, None] | pass |
| E2a | notice count formatting for 1204 | 1,204 new | 1,204 new | pass |
| E1 | notice singular | 1 new | 1 new | pass |
| F4 | console errors beyond the baseline-known set | 0 | [] | pass |

Local checks on the final tree (after the stamp bump `pa=pills-audit-1` in `portal.html` and the `portal_extras.js` loader):
- `node --check` portal.js / portal_extras.js OK.
- test_portal_pills, test_portal_extras, test_filter_drawer, test_jobs_map, test_tag_colors and test_list_search (read-only) are all ok.
- The known failures are unchanged: jobs_paging (`hideClearanceFilter`), list_seen_label and list_tag_dedupe (`jobShowsUnresolvedUrlBadge`), and source_filter_catalog (`document.createElement`).
- `pytest dashboard/test_portal*.py` → 70 passed.

sha256 (Mac, final): portal.js `7761991477b5be3453e768884a2e9bc8d7c5b7aa2db8cc77471a0b3fbc476d5d`, portal_extras.js `5a14b39f14a9f1f4713f237c159a433609c382eda9d35c0cc53077af9784805f`, portal.html `f10f166c2e06686f793e1b7154a6fdacc27a873915ae583b7964a3aa464b4c17`.

## Addendum
