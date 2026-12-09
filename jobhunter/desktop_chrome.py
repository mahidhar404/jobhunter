"""Desktop Chrome is LinkedIn resolve and PartyRock — not the Pi.

The Orange Pi unit sets ``JOBHUNTER_INSTANCE=orangepi`` and has no signed-in
Chrome. Starting or waiting on CDP there blocks the worker while clicks sit
in the queue. Those rows stay Open for a desktop that actually has the browser.
"""

from __future__ import annotations

import os

_OFF = frozenset({"0", "false", "no", "off"})
_ON = frozenset({"1", "true", "yes", "on"})
_PI_INSTANCES = frozenset({"orangepi", "orange-pi", "pi"})


def desktop_chrome_enabled() -> bool:
    """False on the Pi and whenever CDP is explicitly skipped.

    ``JOBHUNTER_DESKTOP_CHROME=1`` forces the desktop path (tests, a machine
    that really has the signed-in browser). ``=0`` forces the queue-only path.
    """
    raw = (os.environ.get("JOBHUNTER_DESKTOP_CHROME") or "").strip().lower()
    if raw in _OFF:
        return False
    if raw in _ON:
        return True
    instance = (os.environ.get("JOBHUNTER_INSTANCE") or "").strip().lower()
    if instance in _PI_INSTANCES:
        return False
    skip = (os.environ.get("JOBHUNTER_DOCTOR_SKIP_CDP") or "").strip().lower()
    if skip in _ON:
        return False
    return True


def linkedin_keep_open() -> bool:
    """True when the idle closer must not stop the LinkedIn resolve browser.

    The Pi runs one long-lived signed-in login browser (CDP ``:18801``).
    ``JOBHUNTER_LINKEDIN_KEEP_OPEN=1/0`` overrides; default on for the Pi.
    """
    raw = (os.environ.get("JOBHUNTER_LINKEDIN_KEEP_OPEN") or "").strip().lower()
    if raw in _OFF:
        return False
    if raw in _ON:
        return True
    instance = (os.environ.get("JOBHUNTER_INSTANCE") or "").strip().lower()
    return instance in _PI_INSTANCES


def linkedin_drip_enabled() -> bool:
    """Background LinkedIn rows in the apply-resolve drain.

    ``JOBHUNTER_LINKEDIN_DRIP=1/0`` overrides. Default: on for desktop hosts,
    off on the Pi instance until explicitly enabled.
    """
    raw = (os.environ.get("JOBHUNTER_LINKEDIN_DRIP") or "").strip().lower()
    if raw in _OFF:
        return False
    if raw in _ON:
        return True
    instance = (os.environ.get("JOBHUNTER_INSTANCE") or "").strip().lower()
    return instance not in _PI_INSTANCES


def browser_phase_action(
    *,
    needs_browser: bool,
    pending: int,
    desktop: bool | None = None,
) -> str:
    """What the worker should do after HTTP enrich misses the Apply link.

    ``skip`` — HTTP finished; no browser step.
    ``defer`` — Pi / no desktop Chrome. Finish the task and leave the job Open.
    ``release`` — clicks are already queued; put this browser step behind them.
    ``run`` — idle desktop; browser phase may start Chrome.
    """
    if not needs_browser:
        return "skip"
    if desktop is None:
        desktop = desktop_chrome_enabled()
    if not desktop:
        return "defer"
    if int(pending or 0) > 0:
        return "release"
    return "run"
