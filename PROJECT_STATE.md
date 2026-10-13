# PROJECT_STATE.md — job-hunter canonical onboarding + state hub

**Start here.** This file is the single entry point for any chat, agent, or Grokbot that needs to understand the project deeply. It links out to authoritative docs; it does not replace them.

| Field | Value |
|-------|--------|
| **As of** | Friday Sep 18, 2026 (cleanup v1 in progress — scratch/dead/docs/SSOT) |
| **Mac edit tree** | `/Users/job/Projects/job-hunter` (also `~/.openclaw/workspace/job-hunter` → same path) |
| **Windows prod tree** | `C:\Users\yoges\job-hunter` |
| **Mac branch / HEAD** | (secondary) — primary ops is Windows |
| **Windows `git` (prod)** | branch `arch/portable-runtime` (RAM thrash cut, coverage adapt, night quiet off, PartyRock AMD, Discover single-row RMW) |
| **Primary ops seat** | **Windows Remote-SSH Cursor** |
| **PartyRock product** | **B1 Grokbot** |

**How to use:** read §1–§4 and **§0 Handoff** first; dive into linked SOAK / CERTAINTY / tools only when your task needs them. Update §4 when soak ends, after deploys, or when agent roles change (§10). Lean pointer: [`HANDOFF.md`](HANDOFF.md).

---

## 0. Handoff (Mon Sep 14, 2026)

**Cleanup v1 in progress** (scratch / dead / docs / SSOT). This file stays the hub.

Windows Remote-SSH Cursor is primary ops; **B1 = PartyRock / OmniDex product**. Poll stays **On** — do not stop or casually recycle.

### Must-know for the next agent

- **Start here:** this file on Windows `C:\Users\yoges\job-hunter`. Lean arc: [`HANDOFF.md`](HANDOFF.md).
- **Poll On** — NativeStart supervisor + continuous_poll; sticky `logs/continuous_poll_enabled.json` enabled=true. Trampoline `.venv-win` stub + Python311 child is **one** tree (not duplicate stacks).
- **Night quiet OFF** — `JOBHUNTER_NIGHT_QUIET` default unset/0; daytime cadence overnight (no ×3 stretch). Opt-in only with `=1`.
- **Coverage adapt** — lag raises slots/scale (levels up to 32 / 0.25). Sensor samples the current ATS catalog and ignores open circuits; expired `circuit_open_until` stamps are cleared on state load (they do not block scheduling). ~2k coverage boards at 24 slots/tick can still read `lag_severe` — that is unit-count math, not a dead source. Teamtailor is coverage ATS (not VIP); last_ok ~2h is the coverage cycle, not a drop. Zero-yield skip no longer parks boards past `t_max`. ATS/Built In batch wall-clock must not count as `tick_overrun`.
- **RAM / Discover** — do not pin full 5.7k-job snapshots in web WS. Streaming tag/prune/backfill uses `locked_job_for_write` (single-row). Full-store RMW clears jobs list + drops snapshot after commit. Prefer web recycle over full stop when shipping Python UI fixes.
- **Built In** — HTTP + ATS apply resolve; 2 terms/tick. Persist `builtin_term_idx` only from the builtin family tick (`_builtin_term_idx_dirty`) — ATS/feeds snapshots were rewinding the cursor to 0 (always `data scientist`/`data engineer`). Stale `logs/continuous_poll_pid.txt` is leftover; health uses `continuous_poll_supervised.pid` + `run_locks/continuous_poll.pid`.
- **Recover** — `JobHunterNativeRecover` async-starts `start.bat` (90s health poll, PT3M ExecutionTimeLimit); health requires `/api/jobs` not just `/api/build`. Wedged `:8787` recycles via stop-then-start.
- **OmniDex** — client loads `/api/jobs` before `/activity`; server activity response cached ~2.5s; Deleted list stamp path + `discovery_complete.is_silent_deleted_job` export (jobs-wedge NameError fix).
- **PartyRock** — `ChromePartyRock` CDP `:18800` on AMD iGPU (`GpuPreference=1` / power saving; GPU-on preferred over `--disable-gpu`); **never wipe** profile.
- **Reboot notes** — prior VIDEO_TDR / dirty reboot thrash tied to GPU + pinned jobs hydrates; after code ship, recycle **web only** (supervisor respawns) and keep poll sticky On.
- **Do not dual-own `jobs.db`** — Windows owns prod SQLite; never `python -m jobhunter start` on Mac while Windows owns the DB; never native+WSL both on `:8787`.
- **Do not start WSL** / `JobHunterWSLWatchdog`.
- **Before recycle / ship** of any breakable surface (not only PartyRock/fit/resolve): `JOBHUNTER_TEST_PYTHON=.venv-win/Scripts/python.exe ./scripts/run_critical_tests.sh` (offline unit/contract gate). Live PartyRock signed-in, headed CAPTCHA, Tailscale e2e, and live ATS scrapes stay manual. Do not own `app.js` snappiness here (parallel agent).

