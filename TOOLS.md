# TOOLS.md - Local Notes

Skills define _how_ tools work. This file is for _your_ specifics — the stuff that's unique to your setup: camera names and locations, SSH hosts and aliases, preferred TTS voices, speaker/room names, device nicknames, anything environment-specific.

## Production run (native Windows — the ONLY prod)

| Role | Device | What runs |
|------|--------|-----------|
| **Server (source of truth)** | Windows 10 `C:\Users\yoges\job-hunter` · `.venv-win` · Tailscale `100.105.181.12` · LAN `10.0.0.110` | **JobHunterNativeStart** (web `:8787` + poll + worker), `data\jobs.db` (SQLite), Discover, **PartyRock** (ChromePartyRock) |
| **Fill client** | Mac · Tailscale `100.88.62.64` | `scripts/run_fill_worker_supervised.sh` on `:8791` (headed fast_fill only) |
| **UI thin client** | Mac Desktop **OmniDex** · phone | Opens `https://spiderman.tail393012.ts.net` — does **not** start a Mac-local dashboard |

**This host (Windows native):** Task Scheduler `JobHunterNativeStart` (InteractiveToken; AtStartup + AtLogon + SessionUnlock — **no 5-min calendar repeat**) → `scripts\windows_jobhunter_start.bat` (loads `logs\dashboard.env` + `logs\fill-worker.env` + `logs\fill_worker_token`; skip only if `/api/build` is ours; if lock held and build is down: `python -m jobhunter stop` then start) → `.venv-win\Scripts\python.exe -m jobhunter start`.

**After reboot while Yogesh is away:** Chrome Remote Desktop dies at the Windows password screen (do not store the login password / auto-unlock). SSH still works: `ssh -i ~/.ssh/jobhunter_win yoges@100.105.181.12` — OpenSSH Server + Tailscale are Automatic LocalSystem and come up without a desktop. OmniDex (`https://spiderman.tail393012.ts.net`) comes back via S4U task `JobHunterNativeRecover` (no stored password; runs the same bat at startup + **every 10 min** — the only periodic probe). If `:8787` is still down: text us, then from SSH `powershell -NoProfile -ExecutionPolicy Bypass -File C:\Users\yoges\job-hunter\scripts\windows_jobhunter_recover.ps1` or `schtasks /Run /TN JobHunterNativeRecover`. `schtasks /Run /TN JobHunterNativeStart` only works after an interactive login. Do not recreate or enable `JobHunterWSLWatchdog`. CRD unattended host (`chromoting` Automatic + `ProgramData\...\host.json`) stays installed; we cannot finish Google PIN UI over SSH. CRD may still fail at the lock / Winlogon screen.

**Remote Desktop (password screen):** Settings are on (`fDenyTSConnections=0`, NLA `UserAuthentication=1`, `TermService` Automatic) with firewall rule `JobHunter RDP Tailscale only` — TCP **3389** inbound, **Private** profile only, local `100.105.181.12`, remote Tailscale CGNAT `100.64.0.0/10` (not Public, not `0.0.0.0`). This PC is **Windows Home** (`EditionID=Core`), so Microsoft **does not bind 3389** and Windows App / Microsoft Remote Desktop **cannot** type the password until the SKU is Pro (or higher). After a Pro upgrade, from Mac/iPhone: install **Windows App** (App Store; formerly Microsoft Remote Desktop) → connect to `100.105.181.12` (Tailscale must be on) as `spiderman\yoges` (or `yoges`) with the existing Windows password. Do not enable auto-logon / `DefaultPassword`. Do not store the Windows password in Task Scheduler.

**Trampoline:** `.venv-win\Scripts\python.exe` is a venv stub that stays parent of `Python311\python.exe`. That pair is **one process tree** — never taskkill one as a leftover duplicate. Stop only with `python -m jobhunter stop`.

**continuous_poll singleton:** only one poll instance per install. Lock: `logs\run_locks\continuous_poll.lock` (+ `.pid`). Second `continuous_poll.py` or Recover/supervisor spawn exits/skips (exit 0). Stale lock from a dead PID is reclaimable. Verify on Windows (expect **0 or 1 pair**, never >1; pair = venv stub + Python311):

```powershell
Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like '*scripts*continuous_poll.py*' } | Select-Object ProcessId, CommandLine
Get-Content C:\Users\yoges\job-hunter\logs\continuous_poll_enabled.json
Get-Content C:\Users\yoges\job-hunter\logs\run_locks\continuous_poll.pid
```

Pref Off → 0 pairs. Pref On → 1 pair. Do not flip `JOBHUNTER_CONTINUOUS_POLL` default. Do not kill ChromePartyRock.

**WSL is rollback only — never start it for prod.** Keep Ubuntu installed (and `data\jobs.db.bak-*`) for rollback, but do **not** `wsl` / start Ubuntu, do **not** start `jobhunter-dashboard` / `jobhunter-poll` / `jobhunter-worker`, do **not** run `python -m jobhunter start` inside WSL, and do **not** recreate `JobHunterWSLWatchdog` or `jobhunter_wsl_*.bat` keepalive loops. Prod tasks are `JobHunterNativeStart` + `JobHunterNativeRecover` only. Do **not** run `python -m jobhunter start` on Mac while Windows owns `jobs.db`. `%USERPROFILE%\.wslconfig` `vmIdleTimeout` is `60000` — never `-1` (that pins ~6GB idle). `wsl --manage Ubuntu --set-sparse` is VHD compaction, not autostart; skip it. Windows has no separate “don’t auto-start Ubuntu” knob; Windows Terminal default profile is PowerShell and has no `startOnUserLogin` — leave Terminal alone. If `vmmemWSL` is present while native `:8787` already returns 200, `wsl --shutdown` (do not uninstall the distro or WSL itself).

`JOBS_STORE=sqlite` in prod. Leave `JOBS_JSON_EXPORT` unset (dual-write thrash). Intentional backup: `.venv-win\Scripts\python.exe scripts\jobs_db.py export`. Keep `data\jobs.db.bak-native-*`.

**Canonical repo:** `/Users/job/Projects/job-hunter` (Mac edit tree). Runtime is Windows `C:\Users\yoges\job-hunter` — not WSL `/home/yoges/job-hunter`.

**Clients:** `https://spiderman.tail393012.ts.net` (Tailscale Serve → Windows `:8787`). Verify: `curl -sf https://spiderman.tail393012.ts.net/api/build`.

**Chrome (Windows):** `JobHunterLinkedInLogin` → ChromeLinkedInResolve **`:18801`** (still Windows Chrome). PartyRock = `ChromePartyRock` on demand. Regular Chrome is unrelated.
Fill worker URL on Windows: `JOBHUNTER_FILL_WORKER_URL=http://100.88.62.64:8791` (loaded by `windows_jobhunter_start.ps1` from `logs\fill-worker.env` / `logs\dashboard.env`; token from `logs\fill_worker_token` — never commit).
Mac LaunchAgent: `scripts/com.jobhunter.fill-worker.plist`
Device map: `ARCHITECTURE.md`. Debt: `TECH_DEBT.md`.

**Rollback to WSL** (last resort only — never for prod): stop `JobHunterNativeStart`, then enable WSL units + portproxy + watchdog:

```bash
wsl -d Ubuntu -u yoges -- ~/job-hunter/scripts/install_wsl_systemd.sh
wsl -d Ubuntu -u yoges -- sudo systemctl start jobhunter-dashboard jobhunter-poll jobhunter-worker
# elevated PowerShell on Windows:
#   powershell -ExecutionPolicy Bypass -File scripts\windows_portproxy_dashboard.ps1
#   powershell -ExecutionPolicy Bypass -File scripts\windows_install_wsl_keepalive_task.ps1
```

Then verify `https://spiderman.tail393012.ts.net/api/build`. Do not leave native + WSL both owning `:8787` / `jobs.db`.

## Canonical scripts (one entry point per function)

| Function | Command | Host |
|----------|---------|------|
| **Prod start** | Task `JobHunterNativeStart` → `scripts\windows_jobhunter_start.bat` | Windows |
| **Prod recover (no desktop)** | Task `JobHunterNativeRecover` (S4U) or `scripts\windows_jobhunter_recover.ps1` | Windows |
| **Mac fill worker** | `./scripts/run_fill_worker_supervised.sh` or LaunchAgent `com.jobhunter.fill-worker.plist` | Mac |
| **Critical tests** | `./scripts/run_critical_tests.sh` | Mac |
| **Thorough tests** | `./scripts/run_thorough_tests.sh` | Mac |
| **Rollback: install WSL trio** | `wsl -d Ubuntu -u yoges -- ~/job-hunter/scripts/install_wsl_systemd.sh` | Windows/WSL (rollback only) |
| **Rollback: portproxy** | `powershell -ExecutionPolicy Bypass -File scripts\windows_portproxy_dashboard.ps1` | Windows (elevated; rollback only) |
| **Rollback: watchdog** | `powershell -ExecutionPolicy Bypass -File scripts\windows_install_wsl_keepalive_task.ps1` | Windows (elevated; rollback only) |

**Not production:** WSL systemd trio, `JobHunterWSLWatchdog` (deleted; do not recreate unless rolling back), `run_dashboard_wsl.sh`, `run_dashboard_wsl_supervised.sh`, `run_continuous_poll_supervised.sh`, Mac `python -m jobhunter start`, `dashboard/launch_dashboard.sh`, `dashboard/run_dashboard_supervised.sh`. Do not reinstall `JobHunterWSLKeepAlive*` bat loops or `JobHunterWSLWatchdogBoot`.

## Dashboard desktop app

Desktop **OmniDex** (`~/Desktop/Omnidex.app`) is a **thin-client** AppleScript applet: it opens **`https://spiderman.tail393012.ts.net`** in the default browser (Windows hosts `:8787`; Mac local dashboard stays OFF). Override with `JOB_HUNTER_DASHBOARD_URL`. Custom icon source: `dashboard/JobHunterDashboard.png` / `.icns`. Rebuild after AppleScript edits:

(Legacy local-launcher docs below still describe `launch_dashboard.sh` / CfT `--app=:8787` for debugging on Mac — do not use that path for the Desktop icon in the Windows-server architecture.)

```bash
./dashboard/rebuild_desktop_app.sh
```

The equivalent manual steps are:

```bash
APP=~/Desktop/Job\ Hunter\ Dashboard.app
osacompile -o "$APP" dashboard/JobHunterDashboard.applescript
cp dashboard/JobHunterDashboard.icns "$APP/Contents/Resources/applet.icns"
# Required: osacompile puts the stock applet art in Assets.car and points
# CFBundleIconName at it, which overrides CFBundleIconFile/applet.icns.
/usr/libexec/PlistBuddy -c "Delete :CFBundleIconName" "$APP/Contents/Info.plist"
rm -f "$APP/Contents/Resources/Assets.car"
codesign --force --deep --sign - "$APP"   # editing Resources breaks the ad-hoc seal
touch "$APP/Contents/Info.plist" "$APP"
/System/Library/Frameworks/CoreServices.framework/Frameworks/LaunchServices.framework/Support/lsregister -f "$APP"
killall Finder   # only if the Desktop still shows the old icon
```

**Icon gotchas.** Copying a new `applet.icns` alone does nothing — `CFBundleIconName` + `Assets.car` win. The artwork must also be a **full-bleed opaque 1024×1024 tile**: macOS masks icons into its own rounded-square shape, and a transparent glyph gets auto-plated onto a dark background (dark artwork then disappears). Regenerate the `.icns` from the PNG with `./dashboard/make_dashboard_icon.sh`.

**Why not daily Google Chrome (important).** The UI window must never be hosted by `/Applications/Google Chrome.app`. Launching that bundle with a custom `--user-data-dir` registers it as *the* running instance of `com.google.Chrome`, so a later Dock/Spotlight “Google Chrome” only **activates that process** — you get the empty, signed-out dashboard profile instead of your daily one. Chrome for Testing has its own bundle id (`com.google.chrome.for.testing`), so Google Chrome stays free for the default profile. `resolve_ui_browser()` in `launch_dashboard.sh` picks, in order: `$JOB_HUNTER_UI_BROWSER` → newest Chrome for Testing in the Playwright cache (`~/Library/Caches/ms-playwright/chromium-*/chrome-mac-{arm64,x64}/`) → `/Applications/Chromium.app`. **If none exist it fails loud** (CHR2-007) — no Google Chrome.app fallback. Reinstall with `python3 -m playwright install chromium`.

