# needs-url-backlog-2026-11-27-cursor-resolve

- **owner** — cursor:resolve
- **status** — closed
- **parent** — none
- **type** — change
- **files** — `jobhunter/apply_resolve_drain.py`, `scripts/test_apply_resolve_drain.py`
- **since** — 2026-11-27T07:46-05:00

## Intent

Select open non-LinkedIn aggregator jobs the store unresolved predicate never returns, so the drip can resolve a real apply URL.

## Hypothesis

If the drain store selector also loads open jobs whose apply/job host is an aggregator omitted from the jobs.db unresolved predicate, then a newer Himalayas row is chosen before an older Adzuna row, a newer LinkedIn row still wins when the session is ready, and a live run of at most 5 unattempted Himalayas jobs writes at least 1 non-aggregator apply URL.

Belief this fork changes: n/a — root.

## Metric

- **name** — unattempted open Himalayas rows (source himalayas, empty `apply_resolve_status`, apply host himalayas.app) that gain a non-aggregator `apply_url`
- **baseline** — 115 unattempted; 0 of them have a non-aggregator apply URL. `needs_url_total` 1678 (1677 recovered, empty apply and job URL, resolve reason blank, quarantine `recovered-no-url`; 1 recovered Workday still flagged). Open non-LinkedIn aggregator apply URLs that are not `ok`: himalayas 115 (none), jobicy 12 (none), remoteok 5 (none), builtin `no_ats_host` 135, indeed `no_ats_host` 98, adzuna `challenge` 92. Measured 2026-11-27 on Pi `data/jobs.db` before the edit.
- **target** — fixture: newest Himalayas id before older Adzuna when the session is down; newest LinkedIn id before Himalayas when the session is ready. Live: at least 1 of ≤5 Himalayas jobs gets a non-aggregator apply URL. `needs_url` recovered stubs are not deleted.
- **guardrail** — never submit, never CAPTCHA, never guess EEO, no cookie/login read, do not delete healthy open jobs, do not lengthen the 90s drain interval, do not undo newest-first LinkedIn resolve or the closed-posting prune, LinkedIn drip stays on
- **repeat** — `scripts/test_apply_resolve_drain.py` `ApplyResolveDripTests.test_store_drip_includes_omitted_aggregator_hosts`; Pi count of himalayas rows with empty `apply_resolve_status`

Declare this block before the change. A target written after you see the result cannot support `pass`.

## Change

`select_unresolved_drain_candidates_from_store` also loads newest open jobs whose apply or job host is an aggregator the store unresolved SQL omits (Himalayas, Jobicy, Remote OK, and the other hints outside LinkedIn, Adzuna, Built In, and Indeed). Those rows join the existing newest-first sort. Terminal `ok` / `easy_apply` / `no_external` / `closed_posting` stay out. Drain interval stays 90s.

## Evidence

Verdict: pass. Live resolved apply URLs 0 → 2 (target at least 1). Unattempted Himalayas 115 → 110. Guardrail: held.

## Results (immutable)

Baseline, Pi `data/jobs.db`, 2026-11-27 before the edit. `needs_url` flag = 1678. Non-LinkedIn 1677, all `source=recovered`, status `discovered` 1674 / `applied` 3. Resolve reason blank 1676; `board_unwrap`/`ok` 1 (Workday host, flag still set). Empty apply and job URL 1676. Quarantine reason `recovered-no-url`, detail `quarantined: recovered-no-url unmatched after rematch`, created 2026-08. Those stubs were not deleted.

Open discovered non-LinkedIn still on an aggregator apply URL, by source and reason: adzuna `board_unwrap`/`ok` 175 (accepted hop), builtin `no_ats_host`/`failed` 135, himalayas `(none)` 115, indeed `no_ats_host`/`failed` 98, adzuna `challenge`/`failed` 92, indeed `low_confidence`/`failed` 61, builtin `low_confidence`/`failed` 57, adzuna `(none)` 35, jobicy `(none)` 12, indeed `(none)` 7, remoteok `(none)` 5, builtin `builtin_apply_unresolved`/`failed` 4, rss_feeds `(none)` 4. Store unresolved SQL (`linkedin.com`, `adzuna`, `builtin.com`, `indeed.com`, or `unresolved_apply_url`) returned 1360 open rows: linkedin 806, builtin 199, adzuna 178, indeed 163, flag-only 14. Himalayas created 2026-11-27T12:19:53Z were newer than the newest unresolved LinkedIn at 2026-11-27T10:01:35Z and still had an empty resolve status. Drain state at 2026-11-27T12:41:01Z: enabled, `linkedin_drip` true, `session_ready` true, interval 90s, last enqueued 3, pending 1360. `JOBHUNTER_LINKEDIN_DRIP=1`.

Dry board probe of 5 newest distinct Himalayas companies: `search_ats_boards` hits 2/5, hosts `job-boards.greenhouse.io`. No write.

Change deployed after backup `jobhunter/apply_resolve_drain.py.bak-20261127T124652`. Live `resolve_job_id` write, `linkedin_session=False`, empty SERP, at most 5 unattempted Himalayas (one per company slug):

- `launchdarkly` high `ats_board_api` `ok` host `job-boards.greenhouse.io` captcha false
- `mingle-healt` low `no_ats_host` `failed` host still `himalayas.app`
- `grafana-labs` high `ats_board_api` `ok` host `job-boards.greenhouse.io` captcha false
- `byline-fyi-d` low `no_ats_host` `failed` host still `himalayas.app`
- `mercor-ai-sa` low `no_ats_host` `failed` host still `himalayas.app`

RESOLVED 2 of 5. After: himalayas empty resolve status 110; himalayas open with greenhouse apply URL and `ok` = 2; `needs_url` 1678; rows deleted with `updated_at` >= 2026-11-27T12:46:00 = 0. Fixture test `test_store_drip_includes_omitted_aggregator_hosts`: session down order `hima`, `adzuna-old`; session ready order `li-new`, `hima`. `.venv/bin/python -m pytest scripts/test_apply_resolve_drain.py` → 31 passed. `_DEFAULT_INTERVAL_S` 90.0.

One `systemctl --user restart jobhunter-prod.service` while ActiveState was active/running (not already restarting). After restart MainPID environ `JOBHUNTER_LINKEDIN_DRIP=1`. `GET http://127.0.0.1:8788/api/system-health?fresh=1` HTTP 200, `ok` true, `status` green, `integrity_ok` true, `overall.score` 100, `needs_url_total` 1678. NRestarts 0, SubState running.

## Addendum
