#!/usr/bin/env python3
"""OmniDex desktop thin-client: opens Tailscale URL, not local launch_dashboard."""
from __future__ import annotations

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
APPLESCRIPT = ROOT / "dashboard" / "JobHunterDashboard.applescript"
REBUILD = ROOT / "dashboard" / "rebuild_desktop_app.sh"


def _applescript_code_lines(src: str) -> str:
    """Drop AppleScript `--` comments so docs about the old local launcher don't fail."""
    out: list[str] = []
    for line in src.splitlines():
        stripped = line.lstrip()
        if stripped.startswith("--"):
            continue
        if "--" in line:
            line = line.split("--", 1)[0]
        out.append(line)
    return "\n".join(out)


class OmnidexDesktopTests(unittest.TestCase):
    def test_applescript_source_opens_tailscale_not_local_launcher(self):
        src = APPLESCRIPT.read_text(encoding="utf-8")
        code = _applescript_code_lines(src)
        self.assertIn("https://orangepizero3w.tail393012.ts.net", src)
        self.assertIn("jhOpenDashboard", code)
        self.assertIn("/usr/bin/open", code)
        self.assertIn("JOB_HUNTER_DASHBOARD_URL", code)
        # Executable body must not start the local Mac dashboard server.
        self.assertNotIn("launch_dashboard.sh", code)
        self.assertNotIn("dashboard/server.py", code)
        self.assertNotRegex(code, r"\b8787\b")
        # Comments should still document the thin-client contract.
        self.assertIn("Thin client", src)
        self.assertIn("do NOT start local", src)

    def test_rebuild_script_verifies_thin_client_url(self):
        sh = REBUILD.read_text(encoding="utf-8")
        self.assertIn("osadecompile", sh)
        self.assertRegex(
            sh,
            re.compile(r"spiderman\.tail393012\.ts\.net|jhOpenDashboard"),
        )
        self.assertIn("Thin client", sh)
        # Rebuild must fail closed if local-launcher logic sneaks back in.
        self.assertIn("missing thin-client open URL logic", sh)
        self.assertIn("osacompile", sh)
        self.assertIn("JobHunterDashboard.applescript", sh)

    def test_default_url_is_https_tailscale(self):
        src = APPLESCRIPT.read_text(encoding="utf-8")
        m = re.search(r'property jhDashboardURL\s*:\s*"([^"]+)"', src)
        self.assertIsNotNone(m)
        url = m.group(1)
        self.assertTrue(url.startswith("https://"), url)
        self.assertIn(".ts.net", url)
        self.assertNotIn("127.0.0.1", url)
        self.assertNotIn("localhost", url)


if __name__ == "__main__":
    unittest.main()
