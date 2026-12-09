# Pi Tailscale / portal down

- **question** — Why is `https://orangepizero3w.tail393012.ts.net/` unreachable from Mac, and can we restore Serve/`jobhunter-prod` + deploy pending stamps?
- **success** — reachable yes (SSH BatchMode + `curl -sf https://orangepizero3w.tail393012.ts.net/api/build`); baseline offline; target Online + HTTP 200
- **guardrails** — never submit / never CAPTCHA / never guess EEO / dummy autofill only; do **not** `sudo tailscale set --ssh=false` or disable Tailscale SSH without Yogesh approval; surgical Pi deploy only (no whole `dashboard/` rsync)
- **status** — done

Rules: `AGENTS.md` (Attempt graph), `attempts/README.md`. Node body: copy `_NODE_TEMPLATE.md`.

## Claims

Append-only. Do not edit a line. The latest line for a node wins. A node is open when that line is **open**. Create the node file before the `open` line. At close, the owner fills their own node block and appends a matching `closed` line.

- `2026-12-05T12:58-05:00` **open** `cursor:grok47` node `measure-reach-2026-12-05-cursor-grok47` parent `none` files: `none`
- `2026-12-05T12:59-05:00` **closed** `cursor:grok47` node `measure-reach-2026-12-05-cursor-grok47` evidence `blocked`
- `2026-12-05T22:51-05:00` **open** `cursor:grok47` node `recheck-reach-2026-12-05-cursor-grok47` parent `measure-reach-2026-12-05-cursor-grok47` files: `none`
- `2026-12-05T22:53-05:00` **closed** `cursor:grok47` node `recheck-reach-2026-12-05-cursor-grok47` evidence `blocked`
- `2026-12-05T22:53-05:00` **open** `cursor:grok47` node `pi-lan-deploy-2026-12-05-cursor-grok47` parent `recheck-reach-2026-12-05-cursor-grok47` files: `none` (Pi-side `/home/yoges/job-hunter-staging/dashboard/static/` 7 portal files only if reachable)
- `2026-12-05T22:59-05:00` **closed** `cursor:grok47` node `pi-lan-deploy-2026-12-05-cursor-grok47` evidence `blocked`
- `2026-12-06T04:36-05:00` **open** `cursor:grok47` node `pi-deploy-2026-12-06-cursor-grok47` parent `pi-lan-deploy-2026-12-05-cursor-grok47` files: `none` (Pi-side `/home/yoges/job-hunter-staging/dashboard/static/` 7 portal files only)
- `2026-12-06T04:50-05:00` **closed** `cursor:grok47` node `pi-deploy-2026-12-06-cursor-grok47` evidence `pass`
- `2026-12-06T04:38-05:00` **open** `cursor:grok47` node `empty-replies-2026-12-06-cursor-grok47` parent `pi-deploy-2026-12-06-cursor-grok47` files: `none`
- `2026-12-06T04:44-05:00` **closed** `cursor:grok47` node `empty-replies-2026-12-06-cursor-grok47` evidence `blocked`
- `2026-12-06T04:44-05:00` **open** `cursor:grok47` node `db-repair-2026-12-06-cursor-grok47` parent `empty-replies-2026-12-06-cursor-grok47` files: `none`
- `2026-12-06T04:59-05:00` **closed** `cursor:grok47` node `db-repair-2026-12-06-cursor-grok47` evidence `pass`

## measure-reach-2026-12-05-cursor-grok47

- **status** — closed
- **owner** — cursor:grok47
- **files** — none
- **parent** — none
- **type** — measure
- **intent** — Establish whether orangepizero3w is reachable on Tailscale and name the bottleneck (host offline vs Serve/service).
- **hypothesis** — If Mac Tailscale DNS/ping/SSH/HTTPS all fail while peer `Online=false` and KeyExpiry is future, then the bottleneck is Pi host offline (power/WiFi/tailscaled), not Serve or `jobhunter-prod.service`, and deploy must wait for human recovery.
- **metric** — pi_reachable (bool); baseline this node; target true; guardrail no Tailscale SSH disable
- **change** — none
- **evidence** — blocked — Online=false; LastSeen 2026-12-04T15:33:05Z (~26.4h); ping/SSH/HTTPS all fail; KeyExpiry 2027-05-22
- **results** — `attempts/pi-tailscale-down/measure-reach-2026-12-05-cursor-grok47.md` section Results
- **documents** — `attempts/pi-tailscale-down/measure-reach-2026-12-05-cursor-grok47.md`

## recheck-reach-2026-12-05-cursor-grok47

