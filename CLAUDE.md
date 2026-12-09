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
is a manager; neither waits on an inbox.

### Before you touch code

1. `git pull` (or `git fetch` + check what's new)
2. `git status` — see if Cursor has uncommitted work
3. Pick a **branch** for your work: `git checkout -b claude/<short-topic>`
4. Skim recent commits: `git log -5 --oneline`

### Stay out of each other's way

- **Split by area** when possible (e.g. you: `scripts/fastfill/`, Cursor:
  `dashboard/`). Yogesh may assign scopes in chat. A human teammate's
  Cursor agent is a third peer on a branch, same rules.
- **Don't edit the same file** in both tools at once — last writer wins and
  causes painful merges.
- **Small commits** on your branch; don't commit unless Yogesh asks (same rule
  as Cursor).
- If you need the other's attention, leave a **one-line note** in
  `memory/YYYY-MM-DD.md` (today's date) — not a task queue.
- Attempt graph claims are the file lock when you work in parallel. Read
  `attempts/<task>.md` from disk, create your node file before product edits,
  and do not touch a path on another owner's open claim. Rules:
  `AGENTS.md` (Attempt graph) and `attempts/README.md`.

**manager_bridge** is deleted. Peer mode only; do not revive.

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
| Main scripts | `.venv/bin/python3` (Pi prod via SSH; Windows `.venv-win` historical only) |
| Fastfill | `skyvern_runtime/venv/bin/python` |

### Dashboard

Production UI is the **Orange Pi** (`/home/yoges/job-hunter-staging`, user
`jobhunter-prod.service`, web `:8788`) via Tailscale
`https://orangepizero3w.tail393012.ts.net`. Windows OmniDex / `:8787` stays
**off**. WSL systemd trio stays **DISABLED**. Never run `python -m jobhunter
start` on Mac while the Pi owns `jobs.db`. Mac OmniDex is a thin browser
client. Loopback `http://127.0.0.1:8787` via `scripts/run_local_dashboard.sh`
is local debug only (dummy `data/local-dev/jobs.db`).

**Deploy:** merge to GitHub `main`. The Pi user timer
`jobhunter-deploy.timer` (~3 min) fast-forwards `/home/yoges/job-hunter-src`
and copies tracked files into the staging tree (`scripts/pi_deploy.sh`).
Manual `scp` is emergency-only, then commit those bytes. Pause with
`touch /home/yoges/job-hunter-deploy.pause`. Teammate setup:
[`docs/TEAMMATE_ONBOARDING.md`](docs/TEAMMATE_ONBOARDING.md).

`GET /api/jobs` is stamp-only; JD search uses `/api/jobs/search`.

## Do NOT read / run

**Don't read:** `.env`, `credentials.json`, `profile.json`, `web_keys.json`,
`resumes/`, `listings/`, `logs/` (unless Yogesh asks).

**Don't run without approval:** real-profile fills, headed fills when Chrome cap
is met, destructive git, cron changes.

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
