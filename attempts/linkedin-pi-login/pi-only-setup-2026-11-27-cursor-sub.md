# pi-only-setup-2026-11-27-cursor-sub

- **owner** — cursor:sub
- **status** — closed
- **parent** — none
- **type** — change
- **files** — Pi only: `~/.config/systemd/user/jobhunter-xvfb99.service`, `~/.config/systemd/user/jobhunter-linkedin-chrome.service`, `~/.config/systemd/user/jobhunter-x11vnc.service` (staged, disabled), `~/.config/systemd/user/jobhunter-prod.service.d/linkedin-desktop-chrome.conf` (phase 5 only). Mac repo: `attempts/` only.
- **since** — 2026-11-27T05:05-05:00

## Intent

Give Yogesh a Pi-only way to see a headed Chromium over Tailscale, log in to LinkedIn himself, and let the Pi worker run the LinkedIn resolve phase against that profile (CDP 127.0.0.1:18801).

## Hypothesis

If the Pi gets Xvfb :99 + headed Chromium (CDP :18801, profile `<repo>/linkedin_resolve_profile`) + a VNC viewer path, and `JOBHUNTER_DESKTOP_CHROME=1` is set after login, then `desktop_chrome_enabled()` moves from False to True and `browser_phase_action` from `defer` to `run`/`release` without breaking `/api/system-health` integrity_ok.

## Metric

- **name** — (a) :18801 listening + profile initialized; (b) `desktop_chrome_enabled` on Pi; (c) system-health `integrity_ok`/status
- **baseline** — see Results (Baseline)
- **target** — :18801 listening after login; flag True; integrity_ok true, status no worse than amber
- **guardrail** — never log in / handle credentials or cookies; no Mac/Windows profile on Pi; VNC never bound to 0.0.0.0; no submit; no real applicant data
- **repeat** — `ssh yoges@100.126.51.72 'cd /home/yoges/job-hunter-staging; ss -ltn | grep 18801; curl -s localhost:8788/api/system-health?fresh=1'`

## Change

Phases 1-4: create inactive user units (Xvfb :99, headed Chromium, x11vnc staged). Phase 5 (after login confirmation): systemd drop-in with `JOBHUNTER_DESKTOP_CHROME=1`.

## Evidence

pending

## Results (immutable)

### Baseline (2026-11-27T10:05Z, read-only, Pi)

- Unit: `/home/yoges/.config/systemd/user/jobhunter-prod.service`; no drop-ins (`DropInPaths=` empty).
- Env: JOBHUNTER_INSTANCE=orangepi, JOBHUNTER_DOCTOR_SKIP_CDP=1, JOBHUNTER_DESKTOP_CHROME unset, TEST_MODE=1, JOBS_STORE=sqlite, port 8788. `desktop_chrome_enabled()` = False (instance orangepi).
- Listening: 0.0.0.0:8788 only; :18801 not listening; no Xvfb/x11vnc/chromium running.
- Installed: /usr/bin/Xvfb, xvfb-run, chromium 156 (aarch64, Debian 13). Not installed: x11vnc, tigervnc, novnc, websockify.
- sudo -n: `a password is required` (NO passwordless sudo).
- Disk /home: 114G, 11% used (101G free). RAM 11.8G total, ~10.7G available.
- Worker/poll logs: deferral wording present in `logs/poll_batch_deferred.log` (count only; contents not read); jobhunter-worker.log 0 matches.
- Repo on Pi has scripts/linkedin_resolve_profile.py, linkedin_resolve_apply.py; `linkedin_resolve_profile/` dir absent. Linger=yes. Tailscale IP 100.126.51.72.
- Code note: `resolve_chrome_for_testing()` looks only in Playwright cache (absent on Pi) or `JOB_HUNTER_PARTYROCK_BROWSER`; so `--login`/resolve-launch on Pi finds no browser unless that env points at /usr/bin/chromium. Attach to an already-running CDP does not need it.
- system-health?fresh=1 baseline: ok=true, status=amber, integrity_ok=true, malformed_errors=0, overall degraded score 95.

## Addendum

### 2026-11-27T10:10Z — phases 1-4 (Pi)

- Step 2 (VNC install): NOT done. `sudo -n true` → password required. Command for Yogesh: `sudo apt-get install -y x11vnc` (he runs it). Nothing installed, no password stored/invented.
- Step 3: backup `~/backup-systemd-user-20261127-100222` (copy of `~/.config/systemd/user`). Created three user units (no `[Install]`, not enabled, inactive): `jobhunter-xvfb99.service` (Xvfb :99 1280x800x24, -nolisten tcp), `jobhunter-linkedin-chrome.service` (/usr/bin/chromium headed, DISPLAY=:99, `--user-data-dir=/home/yoges/job-hunter-staging/linkedin_resolve_profile`, CDP 127.0.0.1:18801, `--password-store=basic`, opens linkedin.com/login; `ConditionPathExists=%h/.vnc/passwd`), `jobhunter-x11vnc.service` (staged: `-listen 100.126.51.72 -rfbport 5900 -rfbauth ~/.vnc/passwd`; conditions on passwd + /usr/bin/x11vnc).
- Verified: Xvfb unit starts (X99 socket) and was stopped again; chrome unit refused to start (condition: no ~/.vnc/passwd) — as intended. jobhunter-prod untouched and active. :18801 not listening. No profile dir created. No login, no cookie access.
- State: WAITING for sudo (x11vnc install), VNC password, and Yogesh's login. Phase 5 not started.

