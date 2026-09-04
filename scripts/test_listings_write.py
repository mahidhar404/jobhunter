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
    def test_writes_utf8_file(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "listings" / "2026-09-03-qualified-x.json"
            lw.write_listing_text(path, "[]\n")
            self.assertEqual(path.read_text(encoding="utf-8"), "[]\n")

    def test_root_run_chowns_to_jobhunter_owner(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "out.json"
            with mock.patch.object(lw.os, "getuid", return_value=0), mock.patch.object(
                lw.os, "chown"
            ) as chown, mock.patch.object(
                lw.pwd, "getpwnam", return_value=mock.Mock(pw_uid=1000, pw_gid=1000)
            ), mock.patch.dict(os.environ, {"JOBHUNTER_OWNER": "yoges"}, clear=False):
                lw.write_listing_text(path, "{}")
            chown.assert_called_once_with(path, 1000, 1000)


if __name__ == "__main__":
    unittest.main()
