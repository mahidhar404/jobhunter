"""Pytest hooks for scripts/ tests."""
from __future__ import annotations

import sys
from pathlib import Path

# scout.py refuses import if playwright is already in sys.modules; load it
# during collection before any JD extract test pulls in Playwright.
_SCRIPTS = Path(__file__).resolve().parent
if str(_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS))
if "scout" not in sys.modules and "playwright" not in sys.modules:
    import scout  # noqa: F401