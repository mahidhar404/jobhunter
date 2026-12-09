# recheck-reach-2026-12-05-cursor-grok47

- **owner** — cursor:grok47
- **status** — closed
- **parent** — measure-reach-2026-12-05-cursor-grok47
- **type** — measure
- **files** — none (if reachable: Pi-side surgical scp of `dashboard/static/portal.{js,css}`, `portal_extras.{js,css}`, `list_search.{js,css}` + Serve/service fix only if inspected broken)
- **since** — 2026-12-05T22:51-05:00

## Intent

Recheck ~10h after the root measure whether orangepizero3w came back; if yes, restore portal and deploy pending stamps; if no, report blocked with last-seen.

## Hypothesis

If the Pi was power-cycled / WiFi restored since 12:59, then `tailscale status` Online, `tailscale ping`, SSH BatchMode and `curl -sf /api/build` all succeed (pi_reachable false → true); otherwise all four still fail and the bottleneck stays Pi host offline (human-only).

Belief this fork changes (forks only): n/a — measure recheck

## Metric

- **name** — pi_reachable
- **baseline** — false (parent node, LastSeen 2026-12-04T15:33:05Z)
- **target** — true (SSH BatchMode echo + `curl -sf https://orangepizero3w.tail393012.ts.net/api/build` 200)
- **guardrail** — no `sudo tailscale set --ssh=false` / Tailscale SSH disable; no retry loop; no whole-`dashboard/` rsync
- **repeat** — `tailscale status`; `tailscale ping -c 3 100.126.51.72`; `curl -sf --max-time 10 https://orangepizero3w.tail393012.ts.net/api/build`; `ssh -o BatchMode=yes -o ConnectTimeout=10 -i ~/.ssh/jobhunter_pi yoges@100.126.51.72 hostname`

## Change

none (Pi unreachable; no deploy, no Serve/service touch)

## Evidence

Verdict: blocked. pi_reachable false → false (target true). LastSeen unchanged 2026-12-04T15:33:05Z (~36.3h at recheck). Guardrail: held (no Tailscale SSH disable, single probe pass, no deploy).

`partial` only: n/a — next: human power-cycle / WiFi / on-device `tailscale status` (+ check-mode approve if prompted); then a change node for surgical stamp deploy.

## Results (immutable)

Observed 2026-12-05T22:51-05:00 (2026-12-06T03:51Z) from Mac `/Users/job/Projects/job-hunter`. One probe pass, no retry loop.

### Tailscale peer (`tailscale status --json`)

```
HostName: orangepizero3w
Online: False
LastSeen: 2026-12-04T15:33:05.1Z   (unchanged vs parent; ~36.3h)
LastHandshake: 0001-01-01T00:00:00Z
KeyExpiry: 2027-05-22T09:32:09Z     (NOT expired)
CurAddr: ''   Relay: mia   RxBytes: 0   TxBytes: 2184
```

### Liveness

```
tailscale ping -c 3 --timeout 5s 100.126.51.72 → 3x timed out, "no reply", exit 1
curl -sf --max-time 10 https://orangepizero3w.tail393012.ts.net/api/build → exit 28 (timeout)
ssh -o BatchMode=yes -o ConnectTimeout=10 -i ~/.ssh/jobhunter_pi yoges@100.126.51.72 hostname → Operation timed out, exit 255
dig +short orangepizero3w.tail393012.ts.net → 100.126.51.72 (MagicDNS ok)
```

### Mac control

`tailscale netcheck`: UDP true, IPv4 yes. Mac side healthy (Mac network changed: gw 10.100.0.1, self 10.100.4.8; irrelevant — Pi rx 0, never handshook).

### Root cause

Unchanged: Pi host offline on Tailscale (power / hang / WiFi / tailscaled). Not Serve, not `jobhunter-prod`, not key expiry. Not fixable from Mac.

### Deploy queue (Mac ready, verified present 2026-12-05 22:52)

`dashboard/static/`: `portal.html` (31761 B; references detail-meta-1 ×2, findbar-chips-1 ×2, list-search-7, new-since-1), `portal.js` (138405), `portal.css` (26480), `portal_extras.js` (60556), `portal_extras.css` (6146), `list_search.js` (51958), `list_search.css` (12650). Target `/home/yoges/job-hunter-staging/dashboard/static/` with backup first; then verify `/portal` 200 with those stamps, catalog Open in thousands, unauth `/api/u/auth/me` 401.

Other never-deployed candidates found in graphs (not auto-deploy without owner/close):
- `attempts/skills-extract-champion.md` — `skills_extract.js` copy blocked 2026-12-03 (Tailscale SSH check).
- `attempts/job-age-cap-15d.md` node `cap-15d-2026-12-03-cursor-grok47` — still open; Pi reads 10 days.

## Addendum
