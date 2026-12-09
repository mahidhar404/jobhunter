# pi-lan-deploy-2026-12-05-cursor-grok47

- **owner** — cursor:grok47
- **status** — closed
- **parent** — recheck-reach-2026-12-05-cursor-grok47
- **type** — probe
- **files** — none on Mac. Pi-side only if reachable: backup + targeted scp of `dashboard/static/portal.html`, `portal.js`, `portal.css`, `portal_extras.js`, `portal_extras.css`, `list_search.js`, `list_search.css` to `/home/yoges/job-hunter-staging/dashboard/static/`
- **since** — 2026-12-05T22:53-05:00

## Intent

Mac is now on the same home WiFi as the Pi; reach the Pi over LAN (bypassing offline Tailscale), then back up and deploy the 7 pending portal static files and verify.

## Hypothesis

If the Pi is powered on and associated to home WiFi with only tailscaled down, then it is discoverable on the Mac's /24 (mDNS / router DNS / ARP + port 22 open) and SSH BatchMode to its LAN IP succeeds (pi_lan_reachable false → true), enabling the surgical deploy. If it is not discoverable, the Pi is off / off-WiFi (not just a Tailscale problem) and deploy stays blocked.

Belief this fork changes: parent assumed only Tailscale path; this tests the LAN path.

## Metric

- **name** — pi_lan_reachable (bool), then deploy verification (`/portal` 200 with stamps detail-meta-1, new-since-1, list-search-7, findbar-chips-1; unauth `/api/u/auth/me` 401; catalog Open in thousands; Tailscale `/portal` 200)
- **baseline** — false (parent: Tailscale Online=false, LastSeen 2026-12-04T15:33:05Z)
- **target** — true + all verification checks pass
- **guardrail** — no `sudo tailscale set --ssh=false`; no whole-`dashboard/` rsync; backup before overwrite (cp, no rm); no skills_extract.js / job-age-cap deploy; no aggressive subnet scan (single ping sweep of own /24 only)
- **repeat** — `ipconfig getifaddr en0`; `ping -c 2 orangepizero3w.local`; `dscacheutil -q host -a name orangepizero3w.local`; `dig +short orangepizero3w @10.0.0.1`; `dns-sd -B _ssh._tcp local.`; one-shot `ping -c 1 -W 300` sweep of 10.0.0.1–254 then `arp -a`; `nc -z -G 3 <ip> 22` / `8788` on unnamed hosts; `ssh -o BatchMode=yes -o ConnectTimeout=10 -i ~/.ssh/jobhunter_pi yoges@100.126.51.72 hostname`

## Change

none (Pi not found on LAN; Steps 2–5 not executed; nothing backed up or deployed)

## Evidence

Verdict: blocked. pi_lan_reachable false → false (target true). Pi not present on 10.0.0.0/24 by name or by open SSH/8788; Tailscale still offline. Guardrails held (no Tailscale SSH change, no deploy, single sweep).

## Results (immutable)

Observed 2026-12-05T22:53–22:58-05:00 (2026-12-06T03:53–03:58Z) from Mac `/Users/job/Projects/job-hunter`.

### Mac network

```
ipconfig getifaddr en0 → 10.0.0.165   (bots-air.hsd1.ga.comcast.net)
default gateway        → 10.0.0.1     (docsis-gateway.hsd1.ga.comcast.net)
```

Same subnet as spiderman (Windows, 10.0.0.110) per PROJECT_STATE/TOOLS — confirms Mac is on home WiFi.

### Docs / ssh config

- `PROJECT_STATE.md`, `TOOLS.md`, `attempts/*.md`: no recorded Pi LAN IP (only Windows LAN 10.0.0.110).
- `~/.ssh/config` Host `orangepi orangepizero3w` → HostName `100.126.51.72` (Tailscale only), user yoges, key `~/.ssh/jobhunter_pi`.

### Name resolution

```
ping -c 2 orangepizero3w.local          → no resolution
dscacheutil -q host -a name orangepizero3w.local → empty
dig +short orangepizero3w @10.0.0.1     → empty
dig +short orangepizero3w.hsd1.ga.comcast.net @10.0.0.1 → empty
dns-sd -B _ssh._tcp local. (5s)         → only "bot's MacBook Air"
ssh ... yoges@orangepizero3w.local      → Could not resolve hostname
```

### ARP after one ping sweep of 10.0.0.1–254

```
10.0.0.1    docsis-gateway
10.0.0.43   ? 5e:56:e7:48:9c:98  (locally-administered MAC)
10.0.0.46   mac.hsd1...
10.0.0.61   ? 02:4f:fd:e1:6a:48  (locally-administered MAC)
10.0.0.74   ? bc:dc:b0:62:41:63
10.0.0.110  spiderman
10.0.0.155  oneplus-nord-n30-5g
10.0.0.165  bots-air (this Mac)
10.0.0.183  yogesh-s-s25-ultra
10.0.0.208  iphone
10.0.0.248  tcl-rokutv-hls
10.0.0.177 / 10.0.0.215  incomplete
```

No `orangepi*` hostname.

### Port probes

```
nc -z 10.0.0.43/61/74/215 :22   → closed
nc -z 10.0.0.43/61/74/215 :8788 → closed
nc -z all ARP hosts :22         → open only on 10.0.0.110 (spiderman) and 10.0.0.165 (this Mac)
```

### Tailscale (unchanged)

```
tailscale status → 100.126.51.72 orangepizero3w ... offline, last seen 1d ago, tx 7176 rx 0
ssh -o BatchMode=yes -o ConnectTimeout=10 -i ~/.ssh/jobhunter_pi yoges@100.126.51.72 hostname
  → ssh: connect to host 100.126.51.72 port 22: Operation timed out
```

### Conclusion

Pi is not on the home LAN at all (no DHCP hostname, no mDNS, no host with SSH 22 or portal 8788 besides spiderman + this Mac). Combined with Tailscale offline since 2026-12-04T15:33Z, the Pi is powered off, hung, or not associated to WiFi — not a Tailscale-only fault. Human-only: power-cycle the Pi / check its WiFi; on boot it should take a DHCP lease visible in the router as `orangepizero3w`.

### Deploy queue (Mac side ready, re-verified 22:58)

Stamps in local `portal.html`: detail-meta-1 ×2, findbar-chips-1 ×2, list-search-7 ×1, new-since-1 ×1. `/tmp/new-since-banner-deploy.sh` still exists (1443 B, 2026-12-05 11:05) for the deploy recipe.

| file | bytes | sha256 |
|------|------:|--------|
| portal.html | 31761 | 0fee31e2f0c38d9a1c6c75527fad56fb44e142e9fc6dca160677624477fd7b7c |
| portal.js | 138405 | 6c011ae1268ceda26dffafa2d661726e92800037867a9c8186a88b7a8d7fe36d |
| portal.css | 26480 | 22be8ca53d19472a5d0949bc6cd9124cc3b1fb7c2c861f6cd297859eadc42a45 |
| portal_extras.js | 60556 | 60f2675548d0c3437b960bc55749350bc79e037c638984193da9c68737b198dd |
| portal_extras.css | 6146 | 1340ba88119a44a1a63d62d58d5b677464aa0834639d6d299f28debd211a1975 |
| list_search.js | 51958 | ff44beba7d7c190a6066f5690c57ca5ab55fbae83964fd675933aa260b528d43 |
| list_search.css | 12650 | 63177947fa70380f599877e9445cd1885af011766412e538c1aaaa0e75baacaa |

Next: once Pi is back (router shows it or Tailscale Online), open a `change` node for backup + scp of these 7 files and the Step 5 verification.

## Addendum
