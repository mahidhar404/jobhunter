# ARCHITECTURE.md — job-hunter device & data map

**Production truth:** native Windows hosts the server; Mac only fills + browses. WSL systemd is DISABLED.

## Device map

| Device | Identity | Role |
|--------|----------|------|
| Windows 10 laptop | LAN `10.0.0.110` · Tailscale `100.105.181.12` · MagicDNS `spiderman.tail393012.ts.net` | Dashboard `:8787` (`JobHunterNativeStart` + `.venv-win` at `C:\Users\yoges\job-hunter`), Discover, poll, worker, PartyRock Chrome |
| WSL Ubuntu | `/home/yoges/job-hunter` | **DISABLED** — do not start the systemd trio; do not enable `JobHunterWSLWatchdog` |
| Mac | Tailscale `100.88.62.64` · repo `/Users/job/Projects/job-hunter` | Fill worker `:8791`, OmniDex thin client → `https://spiderman.tail393012.ts.net`, code edit. Never `jobhunter start` while Windows owns `jobs.db`. |
| Android | Same Tailscale account | Phone UI via `https://spiderman.tail393012.ts.net` |

## Browser matrix (do not cross-wire)

| Browser / profile | Host | Purpose | Kill/exclude |
|-------------------|------|---------|--------------|
| **PartyRock** `ChromePartyRock` | **Windows only** | Tailor / PDF / signed-in PartyRock | Never wipe Singleton*; fill kill lists **exclude** this profile |
| **Fill** `job_hunter_fill_profiles/*` | **Mac only** | Headed Playwright autofill (dummy PII) | May kill fill profiles only; never PartyRock / LinkedIn resolve |
| **LinkedIn resolve** `linkedin_resolve_profile` | **Windows Chrome `:18801`** | Apply-URL resolve for LinkedIn | Excluded from fill Chrome kill lists |
| **OmniDex UI** | Mac browser → Tailscale URL | View/ops UI | No local Mac dashboard in prod |
| Mac `launch_dashboard.sh` / CfT `--app=` | Mac | **Legacy/debug only** | Do not run alongside Windows `JobHunterNativeStart` |

Markers: `scripts/chrome_for_testing.partyrock_exclude_markers()`, `scripts/fastfill/browser_launch.fill_chrome_exclude_markers()`.

## Data dualism

| Store | Where | When |
|-------|-------|------|
| **`data/jobs.db` (SQLite WAL)** | Windows `C:\Users\yoges\job-hunter\data` | **Production** (`JOBS_STORE=sqlite`). Keep `jobs.db.bak-native-*`. |
| `jobs.json` | Export/backup | Intentional `jobs_db.py export` only |
| `JOBS_STORE=json` | Local tests | Critical/thorough suites force JSON so patched temp files work |
| `JOBS_JSON_EXPORT=1` | Dual-write | **Leave OFF** during HOT Discover/poll (warns if set) |

Never migrate live DB recklessly; never hand-edit `jobs.json` (use `jobs_lock`).

## Process split

**Prod (Windows only):** Task Scheduler `JobHunterNativeStart` (AtStartup + AtLogon) → `scripts\windows_jobhunter_start.bat` → `.venv-win\Scripts\python.exe -m jobhunter start`. The venv stub + `Python311\python.exe` is **one process tree** — never kill “the other” python. Wrapper no-ops if the supervisor lock is held or `:8787` is already ours.

```
JobHunterNativeStart     # Windows supervisor: web + poll + worker
  web :8787              # UI+API; enqueue enrich; no in-process extract/backfill
  poll                   # listings ingest (continuous_poll.py)
  worker                 # JD fetch, LinkedIn resolve, tag/backfill
data\jobs.db             # one SQLite, WAL — keep jobs.db.bak-native-*
Chrome :18801            # Windows Chrome LinkedIn CDP; never destructively managed
```

**Never** run `python -m jobhunter start` on Mac while Windows owns `jobs.db`.  
WSL systemd trio is **DISABLED** — do not start; do not enable `JobHunterWSLWatchdog`.

`GET /api/health` — uptime, process roles, queue depth (no job-row PII).  
`GET /api/jobs` stamp/ETag contract unchanged.  
Clients: `https://spiderman.tail393012.ts.net`.

## WSL rollback (DISABLED — not prod)

Do **not** start or enable these unless rolling back:

| Unit | Command |
|------|---------|
| `jobhunter-dashboard.service` | `dashboard/server.py` (`JOBHUNTER_SEPARATE_WORKER=1`) |
| `jobhunter-poll.service` | `scripts/continuous_poll.py` |
| `jobhunter-worker.service` | `python -m jobhunter.worker` |

Rollback recipe (from cutover notes): enable WSL units (`install_wsl_systemd.sh`) + portproxy (`windows_portproxy_dashboard.ps1`) + watchdog (`windows_install_wsl_keepalive_task.ps1` / `JobHunterWSLWatchdog`). See `TOOLS.md`.

## Sync

Mac edit tree is `/Users/job/Projects/job-hunter`. Runtime is Windows `C:\Users\yoges\job-hunter` — not WSL. SSH: `ssh -i ~/.ssh/jobhunter_win yoges@100.105.181.12` (do not start WSL units over SSH).

## Auth notes

- Owner password is user-chosen (may be short); login accepts configured value.
- `dashboard_auth.validate_new_password` enforces ≥8 chars for **new** passwords only.
- Guest: `guestaccess@555` (view-only). Never commit password files.
