# banner-oneline-2026-12-05-cursor-grok47

- **owner** — cursor:grok47
- **status** — closed
- **parent** — none
- **type** — change
- **files** — dashboard/static/portal_extras.js, dashboard/static/portal_extras.css, dashboard/static/portal.js, dashboard/static/portal.html, dashboard/test_portal_extras.js
- **since** — 2026-12-05T11:04-05:00

## Intent

Make the “new since last visit” strip a single dense line: green “N new” + “ since last visit” + Show (+ optional ×), not multi-line Show these / Dismiss.

## Hypothesis

If paintBanner emits one nowrap flex row with green `N new`, plain ` since last visit`, a compact Show button, and a small × dismiss, and portal_extras stamps bump for cache-bust, then the banner is one visual line without stacking Show these/Dismiss, while never-submit / CAPTCHA / EEO / dummy-autofill stay untouched and findbar Search|Filters (already one-row on disk via list-search-6 / findbar-row-2) is left alone.

Belief this fork changes (forks only): n/a — root

## Metric

- **name** — banner markup + CSS density
- **baseline** — multi-line: full sentence + “Show these” + “Dismiss” as separate buttons; no green count span; #ux-banner lacks nowrap flex
- **target** — one line: green `N new` + ` since last visit` + Show (+ optional ×); CSS nowrap/flex; cache stamp new-since-1 on portal_extras load; node test_portal_extras.js still passes if it covers banner
- **guardrail** — never submit / CAPTCHA / EEO; dummy autofill only; no findbar regression if untouched; extras hide/only-new still work
- **repeat** — inspect paintBanner HTML string; `node dashboard/test_portal_extras.js`; curl Pi portal_extras stamps after deploy; hard-refresh Tailscale `/portal`

## Change

1. `portal_extras.js` — `paintBanner` builds `<div.ux-banner>` with green `.ux-banner-fresh` (“N new”), “ since last visit”, Show/Showing, and × dismiss (`ux-banner-x`); removed “Show these” / “Dismiss”.
2. `portal_extras.css` — `#ux-banner` nowrap flex row; green fresh count; compact Show + ×.
3. `portal.js` / `portal.html` — cache-bust `portal_extras` → `new-since-1`; shell query `banner=new-since-1`.
4. `test_portal_extras.js` — source asserts for one-line banner + stamp.
5. Findbar — no edit (disk already Search|Filters one-row via list-search-6 / findbar-row-2).

## Evidence

Verdict: partial. banner one-line markup+CSS + stamp new-since-1 + `node dashboard/test_portal_extras.js` ok (Mac). Pi live stamp not verified — SSH/Tailscale offline after retry. Guardrail: held.

`partial` only: passed: Mac one-line banner + tests + cache stamps. failed: Pi deploy/verify. next: run `/tmp/new-since-banner-deploy.sh` when Pi is back (or equivalent surgical rsync).

## Results (immutable)

```
node dashboard/test_portal_extras.js → portal extras ok

paintBanner: ux-banner-fresh + " since last visit" + Show/Showing + ux-banner-x
no "Show these"; no ">Dismiss</button>"
#ux-banner: display:flex; flex-wrap:nowrap; .ux-banner-fresh green
portal.js loads portal_extras.css|js?v=new-since-1
portal.html shell: banner=new-since-1
findbar: untouched; list_search.css still flex 1 1 0% + filters-toggle nowrap; portal.html findbar=findbar-row-2 / suggest=list-search-6

Pi: ssh yoges@100.126.51.72 ConnectTimeout ×2 → Operation timed out
Tailscale GET /api/build → fail (000)
Deploy recipe left at /tmp/new-since-banner-deploy.sh (backup + rsync 4 files + restart + stamp curl)
```

Hard-refresh after Pi deploy: https://orangepizero3w.tail393012.ts.net/portal (Cmd/Ctrl-Shift-R).

## Addendum