---

## 1. Read this first

### Mission

Find and prepare (never submit) full-time US AI/ML / Data Science / Data Engineering applications for Yogesh. Pipeline: discover → tailor (PartyRock) → compile resume → headed form fill → stop at ready-for-review.

Authoritative workflow: [`PLAYBOOK.md`](PLAYBOOK.md). Workspace norms: [`AGENTS.md`](AGENTS.md). Claude peer cheat sheet: [`CLAUDE.md`](CLAUDE.md). Day-to-day contracts: [`WORKING.md`](WORKING.md).

### Hard safety (never break)

1. **Never submit** — fill, upload resume, stop at ready-for-review (`never_submit: true`).
2. **Never solve CAPTCHA** — stop, set `blocked_captcha`, leave for the human.
3. **Never guess EEO / demographics / work-auth** — ask Yogesh if missing from profile.
4. **Dummy / fixture only for automation** — `DUMMY_PROFILE` + fixture resumes. Never use real `profile.json` PII, `credentials.json`, or tailored resumes unless Yogesh explicitly enables real mode (`TEST_MODE=0` / Test Mode OFF).
5. **No thrash, honest metrics** — skip already-correct fields; verify read-back.
6. **Ask before destructive / external actions** — prefer `trash` over `rm`; no force-push; no outbound comms without approval.

Fill detail: [`.cursor/skills/job-hunter-fill-safety/SKILL.md`](.cursor/skills/job-hunter-fill-safety/SKILL.md), [`.cursor/skills/job-hunter-fastfill/SKILL.md`](.cursor/skills/job-hunter-fastfill/SKILL.md).

### Do not read / touch without ask

`.env`, `credentials.json`, `profile.json`, `web_keys.json`, `resumes/`, `listings/`, `logs/` (unless Yogesh asks). Never hand-edit production job stores — see §2.

---

## 2. Production map

**Windows (`spiderman`) owns production.** Mac is edit tree + fill client + thin UI browser. WSL is rollback only.

| Role | Device | Detail |
|------|--------|--------|
| **Server (source of truth)** | Windows 10 | `C:\Users\yoges\job-hunter` · `.venv-win` · Tailscale `100.105.181.12` · LAN `10.0.0.110` · MagicDNS `spiderman.tail393012.ts.net` |
| **Prod supervisor** | Windows Task Scheduler | **`JobHunterNativeStart`** → `scripts\windows_jobhunter_start.bat` → `.venv-win\Scripts\python.exe -m jobhunter start` (web `:8787` + poll + worker) |
| **Recover (no desktop)** | Windows | **`JobHunterNativeRecover`** (S4U; startup + every 10 min) or `scripts\windows_jobhunter_recover.ps1` |
| **Job store** | Windows | **`data\jobs.db`** (SQLite WAL). `JOBS_STORE=sqlite`. Leave `JOBS_JSON_EXPORT` unset. Intentional export: `scripts\jobs_db.py export`. Keep `jobs.db.bak-native-*`. |
| **UI** | Any Tailscale client | **`https://spiderman.tail393012.ts.net`** (Tailscale Serve → Windows `:8787`). Desktop **OmniDex** = thin client; does **not** start a Mac-local dashboard. |
| **Mac Desktop resumes** | Mac Finder | `~/Desktop/Resumes/Company (Title YYYY-MM-DD).pdf` + `latex/<same-stem>.tex` via `scripts/sync_resumes_to_mac_desktop.py` (SSH). **Not** the same as Windows `resumes/by_company/Company_resume_#####.pdf` (OmniDex/tracker). |
| **Fill client** | Mac | Tailscale `100.88.62.64` · fill worker **`:8791`** (`scripts/run_fill_worker_supervised.sh` / LaunchAgent `com.jobhunter.fill-worker.plist`) |
| **Mac loopback** | Mac debug only | `http://127.0.0.1:8787` — local debug; **not** prod |
| **WSL Ubuntu** | `/home/yoges/job-hunter` | **DISABLED** — leftover systemd start scripts deleted; do not start; do not enable `JobHunterWSLWatchdog`; do not revive |

