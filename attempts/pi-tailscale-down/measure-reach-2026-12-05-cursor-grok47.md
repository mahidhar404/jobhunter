# measure-reach-2026-12-05-cursor-grok47

- **owner** — cursor:grok47
- **status** — closed
- **parent** — none
- **type** — measure
- **files** — none
- **since** — 2026-12-05T12:58-05:00

## Intent

Establish whether orangepizero3w is reachable on Tailscale and name the bottleneck (host offline vs Serve/service).

## Hypothesis

If Mac Tailscale DNS/ping/SSH/HTTPS all fail while peer `Online=false` and KeyExpiry is future, then the bottleneck is Pi host offline (power/WiFi/tailscaled), not Serve or `jobhunter-prod.service`, and deploy must wait for human recovery.

Belief this fork changes (forks only): n/a — root

## Metric

- **name** — pi_reachable
- **baseline** — this node is the baseline
- **target** — true (SSH BatchMode echo + `curl -sf https://orangepizero3w.tail393012.ts.net/api/build`)
- **guardrail** — do not disable Tailscale SSH (`sudo tailscale set --ssh=false` forbidden without approval)
- **repeat** — `tailscale status`; `ping -c 3 100.126.51.72`; `dig +short orangepizero3w.tail393012.ts.net`; `ssh -o BatchMode=yes -o ConnectTimeout=10 -i ~/.ssh/jobhunter_pi yoges@100.126.51.72 hostname`; `curl -sS -m 8 -o /dev/null -w '%{http_code}\n' https://orangepizero3w.tail393012.ts.net/`

Declare this block before the change. A target written after you see the result cannot support `pass`.

## Change

none

## Evidence

Verdict: blocked. pi_reachable false → false (target true). Guardrail: held (no Tailscale SSH disable attempted).

`partial` only: n/a — next: human power-cycle / WiFi / Tailscale check on Pi; then reopen change node for Serve/service + stamp deploy.

## Results (immutable)

Observed 2026-12-05T12:57–12:59-05:00 from Mac `/Users/job/Projects/job-hunter`.

### Tailscale peer

```
100.126.51.72  orangepizero3w  linux  active; relay "mia"; offline, last seen 1d ago, tx ~3k rx 0
Online: False
LastSeen: 2026-12-04T15:33:05.1Z   (~26.4h before measure)
LastHandshake: 0001-01-01T00:00:00Z
KeyExpiry: 2027-05-22T09:32:09Z     (NOT expired)
CurAddr: ''
RxBytes: 0
```

### DNS

```
dig +short orangepizero3w.tail393012.ts.net → 100.126.51.72
```

MagicDNS is fine; name resolves to the known Tailscale IP.

### Liveness

```
ping -c 3 100.126.51.72 → 100% packet loss
tailscale ping -c 3 100.126.51.72 → no reply
nc -z -G 5 100.126.51.72 22 → fail
nc -z -G 5 100.126.51.72 443 → fail
curl -m 8 https://orangepizero3w.tail393012.ts.net/ → timeout, http_code=000
ssh BatchMode -i ~/.ssh/jobhunter_pi yoges@100.126.51.72 → Operation timed out (exit 255)
```

### Mac Tailscale health (control)

```
self: bots-macbook-air 100.88.62.64 online
netcheck: UDP true; IPv4 yes; nearest DERP Miami ~21.6ms
```

Mac client and DERP path are healthy. Failure is on the Pi peer.

### What was NOT checkable (Pi offline)

- `systemctl --user status jobhunter-prod.service`
- `curl localhost:8788/`
- `tailscale serve status`
- disk / load
- surgical deploy of stamps `detail-meta-1`, `new-since-1`, `list-search-7` / `findbar-chips-1`

### Root cause (named bottleneck)

**Pi host offline on Tailscale** (~26h). Not a Mac DNS bug, not an expired node key, not a fixable-from-Mac Serve/`jobhunter-prod` misconfig. Likely: Pi powered off / hung, WiFi down, or `tailscaled` not connected (needs local `tailscale up` / check-mode approve at `login.tailscale.com` if presented after boot).

### Pending deploy (Mac ready; live blocked)

Prior graphs already Mac-pass / Pi-blocked for:
- `detail-meta-1`
- `new-since-1`
- `list-search-7` / `findbar-chips-1`

Ready when Pi returns (from those nodes): scp `dashboard/static/portal.{js,css,html}` (+ tests as needed) to `/home/yoges/job-hunter-staging/dashboard/static/`, then hard-refresh `/portal`.

## Addendum
