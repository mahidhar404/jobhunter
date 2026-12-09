# pills-audit-2026-12-07-cursor-grok47

- **owner** — cursor:grok47
- **status** — closed
- **parent** — eye-dim-tag-colors-deploy-2026-12-07-cursor-grok47 (`attempts/portal-filters-tags-2026-12-07/eye-dim-tag-colors-deploy-2026-12-07-cursor-grok47.md`)
- **type** — measure
- **files** — none (harness under `/tmp/portal-pills/` only)
- **since** — 2026-12-07T10:05-05:00

## Intent

Baseline every floating notice pill in the /portal list column (what it counts, when it shows, what Show and × do, how it behaves across reload, sign-out and user switch) and name each defect with a measured number.

## Hypothesis

If the four pills are driven through a scripted fixture scenario matrix (known batches of 1, 3 and 40 jobs; filters, search, region; Show, ×, reload, hidden tab, user switch), then every mismatch between the chip number and the rows that actually land, and every stale or contradictory pill, shows up as a failing row with a number, without any product change.

Belief this fork changes (forks only): n/a — root of this task.

## Metric

- **name** — scenario matrix rows: pass/fail count; per row the chip number vs rows added after Show, Open count before/after, "since last visit" count before/after, pill text after reload / sign-out / user switch, CLS.
- **baseline** — this node is the baseline.
- **target** — a complete matrix covering questions A–F of the task, with every failing row traced to a function.
- **guardrail** — no product edits; fixture DBs and dummy `@example.test` accounts under `/tmp/portal-pills/` only; poll interval shortened only by the harness rewriting served `portal.js` text (prod files untouched).
- **repeat** — `.venv/bin/python3 /tmp/portal-pills/build.py && <fixture server> && .venv/bin/python3 /tmp/portal-pills/matrix.py baseline`

## Change

none (measure).

## Evidence

Verdict: pass. The matrix ran: 70 rows, 62 pass and 8 fail. Every failing row is traced to a function, and 6 are product defects; see Results. Guardrail: held (no product edits).

## Results (immutable)

### Harness

- **Fixture:** `/tmp/portal-pills/build.py`.
  - 1,200 jobs, all dated 2026-12-01 to 2026-12-06 (none in the future), with `BASE_REV` 779000. Written through `scripts/jobs_db.py` only.
  - Two dummy users, `pills1@example.test` and `pills2@example.test` (`DummyPass!123`). Their last visits are 2026-12-05 and 2026-12-06.
- **Mutations:** `mutate.py add|update|delete|invalidate` against the fixture DB only.
- **Server:** `dashboard/portal_standalone.py --port 8801`, with the SMTP env unset.
- **Matrix:** `matrix.py <label>`, headless Chrome.
  - The poll is shortened in the harness only: Playwright rewrites the served `portal.js` text (`LIVE_SYNC_MS` 2500, `LIVE_SYNC_MAX_MS` 10000) and adds a read-only `window.__pl()` probe.
  - Group F (request counts) loads the unmodified `portal.js`.
- **Logs:** `baseline.log` (groups F, A, D6) and `baseline-rest.log` (D9, E, screenshots).
- **Screenshots:** `/tmp/portal-pills/baseline-rest-{1440,800}_{dark,light}-{notice,live,updated,changed}.png`.

### Inventory: one slot, two elements

`#ux-banner-slot` (portal.html) is a zero-height floating strip above `#job-list`. It holds:
- `#ux-banner`, the "N new since last visit" notice (`portal_extras.js` `paintBanner` / `bannerModel` / `freshTotal`);
- `#live-chip` (`portal.js` `paintLiveChip`), which has three faces: "N new jobs · Show ×", "List updated · Show ×" and "Job list changed · Refresh ×".

The rule `.ux-banner-slot.has-live > #ux-banner { display: none }` (portal.css) means the live chip always wins, so at most one pill is visible. No other toast lives in that slot. `showToast` is a separate bottom toast.

### State machine (baseline code)

