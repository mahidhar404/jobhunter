#!/usr/bin/env python3
"""write_discovered_jobs must not persist empty JD when the apply URL can be fetched."""
from __future__ import annotations

import json
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

import write_discovered_jobs as wdj  # noqa: E402


class StampFirstTests(unittest.TestCase):
    def test_stamp_first_enabled_truthy_values(self):
        for val in ("1", "true", "YES", " On "):
            with mock.patch.dict(os.environ, {"WRITE_DISCOVERED_STAMP_FIRST": val}):
                self.assertTrue(wdj.stamp_first_enabled())

    def test_stamp_first_enabled_falsy_values(self):
        for val in ("", "0", "false", "no"):
            with mock.patch.dict(os.environ, {"WRITE_DISCOVERED_STAMP_FIRST": val}):
                self.assertFalse(wdj.stamp_first_enabled())

    def test_fetch_skips_playwright_when_stamp_first(self):
        item = {
            "description": "",
            "job_url": "https://acme.applytojob.com/apply/abc/Role",
            "apply_url": "https://acme.applytojob.com/apply/abc/Role",
        }
        with mock.patch.dict(os.environ, {"WRITE_DISCOVERED_STAMP_FIRST": "1"}):
            with mock.patch.object(
                wdj,
                "extract_posting",
                return_value={"description": "Short intro only."},
            ) as extract:
                text = wdj._fetch_description_from_urls(item)
        self.assertEqual(text, "Short intro only.")
        self.assertEqual(extract.call_count, 1)
        self.assertFalse(extract.call_args.kwargs.get("allow_playwright", True))


class ResolveListingDescriptionTests(unittest.TestCase):
    def test_keeps_nonempty_listing_description(self):
        item = {
            "description": (
                "Responsibilities\nBuild pipelines with Spark.\n"
                "Requirements\nFive years of data engineering.\n"
                + ("More detail about the role, stack, and team. " * 40)
            ),
            "job_url": "https://acme.applytojob.com/apply/abc/Role",
        }
        with mock.patch.object(wdj, "extract_posting") as extract:
            text = wdj.resolve_listing_description(item)
        self.assertIn("Spark", text)
        extract.assert_not_called()

    def test_refetches_truncated_intro_only_listing(self):
        item = {
            "description": (
                "NextGen Federal Systems, LLC (NextGen) is seeking a Senior "
                "Statistician to work on our Operational Analysis Support "
                "contract in the 618th Air Operations Center at Scott AFB. "
                "Primary Work Location: Scott AFB IL"
            ),
            "job_url": "https://jobs.lever.co/nextgenfed/7387d176/apply",
            "apply_url": "https://jobs.lever.co/nextgenfed/7387d176/apply",
        }
        full = (
            item["description"]
            + "\n\nPosition Requirements\nExtensive experience in statistical analysis.\n"
            + ("Predictive analysis tools and reports. " * 40)
        )
        with mock.patch.object(
            wdj, "extract_posting", return_value={"description": full}
        ) as extract:
            text = wdj.resolve_listing_description(item)
        self.assertIn("Position Requirements", text)
        self.assertGreater(extract.call_count, 0)

    def test_looks_truncated_intro_without_requirements(self):
        intro = (
            "NextGen Federal Systems, LLC (NextGen) is seeking a Senior "
            "Statistician to work on our Operational Analysis Support "
            "contract in the 618th Air Operations Center at Scott AFB. "
            "Successful candidates will employ modern statistical tools."
        )
        self.assertTrue(wdj.looks_truncated_jd(intro))
        full = intro + "\n\nPosition Requirements\n" + ("Experience with SAS and R. " * 80)
        self.assertFalse(wdj.looks_truncated_jd(full))

    def test_looks_truncated_ignores_inline_mission_requirements(self):
        para = (
            "NextGen is seeking a highly motivated Application/Agentic AI Engineer "
            "to support integration and deployment of agentic AI capabilities using "
            "ReadiChat. Collaborate with operational users, engineers, and program "
            "stakeholders to translate mission requirements into scalable AI-enabled "
            "solutions that improve decision-making, automation, and user interaction."
        )
        intro = (para + " ") * 4  # ~1100 chars, complete sentence, no list heading
        self.assertGreater(len(intro), 900)
        self.assertTrue(wdj.looks_truncated_jd(intro))

    def test_enriches_empty_description_from_apply_url(self):
        item = {
            "description": "",
            "job_url": "https://acme.applytojob.com/apply/abc/Role",
            "apply_url": "https://acme.applytojob.com/apply/abc/Role",
        }
        with mock.patch.object(
            wdj,
            "extract_posting",
            return_value={"description": "Architect data models across SAP."},
        ) as extract:
            text = wdj.resolve_listing_description(item)
        self.assertIn("Architect data models", text)
        self.assertGreaterEqual(extract.call_count, 1)
        kwargs = extract.call_args_list[0]
        self.assertFalse(kwargs.kwargs.get("allow_playwright", True))

    def test_fetches_workday_via_cxs_api(self):
        item = {
            "description": "",
            "job_url": (
                "https://capitalone.wd12.myworkdayjobs.com/Capital_One/job/"
                "New-York-NY/Applied-Researcher-I--AI-Foundations--VLM-_R999796-1"
            ),
        }
        full = (
            "Build trustworthy AI systems at Capital One.\n\n"
            "Requirements\n" + ("Python and deep learning experience. " * 40)
        )
        with mock.patch(
            "backfill_missing_jds.fetch_via_source_api", return_value=full
        ):
            with mock.patch.object(wdj, "extract_posting", return_value=None) as extract:
                text = wdj.resolve_listing_description(item)
        self.assertIn("trustworthy AI systems", text)
        extract.assert_not_called()


