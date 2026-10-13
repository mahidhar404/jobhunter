#!/usr/bin/env python3
"""Tests for continuous-poll per-batch pipeline helpers."""
from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import poll_batch_pipeline as pbp  # noqa: E402


class ParseAddedIdsTests(unittest.TestCase):
    def test_parse_added_job_ids(self):
        text = "added: 2\nadded_id: acme-ml-abc\nadded_id: beta-de-xyz\nskipped: 1\n"
        self.assertEqual(
            pbp.parse_added_job_ids(text),
            ["acme-ml-abc", "beta-de-xyz"],
        )

    def test_parse_empty(self):
        self.assertEqual(pbp.parse_added_job_ids(""), [])
        self.assertEqual(pbp.parse_added_job_ids(None), [])

    def test_pipeline_noop_without_ids(self):
        out = pbp.run_poll_batch_pipeline([])
        self.assertEqual(out.get("n"), 0)


class DeferJdTests(unittest.TestCase):
    def test_poll_jd_defer_default_on(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            os.environ.pop("JOBHUNTER_POLL_DEFER_JD", None)
            self.assertTrue(pbp.poll_jd_defer_enabled())

    def test_poll_jd_defer_opt_out(self):
        with mock.patch.dict(os.environ, {"JOBHUNTER_POLL_DEFER_JD": "0"}):
            self.assertFalse(pbp.poll_jd_defer_enabled())

    def test_run_pipeline_defers_jd_tag_prune(self):
        spawned: list[list[str]] = []
        call_order: list[str] = []

        def fake_spawn(ids):
            call_order.append("spawn")
            spawned.append(list(ids))
            return {"deferred": True, "pid": 999, "n": len(ids)}

        def fake_resolve(ids):
            call_order.append("resolve")
            return {"ok": True, "resolved": 1}

        with mock.patch.object(pbp, "spawn_deferred_enrichment", side_effect=fake_spawn), \
             mock.patch.object(pbp, "resolve_apply_urls_for_ids", side_effect=fake_resolve) as resolve, \
             mock.patch.object(pbp, "backfill_jd_for_ids") as jd, \
             mock.patch.object(pbp, "tag_jobs_for_ids") as tag, \
             mock.patch.object(pbp, "prune_jobs_for_ids") as prune, \
             mock.patch.object(pbp, "poll_batch_pipeline_enabled", return_value=True):
            out = pbp.run_poll_batch_pipeline(["a", "b"], defer_jd=True)
        self.assertTrue(out["deferred_enrichment"]["deferred"])
        self.assertEqual(spawned, [["a", "b"]])
        self.assertEqual(call_order, ["spawn"])
        resolve.assert_not_called()
        jd.assert_not_called()
        tag.assert_not_called()
        prune.assert_not_called()

    def test_sync_pipeline_does_not_resolve_before_jd(self):
        call_order: list[str] = []

        def fake_resolve(ids):
            call_order.append("resolve")
            return {"ok": True, "resolved": 1}

        def fake_jd(ids, **kwargs):
            call_order.append("jd")
            return {"ok": True, "attempted": 1, "filled": 1}

        with mock.patch.object(pbp, "resolve_apply_urls_for_ids", side_effect=fake_resolve), \
             mock.patch.object(pbp, "backfill_jd_for_ids", side_effect=fake_jd), \
             mock.patch.object(pbp, "tag_jobs_for_ids", return_value={"ok": True}), \
             mock.patch.object(pbp, "prune_jobs_for_ids", return_value={"ok": True}), \
             mock.patch.object(pbp, "poll_batch_pipeline_enabled", return_value=True):
            out = pbp.run_poll_batch_pipeline(["x"], defer_jd=False)
        self.assertEqual(call_order, ["jd"])
        self.assertEqual(out.get("resolve", {}).get("reason"), "drip")

    def test_spawn_deferred_enrichment_uses_subprocess(self):
        with mock.patch("poll_batch_pipeline.subprocess.Popen") as popen, \
             mock.patch("poll_batch_pipeline.open", mock.mock_open()) as mopen:
            popen.return_value.pid = 4242
            out = pbp.spawn_deferred_enrichment(["job-1"])
        self.assertTrue(out["deferred"])
        self.assertEqual(out["pid"], 4242)
        cmd = popen.call_args[0][0]
        self.assertIn("--enrichment-only", cmd)
        self.assertIn("job-1", cmd)
        kw = popen.call_args[1]
        self.assertTrue(kw.get("start_new_session"))
        if os.name == "nt":
            self.assertTrue(int(kw.get("creationflags") or 0) & 0x08000000)
        mopen.return_value.close.assert_called_once()
        mopen.assert_called_once()


if __name__ == "__main__":
    unittest.main()