**Single Dock icon (OmniDex only).** The UI CfT main process is transformed to a UIElement after launch (`scripts/hide_dock_icon.py` via `hide_dashboard_ui_dock_icon` in `launch_dashboard.sh`) so the dashboard window stays visible but **Chrome for Testing does not get its own Dock tile**. Desktop **OmniDex** remains the one launcher icon. Headed fill / PartyRock CfT are not hidden — CfT may reappear in the Dock while those roles are active (CHR3-005).

**Triple CfT / fill Dock (CHR3-005 — mitigated).** Three Chrome-for-Testing processes can be live at once. Dashboard UI is Dock-hidden; fill and PartyRock may still share a CfT tile when running. Focus is PID-scoped — **cannot** split fill vs PartyRock Dock icons without separate bundle IDs.

| Role | How to spot (argv / title) | Focus command |
|------|----------------------------|---------------|
| Dashboard UI | `dashboard_ui_profile` / `--app=:8787` · window title ≈ **JOB HUNT · OPS** | Dock / `launch_dashboard.sh --focus-ui` |
| PartyRock / OpenClaw | `~/.openclaw/browser/openclaw/user-data` / `:18800` · PartyRock tab title | `./open_partyrock.sh` only |
| LinkedIn resolve | `linkedin_resolve_profile` / `:18801` · LinkedIn tab | `./open_linkedin_resolve.sh` |
| Form fill / hold | Playwright `--remote-debugging-pipe` · job URL title | `launch_dashboard.sh --focus-fill` · CAPTCHA/`bring_chrome_testing_to_front` |

Inventory without focusing: `./dashboard/launch_dashboard.sh --cft-roles`.

Never `tell application "Google Chrome for Testing" to activate` (raises the wrong window / blank LS windows). Fill focus excludes UI + PartyRock; fill counts/kills exclude them too (CHR3-003). **Rebuild Desktop app** after AppleScript edits: `./dashboard/rebuild_desktop_app.sh` (injects ROOT — CHR2-009).

**Dashboard window flags:**

```bash
--user-data-dir=<repo>/dashboard_ui_profile \
--no-first-run --no-default-browser-check \
--disable-infobars \                # kills the yellow "Chrome for Testing … is only for automated testing" banner
--disable-crash-reporter --disable-breakpad --disable-features=Crashpad \
--hide-crash-restore-bubble --disable-session-crashed-bubble \
# ↑ quiet quit: SIGTERM/rare SIGKILL must not pop macOS "quit unexpectedly"
--app=http://127.0.0.1:8787/
```

Measured on CfT 149: `--disable-infobars` reclaims the full 56px banner; **`--test-type` alone does not suppress this particular infobar**, so it is deliberately not used. Flag changes only take effect on a fresh launch — fully quit the dashboard and reopen the Desktop app.

Same quiet-quit flags + `BREAKPAD_DUMP_LOCATION` apply to PartyRock CfT (`scripts/chrome_for_testing.py`), fill Playwright launches (`browser_launch.chromium_launch_hygiene_kwargs`), and LinkedIn resolve. Cancel / Mark applied / Delete stop fill Chrome with SIGTERM **before** hard-killing the agent process group (`_graceful_stop_fill_session`) so a broken debugging pipe does not trigger ReportCrash.

`dashboard_ui_profile/` is a new directory on purpose: the old `dashboard_chrome_profile/` was written by Chrome stable 151, and Chromium refuses to open a profile from a newer build. The legacy path stays in the teardown patterns so any old window still gets closed.

**Quit dialogs:** clean quit (shell exit 0) and Dock Cmd+Q (shell killed by signal) are silent. Only real non-zero launcher failures show an alert — the applet must not pop “exited with status 0”. Launcher is single-instance (`logs/dashboard_launcher.lockdir`); double-click / `--restart` while already running exits 0 without tearing down Chrome — it **focuses** the existing UI via System Events (PID). Dock click while the applet is running hits AppleScript `on reopen` → `launch_dashboard.sh --focus-ui`. Never use `tell application "Google Chrome for Testing" to activate` for focus (Launch Services blank windows); see `ats_notes/DASHBOARD_DOCK_ICON.md`.

**Quit / Cmd+Q / header X / last window close:** Desktop OmniDex defaults to `JOB_HUNTER_UI_LIFECYCLE=1` — `/api/shutdown` stops the **Mac-local** debug server (if you started one) and the launcher tears down JH browsers. Production phone/Tailscale is the **Windows native** dashboard (`JOB_HUNTER_UI_LIFECYCLE=0`); quitting OmniDex must not stop Windows `JobHunterNativeStart`.

**Auth readiness:** with password auth ON, unauthenticated `GET /` is `login.html` (no `ops-shell`). The launcher treats login **or** ops-shell as “server up” so it does not kill a healthy `:8787` and hang with a Dock icon and no window.

**AppleScript detach:** HxH/`do shell script` (and some IDE shells) SIGTERM the launcher process group when the script exits. `nohup` is not enough (only ignores SIGHUP). `launch_dashboard.sh` therefore spawns `server.py` with `subprocess.Popen(..., start_new_session=True)` so the server survives that parent exit; with lifecycle=1 the launcher **stays alive** and waits on Quit/Cmd+Q/close before tearing down.

**Refresh (↻) → `/api/restart`:** server relaunch; **keeps the dashboard UI window**, the OpenClaw PartyRock CDP browser (never counted/killed as fill CfT — CHR3-003), and (CHR2-003 / CHR3-001/002) any live fill CfT CAPTCHA/Ready hold **plus** the fill/agent process groups waiting on that hold. `serve_forever` finally honors `preserve_fill_cft`. Legacy `partyrock_chrome_profile` leftovers are still cleared. UI reloads in place (does not `window.close()` / does not spawn a second app window).

**Browsers on launch:** only the dashboard UI window (`dashboard_ui_profile` / `--app=:8787`). PartyRock CDP and the form-fill browser are started only when Start/tailor or Playwright fill needs them — never on dashboard launch, refresh, or idle. **PartyRock host = Windows** (`ChromePartyRock` profile + `chrome.exe`, CDP `:18800` via `scripts/chrome_for_testing.py` / `scripts/open_partyrock_windows.ps1`). Mac local tailor (if ever used) still uses OpenClaw CfT + `~/.openclaw/browser/openclaw/user-data` and must never hijack daily `Google Chrome.app` (CHR2-001). Teardown tells UI / PartyRock / fill apart by `--user-data-dir` / `--app=` / CDP port — `dashboard_ui_profile`, PartyRock (`ChromePartyRock` or `openclaw/user-data` / `:18800`) are excluded from form-fill counts/kills.

**PID files** (all under `logs/`, gitignored): `dashboard_server.pid`, `dashboard_launcher.pid`, `dashboard_chrome.pid`. KeepAlive LaunchAgent (`com.jobhunter.dashboard-server`) stays unloaded / `KeepAlive=false`.

**Latest-code guarantee (click icon → this tree).** The applet baked-in ROOT is `/Users/job/Projects/job-hunter` (`osadecompile ~/Desktop/'Job Hunter Dashboard.app'/Contents/Resources/Scripts/main.scpt`), `launch_dashboard.sh` resolves ROOT script-relative, and `server.py` uses `ROOT=__file__.parent.parent` — so a click always runs *this* workspace. Fills spawn a **fresh subprocess** `ROOT/.venv` or `skyvern_runtime/venv` python running `ROOT/scripts/fastfill/fast_fill.py` with `cwd=ROOT`, so **uncommitted `scripts/fastfill/` edits are picked up on the very next fill** (no rebuild/restart needed). Only `dashboard/server.py` + `dashboard/static/` changes need a server restart — the long-lived server does not hot-reload, and clicking the icon while it's already running only **focuses** the UI (`on reopen` → `--focus-ui`). To load new server/static code use the header **Refresh (↻)** (`/api/restart`) or fully Quit then reopen the icon. Launched via Finder the applet inherits your login PATH (Homebrew `python3` 3.14); the server is stdlib-only so the restricted-PATH `/usr/bin/python3` (3.9) also works — either way fills use the absolute venv paths.

**Stale-lock recovery.** If a launcher is killed uncleanly (e.g. reaped mid-launch) it can leave `logs/dashboard_launcher.lockdir`; the next click then thinks another instance is live and just focuses/exits without starting. Fix: `rm -rf logs/dashboard_launcher.lockdir` then click again. Also note Cursor/VS Code may auto-forward `:8787` on IPv6 `[::1]` — harmless (the server binds IPv4 `127.0.0.1:8787` and the UI opens the IPv4 URL).

**Cancel → Open (2026-08-24).** Dossier **Cancel** on In Progress / Stuck / CAPTCHA (`POST /api/jobs/{id}/cancel`) kills fill/agent, bumps `fill_gen`, and sets status `discovered` (Open queue; resume kept). Ready-for-review Cancel keeps the job in Ready.

**Process inventory (quit kills these):**

| Process | How identified |
|---------|----------------|
| Dashboard UI window | `--user-data-dir=…/dashboard_ui_profile` (or legacy `…/dashboard_chrome_profile`) or `--app=http://127.0.0.1:8787` |
| PartyRock CDP (Windows) | Google Chrome + `--user-data-dir=C:\Users\yoges\AppData\Local\JobHunter\ChromePartyRock` + `--remote-debugging-port=18800` (`open_partyrock_windows.ps1` / WSL `./open_partyrock.sh` + `tailor_resume.py`) — **never wipe** this profile |
| PartyRock CDP (macOS local only) | Chrome for Testing + `--user-data-dir=~/.openclaw/browser/openclaw/user-data` + `:18800` |
| LinkedIn apply-URL resolve | Chrome for Testing + `--user-data-dir=<repo>/linkedin_resolve_profile` + CDP `:18801` (`./open_linkedin_resolve.sh` / Resolve attaches via CDP — PartyRock mechanism, separate profile; never Easy Apply submit) |
| Legacy PartyRock profile | `--user-data-dir=…/partyrock_chrome_profile` (torn down on quit if still open; opener no longer launches it) |
| Form-fill headed browser | `Google Chrome for Testing` main (Playwright / fast_fill), excluding dashboard UI **and** PartyRock |
| Apply / application link clicks | **Brave Browser** via `POST /api/open-url` → `open -a "Brave Browser" <url>` (macOS). Not CfT, not the dashboard UI window. Override app name: `JOB_HUNTER_APPLY_BROWSER`. CAPTCHA dialog “Open Application” uses the same helper. |
| Discovery / fill / agent children | `_running_procs` process groups (`start_new_session=True`) |

Colors: the UI is dark-only (`color-scheme: dark` + explicit backgrounds). If an old Chrome app window still looks washed out, fully quit that window (and Chrome app windows for 127.0.0.1), reopen via the Desktop icon, or hard-reload (`Cmd+Shift+R`).

## Fast fill (dummy only) — universal ATS + non-ATS

**Requirement:** cover **all major ATS** (packs + detect) **and** non-ATS /
unknown company career pages via generic DOM — never give up because
`platform==unknown`. See `scripts/fastfill/coverage_matrix.md`.

**Detect / packs:** greenhouse, workday, lever, ashby, icims, smartrecruiters,
workable, bamboohr, recruitee, personio, jobvite, taleo, successfactors,
dayforce, ukg, oracle, rippling, applytojob, breezy, jobscore, gem, dover,
phenom. Everything else → `unknown` + `GENERIC_SELECTOR_PACK`.

**Scope:** deterministic Layer 0/1 + ATS packs first; DeepSeek-V4-Flash **only**
for leftovers (opt-in). Not a vision/computer-use agent.

**Coverage paths (`report.coverage_path`):**

| Platform | Path |
|----------|------|
| workday | `workday_multipage` (Phase A–E) |
| unknown | `generic_dom` |
| other known ATS | `selector_pack+generic_dom` |

**Visible live step log (headed browser + Terminal.app):**

Agent chat runs use a **hidden Cursor backend shell** — you will not see
`[fill-step]` lines unless you open Terminal yourself. Always use this wrapper
for headed fills you want to watch:

```bash
./scripts/fastfill/run_fill_visible.sh 'https://jobs.ashbyhq.com/.../application'
```

