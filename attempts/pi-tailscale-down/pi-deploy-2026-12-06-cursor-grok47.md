# pi-deploy-2026-12-06-cursor-grok47

- **owner** — cursor:grok47
- **status** — closed
- **parent** — pi-lan-deploy-2026-12-05-cursor-grok47
- **type** — change
- **files** — none on Mac. Pi-side only: backup to `/home/yoges/job-hunter-staging/backup-pre-deploy-2026-12-06/`, then targeted scp of `dashboard/static/{portal.html,portal.js,portal.css,portal_extras.js,portal_extras.css,list_search.js,list_search.css}` to `/home/yoges/job-hunter-staging/dashboard/static/`
- **since** — 2026-12-06T04:36-05:00

## Intent

Pi was power-cycled by Yogesh; reach it, back up, deploy the 7 pending portal static files, and verify the new stamps are live.

## Hypothesis

If the Pi is back on Tailscale (belief changed from parent: Pi is now powered and reachable) and we back up then scp the 7 files with matching sha256, then `/portal` serves stamps detail-meta-1, new-since-1, list-search-7, findbar-chips-1 with HTTP 200 (stamps live: false → true) without breaking unauth `/api/u/auth/me` 401 or catalog Open count.

Belief this fork changes: Pi was unreachable by any path; now reachable after power-cycle.

## Metric

- **name** — stamps live on Pi `/portal` (4 stamps present) + 7/7 sha256 match Pi vs Mac
- **baseline** — pi_reachable false (parent); stamps not deployed
- **target** — 7/7 sha256 match; `/portal` 200 with 4 stamps; `/api/u/auth/me` 401 unauth; catalog Open count in thousands; Mac→Tailscale `/portal` 200
- **guardrail** — no `tailscale set --ssh=false`; no whole-dashboard rsync; no skills_extract.js / job-age-cap; backup before overwrite; no jobs.json edits
- **repeat** — see Results commands

## Change

Backup + scp of the 7 files (see files). Restart only if required.

## Evidence

Verdict: pass. stamps live false → true (4/4 stamps, `/portal` 200); sha256 7/7 match Pi vs Mac; unauth `/api/u/auth/me` 401; Open proxy (jobs.status='discovered') 8378 (target thousands); Mac→Tailscale `/portal` 200. Guardrails held (no ssh=false, no whole-dashboard rsync, no skills_extract.js/job-age cap, backup first, no jobs.json edit).

## Results (immutable)

Observed 2026-12-06T04:35–04:50-05:00 (09:35–09:50Z) from Mac.

### Reach
Tailscale worked (no LAN fallback needed): `ssh -o BatchMode=yes -o ConnectTimeout=10 -i ~/.ssh/jobhunter_pi yoges@100.126.51.72 'hostname; uptime; ...'` → one-time Tailscale SSH check prompt (authenticated), host `orangepizero3w`, up 1:26, `jobhunter-prod` active. Pi LAN IP is 10.0.0.74 (wlan0, matches unnamed ARP host from parent node). Mac peer active/direct.

### Pre-deploy state
- service: active (running); roles web/poll/worker alive (`/api/health` ok, degraded_reasons [], queue pending 0 running 1). Process "since Fri 2026-12-04 12:00 UTC" is a boot-time clock artifact (no RTC; `uptime -s` 2026-12-06 08:09:15, clock stepped by NTP after boot).
- `tailscale serve status` → https://orangepizero3w.tail393012.ts.net (tailnet only) `/` proxy http://127.0.0.1:8788; tailscaled active; `systemctl is-system-running` = running.
- WiFi: wlan0 10.0.0.74/24 (no nmcli on Pi). Boot reason: not determinable (journal ACL denied for user, `last` absent); consistent with Yogesh's power-cycle.
- disk `/` 114G, 13G used, 11%; mem 11868 MB total, 1077 used, 10790 available.
- live stamps before: list-search-6, findbar-row-2, portal-roles-3 etc. (no detail-meta-1/new-since-1/list-search-7).
- Pi file sha256 before (all differed from Mac): portal.html 6f4fd377…, portal.js b84da495…, portal.css 60ea4cd1…, portal_extras.js bb771c93…, portal_extras.css 06259683…, list_search.js 25b0ad7f…, list_search.css de3203e7…

### Change
Backup (cp -a, 7/7) → `/home/yoges/job-hunter-staging/backup-pre-deploy-2026-12-06/`. One `scp` of the 7 named files to `/home/yoges/job-hunter-staging/dashboard/static/` (recipe `/tmp/new-since-banner-deploy.sh` backs up/rsyncs 4 files + restarts; mirrored only the targeted-copy approach, did not run it). No restart: server reads static from disk; HTTP-served bytes of portal.js, portal.css, portal_extras.js/.css, list_search.js/.css hashed identical to files.

### sha256 Pi after = Mac (7/7 match, equals parent node table)
portal.html 0fee31e2…7b7c; portal.js 6c011ae1…e36d; portal.css 22be8ca5…2a45; portal_extras.js 60f26755…98dd; portal_extras.css 1340ba88…1975; list_search.js ff44beba…8d43; list_search.css 63177947…acaa

### Verify (on Pi, 127.0.0.1:8788)
- `/portal` 200; stamps count in HTML: detail-meta-1 ×2, new-since-1 ×1, list-search-7 ×1, findbar-chips-1 ×2.
- `/api/u/auth/me` no cookie → 401; `/api/u/jobs?limit=1` → 401 (auth required, so no total field).
- Open count: read-only sqlite (`file:data/jobs.db?mode=ro`, aggregate only) `jobs` status counts: discovered 8378, applied 57, active 1, deleted 39496 (rows 47932). Open proxy = discovered 8378.
- Mac: `curl https://orangepizero3w.tail393012.ts.net/portal` → 200.

### Noted, not fixed
`/api/stats` and `/api/jobs?limit=1` on loopback return empty reply (curl 000) with no cookie; not investigated (outside scope, static-only deploy; `/api/health`, `/api/build` 200). Possibly pre-existing/by design for unauth requests; worth a separate probe if the portal shows blank stats.
