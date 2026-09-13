# Test coverage map — job-hunter

**Critical (CI, fast):** `./scripts/run_critical_tests.sh` · workflow `.github/workflows/critical-tests.yml` (~133 cases)

**Thorough (offline, broader):** `./scripts/run_thorough_tests.sh` · optional workflow `.github/workflows/thorough-tests.yml` (~133 + ~1850 ≈ 1980 cases)

Run offline (no Tailscale / PartyRock signed-in / live ATS). Dummy/fixture fill only. Suite forces `JOBS_STORE=json` so tests that patch `JOBS_FILE` are not diverted to `data/jobs.db`.

## Critical packs (must stay green)

| Pack | Focus |
|------|--------|
| `scripts.test_poll_units` | Night quiet, COLD/CEILING floors, 404/unit circuit breaker |
| `scripts.test_continuous_poll` | Due selection, per-board ATS outcomes, state |
| `scripts.test_poll_log` | Poll metrics logging helpers |
| `scripts.test_http_cache` | Fingerprint promote, validators, detail-404 circuit |
| `scripts.test_http_client` | etld buckets, conditional GET → 304 |
| `scripts.test_chrome_for_testing` | PartyRock profile/env, never wipe WSL Singleton* |
| `scripts.test_fill_worker` | Fill worker HTTP `/health` `/fill` auth + accept |
| `scripts.test_omnidex_desktop` | OmniDex opens Tailscale URL (not `launch_dashboard`) + rebuild script |
| `scripts.test_platform_detect` | ATS URL detect + fingerprint gate default OFF |
| `dashboard/test_continuous_poll_api.py` | Discover↔poll mutex + supervised poll API |
| `dashboard/test_dashboard_auth.py` | Auth + guest write 403 |
| `dashboard/test_fill_worker_dispatch.py` | Dashboard fill-worker URL/token gate |
| `dashboard/test_discovery_normalize.py` | Extracted source-days / pause-file helpers |
| `dashboard/test_password_policy.py` | New-password min length; existing short OK |

## Thorough packs (critical + broader offline)

Beyond critical, thorough adds:

- **scripts unittest:** scrapers/parsers/http/discovery helpers (`test_scrape_*`, `test_resolve_apply_urls`, `test_http_*` consumers, ATS cold/hot, jobs_db, …)
- **scripts harnesses:** backoff, listing relevance, PartyRock UI unit, scrapling fetch, window geometry, … (not `test_hide_dock_icon` — macOS dock crash)
- **dashboard:** discovery/list/JD/prune/resume/auth-matrix/route tests (everything under `dashboard/test_*.py` except Playwright UI)
- **fastfill:** `unittest discover` under `scripts/fastfill` via `skyvern_runtime/venv` (unit/safety; no headed Chrome required for the pack)
- **route/RBAC:** `dashboard/test_route_auth_matrix.py` (guest write matrix, login roles, stamp-only `/api/jobs` vs `/api/jobs/search`)

Excluded from thorough (manual / interactive):

- `dashboard/test_posted_sort_ui.py`, `dashboard/test_section_filter_state.py` (Playwright headed UI)
- `scripts/test_hide_dock_icon.py` (macOS dock / SIGABRT in automation)
- Fastfill Playwright browser packs + pytest-only modules (see `scripts/run_fastfill_offline_tests.py` SKIP_*); run via skyvern gym / `pytest` when changing fill
- Live Tailscale / PartyRock / ATS — see `scripts/manual_e2e_checklist.md`

## Manual (intentionally not CI)

See **`scripts/manual_e2e_checklist.md`**.

- Tailscale Serve / HTTPS remote login e2e
- Live PartyRock signed-in tailor (Windows `ChromePartyRock` cookies)
- Headed fastfill against real ATS (always dummy profile)
- Live scrape `--live` probes

## Still thin / ops-adjacent (prefer smoke docs)

- `scripts/restart_dashboard_wsl.sh`, `scripts/install_wsl_systemd.sh`
- `scripts/windows_portproxy_dashboard.ps1`
- `scripts/open_partyrock_windows.ps1` / `open_partyrock.sh` (manual CDP)
- Full live ATS board matrix beyond fixture/unit scrapers

Prefer adding unittest for **pure helpers** when touching a script; keep live/network checks opt-in flags.

## How to run

```bash
# Must-pass (what critical CI runs) — ~133 cases, <1 min typical
./scripts/run_critical_tests.sh

# Broader offline pack (critical + dashboard/scripts/fastfill)
./scripts/run_thorough_tests.sh

# Fastfill alone
skyvern_runtime/venv/bin/python -m unittest discover -s scripts/fastfill -p 'test_*.py'
```

See also `TOOLS.md` § Continuous poll / PartyRock / Desktop OmniDex.
