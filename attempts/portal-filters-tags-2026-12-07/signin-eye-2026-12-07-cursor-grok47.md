# signin-eye-2026-12-07-cursor-grok47

- **owner** — cursor:grok47
- **status** — closed
- **parent** — show-hover-green-2026-12-07-cursor-grok47
- **type** — change
- **files** — `dashboard/static/portal.html`, `dashboard/static/portal.css`, `dashboard/static/portal.js`, `dashboard/test_portal_extras.js`
- **since** — 2026-12-07T09:10-05:00

## Intent

The portal sign-in / create-account password field gets an eye toggle:
- **Hidden:** red crossed-out eye; the input is `type=password`.
- **Shown:** green eye; the input is `type=text`.

It is keyboard accessible, keeps the caret, has no layout shift, and resets to hidden on submit, sign-out and tab hide.

Forgot password is assessed for feasibility only. No button is added unless a real reset path exists.

## Where the sign-in lives (1a)

- **Portal:** `dashboard/static/portal.html` `#portal-auth` → `.auth-card` → `#portal-auth-form`. One `#auth-password` field is shared by Sign in and Create account; `setAuthTab` in `portal.js` swaps `autocomplete` between current-password and new-password. There is no confirm-password field. Styles: `portal.css` `.field input`. Submit: `portal.js` `$("portal-auth-form")` submit handler (fetch, `preventDefault`).
- **Personal OmniDex login:** `dashboard/static/login.html` is a separate standalone page. It has its own inline `<style>` and `<script>` and `#password`, and loads none of portal.js / portal.css, so it shares no code and is not touched.
- **Settings change-password form:** `#portal-settings-current-password` and `#portal-settings-new-password` sit inside the signed-in app, not the sign-in page, so they are out of scope.

## Forgot password preflight (1c)

grep for `smtplib|sendmail|SMTP_|resend|mailgun|brevo|sendgrid|postmark|reset_token|password_reset|forgot` in `dashboard/*.py` and `scripts/*.py`. No `.env` or credential file was read.

What exists:
- `user_portal_db.send_verification_email`, a stdlib `smtplib` sender enabled only when `JOBHUNTER_SMTP_HOST` (plus `_PORT/_USER/_PASS/_FROM/_SSL`, `JOBHUNTER_PUBLIC_BASE_URL`) is set. Without it, it returns `smtp_unconfigured`. Whether the Pi has these set is unknown; env files were not read.
- Hashed one-time tokens with expiry already exist for verification (`users.verify_token_hash`, `verify_expires_at`) and sessions (`user_sessions.token_hash`).
- `login_failures` provides rate limiting.

What is missing:
- no reset-token table;
- no `/api/u/auth/forgot` or `/api/u/auth/reset` endpoint;
- no reset email template;
- no "forgot" or "set new password" screen.

Conclusion: a real reset path does not exist, so no Forgot password button is added.

### Minimal plan (not built; needs Yogesh's approval for outbound email)

1. **Email sender.** Reuse the existing stdlib SMTP path; no new dependency. Free options first:
   - Gmail / Google Workspace SMTP with an app password: free, about 500 messages a day on Gmail, fine for a handful of users.
   - Brevo free tier: 300 emails a day.
   - Resend free tier: 3,000 a month, 100 a day.
   - Cloudflare Email Routing only receives mail, so it doesn't help here.
   - Self-hosted Postfix on the Pi is a poor fit: residential IPs are often blocklisted.
2. **Sender identity.** A from-address on a domain Yogesh controls, with SPF and DKIM (and ideally DMARC) records. Without them, resets land in spam. The Gmail option uses Google's own SPF/DKIM if sending as the Gmail address.
3. **Storage.** A `password_resets` table: `token_hash` (sha256 of a `secrets.token_urlsafe(32)` value) as primary key, `user_id`, `created_at`, `expires_at` (now + 30 min), `used_at`, `ip`. Single use: set `used_at` on success and delete or expire older rows for the user. Additive migration in `init_portal_db`.
4. **Endpoints.**
   - `POST /api/u/auth/forgot {email}`: always 200 with the same message (no account enumeration). If the account exists and is not rate-limited, create a token and send the email.
   - `POST /api/u/auth/reset {token, new_password}`: validate hash, expiry and unused; set the new password with the existing hash function and minimum length; revoke all of that user's sessions; mark the token used.
