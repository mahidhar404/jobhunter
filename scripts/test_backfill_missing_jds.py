#!/usr/bin/env python3
"""Backfill skip policy: recovered stubs, Workday/iCIMS, LinkedIn Easy Apply."""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

import backfill_missing_jds as bf  # noqa: E402


class BackfillReportTests(unittest.TestCase):
    def test_subprocess_timeout_budget_caps_at_180(self):
        self.assertEqual(bf.backfill_subprocess_timeout_s(5), 180.0)
        self.assertEqual(bf.backfill_subprocess_timeout_s(1), 65.0)

    def test_write_worker_outcome_merges_progress(self):
        with mock.patch.object(bf, "REPORT_PATH", Path("/tmp/jh-test-backfill-report.json")):
            bf.REPORT_PATH.unlink(missing_ok=True)
            bf.write_backfill_worker_outcome(
                batch_status="timeout",
                limit=5,
                stdout=(
                    "[12:00:01] progress: 2/5 filled=1 failed=1 "
                    "skipped=603 remaining=2565 detail=x\n"
                ),
                error="timed out",
            )
            data = json.loads(bf.REPORT_PATH.read_text(encoding="utf-8"))
            self.assertEqual(data["batch_status"], "timeout")
            self.assertEqual(data["filled"], 1)
            self.assertEqual(data["jobs_done"], 2)
            bf.REPORT_PATH.unlink(missing_ok=True)


