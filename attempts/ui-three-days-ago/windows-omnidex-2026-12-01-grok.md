# windows-omnidex-2026-12-01-grok

- **owner** — cursor:ui-win
- **status** — open
- **parent** — find-and-restore-2026-12-01-grok
- **type** — probe
- **files** — none (read-only until a richer Windows static tree is confirmed)
- **since** — 2026-12-01T13:32-05:00

## Intent

Find the Windows OmniDex static tree and report whether it is richer than the Pi and Mac copies from ~2026-11-28.

## Hypothesis

If the Windows checkout at `C:\Users\yoges\job-hunter\dashboard\static` is reachable read-only, then its index.html and app.js mtime, size, and feature markers differ from the Pi live files (index md5 `8228c385`, app.js md5 `460c89b0`) enough to name a richer source, without starting Windows `:8787` or touching autofill.

Belief this fork changes: the richer UI still exists on the Windows disk even though Mac git, Pi backups, and the Nov 27 palette do not hold it.

## Metric

- **name** — Windows static inventory vs Pi (path, mtime, size, md5, feature-marker presence)
- **baseline** — Mac and Pi already match (`index` 8228c385, `app.js` 460c89b0); no Nov 28–30 copies on those hosts
- **target** — a dated Windows path with mtime/size/md5 and a feature-marker diff, or a single documented unblock step if the host cannot be read
- **guardrail** — do not start `python -m jobhunter start` on Windows or Mac; do not read secrets, resumes, listings, or cookies; do not submit, solve CAPTCHA, or guess EEO
- **repeat** — `ssh -i ~/.ssh/jobhunter_win -o BatchMode=yes -o ConnectTimeout=8 yoges@100.105.181.12` then stat/md5 of `dashboard\static\index.html` and `app.js`; compare to Pi `md5sum`

## Change

none

## Evidence

Verdict: partial. Windows static inventory exists and differs from Pi, but it is an older mixed tree (2026-11-23), not a richer ~2026-11-28 source. Nothing copied or deployed. Guardrail: held (Windows `:8787` stayed closed; no `jobhunter start`; no secret files read).

passed: SSH read of `C:\Users\yoges\job-hunter\dashboard\static`. failed: no Nov 28–30 UI and no richer tree to restore. next: stop.

## Results (immutable)

2026-12-01 read-only. Host `spiderman` Tailscale `100.105.181.12` is active (direct `10.0.0.110`). `ssh -i ~/.ssh/jobhunter_win -o BatchMode=yes yoges@100.105.181.12` succeeded. Ports: 22 open, 445 open, 3389 closed, 8787 closed. Dashboard was not started.

Windows checkout `C:\Users\yoges\job-hunter`, branch `feature-experimentation`, HEAD `51f2148` 2026-10-13. `git log --since=2026-11-25` empty. Stashes are 2026-08-09 through 2026-09-14. No `dashboard\static` `*.bak`. WSL `ext4.vhdx` last write 2026-09-25 (not mounted). Overlay tree `C:\Users\yoges\job-hunter-overlay-aside-20260904` is 2026-09-04. No `index.html` under `C:\Users\yoges` newer than 2026-11-24 at depth 5.

| file | Windows | Pi live |
| index.html | 182747 bytes, 2026-11-23 10:41, md5 `64ce5093124f84031bd81a0a25424aeb` | 192046 bytes, 2026-12-01 18:17Z, md5 `8228c385e0671f635e9cd05d657496ce` |
| app.js | 575885 bytes, 2026-11-23 10:08, md5 `9064f54cac032943d55bb99cf0e227d6` | 572755 bytes, 2026-12-01 17:40Z, md5 `460c89b014a44e2b0d8a11548bbbdbac` |
| omnidex-beta.js | 5839 bytes, 2026-11-23 10:08 | 7838 bytes, 2026-11-23 16:22 |

Mac matches Pi on index.html and app.js (same md5 and size).

Feature diff (ids/functions): Windows still has `data-beta-feature` gates, ops-preset controls, deleted-queue, and app.js helpers for dupes, keyword-gap, and deleted queue (34 functions only on Windows). Pi/Mac have theme toggle, system-health panel, employer popover, and beta toggles in app.js (39 functions only on Mac). `highlightSearchInText` is 17 on both app.js. Windows has no `theme-toggle`. Pi also has `portal.html`, `portal.css`, `theme.css`.

Not copied. Not deployed. Windows is older and mixed, not a richer ~Nov 28 UI.

## Addendum
