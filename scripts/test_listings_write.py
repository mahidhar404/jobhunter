#!/usr/bin/env python3
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import listings_write as lw  # noqa: E402


class ListingsWriteTests(unittest.TestCase):
    def test_module_has_no_top_level_pwd(self) -> None:
        src = Path(lw.__file__).read_text(encoding="utf-8")
        self.assertNotRegex(src, r"(?m)^import pwd\s*$")

    def test_writes_utf8_file(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "listings" / "2026-09-03-qualified-x.json"
            lw.write_listing_text(path, "[]\n")
            self.assertEqual(path.read_text(encoding="utf-8"), "[]\n")

    def test_accepts_encoding_kwarg_without_typeerror(self) -> None:
        """ATS/feeds still pass encoding= after the Windows pwd-fix dropped it."""
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "board_outcomes.json"
            lw.write_listing_text(
                path,
                '{"greenhouse:acme": "unchanged"}\n',
                encoding="utf-8",
            )
            self.assertEqual(
                path.read_text(encoding="utf-8"),
                '{"greenhouse:acme": "unchanged"}\n',
            )
        # Unknown kwargs must not crash Windows callers either.
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "extra.json"
            lw.write_listing_text(path, "{}\n", encoding="utf-8", newline="\n")
            self.assertEqual(path.read_text(encoding="utf-8"), "{}\n")

    @unittest.skipIf(os.name == "nt", "posix chown path; Windows covered by test_windows_skips_chown")
    def test_root_run_chowns_to_jobhunter_owner(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "out.json"
            fake_pwd = mock.Mock()
            fake_pwd.getpwnam.return_value = mock.Mock(pw_uid=1000, pw_gid=1000)
            with mock.patch.object(lw.os, "name", "posix"), mock.patch.object(
                lw.os, "getuid", create=True, return_value=0
            ), mock.patch.object(lw.os, "chown", create=True) as chown, mock.patch.dict(
                sys.modules, {"pwd": fake_pwd}
            ), mock.patch.dict(os.environ, {"JOBHUNTER_OWNER": "yoges"}, clear=False):
                lw.write_listing_text(path, "{}")
            chown.assert_called_once_with(path, 1000, 1000)

    def test_windows_skips_chown(self) -> None:
        with mock.patch("listings_write.os") as mos:
            mos.name = "nt"
            self.assertIsNone(lw._owner_ids_for_elevated_run())
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "out.json"
            with mock.patch.object(lw, "_owner_ids_for_elevated_run", return_value=None), mock.patch.object(
                lw.os, "chown", create=True
            ) as chown:
                lw.write_listing_text(path, "{}")
            chown.assert_not_called()
            self.assertEqual(path.read_text(encoding="utf-8"), "{}")


if __name__ == "__main__":
    unittest.main()