5. **Rate limits.** Reuse the `login_failures` limiter style: about 3 forgot requests per email per hour and 10 per IP per hour, plus a 1/min cooldown.
6. **UI.** Two screens on the auth card:
   - "Forgot password?" link → an email form with a neutral confirmation.
   - Link target `/portal?reset=<token>` → new password (with the same eye toggle) → done → sign in.
7. **Tests.** Fixture-only, with a fake SMTP (monkeypatched `smtplib`); never a real send.

What Yogesh needs to provide:
- a sending address and domain (or a Gmail app password, or a Brevo/Resend free account);
- DNS access for SPF/DKIM;
- explicit approval to enable outbound email from the Pi.

Cost: $0 on the free tiers above at this volume.

## Hypothesis

If `#auth-password` is wrapped with an absolutely positioned `type=button` `.pw-toggle` (inline SVG crossed eye in `--red` / eye in `--green`, `aria-label` + `aria-pressed`, mousedown preventDefault, caret restore, reset on submit / sign-out / visibilitychange hidden) and the input gets right padding, then:
- toggle states go from none to hidden = red crossed eye with type password, and shown = green eye with type text;
- the field height and the card layout stay identical (CLS 0);
- Enter submits, the caret is preserved, submit resets to hidden, and dummy sign-in works end to end;
- no test regresses.

## Metric

- **name**
  - toggle present;
  - input type per state;
  - icon visible per state, with its computed colour vs `--red` / `--green`;
  - aria-label / aria-pressed per state;
  - input box height and button / card rect before vs after;
  - text never under the icon (input padding-right ≥ button width);
  - focus ring inset (painted extent inside the input rect);
  - caret (selectionStart/End) before vs after toggle;
  - Enter submits;
  - type after submit;
  - type after visibilitychange hidden;
  - dummy sign-in end to end;
  - CLS;
  - suites.
- **baseline** — measured by this node before the change, recorded in Results.
- **target**
  - hidden: type=password, crossed eye visible with colour = `--red`, aria-pressed=false, label "Show password";
  - shown: type=text, eye visible with colour = `--green`, aria-pressed=true, label "Hide password";
  - field height and card height identical to the baseline (±0.5 px);
  - caret identical after toggle;
  - Enter submits; type=password after submit and after the tab is hidden;
  - sign-in OK; CLS 0;
  - focus ring inside the field;
  - in all four of dark/light × 1440/420;
  - no new suite failures.
- **guardrail** — never submit applications; fixture `/tmp` DB plus a dummy `@example.test` account only; never log or store the password; no outbound email (the fixture server runs without SMTP env); list_search.js untouched; deploy only changed files with a sha256 match; no restart unless Python changed (none expected).
- **repeat** — `.venv/bin/python3 /tmp/portal-signin/measure_si.py <before|after>`; `node dashboard/test_portal_extras.js`.

## Change

- `portal.html`: `#auth-password` is wrapped in `.pw-wrap`, next to `<button type="button" class="pw-toggle" aria-controls="auth-password" aria-label="Show password" aria-pressed="false">`. The button holds two inline SVGs: `data-pw-icon="hidden"` (eye with a slash) and `data-pw-icon="shown"` (eye). Stamps `pw=signin-eye-1` on portal.css and portal.js.
- `portal.css`:
  - `.pw-wrap` is position:relative; the input gets padding-right 34px.
  - The toggle is absolutely positioned inside the input's right edge (30px wide, transparent).
  - `.pw-wrap > .pw-toggle` uses `color: var(--red)`; `[aria-pressed="true"]` uses `var(--green)`. The `.pw-wrap >` prefix beats the light themes' `html[data-theme=…] button` rule.
  - Focus-visible draws an inset 1px cyan ring.
- `portal.js` block "Password reveal":
  - `setPasswordShown` swaps type and aria, then restores the selection when the field was focused.
  - mousedown preventDefault.
  - Resets on capture `submit`, on `visibilitychange` hidden, and in `showAuthView()` (sign-out / auth view).
  - It never reads `.value`.
- `test_portal_extras.js`: runs the real block in vm against a fake DOM (mousedown, show/hide, aria, caret, submit reset, visibilitychange reset, no value/log/storage) and checks the markup and CSS.
- Forgot password: no button added (no reset path exists); see the preflight plan above.

## Evidence