Spawns a **macOS Terminal.app** window with live `[fill-step NNN]` output plus
headed Chromium. Artifacts land in
`skyvern_runtime/real_job_results/fill_live_*/` (`report.json`, `fill_steps.jsonl`, `run.log`).
Use `--inline` only when you are already in a terminal you can see (e.g. Cursor
integrated terminal with **View → Terminal** or `` Ctrl+` ``).

**Fill order (non-Workday):** `entry_prepass` → selector pack (best
page/iframe) → `record_replay` cache (ranked by continuous-learn success
rates) → extract/classify (Layer 0 autocomplete + Layer 1 heuristics +
widgets + learned) → leftovers listed; Flash only if `--flash-leftovers`
(prompt may include sanitized past similar leftover answers).

**Continuous learning:** after each fill, `continuous_learn.learn_from_report`
appends sanitized experience, updates selector success rates, demotes chronic
misses, writes lessons on UNFILLABLE_AFTER_2, and refreshes replay. Dashboard
hybrid_fill → fast_fill inherits this automatically. See
`scripts/fastfill/learning_store/LEARNING.md`.

**Iframe / SPA:** `scripts/fastfill/iframe_ctx.py` discovers apply iframes
(iCIMS etc.), ignores job-alert/newsletter noise widgets, and polls after Apply
for delayed SPA forms before `generic_dom_no_fields`. Extract + packs run on
the best frame; empty iframe → one top-page extract retry.
Report keys: `entry_prepass.spa_wait`, `entry_prepass.switched_tab`,
`fill_context` (`kind`/`url`/`fallback`).

**Workday Phase C:** after contact SUCCESS, Add work experience + resume upload
+ job rows; then EEO/self-id when possible. Never ADVANCE incomplete; never
final Submit. Incomplete required / validation banner after ADVANCE → verdict
**FAIL** (`advanced_incomplete` / `validation_after_advance`).

**Hard rules:** `DUMMY_PROFILE` + run-specific resume via `prepare_dummy_run` →
`allocate_random_run_email` (`randommail6969+{12hex}@gmail.com`, never reuse;
same email in form + compiled PDF). Canonical used-set: `alias_state.json`
`used_emails`. Never `profile.json` PII. Never tailored resumes. Never submit.
Never solve CAPTCHA (headed: pause for human, then continue). EEO via DeepSeek
+ dummy resume/DUMMY_PROFILE only (Decline is prefill/fallback). Never ADVANCE an incomplete page (validation banner after
next = **FAIL**). Resume/CV file fields must upload+verify the dummy PDF.
Real applications still use dashboard **Start**.

Canonical commands (from repo root):

```bash
# Zero-LLM: dummy resume ↔ DUMMY_PROFILE consistency + Layer 0/1 coverage
skyvern_runtime/venv/bin/python scripts/fastfill/dry_run.py --check-consistency

# Per-run identity (random email + optional tectonic PDF)
skyvern_runtime/venv/bin/python scripts/fastfill/run_identity.py --compile --json

# Blazing-fast fill (0 LLM; leftovers in report). Prefer --headed for demos.
skyvern_runtime/venv/bin/python scripts/fastfill/fast_fill.py URL --headed
skyvern_runtime/venv/bin/python scripts/fastfill/fast_fill.py URL --headless --out results.json
# Optional Flash handoff for leftovers only (default OFF; ≤5 steps when on):
skyvern_runtime/venv/bin/python scripts/fastfill/fast_fill.py URL --headless --flash-leftovers
# Interactive review: keep browser open after fill (Ctrl+C / ~3600s); dummy only, never submit:
skyvern_runtime/venv/bin/python scripts/fastfill/fast_fill.py URL --headed --flash-leftovers --hold-open
# Or: --hold-seconds N (headed default hold is 60s; headless default 0)
# CAPTCHA (headed default ON): pause — solve in browser, then Continue (overlay)
#   / Enter / touch attempt-dir `.captcha_continue` (FASTFILL_CAPTCHA_CONTINUE_FILE)
#   / wait until challenge gone. Checkbox-only widgets are NOT "challenge still
#   visible". 1st Continue while challenge true → warn; 2nd Continue → force-resume.
#   No-TTY: CAPTCHA_WAITING.md + touch sentinel; --no-captcha-wait disables; headless → BLOCKED
# Same-session leftover refill (auto by default — no Enter babysitting):
skyvern_runtime/venv/bin/python scripts/fastfill/fast_fill.py URL --headed --hold-open \
  --flash-leftovers --refill-passes 2
# Optional debug only: --refill-wait-enter (default OFF; do not use in Agent cycles)

# Workday multipage (Apply → auth → contact → experience → EEO → self-id); stop before Submit
skyvern_runtime/venv/bin/python scripts/fastfill/fast_fill.py \
  'https://….myworkdayjobs.com/…' --headless \
  --out skyvern_runtime/real_job_results/fast_fill_workday.json

# Inspect leftovers API shape from a report (no browser / no Flash invoke)
skyvern_runtime/venv/bin/python scripts/fastfill/flash_leftovers.py results.json

# Multi-agent Test→Verify→Fix cycle (dummy only; always --flash-leftovers)
skyvern_runtime/venv/bin/python scripts/fastfill/cycle_orchestrate.py --help
skyvern_runtime/venv/bin/python scripts/fastfill/cycle_orchestrate.py --self-test
skyvern_runtime/venv/bin/python scripts/fastfill/cycle_orchestrate.py --dry-run \
  --fixture skyvern_runtime/real_job_results/fast_fill_ashby.json
# Offline regression lane (also auto-runs at end of every cycle unless FASTFILL_CYCLE_REGRESSION=0):
skyvern_runtime/venv/bin/python scripts/fastfill/regression_deepeval.py --self-test
# Answer-memory A/B (evidence gate; memory stays OFF until promote):
skyvern_runtime/venv/bin/python scripts/fastfill/answer_memory_ab.py --self-test
# Optional OmniRoute cost gateway (compose profile; DeepSeek direct is default fallback):
#   docker compose --profile gateway up -d omniroute
#   OPENAI_COMPATIBLE_API_BASE=http://127.0.0.1:20128/v1  # dummy-mode only
# Fastfill LLM/ML deps (skyvern_runtime/venv 3.12 — never the main 3.14 .venv):
#   skyvern_runtime/venv/bin/python -m pip install -r skyvern_runtime/requirements-fastfill.txt
# Rollback flags: FASTFILL_STRUCTURED_LLM=0 · FASTFILL_SEMANTIC_MATCH=0 ·
#   FASTFILL_ANSWER_MEMORY=0 (default) · unset OPENAI_COMPATIBLE_API_BASE · FASTFILL_TRACE=0
# Live variety loop (headed; never Submit; hold-open + captcha wait + auto-refill):
skyvern_runtime/venv/bin/python scripts/fastfill/cycle_orchestrate.py \
  --limit 4 --headed --success-streak 2 --min-platforms 2
# CAPTCHA: solve in browser, then overlay Continue (or Enter / touch attempt
#   `.captcha_continue`). Challenge-gone resumes; 2nd Continue force-resumes
#   if detector sticky (never auto-solves). no-TTY: CAPTCHA_WAITING.md
# Refill: same-page leftover passes auto-loop (--refill-passes 2); NO Enter by default
#   (School/Degree/salary/essays filled by prefill or Flash — never ask human to refill)
# Attribution / vision helpers:
skyvern_runtime/venv/bin/python scripts/fastfill/fill_attribution.py --self-test
skyvern_runtime/venv/bin/python scripts/fastfill/vision_judge.py --self-test
# Agent role prompts: scripts/fastfill/CYCLE_AGENTS.md

# Offline ATS gym (gym green ≠ live). Docs: scripts/fastfill/gym/README.md
skyvern_runtime/venv/bin/python scripts/fastfill/gym/ats/runner.py --self-test
skyvern_runtime/venv/bin/python scripts/fastfill/live_gate.py --status
# Live eval/cycle refuse until ARMED and not DONE (override: --force-live)
skyvern_runtime/venv/bin/python scripts/fastfill/test_stale_skip.py
# Skip budgets (env): FASTFILL_CAPTCHA_TIMEOUT_S=120 FASTFILL_STALE_NO_PROGRESS_S=180
#   FASTFILL_STALE_ZERO_ACTIVITY_S=120 FASTFILL_HOLD_SUPPRESS_GRACE_S=120
#   FASTFILL_LOGIN_WALL_SKIP_S=60 FASTFILL_AGENT4_WAIT_S=45 FASTFILL_FILL_PAUSE=0
# Stale-skip does NOT fire during CAPTCHA wait / hold / Agent4 FIX wait / recent steps;
# CAPTCHA attended budget still skips Stripe-forever walls separately.

# Record/replay cache (selector→type only; no PII values)
skyvern_runtime/venv/bin/python scripts/fastfill/record_replay.py --list
skyvern_runtime/venv/bin/python scripts/fastfill/record_replay.py --list --verbose
skyvern_runtime/venv/bin/python scripts/fastfill/record_replay.py --sanitize
skyvern_runtime/venv/bin/python scripts/fastfill/record_replay.py --clear
skyvern_runtime/venv/bin/python scripts/fastfill/record_replay.py \
  --record-from skyvern_runtime/real_job_results/fast_fill_gh_universal_smoke.json
skyvern_runtime/venv/bin/python scripts/fastfill/record_replay.py \
  --fingerprint 'https://job-boards.greenhouse.io/dragos/jobs/5364876008' \
  --platform greenhouse
skyvern_runtime/venv/bin/python scripts/fastfill/record_replay.py --clear

# Fixed eval suite (Flash OFF; artifacts → skyvern_runtime/eval_results/)
# --limit round-robins across platforms (not first-N of one ATS)
skyvern_runtime/venv/bin/python scripts/fastfill/eval_suite.py --limit 3
skyvern_runtime/venv/bin/python scripts/fastfill/eval_suite.py --platform greenhouse
skyvern_runtime/venv/bin/python scripts/fastfill/eval_suite.py --platform unknown

# Drop contaminated / non-policy entries from learned_fields.json
skyvern_runtime/venv/bin/python scripts/fastfill/learning.py --sanitize

# Continuous learning (experience → better selectors + Flash grounding)
skyvern_runtime/venv/bin/python scripts/fastfill/continuous_learn.py --self-test
skyvern_runtime/venv/bin/python scripts/fastfill/continuous_learn.py --stats
skyvern_runtime/venv/bin/python scripts/fastfill/continuous_learn.py --sanitize
# Details: scripts/fastfill/learning_store/LEARNING.md

# Coverage / latency table; fails on SUCCESS+validation / never_submit breach
skyvern_runtime/venv/bin/python scripts/fastfill/scorecard_fast.py
skyvern_runtime/venv/bin/python scripts/fastfill/scorecard_fast.py \
  --dir skyvern_runtime/eval_results
skyvern_runtime/venv/bin/python scripts/fastfill/scorecard_fast.py --eval --gate

# Merge / regression gates (unit honesty + eval scorecard + summary safety; no browser)
skyvern_runtime/venv/bin/python scripts/fastfill/regression_gates.py --self-test
skyvern_runtime/venv/bin/python scripts/fastfill/regression_gates.py
# Opt-in live eval with hard exits:
# skyvern_runtime/venv/bin/python scripts/fastfill/eval_suite.py --strict-safety
# skyvern_runtime/venv/bin/python scripts/fastfill/eval_suite.py --strict
```

### FAIL criteria (honest metrics)

- `advanced_incomplete` or `validation_after_advance` (incl. Workday nested) →
  verdict **FAIL** — never claim PARTIAL/SUCCESS after dishonest ADVANCE.
- `filled` counts only **verified** read-backs.
- Scorecard refuses `SUCCESS` artifacts that also carry validation banners /
  `advanced_incomplete` (historical FAIL+banner artifacts are allowed as evidence).
- `flash_called` / `flash.invoked` must be false unless `--flash-leftovers` /
  `flash_leftovers_requested` was set (`flash_called_while_off` = FAIL in eval).
- Eval SLOs (`eval_urls.json`): cross-suite `never_submit`,
  `advanced_incomplete=0`, `flash_tokens_when_off=0`; Greenhouse reachable
  forms `min_coverage≥0.9` / `max_seconds≤20`; Workday
  `page_complete_or_fail_before_advance` + zero validation banners on ADVANCE.
  Reachability blockers (CAPTCHA/Akamai/login/404/…) skip fill-quality SLOs.
- Default suite exit is diagnostic (exit 0). Use `--strict-safety` (exit 1 on
  honesty/safety) or `--strict` (also exit 2 on fill-quality). Merge lane:
  `regression_gates.py` (does not kill exploratory fills).
- `generic_dom_no_fields` leftover is honest signal (inspect spa_wait /
  fill_context) — not a dead end, not SUCCESS.

### Dashboard — Fast fill + Test Mode

**Test Mode toggle** (header): persisted in `localStorage` (`jobHunterTestMode`). Default **ON** (safe). Hover shows a popover with **PartyRock on/off** (`jobHunterPartyRock`, default **on**). When PartyRock is off + Test Mode ON, **Start** sends `skip_partyrock: true` and goes straight to dummy fast_fill (no `tailor_resume.py` / PartyRock URL). **Cron** is a checkbox with hover/click popover to set daily discovery time (`POST /api/cron/schedule`); enable/disable still uses `/api/cron/toggle`.

| Test Mode | Fast fill data | PartyRock tailor app |
|-----------|----------------|----------------------|
| **ON** | `DUMMY_PROFILE` + per-run dummy resume (`prepare_dummy_run`) | Testing: `Ultron-Resume-v3-Testing` |
| **OFF** | Real `profile.json` + tailored `resumes/<id>/resume.pdf` or `trusted_uploads/resume.pdf` | Real: `Ultron-Resume-v3` |

URLs live in `partyrock.json` (single source). Resolver: `scripts/partyrock_config.py` (`PARTYROCK_TEST_MODE` / `--test`/`--real` — **not** fill `TEST_MODE`).

**Canonical PartyRock login:**

| Host | How |
|------|-----|
| **Windows (authoritative)** | Persistent Google Chrome profile `C:\Users\yoges\AppData\Local\JobHunter\ChromePartyRock` + CDP `:18800`. Relaunch: `powershell -ExecutionPolicy Bypass -File scripts\open_partyrock_windows.ps1`. Yogesh signed in **2026-09-02** — **never wipe** that user-data-dir. |
| macOS | `./open_partyrock.sh` → Chrome for Testing + `~/.openclaw/browser/openclaw/user-data` (CHR2-001). Mac is the **fill client**; PartyRock for production runs on Windows. |

Env (set on Windows in `logs/dashboard.env`):

```bash
export PARTYROCK_CHROME_USER_DATA_DIR='C:\Users\yoges\AppData\Local\JobHunter\ChromePartyRock'
export JOB_HUNTER_PARTYROCK_BROWSER='C:\Program Files\Google\Chrome\Application\chrome.exe'
# optional alias: JOB_HUNTER_PARTYROCK_USER_DATA (same path)
```

Resolver: `scripts/chrome_for_testing.py` (`partyrock_user_data_dir()`, `resolve_partyrock_browser()`). Dashboard Start auto-ensures CDP; if it fails, status points at `./open_partyrock.sh` / the Windows PS1 helper. Do **not** use a Cursor/IDE browser tool for login — wrong cookies → sign-in wall.

Dashboard: `GET /api/partyrock?test_mode=1|0`; **Start** sends `test_mode` and drives `scripts/tailor_resume.py` with the matching URL.

Both modes: **never auto-submit**, never CAPTCHA. Reports include `"test_mode": true/false` and `"dummy": true/false`.

1. Open the production dashboard (`https://spiderman.tail393012.ts.net` via OmniDex / Tailscale). Do not start a Mac-local `launch_dashboard.sh` or `python -m jobhunter start` alongside it.
2. Open a job that has an `apply_url` (Greenhouse is the best Playwright smoke target).
3. Set **Test Mode** in the header, then click **Fast fill** on the job detail pane.
4. Watch `status_detail` — prefixed `[DUMMY/TEST]` or `[REAL]`. Poll ~every 3s.
5. Prefer path: `scripts/fastfill/fast_fill.py` (Playwright). Fallback: `skyvern_runtime/scripts/hybrid_fill.py` only if Playwright missing (HYB-001: direct hybrid CLI refuses when fast_fill exists unless `HYBRID_FORCE_SKYVERN=1`).
6. Artifacts: `skyvern_runtime/real_job_results/dummy-fill-<id>.json` or `real-fill-<id>.json`; logs under `logs/`.
7. API: `POST /api/jobs/<id>/hybrid_fill_dummy` with `{"test_mode": true}` (default) or `{"test_mode": false}`.
8. CLI real mode (explicit opt-in): `fast_fill.py URL --real-profile --job-id <id> --headless` (sets `FASTFILL_ALLOW_REAL=1`).
9. **Start** (Test Mode ON + PartyRock on): PartyRock Testing app → compile/fit → **headed Playwright
   fast_fill with dummy** (same Live activity feed as Fast fill). **Start** (Test Mode ON + PartyRock
   off): skip tailor → headed dummy fast_fill only. Test Mode OFF: PartyRock
   Real app → agent fill. Never auto-submit either way.

### Application links (ATS over aggregators)

Dashboard **Application link** prefers the employer/ATS apply URL (`apply_url`) when known
(Greenhouse, Lever, Ashby, Workday, iCIMS, company career pages). Aggregator URLs
(LinkedIn, Indeed, etc.) stay as `job_url` / `source_url` fallback — never dropped if
resolution fails. Helpers: `scripts/apply_urls.py`. Listing merge:
`scripts/dedup_listings.py`. Existing `jobs.json` dupes (merge + soft-delete loser):
`scripts/dedup_jobs.py` (winner keeps best ATS `apply_url` + folded `alternate_urls`;
loser → `deleted` / `deleted_reason=duplicate`, not a Skipped holding pen).

**Open in Brave (macOS):** dossier apply host, source-chip apply URLs, Applied-table
“Apply”, and CAPTCHA “Open Application” all call `POST /api/open-url` →
`open -a "Brave Browser" <url>` (assumes `/Applications/Brave Browser.app`). Hard-refresh
the dashboard UI after server/static changes (`Cmd+Shift+R` or header ↻).

**Resolve ATS / LinkedIn session profile:** same *mechanism* as PartyRock
(CfT + long-lived user-data-dir + CDP attach), **separate** profile so cookies
never mix. Profile: `linkedin_resolve_profile/` (gitignored; override
`JOB_HUNTER_LINKEDIN_RESOLVE_PROFILE`). CDP: `:18801` (override
`JOB_HUNTER_LINKEDIN_RESOLVE_CDP_PORT`). **Portproxy:** bind WSL host IP only
(`scripts\windows_portproxy_linkedin_cdp.ps1`) — never `0.0.0.0` on `:18801`
(that steals the port from Chrome CDP). Sign in once:

```bash
./open_linkedin_resolve.sh
# or: python3 scripts/linkedin_resolve_profile.py --login
# Check persistence (prints yes/no only — never cookie values):
python3 scripts/linkedin_resolve_profile.py --profile-ok
```

**How to login (PartyRock-style):**
1. Run `./open_linkedin_resolve.sh` — starts CfT on the LinkedIn profile with
   CDP `:18801` and opens LinkedIn login (leaves the browser **running**).
2. Sign in until the LinkedIn **feed/home** loads.
3. **Leave the window open** — Resolve ATS attaches via `connect_over_cdp`
   (same as PartyRock tailor). Do not quit between login and Resolve.
4. Confirm: `--profile-ok` prints `yes`.

Then **Resolve ATS** (or `python3 scripts/resolve_apply_urls.py JOB_ID --write`)
ensures CDP is up and attaches (never headless relaunch /
`launch_persistent_context` — that authwalled and could wipe `li_at`). Prefers
Apply `href` / data-* / LinkedIn-redirect unwrap before click-follow. Easy
Apply-only → leave on LinkedIn (no submit). CAPTCHA → stop, never solve. Not
daily Chrome / `dashboard_ui_profile` / PartyRock `:18800` / fill profiles.
Public web search remains the fallback when the profile is missing or no
offsite link appears.

**No focus steal (dashboard resolve):** Resolve opens each job as a **background**
CDP tab (`Target.createTarget` `background: true`) and closes that tab when
done — never `browser.close()`, never osascript Activate / bring CfT to front.
Interactive `./open_linkedin_resolve.sh` / `--login` may focus once so you can
sign in. Cold ensure without a URL uses `--no-startup-window`. Batch resolve uses cookie+HTTP parallel (`logs/run_linkedin_resolve_2d_batch.py`,
`LINKEDIN_HTTP_CONCURRENCY=36` default, clamp 1–40; no Chrome tabs on HTTP path —
never 10-wide CDP). CDP fallback ≤2 only on authwall/miss (`--http-only` skips it).
Unresolved terminals (`failed` / `no_external` / `easy_apply` with apply_url still
LinkedIn/aggregator) get the **Unresolved URL** chip; move them to Deleted only via
the dashboard **Prune** button when ``unresolved_apply_url`` is checked (not on
resolve write, startup, or background sweep).
**Gate:** prune only after public company+title search was attempted (or Easy Apply /
CAPTCHA / profile lock, which skip search). LinkedIn `http_error` / `browser_error` /
`no_external` always fall through to search before stamp/prune.
**Resolve backends (public search):** ATS board API (Ashby/GH/Lever/…) first, then
Google CSE (`GOOGLE_CSE_KEYS`+`CX` in `web_keys.json`) → Brave/Bing/DDG HTML →
optional `BRAVE_SEARCH_API_KEY` / `JSEARCH_API_KEY`. CSE all-keys 429 marks the
process exhausted and omits CSE from backends (do not thrash quota). Re-resolve also
restores siblings (same company+title already on ATS) and existing good apply_urls
without search. Prefer `--limit 5..10` smokes — never unbounded `--limit 0` drains
while debugging. **Reliable-only:** `--reresolve-deleted --reliable-only --write`
(sibling + board; ignores search checkpoint; no CSE/HTML).
**Auto recovery (2026-08-24, updated 2026-09-01):** post-Discover completion still runs
automatically when a scrape finishes (merge → dedup_jobs → missing-JD backfill →
apply resolve → tag sweep → rule-based prune). **Startup auto-resume** of an
incomplete / completing checkpoint is **on by default** (`JOBHUNTER_DISCOVERY_AUTO_RESUME=0`
to disable). **Periodic maintenance** remains **off by default** —
`JOBHUNTER_DISCOVERY_AUTO_MAINTENANCE=1` enables the interval loop
(`JOBHUNTER_DISCOVERY_MAINTENANCE_INTERVAL_SEC`, default 1800; set `0` to disable
interval while keeping maintenance flag). Use Discover popover **Cleanup** for
on-demand completion. Checkpoint clears only when scrape **and** all completion
phases finish. Headless (dashboard
closed): `.venv/bin/python3 scripts/discovery_complete.py --quiet` — optional cron:
`*/30 * * * * cd /path/to/job-hunter && .venv/bin/python3 scripts/discovery_complete.py --quiet`.
Headless with scrape resume:
`.venv/bin/python3 scripts/discovery_complete.py` (`--resume-scrape` or
`--from-phase dedup_jobs`). Manual **Prune** still runs full HTTP closed-posting;
auto prune is rule-based only. Apply-resolve backlog + startup deleted reresolve
remain off; Discover completion does **not** auto-resolve apply URLs (manual
**Resolve ATS/URL** / Discover → **Resolve**, or
`JOBHUNTER_DISCOVERY_AUTO_RESOLVE=1`). Manual CLI still available:
`python3 scripts/resolve_apply_urls.py --reresolve-deleted --write --limit 10 --workers 2`.
`python3 scripts/resolve_apply_urls.py --reresolve-deleted --reliable-only --write --limit 75 --workers 6`.
Dashboard **Discover popover → Resolve links** runs reliable-only resolve on open
jobs (`POST /api/discover/resolve-links`); disabled while Discover scrape or
Cleanup is running. **Discover popover → Cleanup** runs the full completion
pipeline on demand (`POST /api/discover/cleanup`); skips when already clean.

### Batch SERP reresolve (manual only)

Re-resolve **deleted / unresolved_apply_url** jobs via rotating public SERP
(sequential, one job at a time). Default path: Brave HTML → Bing → DDG only
(no Google browser HTML). **Not wired into Discover** — run manually when you want.

- State: `logs/batch_reresolve_serp_state.json`
- Per-batch reports: `logs/batch_reresolve_serp_batch{N}.json`
- **Never** solves CAPTCHA; **never** uses LinkedIn session/CDP

```bash
# Dry run (no jobs.json writes) — HTML backends only
.venv/bin/python3 scripts/batch_reresolve_serp.py --batch-size 10

# Persist restores — allow Google CSE / Brave API / JSearch when keys exist
.venv/bin/python3 scripts/batch_reresolve_serp.py --write --allow-cse --batch-size 20

# Reset session state and start fresh
.venv/bin/python3 scripts/batch_reresolve_serp.py --write --reset-state --batch-size 20
```

Separate path: known ATS + company careers apply/listing URLs that 404/410 or
show closed-page HTML — concrete ``deleted_reason`` (`dead/404`, `closed/lever`,
`closed/greenhouse`, `closed/ashby`, `closed/smartrecruiters`, …) via
``scripts/link_liveness.py``. **Manual only:** dashboard **Prune** button (checkbox
**Closed / dead apply URL**) or CLI
`python3 scripts/link_liveness.py --write --recheck --limit 40 --concurrency 6`.
No scheduled prune / startup dead-link sweep by default (interval **Off**); soft
403/429/timeout never prune.

### Coverage doctrine (HOT / COLD)

**Not literal every US job.** Target = approach “no *relevant* USA AI/ML/DS/DE
full-time direct-apply role left behind” (PLAYBOOK scope). 100% of all USA
postings is impossible (Workday/iCIMS CAPTCHA, private boards, unpublished
reqs). For **Greenhouse / Lever / Ashby public boards**, public slug
directories are the primary web-scout path — not optional curation.

**P0 coverage lever — public ATS slug directories** (ingest + probe, then
board-fetch). Free defaults:

| Source | What | Script |
|--------|------|--------|
| **Slugscout (desktop P0)** | Pre-verified live boards (`ats_slugs_AI_ML_DS_USA.csv`, `ats_slugs_all_live_boards.csv`) | `--sources slugscout_ai` / `slugscout_live` |
| **LastRound DataHub** | ~9,935 GH/Lever/Ashby (`ats_vendor`, `board_slug`, …) CC BY 4.0 | `scripts/import_public_ats_slugs.py --sources lastround` |
| **open-jobs contributed-slugs** | Community `ats,slug` lines (CC0) | `--sources openjobs_contributed` |
| **open-jobs slugs.json** | ~64k multi-ATS map (opt-in; probe required) CC0 | `--sources openjobs_slugs_json` |
| **kalil ats-scrapers CSVs** | MIT `ats-companies/*.csv` (many ATS) | `--sources kalil` |
| **Feashliaa company JSON** | MIT Common-Crawl-derived slug arrays | `--sources feashliaa` |

Scout cache + exact overlap: `data/ats_slug_imports/` (`INVENTORY.md`,
`OVERLAP_SUMMARY.json`; slugscout CSVs under `slugscout/`). Prefer
`--cache-dir data/ats_slug_imports` for offline dry-runs. Paid Fantastic.jobs
/ RapidAPI is **out of scope** (`--allow-paid` only after Yogesh approves spend).
Always `--probe` before trusting new rows (slugscout pre-verified → probe skipped);
429 → retry queue, never `tried_and_failed`. Ghost 404s are dropped, not
blacklisted from directories.

**Coverage metric:** boards **fetched** + **Open jobs** — not registry size alone.

**Speed implication:** importing ~10k slugs must **not** make daily Discover
fetch every board. Split:

| Track | Cadence | ATS fetch set |
|-------|---------|----------------|
| **HOT** | Daily Discover | `logs/ats_hot_allowlist.json` (~1552 baseline; **never re-snapshot** after expand) ∪ URL seeds ∪ catch-up; `--no-guess`; stamp-first merge |
| **COLD** | Nightly / continuous | Full `ats_companies.json` board fetch + relevance filter; drain probe queue; resolve backlog |

Shared state: SQLite WAL (`data/jobs.db`); rebuild skip-urls after HOT merges;
atomic registry writes; never use `JOBHUNTER_DISCOVERY_INCREMENTAL_MERGE` for
“speed.” Integration: import expands registry → HOT stays delta-fast → COLD
realizes directory coverage → speed-ceiling work (parallel completion,
PRE∥ATS, write chunking) applies to both tracks without blocking import.

### Speed ceiling (Discover + Cleanup)

Full plan: `docs/superpowers/plans/2026-08-25-discover-cleanup-speed-ceiling.md`.

**Do not hang the box:** ThreadingHTTPServer + GIL (keep `/api/jobs` stamp+ETag
only), short SQLite write windows, JobSpy `PER_CALL_TIMEOUT_S=90`, Built In
**sequential** detail (`FETCH_DELAY_S≥1.2`, never parallel), Personio probe
delay + HOT `--no-guess`, ATS JSON workers ≤16–20 (HTML/Personio lower), write
Playwright semaphore ≤2, one cleanup flight idle-gated vs Discover.

**HOT daily env (safe ceiling):**

```bash
# HOT daily (set on the Windows JobHunterNativeStart process / logs/dashboard.env — not a Mac launcher)
export JOBHUNTER_ATS_FETCH_MODE=hot
export JOBHUNTER_DISCOVERY_PARALLEL_ATS_WITH_PRE=1
export SCRAPE_ATS_FETCH_WORKERS=16
export WRITE_DISCOVERED_WORKERS=16
export WRITE_DISCOVERED_STAMP_FIRST=1
# never for speed: JOBHUNTER_DISCOVERY_INCREMENTAL_MERGE=1
```

Windows `logs/dashboard.env` should carry the above (`FETCH_MODE=hot`, PRE∥ATS,
workers=16, stamp-first=1, `JOBS_STORE=sqlite`). Mac `launch_dashboard.sh` also
defaults them for local debug only. Override per shell for COLD
(`JOBHUNTER_ATS_FETCH_MODE=full`). Dashboard Discover passes `--no-guess` when
HOT (or when `JOBHUNTER_ATS_NO_GUESS=1`). Snapshot allowlist **once** before
expanding registry (Discover auto-snapshots if HOT and file missing; never
re-snapshot after expand):

```bash
.venv/bin/python3 scripts/import_public_ats_slugs.py --snapshot-only
```

**Slugscout dry-run** (P0 corpus, no registry write):

```bash
.venv/bin/python3 scripts/import_public_ats_slugs.py --dry-run \
  --sources slugscout_ai --cache-dir data/ats_slug_imports
```

**Refresh tier1** after copying updated slugscout CSVs (5226 AI boards → ~3973 supported tier1 slugs as of 2026-08-25; gaps: Workday sampling, Workable IP block, JS platforms, UKG not in scrape_ats yet):

```bash
.venv/bin/python3 scripts/import_public_ats_slugs.py --refresh-tier1 \
  --cache-dir data/ats_slug_imports
```

**COLD tier1 shard** (`logs/ats_cold_tier1.json` ~3973 slugs; `ats_cold_shard_fetch.py`):

```bash
JOBHUNTER_ATS_FETCH_MODE=full JOBHUNTER_ATS_COLD_TIER1_ONLY=1 JOBHUNTER_ATS_COLD_SHARD=0/5 \
  .venv/bin/python3 scripts/ats_cold_shard_fetch.py --shard 0/5 --tier1-only
```

**Community adaptations — validation & tuning** (phases A/B/C; spec:
`docs/superpowers/specs/2026-08-26-community-adaptations-design.md`):

```bash
# Capture baseline once before registry/HOT changes
./scripts/validate_adaptations.sh --capture-baseline

# Fast unit + integration checks (~30s, no network)
./scripts/validate_adaptations.sh --phase all --skip-soak

# After a phase soak run — fail on Open/staffing regression
./scripts/validate_adaptations.sh --phase A --compare-baseline

# Tier-1 → HOT promotion (append-only; default cap 500)
.venv/bin/python3 scripts/promote_tier1_to_hot.py --dry-run
.venv/bin/python3 scripts/promote_tier1_to_hot.py --max-slugs 500

# Probe yield + board miss reports (Phase C observability)
.venv/bin/python3 scripts/report_probe_yield.py
.venv/bin/python3 scripts/report_board_misses.py --json-out logs/board_miss_report.json

# Parser/salary backfill on existing jobs (dry-run first)
.venv/bin/python3 scripts/backfill_salary_location_stamps.py --dry-run --limit 500
```

Gate checklist: `docs/superpowers/specs/2026-08-26-adaptation-gates.md`.

Master plan: `docs/superpowers/plans/2026-08-25-coverage-speed-master.md`.
Cleanup: queue-when-busy partial (`cleanup_pending`); full idle gate pending;
auto-maintenance stays off unless explicitly enabled.

### Discovery — ATS board scrape (`scrape_ats.py`)

Dashboard **Discover** continues from `logs/discovery_checkpoint.json` by default
(completed sources skipped; **Fresh run** in the popover clears the checkpoint).
**Reopen dashboard:** incomplete / completing checkpoints **auto-resume** in the
background by default (scrape or completion-only — status bar shows *Resuming…* /
*Completing…*; if the prior run stopped mid-write, *Resuming after interrupted
write…* with `last_interruption` in `/api/status`). Opt out with
`JOBHUNTER_DISCOVERY_AUTO_RESUME=0` (then click Discover to continue). During
completion-only recovery, Discover popover sources show **merged** / **done**
(not pending). `write_discovered_jobs` ingest uses phase **Writing jobs…** (`write`);
tag/prune are separate completion steps. `started_at` in status falls back to
checkpoint `run_id` when missing.
Checkpoint v2 tracks completion phases (`merge`, `dedup_jobs`, `backfill_jd`,
`resolve`, `tag`, `prune`); cleared only when all are done.
Last outcome (`success`/`failed`/`interrupted`/`partial`) lives in
`dashboard/discovery_last_run.json` and shows in the Discover popover.
Scrapers get `logs/discovery_skip_urls.json` so known jobs.json/blocked URLs
(and posting_keys) are not re-fetched; Built In / ATS detail platforms skip
per-URL detail GETs, scout/feeds drop known rows after the bulk list.
`run_scout_scrape_then_dedup` runs `scripts/scrape_ats.py`
after scout. **Listing relevance** (`scripts/listing_relevance.py`): a row
passes dedup when a data/AI/ML keyword hits the **title OR the first ~500
chars of the description** (conservative; avoids generic "Software Engineer"
FPs). Offline replay + recall: `scripts/eval_discovery_filters.py`
(`--compare-title-only`, `--scout-cap N`, `--listings-glob`). **Scout cap:**
default `--results-per-term` is **60** (was 40); override with env
`JOBHUNTER_SCOUT_RESULTS_PER_TERM` (dashboard passes it to scout). Tradeoff:
higher cap → more LinkedIn/Indeed rows per term (better recall on long-tail
titles, more scrape time + dedup noise); lower cap → faster runs but
`scout_not_fetched` drops on eval. Two extra US search terms:
`staff machine learning engineer`, `applied machine learning`. Dedup skip
counts surface live in discovery status `progress.by_reason`.
**Merge (phase-batch, default):** after PRE_ATS scrapes finish
(and again after ATS), each source listing is `dedup_listings`'d in parallel,
then **one** `write_discovered_jobs` call ingests all qualified files (single
`jobs.json` / SQLite lock). **Streaming (default):** each source dedup+writes
as soon as its scrape finishes and enqueues per-job completion workers
(`JOBHUNTER_DISCOVERY_STREAMING=0` restores phase-batch). Mid-scrape per-source
merge without completion workers is opt-in via
`JOBHUNTER_DISCOVERY_INCREMENTAL_MERGE=1` (jobs show up sooner in the UI; more
lock contention). **Source scrape parallelism:** within PRE_ATS (and within
ATS) every enabled source runs in a `ThreadPoolExecutor` sized to the batch
(`workers=len(batch)` — not artificially capped). ATS waits for PRE_ATS by
default so `scrape_ats` can seed board slugs from today's aggregator listing
URLs (same-run sibling roles). Opt-in overlap:
`JOBHUNTER_DISCOVERY_PARALLEL_ATS_WITH_PRE=1` starts ATS alongside PRE_ATS,
then runs a seed catch-up that extracts new slugs from today's PRE listings
and fetches only those boards. **`write_discovered_jobs` workers:** default
**12** (`WRITE_DISCOVERED_WORKERS`, max 16). Post-scrape **completion
pipeline** (also on startup when scrape already finished): `dedup_jobs` →
**`backfill_jd`** → tag sweep (yoe/wm/clearance/salary from JD) →
rule-based prune (no HTTP closed-posting). **Apply-URL resolve is manual
only** — per-job **Resolve ATS/URL** or Discover → **Resolve**
(`POST /api/discover/resolve-links`). Opt in to auto-resolve during Discover
with `JOBHUNTER_DISCOVERY_AUTO_RESOLVE=1` (then **`backfill_jd` ‖ `resolve`**
parallel by default; force serial with `JOBHUNTER_DISCOVERY_SERIAL_COMPLETION=1`).
**JD backfill is on by default** during Discover/Cleanup + background drip;
opt out with `JOBHUNTER_DISCOVERY_BACKFILL_JD=0` (per-job **Fetch JD** still
works). **Block / challenge pages** (`scripts/block_page.py`): suspicious
activity, access denied, Cloudflare interstitials, empty shells are classified
as `blocked` / `challenge` — never stored as a complete JD, stamped
`jd_fetch_blocked` / `jd_fetch_challenge` with a clear message, one short
retry then give up (never CAPTCHA solve, no proxies). Manual **Resolve ATS**
surfaces the same “try later or open in browser” message and will not
overwrite a good apply URL with a wall URL. LinkedIn batch resolve in the resolver stays off unless
`JOBHUNTER_DISCOVERY_RESOLVE_LINKEDIN=1`.
**Streaming env:** `JOBHUNTER_DISCOVERY_STREAMING=1` (default) per-source flush
+ completion worker pool; `JOBHUNTER_DISCOVERY_COMPLETION_WORKERS=4` (max 16).
Orphan `listings/*.json` files are merged on startup if found.
**Per-platform timeout is 1800s** (300s was killing Greenhouse/
Ashby mid-fetch). Known slugs are fetched first; `--max-guesses` (default 80)
runs afterward with `--guess-budget-s` (default 180) so guessing cannot steal
the whole budget. **Still excluded:** Workday/iCIMS (never scrape / never CAPTCHA).

**Adaptive recency** (`scripts/adaptive_recency.py`): last successful Discover
N days ago → lookback **N+1**, floor **7**, cap **10**. Discover popover lets
you pin **1–10 days** per date-filter source (`source_days` in
`logs/discovery_settings.json`); a pin beats adaptive. Unpinned sources use
the adaptive window. Persisted as `last_successful_discover_at` in
`logs/discovery_settings.json` when a run ends with outcome `success`.
Scout `--hours-old` = days×24. Built In `--days-since-updated` is any int 1–10.
Adzuna `--max-days` when keys exist.

**Adzuna JD quality:** the official search API returns a **~500-char truncated
`description`** (ellipsis). There is **no fuller detail API**; `/land/ad/{id}`
is a click-tracker (often Appcast, 403 to bots) and `/details/{id}` is often
404. Scrapes store the cleaned API snippet + `adzuna_id`. Full JDs require
**Resolve ATS** (or an already-resolved Greenhouse/Ashby/Lever/… apply URL)
then `backfill_missing_jds.py --source adzuna --force` (or the Discover
backfill drip). Re-fetching Adzuna search does not lengthen the snippet.

US feed scrapers (PRE_ATS phase, like scout): `scrape_remoteok.py` (untagged
feed + `?tag=` union for ai/python/data/devops/ml), `scrape_remotive.py`
(**one untagged GET** — category feeds are byte-identical; coverage-neutral),
`scrape_jobicy.py` (`count=100` API max, industry union; no pagination),
`scrape_rss_feeds.py` (WWR programming+devops+backend, split Authentic Jobs
keyword feeds, Jobspresso). **None of those APIs expose a days/max_days
param** — they dump the current public feed; we do not drop older items
client-side. All still title-filter via `RELEVANT_KEYWORDS`.
Adzuna US (`scrape_adzuna.py --country us`): 50 results/page × 3 pages/term;
**0 listings without API keys** (never invent keys). Discover keeps the full
US term list (K=11–14); do not apply continuous-poll K=10.

**HTTP (Discover):** listing and detail fetches send `Accept-Encoding: gzip, deflate`
and decompress (`scripts/http_decode.py`). Discover **never** sets
`JOBHUNTER_LISTING_CONDITIONAL=1` and **never** sends `If-None-Match` (B1:
same listing URLs are used by JD extractors / `probe_slug`). Dashboard
`_apply_dashboard_env_defaults` forces `JOBHUNTER_LISTING_CONDITIONAL=0` and
`JOBHUNTER_FINGERPRINT_GATE=0`. Fingerprints are post-ingest only; Discover
does not skip boards on fingerprint match.

**HOT ATS (daily Discover default):** `JOBHUNTER_ATS_FETCH_MODE=hot` (allowlist
∪ newly extracted slugs, `--no-guess`). COLD/full is a separate nightly or
explicit Full toggle — do not skip `extract_slugs` on Discover.

**Built In pagination:** stop on an empty page (zero listings) or 2 consecutive
pages with no new URLs. Do **not** stop on a partial page. Keep all 12 terms
and adaptive 7–10d. Search URL is robots-disallowed; Discover keeps it
(`robots_allowed=false` in poll_metrics). Do not switch to category-only.

**Expresskaam:** paginate all `totalPages`; never all-known early-stop.
Discover `--days` is adaptive 7–10 (not days=1).

`listings/poll/` is outside Discover glob (`scan_orphan_listings` /
`extract_slugs` skip `poll/`). Poll listings never merge into Discover.

**Expresskaam** (`scrape_expresskaam.py`, PRE_ATS with scout/builtin/feeds):
public JSON API at `api.expresskaam.com`. Default filters: **USA**
(`--country United States`), **Technology** (`--job-category`), **last 7 days**
(`--days`, adaptive/pinnable like Built In). Paginates ~100/page with 1s delay;
urllib only. Relevance via `listing_relevance.py`. Listing path:
`listings/<date>-expresskaam.json`. Apply URL is the external ATS link.

| Platform | Endpoint pattern |
|----------|------------------|
| Greenhouse / Lever / Ashby / Recruitee / Personio | existing |
| SmartRecruiters | `api.smartrecruiters.com/v1/companies/{slug}/postings` |
| Workable | `apply.workable.com/api/v1/widget/accounts/{slug}` (+ v2 detail for JD) |
| Rippling | `ats.rippling.com/api/v1/board/{slug}/jobs` |
| Breezy HR | `{slug}.breezy.hr/json` |
| BambooHR | `{slug}.bamboohr.com/careers/list` (+ `/detail` for JD) |
| Teamtailor | `{hostname}.teamtailor.com/jobs.json` |
| JazzHR | `{slug}.applytojob.com/apply` (SSR board + ld+json detail) |
| Pinpoint | `{slug}.pinpointhq.com/postings.json` |

Registry: `ats_companies.json` (self-expands from listing URLs + slug guesses).
**Still excluded:** Workday/iCIMS (Akamai/CAPTCHA), Jobvite/Gem/Dover/Comeet
(no reliable free board JSON), Zip/Glassdoor (aggregators), Taleo/SuccessFactors/Avature.
Self-test: `python3 scripts/test_scrape_ats_platforms.py` (fixtures + optional `--live`).

### Continuous poll (adaptive, opt-in)

Long-lived adaptive poller — **default OFF**. Manual **Discover** stays the
full catch-up path (full term lists, 7–10d lookback). Never CAPTCHA /
never-submit; does not touch fastfill.

| Piece | Path |
|-------|------|
| Runner | `scripts/continuous_poll.py` |
| Production | `JobHunterNativeStart` poll child on Windows (WSL `jobhunter-poll.service` is DISABLED) |
| Legacy loop | `scripts/run_continuous_poll_supervised.sh` (not prod) |
| State v2 | `logs/continuous_poll_state.json` (`sources` + `units` + EWMA + `network_throttle`) |
| Metrics | `logs/poll_metrics.jsonl` (rotate 10 MB × 5) |
| Quota | `logs/poll_quota.jsonl` (Adzuna per-HTTP) |
| HTTP cache | `data/http_cache.db` (validators + fingerprints, WAL) |
| Poll listings | `listings/poll/` (outside Discover glob) |
| Skip-URLs | `logs/continuous_poll_skip_urls.json` (rebuild 15 min or jobs.db mtime) |
| Analyze | `scripts/poll_analyze/*.py` (recommend only; run after 24h) |
| Plan | `skyvern_runtime/exp_plan_validation_20260901/FINAL_PLAN.md` |

**Enable (production = `JobHunterNativeStart` — see Production run):**

```bash
.venv/bin/python3 scripts/continuous_poll.py --status
JOBHUNTER_CONTINUOUS_POLL=1 .venv/bin/python3 scripts/continuous_poll.py --once
.venv/bin/python3 scripts/continuous_poll.py --dry-run --once
```

**Env (Windows native poll / leftover supervised script sets HOT + conditional GET):**

| Var | Default | Meaning |
|-----|---------|---------|
| `JOBHUNTER_CONTINUOUS_POLL` | `0` | Master switch |
| `JOBHUNTER_CONTINUOUS_POLL_SCOUT` | `0` | Indeed/LinkedIn (leave off) |
| `JOBHUNTER_ATS_FETCH_MODE` | `hot` (supervised) | HOT allowlist boards only |
| `JOBHUNTER_LISTING_CONDITIONAL` | `1` (supervised) | gzip + conditional GET on listings |
| `JOBHUNTER_FINGERPRINT_GATE` | `0` | Record fingerprints; **gate stays OFF by default**. Enable `=1` only after 48h poll logs show safe FP deltas (false-negative audit). Code paths are tested; Discover still forces `=0`. |
| `JOBHUNTER_CONTINUOUS_POLL_MERGE` | `1` | dedup → write_discovered_jobs |
| `JOBHUNTER_NIGHT_QUIET` | `0` (unset) | Night quiet stretch; **default OFF** — daytime cadence overnight |

**Network throttle:** `scripts/poll_adaptive.py` EWMA-learns per-unit
`relevant_new` / `latency_ms` / `error_rate` / `empty_streak` and scales
`UNITS_PER_TICK` 64→48→32 on rising p95, 429/503/connect, or `tick_ms` >
tick interval. Recovers one step after 2 healthy ticks. Hot sources stay
in a 15–30m SLA except severe 429 storms. Logs `type=network_throttle`.

**ACTIVE floor retunes:** do **not** guess from one session — wait for ≥48h `poll_metrics.jsonl` + `poll_analyze/tier_floor_recommend.py`. Prior poll opts must stay green.

Yields while Discover checkpoint status is `running`, `completing`, or
`incomplete`. ATS poll uses `--slug-file` batches (no `extract_slugs`).
Built In continuous: K=6 terms, days=1, ≤2 pages, **45 min** start interval.
Adzuna: 1 term/tick round-robin, K=10 set, ~45/day budget.

**Night quiet (default OFF):** `JOBHUNTER_NIGHT_QUIET` unset/`0` → daytime
cadence overnight (policy 2026-09-14). Opt-in with `JOBHUNTER_NIGHT_QUIET=1`
for 18:00–09:00 America/New_York ×3 intervals + ATS units/tick ×0.25 (stored
day rates unchanged). Window/mult overrides: `JOBHUNTER_POLL_TZ`,
`JOBHUNTER_NIGHT_QUIET_START/END`, `JOBHUNTER_NIGHT_INTERVAL_MULT`,
`JOBHUNTER_NIGHT_UNITS_FRACTION`. Plan: `skyvern_runtime/continuous_poll_opt_20260902/PLAN.md`.

**After 24h — optimize from logs:**

```bash
python3 scripts/poll_analyze/daily_summary.py
python3 scripts/poll_analyze/304_rate_by_platform.py
python3 scripts/poll_analyze/false_negative_audit.py
python3 scripts/poll_analyze/tier_floor_recommend.py
```

**Critical tests (CI + local):**

```bash
./scripts/run_critical_tests.sh
# includes poll_units / continuous_poll / http_cache / fill_worker / OmniDex / dashboard auth+mutex
```

Coverage map / backlog: `COVERAGE.md`. Workflow: `.github/workflows/critical-tests.yml`.

**Manual (not automated):** Tailscale Serve login e2e; live PartyRock signed-in tailor on Windows `ChromePartyRock` (never wipe profile / Singleton* from WSL); headed fill against live ATS (dummy profile only).

Narrow poll-only: `.venv/bin/python3 -m unittest scripts.test_continuous_poll scripts.test_poll_log scripts.test_poll_units`

### Discovery — India region (opt-in)

US is the default; India is opt-in via the Discover popover
(`discover_us`/`discover_india` in `logs/discovery_settings.json`, never both
false; server exports `JOBHUNTER_DISCOVERY_REGIONS` to scrapers). Region gate
lives in `scripts/discovery_filters.py` (mirrored in `app.js` — keep in sync).
When India is on: `scout.py` adds an India pass (`location=India`,
`country_indeed=india`, same `--out` file), the ATS boards keep India roles
(India-heavy slugs seeded in `ats_companies.json`), and the India-only sources
run — `scripts/scrape_internshala.py`, `scripts/scrape_hirist.py`,
`scripts/scrape_cutshort.py`, `scripts/scrape_adzuna.py` (shared helpers in
`scripts/india_scrape_common.py`). **Hirist / Cutshort are soft-disabled
(2026-08):** Hirist's public search JSON returns 404 (auth API only) and
Cutshort's jobs API returns 401 without a key — Discover marks them `failed`
with a broken reason in `source_health` instead of silent 0 forever; scrapers
accept `--force` to re-probe. Adzuna needs `ADZUNA_APP_ID`/`ADZUNA_APP_KEY`
(env wins) or the same values as `adzuna_app_id`/`adzuna_app_key` in git-ignored
repo-root `web_keys.json`; with no keys it skips loud (UI shows skipped / missing
keys, no crash — do not invent credentials). Built In stays US-only. Ops
**Region** filter = `All`/`US`/`India`; jobs carry a `region` stamp; INR/LPA
parsed display-only (never prunes). Full notes + Wave B backlog:
`ats_notes/INDIA_DISCOVERY.md`.

### Discovery — Indeed tombstones
Indeed job identity is the ``jk=`` query param (path is always `/viewjob`).
`scripts/blocked_urls.py` keeps ``jk`` in path-only block keys so deleting one
Indeed listing cannot tombstone every Indeed URL. Legacy bare
`https://indeed.com/viewjob` poison keys are purged via
`purge_poison_indeed_viewjob_keys()`.

### Discovery — Built In + JD extract + ATS HTML
`scripts/scrape_builtin.py` uses adaptive HTTP pacing (delay grows on 429, cools on success). HTML fetch order: optional **Scrapling** chrome-TLS (`scripts/scrapling_fetch.py`) → urllib → on 429 / challenge wall / thin SPA shell, Scrapling Dynamic then Stealthy → headless Playwright (`scripts/pw_fetch_html.py`). `scripts/extract_job_posting.py` and `scripts/scrape_ats.py` HTML GETs use the same Scrapling cascade when installed. Board scrape never uses Scrapling for Workday/iCIMS; LinkedIn **apply-URL resolve** (`linkedin_resolve_apply.http_fetch_linkedin_job`) optionally tries Scrapling chrome-TLS with `li_at` cookies first, then soft-falls back to `requests` (disable with `JOBHUNTER_SCRAPLING_LINKEDIN=0`). Never solves CAPTCHA (`JOBHUNTER_SCRAPLING_SOLVE_CF` defaults OFF).

Challenge detection ignores cosmetic `.grecaptcha-badge` / recaptcha script noise so Ashby/Workable boards are not false-positived.

Optional install (fail soft if missing)::

```bash
.venv/bin/python3 -m pip install "scrapling[fetchers]"
.venv/bin/scrapling install          # browsers for Stealthy/Dynamic
.venv/bin/playwright install chromium  # if Dynamic complains after a playwright bump
```

Disable Scrapling with `JOBHUNTER_SCRAPLING=0`.

Side-by-side fetch bench (same ~8 boards)::

```bash
unset PLAYWRIGHT_BROWSERS_PATH   # or point at ~/Library/Caches/ms-playwright
.venv/bin/python3 scripts/bench_scrapling_fetch.py
# writes scripts/scrapling_bench_results.json
```

## Manager bridge (Claude Manager ↔ Cursor Executor)

File-based task queue for fastfill improvement — no APIs.

| Item | Path |
|------|------|
| Protocol | `skyvern_runtime/manager_bridge/PROTOCOL.md` |
| Claude Manager prompt (paste into Claude Code) | `skyvern_runtime/manager_bridge/CLAUDE_MANAGER_PROMPT.md` |
| Cursor executor instructions | `skyvern_runtime/manager_bridge/CURSOR_EXECUTOR.md` |
| Living status | `skyvern_runtime/manager_bridge/STATUS.md` |
| Post task (Manager) | `scripts/manager_bridge/post_task.py` |
| List inbox | `scripts/manager_bridge/list_inbox.py` |
| Ack task (Executor) | `scripts/manager_bridge/ack_task.py` |
| Post result (Executor) | `scripts/manager_bridge/post_result.py` |
| Heartbeat | `scripts/manager_bridge/heartbeat.py` |

```bash
# from repo root
PY=skyvern_runtime/venv/bin/python
$PY scripts/manager_bridge/list_inbox.py
$PY scripts/manager_bridge/heartbeat.py --check-gates --check-chrome
```

Yogesh: paste `CLAUDE_MANAGER_PROMPT.md` into Claude Code as Manager; tell Cursor **"Execute manager bridge inbox task"** to run Executor.

## Reliability contracts — how to verify

**Live port:** dashboard sticks to `http://127.0.0.1:8787`. Refresh/Quit/restart
must not hop to `:8788` while the UI window stays on `:8787`. Opt-in hop only
via `JOBHUNTER_ALLOW_PORT_HOP=1` or an explicit `JOBHUNTER_DASHBOARD_PORT`.

### Tailscale phone access (Phase 1)

Reach the **Windows-hosted** dashboard from Mac or Android **on or off home Wi‑Fi**
via the same Tailscale account — no public-internet exposure of `:8787`.

See also: **Remote access (Mac + phone off-LAN)** and **Windows LAN server + Mac
fill client** below. Prod bind is native Windows `:8787` (no WSL portproxy).

**Password (required for any non-loopback bind):**

```bash
# Option A — env (session / launchd / shell before starting dashboard)
export JOBHUNTER_DASHBOARD_PASSWORD='pick-a-strong-password'

# Option B — local file (gitignored; never commit)
umask 077
printf '%s\n' 'pick-a-strong-password' > logs/dashboard_password
```

When a password is set:
- **Localhost** (`http://127.0.0.1:8787` / `http://localhost:8787` from a
  loopback client): no login — full **owner** access.
- **Tailscale / LAN / phone**: login required. Owner password → full access;
  guest password (`logs/dashboard_guest_password` or
  `JOBHUNTER_DASHBOARD_GUEST_PASSWORD`) → **view-only** (Open jobs, filters,
  JD, apply links). Mutating APIs return 403 for guests.

```bash
# Guest password (gitignored; chmod 600)
umask 077
printf '%s\n' 'pick-a-guest-password' > logs/dashboard_guest_password
chmod 600 logs/dashboard_guest_password
```

Machine clients: `Authorization: Bearer <owner-or-guest-password>` (no idle
cookie). Session cookie carries role `owner` | `guest`, `SameSite=Lax`,
`Path=/`, `Secure` only on HTTPS. **Idle timeout:** 30 minutes without an
authenticated page/API hit → next request gets login again (sliding window;
polls/clicks refresh). Localhost bypass is unchanged (no login, no idle).

**Bind options (pick one):**

1. **Preferred:** keep `JOBHUNTER_DASHBOARD_HOST=127.0.0.1` and use
   [Tailscale Serve](https://tailscale.com/kb/1242/tailscale-serve) to publish
   `:8787` onto the tailnet (HTTPS + MagicDNS if configured).
2. **Direct:** set password first, then bind the Tailscale IP or all interfaces:
   `JOBHUNTER_DASHBOARD_HOST=100.x.y.z` or `0.0.0.0`. The server **refuses**
   open bind without a password.

Origin allowlist includes Tailscale CGNAT `100.64.0.0/10` so POSTs from
`http://100.x.y.z:8787` on the phone are not CSRF-blocked.

**Mac + Android checklist (Windows host):**

1. Install Tailscale on **Windows laptop**, Mac, and Android; same account.
2. All devices show **Connected** (works off-LAN — coffee shop, LTE, etc.).
3. On Windows: `tailscale ip -4` in PowerShell → note `100.x.y.z` (Windows tailnet IP).
4. Windows `JobHunterNativeStart` running with password set (see Windows LAN section).
5. **Option A (best for phone):** Tailscale Serve on Windows → HTTPS MagicDNS URL.
6. **Option B:** phone browser → `http://100.x.y.z:8787/` → owner or guest login.
7. Guest password → view-only; owner password → full ops (Discover, Fill dispatch, etc.).

```bash
curl -sS http://127.0.0.1:8787/api/build | python3 -m json.tool
# expect build_id + port 8787
curl -sS -D- -o /dev/null http://127.0.0.1:8787/ | head -20
# expect X-JH-Build and Cache-Control on HTML
# With password set, unauthenticated /api/jobs is 401; after login cookie or:
# curl -sS -H "Authorization: Bearer $JOBHUNTER_DASHBOARD_PASSWORD" http://127.0.0.1:8787/api/jobs
time curl -sS -o /dev/null -w '%{http_code} %{time_total}\n' http://127.0.0.1:8787/api/jobs
# expect 200 and well under ~1s after warm cache (or 401 if auth on and no cookie)
# API search takes bare tokens (UI fielded search uses `jd: python` and strips
# prefixes client-side before calling this endpoint).
curl -sS 'http://127.0.0.1:8787/api/jobs/search?q=python' | head -c 200
curl -sS http://127.0.0.1:8787/api/discover | python3 -c \
  'import sys,json; d=json.load(sys.stdin); print(d.get("adzuna_keys_configured"), d.get("adzuna_keys_detail"))'
```

## Windows LAN server + Mac fill client

**Split architecture:** native Windows runs the server (dashboard, `jobs.db`, Discover,
continuous poll, PartyRock tailor/PDF). Mac is a thin client — browser to the
Windows dashboard; **only** headed `fast_fill` runs locally on Mac Chrome.

| Role | Host | Runs |
|------|------|------|
| Server | Windows 10 (`C:\Users\yoges\job-hunter` + `.venv-win` + `JobHunterNativeStart`) | Dashboard `:8787`, discovery, poll, **PartyRock** (ChromePartyRock profile) |
| Fill client | Mac | `scripts/run_fill_worker_supervised.sh` on `:8791`, Mac Chrome for autofill |

### PartyRock on Windows (persistent login)

Yogesh signed into PartyRock in Windows Chrome (**2026-09-02**). Automation reuses that session — you can ignore Chrome for PartyRock day-to-day; Start/tailor attaches via CDP `:18800`.

| Item | Value |
|------|--------|
| Profile (never wipe) | `C:\Users\yoges\AppData\Local\JobHunter\ChromePartyRock` |
| Chrome | `C:\Program Files\Google\Chrome\Application\chrome.exe` |
| URL | `https://partyrock.aws/` (app URLs from `partyrock.json`) |
| Env | `PARTYROCK_CHROME_USER_DATA_DIR` + `JOB_HUNTER_PARTYROCK_BROWSER` in `logs/dashboard.env` |
| Relaunch | `scripts\open_partyrock_windows.ps1` or WSL `./open_partyrock.sh` |

Mac is **not** the PartyRock browser for this split architecture.

### Windows — start dashboard

**Production:** `JobHunterNativeStart` + `.venv-win` at `C:\Users\yoges\job-hunter` (see Production run).
Auth files (once): `logs/dashboard_password`, `logs/dashboard_guest_password` (mode 600).
Do **not** start the WSL systemd trio. Do **not** recreate or enable `JobHunterWSLWatchdog`. Never start Ubuntu/WSL for prod.
Never run `python -m jobhunter start` on Mac while Windows owns `jobs.db`.

LAN clients (same Wi‑Fi): `http://10.0.0.110:8787/` → login (owner full access,
guest view-only). Tailscale: `https://spiderman.tail393012.ts.net`.

WSL units + portproxy + watchdog are **rollback only** (TOOLS.md Production run).

### Mac — fill worker (headed fast_fill only)

PartyRock stays on Windows. When you click Start/Fast fill, Windows dispatches
the Playwright step to Mac when these env vars are set **on the Windows
dashboard process**:

```bash
# Prefer Tailscale Mac IP (stable off-LAN). Native start.ps1 loads these from
# logs/fill-worker.env + logs/fill_worker_token (never commit the token).
export JOBHUNTER_FILL_WORKER_URL=http://100.88.62.64:8791
export JOBHUNTER_FILL_WORKER_TOKEN='shared-secret-with-mac'
export JOBHUNTER_FILL_WORKER_CALLBACK_HOST=100.105.181.12
```

On Mac:

```bash
export JOBHUNTER_FILL_WORKER_TOKEN='shared-secret-with-mac'
# Bind 0.0.0.0 if Windows must reach Mac over Tailscale/LAN; default 127.0.0.1 for local-only tests
export JOBHUNTER_FILL_WORKER_HOST=0.0.0.0
./scripts/run_fill_worker_supervised.sh
# Or LaunchAgent: scripts/com.jobhunter.fill-worker.plist
# Health: curl -sS http://127.0.0.1:8791/health
# From Windows: curl -sS http://100.88.62.64:8791/health
```

Mac firewall: allow inbound **8791** from Windows Tailscale IP (`100.105.181.12`) — prefer Tailscale over LAN for fill dispatch.

**Interim:** if fill worker is not running, disable Start/Fast fill from remote
LAN until Mac worker is up — owner UI will error on dispatch.

### Auth paths (server-side)

| Path | Purpose |
|------|---------|
| `logs/dashboard_password` | Owner password (or `JOBHUNTER_DASHBOARD_PASSWORD`) |
| `logs/dashboard_guest_password` | Guest view-only (or `JOBHUNTER_DASHBOARD_GUEST_PASSWORD`) |
| `POST /api/login` | Session cookie (`owner` \| `guest`) |
| `GET /api/session` | Role for UI (`role-guest` hides mutating controls) |
| `POST /api/logout` | Clear session |

Loopback (`127.0.0.1` client + Host) → owner bypass (no login). Tailscale MagicDNS
or `100.x` Host → login required (see `dashboard/test_dashboard_auth.py`).
Open bind (`0.0.0.0`) without password → server refuses to start.

Tests: `.venv/bin/python3 dashboard/test_dashboard_auth.py`

## Remote access (Mac + phone off-LAN)

Use when Mac/phone are **not** on the same Wi‑Fi as the Windows laptop (travel,
LTE, different network). **Do not** port-forward `:8787` on your home router to
the public internet — use Tailscale.

**Ranked options:**

1. **Tailscale Serve (recommended for phone)** — HTTPS on tailnet MagicDNS;
   no browser mixed-content issues; cookie `Secure` when `X-Forwarded-Proto: https`.
2. **Direct Tailscale IP** — `http://100.x.y.z:8787` with password auth
   (owner / guest). CSRF allowlist includes Tailscale CGNAT `100.64.0.0/10`.
3. **SSH tunnel from Mac (fallback, not for phone)** — `ssh -L 8787:127.0.0.1:8787
   yoges@10.0.0.110` then `http://127.0.0.1:8787` on Mac. Requires VPN to home
   or direct LAN reachability to `10.0.0.110`.

### Step-by-step: Windows native + Tailscale

**On Windows laptop (server):**

1. Install [Tailscale for Windows](https://tailscale.com/download/windows); sign in.
2. Runtime is `C:\Users\yoges\job-hunter` + `.venv-win` + `JobHunterNativeStart`. Set password files (above).
3. Do **not** start Ubuntu/WSL or the systemd trio, and do **not** recreate `JobHunterWSLWatchdog`. (Rollback only: units + portproxy + watchdog — see Production run.)
4. **Firewall:** allow inbound TCP **8787** on **Private** profile and/or
   Tailscale adapter — **not** exposed to the public internet.
5. Note Windows tailnet IP: `tailscale ip -4` → e.g. `100.x.y.z`.

**Option A — Tailscale Serve (HTTPS, best for Android):**

```powershell
# On Windows (Tailscale 1.52+). Proxies tailnet HTTPS → local dashboard.
tailscale serve --bg --https=443 http://127.0.0.1:8787
# Open the MagicDNS URL Tailscale prints (e.g. https://win-laptop.tailXXXX.ts.net)
```

Login with owner password (full ops) or guest password (view jobs + JD only).
MagicDNS Host still requires login — localhost bypass does **not** apply through Serve.

**Option B — Direct Tailscale IP (HTTP):**

On phone/Mac browser: `http://100.x.y.z:8787/` → login page.

```bash
# Smoke from Mac (off-LAN, on tailnet):
curl -sS -o /dev/null -w '%{http_code}\n' http://100.x.y.z:8787/api/jobs
# expect 401 without auth
curl -sS -H "Authorization: Bearer OWNER_PASSWORD" http://100.x.y.z:8787/api/jobs | head -c 80
# expect 200 JSON
curl -sS -X POST -H "Authorization: Bearer GUEST_PASSWORD" http://100.x.y.z:8787/api/discover
# expect 403 forbidden for guest
```

**On Mac (browser client):**

- Open Serve URL or `http://100.x.y.z:8787/`; sign in once (30 min idle timeout).
- Stop Mac-local dashboard/poll if still running — Windows is source of truth.
- Start fill worker if using Start/Fast fill dispatch.

**On Android phone:**

- Install Tailscale; same account as Windows.
- Serve URL (preferred) or `http://100.x.y.z:8787/`.
- **Guest login** for view-only job browsing; **owner** for full control.

**Security reminders:**

- Never bind `0.0.0.0` without owner password configured.
- Never commit `logs/dashboard_password` or guest file (gitignored).
- Guest role cannot POST discover/fill/prune (403).
- Fill worker token is separate from dashboard password — rotate independently.

**`GET /api/jobs` law:** stamp-only + ETag; no `jd_full` reads; no JD re-parse.
Heavy JD grep is `/api/jobs/search` only (bare tokens). Incomplete-JD / tag
backfill runs in background threads after boot — never blocks first paint.

**Export PDF:** Ops sidebar **Export PDF** (filters toolbar) POSTs current queue +
list filters to `POST /api/jobs/export/pdf` (origin-checked). Page 1 is a
landscape summary table (company, title, location, mode, posted, source, pay,
YOE, clickable apply link, status) — no JDs. Page 2+ is one portrait detail
page per job (full fields + description, truncated at 6k chars).

**Hard-refresh UI:** Cmd+Shift+R on the OmniDex window after server restart;
`index.html` injects `?v=<build_id>` on `/app.js` and `/job_sort.js`.
Posted age / Today filter read only `date_posted` or `date_posted_fallback`
(never `created_at`); undated rows show `—`. Approximate fallbacks (including
`date_posted_source=discovered_at` from discovery-day backfill) render as
`~Nd` in the sidebar / Age column; exact source `date_posted` has no tilde.
After pulling posted-date UI fixes, hard-refresh so `job_sort.js` reloads.

**Posted-date honesty:** a one-shot `backfill_missing_posted_dates.py` filled
~3924 rows from `discovered_at`/`created_at` → `date_posted_fallback` (not a
live site scrape). To upgrade Built In / Lever from the real page or API:

```bash
.venv/bin/python scripts/recover_posted_dates_from_sources.py --dry-run --limit 20
.venv/bin/python scripts/recover_posted_dates_from_sources.py --sources lever
.venv/bin/python scripts/recover_posted_dates_from_sources.py --sources builtin --limit 200
```

**Dashboard regression gate (UI + server):** after any OmniDex bug fix, add or
adjust `dashboard/test_*.js` / `dashboard/test_*.py`, then run:

```bash
./dashboard/regression_gates.sh
# or: .venv/bin/python3 dashboard/regression_gates.py
```

Default lane: all `dashboard/test_*.js` + curated fast Python (lifecycle,
discovery abort/particles/phase map, dashboard bugs, prune, applied address,
job delete, resume-only, triage). Exits non-zero on failure. See
`dashboard/INVARIANTS.md`. Opt-in slow/network tests are listed in
`dashboard/regression_gates.py` (`OPT_IN_PY`).

**Focused tests:**

```bash
python3 dashboard/test_jobs_list_perf.py
python3 dashboard/test_list_tag_stamps.py
python3 dashboard/test_jd_incomplete.py
python3 dashboard/test_list_search_jd.py
python3 scripts/test_prune_tag_goldens.py
python3 scripts/test_posted_date.py
node dashboard/test_job_sort.js
node dashboard/test_posted_date_filter.js
node dashboard/test_list_search.js
```

## Jobs SQLite store (`data/jobs.db`)

Source of truth for job records when enabled — WAL SQLite instead of rewriting
monolithic `jobs.json` on every merge/status update. `jobs.json` stays as an
export/backup (never delete it until exports are verified).

| Path | Role |
|------|------|
| `data/jobs.db` | Primary store (WAL: `data/jobs.db-wal`, `data/jobs.db-shm`) |
| `jobs.json` | Legacy / backup export |
| `scripts/jobs_db.py` | init / import / export / status + library API |
| `scripts/jobs_lock.py` | Dual-mode RMW: SQLite transactions or JSON flock |

**Enable (auto after import):**

```bash
# One-time import (stamp count should match jobs.json)
.venv/bin/python3 scripts/jobs_db.py import
.venv/bin/python3 scripts/jobs_db.py status

# Force modes (default JOBS_STORE=auto)
export JOBS_STORE=sqlite   # always use DB — **prod Windows default**
export JOBS_STORE=json     # force legacy JSON — **tests / offline only**
export JOBS_STORE=auto     # use DB only if populated (default for ad-hoc scripts)

# Optional: rewrite jobs.json after every DB write — LEAVE OFF in prod HOT
# (dual-write thrash). Prefer: jobs_db.py export for intentional backups.
# export JOBS_JSON_EXPORT=1

# On-demand backup export
.venv/bin/python3 scripts/jobs_db.py export
# or: .venv/bin/python3 scripts/jobs_db.py export --out /tmp/jobs-backup.json
```

Wired callers: `write_discovered_jobs` ingest (via `locked_jobs_for_write`),
dashboard `read_jobs` / `/api/jobs` cache stamp, `update_job.py` / `get_job.py`.
Discovery skip-URL sets (`known_job_urls.load_jobs_url_keys`) and
`dedup_listings` existing-URL checks also read via `locked_jobs_for_read()`
when the DB is active — no export required for accurate skip sets.
Tests: `.venv/bin/python3 scripts/test_jobs_db.py`.

**Locking (2026-08-24):** SQLite RMW reads the full snapshot without
`BEGIN IMMEDIATE`, mutates in memory, then applies a short diff transaction
(`apply_rmw_diff`) so GET `/api/jobs`, delete, and skip are not blocked for
the whole ingest window. In-process writers still serialize via `write_serial()`.
`/api/jobs` list responses include top-level `revision`; the UI poll skips a
full 7k-job merge/render when `revision` and `fill_hold_active` are unchanged
(304 ETag still preferred).

**Expected speedup:** single-field / posted-date backfills update one row (ms)
instead of parse+rewrite of a ~12MB JSON under flock; discovery phase-2 merges
upsert only changed/new ids in one transaction instead of serializing the full
file. Concurrent readers use WAL and no longer block on a full-file rewrite.

### Discovery soft-fail vs clean empty

Scout/Indeed (and finalize logic in `dashboard/server.py`): **0 listings** plus
timeout/error signals (`ReadTimeout`, `soft-fail:` log line, non-zero exit)
marks the source **`failed`** (not `completed`) so Discover resume re-runs it.
**Partial listings** with the same soft-fail signals also mark **`failed`**
(incomplete scrape — resume re-runs instead of treating the source as done).
**Exception:** failed + already **merged** listing is not re-scraped on resume
(completion can finish). Clean empty (e.g. RemoteOK all-known, no soft-fail)
stays **`completed`**.

JD backfill batches always exit **0** when the batch finishes; soft fetch
failures must not halt Discover completion (previously exit-1 with
`filled=0 failed>0` forced repeated Discover clicks).

### Discovery merge / LinkedIn resolve / startup completion (2026-08-24)

- **Startup recovery:** dashboard `main()` starts `discovery-startup-recovery`
  when `JOBHUNTER_DISCOVERY_AUTO_RESUME` is on (default). Leftover scrape →
  auto-resume Discover; scrape done → completion pipeline only; unmerged
  `listings/` JSON → merge then complete. Idempotent — safe across reopens.
  Quit/SIGTERM marks checkpoint `incomplete`/`completing` (never stuck
  forever-`running`).
- **Merge incomplete ≠ success:** if nonempty listing files never ingested
  (`write_discovered_jobs` failed or qualified never written), Discover finishes
  **failed/partial**, keeps `logs/discovery_checkpoint.json`, and does **not**
  clear the resume banner. Click Discover again to retry merge.
- **LinkedIn `not_logged_in` / authwall:** under reliable-only resolve these are
  terminal skips (persist login message) — they do **not** set
  `search_attempted` or prune/tombstone the Open job. Open the LinkedIn resolve
  browser (`./open_linkedin_resolve.sh`) and re-run resolve.
- **Skip-URLs:** rebuilt after the pre-ATS phase merge so ATS scrapers see newly
  ingested scout/feed URLs in the same Discover run.
- **Prune tombstones at ingest:** written as `status=deleted` rows; `added` counts
  new tombstones; `skipped_filtered` tracks the prune reason (UI/log).
- **Region stamp:** `region_for_job()` uses location first, then conservative
  JD-only geo cues (`India only`, `must be located in the United States`, etc.).
  Open auto-hide uses the stamped `region` when present (matches Ops filter).

## Related

- [Agent workspace](/concepts/agent-workspace)