class NeedsJdTests(unittest.TestCase):
    def test_recovered_without_url_is_skip_not_target(self):
        job = {"id": "stub-1", "source": "recovered", "job_description": ""}
        self.assertEqual(bf.skip_reason(job), "recovered-no-url")

    def test_workday_fetches_via_cxs_api(self):
        job = {
            "id": "wd-1",
            "source": "linkedin",
            "job_description": "",
            "apply_url": (
                "https://capitalone.wd12.myworkdayjobs.com/Capital_One/job/"
                "New-York-NY/Applied-Researcher-I--AI-Foundations--VLM-_R999796-1"
            ),
        }
        self.assertIsNone(bf.skip_reason(job))
        sample = {
            "jobPostingInfo": {
                "title": "Applied Researcher I",
                "jobDescription": "<p>" + ("Build trustworthy AI systems. " * 40) + "</p>",
                "location": "New York, NY",
            },
            "hiringOrganization": {"name": "Capital One"},
        }

        def fake_json(url, *args, **kwargs):
            self.assertIn("/wday/cxs/capitalone/Capital_One/job/", url)
            self.assertIn("Applied-Researcher-I--AI-Foundations--VLM-_R999796-1", url)
            return sample

        with mock.patch("extract_job_posting.fetch_json", side_effect=fake_json):
            text, method = bf.fetch_description_for_job(job)
        self.assertEqual(method, "api")
        self.assertIn("trustworthy AI systems", text)

    def test_icims_skip(self):
        job = {
            "id": "ic-1",
            "job_description": "",
            "apply_url": "https://acme.icims.com/jobs/123",
        }
        self.assertEqual(bf.skip_reason(job), "icims")

    def test_indeed_only_url_skips_before_fetch(self):
        job = {
            "id": "in-1",
            "job_description": "",
            "apply_url": "https://in.indeed.com/viewjob?jk=c7a888dc4855da7a",
        }
        self.assertEqual(bf.skip_reason(job), "indeed")
        self.assertEqual(bf._url_hard_skip_reason(job["apply_url"]), "indeed")

    def test_linkedin_only_allows_authenticated_fetch(self):
        job = {
            "id": "li-1",
            "job_description": "",
            "apply_url": "https://www.linkedin.com/jobs/view/123",
        }
        self.assertIsNone(bf.skip_reason(job))

    def test_workday_blocked_falls_back_to_linkedin(self):
        li_url = "https://www.linkedin.com/jobs/view/4452248501"
        job = {
            "id": "wd-li-1",
            "source": "linkedin",
            "job_description": "",
            "apply_url": "https://capitalone.wd12.myworkdayjobs.com/Capital_One/job/NY/Role_1",
            "job_url": li_url,
        }
        long_jd = "Own dbt models and Looker explores for diagnostics. " * 12
        with mock.patch.object(bf, "fetch_via_source_api", return_value=""):
            with mock.patch.object(bf, "extract_posting", return_value=None) as ex:
                with mock.patch.object(bf, "fetch_html", return_value="<html>blocked</html>"):
                    with mock.patch(
                        "linkedin_resolve_apply.fetch_linkedin_jd",
                        return_value=(long_jd, "linkedin_http"),
                    ):
                        text, method = bf.fetch_description_for_job(job, retry_on_block=False)
        self.assertEqual(method, "linkedin_http")
        self.assertIn("dbt models", text)
        self.assertFalse(ex.called)

    def test_linkedin_listing_skips_ats_extract_when_jd_present(self):
        """LinkedIn source + listing URL: do not crawl amazon.jobs if LinkedIn JD works."""
        li_url = "https://www.linkedin.com/jobs/view/4452248501"
        job = {
            "id": "amz-li-1",
            "source": "linkedin",
            "job_description": "",
            "apply_url": li_url,
            "job_url": li_url,
        }
        long_jd = "Applied Scientist for Amazon Stores Finance Science. " * 16
        with mock.patch.object(bf, "fetch_via_source_api", return_value="") as api:
            with mock.patch.object(bf, "extract_posting") as ex:
                with mock.patch(
                    "linkedin_resolve_apply.fetch_linkedin_jd",
                    return_value=(long_jd, "linkedin_cdp"),
                ):
                    text, method = bf.fetch_description_for_job(job, retry_on_block=False)
        self.assertEqual(method, "linkedin_cdp")
        self.assertIn("Stores Finance", text)
        ex.assert_not_called()
        api.assert_not_called()

    def test_linkedin_in_alts_does_not_skip_ats_apply(self):
        job = {
            "id": "ats-1",
            "job_description": "",
            "apply_url": "https://boards.greenhouse.io/acme/jobs/1",
            "alternate_urls": [
                "https://www.adzuna.com/land/ad/1",
                "https://www.linkedin.com/jobs/view/999",
            ],
        }
        self.assertIsNone(bf.skip_reason(job))

    def test_adzuna_shell_skips_playwright_pass(self):
        job = {
            "id": "adz-1",
            "source": "adzuna",
            "job_description": "x" * 100,
            "apply_url": "https://www.adzuna.com/land/ad/123",
            "job_url": "https://www.adzuna.com/land/ad/123",
        }
        land_html = (
            "<html><body><h1>Redirecting</h1>"
            "<script>window.location.replace("
            "'https://click.appcast.io/t/abc');</script></body></html>"
        )
        with mock.patch.object(bf, "fetch_via_source_api", return_value=""):
            with mock.patch.object(bf, "extract_posting", return_value=None) as ex:
                with mock.patch.object(bf, "fetch_html", return_value=land_html):
                    text, method = bf.fetch_description_for_job(
                        job, retry_on_block=False
                    )
        self.assertEqual(text, "")
        self.assertIn(method, ("none", "skip:challenge", "skip:blocked"))
        self.assertTrue(ex.called)
        for call in ex.call_args_list:
            self.assertFalse(call.kwargs.get("allow_playwright", True))

    def test_jazzhr_fetch_uses_html_not_only_ldjson(self):
        job = {
            "id": "zea-1",
            "source": "jazzhr",
            "job_description": "",
            "apply_url": "https://acme.applytojob.com/apply/abc/Role",
        }
        with mock.patch.object(bf, "fetch_via_source_api", return_value=""):
            with mock.patch.object(
                bf,
                "extract_posting",
                return_value={"description": "Architect data models across SAP. " * 8},
            ):
                text, method = bf.fetch_description_for_job(job)
        self.assertGreater(len(text), 80)
        self.assertEqual(method, "extract")

    def test_needs_jd_when_stored_text_is_truncated_intro(self):
        job = {
            "id": "nextgenfed-senior-statistician",
            "source": "lever",
            "job_description": (
                "NextGen Federal Systems, LLC (NextGen) is seeking a Senior "
                "Statistician to work on our Operational Analysis Support "
                "contract in the 618th Air Operations Center at Scott AFB. "
                "Primary Work Location: Scott AFB IL"
            ),
            "apply_url": "https://jobs.lever.co/nextgenfed/7387d176/apply",
        }
        with mock.patch.object(bf, "stored_jd_text", return_value=job["job_description"]):
            self.assertTrue(bf.needs_jd(job))

    def test_is_upgrade_requires_longer_full_posting(self):
        old = "NextGen blurb at Scott AFB. " * 15
        new = old + "\n\nPosition Requirements\n" + ("SAS and R experience. " * 40)
        self.assertTrue(bf.is_upgrade(old, new))
        self.assertFalse(bf.is_upgrade(old, old))

    def test_is_upgrade_rejects_ibegin_spa_template_garbage(self):
        garbage = (
            ": {{job.dateApplyBy}}x{{(4 newIndex) + 1}} "
            "{{4 (newIndex + 1) > savedJobsList.length ? savedJobsList.length "
            ": 4 * (newIndex + 1)}} {{savedJobsList.length}}"
        )
        self.assertGreaterEqual(len(garbage), bf.MIN_USEFUL_CHARS)
        self.assertFalse(bf.is_upgrade("", garbage))
        para = (
            "About the role\nDesign production LLM applications.\n\n"
            "Requirements\n"
            + ("Experience with Python and RAG pipelines. " * 40)
        )
        self.assertTrue(bf.is_upgrade("", para))

    def test_workable_source_api_includes_requirements(self):
        job = {
            "id": "techop-1",
            "source": "workable",
            "job_description": "We are seeking a data analyst. " * 8,
            "apply_url": "https://apply.workable.com/j/C636EB0415/apply",
        }
        listing = {
            "url": "https://techop-solutions-international.workable.com/jobs/6017186",
        }
        detail = {
            "description": "<p>We are seeking a data analyst for CBP.</p>",
            "requirements": "<h2>Requirements</h2><p>" + ("SQL and process mapping. " * 40) + "</p>",
            "benefits": "",
        }

        def fake_json(url, *args, **kwargs):
            if "www.workable.com/api/jobs/" in url:
                return listing
            if "api/v2/accounts/" in url:
                return detail
            return None

        with mock.patch.object(bf, "fetch_json", side_effect=fake_json):
            text, method = bf.fetch_description_for_job(job)
        self.assertEqual(method, "api")
        self.assertIn("SQL and process mapping", text)
        self.assertFalse(bf.looks_truncated_jd(text))

    def test_workable_ignores_apply_subdomain_as_slug(self):
        url = "https://apply.workable.com/j/C636EB0415/apply"
        self.assertIsNone(bf.WORKABLE_HOST_RE.search(url))
        listing_url = "https://techop-solutions-international.workable.com/jobs/6017186"
        self.assertEqual(
            bf.WORKABLE_HOST_RE.search(listing_url).group(1),
            "techop-solutions-international",
        )

    def test_lever_closed_posting_is_skip_not_fail(self):
        job = {
            "id": "zoox-1",
            "source": "lever",
            "job_description": "Zoox mapping intro. " * 20,
            "apply_url": "https://jobs.lever.co/zoox/fd97675c-3483-42c6-826f-12fbb96ccafc/apply",
            "job_url": "https://jobs.lever.co/zoox/fd97675c-3483-42c6-826f-12fbb96ccafc",
        }
        with mock.patch.object(bf, "fetch_json", return_value=None):
            with mock.patch.object(bf, "http_status", return_value=404):
                text, method = bf.fetch_description_for_job(job)
        self.assertEqual(text, "")
        self.assertEqual(method, "skip:closed")

    def test_fetch_urls_prefer_posting_over_apply(self):
        apply = "https://jobs.lever.co/nextgenfed/335cfd8f-003b-4051-ba96-bce990df5e80/apply"
        posting = "https://jobs.lever.co/nextgenfed/335cfd8f-003b-4051-ba96-bce990df5e80"
        job = {"apply_url": apply, "job_url": posting}
        urls = bf.jd_fetch_urls_for_job(job)
        self.assertEqual(urls[0], posting)
        self.assertIn(apply, urls)

    def test_greenhouse_source_api_from_apply_url(self):
        job = {
            "id": "gh-1",
            "source": "greenhouse",
            "job_description": "",
            "apply_url": "https://boards.greenhouse.io/acme/jobs/12345/apply",
        }
        detail = {
            "company_name": "Acme",
            "title": "Data Engineer",
            "location": {"name": "Remote"},
            "content": "<h2>Requirements</h2><p>" + ("Spark and Python. " * 40) + "</p>",
        }
        with mock.patch("extract_job_posting.fetch_json", return_value=detail):
            with mock.patch.object(bf, "extract_posting") as extract:
                text, method = bf.fetch_description_for_job(job)
        self.assertEqual(method, "api")
        self.assertIn("Spark and Python", text)
        extract.assert_not_called()

    def test_extract_is_called_with_posting_url_not_only_apply(self):
        apply = "https://jobs.lever.co/acme/aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee/apply"
        posting = "https://jobs.lever.co/acme/aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"
        job = {
            "id": "acme-ml",
            "source": "builtin",
            "job_description": "",
            "apply_url": apply,
        }
        seen: list[str] = []

        def fake_extract(url, *, allow_playwright=True):
            seen.append((url, allow_playwright))
            if url == posting and not allow_playwright:
                return {"description": "Requirements\n" + ("Ship models. " * 40)}
            return None

        with mock.patch.object(bf, "fetch_via_source_api", return_value=""):
            with mock.patch.object(bf, "http_status", return_value=200):
                with mock.patch.object(bf, "extract_posting", side_effect=fake_extract):
                    text, method = bf.fetch_description_for_job(job)
        self.assertEqual(method, "extract")
        self.assertIn((posting, False), seen)
        self.assertGreater(len(text), 80)

    def test_preview_needs_disk_sync_ignores_normal_clip(self):
        disk = "Position Requirements\n" + ("Build models with Python and SQL. " * 80)
        clip = disk[:500] + " … [full text in resumes/<id>/jd_full.txt]"
        self.assertFalse(bf.preview_needs_disk_sync(clip, disk))
        intro = "NextGen is seeking a Senior Statistician at Scott AFB. " * 8
        self.assertTrue(bf.preview_needs_disk_sync(intro, disk))

    def test_apply_jd_fields_restamps_and_prunes_clearance(self):
        job = {
            "id": "clear-1",
            "status": "discovered",
            "company": "Acme",
            "title": "Data Engineer",
            "location": "Remote, US",
            "apply_url": "https://jobs.lever.co/acme/abc",
            "job_description": "Short intro only.",
        }
        full = (
            "We are hiring a Data Engineer.\n"
            "Requirements: Active Top Secret clearance required. "
            "Build pipelines in Python and SQL. " * 5
        )
        reason = bf.apply_jd_fields(job, full)
        self.assertEqual(reason, "clearance_or_intel")
        self.assertTrue(job["clearance"])
        self.assertEqual(job["status"], "deleted")
        self.assertEqual(job["deleted_reason"], "clearance_or_intel")
        self.assertIn("Pruned after JD backfill", job["status_detail"])

    def test_apply_jd_fields_stamps_without_pruning_clean_jd(self):
        job = {
            "id": "ok-1",
            "status": "discovered",
            "company": "Acme",
            "title": "ML Engineer",
            "location": "Remote, US",
            "apply_url": "https://boards.greenhouse.io/acme/jobs/1",
            "job_description": "",
        }
        full = (
            "Remote ML Engineer role.\n"
            "Requirements: 3+ years experience with Python and PyTorch. "
            "Build and ship models. " * 8
        )
        reason = bf.apply_jd_fields(job, full)
        self.assertIsNone(reason)
        self.assertEqual(job["status"], "discovered")
        self.assertEqual(job["work_mode"], "remote")
        self.assertEqual(job["min_yoe"], 3)
        self.assertFalse(job["clearance"])
        self.assertFalse(job["us_person"])

    def test_maybe_prune_skips_non_discovered(self):
        job = {
            "id": "inprog",
            "status": "in_progress",
            "title": "Data Scientist",
            "location": "Remote, US",
        }
        full = "Requires US citizenship and active TS/SCI clearance. " * 5
        self.assertIsNone(bf.maybe_prune_discovered_job(job, full))
        self.assertEqual(job["status"], "in_progress")