### Hard ops rules

- Never run `python -m jobhunter start` on Mac while Windows owns `jobs.db`.
- Never dual-own `:8787` / `jobs.db` (native + WSL).
- `GET /api/jobs` is stamp-only + ETag; JD search is `/api/jobs/search`.
- Verify prod: `curl -sf https://spiderman.tail393012.ts.net/api/build`

Full device / browser matrix: [`ARCHITECTURE.md`](ARCHITECTURE.md). Ops specifics: [`TOOLS.md`](TOOLS.md) (Production run). Debt / sync notes: [`TECH_DEBT.md`](TECH_DEBT.md).

### Browser split (do not cross-wire)

| Browser / profile | Host | Purpose |
|-------------------|------|---------|
| **PartyRock** `ChromePartyRock` | **Windows only** | Tailor / PDF / signed-in PartyRock · CDP `:18800` · **never wipe** profile |
| **Fill** Playwright / CfT | **Mac only** | Headed autofill (dummy PII) |
| **LinkedIn resolve** | Windows Chrome `:18801` | Apply-URL resolve (not Easy Apply submit) |
| **OmniDex UI** | Mac/phone browser → Tailscale URL | View / ops |

---

## 3. Agent role matrix

| Agent / seat | Owns | Does **not** own | Notes |
|--------------|------|------------------|-------|
| **Windows Remote-SSH chat** (Cursor on `spiderman`) | **Primary ops** — disk on `C:\Users\yoges\job-hunter`; live prod edits; NativeStart / recover when needed; poll observe/ship when Yogesh asks | Mac-only fill profile; committing unless asked | **Takes over** after Mac Cursor retirement (Sep 10) |
| **B1 Grokbot** | **PartyRock** / OmniDex product lead (UI, tailor UX, resume widgets, dashboard product) | Continuous-poll On/Off; soak recycles; cadence SLA theater | Not the poll operator |
| **Mac Cursor** | ~~Coordination~~ — **RETIRED** (coord ended Sep 10). Mac edit tree still exists at `/Users/job/Projects/job-hunter` for git / fill client | Must not dual-start prod against Windows `jobs.db` | Do not reopen this chat for ops; use Windows Remote-SSH |
| **Claude Code** (peer) | Same repo peer as Cursor; own branch `claude/<topic>`; see [`CLAUDE.md`](CLAUDE.md) | Not a manager of Cursor | Split areas; don’t edit same file simultaneously; note in `memory/YYYY-MM-DD.md` |

**Yogesh rule:** changes land on Windows. Prefer identical content on Mac git tree so the branch can commit later.

---

## 4. Current state (as of Sep 10, 2026)

**Chat / roles:** Mac Cursor **retired** (~05:40 ET). **Windows Remote-SSH = primary ops.** **B1 = PartyRock.** Poll remains **On** (no stop/recycle for this handoff).

Primary soak evidence: [`skyvern_runtime/poll_opt_20260910/SOAK.md`](skyvern_runtime/poll_opt_20260910/SOAK.md) (observe-only pass ~Thu 01:25 ET). Prior mid-soak: [`skyvern_runtime/poll_opt_20260909/SOAK.md`](skyvern_runtime/poll_opt_20260909/SOAK.md). Lean pointer: [`HANDOFF.md`](HANDOFF.md).

