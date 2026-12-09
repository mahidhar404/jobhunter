# meta-oneline-2026-12-05-cursor-grok47

- **owner** — cursor:grok47
- **status** — closed
- **parent** — none
- **type** — change
- **files** — dashboard/static/portal.js, dashboard/static/portal.css, dashboard/static/portal.html, dashboard/test_portal_detail_parity.py
- **since** — 2026-12-05T11:02-05:00

## Intent

Remove the redundant OPEN label above the company line and keep company · location · Posted · age · host on one detail-meta line (ellipsis preferred; wrap only when the viewport forces it).

## Hypothesis

If we drop `status-now` from `renderDetail` and stop giving `.id-meta .id-loc` the list-row `-webkit-box` clamp (keep that clamp on `.job-row .loc` only), then the detail header meta becomes one line and OPEN above company goes 1→0 without breaking status-seg or list density.

Belief this fork changes (forks only): n/a — root

## Metric

- **name** — status-now occurrences in portal `renderDetail` HTML builder; presence of one-line `#dossier .id-band .id-meta` CSS
- **baseline** — status-now = 1; `.id-meta .id-loc` shares `display: -webkit-box` / 2-line clamp with list `.loc` (forces stacked meta)
- **target** — status-now = 0; `#dossier .id-band .id-meta` uses nowrap + ellipsis (wrap only in narrow media); OmniDex unchanged (already title-row status-pill, not same markup)
- **guardrail** — `status-seg` move controls remain; `#portal-app .job-row .loc` 2-line clamp remains; never-submit / never CAPTCHA / never EEO
- **repeat** — `rg -n 'status-now' dashboard/static/portal.js dashboard/static/portal.css`; `rg -n 'id-band .id-meta' dashboard/static/portal.css`; `.venv/bin/python3 -m pytest dashboard/test_portal_detail_parity.py -q`

## Change

1. `portal.js` — removed `<p class="status-now">…</p>` from `renderDetail` (queue still shown via `status-seg` move buttons).
2. `portal.css` — list `.job-row .loc` keeps 2-line `-webkit-box` clamp; `#dossier .id-band .id-meta` is nowrap + ellipsis; children stay `display: inline`; `@media (max-width: 900px)` allows wrap. Removed unused `.status-now` rules.
3. `portal.html` — cache-bust `meta=detail-meta-1` on portal.css + portal.js.
4. `test_portal_detail_parity.py` — asserts no `status-now`, `detail-meta-1`, one-line CSS; fixed brittle pre-existing gap/jd_format asserts drifted by deferred boot.
5. OmniDex / `app.js` — no edit (status is title-row `status-pill`, not the portal `status-now` stack).

## Evidence

Verdict: partial. status-now 1 → 0 (target 0). One-line `#dossier .id-band .id-meta` CSS present. Guardrail: held (`status-seg` + `.job-row .loc` clamp). Pi deploy blocked (orangepizero3w Tailscale offline ~1d; SSH timeout).

`partial` only: passed: Mac code + `dashboard/test_portal_detail_parity.py` 4 passed. failed: surgical Pi scp. next: `deploy-detail-meta-when-pi-up` once Pi is reachable (or Yogesh runs the scp).

## Results (immutable)

Mac 2026-12-05T11:05-05:00:

```
rg status-now portal.js portal.css → none
#dossier .id-band .id-meta + text-overflow: ellipsis present
.job-row .loc still display: -webkit-box
status-seg still in renderDetail
.venv/bin/python3 -m pytest dashboard/test_portal_detail_parity.py -q → 4 passed
```

Local md5:
- portal.js `0c321bb701a379aa47814fb8e06f6163`
- portal.css `570132271ee823a895e47141ee3f1490`
- portal.html `d23fa77aac21f014ac0e1e47834b2c35`

Pi deploy attempt:
```
tailscale: orangepizero3w active; relay "mia"; offline, last seen 1d ago
ssh orangepi → Operation timed out
ping 100.126.51.72 → 100% loss
```

Ready scp (when Pi up):
```
scp dashboard/static/portal.{js,css,html} orangepi:/home/yoges/job-hunter-staging/dashboard/static/
scp dashboard/test_portal_detail_parity.py orangepi:/home/yoges/job-hunter-staging/dashboard/
```

Hard-refresh note: hard-refresh `/portal` so `meta=detail-meta-1` loads (Cmd/Ctrl-Shift-R).

## Addendum


## Addendum

2026-12-05T11:04-0500 — deploy retry: Tailscale still shows orangepizero3w `offline, last seen 1d ago`; SSH `yoges@100.126.51.72` ConnectTimeout 12s → Operation timed out; ping 100% loss; Serve `https://orangepizero3w.tail393012.ts.net/portal` unreachable. Node remains **partial** (not pass). No scp, no unit restart.
