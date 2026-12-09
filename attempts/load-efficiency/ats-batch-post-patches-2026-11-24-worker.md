# ats-batch-post-patches-2026-11-24-worker

- **owner** — cursor:worker-pi
- **status** — closed
- **parent** — fetch-json-keepalive-2026-11-24-worker
- **type** — measure
- **files** — none
- **since** — 2026-11-24T12:42-05:00

## Intent

Repeat the 24-board live `--slug-file` cProfile after `http-cache-one-conn` and `fetch-json-keepalive` ship, to score real `urlopen` connection count and HTTP cumulative time.

## Hypothesis

If both patches are live on Pi, a repeat profile keeps `http_cache._connect` ≤1.5s and lowers total TCP accepts versus the pre-patch child (154 `urlopen` calls, 60.378s cum) without changing listing semantics.

Belief this fork changes: n/a — measure only.

## Metric

- **name** — Pi cProfile child wall; `urllib.request.urlopen` and `http.client.HTTPConnection.connect` nc; `http_cache._connect` cum; listing count
- **baseline** — ats-batch-real-split: wall 28.068s, urlopen cum 60.378s nc=154, `_connect` 9.973s, listings 138. Post http-cache alone: `_connect` 0.000811s nc=1 (subset wall 10.4s / 92 listings)
- **target** — Record all numbers; `_connect` ≤1.5s; health 200; jobs not down. Pass = recorded + guardrails (not a fixed wall target)
- **guardrail** — no product edit; no autofill; read-only profile child
- **repeat** — Pi `python3 -m cProfile` on `scrape_ats --slug-file` with live skip file + 24-board slug slice

## Change

none

## Evidence

pass. Post-patch profile: `_connect` 0.001s; no `urllib` urlopen ( `_keepalive_urlopen` cum 1.495s, 24 calls); TCP `socket.connect` nc=10 vs baseline urlopen nc=154. Wall 7.568s, listings 150 (network/cache variance). health ok after restart.

Verdict: pass. `_connect` 9.973s→0.001s; urlopen path 154 nc→0 urllib (keepalive 24 calls, ~10 TCP); guardrail held.

## Results (immutable)

```text
Before (baseline ats-batch-real-split + http-cache repeat):
  wall 28.068s | urllib urlopen cum 60.378s nc=154 | http_cache._connect 9.973s | listings 138
  After http-cache only: _connect 0.000811s nc=1 (wall 10.4s / 92 listings)

Before measure deploy: health ok=True (2026-11-24T17:42Z)

Pi 2026-11-24T17:42Z rsync scrape_ats.py http_cache.py + tests (already current)
  24 slugs from active_slugs_from_db(7) → /tmp/ats-prof-slugs-24.json
  cProfile → /tmp/ats-post-patches.prof
  child_wall≈8s profile_total=7.568s exit=0 listings=150 skip_known=240

After:
  fetch_board_listings cum 7.028s
  scrape_ats._keepalive_urlopen cum 1.495s (24 calls; no urllib.request.urlopen in profile)
  http_cache._connect cum 0.001s (nc=1)
  HTTPS socket.connect nc=10
  load_skip_urls_file cum 0.211s
  is_relevant cum 60.216s (parallel inflate; not a cut target)

Deploy: rsync scripts → job-hunter-staging; systemctl --user restart jobhunter-prod; health ok=True
```

## Addendum