pass: 4 of 4 configurations (dark/light × 1440/420).
- Hidden = password, red crossed eye, `--red`. Shown = text, green eye, `--green`.
- All 11 themes: the icon colour equals that theme's `--red` / `--green`.
- Field 44.98px and card 284.14px are identical to the baseline; CLS 0.
- Caret [4,4] kept; Enter submits as password; resets on submit, tab hide and sign-out.
- Dummy sign-in OK.
- Suites unchanged (4 known failures); pytest 73 passed.
- Deployed 3 files with matching sha256; no restart.

## Results (immutable)

Recorded 2026-12-07 ~09:45-05:00 by cursor:grok47. The fixture portal ran on :8798 (`/tmp/portal-signin/`) with no SMTP env and verification off, using dummy `si1@example.test` / `si2@example.test`.

**Baseline** (`measure_si.py before`, `before.json`):
- No toggle.
- `#auth-password` at [x, 485.67, 346, 29.39]; field height 44.98; card 284.14.
- Enter sign-in works; CLS 0.

**After** (`measure_si.py after`, `after.json`/`after.log`), all four of dark/light × 1440/420:
- **Geometry:** the input rect and the field/card heights are identical to the baseline. padding-right 34px; toggle 30×27.39, contained in the input rect; CLS 0.
- **Hidden:** type=password, aria-pressed=false, label "Show password", visible icon `hidden` (crossed eye). Colour: dark rgb(224,85,85), light rgb(166,45,39), each equal to `--red`.
- **Shown:** type=text, aria-pressed=true, label "Hide password", icon `shown`. Colour: dark rgb(61,191,138), light rgb(20,101,44), each equal to `--green`.
- **Caret:** a mouse toggle keeps the input active and the selection at [4,4]; a typed "Z" lands at index 4.
- **Keyboard:** Tab from the password field focuses the toggle (:focus-visible, inset 1px box-shadow painted inside the input); Space toggles.
- **Resets:**
  - visibilitychange (hidden) resets to password.
  - Enter while shown submits; the capture submit listener saw type=password.
  - Sign-in OK with the field cleared; sign-out resets to password.
- **Create-account tab:** keeps the toggle; autocomplete=new-password.
- **First-run bug, fixed before this result:** the light hidden-state colour was rgb(15,23,42) because `html[data-theme="light"] button` (0,1,2) beat `.pw-toggle`. Raising specificity to `.pw-wrap > .pw-toggle` fixed it.

**All 11 themes** (`/tmp/portal-signin/themes_si.py`, `themes.json`): hidden colour = `--red` and shown colour = `--green` in classic, dim, slate, midnight, forest, umber, contrast, light, offwhite, paper and ink. The button background is transparent in every theme.
- The first loop flagged paper because it read the colour mid-way through the 120 ms transition.
- A standalone probe gave paper green rgb(79,99,8). A re-run with 400 ms settle passed 11 of 11.

**Screenshots** in `/tmp/portal-signin/`: `after-{1440,420}_{dark,light}-{empty,hidden,shown,focus,focus-shown,signup}.png`, plus the `before-*` set.

**Tests:**
- `node test_portal_extras.js` passes, including the new reveal test.
- test_filter_drawer, test_jobs_map and test_list_search pass.
- The known failures are unchanged: test_jobs_paging (hideClearanceFilter), test_list_seen_label and test_list_tag_dedupe (jobShowsUnresolvedUrlBadge), test_source_filter_catalog (createElement).
- `node --check portal.js` OK.
- `pytest dashboard/test_portal*.py dashboard/test_user*.py`: 73 passed.

**Deploy:**
- Pi pre-hashes equalled the show-green baselines; the Pi→Mac diff was only this node's lines.
- Backup: `/home/yoges/job-hunter-staging/backup-pre-signin-eye-2026-12-07/dashboard/static/{portal.html,portal.css,portal.js}`.
- sha256 matches on both sides:
  - portal.html `ee7c79b78d5308c479a9b4814356a6328d03f193de5b1ef0034cfcf1073ea369`
  - portal.css `d07cb620162966b1cca265789720f41d31a306c3e4e7e517b4ef67693661c33f`
  - portal.js `0f00637625916771ebd98743c5878d0ecc2050412ae3ed199e71574c99f717db`
- Checks:
  - `/portal` 200, with `pw=signin-eye-1` ×2 and `class="pw-toggle"` ×1 in the signed-out HTML.
  - `/portal.js` contains the reveal block.
  - `/api/u/auth/me` 401 without a cookie; `/api/stats` 200.
  - `system-health?fresh=1` integrity_ok True; service active; Tailscale `/portal` 200 from the Mac.
- No Python changed, so no restart.

## Addendum
