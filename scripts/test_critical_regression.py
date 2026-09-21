#!/usr/bin/env python3
"""Fast product-regression contracts (offline, no live Chrome / CAPTCHA / PII).

Pins the surfaces that must fail the critical suite when someone breaks
PartyRock generate, resume fit, resolve, fill safety, store, or dashboard
APIs. Live signed-in PartyRock / headed fill stay in thorough / manual.
"""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "dashboard"))
sys.path.insert(0, str(ROOT / "scripts" / "fastfill"))


def _src(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8")


class _TextBox:
    def __init__(self, text: str):
        self._text = text

    def inner_text(self, timeout: int = 1500) -> str:
        return self._text


class _FakePage:
    def __init__(self, text: str):
        self._text = text

    def locator(self, _sel: str) -> _TextBox:
        return _TextBox(self._text)


class PartyRockContracts(unittest.TestCase):
    def test_sign_in_wall_and_404_are_hard_blockers(self) -> None:
        import tailor_resume as tr

        signin = tr.partyrock_page_blocker(
            _FakePage("Sign in to join the party to continue.")
        )
        self.assertIsNotNone(signin)
        self.assertIn("sign-in wall", signin.lower())
        self.assertIn("never wipe", signin.lower())

        missing = tr.partyrock_page_blocker(
            _FakePage("Error 404, Flow not found")
        )
        self.assertIsNotNone(missing)
        self.assertIn("404", missing)

        logged_out = tr.partyrock_page_blocker(
            _FakePage("Join PartyRock for educators and AI fluency")
        )
        self.assertIsNotNone(logged_out)
        self.assertIn("logged out", logged_out.lower())

        ok = tr.partyrock_page_blocker(
            _FakePage("Paste the complete job description here")
        )
        self.assertIsNone(ok)

    def test_cdp_wait_retries_refused_then_succeeds(self) -> None:
        from partyrock_tabs import wait_cdp_ready

        calls = {"n": 0}

        def fake_json(*_a, **_k):
            calls["n"] += 1
            if calls["n"] < 2:
                raise OSError(10061, "refused")
            return {"Browser": "Chrome/152"}

        with mock.patch("partyrock_tabs.cdp_json", fake_json):
            self.assertTrue(wait_cdp_ready(timeout_s=1.0, sleep_s=0.01))
        self.assertGreaterEqual(calls["n"], 2)

    def test_testing_url_stays_distinct_from_real(self) -> None:
        from partyrock_config import partyrock_url

        real = partyrock_url(test_mode=False)
        test = partyrock_url(test_mode=True)
        self.assertNotEqual(real, test)
        self.assertIn("Ultron-Resume-v3", real)
        self.assertIn("Testing", test)
        self.assertNotIn("Testing", Path(real).name)


class ResumePipelineContracts(unittest.TestCase):
    def test_tailor_pipeline_compiles_then_fits_then_parks_resume_ready(self) -> None:
        src = _src("dashboard/fill_engine.py")
        body = src.split("def _run_tailor_then_fill_body", 1)[1]
        self.assertIn("TECTONIC_BIN", body)
        self.assertIn('"-o", str(resume_tex.parent)', body)
        self.assertIn("_persist_compiled_resume_after_tectonic", body)
        self.assertIn("fit_resume_pages.py", body)
        self.assertIn("def _complete_resume_only", src)
        complete = src.split("def _complete_resume_only", 1)[1].split("\ndef ", 1)[0]
        self.assertIn('status="resume_ready"', complete)
        self.assertIn("Never starts fill", complete)

    def test_post_tectonic_persist_does_not_orphan_stuck_before_fit(self) -> None:
        src = _src("dashboard/fill_engine.py")
        persist = src.split("def _persist_compiled_resume_after_tectonic", 1)[1].split(
            "\ndef ", 1
        )[0]
        self.assertIn("Stay in tailoring until the pipeline parks on resume_ready", persist)
        self.assertIn("false-stucks", persist)

    def test_fit_resume_strips_em_dashes_keeps_hyphens(self) -> None:
        import importlib.util

        path = ROOT / "scripts" / "fit_resume_pages.py"
        spec = importlib.util.spec_from_file_location("jh_fit_resume_pages", path)
        assert spec and spec.loader
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        out, n = mod.strip_latex_dashes("Led X---Y; co-op")
        self.assertGreaterEqual(n, 1)
        self.assertIn("Led X Y", out)
        self.assertIn("co-op", out)


class ResolveAndStoreContracts(unittest.TestCase):
    def test_http_jobs_list_is_stamp_only(self) -> None:
        jobs = _src("dashboard/http_jobs.py")
        self.assertIn("GET /api/jobs is stamp-only", jobs)
        self.assertIn("never opens jd_full.txt", jobs)
        self.assertIn("/api/jobs/search", jobs)
        law = _src("dashboard/jobs_list.py")
        self.assertIn("never open resumes/<id>/jd_full.txt", law)
        self.assertIn("def handle_get_jobs", jobs)
        from jobs_list import _stamp_only_jd_loader

        self.assertEqual(_stamp_only_jd_loader({"id": "x", "description": "secret"}), "")

    def test_store_submit_answer_returns_command_http_starts_thread(self) -> None:
        store = _src("dashboard/jobs_store.py")
        chunk = store.split("def submit_job_answer", 1)[1].split("\ndef ", 1)[0]
        self.assertNotIn("threading.Thread", chunk)
        http = _src("dashboard/http_jobs.py")
        self.assertIn("def _run_submit_followup", http)
        self.assertIn("target=run_tailor_then_fill", http.replace(" ", ""))

    def test_status_payload_includes_linkedin_resolve_keys(self) -> None:
        src = _src("dashboard/server.py")
        self.assertIn('"linkedin_resolve": linkedin_resolve_session_status()', src)
        fn = src.split("def linkedin_resolve_session_status", 1)[1].split(
            "\ndef ", 1
        )[0]
        for key in ("session_ready", "cdp_up", "cdp_li_at", "cookies_readable"):
            self.assertIn(f'"{key}"', fn)
        self.assertIn("status_dict", fn)
        self.assertIn("drain_status_for_api", fn)
        self.assertIn('payload["drain"]', fn)

    def test_resolve_apply_enqueues_and_skips_easy_apply(self) -> None:
        jobs = _src("dashboard/http_jobs.py")
        self.assertIn("def _handle_resolve_apply", jobs)
        self.assertIn('_try_enqueue_job_action(self, "resolve-apply"', jobs)
        self.assertIn("is_easy_apply_job", jobs)
        self.assertIn("apply_url_is_accepted_hop_destination", jobs)
        enrich = _src("dashboard/http_enrich.py")
        self.assertIn("202", enrich)
        self.assertIn("work-queue", enrich)


class FillSafetyContracts(unittest.TestCase):
    def test_button_gate_refuses_final_submit(self) -> None:
        from button_gate import gate_click, gate_resolved_click

        for label in (
            "Submit Application",
            "Submit",
            "I Agree and Submit",
            "Review and Submit",
        ):
            gate = gate_click(label)
            self.assertFalse(gate.get("ok"), label)
        apply_now = gate_click("Apply Now")
        self.assertTrue(apply_now.get("ok"), apply_now)
        widened = gate_resolved_click("Apply", actual_label="Apply and Submit")
        self.assertFalse(widened.get("ok"), widened)

    def test_dummy_profile_is_obviously_fixture(self) -> None:
        from field_map import DUMMY_PROFILE

        self.assertEqual(DUMMY_PROFILE["personal"]["full_name"], "Test Dummy")
        self.assertEqual(DUMMY_PROFILE["experience"]["current_company"], "Example Corp")
        self.assertIn("test-dummy", DUMMY_PROFILE["links"]["github"])

    def test_fast_fill_report_hardcodes_never_submit(self) -> None:
        src = _src("scripts/fastfill/fast_fill.py")
        self.assertIn('"never_submit": True', src)
        self.assertIn('assert report.get("never_submit") is True', src)
        self.assertIn("refuse to write report without never_submit", src)


class DesktopSyncContracts(unittest.TestCase):
    def test_mac_desktop_sync_fast_path_flags_exist(self) -> None:
        src = _src("scripts/sync_resumes_to_mac_desktop.py")
        self.assertIn("--fast", src)
        self.assertIn("def sync_job_immediate", src)
        self.assertIn("ROOT_DESKTOP_STATUSES", src)
        self.assertIn("resume_ready", src)


class CaptchaAndReadyContracts(unittest.TestCase):
    def test_captcha_never_solved_human_gate_only(self) -> None:
        from captcha_pause import CAPTCHA_BLOCKERS, CAPTCHA_WAIT_MESSAGE

        self.assertTrue(CAPTCHA_WAIT_MESSAGE.startswith("CAPTCHA detected"))
        self.assertIn("click Continue", CAPTCHA_WAIT_MESSAGE)
        self.assertIn("captcha", CAPTCHA_BLOCKERS)
        pause = _src("scripts/fastfill/captcha_pause.py")
        self.assertIn("Never solve CAPTCHA", pause)
        self.assertIn("never auto-solves", pause)
        engine = _src("dashboard/fill_engine.py")
        self.assertIn('"blocked_captcha"', engine)
        self.assertNotIn("solve captcha", engine.lower())

    def test_load_profile_defaults_to_dummy_without_triple_opt_in(self) -> None:
        from field_map import DUMMY_PROFILE, is_real_profile_mode, load_profile

        env = {
            k: v
            for k, v in os.environ.items()
            if k not in ("FASTFILL_ALLOW_REAL", "FASTFILL_REAL_PROFILE", "TEST_MODE")
        }
        with mock.patch.dict(os.environ, env, clear=True):
            self.assertFalse(is_real_profile_mode())
            profile, _addr, is_dummy = load_profile()
        self.assertTrue(is_dummy)
        self.assertIs(profile, DUMMY_PROFILE)
        self.assertEqual(profile["personal"]["full_name"], "Test Dummy")

    def test_ready_for_review_is_terminal_stop_not_submit(self) -> None:
        src = _src("dashboard/fill_engine.py")
        self.assertIn('"ready_for_review"', src)
        self.assertIn("Never starts fill", src)
        self.assertIn("never_submit", _src("scripts/fastfill/fast_fill.py"))
        report = _src("dashboard/test_ready_from_fill_report.py")
        self.assertIn("_report_allows_ready", report)

    def test_field_skip_and_readback_contracts(self) -> None:
        from verified_select import value_matches_readback

        self.assertTrue(value_matches_readback("Test Dummy", "Test Dummy"))
        self.assertFalse(value_matches_readback("Test Dummy", "Type here..."))
        self.assertFalse(value_matches_readback("Test Dummy", ""))
        src = _src("scripts/fastfill/fast_fill.py")
        self.assertIn("def _skip_already_filled_type", src)
        self.assertIn("already_correct_skip", src)
        self.assertIn("_value_matches_readback", src)


class StoreSearchTombstoneContracts(unittest.TestCase):
    def test_jobs_search_is_not_stamp_list(self) -> None:
        jobs = _src("dashboard/http_jobs.py")
        self.assertIn('parts == ["api", "jobs", "search"]', jobs)
        self.assertIn("GET /api/jobs is stamp-only", jobs)
        self.assertIn("search_jobs", jobs)
        list_mod = _src("dashboard/jobs_list.py")
        self.assertIn("/api/jobs/search", list_mod)

    def test_http_jobs_etag_and_work_queue_poll(self) -> None:
        jobs = _src("dashboard/http_jobs.py")
        self.assertIn("ETag", jobs)
        self.assertIn("If-None-Match", jobs)
        self.assertIn("304", jobs)
        enrich = _src("dashboard/http_enrich.py")
        self.assertIn('parts[0:2] != ["api", "work-queue"]', enrich)
        self.assertIn("public_task_view", enrich)
        ops = _src("dashboard/http_ops.py")
        self.assertIn('parts == ["api", "status"]', ops)

    def test_filters_snapshot_static_maps_js(self) -> None:
        static = _src("dashboard/http_static.py")
        self.assertIn('name == "filters_snapshot.js"', static)
        snap = ROOT / "dashboard" / "static" / "filters_snapshot.js"
        self.assertTrue(snap.is_file())
        text = snap.read_text(encoding="utf-8")
        self.assertIn("SENIORITY_EXCLUDE_RE", text)
        self.assertIn("DISCOVERY_SOURCE_CATALOG", text)
        self.assertNotIn("hirist", text)
        self.assertNotIn("cutshort", text)
        py = _src("scripts/discovery_filters.py")
        self.assertIn("SENIORITY_EXCLUDE_RE", py)
        self.assertIn("def write_filters_snapshot", py)

    def test_blocked_urls_tombstone_keys(self) -> None:
        src = _src("scripts/blocked_urls.py")
        self.assertIn("tombstones", src)
        self.assertIn("def block_deleted_jobs_batch", src)
        self.assertIn("keep_tombstone", src)


class DiscoverQualifyContracts(unittest.TestCase):
    def test_seniority_and_location_prune(self) -> None:
        from discovery_filters import is_clearly_non_us_location, is_excluded_title

        self.assertTrue(is_excluded_title("Director of Data Science"))
        self.assertTrue(is_excluded_title("VP Engineering"))
        self.assertFalse(is_excluded_title("Senior Machine Learning Engineer"))
        self.assertTrue(is_clearly_non_us_location("Bengaluru, India"))
        self.assertTrue(is_clearly_non_us_location("Toronto, ON"))
        self.assertFalse(is_clearly_non_us_location("New York, NY"))

    def test_adzuna_gate_and_ats_url_acceptance(self) -> None:
        from apply_urls import (
            apply_url_is_accepted_hop_destination,
            is_known_ats_url,
        )
        import adzuna_auto_enrich as aae

        self.assertTrue(is_known_ats_url("https://boards.greenhouse.io/acme/jobs/1"))
        self.assertTrue(is_known_ats_url("https://jobs.lever.co/acme/abc"))
        self.assertFalse(
            apply_url_is_accepted_hop_destination(
                "https://www.linkedin.com/jobs/view/123"
            )
        )
        self.assertTrue(
            apply_url_is_accepted_hop_destination(
                "https://boards.greenhouse.io/acme/jobs/1"
            )
        )
        from resolve_apply_urls import is_adzuna_apply_hop_destination_url

        # Adzuna Apply hop may land on Indeed/Dice — that destination is valid.
        self.assertTrue(
            is_adzuna_apply_hop_destination_url("https://www.indeed.com/viewjob?jk=1")
        )
        self.assertTrue(
            is_adzuna_apply_hop_destination_url("https://www.dice.com/job-detail/abc")
        )
        self.assertFalse(
            is_adzuna_apply_hop_destination_url("https://www.adzuna.com/details/123")
        )
        self.assertFalse(
            is_adzuna_apply_hop_destination_url("https://www.adzuna.com/land/ad/123")
        )
        self.assertFalse(
            apply_url_is_accepted_hop_destination("https://www.adzuna.com/details/123")
        )
        job = {
            "id": "az-1",
            "status": "discovered",
            "source_names": ["adzuna_us"],
            "apply_url": "https://www.adzuna.com/details/123",
            "job_description": "x",
            "jd_incomplete": True,
        }
        self.assertFalse(aae.should_auto_enrich_adzuna_job(job))
        job["adzuna_auto_enrich_pending"] = True
        self.assertTrue(aae.should_auto_enrich_adzuna_job(job))


class DashCleanupAndPostedDateContracts(unittest.TestCase):
    def test_dash_cleanup_strips_em_dash_keeps_hyphen(self) -> None:
        sys.path.insert(0, str(ROOT / "scripts"))
        from dash_cleanup import strip_dash_separators

        out, n = strip_dash_separators("Acme—Corp co-op")
        self.assertGreaterEqual(n, 1)
        self.assertIn("Acme Corp", out)
        self.assertIn("co-op", out)
        self.assertNotIn("\u2014", out)

    def test_relative_hours_posted_date(self) -> None:
        from datetime import datetime, timezone

        from posted_date import relative_posted_approx

        now = datetime(2026, 9, 18, 15, 0, 0, tzinfo=timezone.utc)
        self.assertEqual(
            relative_posted_approx("<span>Posted 5h ago</span>", now=now),
            "2026-09-18T10:00:00Z",
        )


class QueueWorkerLifecycleContracts(unittest.TestCase):
    def test_json_queue_enqueue_claim_complete(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            qfile = Path(td) / "work_queue.json"
            with mock.patch.dict(
                os.environ,
                {"JOBS_STORE": "json", "JOBHUNTER_QUEUE_FILE": str(qfile)},
            ), mock.patch("jobhunter.queue._use_sqlite", return_value=False):
                from jobhunter import queue as wq

                tid = wq.enqueue("enrich", "job-1", {"force": False})
                self.assertGreaterEqual(tid, 1)
                task = wq.claim_next(["enrich"])
                self.assertIsNotNone(task)
                assert task is not None
                self.assertEqual(task["id"], tid)
                self.assertEqual(task["status"], "running")
                wq.complete(tid, ok=True, result={"queued": True}, http_status=200)
                got = wq.get_task(tid)
                assert got is not None
                self.assertEqual(got["status"], "done")
                view = wq.public_task_view(got)
                assert view is not None
                self.assertTrue(view["done"])
                self.assertNotIn("payload", view)

    def test_poll_pref_missing_file_defaults_enabled(self) -> None:
        from jobhunter.poll_pref import read_poll_enabled, write_poll_enabled

        with tempfile.TemporaryDirectory() as td:
            logs = Path(td)
            self.assertTrue(read_poll_enabled(logs))
            write_poll_enabled(False, logs=logs)
            self.assertFalse(read_poll_enabled(logs))
            write_poll_enabled(True, logs=logs)
            self.assertTrue(read_poll_enabled(logs))

    def test_health_payload_shape_keys(self) -> None:
        src = _src("jobhunter/health.py")
        for key in (
            "ok",
            "status",
            "degraded_reasons",
            "roles",
            "queue",
            "jobs_db_exists",
        ):
            self.assertIn(f'"{key}"', src)
        self.assertIn("def health_payload", src)

    def test_roles_unknown_rejected(self) -> None:
        from jobhunter import roles

        with self.assertRaises(ValueError):
            roles.write_heartbeat("not-a-role")


if __name__ == "__main__":
    unittest.main(verbosity=2)
