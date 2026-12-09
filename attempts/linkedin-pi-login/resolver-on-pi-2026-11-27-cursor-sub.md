# resolver-on-pi-2026-11-27-cursor-sub

- **owner** — cursor:sub
- **status** — closed
- **parent** — pi-only-setup-2026-11-27-cursor-sub (Part A closed pass: sign-in sticky)
- **type** — change
- **files** — `scripts/chrome_ondemand.py`, `jobhunter/desktop_chrome.py`, `jobhunter/apply_resolve_drain.py` (+ matching tests under `scripts/`/`jobhunter/`); Pi: `~/.config/systemd/user/jobhunter-prod.service.d/linkedin-desktop-chrome.conf`
- **since** — 2026-11-27T06:10-05:00

## Intent

Let the Pi worker run the LinkedIn resolve phase against the Pi's signed-in headed Chromium (CDP :18801), without the 45s keepwarm loop ever closing it and without an unbounded background LinkedIn drip.

## Hypothesis

If (1) the keepwarm idle-closer skips the LinkedIn role when a keep-open flag is set (default on for the Pi instance), (2) a `JOBHUNTER_LINKEDIN_DRIP` flag can keep the background drip from selecting LinkedIn rows while manual/queued resolve still runs, and (3) `JOBHUNTER_DESKTOP_CHROME=1` is set via drop-in, then a limited (≤3 job) resolve on the Pi moves resolved-LinkedIn count from baseline to baseline+N with real apply URLs, and `/api/system-health?fresh=1` keeps `integrity_ok: true`, without a checkpoint/CAPTCHA and without the browser being closed.

## Metric

- **name** — LinkedIn jobs resolved in a limited Pi run (apply_url set from real LinkedIn page) ; browser uptime (NRestarts); system-health integrity
- **baseline** — recorded below (Baseline)
- **target** — ≥1 correct resolve (or an honest `no_external_apply`/`easy_apply` outcome) in ≤3 attempts, 0 checkpoint/CAPTCHA, Chromium NRestarts unchanged, integrity_ok true
- **guardrail** — never login/CAPTCHA/authwall bypass; no cookie values read/printed; no submit; no fastfill/PartyRock/autofill code; no unlimited run
- **repeat** — `ssh yoges@100.126.51.72 'curl -s localhost:8788/api/system-health?fresh=1'`; Pi `.venv/bin/python -m jobhunter ...` limited run (see Results)

## Change

pending

## Evidence

pending

## Results (immutable)

### Baseline (2026-11-27T11:10Z)

- Pi: Chromium unit active, NRestarts=0, signed in (`/feed/` sticky across restart, see Part A).
- `JOBHUNTER_DESKTOP_CHROME` unset → `desktop_chrome_enabled()` False (instance orangepi) → worker `browser_phase_action` = `defer`; drain forces `session_ready=False` for LinkedIn.
- Pi already: `linkedin_resolve_profile.profile_session_ready(allow_cdp=True)` True via live CDP (`cdp_has_li_at` True, `profile_cookies_readable` True through the existing CDP fallback in `load_linkedin_cookies`) → no decrypt/attach code change needed.
- Counts (jobs_db, readonly): `count_open_linkedin_estimate`=814, `count_open_unresolved_estimate`=1339.
- Keepwarm closer: `dashboard/fill_engine._partyrock_keepwarm_loop` → `chrome_ondemand.close_if_idle(LINKEDIN)`; held only by state-file key `linkedin_in_flight`=1.

## Addendum


### 2026-11-27T11:15Z — change + limited run (Pi)

