#!/usr/bin/env python3
"""Gate + stage ordering for last-stage LinkedIn auto enrich."""
from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "dashboard"))

import linkedin_auto_enrich as lae  # noqa: E402
import discovery_streaming as ds  # noqa: E402
import discovery_complete as dc  # noqa: E402


class GateTests(unittest.TestCase):
    def test_enabled_by_default(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("JOBHUNTER_LINKEDIN_AUTO_ENRICH", None)
            self.assertTrue(lae.linkedin_auto_enrich_enabled())

    def test_opt_out(self):
        with mock.patch.dict(os.environ, {"JOBHUNTER_LINKEDIN_AUTO_ENRICH": "0"}):
            self.assertFalse(lae.linkedin_auto_enrich_enabled())

    def _li_job(self, **extra):
        job = {
            "id": "li-1",
            "status": "discovered",
            "source_names": ["linkedin"],
            "apply_url": "https://www.linkedin.com/jobs/view/1",
            "job_description": "x",
            "jd_incomplete": True,
        }
        job.update(extra)
        return job

    def test_gate_requires_pending_stamp(self):
        """Existing Open LinkedIn without pending must not auto-enrich."""
        self.assertFalse(lae.should_auto_enrich_linkedin_job(self._li_job()))
        self.assertTrue(
            lae.should_auto_enrich_linkedin_job(
                self._li_job(linkedin_auto_enrich_pending=True)
            )
        )

    def test_gate_skips_after_attempt_stamp(self):
        self.assertFalse(
            lae.should_auto_enrich_linkedin_job(
                self._li_job(
                    linkedin_auto_enrich_pending=True,
                    linkedin_auto_enrich_at="2026-09-15T00:00:00+00:00",
                )
            )
        )

    def test_gate_skips_deleted(self):
        self.assertFalse(
            lae.should_auto_enrich_linkedin_job(
                self._li_job(
                    linkedin_auto_enrich_pending=True,
                    status="deleted",
                    deleted_reason="not_relevant",
                )
            )
        )

    def test_stamp_on_write_only_when_needed(self):
        incomplete = self._li_job()
        self.assertTrue(lae.should_stamp_pending_on_write(incomplete))
        complete = self._li_job(
            jd_incomplete=False,
            job_description="y" * 800,
            apply_url="https://boards.greenhouse.io/acme/jobs/1",
        )
        # Still LinkedIn-sourced via source_names but apply already ATS + full JD
        with mock.patch.object(lae, "linkedin_missing_jd", return_value=False), \
             mock.patch.object(lae, "linkedin_unresolved_external_url", return_value=False):
            self.assertFalse(lae.should_stamp_pending_on_write(complete))

    def test_no_backfill_without_pending_even_if_incomplete(self):
        open_li = self._li_job()  # no pending — Yogesh handles manually
        self.assertFalse(lae.should_auto_enrich_linkedin_job(open_li))


class StageOrderTests(unittest.TestCase):
    def test_completion_phases_linkedin_enrich_after_prune(self):
        phases = list(dc.COMPLETION_PHASES)
        self.assertIn("linkedin_enrich", phases)
        self.assertLess(phases.index("prune"), phases.index("linkedin_enrich"))
        self.assertLess(
            phases.index("linkedin_enrich"), phases.index("adzuna_enrich")
        )
        self.assertEqual(phases[-1], "adzuna_enrich")

    def test_streaming_steps_order(self):
        job = {
            "id": "li-2",
            "status": "discovered",
            "source_names": ["linkedin"],
            "apply_url": "https://www.linkedin.com/jobs/view/2",
            "jd_incomplete": True,
            "linkedin_auto_enrich_pending": True,
        }
        steps = ds.job_completion_steps(
            job, "linkedin", backfill_enabled=True, resolve_enabled=True,
        )
        self.assertEqual(steps, ["tag", "prune", "linkedin_enrich", "open"])

    def test_pipeline_modules_order(self):
        mods = list(ds.PIPELINE_MODULES)
        self.assertLess(mods.index("prune"), mods.index("linkedin_enrich"))
        self.assertLess(mods.index("linkedin_enrich"), mods.index("adzuna_enrich"))
        self.assertLess(mods.index("adzuna_enrich"), mods.index("open"))


class PollOrderTests(unittest.TestCase):
    def test_poll_enrich_runs_after_prune_not_on_defer(self):
        import poll_batch_pipeline as pbp

        order: list[str] = []

        def fake_resolve(ids):
            order.append("resolve")
            return {"ok": True}

        def fake_spawn(ids):
            order.append("spawn")
            return {"deferred": True, "pid": 1, "n": len(ids)}

        def fake_prune(ids):
            order.append("prune")
            return {"ok": True, "moved": 0}

        def fake_enrich(ids):
            order.append("linkedin_enrich")
            return {"ok": True, "attempted": 0}

        def fake_az(ids):
            order.append("adzuna_enrich")
            return {"ok": True, "attempted": 0}

        with mock.patch.object(pbp, "resolve_apply_urls_for_ids", side_effect=fake_resolve), \
             mock.patch.object(pbp, "spawn_deferred_enrichment", side_effect=fake_spawn), \
             mock.patch.object(pbp, "prune_jobs_for_ids", side_effect=fake_prune), \
             mock.patch.object(pbp, "enrich_linkedin_for_ids", side_effect=fake_enrich), \
             mock.patch.object(pbp, "enrich_adzuna_for_ids", side_effect=fake_az), \
             mock.patch.object(pbp, "backfill_jd_for_ids", return_value={"ok": True}), \
             mock.patch.object(pbp, "tag_jobs_for_ids", return_value={"ok": True}), \
             mock.patch.object(pbp, "poll_batch_pipeline_enabled", return_value=True):
            out = pbp.run_poll_batch_pipeline(["a"], defer_jd=True)
        self.assertEqual(order, ["spawn"])
        self.assertNotIn("linkedin_enrich", order)
        self.assertTrue(out["deferred_enrichment"]["deferred"])

        order.clear()
        with mock.patch.object(pbp, "resolve_apply_urls_for_ids", side_effect=fake_resolve), \
             mock.patch.object(pbp, "prune_jobs_for_ids", side_effect=fake_prune), \
             mock.patch.object(pbp, "enrich_linkedin_for_ids", side_effect=fake_enrich), \
             mock.patch.object(pbp, "enrich_adzuna_for_ids", side_effect=fake_az), \
             mock.patch.object(pbp, "backfill_jd_for_ids", return_value={"ok": True}), \
             mock.patch.object(pbp, "tag_jobs_for_ids", return_value={"ok": True}), \
             mock.patch.object(pbp, "poll_batch_pipeline_enabled", return_value=True):
            pbp.run_poll_batch_pipeline(
                ["a"],
                defer_jd=False,
                do_resolve=False,
                do_jd=False,
                do_tag=False,
            )
        self.assertEqual(order, ["prune", "linkedin_enrich", "adzuna_enrich"])
        self.assertLess(order.index("prune"), order.index("linkedin_enrich"))

    def test_enrich_linkedin_ids_newest_first_and_counts_closed_posting(self) -> None:
        jobs = [
            {
                "id": "old-li",
                "status": "discovered",
                "site": "linkedin",
                "apply_url": "https://www.linkedin.com/jobs/view/111111/",
                "created_at": "2026-08-01T00:00:00+00:00",
                lae.PENDING_KEY: True,
            },
            {
                "id": "new-li",
                "status": "discovered",
                "site": "linkedin",
                "apply_url": "https://www.linkedin.com/jobs/view/222222/",
                "created_at": "2026-11-27T00:00:00+00:00",
                lae.PENDING_KEY: True,
            },
        ]
        seen: list[str] = []

        def fake_once(jid: str) -> dict:
            seen.append(jid)
            if jid == "new-li":
                return {"ok": True, "pruned": True, "deleted_reason": "closed_posting"}
            return {"ok": True}

        with mock.patch.object(lae, "_jobs_for_ids", return_value=jobs), \
             mock.patch.object(lae, "enrich_linkedin_job_once", side_effect=fake_once), \
             mock.patch.object(lae, "linkedin_auto_enrich_enabled", return_value=True):
            summary = lae.enrich_linkedin_ids(["old-li", "new-li"])

        self.assertEqual(seen, ["new-li", "old-li"])
        self.assertEqual(summary["pruned_closed_posting"], 1)
        self.assertEqual(summary["enriched"], 1)


if __name__ == "__main__":
    unittest.main()
