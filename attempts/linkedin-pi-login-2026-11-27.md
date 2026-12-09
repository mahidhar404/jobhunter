# LinkedIn login + resolve on the Orange Pi (Pi-only)

- **question** — How can Yogesh log in to LinkedIn on the Orange Pi himself so the Pi worker runs the LinkedIn resolve phase with no Mac/Windows involvement?
- **success** — `desktop_chrome_enabled` on Pi False → True, :18801 CDP listening with logged-in profile, `/api/system-health?fresh=1` integrity_ok stays true; baseline: flag unset (disabled via instance=orangepi), :18801 closed, integrity_ok true
- **guardrails** — Never log in / automate credentials or 2FA; never solve CAPTCHA/authwall (stop, report); never read cookies/li_at/.env/profile.json; no Mac/Windows profile copied to Pi; VNC never on 0.0.0.0; never submit; never use real applicant data; back up before touching units; `trash` not `rm`; no sudo guessing.
- **status** — done

Rules: `AGENTS.md` (Attempt graph), `attempts/README.md`.

## Claims

- `2026-11-27T05:05-05:00` **open** `cursor:sub` node `pi-only-setup-2026-11-27-cursor-sub` parent `none` files: `attempts/` (Mac), Pi `~/.config/systemd/user/jobhunter-{xvfb99,linkedin-chrome,x11vnc}.service`, `jobhunter-prod.service.d/linkedin-desktop-chrome.conf`

## pi-only-setup-2026-11-27-cursor-sub

- **status** — closed
- **owner** — cursor:sub
- **files** — Pi user units (see claim); Mac `attempts/`
- **parent** — none
- **type** — change
- **intent** — Pi-only headed login browser + worker enable flag.
- **hypothesis** — If Xvfb :99 + headed Chromium (CDP :18801) + VNC exist on the Pi and the flag is set after Yogesh logs in, the worker leaves `defer` without breaking system-health integrity.
- **metric** — :18801 listening; desktop_chrome_enabled; integrity_ok; baseline in node doc
- **change** — pending
- **evidence** — pending
- **results** — `attempts/linkedin-pi-login/pi-only-setup-2026-11-27-cursor-sub.md` section Results
- **documents** — `attempts/linkedin-pi-login/pi-only-setup-2026-11-27-cursor-sub.md`

## Stopped

- `2026-11-27T06:10-05:00` **open** `cursor:sub` node `resolver-on-pi-2026-11-27-cursor-sub` parent `pi-only-setup-2026-11-27-cursor-sub` files: `scripts/chrome_ondemand.py`, `jobhunter/desktop_chrome.py`, `jobhunter/apply_resolve_drain.py`, Pi drop-in `jobhunter-prod.service.d/linkedin-desktop-chrome.conf`

- `2026-11-27T06:20-05:00` **closed** `cursor:sub` node `pi-only-setup-2026-11-27-cursor-sub` evidence pass (sign-in sticky across Chromium restart; /feed/)
- `2026-11-27T06:20-05:00` **closed** `cursor:sub` node `resolver-on-pi-2026-11-27-cursor-sub` evidence pass (3-job run: 1 resolved, 2 easy_apply; health green)