class FoldEmptyJdTests(unittest.TestCase):
    def test_fold_fills_empty_winner_jd(self):
        existing = {
            "id": "acme-role",
            "company": "Acme",
            "title": "Data Engineer",
            "job_description": "",
            "apply_url": "https://acme.applytojob.com/apply/abc/Role",
        }
        item = {
            "description": (
                "Responsibilities\nBuild pipelines with Spark.\nRequirements\n"
                + ("Warehouse modeling and ETL experience. " * 50)
            ),
            "job_url": "https://acme.applytojob.com/apply/abc/Role",
        }
        with mock.patch.object(wdj, "write_full_description"), mock.patch.object(
            wdj, "extract_posting"
        ) as extract:
            wdj.fold_discovered_urls(existing, item)
        self.assertIn("Spark", existing.get("job_description") or "")
        extract.assert_not_called()


class PostedDateAndDescriptionHardeningTests(unittest.TestCase):
    def setUp(self):
        self._jd_patch = mock.patch.object(wdj, "write_full_description")
        self._jd_patch.start()
        self.addCleanup(self._jd_patch.stop)
        self._extract_patch = mock.patch.object(wdj, "extract_posting", return_value={})
        self._extract_patch.start()
        self.addCleanup(self._extract_patch.stop)

    def test_nan_date_posted_uses_discovered_fallback(self):
        data = {"jobs": []}
        listing = {
            "company": "Acme",
            "title": "Data Scientist",
            "location": "Remote, US",
            "site": "linkedin",
            "job_url": "https://www.linkedin.com/jobs/view/1",
            "apply_url": "https://www.linkedin.com/jobs/view/1",
            "description": (
                "Responsibilities\nBuild models.\nRequirements\n"
                + ("Three years of ML experience. " * 40)
            ),
            "date_posted": "nan",
            "job_type": "fulltime",
        }
        wdj.ingest_qualified_listings(
            [listing],
            data,
            skip_companies=set(),
            blocked_urls=set(),
            blocked_ids=set(),
            to_block=[],
        )
        job = data["jobs"][0]
        self.assertIsNone(job.get("date_posted"))
        self.assertTrue(job.get("created_at"))
        self.assertEqual(job.get("date_posted_fallback"), job["created_at"][:10])
        self.assertEqual(job.get("date_posted_source"), "discovered_at")
        self.assertIn(job["created_at"][:10], job.get("status_detail") or "")

    def test_nat_and_none_strings_cleaned(self):
        self.assertIsNone(wdj._clean_posted_value("NaT"))
        self.assertIsNone(wdj._clean_posted_value("None"))
        self.assertIsNone(wdj._clean_posted_value(float("nan")))
        self.assertEqual(wdj._clean_posted_value("2026-08-19"), "2026-08-19")

    def test_float_nan_description_does_not_crash(self):
        item = {
            "description": float("nan"),
            "job_url": "https://acme.applytojob.com/apply/abc/Role",
            "apply_url": "https://acme.applytojob.com/apply/abc/Role",
        }
        with mock.patch.object(
            wdj,
            "extract_posting",
            return_value={"description": "Responsibilities\nShip models.\n" + ("x " * 200)},
        ):
            text = wdj.resolve_listing_description(item)
        self.assertIn("Ship models", text)

    def test_contract_job_type_kept_with_c2c_tag(self):
        from datetime import datetime, timezone
        data = {"jobs": []}
        listing = {
            "company": "Acme",
            "title": "Data Scientist",
            "location": "Remote, US",
            "site": "linkedin",
            "job_url": "https://www.linkedin.com/jobs/view/contract-1",
            "apply_url": "https://www.linkedin.com/jobs/view/contract-1",
            "description": "Build models. 3+ years of experience required.",
            "date_posted": datetime.now(timezone.utc).date().isoformat(),
            "job_type": "contract",
        }
        stats = wdj.ingest_qualified_listings(
            [listing],
            data,
            skip_companies=set(),
            blocked_urls=set(),
            blocked_ids=set(),
            to_block=[],
        )
        self.assertEqual(stats["added"], 1)
        self.assertNotIn("contract", stats.get("skipped_filtered") or {})
        job = data["jobs"][0]
        self.assertEqual(job["status"], "discovered")
        self.assertNotIn("deleted_reason", job)
        self.assertTrue(job.get("c2c"))
        self.assertEqual(job.get("job_type"), "contract")


