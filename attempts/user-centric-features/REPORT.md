# User-centric portal features

Question, node, verdict, metric: `attempts/user-centric-features.md`, node `ship-extras-2026-12-03-cursor-grok47-ux`, **pass**, 16/16 features. Tests: 6 pytest passed (`test_user_job_notes.py`, `test_user_job_files.py`, `test_portal_resume.py`) and `node dashboard/test_portal_extras.js`.

## Research used

- [waddington/job-application-tracker](https://github.com/waddington/job-application-tracker) — notes, follow-up dates, and the exact CV kept on the application. No outbound mail.
- [tchan102/JobTrack](https://github.com/tchan102/JobTrack) — keyboard list, notes, next-action date, archive with a way to show archived rows again.
- [CuplexUser/JobTrack](https://github.com/CuplexUser/JobTrack) — same-company similarity called out in words, not a match percent. Similar titles are not auto-deleted.
- [kaylaehman/jobtrail](https://github.com/kaylaehman/jobtrail) — free-text notes on the open job.

Personal OmniDex (`index.html`) does not load this bundle. A signed-out call to `/api/u/extras` is 401 and writes nothing.

## How to try

Sign in at `/portal`. Hard-refresh so `portal_extras.js?v=user-centric-4` loads.

| Feature | Try |
| --- | --- |
| Match reasons | Set region, YOE, pay, or a skill word in search. The row shows those facts only. An empty filter shows no reason line and no percent. |
| Widen / tighten | A filter that matches nothing shows **Widen** with the count you would get back. At 250+ rows, **Tighten** offers one unused constraint. |
| Hide seen / dismissed | **Hide** on a row. **Show hidden** brings dismissed rows back. **Hide opened** hides roles you have opened. |
| New since last visit | Leave and come back in a new tab. A banner counts new rows. **N new** filters to them. Dismiss hides the banner only. |
| Similar jobs | Open a role. Up to 5 others from the same company or with a shared skill tag. |
| Company follow | **Follow company**. Cards from that company show `N open` while it has Open roles. |
| Notes, checklist, reminder | On the open role. They save to your portal account. |
| Keyboard | `j` / `k` move, `f` focuses search, `c` copies the description, `m` toggles the job map. Keys do nothing while a field is focused. |
| Empty state | The list explains that widening one filter is the next step. |
| JD quality | **Structured**, **Wall of text**, **No JD**, or **Has note**. No chip until there is a real signal. |
| Duplicate | **Also on Indeed** only when a second source name is already stored. A URL alone does not invent a source. |
| Export | **Export CSV** downloads the filtered Open list. Formula-like titles are prefixed. |
| Stale | Rows older than 7 days are slightly dimmer. Unknown dates stay full strength. |
| Hidden by filters | **Filters hide N** opens a short drawer. The number is queue size minus hidden-by-you minus shown. |
| Share filter | **Copy filter link** stores a short code. **Copy filter JSON** copies the filter only. Email-like search text is dropped. |
| Per-job resume and JD | On the open role, **Files** (actions) or **Files for this role** (above Similar/Notes). PDF or DOCX resume, and PDF, DOCX, or TXT posting. Download and Remove. Another account cannot read them. |

## Deploy

Orange Pi `/home/yoges/job-hunter-staging`. Portal shell references `/portal_extras.js?v=user-centric-4` (Files discoverability bump 2026-12-04).
