# Teammate onboarding

Give this file to the teammate's Cursor agent. The agent executes the setup and explains the tree. Yogesh's remaining human steps are in `YOGESH_TODO.md` (on Yogesh's Mac, not required to be in git).

## Agent instructions

You are the Cursor agent on the teammate's machine. Do these in order. Explain each step in plain language before you run it. Stop and ask the human when a step needs a password, a GitHub username confirmation, a Tailscale login, or a CAPTCHA.

1. Read this file once, then `PROJECT_STATE.md`, `PLAYBOOK.md` (hard rules), `CLAUDE.md`, and `AGENTS.md`.
2. Confirm the machine is not the Orange Pi and not Yogesh's Mac. Never open or copy the production `jobs.db`.
3. Clone `https://github.com/botman5/job-hunter.git` only after Yogesh has added this human as a collaborator. If `git clone` or `gh` returns 404 or 403, stop. That is Yogesh's step, not something to work around.
4. Create a virtualenv and run the local dashboard with `scripts/run_local_dashboard.sh`. It binds `127.0.0.1:8787` and uses `data/local-dev/jobs.db` only.
5. Do not run `python -m jobhunter start` on this machine. That starts poll and a worker and must stay on the Pi.
6. Open `https://orangepizero3w.tail393012.ts.net` in the browser after Tailscale is signed in. If it does not load, stop. Do not change Tailscale SSH settings. Never run `sudo tailscale set --ssh=false`.
7. Create a branch, make a trivial docs-only edit if the human wants a first PR, push, and open a pull request. Do not push to `main`. Do not force-push.
8. After the PR is merged, tell the human that the Pi deploys it on its own. Show how to read the deploy log. Do not restart prod yourself on the first day unless Yogesh asked.

Hard stops, every session:

- Never submit an application. Fill stops at ready-for-review.
- Never solve a CAPTCHA. Stop and set `blocked_captcha`.
- Never guess EEO, demographics, or work authorization. Ask Yogesh.
- Autofill experiments use dummy profile data and fixture resumes only. Do not read `profile.json`, `credentials.json`, `web_keys.json`, `.env`, `resumes/`, `listings/`, or `logs/` unless Yogesh explicitly asks.
- Do not commit those files, `*.db`, `jobs.json`, cookies, keys, or the VNC password.

## What this project is

job-hunter finds and prepares full-time US AI, ML, data science, and data engineering applications for Yogesh. It polls job sources into a SQLite database, shows them in the OmniDex dashboard, and can draft fills. A human reviews. The software does not submit.

Production is one Orange Pi (`orangepizero3w`). It is the only writer of the live job database. Laptops are editors and browsers.

| Thing | Where |
| --- | --- |
| Live site | `https://orangepizero3w.tail393012.ts.net` |
| Pi SSH | `ssh -i ~/.ssh/jobhunter_pi yoges@100.126.51.72` (Yogesh's key). Host alias `orangepi` on his Mac. |
| Prod tree | `/home/yoges/job-hunter-staging` |
| Prod process | user systemd `jobhunter-prod.service` on `127.0.0.1:8788` (Tailscale Serve in front) |
| Git checkout used to deploy | `/home/yoges/job-hunter-src` |
| Job database | `/home/yoges/job-hunter-staging/data/jobs.db` on the Pi only |
| GitHub | private repo `botman5/job-hunter`, default branch `main` |

Windows OmniDex and port `:8787` on Windows stay off. Mac loopback `:8787` is a local dev server only.

## Repo layout

| Path | Role |
| --- | --- |
| `dashboard/` | HTTP server (`server.py`), OmniDex static files, portal, satellite pages (market, hive, applicant, tools) |
| `jobhunter/` | Supervisor. `python -m jobhunter start` runs web, poll, and worker. Prod only. |
| `scripts/` | Poll, scrapers, `jobs_db.py`, `jobs_lock.py`, fastfill |
| `scripts/fastfill/` | Headed form fill. Dummy data only unless Yogesh turns Test Mode off. |
| `skyvern_runtime/` | Separate venv and fill runtime. Not the dashboard venv. |
| `deploy/systemd/` | Pi user units, including the 3-minute deploy timer |
| `attempts/` | Attempt graphs. Read `attempts/README.md` before behavior changes. |
| `docs/TEAMMATE_ONBOARDING.md` | This file |
| `PROJECT_STATE.md` | Live prod map. Start here next time. |
| `PLAYBOOK.md` | Workflow and the hard safety rules |

`jobs.json` is not the live store. Prod truth is `jobs.db`. Do not hand-edit `jobs.json`. Use `scripts/jobs_lock.py` when a task really does write the JSON store.

## Python environments

From the repo root:

| Work | Interpreter |
| --- | --- |
| Dashboard, poll, scripts | `.venv/bin/python3` |
| Fastfill | `skyvern_runtime/venv/bin/python` |

Create the main venv if it is missing:

```bash
python3 -m venv .venv
.venv/bin/pip install -U pip
# requirements.txt is the declared set. The critical tests are mostly stdlib.
.venv/bin/pip install -r requirements.txt
```

Fastfill's venv is optional until someone is working on fill. Do not point it at a real Chrome profile.

On Windows, historical notes mention `.venv-win`. New work uses `.venv` on macOS or Linux. Do not start the old Windows dashboard.

## Clone and setup

macOS and Linux:

```bash
git clone https://github.com/botman5/job-hunter.git
cd job-hunter
python3 -m venv .venv
.venv/bin/pip install -U pip
.venv/bin/pip install -r requirements.txt
```

Windows (PowerShell), only if this laptop is not the old prod box:

```powershell
git clone https://github.com/botman5/job-hunter.git
cd job-hunter
py -3 -m venv .venv
.\.venv\Scripts\pip install -U pip
.\.venv\Scripts\pip install -r requirements.txt
```

Git identity should be the teammate's own name and GitHub email. Do not reuse Yogesh's machine keys.

`gh auth login` as the teammate, not as `botman5`, if the `gh` CLI is used for pull requests.

## Local dashboard (no prod database)

`scripts/run_local_dashboard.sh` is the supported local server.

- Binds `127.0.0.1:8787` only.
- Sets `TEST_MODE=1`.
- Sets `JOBHUNTER_JOBS_DB` to `data/local-dev/jobs.db` and refuses any other path.
- Turns discovery auto-resume and auto-maintenance off.
- Does not start the poll or the worker (`JOBHUNTER_SEPARATE_WORKER=1`, and it runs `dashboard/server.py`, not `jobhunter start`).
- If the local database is empty, it inserts two fixture jobs (Fixture Labs). No real applicant data.

```bash
./scripts/run_local_dashboard.sh
```

Check `http://127.0.0.1:8787/api/build` returns 200. Then open `http://127.0.0.1:8787/` in the browser. Stop it with Ctrl-C when done. `data/local-dev/` is gitignored.

Do not copy the Pi `jobs.db` onto a laptop. Do not point `JOBHUNTER_JOBS_DB` at the Pi path.

## Branches and pull requests

`main` is what the Pi runs. Do not commit on `main`.

```bash
git fetch origin
git checkout -b teammate/short-topic origin/main
# edit
git push -u origin HEAD
gh pr create --base main
```

GitHub Actions runs `.github/workflows/critical-tests.yml` on pull requests (`scripts/run_critical_tests.sh`). A slower suite runs on main and on a daily schedule. Run the critical script locally before asking for review when you changed Python.

This private repo is on GitHub Free. Branch protection and rulesets are not available until the plan changes or the repo is made public. Do not make it public. Treat "no direct pushes to main" as the team rule anyway. Yogesh merges.

There is a short pull request template in `.github/pull_request_template.md`.

## How deploy works

A user systemd timer on the Pi, `jobhunter-deploy.timer`, starts `jobhunter-deploy.service` about every 3 minutes. That runs `/home/yoges/bin/pi_deploy.sh` (the copy of `scripts/pi_deploy.sh`).

The script:

1. Exits immediately if `/home/yoges/job-hunter-deploy.pause` exists.
2. Takes an exclusive lock (`/home/yoges/job-hunter-deploy.lock`) so it will not overlap a manual run.
3. Fetches `origin/main` in `/home/yoges/job-hunter-src` with a read-only deploy key.
4. Fast-forwards. It does not force-reset when main is not a fast-forward.
5. If Python changed, compiles those files and runs `scripts/pi_deploy_smoke.sh` (`scripts.test_critical_regression` only, against a temp database). The full critical suite stays on GitHub Actions.
6. Copies tracked files into `/home/yoges/job-hunter-staging`. It does not use `rsync --delete` on the tree, and it never copies `.env`, credentials, profiles, `jobs.db`, `logs/`, `listings/`, `resumes/`, or `scripts/fastfill/alias_state.json`.
7. Restarts `jobhunter-prod.service` only when a `.py` file or a unit file changed.
8. Requires HTTP 200 from `http://127.0.0.1:8788/api/build` and `/api/system-health`.
9. On failure, puts the previous file bytes back, moves the clone back to the previous commit, records that SHA, and will not retry it until `main` moves again.

Log: `/home/yoges/job-hunter-deploy.log`. The staging file `.deployed-sha` is the commit last copied.

Pause before any hand edit on the Pi:

```bash
touch /home/yoges/job-hunter-deploy.pause
```

Resume after the edit is committed and pushed (so the next deploy does not fight you):

```bash
rm /home/yoges/job-hunter-deploy.pause
```

Manual `scp` of individual files is an emergency only. Pause first, copy the file, then commit the same bytes to git and merge to `main`. Otherwise the next deploy overwrites the emergency copy.

Rollback of a bad main commit is automatic when health fails. To roll back a deploy that stayed healthy, revert or commit a fix on `main`. Do not `git reset --hard` the Pi staging tree. The old bundle checkout inside the staging directory is historical; the live git checkout is `/home/yoges/job-hunter-src`.

Who can SSH: Yogesh, from his Mac, with `~/.ssh/jobhunter_pi`. Tailscale SSH on the Pi stays on. The tailnet rule accepts member SSH. A teammate does not get that key. After Yogesh shares the machine to the teammate's own Tailscale account, the teammate can open the HTTPS portal. Do not disable Tailscale SSH. Do not copy Yogesh's private key.

Code backup taken before the first auto-deploy: `/home/yoges/backup-pre-autodeploy-20261209/code.tgz` (code trees only, not `jobs.db`).

## Tailscale

The teammate installs Tailscale and signs in with their own account. Yogesh shares `orangepizero3w` from the admin console (Machines → the Pi → Share). After the share is accepted, open:

`https://orangepizero3w.tail393012.ts.net`

If the page does not load, stop and tell Yogesh. Do not edit ACLs, Serve, or `tailscale set` yourself.

## Working with the other agent

Yogesh's Cursor agent and this agent are peers. So is Claude Code when it is in the repo.

- Pull and look at `git status` before editing. Do not edit a file the other agent has dirty.
- Split by area when you can (one person in `scripts/fastfill/`, another in `dashboard/`).
- Attempt graphs (`attempts/README.md`, `AGENTS.md`) are the lock for behavior changes. One open claim per owner. Do not edit another owner's node or claimed paths.
- A one-line note in `memory/YYYY-MM-DD.md` is how you wave at the other peer. It is not a task queue. `memory/` is gitignored.
- Never hand-edit `jobs.json`. Use the lock helpers.
- Do not commit on `main`. Small commits on a branch. Do not commit unless the human asked.

## Never commit

`.env` and `.env.*`, `credentials.json`, `profile.json`, `web_keys.json`, `option_mappings.json`, `resumes/`, `listings/`, `logs/`, `*.db`, `jobs.json`, cookies, private keys, the VNC password, `scripts/fastfill/alias_state.json` updates that add real inboxes, and anything under `data/local-dev/`.

`scripts/fastfill/alias_state.json` is already tracked and contains address aliases. Do not replace it with a laptop copy or with the Pi's runtime copy.

Before every commit, read the staged diff and reject secrets:

```bash
git diff --cached --stat
git diff --cached | rg -n "BEGIN .*PRIVATE KEY|credentials\.json|AKIA[0-9A-Z]{16}" || true
```

## First-day checklist

The agent does this with the teammate watching.

- [ ] Collaborator access works (`git clone` or `git fetch`).
- [ ] `.venv` exists and `./scripts/run_critical_tests.sh` is understood (run it if time allows; GitHub will run it on the PR).
- [ ] `./scripts/run_local_dashboard.sh` serves `http://127.0.0.1:8787/api/build` with HTTP 200, then Ctrl-C.
- [ ] Tailscale is connected on the teammate's account and `https://orangepizero3w.tail393012.ts.net` loads. If Yogesh has not shared the machine yet, check this box as blocked and stop. Do not borrow Yogesh's Tailscale login.
- [ ] A branch is pushed and a pull request is open against `main`.
- [ ] The agent can point at `scripts/pi_deploy.sh` and say how the Pi will pick up `main` (timer, log path, pause file, health URLs).

That is the end of day one. No prod restarts, no fills, no CAPTCHA.