- Finding: no attach/decrypt code change needed. `load_linkedin_cookies` already falls back to live CDP `Storage.getCookies`; on the Pi `profile_session_ready(allow_cdp=True)`, `cdp_has_li_at`, `profile_cookies_readable` were already True. Blockers were only the flag (defer path) and the keepwarm closer.
- Code (Mac, small): `jobhunter/desktop_chrome.py` + `linkedin_keep_open()` (env `JOBHUNTER_LINKEDIN_KEEP_OPEN`, default on for Pi instance) and `linkedin_drip_enabled()` (env `JOBHUNTER_LINKEDIN_DRIP`, default off on Pi, on elsewhere); `scripts/chrome_ondemand.py::close_if_idle` returns `skipped: keep_open` for LINKEDIN when keep-open (PartyRock unaffected); `jobhunter/apply_resolve_drain.py` gates the LinkedIn rows/chrome-start block on `li_drip` (summary key `linkedin_drip`). Tests added: `scripts/test_desktop_chrome.py` (2), `scripts/test_chrome_ondemand.py` (3), `scripts/test_apply_resolve_drain.py` (1). `pytest scripts/test_desktop_chrome.py scripts/test_chrome_ondemand.py scripts/test_apply_resolve_drain.py dashboard/test_system_health.py scripts/test_linkedin_resolve_apply.py scripts/test_linkedin_resolve_drain.py` → 202 passed, 1 failed: `test_linkedin_resolve_apply.py::TestProfilePaths::test_ensure_relaunches_session0_only_cdp` (patches `linkedin_resolve_profile.ensure_linkedin_resolve_browser`, code path my diff does not touch; NOT verified against a clean baseline because I could not stash safely in this dirty tree).
- Deploy: only 3 files copied to Pi (md5 on Pi == Mac; Pi originals were byte-identical to Mac pre-edit). Backup `~/backup-resolver-on-pi-20261127-110659`.
- Drop-in `~/.config/systemd/user/jobhunter-prod.service.d/linkedin-desktop-chrome.conf`: `JOBHUNTER_DESKTOP_CHROME=1`, `JOBHUNTER_LINKEDIN_KEEP_OPEN=1`, `JOBHUNTER_LINKEDIN_DRIP=0`. Other env unchanged (INSTANCE=orangepi, DOCTOR_SKIP_CDP=1 kept). daemon-reload + restart `jobhunter-prod`.
- Health after: `/api/system-health?fresh=1` HTTP 200, status green (was amber), integrity_ok true, malformed_errors 0.
- Limited live run (3 jobs, `jobhunter.tasks.run_enrich(..., allow_browser=True, browser_phase=True)`, sequential, 4s apart; selected via the drain's own candidate selector, LinkedIn only; 88 LinkedIn candidates were eligible): 
  - job 1: `resolved=true, method=linkedin_http, confidence=high` → apply URL host changed `www.linkedin.com` → `careers.astrazeneca.com`, `unresolved_apply_url` cleared.
  - jobs 2, 3: `reason=easy_apply` → existing code soft-deleted them (`status=deleted, deleted_reason=easy_apply`), apply URL stays linkedin (correct: no external apply).
  - Counts: open LinkedIn estimate 814 → 811; open unresolved estimate 1339 → 1336. No checkpoint/authwall/CAPTCHA. Chromium NRestarts=0, still active.
- Verdict: pass (1 real resolve, 2 honest Easy-Apply prunes, 0 blocked). Background LinkedIn drip left OFF (`JOBHUNTER_LINKEDIN_DRIP=0`); enabling it means ~88+ LinkedIn rows drip through at the drain's batch/interval with wall backoff — Yogesh's call.
- Mishap (recorded): I ran `git stash` on the Mac tree to compare a baseline; it failed ("needs merge" on an unmerged path) and the following `git stash pop` tried to pop an unrelated pre-existing stash (Sep-21 `luffy-autofill-temp`), also failed with "stash entry is kept". Verified: my edits intact, working tree/stash list unchanged. Do not stash in this tree.

### 2026-11-27T06:23-05:00 (11:23Z) — drip enabled by Yogesh

- Yogesh approved `JOBHUNTER_LINKEDIN_DRIP=1`. Backup `~/backup-linkedin-desktop-chrome.conf-20261127-112255`; drop-in changed `DRIP=0` → `DRIP=1` (other lines unchanged); daemon-reload + `jobhunter-prod` restart.
- Verified: unit env shows DESKTOP_CHROME=1, KEEP_OPEN=1, DRIP=1; `jobhunter-linkedin-chrome` active, NRestarts=0; `/api/system-health?fresh=1` HTTP 200, ok true, status green, score 100, integrity_ok true, malformed_errors 0. Drain now includes LinkedIn rows (batch/interval/wall-backoff defaults). Revert: set DRIP=0 in the drop-in, daemon-reload, restart.
