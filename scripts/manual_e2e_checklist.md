# Manual / live e2e checklist (not in CI)

These need a human or a signed-in machine. Do **not** put them in `run_critical_tests.sh` / `run_thorough_tests.sh`.

## Tailscale / remote dashboard

- [ ] From another device on Tailscale: open `https://spiderman.tail393012.ts.net`
- [ ] Owner login (dashboard password) → can start Discover / continuous poll / fill
- [ ] Guest login → read-only; mutating POSTs return 403
- [ ] HTTPS session cookie works across reload
- [ ] Optional Mac smoke (readonly): `curl -fsS -o /dev/null -w '%{http_code}\n' https://spiderman.tail393012.ts.net/` (expect 200 or login redirect)

## Windows PartyRock (signed-in Chrome profile)

- [ ] `ssh -i ~/.ssh/jobhunter_win yoges@100.105.181.12` works
- [ ] PartyRock profile cookies present (`ChromePartyRock` / env `PARTYROCK_USER_DATA_DIR`)
- [ ] Tailor one dummy job via dashboard Start (dummy profile only) — no live AWS/PartyRock in CI
- [ ] CfT / Chrome-for-Testing never deletes Windows `Singleton*` while Chrome is open

## Headed fastfill (dummy only)

- [ ] Fast fill against a real ATS page with **dummy** profile + fixture resume
- [ ] CAPTCHA → stops with `blocked_captcha` (never solved)
- [ ] Never-submit: stop at ready-for-review

## Live scrapes

- [ ] `scrape_ats` / builtin / feeds with `--live` (or env opt-in) against a small board set
- [ ] Confirm 304 / conditional GET path when `JOBHUNTER_LISTING_CONDITIONAL=1`

## Desktop OmniDex

- [ ] Rebuild: `dashboard/rebuild_desktop_app.sh`
- [ ] Dock icon opens Tailscale HTTPS URL (not local `launch_dashboard.sh`)