- **status** — closed
- **owner** — cursor:grok47
- **files** — none
- **parent** — measure-reach-2026-12-05-cursor-grok47
- **type** — measure
- **intent** — Recheck ~10h later whether orangepizero3w returned; deploy pending stamps if so.
- **hypothesis** — If the Pi was power-cycled / WiFi restored since 12:59, then Online + tailscale ping + SSH BatchMode + `curl -sf /api/build` succeed (pi_reachable false → true); otherwise all fail and bottleneck stays Pi host offline.
- **metric** — pi_reachable (bool); baseline false; target true; guardrail no Tailscale SSH disable, no retry loop, no whole-dashboard rsync
- **change** — none
- **evidence** — blocked — Online=false; LastSeen 2026-12-04T15:33:05Z unchanged (~36.3h); tailscale ping no reply; curl exit 28; SSH timeout 255
- **results** — `attempts/pi-tailscale-down/recheck-reach-2026-12-05-cursor-grok47.md` section Results
- **documents** — `attempts/pi-tailscale-down/recheck-reach-2026-12-05-cursor-grok47.md`

## pi-lan-deploy-2026-12-05-cursor-grok47

- **status** — closed
- **owner** — cursor:grok47
- **files** — none (Pi-side 7 portal static files only if reachable)
- **parent** — recheck-reach-2026-12-05-cursor-grok47
- **type** — probe
- **intent** — Reach the Pi over home LAN (Mac now on same WiFi), then back up + deploy the 7 pending portal files and verify.
- **hypothesis** — If the Pi is on and on WiFi with only tailscaled down, then it is discoverable on 10.0.0.0/24 (mDNS / router DNS / ARP + port 22) and SSH BatchMode to its LAN IP succeeds (pi_lan_reachable false → true); otherwise the Pi itself is off / off-WiFi and deploy stays blocked.
- **metric** — pi_lan_reachable (bool), then `/portal` 200 + stamps, unauth `/api/u/auth/me` 401, catalog Open in thousands, Tailscale `/portal` 200; baseline false; guardrail no Tailscale SSH disable, no whole-dashboard rsync, backup before overwrite, single /24 sweep
- **change** — none
- **evidence** — blocked — Mac 10.0.0.165 on home LAN; no `orangepi*` via mDNS/router DNS/ARP; SSH 22 open only on spiderman (.110) + Mac (.165); Tailscale still offline (rx 0), SSH timeout 255; nothing backed up or deployed
- **results** — `attempts/pi-tailscale-down/pi-lan-deploy-2026-12-05-cursor-grok47.md` section Results
- **documents** — `attempts/pi-tailscale-down/pi-lan-deploy-2026-12-05-cursor-grok47.md`

## pi-deploy-2026-12-06-cursor-grok47

- **status** — closed
- **owner** — cursor:grok47
- **files** — none (Pi-side 7 portal static files only)
- **parent** — pi-lan-deploy-2026-12-05-cursor-grok47
- **type** — change
- **intent** — Reach the power-cycled Pi, back up, deploy the 7 pending portal static files, and verify stamps live.
- **hypothesis** — If the Pi is back on Tailscale and the 7 files are backed up then scp'd with matching sha256, then `/portal` serves detail-meta-1, new-since-1, list-search-7, findbar-chips-1 (false → true) without breaking unauth 401 or Open count.
- **metric** — 7/7 sha256 match + 4 stamps live + `/portal` 200 + auth/me 401 + Open in thousands + Tailscale `/portal` 200; guardrail no ssh=false, no whole-dashboard rsync
- **change** — backup to `backup-pre-deploy-2026-12-06/`, scp 7 files, no restart
- **evidence** — pass — 7/7 sha256; stamps 4/4; /portal 200; auth/me 401; Open (discovered) 8378; Mac→TS /portal 200
- **results** — `attempts/pi-tailscale-down/pi-deploy-2026-12-06-cursor-grok47.md` section Results
- **documents** — `attempts/pi-tailscale-down/pi-deploy-2026-12-06-cursor-grok47.md`

## empty-replies-2026-12-06-cursor-grok47

- **status** — closed
- **owner** — cursor:grok47
- **files** — none
- **parent** — pi-deploy-2026-12-06-cursor-grok47
- **type** — measure
- **intent** — Explain why Pi loopback `/api/stats` and `/api/jobs?limit=1` return an empty reply and classify intentional vs bug.
- **hypothesis** — If the empty reply is an unhandled handler exception (not an auth drop), then the web log shows a traceback per request with one named cause and curl closes in under 1 s.
- **metric** — HTTP status / bytes / curl rc for both endpoints + traceback cause; baseline this node; guardrail no restart, no edits, read-only DB, `/portal` 200, auth/me 401
- **change** — none
- **evidence** — blocked — cause `data/jobs.db` corrupt (`database disk image is malformed`, `quick_check` raises; 4th SD-card corruption); loopback owner bypass means no auth gate involved; `/api/stats` 000/0 B rc 52, `/api/jobs?limit=1` 000/0 B rc 52; poll merges failing, newest row 2026-12-04T12:32Z; `/portal` 200, auth/me 401; DB rebuild + swap needs Yogesh approval
- **results** — `attempts/pi-tailscale-down/empty-replies-2026-12-06-cursor-grok47.md` section Results
- **documents** — `attempts/pi-tailscale-down/empty-replies-2026-12-06-cursor-grok47.md`

