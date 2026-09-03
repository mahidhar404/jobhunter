# ARCHITECTURE.md — job-hunter device & data map

**Production truth:** Windows/WSL hosts the server; Mac only fills + browses.

## Device map

| Device | Identity | Role |
|--------|----------|------|
| Windows 10 laptop | LAN `10.0.0.110` · Tailscale `100.105.181.12` · MagicDNS `spiderman.tail393012.ts.net` | Dashboard `:8787` (WSL), Discover, continuous poll, PartyRock Chrome |
| WSL Ubuntu | `/home/yoges/job-hunter` (canonical runtime tree) | web + poll + worker, `JOBS_STORE=sqlite` → `data/jobs.db` |
| Mac | Tailscale `100.88.62.64` · repo `/Users/job/Projects/job-hunter` | Fill worker `:8791`, OmniDex thin client, code edit/sync |
| Android | Same Tailscale account | Phone UI via Serve HTTPS or `http://100.105.181.12:8787` |

## Browser matrix (do not cross-wire)

| Browser / profile | Host | Purpose | Kill/exclude |
|-------------------|------|---------|--------------|
| **PartyRock** `ChromePartyRock` | **Windows only** | Tailor / PDF / signed-in PartyRock | Never wipe Singleton*; fill kill lists **exclude** this profile |
| **Fill** `job_hunter_fill_profiles/*` | **Mac only** | Headed Playwright autofill (dummy PII) | May kill fill profiles only; never PartyRock / LinkedIn resolve |
| **LinkedIn resolve** `linkedin_resolve_profile` | **Windows/WSL** | Apply-URL resolve for LinkedIn | Excluded from fill Chrome kill lists |
| **OmniDex UI** | Mac browser → Tailscale URL | View/ops UI | No local Mac dashboard in prod |
| Mac `launch_dashboard.sh` / CfT `--app=` | Mac | **Legacy/debug only** | Do not run alongside WSL server |

Markers: `scripts/chrome_for_testing.partyrock_exclude_markers()`, `scripts/fastfill/browser_launch.fill_chrome_exclude_markers()`.

## Data dualism

| Store | Where | When |
|-------|-------|------|
| **`data/jobs.db` (SQLite WAL)** | Windows/WSL | **Production** (`JOBS_STORE=sqlite`) |
| `jobs.json` | Export/backup | Intentional `jobs_db.py export` only |
| `JOBS_STORE=json` | Local tests | Critical/thorough suites force JSON so patched temp files work |
| `JOBS_JSON_EXPORT=1` | Dual-write | **Leave OFF** during HOT Discover/poll (warns if set) |

Never migrate live DB recklessly; never hand-edit `jobs.json` (use `jobs_lock`).

## Process split

```
jobhunter start          # supervisor: web + poll + worker (singleton lock)
  web :8787              # UI+API; enqueue enrich; no in-process extract/backfill
  poll                   # listings ingest (continuous_poll.py)
  worker                 # JD fetch, LinkedIn resolve, tag/backfill
data/jobs.db             # one SQLite, WAL, busy_timeout — work_queue lives here
Chrome :18801            # detected (doctor /health); never destructively managed
```

CLI: `python -m jobhunter start|stop|status|doctor` or `./bin/jobhunter …`.  
Doctor fails loud if :8787 is taken, venv is missing, `data/jobs.db` is missing, or CDP `:18801` is absent.

`GET /api/health` — uptime, process roles, queue depth (no job-row PII).  
`GET /api/jobs` stamp/ETag contract unchanged.

On WSL, systemd still owns the three processes (do **not** also run `jobhunter start` — dual writers).  
`jobhunter start` is for a host that is not already running those units.

## WSL production services

**Canonical path:** systemd units only — not supervised bash loops.

| Unit | Command | Memory cap |
|------|---------|------------|
| `jobhunter-dashboard.service` | `dashboard/server.py` (`JOBHUNTER_SEPARATE_WORKER=1`) | 2.5G max |
| `jobhunter-poll.service` | `scripts/continuous_poll.py` | 1.5G max |
| `jobhunter-worker.service` | `python -m jobhunter.worker` | 1.5G max |

Install/enable: `scripts/install_wsl_systemd.sh`  
One-shot dedupe (kill legacy supervised): `scripts/consolidate_wsl_prod.sh`  
Windows watchdog tick calls `scripts/wsl_keepalive_tick.sh` (systemd restart only).

Tailscale `https://spiderman.tail393012.ts.net` stays on WSL `:8787` until a native Windows bind is proven (three `/api/build` 200s via Tailscale **and** Windows localhost, exactly one web+poll, rollback units still installable).

## Sync

```bash
# From Mac (preferred) — no restart unless env/auth must reload
./scripts/sync_to_wsl.sh --git-pull
# Fallback rsync of code (excludes secrets, listings, *.db)
./scripts/sync_to_wsl.sh
# Explicit recycle (kills in-flight Discover/poll briefly):
./scripts/sync_to_wsl.sh --git-pull --restart
```

SSH: `ssh -i ~/.ssh/jobhunter_win yoges@100.105.181.12`

## Auth notes

- Owner password is user-chosen (may be short); login accepts configured value.
- `dashboard_auth.validate_new_password` enforces ≥8 chars for **new** passwords only.
- Guest: `guestaccess@555` (view-only). Never commit password files.
