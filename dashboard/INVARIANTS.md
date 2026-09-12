# OmniDex invariants (dashboard)

Short properties the regression gate protects. Fix with `dashboard/test_*` + re-run the gate.

1. **Queue tab state** — switching Open / Applied / In Progress / Stuck preserves selection, list `scrollTop`, and expanded company groups (`queueViewStateByQueue`).
2. **Company group + date sort** — `buildSortedGroupEntries` ranks groups via `compareByPosted` on each group's newest row; single-job companies are not buried by Map insertion order.
3. **Posted honesty** — list age / Today filter use `date_posted` or `date_posted_fallback` only (never `created_at` for display age).
4. **Discovery abort** — abort / stuck prune ends with `running=False` and respects `abort_requested` (no zombie Discover).
5. **Live particles** — Live Discovery particles come from real source count deltas only; no ambient / invented floaters (`LIVE_AMBIENT_*` must stay gone).
6. **Pipeline node metrics** — every architecture node shows in / → / ↓ counts; hover (or tap on phone) expands per-source detail. Live mode uses server `pipeline_counts` / `recent_routes` (not client ratio estimates).
7. **empty-deleted-reason** — `POST /api/jobs/empty-deleted-reason` scopes to deleted jobs matching the reason group and must not 500 on empty / missing payload.
8. **Soft delete** — `DELETE /api/jobs/<id>` soft-deletes; list/cache omit deleted unless the Deleted queue asks for them.
9. **Dedup freshness** — equal-ATS re-posts: fresher `date_posted` wins identity; older ATS URLs fold onto the winner; ATS still beats LinkedIn when ranks differ.
10. **Never-submit / dummy** — dashboard Start / resume-only paths must not submit applications; automation fixtures stay dummy-only (no real `profile.json` / credentials in tests).
11. **Post-tectonic handoff** — `_persist_compiled_resume_after_tectonic` must pass `fill_gen=` under `_lock` (never bare `_fill_run_stale(job_id)`); leaves `tailoring` → `navigating` when compile succeeds.
12. **Apply links → Brave** — apply/application anchors (`data-open-brave`) and CAPTCHA “Open Application” open via `open_url_in_brave` / `POST /api/open-url` (macOS: `open -a "Brave Browser"`), not raw default-browser `target=_blank` alone.
13. **Discovery chip count** — idle after success: `last_jobs_added`; idle after incomplete: `last_successful_jobs_added` with red `.incomplete` on `#stat-discovery-chip` (never show incomplete-run 0 over prior success); running: live `progress.added` with green breathing `.running`; never-run: `—`.
