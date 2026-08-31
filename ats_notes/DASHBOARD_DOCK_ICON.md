# Dashboard dock icon / blank Chrome windows

Date: 2026-08-06 (updated 2026-08-28)  
Scope: Desktop `OmniDex.app` + Chrome-for-Testing focus.

## Why two Dock icons?

Desktop **OmniDex** is an AppleScript applet (`Omnidex.app` → `launch_dashboard.sh`).
The dashboard UI is a separate **Google Chrome for Testing** process launched with
`--app=http://127.0.0.1:8787/` and `dashboard_ui_profile/`. macOS treats these as
two applications (`com.apple.scripteditor.id.*` vs `com.google.chrome.for.testing`),
so both get their own Dock tile even though OmniDex is only a launcher/waiter.

## Root cause (focus / blank windows)

1. **Dock click did nothing visible** — while the AppleScript applet blocked on
   `launch_dashboard.sh`, a Dock re-click only activated the invisible applet.
   There was no `on reopen` handler, and `open_dashboard_ui` reused an existing
   UI PID without raising the window.
2. **Blank Chrome windows** — `tell application "Google Chrome for Testing" to
   activate` (fill focus / CAPTCHA / visible-fill helper) goes through Launch
   Services. When CfT was started via Playwright `executable_path` or the
   dashboard binary launch, activate often **spawns a new default-profile
   blank window**. Re-executing CfT against an already-live
   `dashboard_ui_profile` also hits Chromium's singleton handoff → blank extra
   window.

## Fix

| Path | Behavior |
|------|----------|
| `on reopen` + `launch_dashboard.sh --focus-ui` | Dock click focuses/creates UI; no lock, no teardown |
| `focus_dashboard_ui` | System Events `unix id` of dashboard **main** PID |
| `hide_dashboard_ui_dock_icon` | `scripts/hide_dock_icon.py` → UIElement transform on dashboard CfT **main only** |
| `open_dashboard_ui` | Focus if alive; else clear stale Singleton* locks; launch once |
| `bring_chrome_testing_to_front` / `run_fill_visible.sh` | Focus fill mains by PID; never LS `activate` |
| Fill teardown | Still excludes `dashboard_ui_profile` / `--app=:8787` + OpenClaw PartyRock |

### Single Dock icon for OmniDex (2026-08-28)

After the dashboard UI CfT main process is up, `hide_dashboard_ui_dock_icon` calls
`TransformProcessType(..., kProcessTransformToUIElementApplication)` via
`scripts/hide_dock_icon.py`. The window stays visible and focusable; only the CfT
Dock tile is removed so **OmniDex remains the one launcher icon**.

Fill / PartyRock CfT processes are not transformed. If a headed fill is running,
CfT may still appear in the Dock for that role (CHR3-005).

### Triple CfT / one Dock icon (CHR3-005 — mitigated)

UI (`dashboard_ui_profile`), PartyRock (`openclaw/user-data` `:18800`), and Playwright fill (`--remote-debugging-pipe`) are **three** Chrome-for-Testing processes that **used to share** one Dock icon with the dashboard UI. Dashboard UI is now UIElement-hidden; fill/PartyRock may still share a CfT tile when active. Focus is PID-scoped — Dock split for fill vs PartyRock requires a different bundle ID (out of scope).

| Role | Window title cue | Focus |
|------|------------------|-------|
| Dashboard UI | **OmniDex** / ops shell | OmniDex Dock / `launch_dashboard.sh --focus-ui` |
| PartyRock | PartyRock app title | `./open_partyrock.sh` only |
| Form fill | Job posting title | `launch_dashboard.sh --focus-fill` · CAPTCHA helpers prefer `--remote-debugging-pipe` |

- CAPTCHA / fill helpers → **fill PID** (`--remote-debugging-pipe` preferred; never UI/PartyRock) — CHR3-006
- Print inventory: `./dashboard/launch_dashboard.sh --cft-roles`

**Rebuild Desktop app** after AppleScript / launcher focus edits:

```bash
./dashboard/rebuild_desktop_app.sh
```

Injects repo ROOT into the applet (CHR2-009). Rebuild notes are also printed by that script.

See also: `TOOLS.md` (Triple CfT table), `ats_notes/CHROME_PARTYROCK_HUNT.md`.

## Verify

1. Quit OmniDex and any CfT windows. Open dashboard via Desktop OmniDex icon.
2. Dock should show **only OmniDex** (no separate “Google Chrome for Testing”).
3. Dashboard window is visible, fullscreen/maximized, and accepts focus.
4. Click OmniDex Dock icon again → same UI focuses, no blank window.
5. Start a headed fill → fill CfT may appear in Dock; dashboard UI stays up.
6. Quit fill / kill excess fill Chromes → dashboard UI remains; OmniDex-only Dock when fill is gone.