class BlocklistReloadUnderLockTests(unittest.TestCase):
    def test_ingest_rechecks_blocklist_before_mint(self):
        """Hard-delete mid-prep: fresh blocked_urls under lock skips mint."""
        listing = {
            "company": "Acme Corp",
            "title": "ML Engineer",
            "site": "indeed",
            "job_url": "https://www.indeed.com/viewjob?jk=blocked123",
            "apply_url": "https://www.indeed.com/viewjob?jk=blocked123",
            "description": (
                "Build ML systems. Requirements\n" + ("Experience with Python. " * 40)
            ),
            "date_posted": "2026-09-08",
            "job_type": "fulltime",
            "location": "Remote, US",
        }
        data = {"jobs": []}
        # Prep as if URL was not blocked during phase 1.
        prep = {
            "item": listing,
            "company": "Acme Corp",
            "url": listing["job_url"],
            "direct_url": "",
            "apply_url": listing["apply_url"],
            "title": "ML Engineer",
            "location": "Remote, US",
            "full_description": listing["description"],
            "prune_reason": None,
            "enriched": {},
            "date_posted": "2026-09-08",
            "date_posted_fallback": None,
            "work_mode": "remote",
            "wm_fb": "unknown",
            "sal": None,
            "sal_fb": None,
            "inr": None,
            "tags": {"clearance": False, "us_person": False},
        }
        from blocked_urls import block_keys_for_url

        blocked_urls = set(block_keys_for_url(listing["job_url"]))
        stats = wdj._ingest_prepared(
            [prep],
            data,
            blocked_ids=set(),
            blocked_urls=blocked_urls,
            to_block=[],
        )
        self.assertEqual(stats["skipped_blocked"], 1)
        self.assertEqual(stats["added"], 0)
        self.assertEqual(data["jobs"], [])


class LoadQualifiedListingsTests(unittest.TestCase):
    def test_concatenates_multiple_files(self):
        import tempfile

        with tempfile.TemporaryDirectory() as td:
            a = Path(td) / "a.json"
            b = Path(td) / "b.json"
            a.write_text(json.dumps([{"id": 1}, {"id": 2}]))
            b.write_text(json.dumps([{"id": 3}]))
            out = wdj.load_qualified_listings([a, b])
            self.assertEqual([x["id"] for x in out], [1, 2, 3])

    def test_single_file_unchanged(self):
        import tempfile

        with tempfile.TemporaryDirectory() as td:
            a = Path(td) / "a.json"
            a.write_text(json.dumps([{"company": "Acme"}]))
            out = wdj.load_qualified_listings([a])
            self.assertEqual(len(out), 1)
            self.assertEqual(out[0]["company"], "Acme")