class JdQualityStampTests(unittest.TestCase):
    def test_stamp_template_uses_existing_fields(self):
        job = {"id": "t1", "status": "discovered", "jd_incomplete": True}
        bf.stamp_jd_quality(job, "template")
        self.assertEqual(job["jd_fetch_status"], "template")
        self.assertEqual(job["jd_fetch_reason"], "jd_fetch_template")
        self.assertIn("template", job["jd_fetch_message"].lower())
        self.assertTrue(job["jd_incomplete"])

    def test_stamp_fetch_failed_uses_existing_fields(self):
        job = {"id": "f1", "status": "discovered"}
        bf.stamp_jd_quality(job, "fetch_failed")
        self.assertEqual(job["jd_fetch_status"], "fetch_failed")
        self.assertEqual(job["jd_fetch_reason"], "jd_fetch_failed")
        self.assertTrue(job["jd_incomplete"])

    def test_stamp_incomplete_clears_fetch_status(self):
        job = {
            "id": "i1",
            "status": "discovered",
            "jd_fetch_status": "fetch_failed",
            "jd_fetch_reason": "jd_fetch_failed",
        }
        bf.stamp_jd_quality(job, "incomplete")
        self.assertNotIn("jd_fetch_status", job)
        self.assertTrue(job["jd_incomplete"])

    def test_fetch_record_stamps_template(self):
        job = {
            "id": "tpl-1",
            "source": "greenhouse",
            "job_description": "",
            "apply_url": "https://boards.greenhouse.io/acme/jobs/1",
        }
        with mock.patch.object(
            bf,
            "fetch_description_for_job",
            return_value=("", "skip:template"),
        ):
            out = bf.fetch_jd_for_job_record(job, force=True)
        self.assertFalse(out["ok"])
        self.assertEqual(out["reason"], "template")
        self.assertEqual(out.get("stamp_quality"), "template")

    def test_fetch_record_stamps_fetch_failed_on_empty(self):
        job = {
            "id": "nf-1",
            "source": "ashby",
            "job_description": "",
            "apply_url": "https://jobs.ashbyhq.com/acme/abc",
        }
        with mock.patch.object(
            bf,
            "fetch_description_for_job",
            return_value=("", "none"),
        ):
            out = bf.fetch_jd_for_job_record(job, force=True)
        self.assertFalse(out["ok"])
        self.assertEqual(out["reason"], "fetch_failed")
        self.assertEqual(out.get("stamp_quality"), "fetch_failed")


