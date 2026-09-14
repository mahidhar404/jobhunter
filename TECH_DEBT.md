# TECH_DEBT.md — burn-down (2026-09-02)

Honest status after this session. **Do not commit secrets. Do not enable fingerprint gate by default without 48h logs.**

## DONE this session

| Item | What landed |
|------|-------------|
| Megamodule chunks (3) | `dashboard/discovery_normalize.py` (source-days / coerce_bool / ATS mode); `dashboard/poll_discovery_pause.py` (Discover↔poll pause file I/O); `scripts/fastfill/platform_detect.py` (PLATFORM_PATTERNS + `detect_platform`). `server` / `fast_fill` re-export for stable imports. |
| Tests for extractions | `dashboard/test_discovery_normalize.py`, `scripts/test_platform_detect.py` (incl. fingerprint gate default OFF), `dashboard/test_password_policy.py` — wired into `run_critical_tests.sh`. |
| Dual-era docs | `TOOLS.md` Production run: native Windows `JobHunterNativeStart` + `.venv-win`. WSL trio DISABLED. OmniDex = Tailscale thin client. |
| Device / browser map | `ARCHITECTURE.md` (Windows PartyRock, Mac fill, LinkedIn resolve Windows, kill/exclude). |
| Two-runtime sync | `scripts/sync_to_wsl.sh` (`--git-pull` preferred; `--push` via Windows `C:/Users/yoges/job-hunter` + WSL mirror — plain Linux scp/rsync fails on Windows OpenSSH). `--restart` is opt-in (env/auth reload or stuck PID), not the default ship step. |
| Ops fragility | Prod is Windows `JobHunterNativeStart`. WSL systemd trio DISABLED — do not start; do not enable `JobHunterWSLWatchdog`. Default fill URL `http://100.88.62.64:8791`; optional `com.jobhunter.fill-worker.plist`. |
| Mac fill-worker LaunchAgent | Installed & loaded: `~/Library/LaunchAgents/com.jobhunter.fill-worker.plist` → `:8791` (`launchctl` gui domain; survives reboot). |
| Data dualism | Documented prod=SQLite / tests=JSON; `JOBS_JSON_EXPORT` warn + unset in WSL starters; no live DB migration. |
| Poll fingerprint | Default remains `0`; code path tested; TOOLS note: enable only after 48h logs. ACTIVE floor retunes documented as remaining. Night quiet now default OFF (`JOBHUNTER_NIGHT_QUIET`). |
| Experiment clutter | Aug–Sep `exp_*` + scrapling snapshots archived under `skyvern_runtime/archive/2026-09/`; `.gitignore` covers archive + `data/archive/`. |
| Security | Owner `1718` untouched; `validate_new_password` ≥8 for **new** only; guest unchanged. |
| Coverage scripts | Critical + thorough runners present; new packs added to critical. |

## REMAINING (deliberate)

| Item | Why it remains | Next safe step |
|------|----------------|----------------|
| Full megamodule split (`server.py` ~16k, `fast_fill.py` ~14k, `app.js` ~10k) | Big-bang rewrite unsafe; only bounded helpers extracted | Next: discovery progress/checkpoint cluster; `fill_from_extract` field loop; `app.js` salary twin de-dup (apiPost already exists) |
| ACTIVE / COLD poll floor retunes | Need ≥48h `poll_metrics.jsonl` | Run `poll_analyze/tier_floor_recommend.py` after logs accumulate |
| Fingerprint gate default ON | False-negative risk until audit | Keep `JOBHUNTER_FINGERPRINT_GATE=0`; flip only with TOOLS + analyze proof |
| Mac↔Windows code drift | Mac is edit tree; Windows `C:\Users\yoges\job-hunter` is the only prod tree | Ship to Windows native tree; do not start WSL units |
| Root-owned dashboard PID | Elevated start left PID as root; yoges cannot pkill | Always start as `yoges`; `--restart` path uses `wsl -u root` kill then `su yoges` start |
| Portproxy after Windows reboot | Manual elevated PowerShell | `scripts/windows_portproxy_dashboard.ps1` (documented) |
| Deeper `app.js` modularization | No JS unit harness beyond small node tests | Extract salary/YOE twins behind existing node tests first |
| Exp folder archival | — | **Done** (2026-09-03): `skyvern_runtime/archive/2026-09/` |

## Invariants to keep green

- Discover↔continuous-poll mutex (`continuous_poll_discovery_pause` + tests in `test_continuous_poll_api.py`)
- Night quiet default OFF (`JOBHUNTER_NIGHT_QUIET` unset/0); opt-in path still tested
- Never submit / never CAPTCHA / dummy fill only
- PartyRock profile never wiped from WSL
- Owner password file value unchanged

## Validation checklist

```bash
./scripts/run_critical_tests.sh
./scripts/run_thorough_tests.sh
# WSL smoke
ssh -i ~/.ssh/jobhunter_win yoges@100.105.181.12 \
  'curl -sS http://127.0.0.1:8787/api/build; curl -sS -m 3 http://100.88.62.64:8791/health || true'
```
