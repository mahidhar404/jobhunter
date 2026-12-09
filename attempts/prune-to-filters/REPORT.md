# Prune vs filters

Hard deletes are system-wide and always on. Personal fit is a per-user hide in the filters popup. Rows are soft-deleted (`status=deleted` plus a reason). They are not removed from `jobs.db`.

## Still a hard prune

| Reason | When |
| --- | --- |
| Age ≥ 15 days | Exact `date_posted`, or the `~` fallback when no exact day. Day 15 drops, day 14 stays. `created_at` is never the age. |
| No usable URL | After the existing apply-url / ATS projection. No `http(s)` apply or listing URL. |
| No job description | After JD backfill, not at the first insert. Empty plain text, `jd_full`, and description. |
| Duplicates | Existing dedup at ingest/scrape. A new URL for the same company + title still folds into an existing deleted tombstone for `management_track`, `non_us_location`, `stale_listing`, or `excessive_yoe`. Fresh listings are not deleted for those personal reasons. |

Also still global, and not personal-fit filters: `not_relevant` (catalog is AI/ML/data), `closed_posting` (dead ATS, opt-in liveness), `easy_apply` on the existing finalize path, test rows, empty company, and the URL blocklist. `unresolved_apply_url` stays an optional prune checkbox, off by default.

Scout `job_type=fulltime` and the Built In experience-band skip are fetch limits. They do not delete rows that already exist. The Excel tracker company list no longer drops listings at ingest.

## Now filters (hide, not delete)

Clearance, YOE ≥ 6 (including the `~` YOE fallback), citizenship / ITAR, management / seniority titles, non-US location, part-time / temp / intern / freelance, and companies already applied to. Unchecking a prune checkbox cannot turn these back into deletes. They are not in the prune dialog.

Region on a fresh load is All, unless a saved favorite says otherwise.

## Favorites

In the filters popup:

1. Set the hides and other filters you want.
2. **Save** under Favorites (portal) or Saved presets (OmniDex). Name it.
3. **Set default** on one favorite, or **No filter default** so a fresh load starts with no filter.
4. **Apply**, **Rename**, and **Delete** work from that list.

A fresh page load applies that user's default favorite. It does not restore the last ad-hoc filter. Presets live in `user_portal.db` (`filter_presets`): portal scope `user:<id>` via `/api/u/filter-presets`, OmniDex scope `omnidex` via `/api/filter-presets`.

## Pi counts (2026-12-03)

Dry-run on discovered rows before the sweep:

- catalog rows that are not deleted/skipped/cancelled: **14692**
- discovered: **14634**
- would move for age ≥ 15: **9136** (all of them were `~` fallback only; none had an exact `date_posted`)
- would move for missing URL: **0**
- would move for missing JD: **83**

Applied those as `status=deleted` (not a row wipe). Today's stamps: **9136** `stale_listing`, **83** `missing_jd`. URL tombstones for those 9219 rows were written in one batch (28505 URL keys). A later read showed **5442** discovered, **57** applied, **1** active, **38735** deleted. Poll kept ingesting during the sweep, so the live discovered count is not `14634 - 9219`.

`jobhunter-prod.service` (user) was restarted after the code sync and was active after the sweep.

Targeted rsync only. No whole-dashboard copy.
