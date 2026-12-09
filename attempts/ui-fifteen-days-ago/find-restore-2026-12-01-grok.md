# find-restore-2026-12-01-grok

- **owner** — cursor:ui-15d
- **status** — closed
- **parent** — none
- **type** — measure
- **files** — none
- **since** — 2026-12-01T13:52-05:00

## Intent

Find one OmniDex `index.html` from about 2026-11-14 to 2026-11-20 and restore it only if it is a real mid-November UI.

## Hypothesis

If a carefully designed `index.html` with mtime or commit date in 2026-11-10..2026-11-22 exists on Mac git, Pi, or Windows, then the mid-November candidate count moves from unknown to at least 1 without deploying a known-wrong UI.

Belief this fork changes (forks only): n/a — root.

## Metric

- **name** — mid-November OmniDex shell candidates (`index.html` size > 50KB, date 2026-11-10..2026-11-22, not the rejected Nov 23 / Nov 27 / Oct 13 sources)
- **baseline** — this node is the baseline
- **target** — >= 1 candidate safe to restore
- **guardrail** — never submit, never CAPTCHA, never guess EEO, no autofill edits, no deploy of a rejected UI
- **repeat** — `git log --all --since=2026-11-01 --until=2026-11-25 -- dashboard/static/index.html`; Pi `find /home/yoges -name index.html`; Windows working tree mtime plus `vssadmin list shadows`

## Change

none

## Evidence

blocked. Mid-November shell candidates 0 (target >= 1). Guardrail: held. No deploy.

## Results (immutable)

Searched 2026-12-01. No `dashboard/static/index.html` with a date inside 2026-11-10..2026-11-22.

Mac git: `git log --since=2026-11-01 --until=2026-11-25 -- dashboard/static/` empty on this branch and `--all`. Latest committed shell is `c27b451` 2026-10-13 blob `1c37040cb938d18e012241092e06e19a1056b42a` size 156862 (feature-experimentation, origin/main). Older blobs only: 2026-09-21 size 152948; 2026-09-04 blob `c62e55e5b53959cc4cf69810f2499a381f07fa91` size 151864 (arch/portable-runtime, cursor/audit-roi-upgrades, cursor/tagging-precision, Windows stashes 0–5); 2026-09-01 blob `ce991c026cc22ef4a53006c20ff5948be4d0ce5b` size 150550 (cursor/continuous-poll, cursor/user-sign-in); 2026-08-31 blob `10b57d5c5f4a00f7b7e5e4bea1add503db9ad856` size 144646 (cursor/jobs-sqlite). Stashes 6–7 size 151073; 8 size 99289; 9–10 size 74606. No November commit. Cursor local history for this path ends 2026-09-03. No Time Machine local snapshots. No memory files for 2026-11-14..20.

Pi SSH yoges@100.126.51.72: no Tailscale login wall. Git log same as Mac (HEAD `c27b451`). No mid-Nov `index.html`. Only in-window HTML hit: `scripts/fixtures/partyrock_play_app.html` 2026-11-20 size 5771 (not OmniDex). Candidates:

- `/home/yoges/backup-unified-deploy-20261201-121022/dashboard/static/index.html` mtime 2026-11-27 size 188527 sha1 `7984de210cdf6c454fd75dcd83deb958f2cc7d11`
- `/home/yoges/backup-ui-baseline-181713/dashboard/static/index.html` 2026-12-01 size 191917 sha1 `eca0650b199b3b088841366979083e6fba8ef66b`
- `/home/yoges/backup-ui-winport-184656/dashboard/static/index.html` 2026-12-01 size 192046 sha1 `1deaf6163d91b123c2d15c4f30ee6e1b5d9a691e`
- live staging `index.html` 2026-12-01 size 196988 sha1 `c19c792761c957bad45f89f3f980a263131ae84d`

Windows SSH: working tree `C:\Users\yoges\job-hunter\dashboard\static\index.html` mtime 2026-11-23 10:41 size 182747 content sha1 `abd2851317f89d2a0ec6fb38af86880430770c0d` git hash-object `65ead81ee5178739a78fcf5d1b2cdb53ec1ddd74`. Same bytes in shadow copy HarddiskVolumeShadowCopy3 (created 2026-11-28). Oldest shadow is 2026-11-28; no mid-Nov shadow. Cursor History on Windows is empty. Desktop/OneDrive/tmp/overlay have no second OmniDex shell. In-window static files that are not the shell: `discovery-pipeline.js` 2026-11-19 11:15 size 128719; `filters_snapshot.js` 2026-11-19 11:04 size 10721.

All large shells share title OmniDex, `ops-shell` / `ops-header`, CSS vars `--bg` `--panel`. Nov 23 adds `satellite-skip-link` and `beta-badge` versus Oct 13. Rejected by the task: Nov 23 Windows, Nov 27 Pi, Oct 13 git. Nothing else is a mid-November crafted shell. Stopped without restore or deploy.

## Addendum
