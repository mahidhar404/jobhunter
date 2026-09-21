#!/usr/bin/env python3
"""Unit tests for root-visible / archive Desktop resume helpers."""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from sync_resumes_to_mac_desktop import (  # noqa: E402
    ROOT_DESKTOP_STATUSES,
    archive_non_applied_local,
    desktop_resume_stem,
    job_belongs_at_root,
    job_is_applied,
    promote_archived_to_root_local,
)


class RootStatusMappingTests(unittest.TestCase):
    def test_root_statuses_match_ui_buckets(self) -> None:
        # In Progress (progress) + Stuck + Applied
        expected = {
            "tailoring",
            "navigating",
            "filling",
            "resuming",
            "resume_ready",
            "stuck",
            "blocked_captcha",
            "applied",
        }
        self.assertEqual(set(ROOT_DESKTOP_STATUSES), expected)

    def test_belongs_at_root_matrix(self) -> None:
        for st in ROOT_DESKTOP_STATUSES:
            self.assertTrue(job_belongs_at_root({"status": st}), st)
        for st in (
            "discovered",
            "ready_for_review",
            "cancelled",
            "deleted",
            "skipped_manual",
            "",
        ):
            self.assertFalse(job_belongs_at_root({"status": st}), st)

    def test_job_is_applied_only_applied(self) -> None:
        self.assertTrue(job_is_applied({"status": "applied"}))
        self.assertFalse(job_is_applied({"status": "resume_ready"}))
        self.assertFalse(job_is_applied({"status": "stuck"}))


class ArchiveNonAppliedTests(unittest.TestCase):
    def test_root_allow_stays_non_allow_archives_with_paired_tex(self) -> None:
        with tempfile.TemporaryDirectory(prefix="jh_archive_ut_") as td:
            root = Path(td)
            latex = root / "latex"
            latex.mkdir()
            keep = "Acme (Engineer 2026-09-01).pdf"
            other = "OtherCo (Role 2026-08-01).pdf"
            (root / keep).write_bytes(b"%PDF-keep")
            (root / other).write_bytes(b"%PDF-other")
            (latex / "Acme (Engineer 2026-09-01).tex").write_text(
                "% keep tex", encoding="utf-8"
            )
            (latex / "OtherCo (Role 2026-08-01).tex").write_text(
                "% other tex", encoding="utf-8"
            )
            (latex / "Orphan (Role 2026-07-01).tex").write_text(
                "% orphan", encoding="utf-8"
            )

            stats = archive_non_applied_local(root, {keep})
            self.assertEqual(stats["moved_pdf"], 1)
            self.assertGreaterEqual(stats["moved_tex"], 2)
            self.assertTrue((root / keep).is_file())
            self.assertFalse((root / other).exists())
            self.assertTrue((root / "archive" / other).is_file())
            self.assertTrue(
                (root / "archive" / "latex" / "OtherCo (Role 2026-08-01).tex").is_file()
            )
            self.assertTrue(
                (latex / "Acme (Engineer 2026-09-01).tex").is_file()
            )
            self.assertTrue(
                (root / "archive" / "latex" / "Orphan (Role 2026-07-01).tex").is_file()
            )
            self.assertEqual(stats["root_pdf_after"], 1)

    def test_desktop_stem_pairs_with_allow_name(self) -> None:
        stem = desktop_resume_stem("Acme", "Engineer", "2026-09-01", "acme-engineer")
        self.assertEqual(stem, "Acme (Engineer 2026-09-01)")
        allow = {f"{stem}.pdf"}
        with tempfile.TemporaryDirectory(prefix="jh_archive_ut2_") as td:
            root = Path(td)
            (root / f"{stem}.pdf").write_bytes(b"x")
            (root / "noise.pdf").write_bytes(b"y")
            stats = archive_non_applied_local(root, allow)
            self.assertEqual(stats["moved_pdf"], 1)
            self.assertTrue((root / f"{stem}.pdf").is_file())
            self.assertTrue((root / "archive" / "noise.pdf").is_file())

    def test_promote_archived_resume_ready_to_root(self) -> None:
        with tempfile.TemporaryDirectory(prefix="jh_promote_ut_") as td:
            root = Path(td)
            archive = root / "archive"
            archive_latex = archive / "latex"
            latex = root / "latex"
            archive_latex.mkdir(parents=True)
            latex.mkdir()
            name = "jellyfish (Senior Analytics Engineer 2026-09-10).pdf"
            tex = "jellyfish (Senior Analytics Engineer 2026-09-10).tex"
            (archive / name).write_bytes(b"%PDF-jelly")
            (archive_latex / tex).write_text("% jelly", encoding="utf-8")
            # Unrelated archived stays put
            (archive / "OldCo (Role 2026-01-01).pdf").write_bytes(b"%PDF-old")

            stats = promote_archived_to_root_local(root, {name})
            self.assertEqual(stats["moved_pdf"], 1)
            self.assertEqual(stats["moved_tex"], 1)
            self.assertTrue((root / name).is_file())
            self.assertTrue((latex / tex).is_file())
            self.assertFalse((archive / name).exists())
            self.assertTrue((archive / "OldCo (Role 2026-01-01).pdf").is_file())
            self.assertEqual(stats["root_pdf_after"], 1)


if __name__ == "__main__":
    unittest.main()