## db-repair-2026-12-06-cursor-grok47

- **status** — closed
- **owner** — cursor:grok47
- **files** — none (Pi operational DB rebuild/swap only)
- **parent** — empty-replies-2026-12-06-cursor-grok47
- **type** — change
- **intent** — Rebuild and swap corrupt Pi `data/jobs.db` per `attempts/poll-health/jobs-db-repair-2026-11-27-cursor.md` so `/api/stats`, `/api/jobs`, and poll merges succeed again.
- **hypothesis** — If `jobhunter-prod` is stopped, corrupt `data/jobs.db` + sidecars are backed up to a dated backup dir, `data/jobs.db` is rebuilt via rowid-batched `payload_json` copy (plus `meta` and `work_queue`) verified `ok` by `PRAGMA quick_check` and `PRAGMA integrity_check` before atomic swap, and `jobhunter-prod` is started, then `PRAGMA quick_check` moves from malformed to `ok`, `/api/stats` and `/api/jobs?limit=1` move from 000/0 B (rc 52) to 200 JSON, `jobs` row count is preserved, and poll merges write cleanly without breaking `/portal` 200 or `/api/u/auth/me` 401.
- **metric** — `PRAGMA quick_check` (baseline malformed → target `ok`), `/api/stats` & `/api/jobs?limit=1` HTTP status/bytes (baseline 000/0 B → target 200 JSON), `jobs` row count (baseline 47932 → target preserved), poll merges writing with 0 `malformed`/`DatabaseError`; guardrail `/portal` 200, `/api/u/auth/me` 401
- **change** — Pi operational only (`09:48:07Z–09:53:42Z` UTC): stopped `jobhunter-prod`, backed up `data/jobs.db` + `-wal`/`-shm` to `data-backup-2026-12-06/`, rebuilt via rowid-batched `payload_json` copy (`err_rows=1`, corrupt rowid `39774`), copied `meta`/`work_queue`/`url_keys`/events + rebuilt `job_search`/`job_search_fts` + region triggers/index, verified `quick_check`/`integrity_check` `ok`, moved old DB to `swapped-out-20261206T094807Z/`, swapped & started
- **evidence** — pass — `PRAGMA quick_check` malformed → `ok` (`integrity_check` `ok`); `/api/stats` 000/0 B → 200/13168 B; `/api/jobs?limit=1` 000/0 B → 200/1258 B; `jobs` 47932 (47931 readable) → 47931 rebuilt → 47938 post-soak (`+7` inserts `himalayas`/`greenhouse`, `max_created_at` 12-06T09:57:50Z, `malformed_errors_recent` 0); `/portal` 200 (Pi + Mac TS), `/api/u/auth/me` 401
- **results** — `attempts/pi-tailscale-down/db-repair-2026-12-06-cursor-grok47.md` section Results
- **documents** — `attempts/pi-tailscale-down/db-repair-2026-12-06-cursor-grok47.md`

## Stopped

- 2026-12-06T04:44 — blocked — rule 6 (human approval) — `/api/stats` + `/api/jobs` empty replies are Pi `data/jobs.db` corruption, not a dashboard bug; fix is the stop/rebuild/swap recipe in `attempts/poll-health/jobs-db-repair-2026-11-27-cursor.md`, which needs Yogesh to approve stopping prod and replacing the DB (and SD card per `attempts/db-corruption-root-cause.md`)

- 2026-12-05T22:59 — blocked — rule 6 (human-only) — LAN probe node shows Pi absent from home LAN as well as Tailscale → Pi powered off / hung / off-WiFi; needs physical power-cycle or WiFi check; deploy queue + sha256 in LAN node Results

- 2026-12-05T22:53 — blocked — rule 6 (still human-only) — recheck node confirms Pi offline ~36h; deploy queue listed in recheck node Results

- 2026-12-05 — blocked — rule 6 (human/network: Pi powered off / WiFi / Tailscale on device) — Mac cannot SSH or fix Serve; stamps detail-meta-1, new-since-1, list-search-7 / findbar-chips-1 remain undeployed until Pi is back
