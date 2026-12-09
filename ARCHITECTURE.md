# ARCHITECTURE.md — job-hunter device & data map

**Production truth:** Orange Pi hosts prod (`jobhunter-prod.service`, `:8788`); Mac edits + thin OmniDex client; Windows OmniDex off. WSL systemd is DISABLED.

## Device map

| Device | Identity | Role |
|--------|----------|------|
| Orange Pi `orangepizero3w` | Tailscale `100.126.51.72` · MagicDNS `orangepizero3w.tail393012.ts.net` | **Production.** `/home/yoges/job-hunter-staging`, user `jobhunter-prod.service`, web `:8788` + poll + worker, `data/jobs.db`. PartyRock Chrome is **not** on the Pi. |
| Windows 10 laptop (off) | LAN `10.0.0.110` · Tailscale `100.105.181.12` · MagicDNS `spiderman.tail393012.ts.net` | Historical. Do **not** start dashboard `:8787` or Tailscale Serve. |
| WSL Ubuntu | `/home/yoges/job-hunter` | **DISABLED** — do not start the systemd trio; do not enable `JobHunterWSLWatchdog` |
| Mac | Tailscale `100.88.62.64` · repo `/Users/job/Projects/job-hunter` | Edit tree + OmniDex thin client → `https://orangepizero3w.tail393012.ts.net`. Never `jobhunter start` while the Pi owns `jobs.db`. |
| Android | Same Tailscale account | Phone UI via `https://orangepizero3w.tail393012.ts.net` |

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
| **`data/jobs.db` (SQLite WAL)** | Pi `/home/yoges/job-hunter-staging/data` | **Production** (`JOBS_STORE=sqlite`). Windows path is historical only. |
| `jobs.json` | Export/backup | Intentional `jobs_db.py export` only |
| `JOBS_STORE=json` | Local tests | Critical/thorough suites force JSON so patched temp files work |
| `JOBS_JSON_EXPORT=1` | Dual-write | **Leave OFF** during HOT Discover/poll (warns if set) |

Never migrate live DB recklessly; never hand-edit `jobs.json` (use `jobs_lock`).

## Process split

**Prod (Orange Pi):** user `jobhunter-prod.service` — web `:8788` + poll + worker. **Historical (Windows — do not start):** `JobHunterNativeStart` → `:8787`.

```
JobHunterNativeStart     # Windows supervisor: web + poll + worker
  web :8787              # UI+API; enqueue enrich; no in-process extract/backfill
  poll                   # listings ingest (continuous_poll.py)
  worker                 # JD fetch, LinkedIn resolve, tag/backfill
data\jobs.db             # one SQLite, WAL — keep jobs.db.bak-native-*
Chrome :18801            # Windows Chrome LinkedIn CDP; never destructively managed
```

**Never** run `python -m jobhunter start` on Mac while the Pi owns `jobs.db`.  
WSL systemd trio is **DISABLED** — do not start; do not enable `JobHunterWSLWatchdog`.

`GET /api/health` — uptime, process roles, queue depth (no job-row PII).  
`GET /api/jobs` stamp/ETag contract unchanged.  
Clients: `https://orangepizero3w.tail393012.ts.net`.

## WSL (DISABLED — not prod)

Do **not** start or enable `jobhunter-dashboard` / `jobhunter-poll` / `jobhunter-worker` or `JobHunterWSLWatchdog`. Start/watchdog scripts were deleted; Ubuntu distro + `data\jobs.db.bak-*` remain as a last-resort restore only. See `TOOLS.md`.

## Sync

Mac edit tree is `/Users/job/Projects/job-hunter`. Runtime is Pi `/home/yoges/job-hunter-staging`. SSH: `ssh -i ~/.ssh/jobhunter_pi yoges@100.126.51.72` (`orangepi`). Do not start WSL or Windows `:8787` for prod.

## Auth notes

- Owner password is user-chosen (may be short); login accepts configured value.
- `dashboard_auth.validate_new_password` enforces ≥8 chars for **new** passwords only.
- Guest: `guestaccess@555` (view-only). Never commit password files.
