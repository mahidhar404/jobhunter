#!/usr/bin/env python3
"""Stop-growth guards: no fifth _adopt, no new root one-shots, no package forest."""
from __future__ import annotations

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

ALLOWED_BACKFILLS = frozenset({
    "backfill_applied_addresses.py",
    "backfill_builtin_posted_dates.py",
    "backfill_company_key.py",
    "backfill_in_progress_applied_addresses.py",
    "backfill_linkedin_posted_dates.py",
    "backfill_missing_jds.py",
    "backfill_missing_posted_dates.py",
    "backfill_resume_on_disk.py",
    "backfill_resume_ready.py",
    "backfill_salary_location_stamps.py",
    "backfill_staffing_tags.py",
})

FORBIDDEN_PACKAGES = (
    ROOT / "jobhunter" / "policy",
    ROOT / "jobhunter" / "chrome",
    ROOT / "jobhunter" / "resolve",
    ROOT / "jobhunter" / "web",
)


class StopGrowthTests(unittest.TestCase):
    def test_adopt_domains_frozen_at_four(self):
        src = (ROOT / "dashboard" / "server.py").read_text(encoding="utf-8")
        count = len(re.findall(r"_adopt_domain_module\(_", src))
        self.assertEqual(
            count,
            4,
            "do not add a fifth _adopt_domain_module; untangle file-by-file instead",
        )

    def test_no_root_scratch_one_shots(self):
        junk = sorted(
            p.name
            for p in ROOT.iterdir()
            if p.is_file()
            and (
                p.name.startswith("_")
                and p.suffix == ".py"
                or p.name.startswith("tmp_")
                and p.suffix == ".py"
                or p.name.startswith("jh-")
                and p.suffix == ".bundle"
                or p.name == "poll_pref.py"
            )
        )
        self.assertEqual(junk, [], f"root one-shots must stay gone: {junk}")
        stub = ROOT / "jobs.db"
        if stub.is_file():
            self.assertNotEqual(stub.stat().st_size, 0, "root jobs.db stub (0 B) is forbidden")

    def test_manager_bridge_deleted(self):
        self.assertFalse(
            (ROOT / "scripts" / "manager_bridge").exists(),
            "scripts/manager_bridge must stay deleted",
        )
        self.assertFalse(
            (ROOT / "skyvern_runtime" / "manager_bridge").exists(),
            "skyvern_runtime/manager_bridge must stay deleted",
        )

    def test_no_new_backfill_scripts(self):
        found = {p.name for p in (ROOT / "scripts").glob("backfill_*.py")}
        extra = found - ALLOWED_BACKFILLS
        missing_ok = ALLOWED_BACKFILLS - found
        self.assertFalse(extra, f"new backfill_*.py forbidden: {sorted(extra)}")
        # Allowlist may shrink; growing it requires an explicit cleanup decision.
        _ = missing_ok

    def test_no_cleanup_package_forest(self):
        existing = [str(p.relative_to(ROOT)) for p in FORBIDDEN_PACKAGES if p.exists()]
        self.assertEqual(existing, [], f"do not add jobhunter package forest: {existing}")

    def test_jobs_store_starts_no_fill_thread(self):
        src = (ROOT / "dashboard" / "jobs_store.py").read_text(encoding="utf-8")
        self.assertNotRegex(
            src,
            r"Thread\(\s*target=run_tailor_then_fill",
            "jobs_store must not start fill Threads",
        )

    def test_submit_job_answer_does_not_start_fill_thread(self):
        store = (ROOT / "dashboard" / "jobs_store.py").read_text(encoding="utf-8")
        chunk = store.split("def submit_job_answer", 1)[1].split("\ndef ", 1)[0]
        self.assertNotIn(
            "threading.Thread",
            chunk,
            "submit_job_answer must return a followup command, not start Threads",
        )
        self.assertIn('"retry_fill"', chunk)
        http = (ROOT / "dashboard" / "http_jobs.py").read_text(encoding="utf-8")
        self.assertIn("def _run_submit_followup", http)
        self.assertRegex(
            http,
            r"Thread\(\s*target=run_tailor_then_fill",
            "HTTP _run_submit_followup owns the fill Thread",
        )

    def test_easy_apply_predicate_only_in_apply_urls(self):
        defs = []
        for path in (
            ROOT / "scripts" / "apply_urls.py",
            ROOT / "scripts" / "resolve_apply_urls.py",
            ROOT / "dashboard" / "jobs_export.py",
            ROOT / "jobhunter" / "tasks.py",
        ):
            text = path.read_text(encoding="utf-8")
            if re.search(r"^def is_easy_apply_job\b", text, re.M):
                defs.append(path.relative_to(ROOT).as_posix())
        self.assertEqual(
            defs,
            ["scripts/apply_urls.py"],
            f"is_easy_apply_job must be defined only in apply_urls.py; found {defs}",
        )

    def test_discover_catalog_excludes_hirist_cutshort(self):
        defs = (ROOT / "dashboard" / "discovery_sources.py").read_text(encoding="utf-8")
        js = (ROOT / "dashboard" / "static" / "app.js").read_text(encoding="utf-8")
        for sid in ("hirist", "cutshort"):
            self.assertNotIn(
                f'("{sid}"',
                defs,
                f"{sid} must not be a DISCOVERY_SOURCE_DEFS id",
            )
            self.assertNotIn(
                f'id: "{sid}"',
                js,
                f"{sid} must not be in DISCOVERY_SOURCE_CATALOG",
            )

    def test_hirist_cutshort_scrapers_deleted(self):
        for name in ("scrape_hirist.py", "scrape_cutshort.py",
                     "test_scrape_hirist.py", "test_scrape_cutshort.py"):
            self.assertFalse(
                (ROOT / "scripts" / name).exists(),
                f"{name} must stay deleted",
            )

    def test_wsl_start_scripts_deleted(self):
        leftovers = [
            "scripts/install_wsl_systemd.sh",
            "scripts/install_wsl_sudoers.sh",
            "scripts/run_dashboard_wsl.sh",
            "scripts/run_dashboard_wsl_supervised.sh",
            "scripts/restart_dashboard_wsl.sh",
            "scripts/consolidate_wsl_prod.sh",
            "scripts/wsl_keepalive_tick.sh",
            "scripts/windows_wsl_watchdog_tick.ps1",
            "scripts/windows_install_wsl_keepalive_task.ps1",
            "scripts/systemd",
        ]
        present = [p for p in leftovers if (ROOT / p).exists()]
        self.assertEqual(present, [], f"WSL start leftovers must stay deleted: {present}")

    def test_no_new_wsl_helpers(self):
        # Prod start scripts above stay deleted. Remaining *wsl* files are
        # known deferred remnants (not NativeStart). Freeze the set.
        allowed = frozenset({
            "deploy_wslconfig.ps1",
            "sync_to_wsl.sh",
            "wslconfig.example",
            "_deploy_wsl_setup.sh",
            "_wsl_force_restart.sh",
            "_wsl_root_restart.sh",
            "_wsl_smoke_verify.sh",
            "_wsl_start.sh",
        })
        found = {
            p.name
            for p in (ROOT / "scripts").iterdir()
            if p.name != "__pycache__" and "wsl" in p.name.lower()
        }
        extra = found - allowed
        self.assertFalse(extra, f"new WSL helper files forbidden: {sorted(extra)}")


if __name__ == "__main__":
    unittest.main()
