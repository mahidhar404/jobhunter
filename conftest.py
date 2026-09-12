"""Test isolation for the whole repo.

Almost everything the dashboard writes lives under ROOT, so running pytest in a
worktree already stays in that worktree. Three paths do not, and one of them is
destructive:

* ``KEEPALIVE_FLAG_PATH`` (``~/Library/Application Support/jobhunter/``) —
  ``test_ui_lifecycle`` calls ``shutdown_dashboard_stack("ui shutdown")``, whose
  reason string contains none of restart/SIGTERM/SIGINT, so the
  ``KEEPALIVE_FLAG_PATH.unlink(missing_ok=True)`` branch fires for real. That
  disarms launchd KeepAlive for the *running* dashboard, which then is not
  respawned.
* ``EXEC_APPROVALS_FILE`` and ``INBOUND_MEDIA_DIR`` (``~/.openclaw/``) — shared
  with the live agent.

Only those three are redirected, by name. An earlier version of this file
redirected every out-of-root ``Path`` attribute, which also moved read-only
identity constants such as ``OPENCLAW_BROWSER_USER_DATA`` and broke
``test_jh_browser_paths_are_dedicated`` — a test whose entire job is to assert
those paths point where they should. Isolation must not rewrite the things under
test.

Env is left alone for the same reason: ``JOBHUNTER_ATS_PROMOTE_ON_HIT`` is
switched off for the *runtime* in ``dashboard/launch_dashboard.sh``, and forcing
it here made ``test_ats_hot_allowlist_promote`` exercise the disabled path.
"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent

# The live dashboard owns :8787. Anything that builds a server or reads the port
# during tests must not land on it.
os.environ.setdefault("JOBHUNTER_DASHBOARD_PORT", "8799")

for _p in (ROOT / "dashboard", ROOT / "scripts"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

# Written outside the checkout, and shared with live state.
_REDIRECT = ("KEEPALIVE_FLAG_PATH", "EXEC_APPROVALS_FILE", "INBOUND_MEDIA_DIR")


@pytest.fixture(scope="session", autouse=True)
def _isolate_live_state():
    tmp = Path(tempfile.mkdtemp(prefix="jobhunter-test-state-"))
    saved: list[tuple[str, object]] = []

    server = sys.modules.get("server")
    if server is None:
        try:
            import server  # noqa: WPS433  (after sys.path setup)
        except Exception:  # pragma: no cover - scripts-only runs
            yield
            return

    for name in _REDIRECT:
        current = getattr(server, name, None)
        if isinstance(current, Path):
            saved.append((name, current))
            setattr(server, name, tmp / current.name)

    yield

    for name, original in saved:
        setattr(server, name, original)
