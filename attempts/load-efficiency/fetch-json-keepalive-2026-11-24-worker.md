# fetch-json-keepalive-2026-11-24-worker

- **owner** — cursor:worker-pi
- **status** — closed
- **parent** — ats-batch-real-split-2026-11-24-worker
- **type** — change
- **files** — `scripts/scrape_ats.py`, `scripts/test_scrape_ats_platforms.py`
- **since** — 2026-11-24T12:35-05:00

## Intent

Reuse one HTTP connection per host inside `fetch_json` so a batch does not TCP-handshake once per `urlopen`.

## Hypothesis

If `fetch_json` uses a per-thread opener keyed by host, a local fixture of 30 GETs to one host accepts 1 TCP connection and returns the same status codes and bodies as plain `urlopen`, including a 304 with the same validators.

Belief this fork changes: each `fetch_json` call used module-level `urlopen`, which opened a fresh TCP connection per request even to the same host.

## Metric

- **name** — accepted TCP connection count on 30-GET single-host fixture; body/status equality vs plain `urlopen`
- **baseline** — live child 154 `urlopen` calls (cum 60.378s) under `fetch_board_listings` 26.815s
- **target** — 1 accept for 30 sequential GETs; bodies and status codes equal; one 304 with same validators as `urlopen`
- **guardrail** — no selector cache; same URLs/status/conditional headers; do not drop detail fetches; no autofill
- **repeat** — `scripts.test_scrape_ats_platforms.FetchJsonKeepaliveTests`

## Change

`fetch_json` uses per-thread `http.client.HTTP(S)Connection` pool keyed by `(scheme, host, port)` via `_keepalive_urlopen`; drops connection on HTTP ≥300. Tests: `FetchJsonKeepaliveTests`.

## Evidence

pass. Mac 30-GET fixture new_accepts=1; bodies/status equal plain `urlopen`; 304 validators match. Pi same 3 tests ok; health 200 after restart.

Verdict: pass. accept count 154 urlopen baseline → **1** on 30-GET fixture (target 1). Guardrail: held.

## Results (immutable)

```text
Before (parent ats-batch-real-split): urllib urlopen per fetch_json call; child 154 nc / 60.378s cum; fetch_board_listings 26.815s

Mac FetchJsonKeepaliveTests:
  test_thirty_gets_one_tcp_accept_matches_plain_urlopen: new_accepts=1; 30 status/body pairs match plain urlopen
  test_304_with_validators_matches_plain_urlopen: 200 + 304 match plain urlopen
  test_fetch_json_uses_keepalive_path: new_accepts=1; fetch_json parsed ids 0..29

Pi 2026-11-24T17:39Z rsync scrape_ats.py + test_scrape_ats_platforms.py:
  unittest FetchJsonKeepaliveTests 3 ok in 3.18s
  systemctl --user restart jobhunter-prod; curl /api/health ok=true
Deploy: rsync → /home/yoges/job-hunter-staging/scripts/
```

Child wall not re-profiled (pass line is fixture; network variance).

## Addendum

2026-11-24T12:40-05:00 — **Root cause of earlier failing runs (terminals 98091–98093).** The fixture used a plain `HTTPServer` with a keep-alive `handle()` loop. That is single-threaded: one open client socket (urllib after `plain urlopen`, or an idle pooled connection) blocks the sole server thread in `handle_one_request()` waiting for the next request. The keep-alive client’s `getresponse()`/`read()` then hits **TimeoutError** (~30s). Not a bug in `_keepalive_urlopen`. **Fix:** `CountingHTTPServer(ThreadingMixIn, HTTPServer)` with `daemon_threads = True` so each accept has its own thread. A one-off `AttributeError: HTTPResponse has no get` was from an in-flight wrapper edit; current `_KeepaliveHTTPResponse.headers = raw.msg` is fine on 3.14.

**Re-verify (this worker):** Mac `FetchJsonKeepaliveTests` 3/3 in 0.54s (`new_accepts=1`, 304 match). Pi rsync + same tests 3/3 in 3.24s; `jobhunter-prod` restart; `/api/health` `ok: true`.