class IterBackfillCandidatesTests(unittest.TestCase):
    def test_limit_two_sqlite_stream_skips_full_read(self):
        import sqlite3

        import jobs_db
        import jobs_lock

        conn = sqlite3.connect(":memory:")
        conn.execute(
            """
            CREATE TABLE jobs (
                id TEXT PRIMARY KEY,
                source TEXT,
                title TEXT,
                location TEXT,
                apply_url TEXT,
                job_url TEXT,
                payload_json TEXT NOT NULL
            )
            """
        )
        full_jd = (
            "Requirements:\n- Python\n- SQL\n\n"
            "Responsibilities:\n- Ship models\n\n"
            + ("We build data products. " * 80)
        )
        inserts = [
            (
                "complete-1",
                "https://boards.greenhouse.io/acme/jobs/99",
                {"job_description": full_jd},
            ),
            (
                "icims-1",
                "https://acme.icims.com/jobs/1",
                {"job_description": ""},
            ),
            (
                "job-b",
                "https://boards.greenhouse.io/acme/jobs/2",
                {"job_description": "x" * 40},
            ),
            (
                "acme-nextgenfed-9",
                "https://boards.greenhouse.io/acme/jobs/3",
                {"job_description": ""},
            ),
            (
                "job-a",
                "https://boards.greenhouse.io/acme/jobs/4",
                {"job_description": ""},
            ),
        ]
        for jid, apply_url, payload in inserts:
            conn.execute(
                "INSERT INTO jobs (id, source, title, location, apply_url, "
                "job_url, payload_json) VALUES (?, 'gh', 'Role', 'Remote', ?,"
                " NULL, ?)",
                (jid, apply_url, json.dumps(payload)),
            )
        conn.commit()

        with mock.patch.object(bf, "use_jobs_db", return_value=True), mock.patch.object(
            jobs_db, "connect_readonly", return_value=conn
        ), mock.patch.object(bf, "jd_file_sizes", return_value={}), mock.patch.object(
            jobs_lock, "locked_jobs_for_read"
        ) as read_mock:
            targets, before_by_source, _skipped, before_total = (
                bf.select_backfill_candidates([], limit=2)
            )
        read_mock.assert_not_called()
        self.assertEqual(before_total, 4)
        self.assertEqual(len(targets), 2)
        self.assertEqual(
            [t["id"] for t in targets],
            ["acme-nextgenfed-9", "job-a"],
        )

    def test_complete_stamp_long_file_stays_out_of_scan(self):
        """jd_incomplete=false and a long jd_full must not become a target.

        Empty preview alone would look truncated. The stamp plus file size
        is what keeps the full-table walk from reading that file.
        """
        import sqlite3

        import jobs_db
        import jobs_lock

        conn = sqlite3.connect(":memory:")
        conn.execute(
            """
            CREATE TABLE jobs (
                id TEXT PRIMARY KEY,
                source TEXT,
                title TEXT,
                location TEXT,
                apply_url TEXT,
                job_url TEXT,
                payload_json TEXT NOT NULL
            )
            """
        )
        conn.execute(
            "INSERT INTO jobs (id, source, title, location, apply_url, "
            "job_url, payload_json) VALUES (?, 'gh', 'Role', 'Remote', ?, "
            "NULL, ?)",
            (
                "stamped-ok",
                "https://boards.greenhouse.io/acme/jobs/1",
                json.dumps({"job_description": "", "jd_incomplete": False}),
            ),
        )
        conn.execute(
            "INSERT INTO jobs (id, source, title, location, apply_url, "
            "job_url, payload_json) VALUES (?, 'gh', 'Role', 'Remote', ?, "
            "NULL, ?)",
            (
                "stamped-short",
                "https://boards.greenhouse.io/acme/jobs/2",
                json.dumps({"job_description": "x" * 40, "jd_incomplete": False}),
            ),
        )
        conn.execute(
            "INSERT INTO jobs (id, source, title, location, apply_url, "
            "job_url, payload_json) VALUES (?, 'gh', 'Role', 'Remote', ?, "
            "NULL, ?)",
            (
                "stamped-missing",
                "https://boards.greenhouse.io/acme/jobs/3",
                json.dumps({"job_description": "", "jd_incomplete": False}),
            ),
        )
        conn.commit()
        sizes = {"stamped-ok": 4000, "stamped-short": 80}
        with mock.patch.object(bf, "use_jobs_db", return_value=True), mock.patch.object(
            jobs_db, "connect_readonly", return_value=conn
        ), mock.patch.object(bf, "jd_file_sizes", return_value=sizes), mock.patch.object(
            jobs_lock, "locked_jobs_for_read"
        ):
            targets, _by_source, _skipped, before_total = (
                bf.select_backfill_candidates([], limit=0)
            )
        self.assertEqual(
            [t["id"] for t in targets],
            ["stamped-missing", "stamped-short"],
        )
        self.assertEqual(before_total, 2)
        self.assertIsNone(bf._ACTIVE_JD_SIZES)

    def test_api_board_outranks_indeed_when_limited(self):
        import sqlite3

        import jobs_db
        import jobs_lock

        conn = sqlite3.connect(":memory:")
        conn.execute(
            """
            CREATE TABLE jobs (
                id TEXT PRIMARY KEY,
                source TEXT,
                title TEXT,
                location TEXT,
                apply_url TEXT,
                job_url TEXT,
                payload_json TEXT NOT NULL
            )
            """
        )
        rows = [
            (
                "aaa-indeed",
                "https://www.indeed.com/viewjob?jk=abc",
                "https://example.com/jobs/1",
            ),
            (
                "mmm-indeed-only",
                "https://www.indeed.com/viewjob?jk=only",
                None,
            ),
            (
                "zzz-greenhouse",
                "https://boards.greenhouse.io/acme/jobs/42",
                None,
            ),
        ]
        for jid, apply_url, job_url in rows:
            conn.execute(
                "INSERT INTO jobs (id, source, title, location, apply_url, "
                "job_url, payload_json) VALUES (?, 'gh', 'Role', 'Remote', ?,"
                " ?, ?)",
                (jid, apply_url, job_url, json.dumps({})),
            )
        conn.commit()
        with mock.patch.object(bf, "use_jobs_db", return_value=True), mock.patch.object(
            jobs_db, "connect_readonly", return_value=conn
        ), mock.patch.object(bf, "jd_file_sizes", return_value={}), mock.patch.object(
            jobs_lock, "locked_jobs_for_read"
        ):
            targets, _by, skipped, before_total = bf.select_backfill_candidates(
                [], limit=1
            )
        self.assertEqual(before_total, 3)
        self.assertEqual(skipped.get("indeed"), 1)
        self.assertEqual([t["id"] for t in targets], ["zzz-greenhouse"])