### Poll / web (do not carelessly recycle)

| Signal | Value |
|--------|--------|
| Continuous poll | **On** — `running=true`, `process_alive=true` |
| Poll PID (at SOAK) | **298940** (spawned Wed **20:33 ET**); **not** intended upgrade PID 234408 |
| Supervisor pid file | **263872** (Wed 16:35 ET) |
| Sticky enabled | since Wed **16:27:15Z** (upgrade recycle) |
| Web `/api/build` | 200; `started_at` **2026-09-10T00:02:08Z** (Wed 20:02 ET web recycle) |
| Windows HEAD | still **`26cf0e5`** with ship-set **uncommitted** on working tree |
| Build overlay | `26cf0e5-3b6eb5af-c2d70c5a-7ab0bba6-a9d9afda` (**build_id quirk**: overlay SHAs ≠ clean `git rev-parse`) |
| Mac branch | `cursor/poll-lock-yield-cadence` @ **`d8ecc65`** (Windows `git branch` may still show `arch/portable-runtime`) |
| Discover | not running; `paused_for_discovery=false` |
| `exit 120` | none in soak window (historical Sep 4–5 only) |
| Duplicate poll | 0 |

**Guidance:** Poll and web are up. **Do not recycle** unless there is a one-line crash / true outage needing emergency recover. Docs and analysis do **not** need a recycle. Avoid stacking deploys that recycle supervisor while Built In is mid-crawl.

### Soak scorecard (one glance)

| Area | Verdict |
|------|---------|
| VIP Greenhouse / Lever / Ashby 304 | **~95–98%** — leave alone; unique revisit ~20m |
| Coverage Workable `tmax` | **4h landed** (was 12h); freshness catch-up still partial (multi-day ages) |
| Metrics retention `KEEP_ROTATED` | **20** — ~25h jsonl visible — PASS |
| Built In | **Still broken** — empty `[]` listings, 0 yield, multi-minute crawls; empty path still `unchanged` not `failed` |
| Feeds / Himalayas / RSS | Persist **PASS** |
| Adzuna | Fingerprint + gate + drop-prune **PASS**; origin 503s unpaid |
| Scouts | Weekend skip held; post-upgrade afternoon stagger OK; Thu AM floor was pending at SOAK time |
| Errno 36 / charmap | Quiet on current PID |

Soak jobs.db window (Sun 10:50Z → Thu analysis): **427 discovered** (plus deleted/resume_ready noise — see SOAK).

### Ranked remaining work (from SOAK §6)