class IndexedIdentityMatchTests(unittest.TestCase):
    def test_index_matches_linear_scan_order(self):
        jobs = [
            {
                "id": "url-only",
                "company": "Acme",
                "title": "Engineer",
                "status": "discovered",
                "apply_url": "https://www.linkedin.com/jobs/view/100",
            },
            {
                "id": "pk-match",
                "company": "Beta",
                "title": "Scientist",
                "status": "discovered",
                "apply_url": "https://boards.greenhouse.io/beta/jobs/42",
            },
            {
                "id": "deleted-row",
                "company": "Gamma",
                "title": "Analyst",
                "status": "deleted",
                "apply_url": "https://boards.greenhouse.io/gamma/jobs/99",
            },
        ]
        listing_url = {
            "company": "Acme",
            "title": "Engineer",
            "job_url": "https://www.linkedin.com/jobs/view/100",
        }
        listing_pk = {
            "company": "Beta",
            "title": "Scientist",
            "apply_url": "https://job-boards.greenhouse.io/beta/jobs/42",
        }
        inactive_listing = {
            "company": "Gamma",
            "title": "Analyst",
            "apply_url": "https://job-boards.greenhouse.io/gamma/jobs/99",
        }
        index = wdj._JobIdentityIndex(jobs)
        self.assertIs(wdj.find_existing_match(listing_url, jobs), jobs[0])
        self.assertIs(index.find_existing_match(listing_url), jobs[0])
        self.assertIs(wdj.find_existing_match(listing_pk, jobs), jobs[1])
        self.assertIs(index.find_existing_match(listing_pk), jobs[1])
        self.assertIsNone(wdj.find_existing_match(inactive_listing, jobs))
        self.assertIs(
            wdj.find_inactive_identity_match(inactive_listing, jobs),
            jobs[2],
        )
        self.assertIs(index.find_inactive_identity_match(inactive_listing), jobs[2])

    def test_index_updates_after_upgrade(self):
        stub = {
            "id": "acme-data-scientist",
            "company": "Acme",
            "title": "Data Scientist",
            "source": "recovered",
            "status": "discovered",
        }
        jobs = [stub]
        index = wdj._JobIdentityIndex(jobs)
        listing = {
            "company": "Acme Inc.",
            "title": "Data Scientist",
            "apply_url": "https://boards.greenhouse.io/acme/jobs/1234567",
        }
        self.assertIs(index.find_existing_match(listing), stub)
        stub.update({
            "apply_url": listing["apply_url"],
            "source": "greenhouse",
        })
        index.refresh_job_keys(stub)
        other = {
            "company": "Acme Inc.",
            "title": "Data Scientist",
            "apply_url": "https://job-boards.greenhouse.io/acme/jobs/9999999",
        }
        self.assertIsNone(index.find_existing_match(other))


class BatchPromoteTests(unittest.TestCase):
    def test_batch_promote_calls_promote_slugs_once(self):
        items = [
            {
                "apply_url": "https://boards.greenhouse.io/acme/jobs/1",
                "job_url": "https://jobs.lever.co/acme/11111111-1111-1111-1111-111111111111",
            },
            {
                "apply_url": "https://boards.greenhouse.io/acme/jobs/2",
            },
        ]
        with mock.patch.dict(os.environ, {"JOBHUNTER_ATS_PROMOTE_ON_HIT": "1"}):
            with mock.patch.object(wdj, "promote_slugs", return_value=[]) as promote:
                with mock.patch.object(wdj, "log_promotions") as log:
                    wdj._batch_promote_listings(items)
        promote.assert_called_once()
        pairs = promote.call_args.args[0]
        self.assertEqual(len(pairs), 2)
        log.assert_not_called()

    def test_batch_promote_respects_env_guard(self):
        items = [{"apply_url": "https://boards.greenhouse.io/acme/jobs/1"}]
        with mock.patch.dict(os.environ, {"JOBHUNTER_ATS_PROMOTE_ON_HIT": "0"}):
            with mock.patch.object(wdj, "promote_slugs") as promote:
                wdj._batch_promote_listings(items)
        promote.assert_not_called()


class JobIdSafetyTests(unittest.TestCase):
    def test_job_id_base_caps_pathological_titles(self):
        long_title = "Consultant " + ("digital transformation genai " * 40)
        jid = wdj.job_id_base("Wavestone", long_title)
        self.assertLessEqual(len(jid), wdj.MAX_JOB_ID_LEN)
        self.assertTrue(jid.startswith("wavestone-"))

    def test_write_full_description_swallows_oserror(self):
        with mock.patch.object(wdj.Path, "mkdir", side_effect=OSError(63, "File name too long")):
            # Must not raise — merge batches survive one bad path.
            wdj.write_full_description("x" * 300, "jd text")


class JdQualityStampTests(unittest.TestCase):
    def test_stamp_template_sets_fetch_status(self):
        job = {"id": "w1"}
        kind = wdj.apply_jd_quality_stamp(
            job,
            "{{job.title}} {{savedJobsList.length}} dateApplyBy",
        )
        self.assertEqual(kind, "template")
        self.assertEqual(job["jd_fetch_status"], "template")
        self.assertTrue(job["jd_incomplete"])

    def test_stamp_real_jd_clears_fetch_status(self):
        job = {"id": "w2", "jd_fetch_status": "template"}
        text = (
            "About the role\nBuild ML systems.\n\nRequirements\n"
            + ("Python and Spark experience. " * 40)
        )
        kind = wdj.apply_jd_quality_stamp(job, text)
        self.assertEqual(kind, "ok")
        self.assertFalse(job["jd_incomplete"])
        self.assertNotIn("jd_fetch_status", job)


if __name__ == "__main__":
    unittest.main()