| pill | shows when | counts | Show / Refresh | × | cleared by |
|---|---|---|---|---|---|
| Notice "N new since last visit [· M match filters]" | full catalog loaded, N > 0, not dismissed this visit, no live chip up | Open jobs in the list with `created_at` after the last-visit mark (`freshTotal`) | Show toggles the new-only filter (completes a partial catalog first); "Show all" turns it off | hides it for this visit (sessionStorage, keyed by the visit mark) and turns new-only off | next visit (new mark); live chip covers it while up |
| Live "N new jobs · Show" | stamp poll → `/api/u/jobs/delta?since=catalogRev` has upserts not in the list that pass region/queue/new-only/filters/search (`newVisibleCount`) | arrivals since the last applied delta; cumulative per poll (`since` stays at `catalogRev` until applied), so a job is never counted twice | `applyPendingLive` merges the delta, holds the scroll anchor, persists | **lands the jobs** (`dismissLiveChip` → `applyPendingLive`) | Show, ×, any full catalog fetch, Refresh |
| Live "List updated · Show" | pending delta with 0 countable arrivals but an edited/removed row inside the list viewport (`deltaTouchesViewport`) | none | as above | lands the edits | as above; silently applied once the rows leave the viewport and a render runs (`liveAfterRender`) |
| Live "Job list changed · Refresh" | delta says `invalidate` (gap > 400 revisions, > 300 jobs, unrecorded bump) and that revision was not dismissed | none | `refreshLiveCatalog` → one full `/api/u/catalog` | quiet until the server revision moves on (`liveDismissedRev`) | Refresh, newer revision (re-shows), full fetch |

Other transitions:
- A poll with only invisible or non-viewport changes applies silently.
- An invalidate replaces a pending "N new".
- Filter, search or queue changes recount the pending delta (`liveAfterRender`) and apply it silently when 0.
- Hidden tab: the poll stops. Visible again: one immediate poll.
- Reload: the 1,200-job catalog exceeds `PORTAL_SNAPSHOT_MAX_CHARS` (as prod does), so the full catalog loads and pending jobs are in the list.
- **Sign-out: the live state is not reset (defect, D6a).**

### What "43 new jobs" counted

On the fixture, 3 + 40 arrivals in two polls read "3 new jobs" then "43 new jobs" (A2a, A2b). It stays 43 over 3 more polls (A2c). Show adds exactly 43 rows, all on top, with 0 dupes (A2d). "Since last visit" moves +43, from 401 to 444 (A2e). No phantom chip afterwards (A2g).

Prod read-only probe on the Pi (`slim_rev_events` + `jobs` via `file:…jobs.db?mode=ro`; ids and timestamps only):
- jobs created per hour on 2026-12-07 UTC: 10h 49, 11h 47, 12h 75, 13h 75, 14h 48;
- the last 512 revisions held 94 inserted ids (all created 13–14h UTC) and 0 deletes.

The screenshot was taken at 09:48 EST (14:48 UTC). With the list open for about an hour, 43 arrivals is consistent with the 48–75 per hour arrival rate. **Verdict: the number was plausible, not a counting bug.** The one count gap found is A8, below.

### Matrix (baseline)

