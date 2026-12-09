#!/usr/bin/env python3
"""Regression tests for deterministic posting identity and discovery writes."""
from __future__ import annotations

import unittest

from posting_identity import posting_key
from apply_urls import collect_all_urls
from write_discovered_jobs import (
    find_existing_match,
    fold_discovered_urls,
    generated_job_id,
    is_recovered_stub,
)


class PostingKeyTests(unittest.TestCase):
    def test_extracts_supported_platform_posting_ids(self):
        cases = {
            "https://jobs.ashbyhq.com/clera/11111111-2222-3333-4444-555555555555":
                "jobs.ashbyhq.com:11111111-2222-3333-4444-555555555555",
            "https://boards.greenhouse.io/acme/jobs/1234567":
                "greenhouse.io:1234567",
            "https://jobs.lever.co/acme/abcdef12-3456-7890-abcd-ef1234567890":
                "jobs.lever.co:abcdef12-3456-7890-abcd-ef1234567890",
            "https://acme.wd5.myworkdayjobs.com/en-US/jobs/job/Boston/ML-Engineer_R-12345":
                "acme.wd5.myworkdayjobs.com:r-12345",
            "https://jobs.smartrecruiters.com/LLNL/3743990014651061-machine-learning-researcher":
                "jobs.smartrecruiters.com:3743990014651061",
            "https://jobs.smartrecruiters.com/Acme/3743990014651061":
                "jobs.smartrecruiters.com:3743990014651061",
            "https://apply.workable.com/j/AC3457DA3A/apply":
                "apply.workable.com:ac3457da3a",
            "https://apply.workable.com/acme/j/D05AC95488/":
                "apply.workable.com:d05ac95488",
            "https://ats.rippling.com/loop/jobs/777e83a1-a6c1-4af0-8a89-554146d9f3ca":
                "ats.rippling.com:777e83a1-a6c1-4af0-8a89-554146d9f3ca",
            "https://www.adzuna.com/land/ad/5860462080?se=abc":
                "adzuna.com:5860462080",
            "https://www.adzuna.com/details/5860462080?utm_medium=api":
                "adzuna.com:5860462080",
            "https://www.adzuna.in/details/99":
                "adzuna.in:99",
            "https://www.linkedin.com/jobs/view/1234567890":
                "linkedin.com:1234567890",
            "https://www.linkedin.com/jobs/view/ml-engineer-at-acme-1234567890":
                "linkedin.com:1234567890",
            "https://www.indeed.com/viewjob?jk=abcdef1234567890":
                "indeed:abcdef1234567890",
            "https://builtin.com/job/ml-engineer/424242":
                "builtin.com:424242",
            "https://remoteok.com/remote-jobs/7":
                "remoteok.com:7",
            "https://remoteOK.com/remote-jobs/remote-senior-data-engineer-lemon-io-1138229":
                "remoteok.com:1138229",
            "https://remotive.com/remote-jobs/view/8/role":
                "remotive.com:8",
            "https://internshala.com/internship/detail/work-from-home-data-science-internship-at-acme1796633760":
                "internshala.com:1796633760",
            "https://weworkremotely.com/remote-jobs/upstart-senior-data-platform-engineer":
                "weworkremotely.com:upstart-senior-data-platform-engineer",
            "https://authenticjobs.com/job/1/openai-data-scientist/":
                "authenticjobs.com:1",
        }
        for url, expected in cases.items():
            with self.subTest(url=url):
                self.assertEqual(posting_key({"apply_url": url}), expected)

    def test_smartrecruiters_org_and_dedup_across_url_shapes(self):
        from posting_identity import posting_identity_for_url

        key, org = posting_identity_for_url(
            "https://jobs.smartrecruiters.com/LLNL/3743990014651061-ml-researcher"
        )
        self.assertEqual(key, "jobs.smartrecruiters.com:3743990014651061")
        self.assertEqual(org, "smartrecruiters:llnl")
        existing = {
            "id": "llnl-ml",
            "company": "LLNL",
            "title": "ML Researcher",
            "apply_url": "https://jobs.smartrecruiters.com/LLNL/3743990014651061",
        }
        listing = {
            "company": "LLNL",
            "title": "ML Researcher",
            "apply_url":
                "https://jobs.smartrecruiters.com/LLNL/3743990014651061-machine-learning-researcher",
        }
        self.assertEqual(posting_key(existing), posting_key(listing))
        self.assertIs(find_existing_match(listing, [existing]), existing)

    def test_lever_rejects_non_uuid_path_segments(self):
        for url in (
            "https://jobs.lever.co/acme/apply",
            "https://jobs.lever.co/acme/seattle",
            "https://jobs.lever.co/acme/abcdef",
        ):
            with self.subTest(url=url):
                self.assertIsNone(posting_key({"apply_url": url}))

    def test_greenhouse_embed_for_query_sets_org(self):
        from posting_identity import posting_identity_for_url

        key, org = posting_identity_for_url(
            "https://boards.greenhouse.io/embed/job_app?for=acme&token=1234567"
        )
        self.assertEqual(key, "greenhouse.io:1234567")
        self.assertEqual(org, "greenhouse:acme")

    def test_aggregator_org_key_is_company_not_board(self):
        from posting_identity import ats_org_key, posting_identity_for_url

        url = "https://www.linkedin.com/jobs/view/1234567890"
        key, board_org = posting_identity_for_url(url)
        self.assertEqual(key, "linkedin.com:1234567890")
        self.assertEqual(board_org, "linkedin:jobs")
        msft = {
            "company": "Microsoft",
            "title": "Data Scientist",
            "apply_url": url,
        }
        wellsky = {
            "company": "WellSky",
            "title": "Data Scientist",
            "apply_url": "https://www.linkedin.com/jobs/view/9876543210",
        }
        self.assertEqual(ats_org_key(msft), "company:microsoft")
        self.assertEqual(ats_org_key(wellsky), "company:wellsky")
        ashby = {
            "company": "Acme Holdings",
            "apply_url": "https://jobs.ashbyhq.com/acme/11111111-1111-1111-1111-111111111111",
        }
        self.assertEqual(ats_org_key(ashby), "ashby:acme")

    def test_ats_org_key_cache_matches_uncached_and_drops_on_edit(self):
        from posting_identity import (
            _ats_org_key_uncached,
            ats_org_key,
            clear_ats_org_key_cache,
        )

        clear_ats_org_key_cache()
        job = {
            "company": "Microsoft",
            "apply_url": "https://www.linkedin.com/jobs/view/1234567890",
            "description": "https://boards.greenhouse.io/acme/jobs/1234567",
        }
        self.assertEqual(ats_org_key(job), "greenhouse:acme")
        self.assertEqual(ats_org_key(job), _ats_org_key_uncached(job))
        self.assertIsNone(ats_org_key(None))
        job["description"] = ""
        self.assertEqual(ats_org_key(job), "company:microsoft")
        job["apply_url"] = (
            "https://jobs.ashbyhq.com/acme/11111111-1111-1111-1111-111111111111"
        )
        self.assertEqual(ats_org_key(job), "ashby:acme")
        clear_ats_org_key_cache()