def _open_jd_sqlite(rows: list[tuple[str, str, dict]]):
    """In-memory jobs table matching the backfill candidate SELECT."""
    import sqlite3

    conn = sqlite3.connect(":memory:")
    conn.execute(
        """
        CREATE TABLE jobs (
            id TEXT PRIMARY KEY,
            source TEXT,
            title TEXT,
            location TEXT,
            apply_url TEXT,
            job_url TEXT,
            payload_json TEXT NOT NULL
        )
        """
    )
    for jid, source, payload in rows:
        conn.execute(
            "INSERT INTO jobs (id, source, title, location, apply_url, "
            "job_url, payload_json) VALUES (?, ?, 'Role', 'Remote', ?, "
            "NULL, ?)",
            (
                jid,
                source,
                payload.get("apply_url"),
                json.dumps(payload),
            ),
        )
    conn.commit()
    return conn


class OpenJdBackfillTests(unittest.TestCase):
    """Limited batches must reach untried open jobs.

    Baseline before the fix: rank is (tier, nextgenfed, size, id) and status
    is ignored, so the deleted greenhouse id wins limit 1. An empty ``none``
    fetch is not stamped.
    """

    def _select(self, conn, limit: int):
        import jobs_db
        import jobs_lock

        with mock.patch.object(bf, "use_jobs_db", return_value=True), mock.patch.object(
            jobs_db, "connect_readonly", return_value=conn
        ), mock.patch.object(bf, "jd_file_sizes", return_value={}), mock.patch.object(
            jobs_lock, "locked_jobs_for_read"
        ):
            return bf.select_backfill_candidates([], limit=limit)

    def test_limit_one_prefers_untried_open_over_deleted_and_failed(self):
        gh = "https://boards.greenhouse.io/acme/jobs/{}"
        conn = _open_jd_sqlite(
            [
                (
                    "aaa-deleted",
                    "greenhouse",
                    {
                        "apply_url": gh.format(1),
                        "status": "deleted",
                        "job_description": "",
                        "jd_incomplete": True,
                    },
                ),
                (
                    "bbb-failed-open",
                    "greenhouse",
                    {
                        "apply_url": gh.format(2),
                        "status": "discovered",
                        "job_description": "",
                        "jd_incomplete": True,
                        "jd_fetch_status": "fetch_failed",
                        "jd_fetch_at": "2026-11-27T00:00:00+00:00",
                    },
                ),
                (
                    "zzz-fresh-open",
                    "lever",
                    {
                        "apply_url": "https://jobs.lever.co/acme/abc",
                        "status": "discovered",
                        "job_description": "",
                        "jd_incomplete": True,
                    },
                ),
            ]
        )
        targets, _by, skipped, before_total = self._select(conn, 1)
        self.assertEqual([t["id"] for t in targets], ["zzz-fresh-open"])
        self.assertGreaterEqual(skipped.get("not_open", 0), 1)
        self.assertEqual(before_total, 2)

    def test_failed_open_still_selected_when_it_is_the_only_open_row(self):
        conn = _open_jd_sqlite(
            [
                (
                    "aaa-deleted",
                    "greenhouse",
                    {
                        "apply_url": "https://boards.greenhouse.io/acme/jobs/9",
                        "status": "deleted",
                        "job_description": "",
                        "jd_incomplete": True,
                    },
                ),
                (
                    "bbb-failed-open",
                    "greenhouse",
                    {
                        "apply_url": "https://boards.greenhouse.io/acme/jobs/8",
                        "status": "discovered",
                        "job_description": "",
                        "jd_incomplete": True,
                        "jd_fetch_status": "blocked",
                        "jd_fetch_at": "2026-11-26T00:00:00+00:00",
                    },
                ),
            ]
        )
        targets, _by, _skipped, before_total = self._select(conn, 1)
        self.assertEqual([t["id"] for t in targets], ["bbb-failed-open"])
        self.assertEqual(before_total, 1)

    def test_batch_fetch_miss_stamp_records_empty_none(self):
        self.assertEqual(bf.batch_fetch_miss_stamp("none", ""), "fetch_failed")
        self.assertEqual(bf.batch_fetch_miss_stamp("extract", ""), "fetch_failed")
        self.assertEqual(bf.batch_fetch_miss_stamp("skip:blocked", ""), "blocked")
        self.assertIsNone(bf.batch_fetch_miss_stamp("skip:indeed", ""))
        stamps: dict[str, str] = {}
        bf.note_batch_fetch_miss(stamps, "job-1", "none", "")
        self.assertEqual(stamps["job-1"], "fetch_failed")


if __name__ == "__main__":
    unittest.main()