| id | scenario | expected | actual | result |
|---|---|---|---|---|
| F1 | requests at sign-in (form) | 14 | 14 | pass |
| F2 | requests on reload | 10 | 10 | pass |
| F3 | reload CLS | 0 | 0 | pass |
| A0 | load: notice = Open jobs created after last visit | 400 | 400 | pass |
| A0b | load: one pill visible | 1 | 1 | pass |
| A1a–e | +1: "1 new job"; one pill; Show → +1 on top; chip gone; notice +1; CLS 0 | — | as expected | pass ×5 |
| A2a–g | +3 then +40: 3 → 43; stays 43; Show +43 on top, 0 dupes; notice +43; CLS 0; no phantom | — | as expected | pass ×7 |
| A3a–b | +2, one edited while waiting: "2 new jobs"; Show +2 with the new title | — | as expected | pass ×2 |
| A4a–b | +2, one deleted while waiting: "1 new job"; Show +1, deleted absent | — | as expected | pass ×2 |
| A5a–c | region India, 3 US + 2 India: "2 new jobs"; Show +2; clear → +5 total | — | as expected | pass ×3 |
| A6a–c | search "Zebra", 2 match + 3 other: "2 new jobs"; Show +2; clear → +5 | — | as expected | pass ×3 |
| A7a–b | region India, 2 US: no chip, list unchanged; clear → +2 | — | as expected | pass ×2 |
| **A8a** | new id with created_at 2026-11-20 (older than the last visit) | no "new job" chip; listed by date | **"1 new job"; Show put it at index 1259 (bottom)** | **fail** |
| A8b | same: notice unchanged | 459 | 459 | pass |
| A9a–e | notice Show = 459 rows; +2 → "2 new jobs"; Show → 461/461; "Show all"; restores | — | as expected | pass ×5 |
| B1a–b | Show while scrolled mid-list: anchor shift 0.0 px, +3, CLS 0 | — | as expected | pass ×2 |
| B2 | double-click Show: exactly +3, 0 dupes | — | as expected | pass |
| **C1a** | × on "3 new jobs" only dismisses | list 1268 | **1271 (× landed the 3 jobs)** | **fail** |
| C1b | after ×, no new jobs: chip stays away | none | none | pass |
| **C1c** | after ×, +1 more: chip shows the updated total | "4 new jobs" | **"1 new job"** | **fail** |
| C1d | Show after ×: all 4 in the list | 1272 | 1272 | pass |
| D3a–b | visible row edited: "List updated · Show"; Show applies it, size unchanged | — | as expected | pass ×2 |
| C3a–d | invalidate: "Job list changed · Refresh"; × quiet for that revision; newer invalidate re-shows; Refresh = 1 catalog request | — | as expected | pass ×4 |
| D2a–b | pending "2 new jobs" + invalidate → replaced (1 pill); Refresh lands the 2 | — | as expected | pass ×2 |
| D5a | hidden tab: requests | 0 | 0 | pass |
| **D5b** | visible again: chip catches up | ≤ 3 s | **5.15 s (2nd poll; the first stamp after return is stale-while-revalidate, then idle backoff)** | **fail** |
| E3a | chip role=status, × "Dismiss" | — | as expected | pass |
| **E3b** | Show accessible name | "Show 2 new jobs" | **"Show"** | **fail** |
| E3c | Tab order Show → ×; Enter on Show lands the jobs | — | as expected | pass |
| D8 | theme switch keeps chip | — | as expected | pass |
| D7 | 800 px: chip inside list column, 20 px | — | as expected | pass |
| D4 | reload with "1 new job" pending: job listed, no chip | — | as expected | pass |
| C2a–c | notice ×: gone, new-only off; survives reload; back next visit | — | as expected | pass ×3 |
| **D6a** | sign out with "2 new jobs" up, sign in as user2: chip right after sign-in | none | **"List updated" (user1's pending delta)** | **fail** |
| D6b | same, after load | none | none | pass |
| D6c | user2 notice uses user2's mark | < user1 | early none, then 278 (user1 476) | pass |
| D9 | `?job=` deep link | ≤ 1 pill, no chip | 1, none | pass |
| D10 | back / forward | ≤ 1 pill, no chip | 0 / 1, none | pass |
| **E2a** | notice count for 1,204 | "1,204 new" | **"1204 new"** | **fail** |
| E1 | singular | "1 new" | "1 new" | pass |
| F4 | console errors beyond the fixture `/api/session` 404 | 0 | 0 (7 console "Failed to load resource 404" = the 7 `/api/session` 404s) | fail as scored; harness filter bug, see note |

Note on F4: the first filter did not pair the generic console line "Failed to load resource: 404" with its `/api/session` URL. `errors` in `baseline-rest.json` holds exactly 7 × `http 404 /api/session` and 7 × that console line, and nothing else. The filter is corrected in `matrix.py`, so this is not a product failure.

### Defects (each gets its own change node)

1. **× lands the jobs** (C1a, C1c): `portal.js` `dismissLiveChip` calls `applyPendingLive`. The user meant "hide this", not "add them now". The next arrival then shows only the new job, which hides the fact that 3 more were added.
2. **Live chip survives sign-out / user switch** (D6a): sign-out runs `resetPortalLists`, which does not clear `liveDelta`, `liveRefresh`, `liveDismissedRev` or `liveInvalidRev`. The next user sees the previous user's pill.
3. **An old arrival is announced as a "new job"** (A8a): `newVisibleCount` counts any upsert not in the list. A resurfaced job (its status flipped back, older `created_at`) reads as "1 new job", but Show places it by date at the bottom, so nothing appears at the top. It also never counts in "since last visit" (A8b), so the two pills contradict each other.
4. **No thousands separator** (E2a): `bannerModel` builds `total + " new"`, and `paintLiveChip` builds `n + " new jobs"`.
5. **Show / Refresh accessible names** (E3b): the buttons read just "Show" and "Refresh", and nothing says what they act on.
6. **Catch-up on return** (D5b): the visibility handler polls once. If that stamp is stale, the next poll waits `idleLiveSyncDelay(streak)`, which is 2× the interval here and up to 4 × 60 s in prod. Poll freshness, not pill accuracy; separate node.

Design choices, recorded:
- Esc is not bound to dismiss a pill: Esc already closes the search suggestions, the Filters drawer and the detail view.
- Notice × turning new-only off is kept, so the filter never stays on without its only control.

## Addendum