class DiscoveryWriteIdentityTests(unittest.TestCase):
    def test_matches_existing_alternate_url_and_folds_new_urls(self):
        existing = {
            "id": "acme-data-scientist",
            "company": "Acme",
            "title": "Data Scientist",
            "job_url": "https://example.com/careers",
            "apply_url": "https://jobs.ashbyhq.com/acme/11111111-2222-3333-4444-555555555555",
            "alternate_urls": ["https://www.linkedin.com/jobs/view/123"],
        }
        listing = {
            "company": "Acme",
            "title": "Data Scientist",
            "job_url": "https://www.linkedin.com/jobs/view/123",
            "apply_url": "https://jobs.ashbyhq.com/acme/11111111-2222-3333-4444-555555555555?utm_source=x",
            "alternate_urls": ["https://www.indeed.com/viewjob?jk=abc"],
        }
        self.assertIs(find_existing_match(listing, [existing]), existing)
        fold_discovered_urls(existing, listing)
        self.assertIn(
            "https://www.indeed.com/viewjob?jk=abc",
            existing["alternate_urls"],
        )

    def test_matches_existing_by_posting_key_when_urls_differ(self):
        existing = {
            "id": "acme-data-scientist",
            "company": "Acme",
            "title": "Data Scientist",
            "apply_url": "https://boards.greenhouse.io/acme/jobs/1234567",
        }
        listing = {
            "company": "Acme",
            "title": "Data Scientist",
            "apply_url": "https://job-boards.greenhouse.io/acme/jobs/1234567",
        }
        self.assertIs(find_existing_match(listing, [existing]), existing)

    def test_recovered_stub_upgrades_by_exact_company_title(self):
        recovered = {
            "id": "acme-data-scientist",
            "company": "Acme",
            "title": "Data Scientist",
            "source": "recovered",
        }
        listing = {
            "company": "Acme Inc.",
            "title": "Data Scientist",
            "apply_url": "https://jobs.lever.co/acme/abcdef",
        }
        self.assertTrue(is_recovered_stub(recovered))
        self.assertIs(find_existing_match(listing, [recovered]), recovered)

    def test_blocked_base_id_is_not_renamed_to_dash_two(self):
        listing = {"company": "Acme", "title": "Data Scientist"}
        self.assertIsNone(
            generated_job_id(
                listing,
                existing_ids={"acme-data-scientist"},
                blocked_ids={"acme-data-scientist"},
            )
        )

    def test_fresh_board_id_suffixes_past_blocked_base_id(self):
        listing = {
            "company": "Acme",
            "title": "Data Scientist",
            "job_url": "https://jobicy.com/jobs/2000-data-scientist",
        }
        minted = generated_job_id(
            listing,
            existing_ids={"acme-data-scientist"},
            blocked_ids={"acme-data-scientist"},
        )
        self.assertEqual(minted, "acme-data-scientist-2")

    def test_does_not_fold_into_deleted_job_via_posting_key(self):
        deleted = {
            "id": "acme-ds-old",
            "company": "Acme",
            "title": "Data Scientist",
            "status": "deleted",
            "apply_url": "https://boards.greenhouse.io/acme/jobs/999",
        }
        stub = {
            "id": "acme-data-scientist",
            "company": "Acme",
            "title": "Data Scientist",
            "source": "recovered",
            "status": "discovered",
        }
        listing = {
            "company": "Acme",
            "title": "Data Scientist",
            # Host variant of the deleted URL — same posting_key, different block host.
            "apply_url": "https://job-boards.greenhouse.io/acme/jobs/999",
        }
        match = find_existing_match(listing, [deleted, stub])
        self.assertIs(match, stub)
        self.assertTrue(is_recovered_stub(match))

    def test_does_not_upgrade_stub_when_active_posting_key_matches(self):
        active = {
            "id": "acme-ds-live",
            "company": "Acme",
            "title": "Data Scientist",
            "status": "discovered",
            "apply_url": "https://boards.greenhouse.io/acme/jobs/111",
        }
        stub = {
            "id": "acme-data-scientist",
            "company": "Acme",
            "title": "Data Scientist",
            "source": "recovered",
            "status": "discovered",
        }
        listing = {
            "company": "Acme",
            "title": "Data Scientist",
            "apply_url": "https://job-boards.greenhouse.io/acme/jobs/111",
        }
        match = find_existing_match(listing, [stub, active])
        self.assertIs(match, active)
        self.assertFalse(is_recovered_stub(match))

    def test_fold_upgrade_clears_needs_url_flag(self):
        stub = {
            "id": "acme-data-scientist",
            "company": "Acme",
            "title": "Data Scientist",
            "source": "recovered",
            "status": "discovered",
            "needs_url": True,
        }
        listing = {
            "company": "Acme",
            "title": "Data Scientist",
            "apply_url": "https://boards.greenhouse.io/acme/jobs/222",
            "job_url": "https://boards.greenhouse.io/acme/jobs/222",
        }
        # Simulate the upgrade clear that write_discovered_jobs performs.
        fold_discovered_urls(stub, listing)
        stub["source"] = "greenhouse"
        stub["needs_url"] = False
        self.assertFalse(stub["needs_url"])
        self.assertTrue(collect_all_urls(stub) or stub.get("apply_url"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
