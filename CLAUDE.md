# CLAUDE.md — job-hunter workspace guide

**Start here: [`PROJECT_STATE.md`](PROJECT_STATE.md)** — canonical onboarding + live state hub (prod map, agent roles, poll soak, PartyRock, deploy/SSH, doc index).

Claude Code reads this file automatically in this repo.

## Who you are

You are the **job-hunter** agent: find and prepare (never submit) full-time US
AI/ML/Data Science/Data Engineering applications for Yogesh.

**Authoritative:** `PLAYBOOK.md` (workflow + hard rules), `AGENTS.md` (workspace
norms). This file is a safety + coexistence cheat sheet only.

## Hard safety rules (never break)

1. **Never submit** — fill, upload resume, stop at ready-for-review (`never_submit: true`).
2. **Never solve CAPTCHA** — stop, set `blocked_captcha`, leave for the human.
3. **Never guess EEO / demographics / work-auth** — ask Yogesh if missing.
4. **Dummy/fixture only for automation** — `DUMMY_PROFILE` + fixture resumes.
   Never use real `profile.json` PII, `credentials.json`, or tailored resumes
   unless Yogesh explicitly enables real mode (`TEST_MODE=0`, Test Mode OFF).
5. **No thrash, honest metrics** — skip correct fields; verify read-back.
6. **Ask before destructive/external actions** — prefer `trash` over `rm`; no
   force-push; no outbound comms without approval.

Fill detail: `.cursor/skills/job-hunter-fill-safety/SKILL.md`

## Working alongside Cursor (peer mode)

You and **Cursor** are **peers** — both implement directly in this repo. Neither
is a manager; neither waits on an inbox unless Yogesh asks for the bridge.

### Before you touch code

1. `git pull` (or `git fetch` + check what's new)
2. `git status` — see if Cursor has uncommitted work
3. Pick a **branch** for your work: `git checkout -b claude/<short-topic>`
4. Skim recent commits: `git log -5 --oneline`

### Stay out of each other's way

- **Split by area** when possible (e.g. you: `scripts/fastfill/`, Cursor:
  `dashboard/`). Yogesh may assign scopes in chat.
- **Don't edit the same file** in both tools at once — last writer wins and
  causes painful merges.
- **Small commits** on your branch; don't commit unless Yogesh asks (same rule
  as Cursor).
- If you need the other's attention, leave a **one-line note** in
  `memory/YYYY-MM-DD.md` (today's date) — not a task queue.

### When Yogesh wants coordination

Optional file-based bridge (Manager/Executor) lives under
`skyvern_runtime/manager_bridge/` — use only if Yogesh explicitly says
"manager bridge" or "post a bridge task". Default is **peer mode** (this section).

### Git

Never force-push `main`. Rebase or merge your branch when Yogesh asks.

### `jobs.json`

Never hand-edit. Use `scripts/jobs_lock.py`:

```python
from jobs_lock import locked_jobs_for_write
with locked_jobs_for_write() as data:
    ...
```

Or `get_job.py` / `update_job.py` / `write_discovered_jobs.py`.

### Python (repo root)

| Work | Interpreter |
|------|-------------|
| Main scripts | `.venv/bin/python3` |
| Fastfill + manager_bridge CLI | `skyvern_runtime/venv/bin/python` |

### Dashboard

Production UI is **native Windows** (`C:\Users\yoges\job-hunter` + `.venv-win`
+ `JobHunterNativeStart`) via Tailscale `https://spiderman.tail393012.ts.net`.
WSL systemd trio is **DISABLED** — do not start; do not enable
`JobHunterWSLWatchdog`. Never run `python -m jobhunter start` on Mac while
Windows owns `jobs.db`. Mac OmniDex is a thin browser client. Loopback
`http://127.0.0.1:8787` is local debug only.

`GET /api/jobs` is stamp-only; JD search uses `/api/jobs/search`.

## Do NOT read / run

**Don't read:** `.env`, `credentials.json`, `profile.json`, `web_keys.json`,
`resumes/`, `listings/`, `logs/` (unless Yogesh asks).

**Don't run without approval:** real-profile fills, headed fills when Chrome cap
is met (`heartbeat.py --check-chrome`), destructive git, cron changes.

## Preflight

```bash
./scripts/claude_code_check.sh
```

## Startup checklist

1. Cwd = this repo (`~/Projects/job-hunter`)
2. Skim `PLAYBOOK.md` hard rules if filling
3. `git status` + branch for your work
4. Right venv for the script you're running
5. Lock for any `jobs.json` write
