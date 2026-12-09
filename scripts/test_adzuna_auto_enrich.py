#!/usr/bin/env python3
"""Gate + stage ordering for last-stage Adzuna auto enrich."""
from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "dashboard"))

import adzuna_auto_enrich as aae  # noqa: E402
import discovery_streaming as ds  # noqa: E402
import discovery_complete as dc  # noqa: E402


class GateTests(unittest.TestCase):
    def test_enabled_by_default(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("JOBHUNTER_ADZUNA_AUTO_ENRICH", None)
            self.assertTrue(aae.adzuna_auto_enrich_enabled())

    def test_opt_out(self):
        with mock.patch.dict(os.environ, {"JOBHUNTER_ADZUNA_AUTO_ENRICH": "0"}):
            self.assertFalse(aae.adzuna_auto_enrich_enabled())

    def _az_job(self, **extra):
        job = {
            "id": "az-1",
            "status": "discovered",
            "source_names": ["adzuna_us"],
            "apply_url": "https://www.adzuna.com/details/123",
            "job_description": "x",
            "jd_incomplete": True,
        }
        job.update(extra)
        return job

    def test_gate_requires_pending_stamp(self):
        """Existing Open Adzuna without pending must not auto-enrich."""
        self.assertFalse(aae.should_auto_enrich_adzuna_job(self._az_job()))
        self.assertTrue(
            aae.should_auto_enrich_adzuna_job(
                self._az_job(adzuna_auto_enrich_pending=True)
            )
        )

    def test_gate_skips_after_attempt_stamp(self):
        self.assertFalse(
            aae.should_auto_enrich_adzuna_job(
                self._az_job(
                    adzuna_auto_enrich_pending=True,
                    adzuna_auto_enrich_at="2026-09-15T00:00:00+00:00",
                )
            )
        )

    def test_gate_skips_deleted(self):
        self.assertFalse(
            aae.should_auto_enrich_adzuna_job(
                self._az_job(
                    adzuna_auto_enrich_pending=True,
                    status="deleted",
                    deleted_reason="not_relevant",
                )
            )
        )

    def test_stamp_on_write_only_when_needed(self):
        incomplete = self._az_job()
        self.assertTrue(aae.should_stamp_pending_on_write(incomplete))
        complete = self._az_job(
            jd_incomplete=False,
            job_description="y" * 800,
            apply_url="https://boards.greenhouse.io/acme/jobs/1",
        )
        with mock.patch.object(aae, "adzuna_missing_jd", return_value=False), \
             mock.patch.object(aae, "adzuna_unresolved_external_url", return_value=False):
            self.assertFalse(aae.should_stamp_pending_on_write(complete))

    def test_no_backfill_without_pending_even_if_incomplete(self):
        open_az = self._az_job()  # no pending — Yogesh handles manually
        self.assertFalse(aae.should_auto_enrich_adzuna_job(open_az))


class StageOrderTests(unittest.TestCase):
    def test_completion_phases_adzuna_enrich_after_prune(self):
        phases = list(dc.COMPLETION_PHASES)
        self.assertIn("adzuna_enrich", phases)
        self.assertLess(phases.index("prune"), phases.index("adzuna_enrich"))
        self.assertEqual(phases[-1], "adzuna_enrich")
        self.assertLess(
            phases.index("linkedin_enrich"), phases.index("adzuna_enrich")
        )

    def test_streaming_steps_order(self):
        job = {
            "id": "az-2",
            "status": "discovered",
            "source_names": ["adzuna_us"],
            "apply_url": "https://www.adzuna.com/details/2",
            "jd_incomplete": True,
            "adzuna_auto_enrich_pending": True,
        }
        steps = ds.job_completion_steps(
            job, "adzuna_us", backfill_enabled=True, resolve_enabled=True,
        )
        self.assertEqual(steps, ["tag", "prune", "adzuna_enrich", "open"])

    def test_pipeline_modules_order(self):
        mods = list(ds.PIPELINE_MODULES)
        self.assertLess(mods.index("prune"), mods.index("adzuna_enrich"))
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

        def fake_li(ids):
            order.append("linkedin_enrich")
            return {"ok": True, "attempted": 0}

        def fake_az(ids):
            order.append("adzuna_enrich")
            return {"ok": True, "attempted": 0}

        with mock.patch.object(pbp, "resolve_apply_urls_for_ids", side_effect=fake_resolve), \
             mock.patch.object(pbp, "spawn_deferred_enrichment", side_effect=fake_spawn), \
             mock.patch.object(pbp, "prune_jobs_for_ids", side_effect=fake_prune), \
             mock.patch.object(pbp, "enrich_linkedin_for_ids", side_effect=fake_li), \
             mock.patch.object(pbp, "enrich_adzuna_for_ids", side_effect=fake_az), \
             mock.patch.object(pbp, "backfill_jd_for_ids", return_value={"ok": True}), \
             mock.patch.object(pbp, "tag_jobs_for_ids", return_value={"ok": True}), \
             mock.patch.object(pbp, "poll_batch_pipeline_enabled", return_value=True):
            out = pbp.run_poll_batch_pipeline(["a"], defer_jd=True)
        self.assertEqual(order, ["spawn"])
        self.assertNotIn("adzuna_enrich", order)
        self.assertTrue(out["deferred_enrichment"]["deferred"])

        order.clear()
        with mock.patch.object(pbp, "resolve_apply_urls_for_ids", side_effect=fake_resolve), \
             mock.patch.object(pbp, "prune_jobs_for_ids", side_effect=fake_prune), \
             mock.patch.object(pbp, "enrich_linkedin_for_ids", side_effect=fake_li), \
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
        self.assertLess(order.index("prune"), order.index("adzuna_enrich"))


class ExtractAdzunaListingTests(unittest.TestCase):
    def _job(self, **extra):
        job = {
            "id": "az-jj-1",
            "company": "Acme Labs",
            "title": "ML Engineer",
            "source": "adzuna",
            "source_names": ["adzuna"],
            "apply_url": "https://www.adzuna.com/land/ad/123",
            "job_url": "https://www.adzuna.com/land/ad/123",
            "job_description": (
                "At Acme we build models. Requirements include Python, SQL, "
                "and production ML systems for healthcare analytics."
            ),
            "jd_incomplete": True,
        }
        job.update(extra)
        return job

    def test_details_waf_also_fetches_land_ad(self):
        """A stored /details/ URL that is a bot wall must still try /land/ad/."""
        details = "https://www.adzuna.in/details/5994796166"
        land = "https://adzuna.in/land/ad/5994796166"
        seen: list[str] = []

        def fetch(u: str):
            seen.append(u)
            if "/details/" in u:
                return (u, "<html>awsWafCookieDomainList challenge</html>")
            return (
                u,
                '<a href="https://boards.greenhouse.io/acme/jobs/42">Apply</a>',
            )

        listing = aae.extract_adzuna_listing(
            self._job(
                company="Acme",
                title="Data Engineer",
                apply_url=details,
                job_url=details,
            ),
            allow_playwright=False,
            fetch_follow_fn=fetch,
            board_search_fn=lambda *_a, **_k: [],
        )
        self.assertIn(land, seen)
        self.assertNotEqual(listing.get("reason"), "challenge")

    def test_listing_jd_when_unwrap_misses(self):
        """ATS miss must still return Adzuna listing JD (LinkedIn JD-first parallel)."""
        listing = aae.extract_adzuna_listing(
            self._job(),
            allow_playwright=True,
            playwright_unwrap_fn=lambda _u: None,
            board_search_fn=lambda _c, _t: [],
            fetch_follow_fn=lambda _u: (
                "https://www.adzuna.com/land/ad/123",
                "<html><body>cookie wall</body></html>",
            ),
        )
        self.assertTrue(listing.get("ok"))
        self.assertFalse(listing.get("apply_url"))
        self.assertIn("Acme we build models", listing.get("jd_text") or "")
        self.assertEqual(listing.get("jd_method"), "adzuna_listing")
        self.assertEqual(listing.get("reason"), "adzuna_jd")

    def test_ats_board_api_when_land_ad_wafd(self):
        """Horizon3-style: Adzuna HTML has JD but /land/ad/ is WAF'd → Ashby board API."""
        ashby = (
            "https://jobs.ashbyhq.com/horizon3ai/"
            "c87e8623-770a-489f-9ab1-1be4a37a3263"
        )
        details = "https://www.adzuna.com/details/5885908085"
        land = "https://www.adzuna.com/land/ad/5885908085?aztt=tok"
        details_html = f"""
        <html><head>
        <script type="application/ld+json">
        {{"@type":"JobPosting","title":"Applied AI Scientist, Autonomous Defense",
          "description":"<p>Horizon3 is a fast-growing cybersecurity company.
          NodeZero autonomous penetration testing. Requirements include 4+ years
          of professional engineering experience building ML systems.</p>"}}
        </script>
        </head><body>
        <a href="{land}">Apply for this job</a>
        </body></html>
        """
        waf = (
            "<!DOCTYPE html><html><head><title></title></head>"
            "<body><script>window.awsWafCookieDomainList</script></body></html>"
        )

        def fetch(u: str):
            if "land/ad" in u:
                return (u, waf)
            return (details, details_html)

        listing = aae.extract_adzuna_listing(
            {
                "id": "horizon3-applied-ai-scientist-autonomous-defense",
                "company": "Horizon3",
                "title": "Applied AI Scientist, Autonomous Defense",
                "source": "adzuna",
                "source_names": ["adzuna"],
                "apply_url": details,
                "job_url": details,
                "job_description": "x",
                "jd_incomplete": True,
            },
            allow_playwright=True,
            playwright_unwrap_fn=lambda _u: None,
            board_search_fn=lambda _c, _t: [ashby],
            fetch_follow_fn=fetch,
        )
        self.assertEqual(listing.get("apply_url"), ashby)
        self.assertEqual(listing.get("confidence"), "high")
        self.assertEqual(listing.get("reason"), "ats_board_api")
        self.assertGreater(len(listing.get("jd_text") or ""), 80)

    def test_unwrap_ats_preferred(self):
        gh = "https://boards.greenhouse.io/acme/jobs/99"

        def fetch(_u):
            return (
                "https://www.adzuna.com/land/ad/123",
                f'<html><a href="{gh}">Apply for this job</a></html>',
            )

        listing = aae.extract_adzuna_listing(
            self._job(job_description="x"),
            allow_playwright=False,
            fetch_follow_fn=fetch,
        )
        self.assertEqual(listing.get("apply_url"), gh)
        self.assertEqual(listing.get("confidence"), "high")
        self.assertEqual(listing.get("reason"), "board_unwrap")

    def test_html_jobposting_jd_and_sap_redirect(self):
        """HTML-first: JobPosting JD + /land/ad/ → jobs.sap.com (no Playwright)."""
        details = "https://www.adzuna.com/details/5885291827"
        land = "https://www.adzuna.com/land/ad/5885291827?aztt=tok"
        sap = (
            "https://jobs.sap.com/job/New-York-Forward-Deployed-AI-Engineer/"
            "1234567890/"
        )
        details_html = f"""
        <html><head>
        <script type="application/ld+json">
        {{"@type":"JobPosting","title":"Forward Deployed AI Engineer",
          "description":"<p>We help the world run better. At SAP, we keep it simple:
          you bring your best to us, and we&amp;#39;ll bring out the best in you.
          Builders across industries need unique talents for this NYC AI role.
          Requirements include Python, LLMs, and customer deployments.</p>"}}
        </script>
        <meta property="og:image"
          content="https://zunastatic-abf.kxcdn.com/images/global/jobs/fb_share.png"/>
        </head><body>
        <a href="{land}">Apply for this job</a>
        </body></html>
        """
        pw_calls: list[str] = []

        def fetch(u: str):
            if "land/ad" in u:
                return (sap, "<html><title>Forward Deployed AI Engineer - SAP</title></html>")
            return (details, details_html)

        listing = aae.extract_adzuna_listing(
            {
                "id": "sap-forward-deployed-ai-engineer",
                "company": "SAP",
                "title": "Forward Deployed AI Engineer",
                "source": "adzuna",
                "source_names": ["adzuna"],
                "apply_url": details,
                "job_url": details,
                "job_description": "We help the world run betterAt SAP...",
                "jd_incomplete": True,
            },
            allow_playwright=True,
            playwright_unwrap_fn=lambda u: pw_calls.append(u) or None,
            fetch_follow_fn=fetch,
        )
        self.assertEqual(listing.get("apply_url"), sap)
        self.assertEqual(listing.get("confidence"), "high")
        self.assertIn("jobs.sap.com", listing.get("apply_url") or "")
        self.assertGreater(len(listing.get("jd_text") or ""), 200)
        self.assertEqual(listing.get("jd_method"), "adzuna_html")
        self.assertNotIn("&#39;", listing.get("jd_text") or "")
        self.assertEqual(pw_calls, [], "Playwright must not run when HTML redirect works")

    def test_og_image_png_not_treated_as_apply_url(self):
        png = "https://zunastatic-abf.kxcdn.com/images/global/jobs/fb_share.png"
        html = f'<html><img src="{png}"/><meta property="og:image" content="{png}"/></html>'
        listing = aae.extract_adzuna_listing(
            self._job(),
            allow_playwright=False,
            fetch_follow_fn=lambda _u: ("https://www.adzuna.com/details/123", html),
        )
        self.assertNotEqual(listing.get("apply_url"), png)
        self.assertFalse(listing.get("apply_url"))

    def test_careers_search_from_requisition_in_jd(self):
        """When /land/ad/ is walled, recover jobs.sap.com via requisition ID in JD."""
        details = "https://www.adzuna.com/details/9"
        sap = (
            "https://jobs.sap.com/job/New-York-Forward-Deployed-AI-Engineer-NY-10001/"
            "1421516033/"
        )
        details_html = """
        <script type="application/ld+json">
        {"@type":"JobPosting","title":"Forward Deployed AI Engineer",
         "description":"We help the world run better. Requisition ID: 457465. Forward Deployed AI Engineer in New York City hybrid role with production AI systems."}
        </script>
        <a href="https://www.adzuna.com/land/ad/9">Apply for this job</a>
        """
        search_html = f'<html><a href="{sap}">Forward Deployed AI Engineer</a></html>'
        pw_calls: list[str] = []

        def fetch(u: str):
            if "jobs.sap.com/search" in u:
                return (u, search_html)
            if "land/ad" in u:
                return (u, "<html>awsWafCookieDomainList challenge</html>")
            return (details, details_html)

        listing = aae.extract_adzuna_listing(
            {
                "id": "sap-1",
                "company": "SAP",
                "title": "Forward Deployed AI Engineer",
                "location": "New York City, New York",
                "source": "adzuna",
                "source_names": ["adzuna"],
                "apply_url": details,
                "job_url": details,
                "jd_incomplete": True,
            },
            allow_playwright=True,
            playwright_unwrap_fn=lambda u: pw_calls.append(u) or None,
            fetch_follow_fn=fetch,
        )
        self.assertEqual(listing.get("apply_url"), sap)
        self.assertEqual(listing.get("confidence"), "high")
        self.assertEqual(listing.get("reason"), "careers_search")
        self.assertEqual(pw_calls, [])

    def test_careers_search_rejects_sibling_role_slug(self):
        """Title search must not pick …-Application-ML-Principal-… for AI Engineer."""
        correct = (
            "/job/New-York-Forward-Deployed-AI-Engineer-NY-10001/1421516033/"
        )
        sibling = (
            "/job/New-York-Forward-Deployed-Application-ML-Principal-Engineer-NY-10001/"
            "1422581433/"
        )
        html = f'<html><a href="{sibling}">x</a><a href="{correct}">y</a></html>'
        picked = aae._pick_careers_job_path(
            html,
            title="Forward Deployed AI Engineer",
            location="New York City, New York",
        )
        self.assertEqual(picked, correct)

    def test_careers_search_rejects_extras_only_sibling(self):
        sibling = (
            "/job/New-York-Forward-Deployed-Application-ML-Principal-Engineer-NY-10001/"
            "1422581433/"
        )
        html = f"<html><a href='{sibling}'>x</a></html>"
        picked = aae._pick_careers_job_path(
            html,
            title="Forward Deployed AI Engineer",
            location="New York City, New York",
        )
        self.assertIsNone(picked)

    def test_mayo_phenom_search_jobs_org_recovery(self):
        """Mayo Clinic careers live on jobs.mayoclinic.org /search-jobs/ (not .com)."""
        mayo = (
            "https://jobs.mayoclinic.org/job/rochester/"
            "senior-data-science-analyst-ai-program/33647/100630438176"
        )
        path = (
            "/job/rochester/senior-data-science-analyst-ai-program/"
            "33647/100630438176"
        )
        details = "https://www.adzuna.com/details/5884853628"
        details_html = """
        <script type="application/ld+json">
        {"@type":"JobPosting","title":"Senior Data Science Analyst - AI Program",
         "description":"Data Scientists at Mayo Clinic perform detailed analysis of large bodies of heterogeneous healthcare data."}
        </script>
        <a href="https://www.adzuna.com/land/ad/5884853628">Apply for this job</a>
        """
        search_html = f'<html><a href="{path}">Senior Data Science Analyst - AI Program</a></html>'
        seen_urls: list[str] = []

        def fetch(u: str):
            seen_urls.append(u)
            if "search-jobs" in u and "mayoclinic.org" in u:
                return (u, search_html)
            if "land/ad" in u:
                return (u, "<html>awsWafCookieDomainList challenge</html>")
            if "details" in u:
                return (details, details_html)
            return (u, "<html></html>")

        listing = aae.extract_adzuna_listing(
            {
                "id": "mayo-clinic-senior-data-science-analyst-ai-program",
                "company": "Mayo Clinic",
                "title": "Senior Data Science Analyst - AI Program",
                "location": "Rochester, Olmsted County",
                "source": "adzuna",
                "source_names": ["adzuna"],
                "apply_url": details,
                "job_url": details,
                "jd_incomplete": True,
            },
            allow_playwright=True,
            playwright_unwrap_fn=lambda _u: None,
            board_search_fn=lambda _c, _t: [],
            fetch_follow_fn=fetch,
        )
        self.assertEqual(listing.get("apply_url"), mayo)
        self.assertEqual(listing.get("reason"), "careers_search")
        self.assertTrue(any("search-jobs" in u for u in seen_urls))
        self.assertTrue(
            any("jobs.mayoclinic.org" in h for h in aae._jobs_host_candidates("Mayo Clinic"))
        )

    def test_fin_intercom_board_api_accepted_despite_brand_mismatch(self):
        """Fin.ai roles on Intercom GH must not be dropped as medium confidence."""
        intercom = "https://job-boards.greenhouse.io/intercom/jobs/8185627"
        details = "https://www.adzuna.com/details/5884894570"
        details_html = """
        <script type="application/ld+json">
        {"@type":"JobPosting","title":"Forward Deployed Data Scientist",
         "description":"Fin is hiring a Forward Deployed Data Scientist to work with customers on AI agents."}
        </script>
        <a href="https://www.adzuna.com/land/ad/5884894570">Apply for this job</a>
        """

        def fetch(u: str):
            if "land/ad" in u:
                return (u, "<html>awsWafCookieDomainList challenge</html>")
            return (details, details_html)

        listing = aae.extract_adzuna_listing(
            {
                "id": "fin-forward-deployed-data-scientist",
                "company": "Fin",
                "title": "Forward Deployed Data Scientist",
                "location": "South San Francisco, San Mateo County",
                "source": "adzuna",
                "source_names": ["adzuna"],
                "apply_url": details,
                "job_url": details,
                "jd_incomplete": True,
            },
            allow_playwright=True,
            playwright_unwrap_fn=lambda _u: None,
            board_search_fn=lambda _c, _t: [intercom],
            fetch_follow_fn=fetch,
        )
        self.assertEqual(listing.get("apply_url"), intercom)
        self.assertEqual(listing.get("confidence"), "high")
        self.assertEqual(listing.get("reason"), "ats_board_api")

    def test_playwright_apply_hop_accepted_despite_truncated_company(self):
        """Adzuna Apply→ATS hop must stick even when company is mangled to 'Pty'.

        Regression for pty-ai-specialist: Playwright reached catsone.com but
        Resolve discarded it as medium confidence (company-host mismatch) and
        showed 'Resolve failed: no ATS found'. Fixture mocks the hop — no live
        Mayo/Fin careers aliases.
        """
        details = "https://www.adzuna.com/details/5885913162?utm_medium=api"
        catsone = (
            "https://synergyrecruitment.catsone.com/careers/52449/"
            "jobs/16854500-AI-Specialist?utm_source=adzuna&amp;utm_medium=adzuna"
        )
        expected = catsone.replace("&amp;", "&")
        details_html = """
        <script type="application/ld+json">
        {"@type":"JobPosting","title":"AI Specialist",
         "hiringOrganization":{"@type":"Organization","name":"Pty"},
         "description":"<p>POSITION: AI &amp; Process Automation Specialist
         LOCATION: Claremont, Cape Town. Microsoft Power Automate and AI agents
         for packhouse and supply chain workflows.</p>"}
        </script>
        <a href="https://www.adzuna.com/land/ad/5885913162">Apply for this job</a>
        """
        pw_calls: list[str] = []

        def fetch(u: str):
            if "land/ad" in u:
                return (u, "<html>awsWafCookieDomainList challenge</html>")
            return (details, details_html)

        def pw_fn(u: str):
            pw_calls.append(u)
            return catsone

        listing = aae.extract_adzuna_listing(
            {
                "id": "pty-ai-specialist",
                "company": "Pty",
                "title": "AI Specialist",
                "location": "Claremont, Los Angeles County",
                "source": "adzuna",
                "source_names": ["adzuna"],
                "apply_url": details,
                "job_url": details,
                "jd_incomplete": True,
            },
            allow_playwright=True,
            playwright_unwrap_fn=pw_fn,
            board_search_fn=lambda _c, _t: [],
            fetch_follow_fn=fetch,
        )
        self.assertEqual(pw_calls, [details])
        self.assertEqual(listing.get("apply_url"), expected)
        self.assertEqual(listing.get("confidence"), "high")
        self.assertEqual(listing.get("reason"), "board_unwrap")
        self.assertNotIn("&amp;", listing.get("apply_url") or "")
        from apply_urls import is_known_ats_url

        self.assertTrue(is_known_ats_url(expected))

    def test_playwright_apply_hop_accepts_aggregator_landing(self):
        """Apply hop to LinkedIn/Jooble is resolved apply_url — not Unresolved."""
        details = "https://www.adzuna.com/details/5885913999?utm_medium=api"
        linkedin = "https://www.linkedin.com/jobs/view/4465000123"
        details_html = """
        <script type="application/ld+json">
        {"@type":"JobPosting","title":"Data Engineer",
         "hiringOrganization":{"name":"Acme"},
         "description":"<p>Build pipelines with Python and Spark for analytics.</p>"}
        </script>
        <a href="https://www.adzuna.com/land/ad/5885913999">Apply for this job</a>
        """

        def fetch(u: str):
            if "land/ad" in u:
                return (u, "<html>awsWafCookieDomainList challenge</html>")
            return (details, details_html)

        listing = aae.extract_adzuna_listing(
            {
                "id": "acme-data-engineer-az",
                "company": "Acme",
                "title": "Data Engineer",
                "source": "adzuna",
                "source_names": ["adzuna"],
                "apply_url": details,
                "job_url": details,
                "jd_incomplete": True,
            },
            allow_playwright=True,
            playwright_unwrap_fn=lambda _u: linkedin,
            board_search_fn=lambda _c, _t: [],
            fetch_follow_fn=fetch,
        )
        self.assertEqual(listing.get("apply_url"), linkedin)
        self.assertEqual(listing.get("confidence"), "high")
        self.assertEqual(listing.get("reason"), "board_unwrap")
        import resolve_apply_urls as rau

        self.assertTrue(rau.is_adzuna_apply_hop_destination_url(linkedin))
        self.assertFalse(rau.is_unwrap_destination_url(linkedin))


class AdzunaEasyApplyDetectTests(unittest.TestCase):
    """Website Easy Apply badge → reason=easy_apply (not ApplyIQ chrome alone)."""

    def _job(self, **extra):
        job = {
            "id": "az-ea-1",
            "company": "Revel Staffing",
            "title": "IT Support Specialist",
            "source": "adzuna",
            "source_names": ["adzuna"],
            "apply_url": "https://www.adzuna.com/details/5669755799",
            "job_url": "https://www.adzuna.com/details/5669755799",
            "job_description": "x",
            "jd_incomplete": True,
        }
        job.update(extra)
        return job

    def test_html_markers_badge_text_attr_and_json(self):
        self.assertTrue(
            aae.html_has_adzuna_easy_apply_markers(
                '<div class="ui-job"><h1>IT Support</h1>'
                '<span class="ui-tag">Easy Apply</span></div>'
            )
        )
        self.assertTrue(
            aae.html_has_adzuna_easy_apply_markers(
                '<div class="badges"><span>EASY APPLY</span><span>REMOTE</span></div>'
            )
        )
        self.assertTrue(
            aae.html_has_adzuna_easy_apply_markers(
                '<button class="job-badge--easy-apply" type="button">Apply</button>'
            )
        )
        self.assertTrue(
            aae.html_has_adzuna_easy_apply_markers(
                '{"id":1,"easy_apply":true,"title":"x"}'
            )
        )

    def test_html_markers_ignore_applyiq_and_jd_prose(self):
        applyiq = """
        <html><body>
        <a href="https://www.adzuna.com/apply-iq">Try ApplyIQ now</a>
        <p>Let us automatically apply to jobs for you. Apply IQ Beta.</p>
        <a href="/land/ad/1">Apply for this job</a>
        </body></html>
        """
        self.assertFalse(aae.html_has_adzuna_easy_apply_markers(applyiq))
        prose = """
        <html><body>
        <p>Are you a fit? Easy Apply now by clicking the Apply Now button
        and sending us your resume.</p>
        <a href="/land/ad/1">Apply for this job</a>
        </body></html>
        """
        self.assertFalse(aae.html_has_adzuna_easy_apply_markers(prose))
        waf = (
            "<!DOCTYPE html><html><body>"
            "<script>window.awsWafCookieDomainList</script>"
            "</body></html>"
        )
        self.assertFalse(aae.html_has_adzuna_easy_apply_markers(waf))

    def test_extract_returns_easy_apply_before_unwrap(self):
        details = "https://www.adzuna.com/details/5669755799"
        details_html = """
        <html><head>
        <script type="application/ld+json">
        {"@type":"JobPosting","title":"IT Support Specialist",
         "description":"<p>Deliver exceptional IT support across office and field
         operations with Active Directory and Microsoft 365.</p>"}
        </script>
        </head><body>
        <h1>IT Support Specialist</h1>
        <span class="ui-tag badge">Easy Apply</span>
        <a href="https://www.adzuna.com/land/ad/5669755799">Apply for this job</a>
        </body></html>
        """
        pw_calls: list[str] = []
        board_calls: list[tuple] = []

        listing = aae.extract_adzuna_listing(
            self._job(),
            allow_playwright=True,
            playwright_unwrap_fn=lambda u: pw_calls.append(u) or None,
            board_search_fn=lambda c, t: board_calls.append((c, t)) or [],
            fetch_follow_fn=lambda _u: (details, details_html),
        )
        self.assertEqual(listing.get("reason"), "easy_apply")
        self.assertEqual(listing.get("method"), "adzuna_easy_apply")
        self.assertFalse(listing.get("apply_url"))
        self.assertGreater(len(listing.get("jd_text") or ""), 40)
        self.assertEqual(pw_calls, [])
        self.assertEqual(board_calls, [])

    def test_extract_non_easy_apply_still_unwraps(self):
        gh = "https://boards.greenhouse.io/acme/jobs/99"
        details = "https://www.adzuna.com/details/123"
        details_html = f"""
        <html><head>
        <script type="application/ld+json">
        {{"@type":"JobPosting","title":"ML Engineer",
          "description":"<p>At Acme we build models. Requirements include Python,
          SQL, and production ML systems for healthcare analytics.</p>"}}
        </script>
        </head><body>
        <a href="https://www.adzuna.com/apply-iq">Try ApplyIQ</a>
        <a href="{gh}">Apply for this job</a>
        </body></html>
        """
        listing = aae.extract_adzuna_listing(
            self._job(
                company="Acme Labs",
                title="ML Engineer",
                apply_url=details,
                job_url=details,
            ),
            allow_playwright=False,
            fetch_follow_fn=lambda _u: (details, details_html),
        )
        self.assertNotEqual(listing.get("reason"), "easy_apply")
        self.assertEqual(listing.get("apply_url"), gh)
        self.assertEqual(listing.get("confidence"), "high")


class EnrichAdzunaJdFirstTests(unittest.TestCase):
    def test_enrich_adzuna_keeps_listing_jd_without_serp(self):
        from jobhunter import tasks

        snap = {
            "id": "az-enrich-1",
            "company": "Acme",
            "title": "Data Engineer",
            "source": "adzuna",
            "source_names": ["adzuna"],
            "apply_url": "https://www.adzuna.com/land/ad/55",
            "job_url": "https://www.adzuna.com/land/ad/55",
            "job_description": "x",
            "jd_incomplete": True,
            "unresolved_apply_url": True,
        }
        listing = {
            "ok": True,
            "jd_text": "About the role\n" + ("Build pipelines and models. " * 20),
            "jd_method": "adzuna_listing",
            "apply_url": None,
            "confidence": "low",
            "reason": "adzuna_jd",
            "method": "adzuna_listing",
            "message": "No company/ATS apply URL on Adzuna — kept listing JD.",
            "captcha": False,
            "followed_ats": False,
            "score": 0.0,
        }
        slim = {
            **snap,
            "has_description": True,
            "apply_resolve_status": "failed",
            "apply_resolve_reason": "no_ats_host",
        }
        with mock.patch.object(tasks, "_read_job", return_value=dict(snap)):
            with mock.patch(
                "adzuna_auto_enrich.extract_adzuna_listing",
                return_value=listing,
            ) as extract:
                with mock.patch.object(
                    tasks, "_persist_adzuna_listing", return_value=slim
                ) as persist:
                    with mock.patch.object(tasks, "run_resolve") as resolve:
                        with mock.patch.object(tasks, "run_fetch_jd") as fetch:
                            code, body = tasks.run_enrich(
                                "az-enrich-1", {"force": False}
                            )
        self.assertEqual(code, 200)
        extract.assert_called_once()
        persist.assert_called_once()
        resolve.assert_not_called()
        fetch.assert_not_called()
        self.assertTrue(body.get("jd_filled"))
        self.assertFalse(body.get("resolved"))
        self.assertEqual(body.get("jd_method"), "adzuna_listing")
        self.assertIn("listing JD", body.get("error") or "")

    def test_enrich_adzuna_easy_apply_prunes_before_open(self):
        """Easy Apply badge → soft-delete; never leave Unresolved URL in Open."""
        from jobhunter import tasks

        snap = {
            "id": "az-ea-enrich-1",
            "company": "Revel Staffing",
            "title": "IT Support Specialist",
            "source": "adzuna",
            "source_names": ["adzuna"],
            "apply_url": "https://www.adzuna.com/details/5669755799",
            "job_url": "https://www.adzuna.com/details/5669755799",
            "job_description": "x",
            "jd_incomplete": True,
            "unresolved_apply_url": True,
            "status": "discovered",
        }
        listing = {
            "ok": False,
            "jd_text": "IT support role with Active Directory and Microsoft 365.",
            "jd_method": "adzuna_html",
            "apply_url": None,
            "confidence": "low",
            "reason": "easy_apply",
            "method": "adzuna_easy_apply",
            "message": aae._ADZUNA_EASY_APPLY_MESSAGE,
            "captcha": False,
            "followed_ats": False,
            "score": 0.0,
        }
        pruned = {
            **snap,
            "status": "discovered",
            "easy_apply": True,
            "apply_kind": "easy_apply",
            "apply_resolve_status": "easy_apply",
        }
        with mock.patch.object(tasks, "_read_job", return_value=dict(snap)):
            with mock.patch(
                "adzuna_auto_enrich.extract_adzuna_listing",
                return_value=listing,
            ) as extract:
                with mock.patch.object(
                    tasks, "_prune_easy_apply_job", return_value=pruned
                ) as prune, mock.patch.object(
                    tasks, "_persist_adzuna_listing"
                ) as persist, mock.patch.object(
                    tasks, "_write_jd_to_job", return_value=pruned
                ):
                    with mock.patch.object(tasks, "run_resolve") as resolve:
                        with mock.patch.object(tasks, "run_fetch_jd") as fetch:
                            code, body = tasks.run_enrich(
                                "az-ea-enrich-1", {"force": False}
                            )
        self.assertEqual(code, 200)
        extract.assert_called_once()
        prune.assert_called_once()
        persist.assert_not_called()
        resolve.assert_not_called()
        fetch.assert_not_called()
        self.assertFalse(body.get("pruned"))
        self.assertTrue(body.get("easy_apply"))
        self.assertEqual(body.get("reason"), "easy_apply")
        self.assertEqual((body.get("job") or {}).get("status"), "discovered")


class AdzunaApplyHrefPolicyTests(unittest.TestCase):
    """Any Apply-button destination is kept. Easy Apply is tagged, not deleted.

    "no ATS found" is not the outcome when an Apply href exists.
    """

    def _job(self, **extra):
        job = {
            "id": "az-apply-href",
            "company": "UMB Bank",
            "title": "AI Cloud Data Scientist",
            "source": "adzuna",
            "source_names": ["adzuna"],
            "apply_url": "https://www.adzuna.com/details/1",
            "job_url": "https://www.adzuna.com/details/1",
            "jd_incomplete": True,
        }
        job.update(extra)
        return job

    def _listing(self, dest: str, *, html_extra: str = ""):
        details = "https://www.adzuna.com/details/1"
        html = f"""
        <html><head>
        <script type="application/ld+json">
        {{"@type":"JobPosting","title":"AI Cloud Data Scientist",
          "description":"<p>Build cloud data models with Python and SQL for
          production analytics across banking teams.</p>"}}
        </script>
        </head><body>
        <a href="https://www.linkedin.com/jobs/view/999">See similar jobs</a>
        <a href="{dest}" data-js="apply">Apply for this job</a>
        {html_extra}
        </body></html>
        """

        def fetch(u: str):
            if "land/ad" in u or "example.test" in u or "myworkdayjobs" in u or "umb.com" in u:
                return (u, "<html><title>dest</title></html>")
            return (details, html)

        return aae.extract_adzuna_listing(
            self._job(),
            allow_playwright=False,
            board_search_fn=lambda *_a: [],
            fetch_follow_fn=fetch,
        )

    def test_non_ats_company_apply_href_kept(self):
        dest = "https://www.umb.com/about/apply-now?req=99"
        listing = self._listing(dest)
        self.assertEqual(listing.get("apply_url"), dest)
        self.assertEqual(listing.get("confidence"), "high")
        self.assertNotEqual(listing.get("reason"), "no_ats_host")

    def test_workday_apply_href_kept(self):
        dest = (
            "https://workday.wd5.myworkdayjobs.com/en-US/Workday/job/"
            "USA-GA-Atlanta/Software-Development-Engineer---AI-Tools_JR-0108295-1"
        )
        listing = self._listing(dest)
        self.assertEqual(listing.get("apply_url"), dest)
        self.assertEqual(listing.get("confidence"), "high")
        self.assertNotEqual(listing.get("reason"), "no_ats_host")

    def test_easy_apply_still_pruned(self):
        details = "https://www.adzuna.com/details/1"
        html = """
        <html><body>
        <span class="ui-tag">Easy Apply</span>
        <a href="https://www.umb.com/about/apply-now?req=99" data-js="apply">Apply</a>
        </body></html>
        """
        listing = aae.extract_adzuna_listing(
            self._job(),
            allow_playwright=False,
            fetch_follow_fn=lambda _u: (details, html),
        )
        self.assertEqual(listing.get("reason"), "easy_apply")
        self.assertFalse(listing.get("apply_url"))

    def test_waf_hop_is_not_no_ats_found(self):
        details = "https://www.adzuna.com/details/5890202889"
        land = "https://www.adzuna.com/land/ad/5890202889?aztt=token"
        html = f"""
        <html><head>
        <script type="application/ld+json">
        {{"@type":"JobPosting","title":"Software Development Engineer - AI Tools",
          "description":"<p>Build AI platform layers and LLM gateways for
          internal developer tools.</p>"}}
        </script>
        </head><body>
        <a href="{land}" data-js="apply">Apply for this job</a>
        </body></html>
        """

        def fetch(u: str):
            if "land/ad" in u:
                return (u, "<html><script>window.awsWafCookieDomainList</script></html>")
            return (details, html)

        listing = aae.extract_adzuna_listing(
            self._job(
                company="Workday",
                title="Software Development Engineer - AI Tools",
                apply_url=details,
                job_url=details,
            ),
            allow_playwright=False,
            board_search_fn=lambda *_a: [],
            fetch_follow_fn=fetch,
        )
        self.assertFalse(listing.get("apply_url"))
        self.assertEqual(listing.get("reason"), "challenge")
        self.assertNotEqual(listing.get("reason"), "no_ats_host")
        self.assertIn("adzuna.com", str(listing.get("wall_host") or ""))

    def test_skip_tracker_uses_ats_without_fetch(self):
        calls: list[str] = []
        dest = "https://boards.greenhouse.io/workday/jobs/1"

        def fetch(u: str):
            calls.append(u)
            return (u, "<html></html>")

        listing = aae.extract_adzuna_listing(
            self._job(
                company="Workday",
                title="Software Development Engineer - AI Tools",
                job_description="Build AI platform layers for internal tools. " * 8,
            ),
            allow_playwright=False,
            skip_tracker=True,
            fetch_follow_fn=fetch,
            board_search_fn=lambda *_a: [dest],
        )
        self.assertFalse(any("adzuna" in u or "appcast" in u for u in calls))
        self.assertEqual(listing.get("apply_url"), dest)
        self.assertEqual(listing.get("reason"), "ats_board_api")
        self.assertNotEqual(listing.get("reason"), "challenge")

    def test_skip_tracker_miss_is_not_a_new_wall(self):
        listing = aae.extract_adzuna_listing(
            self._job(job_description="Build models and pipelines for analytics. " * 8),
            allow_playwright=False,
            skip_tracker=True,
            fetch_follow_fn=lambda u: (u, "<html></html>"),
            board_search_fn=lambda *_a: [],
        )
        self.assertEqual(listing.get("reason"), "tracker_backed_off")
        self.assertNotEqual(listing.get("reason"), "challenge")
        self.assertNotEqual(listing.get("reason"), "no_ats_host")
        self.assertFalse(listing.get("captcha"))

    def test_ats_url_in_listing_jd_resolves(self):
        dest = "https://boards.greenhouse.io/acme/jobs/42"
        details = "https://www.adzuna.in/details/1"
        html = """
        <html><head>
        <script type="application/ld+json">
        {"@type":"JobPosting","title":"AI Cloud Data Scientist",
          "description":"<p>Apply at https://boards.greenhouse.io/acme/jobs/42 for this role building models.</p>"}
        </script>
        </head><body>
        <a href="https://www.adzuna.in/land/ad/1" data-js="apply">Apply</a>
        </body></html>
        """

        def fetch(u: str):
            if "land/ad" in u:
                return (u, "<html><script>window.awsWafCookieDomainList</script></html>")
            return (details, html)

        listing = aae.extract_adzuna_listing(
            self._job(apply_url=details, job_url=details, company="Acme"),
            allow_playwright=False,
            board_search_fn=lambda *_a: [],
            fetch_follow_fn=fetch,
        )
        self.assertEqual(listing.get("apply_url"), dest)
        self.assertNotEqual(listing.get("reason"), "challenge")
        self.assertIn(listing.get("reason"), ("ats_in_jd", "board_unwrap"))

    def test_ats_url_in_stored_jd_resolves_without_tracker(self):
        dest = "https://boards.greenhouse.io/acme/jobs/42"
        listing = aae.extract_adzuna_listing(
            self._job(
                company="Acme",
                job_description=f"Apply at {dest} to build ranking models and pipelines. " * 3,
            ),
            allow_playwright=False,
            skip_tracker=True,
            fetch_follow_fn=lambda u: (u, "<html></html>"),
            board_search_fn=lambda *_a: [],
        )
        self.assertEqual(listing.get("apply_url"), dest)
        self.assertEqual(listing.get("reason"), "ats_in_jd")

    def test_waf_hop_keeps_playwright_apply_dest(self):
        """Bot-walled /land/ad/ still stores the click destination, not no ATS."""
        details = "https://www.adzuna.com/details/5890202889"
        land = "https://www.adzuna.com/land/ad/5890202889?aztt=token"
        dest = "https://www.umb.com/about/apply-now?req=99"
        html = f"""
        <html><head>
        <script type="application/ld+json">
        {{"@type":"JobPosting","title":"AI Cloud Data Scientist",
          "description":"<p>Build cloud data models with Python and SQL.</p>"}}
        </script>
        </head><body>
        <a href="{land}" data-js="apply">Apply for this job</a>
        </body></html>
        """
        board_calls: list[str] = []

        def fetch(u: str):
            if "land/ad" in u:
                return (u, "<html><script>window.awsWafCookieDomainList</script></html>")
            return (details, html)

        listing = aae.extract_adzuna_listing(
            self._job(apply_url=details, job_url=details),
            allow_playwright=True,
            playwright_unwrap_fn=lambda _u: dest,
            board_search_fn=lambda *_a: board_calls.append("board") or [],
            fetch_follow_fn=fetch,
        )
        self.assertEqual(listing.get("apply_url"), dest)
        self.assertEqual(listing.get("confidence"), "high")
        self.assertNotEqual(listing.get("reason"), "no_ats_host")
        self.assertEqual(listing.get("method"), "playwright_unwrap")

    def test_persist_keeps_challenge_reason(self):
        from jobhunter import tasks

        captured: dict = {}

        def fake_persist(jid, scored):
            captured["scored"] = dict(scored)
            return {"id": jid, "apply_resolve_reason": scored.get("reason")}

        with mock.patch(
            "resolve_apply_urls.persist_job_resolution", side_effect=fake_persist
        ):
            tasks._persist_adzuna_listing(
                "workday-software-development-engineer-ai-tools-2",
                {
                    "apply_url": None,
                    "confidence": "low",
                    "reason": "challenge",
                    "message": "Bot check / challenge page — stopped (never solve CAPTCHA).",
                    "jd_text": "",
                },
            )
        self.assertEqual(captured["scored"]["reason"], "challenge")
        self.assertNotEqual(captured["scored"]["reason"], "no_ats_host")


if __name__ == "__main__":
    unittest.main()