1. Built In: prove Scrapling-off path + treat 0-URL as `failed` (still #1).
2. Coverage catch-up after `tmax=4h` — observe another weekday before raising slots.
3. Adzuna 503 — keep 60m circuit; optional read-only skip-urls.
4. Confirm LinkedIn 9:10 +15m stagger on a Thursday morning (observe-only).
5. Optional 404 demote-after-3 circuit audit.
6. Process hygiene for Wed `exited -1` thrash — not cadence.
7. Errno 36 — leave lock/yield; optional ASCII if charmap returns.

**Kill list (do not reopen):** no **2785@20m** VIP SLA theater; no 14 coverage slots as product default; no Saturday LinkedIn/Indeed HTTP; no Chrome/CDP on poll.

---

## 5. Poll deep-dive reading order

Read in this order. Do not invent cadence philosophy from titles alone.

| # | Doc | Why |
|---|-----|-----|
| 1 | [`skyvern_runtime/poll_opt_20260910/SOAK.md`](skyvern_runtime/poll_opt_20260910/SOAK.md) | Live soak truth (Thu) |
| 2 | [`skyvern_runtime/poll_opt_20260909/SOAK.md`](skyvern_runtime/poll_opt_20260909/SOAK.md) | Wed noon baseline + upgrade intent |
| 3 | [`skyvern_runtime/poll_grok_20260906/CERTAINTY.md`](skyvern_runtime/poll_grok_20260906/CERTAINTY.md) | Measured vs theater; **kill list** |
| 4 | [`skyvern_runtime/poll_grok_20260906/RESEARCH_GAPS.md`](skyvern_runtime/poll_grok_20260906/RESEARCH_GAPS.md) | Leftover holes after CERTAINTY |
| 5 | [`skyvern_runtime/poll_grok_20260906/GOLDEN_PLAN.md`](skyvern_runtime/poll_grok_20260906/GOLDEN_PLAN.md) | Implementation packaging — obey CERTAINTY overrides |
| 6 | Per-source grok notes | [`vip_ats.md`](skyvern_runtime/poll_grok_20260906/vip_ats.md) · [`coverage_ats.md`](skyvern_runtime/poll_grok_20260906/coverage_ats.md) · [`builtin.md`](skyvern_runtime/poll_grok_20260906/builtin.md) · [`feeds.md`](skyvern_runtime/poll_grok_20260906/feeds.md) · [`adzuna.md`](skyvern_runtime/poll_grok_20260906/adzuna.md) · [`scouts.md`](skyvern_runtime/poll_grok_20260906/scouts.md) |

### Analyzer artifacts

- `skyvern_runtime/poll_opt_20260910/soak_analyze.py` + `analysis_output.txt`
- `skyvern_runtime/poll_opt_20260910/post_upgrade_slice.py` / `.txt`
- Saturday baseline (cited by CERTAINTY): `skyvern_runtime/poll_opt_20260906/analysis_output.txt`
- Sep 3 304 baseline: `skyvern_runtime/poll_opt_20260903/SUMMARY.md`

### Mac blind spot

**Saturday / Sep 3 `poll_opt_*` baseline trees may be missing on the Mac checkout** (dirs not present under `/Users/job/Projects/job-hunter/skyvern_runtime/` as of this doc). Prefer Windows tree or restore from git history / Windows copy before re-deriving Saturday numbers. Grok markdown in `poll_grok_20260906/` **is** on Mac.

### Kill list (repeat)

From CERTAINTY / SOAK — do **not**:

- Advertise **2785 VIP boards @ 20m** because ticks will magically be ≤20s
- Raise **14 coverage slots** as the default product fix before post-`tmax` remeasure
- Enable weekend scout HTTP / Chrome on poll
- Revive coverage ACTIVE **20m** floor for non-VIP

---

## 6. PartyRock

| Item | Value |
|------|--------|
| Config | [`partyrock.json`](partyrock.json) via [`scripts/partyrock_config.py`](scripts/partyrock_config.py) |
| **Real** | `https://partyrock.aws/u/yo68749/RJGhan0kz/Best-Resume-v1` |
| **Testing** | `https://partyrock.aws/u/yo68749/RJGhan0kz/Best-Resume-v1` |
| Mode gate | Dashboard **Test Mode ON** → test key; **OFF** → real key. Both keys are Best Resume v1 (see TOOLS) |
| Profile (never wipe) | `C:\Users\yoges\AppData\Local\JobHunter\ChromePartyRock` |
| Chrome | `C:\Program Files\Google\Chrome\Application\chrome.exe` |
| GPU | AMD Radeon 610M via `HKCU\...\UserGpuPreferences` `GpuPreference=1` on chrome.exe (per-exe: all Chrome using that path). Fallback: `--disable-gpu` in launch scripts comments. |
| CDP | `:18800` — `scripts/open_partyrock_windows.ps1` / tailor attaches here |
| Input widget | Single **“job description”** widget — structured paste from `build_partyrock_input()` |
| Tabs | [`scripts/partyrock_tabs.py`](scripts/partyrock_tabs.py) — per-job CDP tab registry; sweep closes idle PartyRock app tabs; keep Chrome alive with **one** leftover app tab when cleaning extras |
| Session | Must run on **interactive desktop Session 1+**, not Session 0 (Recover/S4U). PS1 uses schtasks `/IT` so the window is visible |

Signed in **2026-09-02**. Mac is **not** the PartyRock browser for prod. More: [`TOOLS.md`](TOOLS.md) PartyRock sections; archived hunt notes [`docs/archive/ats_notes/CHROME_PARTYROCK_HUNT.md`](docs/archive/ats_notes/CHROME_PARTYROCK_HUNT.md).

---

## 7. Deploy / recover / SSH

### SSH

```bash
# Preferred Host alias (key jobhunter_win → Windows OpenSSH)
ssh -i ~/.ssh/jobhunter_win yoges@100.105.181.12
# or:
ssh spiderman
```

| Host alias | Target |
|------------|--------|
| `spiderman` / `spiderman.tail393012.ts.net` | Windows OpenSSH (prod) |
| `spiderman-wsl` | Same IP — only when you explicitly want Ubuntu WSL |

Do **not** start WSL units over SSH for prod. Platform is **Windows**.

### When to recover vs recycle

| Situation | Action |
|-----------|--------|
| `:8787` down after reboot / no desktop | `schtasks /Run /TN JobHunterNativeRecover` or `scripts\windows_jobhunter_recover.ps1` |
| Poll healthy, docs / analysis / UI-only work | **Do nothing to poll** |
| One-line crash / stuck dead supervisor | Recover / NativeStart path — don’t invent cadence |
| Code ship while Built In mid long crawl | Prefer wait; avoid supervisor thrash (Wed evening lesson) |
| Interactive login available | `JobHunterNativeStart` (AtLogon path); `schtasks /Run /TN JobHunterNativeStart` needs interactive session |

Smoke from Mac:

```bash
ssh -i ~/.ssh/jobhunter_win yoges@100.105.181.12 \
  'curl -sS http://127.0.0.1:8787/api/build; curl -sS -m 3 http://100.88.62.64:8791/health || true'
```

Sync helper notes: `scripts/sync_to_wsl.sh` (Mac↔Windows; `--restart` opt-in). Prefer landing files on `C:\Users\yoges\job-hunter` via scp/Remote-SSH.

---

## 8. Doc freshness ledger

| Doc | Status | Notes |
|-----|--------|-------|
| **`PROJECT_STATE.md` (this file)** | **Authoritative hub** | Update §4 on soak/deploy/role change; §0 = Mac retirement handoff |
| [`HANDOFF.md`](HANDOFF.md) | Lean retirement pointer | Sep 10 Mac Cursor closed → Windows Remote-SSH + B1 |
| [`ARCHITECTURE.md`](ARCHITECTURE.md) | Authoritative | Device + data map |
| [`TOOLS.md`](TOOLS.md) | Authoritative ops | Long; prefer Production run + PartyRock + fill-worker sections |
| [`PLAYBOOK.md`](PLAYBOOK.md) | Authoritative workflow + hard rules | Some passages still say `jobs.json` status — **prod truth is `jobs.db`**; JSON is export/test |
| [`WORKING.md`](WORKING.md) | Authoritative short contracts | Port /api/jobs / prune / fill |
| [`AGENTS.md`](AGENTS.md) / [`CLAUDE.md`](CLAUDE.md) | Norms + peer rules | Point here first |
| [`TECH_DEBT.md`](TECH_DEBT.md) | Snapshot ~2026-09-02 | Still useful; not live soak |
| [`README.md`](README.md) | **Stale for prod** | Still describes local `:8787` / docker-first; use this hub + TOOLS |
| `poll_opt_20260910/*` | Authoritative current soak | On Mac + should be on Windows when landed |
| `poll_opt_20260909/*` | Authoritative Wed mid-soak | |
| `poll_grok_20260906/*` | Authoritative research | CERTAINTY overrides GOLDEN rhetoric |
| `poll_opt_20260906/` / `poll_opt_20260903/` | Authoritative baselines **when present** | **May be missing on Mac** — see §5 |
| `docs/archive/` | Archived | Stale CLEANUP_AUDIT, ats_notes, sota/superpowers |

---

## 9. Full index of important paths

### Root / ops

| Path | What |
|------|------|
| [`PROJECT_STATE.md`](PROJECT_STATE.md) | This hub |
| [`HANDOFF.md`](HANDOFF.md) | Lean Mac→Windows retirement pointer (Sep 10) |
| [`PLAYBOOK.md`](PLAYBOOK.md) | Mission + hard rules + pipeline |
| [`AGENTS.md`](AGENTS.md) | Workspace agent norms |
| [`CLAUDE.md`](CLAUDE.md) | Claude peer + safety cheat sheet |
| [`ARCHITECTURE.md`](ARCHITECTURE.md) | Devices, browsers, `jobs.db` |
| [`TOOLS.md`](TOOLS.md) | SSH, NativeStart, PartyRock, fill worker, verify |
| [`WORKING.md`](WORKING.md) | Reliability contracts (short) |
| [`TECH_DEBT.md`](TECH_DEBT.md) | Burn-down / remaining |
| [`README.md`](README.md) | Generic intro (stale vs prod) |
| [`partyrock.json`](partyrock.json) | PartyRock Testing vs Real URLs |
| `memory/YYYY-MM-DD.md` | Daily continuity notes |
| `MEMORY.md` | Long-term (main session only) |

### Skills

| Path | What |
|------|------|
| [`.cursor/skills/job-hunter-fill-safety/SKILL.md`](.cursor/skills/job-hunter-fill-safety/SKILL.md) | Fill safety |
| [`.cursor/skills/job-hunter-fastfill/SKILL.md`](.cursor/skills/job-hunter-fastfill/SKILL.md) | Fastfill layers |

### Dashboard / jobhunter / scripts (hot)

| Path | What |
|------|------|
| `dashboard/server.py` | API + UI server |
| `dashboard/static/` | OmniDex front-end |
| `jobhunter/` | Supervisor / worker package |
| `scripts/continuous_poll.py` | Poll cruise |
| `scripts/poll_units.py` | Clocks / floors / circuits |
| `scripts/scrape_ats.py` / `scrape_builtin.py` / `scrape_adzuna.py` / feeds scrapers | Sources |
| `scripts/fastfill/` | Headed fill |
| `scripts/tailor_resume.py` | PartyRock tailor |
| `scripts/partyrock_tabs.py` / `partyrock_config.py` | Tabs + URLs |
| `scripts/open_partyrock_windows.ps1` | Windows PartyRock Session 1 launcher |
| `scripts/windows_jobhunter_start.bat` / `windows_jobhunter_recover.ps1` | Prod start / recover |
| `scripts/jobs_lock.py` / `jobs_db.py` | Job store access |
| `scripts/run_critical_tests.sh` / `run_thorough_tests.sh` | **Critical = must-pass full-product regression gate** (safety/store/poll/discover/resolve/Adzuna/resume/fill/HTTP/cleanup/posted-date/queue, offline). Thorough adds more. Run critical before recycle. |

### Poll research + soak

| Path | What |
|------|------|
| `skyvern_runtime/scripts/hybrid_fill.py` + `real_job_test.py` | Fill fallback pair (not a skyvern owner) |

### Docs

| Path | What |
|------|------|
| This file | Onboarding hub |
| `PLAYBOOK.md` | Hard safety rules |
| `docs/archive/` | Stale audits, `ats_notes/`, sota/superpowers |
| `scripts/manual_e2e_checklist.md` | Manual e2e including PartyRock / Tailscale |

### Data (prod on Windows)

| Path | What |
|------|------|
| `C:\Users\yoges\job-hunter\data\jobs.db` | **Production truth** |
| `logs/` | Env, poll jsonl, state (gitignored; don’t read unless asked) |

---

## 10. How to update this file

1. **Soak ends or new SOAK.md** — rewrite §4 from the new SOAK; bump “As of”; keep kill list unless CERTAINTY is explicitly revised.
2. **Deploy / recycle** — record new poll PID, web `started_at`, build overlay / HEAD, sticky timestamp; note whether Mac and Windows SHAs still diverge.
3. **Agent role change** — edit §3 only when Yogesh reassigns (e.g. who owns poll On/Off).
4. **New authoritative doc** — add to §5 reading order and/or §9 index; mark stale peers in §8.
5. **Land both places** — write Mac `/Users/job/Projects/job-hunter/PROJECT_STATE.md` and Windows `C:\Users\yoges\job-hunter\PROJECT_STATE.md` with the same content.
6. **Do not** stop poll or recycle solely to refresh this file.

Commit only when Yogesh asks.