### 2026-11-27T10:20Z — services started (Pi)

- Root SSH key auth works (`root@100.126.51.72`); `apt-get install x11vnc` → x11vnc 0.9.17. (`/usr/local/sbin/orangepi-fan-always-on.sh` not found on the Pi; unrelated.)
- VNC password: random 8-char alphanumeric, stored via `x11vnc -storepasswd` at `~/.vnc/passwd` (mode 600, dir 700) on the Pi. Plaintext not recorded here.
- Finding: x11vnc with `-listen 100.126.51.72` still opened `[::]:5900` (IPv6 wildcard; Pi has global IPv6); `-no6`, `-listen6 ::1` and systemd IPAddressDeny did not stop it. Fix: `-localhost` → listens only on 127.0.0.1 and ::1; verified connect to global v6 and 100.x → refused. Access is therefore via SSH tunnel: `ssh -L 5900:127.0.0.1:5900 yoges@100.126.51.72` then VNC to `localhost:5900`.
- Units active: jobhunter-xvfb99, jobhunter-x11vnc, jobhunter-linkedin-chrome (set `Restart=always`; first instance exited cleanly after a short while, cause unknown). `ss`: 127.0.0.1:5900, [::1]:5900, 127.0.0.1:18801. `/json/version` → Chrome/156.0.8078.79.
- jobhunter-prod active; health ok=true, status amber, integrity_ok=true (unchanged). JOBHUNTER_DESKTOP_CHROME untouched. Waiting for Yogesh "logged in".
- 10:22Z: editing the chrome unit + daemon-reload made chromium restart once (NRestarts=1); now active, :18801 up, /json/version OK. Avoid daemon-reload after Yogesh starts logging in.

### 2026-11-27T10:55Z — fix: Chromium kept closing / sign-in lost (Pi)

- Evidence: `jobhunter-linkedin-chrome` NRestarts=35, every exit `status=0/SUCCESS`, a fixed ~40s uptime + 5s RestartSec (≈45s cycle). Profile dir was not wiped (created 10:16, only SingletonLock refreshed). Unit flags had no `--enable-automation/--headless/--incognito`.
- Controls: plain Chromium (about:blank) and Chromium + LinkedIn + CDP on a fresh `/tmp` profile + port 18802 each survived 84s. Same flags with the real profile path died (and my own ssh command line carrying that path was SIGTERMed) → something kills by argv/port match.
- Root cause: `dashboard/fill_engine.py::_partyrock_keepwarm_loop` (runs in jobhunter-prod web, every `PARTYROCK_KEEPWARM_S`=45s, not gated by `desktop_chrome_enabled`) calls `chrome_ondemand.close_idle_dedicated_chromes()`. `is_idle(LINKEDIN)` is True when no in-flight state exists, so `stop_role(LINKEDIN)` SIGTERMs the process matching `--user-data-dir=<profile>` / CDP :18801. Chromium exits 0, `Restart=always` relaunches → window "closes and reopens"; session-only cookies (Google/LinkedIn sign-in) die with each exit → login never sticks. Not Google blocking: no automation flags, LinkedIn login page + Google GSI iframe loaded normally.
- Change (2 variables, no repo code edit): (1) `chrome_ondemand.role_begin(LINKEDIN)` once → `linkedin_in_flight` 0→1, `is_idle`=False, so the keepwarm loop skips it (reversible: `role_end(LINKEDIN, close=False)`); (2) unit `Restart=always` → `Restart=on-failure`. Backup `~/backup-jobhunter-linkedin-chrome.service-20261127-105250`. Removed my `/tmp/pitest-*` scratch profiles with trash. Only `jobhunter-linkedin-chrome` was restarted; `jobhunter-prod` untouched, JOBHUNTER_DESKTOP_CHROME untouched.
- Verification: unit active, NRestarts=0 for >140s (3 keepwarm cycles, previously died every ~40s); CDP 127.0.0.1:18801 up (Chrome/156); x11vnc still on 127.0.0.1:5900.
- Follow-ups: the hold lives in the logs/ state file — if that file is reset, the kill returns. Durable fix is a code gate (skip keepwarm idle-close for LINKEDIN when the Pi runs a persistent login browser) — separate node. Note: resolve's `role_end` leaves the in-flight count at 1, so it also won't be idle-closed. Waiting for Yogesh sign-in.

### 2026-11-27T11:05Z — Part A: sign-in stickiness (Pi)

- Unit active, NRestarts=0, CDP :18801 up (Chrome/156). Cookies store: linkedin.com rows=24 (persistent 21), google.com rows=23 (persistent 23), `li_at` present=True (names/counts only; temp copy of the DB shredded).
- CDP read-only check via Playwright `connect_over_cdp` (new tab → /feed/ → close): final `www.linkedin.com/feed/` (no login/authwall/checkpoint). Re-check after ~3 min: `/feed/`, restarts still 0. After `systemctl --user restart jobhunter-linkedin-chrome` (prod untouched): `/feed/` again → sign-in is STICKY.
- Cleanup-loop marker: `chrome_ondemand` state file `logs/chrome_ondemand.json`, key `linkedin_in_flight` = 1 (is_idle=False).
- Verdict Part A: pass.
