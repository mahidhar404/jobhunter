#!/usr/bin/env python3
"""Unit tests for configurable dashboard pruning."""
from __future__ import annotations

import json
import sys
import tempfile
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "dashboard"))
sys.path.insert(0, str(ROOT / "scripts"))

import jobs_lock  # noqa: E402
import server as srv  # noqa: E402


@contextmanager
def _isolated_jobs_file(jobs_file: Path, *extra_patches):
    """Force JSON-file jobs store so sweeps don't touch the live SQLite DB."""
    import contextlib

    with contextlib.ExitStack() as stack:
        stack.enter_context(mock.patch.object(srv, "JOBS_FILE", jobs_file))
        stack.enter_context(
            mock.patch.object(srv, "JOBS_LOCK_FILE", jobs_file.with_suffix(".json.lock"))
        )
        stack.enter_context(
            mock.patch.object(srv, "_jl_use_jobs_db", return_value=False)
        )
        stack.enter_context(
            mock.patch.object(jobs_lock, "use_jobs_db", return_value=False)
        )
        stack.enter_context(
            mock.patch.object(srv, "block_deleted_job", return_value=[])
        )
        for cm in extra_patches:
            stack.enter_context(cm)
        yield


def test_prune_subset_moves_only_selected_reason() -> None:
    jobs = {
        "jobs": [
            {
                "id": "manager",
                "title": "Engineering Manager",
                "location": "New York, NY",
                "status": "discovered",
                "apply_url": "https://example.com/manager",
            },
            {
                "id": "canada",
                "title": "Data Scientist",
                "location": "Toronto, Canada",
                "status": "discovered",
                "apply_url": "https://example.com/canada",
            },
            {
                "id": "started",
                "title": "Engineering Manager",
                "location": "New York, NY",
                "status": "tailoring",
                "apply_url": "https://example.com/started",
            },
        ]
    }
    with tempfile.TemporaryDirectory() as td:
        jobs_file = Path(td) / "jobs.json"
        jobs_file.write_text(json.dumps(jobs))
        with _isolated_jobs_file(jobs_file):
            moved, by_reason = srv._auto_delete_sweep_once({"non_us_location"})
            saved = json.loads(jobs_file.read_text())["jobs"]

    by_id = {job["id"]: job for job in saved}
    # Always-on union also prunes management_track even when only non_us asked.
    assert moved == 2
    assert by_reason["non_us_location"] == 1
    assert by_reason["management_track"] == 1
    assert by_id["canada"]["status"] == "deleted"
    assert by_id["canada"]["deleted_reason"] == "non_us_location"
    assert by_id["manager"]["status"] == "deleted"
    assert by_id["manager"]["deleted_reason"] == "management_track"
    assert by_id["started"]["status"] == "tailoring"


def test_anduril_us_person_ts_sweep_prunes_and_tags() -> None:
    """Full JD (not truncated preview) drives US Person + obtain-TS prune and chips."""
    jd = (
        "U.S. Person status is required as this position needs to access "
        "export controlled data. Eligibility to obtain/maintain a US Top Secret "
        "clearance is also desirable."
    )
    jobs = {
        "jobs": [
            {
                "id": "anduril-ml-infra",
                "title": "Software Engineer - ML Infrastructure",
                "company": "Anduril",
                "location": "Costa Mesa, CA, US",
                "status": "discovered",
                "job_description": (
                    "Anduril intro … [full text in resumes/<id>/jd_full.txt]"
                ),
                "apply_url": "https://example.com/anduril-ml",
            },
            {
                "id": "keep-sponsor",
                "title": "ML Engineer",
                "company": "Acme",
                "location": "Remote, US",
                "status": "discovered",
                "job_description": "We are unable to sponsor visas for this role.",
                "apply_url": "https://example.com/keep-sponsor",
            },
        ]
    }
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        jobs_file = root / "jobs.json"
        jobs_file.write_text(json.dumps(jobs))
        jd_dir = root / "anduril-ml-infra"
        jd_dir.mkdir()
        (jd_dir / "jd_full.txt").write_text(jd, encoding="utf-8")
        with _isolated_jobs_file(
            jobs_file,
            mock.patch.object(srv, "RESUMES_DIR", root),
        ):
            moved, _by = srv._auto_delete_sweep_once(
                {"clearance_or_intel", "citizenship_or_greencard"}
            )
            saved = json.loads(jobs_file.read_text())["jobs"]

    by_id = {job["id"]: job for job in saved}
    assert moved == 1
    assert by_id["anduril-ml-infra"]["status"] == "deleted"
    assert by_id["anduril-ml-infra"]["deleted_reason"] in (
        "clearance_or_intel",
        "citizenship_or_greencard",
    )
    assert by_id["anduril-ml-infra"]["clearance"] is True
    assert by_id["anduril-ml-infra"]["us_person"] is True
    assert by_id["keep-sponsor"]["status"] == "discovered"
    assert by_id["keep-sponsor"]["clearance"] is False
    assert by_id["keep-sponsor"]["us_person"] is False


def test_prune_settings_round_trip_and_defaults() -> None:
    with tempfile.TemporaryDirectory() as td:
        settings_file = Path(td) / "prune_settings.json"
        with mock.patch.object(srv, "PRUNE_SETTINGS_FILE", settings_file):
            defaults = srv.load_prune_settings()
            assert defaults["interval_s"] == 0
            assert set(defaults["reasons"]) == set(srv.DEFAULT_PRUNE_REASONS)
            assert "unresolved_apply_url" not in defaults["reasons"]

            saved = srv.save_prune_settings({
                "interval_s": 3600,
                "reasons": ["clearance_or_intel", "non_us_location"],
            })
            reloaded = srv.load_prune_settings()

    assert saved == reloaded
    assert reloaded["interval_s"] == 3600
    assert set(srv.ALWAYS_ON_PRUNE_REASONS).issubset(reloaded["reasons"])
    assert "clearance_or_intel" in reloaded["reasons"]
    assert "unresolved_apply_url" not in reloaded["reasons"]


def test_prune_settings_ignores_legacy_staffing_reason() -> None:
    """Staffing is keep+tag — retired prune code must not wipe settings."""
    with tempfile.TemporaryDirectory() as td:
        settings_file = Path(td) / "prune_settings.json"
        settings_file.write_text(json.dumps({
            "interval_s": 86400,
            "reasons": [
                "management_track",
                "staffing",
                "stale_listing",
            ],
        }))
        with mock.patch.object(srv, "PRUNE_SETTINGS_FILE", settings_file):
            loaded = srv.load_prune_settings()
    assert "staffing" not in loaded["reasons"]
    assert set(srv.ALWAYS_ON_PRUNE_REASONS).issubset(loaded["reasons"])
    assert "management_track" in loaded["reasons"]
    assert "stale_listing" in loaded["reasons"]
    assert "non_us_location" in loaded["reasons"]
    assert "staffing" not in srv.PRUNE_REASON_CODES
    assert "staffing" not in srv.AUTO_PRUNE_REASONS


def test_sweep_prunes_intern_not_c2c_or_staffing() -> None:
    """Excluded job types (intern) still prune; C2C/staffing stay Open."""
    jobs = {
        "jobs": [
            {
                "id": "intern",
                "title": "ML Intern",
                "company": "Acme Labs",
                "location": "Remote, US",
                "status": "discovered",
                "job_type": "intern",
                "apply_url": "https://example.com/intern",
            },
            {
                "id": "c2c",
                "title": "Data Engineer",
                "company": "Acme Labs",
                "location": "Remote, US",
                "status": "discovered",
                "job_type": "contract",
                "apply_url": "https://example.com/c2c",
            },
            {
                "id": "agency",
                "title": "ML Engineer",
                "company": "Insight Global",
                "location": "Austin, TX",
                "status": "discovered",
                "apply_url": "https://example.com/agency",
            },
        ]
    }
    with tempfile.TemporaryDirectory() as td:
        jobs_file = Path(td) / "jobs.json"
        jobs_file.write_text(json.dumps(jobs))
        with _isolated_jobs_file(jobs_file):
            # Only a configurable reason selected — intern still sweeps via
            # always-on contract code; C2C/staffing must not.
            moved, by_reason = srv._auto_delete_sweep_once({"non_us_location"})
            saved = json.loads(jobs_file.read_text())["jobs"]

    by_id = {job["id"]: job for job in saved}
    assert by_id["intern"]["status"] == "deleted"
    assert by_id["intern"]["deleted_reason"] == "contract"
    assert by_id["c2c"]["status"] == "discovered"
    assert by_id["agency"]["status"] == "discovered"
    assert by_reason.get("contract") == 1
    assert moved == 1
    assert "staffing" not in srv.PRUNE_REASON_CODES
    assert "contract" not in srv.PRUNE_REASON_CODES


def test_prune_ui_has_no_staffing_or_c2c_checkbox() -> None:
    # Prune options live on the Discovery toolbar (built in app.js).
    js = (ROOT / "dashboard" / "static" / "app.js").read_text(encoding="utf-8")
    html = (ROOT / "dashboard" / "static" / "index.html").read_text(encoding="utf-8")
    # Header no longer hosts the prune popover.
    assert 'id="prune-wrap"' not in html
    assert 'id="prune-popover"' not in html
    assert "toggleDiscoveryPrune" in js
    assert "buildDiscoveryPrunePanelHtml" in js
    assert 'data-prune-reason="staffing"' not in js
    assert 'data-prune-reason="contract"' not in js
    assert 'data-prune-reason="c2c"' not in js
    for code in srv.PRUNE_REASON_CODES:
        assert f'"{code}"' in js or f"'{code}'" in js
    assert "Eligibility" in js
    assert "Listing health" in js
    assert "ALWAYS_ON_PRUNE_REASONS" in js
    assert "always on" in js.lower()
    always_block = js.split("const ALWAYS_ON_PRUNE_REASONS = [", 1)[1].split("];", 1)[0]
    for code in srv.ALWAYS_ON_PRUNE_REASONS:
        assert f'"{code}"' in always_block
    assert "excessive_yoe" in srv.ALWAYS_ON_PRUNE_REASONS
    assert "6+ YOE" in js


def test_prune_settings_missing_keys_do_not_keyerror() -> None:
    """Partial on-disk JSON must not raise KeyError in load or schedule helpers."""
    with tempfile.TemporaryDirectory() as td:
        settings_file = Path(td) / "prune_settings.json"
        with mock.patch.object(srv, "PRUNE_SETTINGS_FILE", settings_file):
            settings_file.write_text("{}")
            loaded = srv.load_prune_settings()
            assert "interval_s" in loaded and "reasons" in loaded
            # Schedule helper tolerates a thin dict (no KeyError).
            settings_file.write_text(json.dumps({"reasons": ["stale_listing"]}))
            loaded2 = srv.load_prune_settings()
            assert loaded2["interval_s"] == 0
            assert set(srv.ALWAYS_ON_PRUNE_REASONS).issubset(loaded2["reasons"])


def test_prune_settings_reject_unknown_reason_and_interval() -> None:
    with tempfile.TemporaryDirectory() as td:
        settings_file = Path(td) / "prune_settings.json"
        with mock.patch.object(srv, "PRUNE_SETTINGS_FILE", settings_file):
            try:
                srv.save_prune_settings({"interval_s": 123, "reasons": ["made_up"]})
            except ValueError as exc:
                assert "interval" in str(exc) or "reason" in str(exc)
            else:
                raise AssertionError("invalid prune settings were accepted")


def test_scheduled_prune_uses_persisted_reason_subset() -> None:
    """Soft Nest keeps optional reasons; does not re-union ingest-static always-on."""
    settings = {
        "interval_s": 900,
        "reasons": ["clearance_or_intel", "management_track", "stale_listing"],
    }
    with mock.patch.object(srv, "_auto_delete_sweep_once", return_value=(4, {"clearance_or_intel": 4})) as sweep:
        moved = srv._run_scheduled_prune_once(settings)

    assert moved == 4
    called = sweep.call_args[0][0]
    assert "clearance_or_intel" in called
    assert "management_track" not in called
    assert "stale_listing" not in called
    assert "non_us_location" not in called
    assert sweep.call_args.kwargs.get("force_always_on") is False



def test_prune_uses_persisted_discovery_regions() -> None:
    jobs = {
        "jobs": [{
            "id": "india-role",
            "title": "Data Scientist",
            "location": "Bihar",
            "status": "discovered",
            "apply_url": "https://example.com/india-role",
        }]
    }
    with tempfile.TemporaryDirectory() as td:
        jobs_file = Path(td) / "jobs.json"
        jobs_file.write_text(json.dumps(jobs))
        with _isolated_jobs_file(
            jobs_file,
            mock.patch.object(srv, "enabled_discovery_regions", return_value=["us", "india"]),
        ):
            moved, _ = srv._auto_delete_sweep_once({"non_us_location"})
            saved = json.loads(jobs_file.read_text())["jobs"][0]

    assert moved == 0
    assert saved["status"] == "discovered"


def test_stale_listing_prune_is_optional_and_defaults_on() -> None:
    assert srv.STALE_LISTING_MAX_AGE_DAYS == 10
    too_old = (datetime.now(timezone.utc) - timedelta(days=11)).date().isoformat()
    still_fresh = (datetime.now(timezone.utc) - timedelta(days=9)).date().isoformat()
    on_cutoff = datetime.now().astimezone().date() - timedelta(days=10)
    jobs = {
        "jobs": [
            {
                "id": "old-role",
                "title": "Data Scientist",
                "location": "Remote, US",
                "date_posted": too_old,
                "status": "discovered",
                "apply_url": "https://example.com/old-role",
            },
            {
                "id": "cutoff-role",
                "title": "Data Scientist",
                "location": "Remote, US",
                "date_posted": on_cutoff.isoformat(),
                "status": "discovered",
                "apply_url": "https://example.com/cutoff-role",
            },
            {
                "id": "fresh-role",
                "title": "Data Scientist",
                "location": "Remote, US",
                "date_posted": still_fresh,
                "status": "discovered",
                "apply_url": "https://example.com/fresh-role",
            },
        ]
    }
    with tempfile.TemporaryDirectory() as td:
        jobs_file = Path(td) / "jobs.json"
        settings_file = Path(td) / "prune_settings.json"
        jobs_file.write_text(json.dumps(jobs))
        with _isolated_jobs_file(
            jobs_file,
            mock.patch.object(srv, "PRUNE_SETTINGS_FILE", settings_file),
        ):
            assert "stale_listing" in srv.load_prune_settings()["reasons"]
            assert srv._auto_delete_sweep_once({"stale_listing"})[0] == 2
            saved = {j["id"]: j for j in json.loads(jobs_file.read_text())["jobs"]}

    assert saved["old-role"]["status"] == "deleted"
    assert saved["old-role"]["deleted_reason"] == "stale_listing"
    assert saved["cutoff-role"]["status"] == "deleted"
    assert saved["cutoff-role"]["deleted_reason"] == "stale_listing"
    assert saved["fresh-role"]["status"] == "discovered"


def test_nest_stale_sweep_ignores_sticky_discovery_abort() -> None:
    """Discover abort at row 0 must not no-op Nest always-on stale prune."""
    too_old = (datetime.now(timezone.utc) - timedelta(days=11)).date().isoformat()
    jobs = {
        "jobs": [
            {
                "id": "old-role",
                "title": "Data Scientist",
                "location": "Remote, US",
                "date_posted": too_old,
                "status": "discovered",
                "apply_url": "https://example.com/old-role",
            },
        ]
    }
    with tempfile.TemporaryDirectory() as td:
        jobs_file = Path(td) / "jobs.json"
        jobs_file.write_text(json.dumps(jobs))
        with _isolated_jobs_file(
            jobs_file,
            mock.patch.object(srv, "_discovery_abort_requested", return_value=True),
        ):
            moved, _ = srv._auto_delete_sweep_once(
                {"stale_listing"}, honor_discovery_abort=False
            )
            saved = json.loads(jobs_file.read_text())["jobs"][0]
    assert moved == 1
    assert saved["status"] == "deleted"
    assert saved["deleted_reason"] == "stale_listing"


def test_stale_does_not_use_created_at() -> None:
    """Discovery time must not count as a posted date for stale prune."""
    old_created = (datetime.now(timezone.utc) - timedelta(days=45)).isoformat()
    jobs = {
        "jobs": [
            {
                "id": "undated-old-discovery",
                "title": "ML Engineer",
                "location": "Austin, TX",
                "status": "discovered",
                "apply_url": "https://example.com/undated",
                "date_posted": None,
                "created_at": old_created,
                "job_description": "3+ years of experience building models.",
            },
        ]
    }
    with tempfile.TemporaryDirectory() as td:
        jobs_file = Path(td) / "jobs.json"
        jobs_file.write_text(json.dumps(jobs))
        with _isolated_jobs_file(jobs_file):
            moved, _ = srv._auto_delete_sweep_once({"stale_listing"})
            saved = {j["id"]: j for j in json.loads(jobs_file.read_text())["jobs"]}
    assert moved == 0
    assert saved["undated-old-discovery"]["status"] == "discovered"


def test_stale_uses_exact_date_posted_only() -> None:
    """Stale prune / hide must ignore date_posted_fallback (UI ``~``)."""
    old_approx = (datetime.now(timezone.utc) - timedelta(days=45)).date().isoformat()
    jobs = {
        "jobs": [
            {
                "id": "fallback-only",
                "title": "ML Engineer",
                "location": "Austin, TX",
                "status": "discovered",
                "apply_url": "https://example.com/fallback-posted",
                "date_posted": None,
                "date_posted_fallback": old_approx,
                "job_description": "3+ years of experience building models.",
            },
            {
                "id": "exact-old",
                "title": "Analyst",
                "location": "Remote, US",
                "status": "discovered",
                "apply_url": "https://example.com/exact-old",
                "date_posted": old_approx,
                "job_description": "2+ years of experience.",
            },
        ]
    }
    with tempfile.TemporaryDirectory() as td:
        jobs_file = Path(td) / "jobs.json"
        jobs_file.write_text(json.dumps(jobs))
        with _isolated_jobs_file(jobs_file):
            moved, _ = srv._auto_delete_sweep_once({"stale_listing"})
            saved = {j["id"]: j for j in json.loads(jobs_file.read_text())["jobs"]}

    assert moved == 1
    assert saved["fallback-only"]["status"] == "discovered"
    assert saved["exact-old"]["status"] == "deleted"
    assert saved["exact-old"]["deleted_reason"] == "stale_listing"

    js = (ROOT / "dashboard" / "static" / "app.js").read_text(encoding="utf-8")
    stale_fn = js.split("function isStaleListing(job)", 1)[1].split(
        "function ", 1
    )[0]
    assert "jobPostedDisplay" in stale_fn
    assert "date_posted_fallback" not in stale_fn


def test_approx_stamps_do_not_trigger_prune_sweep() -> None:
    """Approx posted date never prunes; display YOE fallback >5 does."""
    old_approx = (datetime.now(timezone.utc) - timedelta(days=45)).date().isoformat()
    jobs = {
        "jobs": [
            {
                "id": "approx-yoe-only",
                "title": "Data Scientist",
                "location": "Remote, US",
                "status": "discovered",
                "apply_url": "https://example.com/approx-yoe",
                # Display-only ~7; no strict min_yoe / no hard YOE in JD text
                "min_yoe": None,
                "min_yoe_fallback": 10,
                "job_description": (
                    "7+ years of professional software/ML engineering exper"
                ),
            },
            {
                "id": "approx-posted-only",
                "title": "ML Engineer",
                "location": "Austin, TX",
                "status": "discovered",
                "apply_url": "https://example.com/approx-posted",
                "date_posted": None,
                "date_posted_fallback": old_approx,
                "job_description": "3+ years of experience building models.",
            },
            {
                "id": "strict-old-posted",
                "title": "Analyst",
                "location": "Remote, US",
                "status": "discovered",
                "apply_url": "https://example.com/strict-old",
                "date_posted": old_approx,
                "job_description": "2+ years of experience.",
            },
        ]
    }
    with tempfile.TemporaryDirectory() as td:
        jobs_file = Path(td) / "jobs.json"
        jobs_file.write_text(json.dumps(jobs))
        with _isolated_jobs_file(jobs_file):
            moved, _ = srv._auto_delete_sweep_once(
                {"excessive_yoe", "stale_listing"}
            )
            saved = {
                j["id"]: j for j in json.loads(jobs_file.read_text())["jobs"]
            }

    # Display YOE > 5 (fallback ~10 from JD) now prunes; approx posted still stays.
    assert moved == 2
    assert saved["approx-yoe-only"]["status"] == "deleted"
    assert saved["approx-yoe-only"]["deleted_reason"] == "excessive_yoe"
    assert saved["approx-posted-only"]["status"] == "discovered"
    assert saved["strict-old-posted"]["status"] == "deleted"
    assert saved["strict-old-posted"]["deleted_reason"] == "stale_listing"


def test_always_on_excessive_yoe_prunes_stamp_and_jd() -> None:
    """6+ stamp or JD prunes even when only another reason is requested; 5 and months stay."""
    jobs = {
        "jobs": [
            {
                "id": "stamp-six",
                "title": "Data Scientist",
                "company": "Acme",
                "location": "Remote, US",
                "status": "discovered",
                "apply_url": "https://example.com/stamp-six",
                "min_yoe": 6,
                "job_description": "Build models.",
            },
            {
                "id": "stamp-five",
                "title": "ML Engineer",
                "company": "Acme",
                "location": "Austin, TX",
                "status": "discovered",
                "apply_url": "https://example.com/stamp-five",
                "min_yoe": 5,
                "job_description": "5+ years of experience building models.",
            },
            {
                "id": "jd-six",
                "title": "Analyst",
                "company": "Acme",
                "location": "Remote, US",
                "status": "discovered",
                "apply_url": "https://example.com/jd-six",
                "min_yoe": None,
                "job_description": "6+ years of experience required.",
            },
            {
                "id": "jd-seven",
                "title": "Researcher",
                "company": "Acme",
                "location": "Remote, US",
                "status": "discovered",
                "apply_url": "https://example.com/jd-seven",
                "job_description": "7+ years of experience required.",
            },
            {
                "id": "months-six",
                "title": "Junior Data Scientist",
                "company": "Acme",
                "location": "Remote, US",
                "status": "discovered",
                "apply_url": "https://example.com/months-six",
                "min_yoe": None,
                "job_description": "6 months of experience in Python.",
            },
            {
                "id": "fallback-six",
                "title": "Data Engineer",
                "company": "Acme",
                "location": "Remote, US",
                "status": "discovered",
                "apply_url": "https://example.com/fallback-six",
                "min_yoe": None,
                "min_yoe_fallback": 6,
                "job_description": "Join our team.",
            },
        ]
    }
    with tempfile.TemporaryDirectory() as td:
        jobs_file = Path(td) / "jobs.json"
        jobs_file.write_text(json.dumps(jobs))
        with _isolated_jobs_file(jobs_file):
            moved, by_reason = srv._auto_delete_sweep_once({"non_us_location"})
            saved = {j["id"]: j for j in json.loads(jobs_file.read_text())["jobs"]}

    assert by_reason.get("excessive_yoe") == 4
    assert moved == 4
    for jid in ("stamp-six", "jd-six", "jd-seven", "fallback-six"):
        assert saved[jid]["status"] == "deleted"
        assert saved[jid]["deleted_reason"] == "excessive_yoe"
    assert saved["stamp-five"]["status"] == "discovered"
    assert saved["months-six"]["status"] == "discovered"


def test_app_js_open_excludes_needs_url_listings() -> None:
    """URL-less recovered stubs stay out of Open counts/list, not All."""
    js = (ROOT / "dashboard" / "static" / "app.js").read_text(encoding="utf-8")
    assert "function isNeedsUrlListing(job)" in js
    open_case = js.split('case "open":', 1)[1].split("case ", 1)[0]
    assert "isNeedsUrlListing" in open_case
    count_fn = js.split("function countBucket(bucket", 1)[1].split(
        "function ", 1
    )[0]
    assert 'bucket === "open" && isNeedsUrlListing' in count_fn
    # Must NOT bury stubs via isHiddenUntouchedListing (All should still see them).
    hide_fn = js.split("function isHiddenUntouchedListing(job)", 1)[1].split(
        "function ", 1
    )[0]
    # Comment may mention isNeedsUrlListing; the return predicate must not call it.
    assert "|| isNeedsUrlListing" not in hide_fn
    assert "isNeedsUrlListing(job)" not in hide_fn
    assert "needs_url" not in hide_fn


def test_app_js_stale_and_yoe_hide_ignore_approx() -> None:
    """Client hide: display YOE (incl. fallback) for excessive; exact posted only."""
    js = (ROOT / "dashboard" / "static" / "app.js").read_text(encoding="utf-8")
    assert "function jobMinYoe(job)" in js
    assert "Strict YOE only" in js
    assert "jobRequiresExcessiveYoe(job)" in js
    # jobRequiresExcessiveYoe uses display YOE (strict or ~fallback)
    yoe_fn = js.split("function jobRequiresExcessiveYoe(job)", 1)[1].split(
        "function ", 1
    )[0]
    assert "jobMinYoeDisplay" in yoe_fn
    assert "MAX_ACCEPTABLE_MIN_YOE = 5" in js
    assert "6+" in js
    assert "YOE_FALLBACK_YEARS_PLUS_CTX_RE" in js.split(
        "function jdTagHighlightRegexes()", 1
    )[1].split("function ", 1)[0]
    stale_fn = js.split("function isStaleListing(job)", 1)[1].split(
        "function ", 1
    )[0]
    assert "jobPostedDisplay" in stale_fn
    assert "approx" in stale_fn
    assert "date_posted_fallback" not in stale_fn
    assert "STALE_LISTING_MAX_AGE_DAYS = 10" in js
    assert "Listing posted more than 10 days ago" in js


def test_unresolved_apply_url_opt_in_not_default_or_auto() -> None:
    """Unresolved stays a prune code + chip, but not default/auto prune."""
    assert "unresolved_apply_url" in srv.PRUNE_REASON_CODES
    assert "unresolved_apply_url" not in srv.DEFAULT_PRUNE_REASONS
    assert "unresolved_apply_url" not in srv.AUTO_PRUNE_REASONS
    assert "closed_posting" in srv.PRUNE_REASON_CODES
    with tempfile.TemporaryDirectory() as td:
        settings_file = Path(td) / "prune_settings.json"
        with mock.patch.object(srv, "PRUNE_SETTINGS_FILE", settings_file):
            defaults = srv.load_prune_settings()
            assert "unresolved_apply_url" not in defaults["reasons"]
            assert "closed_posting" in defaults["reasons"]
            # Legacy alias accepted when saving (opt-in)
            saved = srv.save_prune_settings({
                "interval_s": 300,
                "reasons": ["apply_resolve_failed", "stale_listing", "dead_apply_url"],
            })
            assert "unresolved_apply_url" in saved["reasons"]
            assert "closed_posting" in saved["reasons"]
            assert "stale_listing" in saved["reasons"]
            assert set(srv.ALWAYS_ON_PRUNE_REASONS).issubset(saved["reasons"])


def test_startup_reconcile_does_not_sweep_unresolved_apply_urls() -> None:
    """Startup must not auto-delete unresolved URLs — chip + opt-in Prune only."""
    import inspect

    import resolve_apply_urls

    src = inspect.getsource(srv._startup_reconcile_async)
    # Comment may name the helper; ban the import/call that used to prune on boot.
    assert "from resolve_apply_urls import sweep_unresolved_apply_urls" not in src
    assert "sweep_unresolved_apply_urls(" not in src

    with mock.patch.object(srv, "_force_stuck_orphaned_in_progress", return_value=[]):
        with mock.patch.object(
            srv, "migrate_triage_holding_pen_once", return_value={}
        ):
            with mock.patch.object(
                resolve_apply_urls, "sweep_unresolved_apply_urls"
            ) as sweep:
                srv._startup_reconcile_async()
                sweep.assert_not_called()


def test_unresolved_apply_url_chip_in_ui() -> None:
    js = (ROOT / "dashboard" / "static" / "app.js").read_text(encoding="utf-8")
    html = (ROOT / "dashboard" / "static" / "index.html").read_text(encoding="utf-8")
    assert "Unresolved URL" in js
    assert "unresolved_apply_url" in js
    assert 'opt("unresolved_apply_url"' in js or "unresolved_apply_url" in js
    # Default unchecked — leave in Open for Resolve ATS (not in DEFAULT_PRUNE_REASONS)
    default_block = js.split("DEFAULT_PRUNE_REASONS")[1].split("];")[0]
    assert "unresolved_apply_url" not in default_block
    assert ".tag.unresolved-url" in html
    assert 'opt("closed_posting"' in js or "closed_posting" in js
    assert ".tag.closed-posting" in html
    assert "dead/404" in js
    assert "closed/lever" in js


def test_manual_prune_wires_closed_posting_liveness() -> None:
    """Prune button path runs link_liveness with manual=True (full sweep)."""
    jobs = {
        "jobs": [
            {
                "id": "lever-dead",
                "title": "Data Engineer",
                "company": "AnaVation",
                "status": "discovered",
                "apply_url": (
                    "https://jobs.lever.co/anavationllc/"
                    "a3b73ff5-1556-4963-aef6-39881a5cda0e/apply"
                ),
            },
            {
                "id": "keep-open",
                "title": "ML Engineer",
                "location": "Remote, US",
                "status": "discovered",
                "apply_url": "https://example.com/keep",
            },
        ]
    }
    fake_summary = {
        "considered": 1,
        "checked": 1,
        "dead": 1,
        "alive": 0,
        "soft_fail": 0,
        "pruned": 1,
        "pruned_by_reason": {"closed/lever": 1},
        "pruned_by_host": {"jobs.lever.co": 1},
        "checked_by_host": {"jobs.lever.co": 1},
    }
    with tempfile.TemporaryDirectory() as td:
        jobs_file = Path(td) / "jobs.json"
        jobs_file.write_text(json.dumps(jobs))
        with mock.patch(
            "link_liveness.sweep_closed_postings",
            return_value=fake_summary,
        ) as sweep:
            with _isolated_jobs_file(jobs_file):
                result = srv._run_prune_once(
                    {"reasons": ["closed_posting"]},
                    manual=True,
                )

    assert result["moved"] == 1
    assert result["by_reason"] == {"closed/lever": 1}
    assert result["closed_posting"]["pruned_by_reason"] == {"closed/lever": 1}
    sweep.assert_called()
    assert sweep.call_args.kwargs.get("skip_recently_checked_s") is None


def test_app_js_prune_feedback_formats_by_reason() -> None:
    js = (ROOT / "dashboard" / "static" / "app.js").read_text(encoding="utf-8")
    assert "function formatPruneFeedback(data)" in js
    assert "setPruneStatusBar" in js
    assert "closed/lever" in js


def test_job_matches_empty_deleted_reason_scopes_to_deleted_only() -> None:
    assert not srv._job_matches_empty_deleted_reason(
        {"status": "discovered", "deleted_reason": "management_track"},
        "management_track",
    )
    assert srv._job_matches_empty_deleted_reason(
        {"status": "deleted", "deleted_reason": "management_track"},
        "management_track",
    )
    assert not srv._job_matches_empty_deleted_reason(
        {"status": "deleted", "deleted_reason": "non_us_location"},
        "management_track",
    )


def test_job_matches_empty_deleted_reason_closed_posting_umbrella() -> None:
    assert srv._job_matches_empty_deleted_reason(
        {"status": "deleted", "deleted_reason": "closed/lever"},
        "closed_posting",
    )
    assert srv._job_matches_empty_deleted_reason(
        {"status": "deleted", "deleted_reason": "dead/404"},
        "closed_posting",
    )
    assert srv._job_matches_empty_deleted_reason(
        {"status": "deleted", "deleted_reason": "closed_posting"},
        "closed_posting",
    )
    assert not srv._job_matches_empty_deleted_reason(
        {"status": "deleted", "deleted_reason": "stale_listing"},
        "closed_posting",
    )
    # Concrete closed/* codes roll up to the unified sidebar group.
    assert srv._job_deleted_reason_group_key(
        {"status": "deleted", "deleted_reason": "closed/lever"},
    ) == "closed_posting"
    assert srv._job_deleted_reason_group_key(
        {"status": "deleted", "deleted_reason": "dead/404"},
    ) == "closed_posting"
    assert not srv._job_matches_empty_deleted_reason(
        {"status": "deleted", "deleted_reason": "dead/404"},
        "closed/lever",
    )


def test_job_matches_empty_deleted_reason_aliases_and_primary_code() -> None:
    assert srv._job_matches_empty_deleted_reason(
        {"status": "deleted", "deleted_reason": "seniority"},
        "management_track",
    )
    # Grouping uses first code only (mirrors Deleted UI headers)
    assert srv._job_matches_empty_deleted_reason(
        {
            "status": "deleted",
            "deleted_reasons": ["clearance_or_intel", "excessive_yoe"],
        },
        "clearance_or_intel",
    )
    assert not srv._job_matches_empty_deleted_reason(
        {
            "status": "deleted",
            "deleted_reasons": ["clearance_or_intel", "excessive_yoe"],
        },
        "excessive_yoe",
    )
    assert srv._job_matches_empty_deleted_reason(
        {"status": "deleted"},
        "",
    )


def test_empty_deleted_reason_purges_only_matching_category() -> None:
    jobs = {
        "jobs": [
            {
                "id": "mgr",
                "status": "deleted",
                "deleted_reason": "management_track",
                "apply_url": "https://example.com/mgr",
            },
            {
                "id": "canada",
                "status": "deleted",
                "deleted_reason": "non_us_location",
                "apply_url": "https://example.com/canada",
            },
            {
                "id": "live",
                "status": "discovered",
                "deleted_reason": "management_track",
                "apply_url": "https://example.com/live",
            },
            {
                "id": "closed",
                "status": "deleted",
                "deleted_reason": "closed/lever",
                "apply_url": "https://example.com/closed",
            },
        ]
    }
    import jobs_lock
    import threading

    with tempfile.TemporaryDirectory() as td:
        jobs_file = Path(td) / "jobs.json"
        jobs_file.write_text(json.dumps(jobs))
        with (
            mock.patch.object(srv, "JOBS_FILE", jobs_file),
            mock.patch.object(srv, "JOBS_LOCK_FILE", jobs_file.with_suffix(".json.lock")),
            mock.patch.object(srv, "_jl_use_jobs_db", return_value=False),
            mock.patch.object(jobs_lock, "use_jobs_db", return_value=False),
            mock.patch.object(srv, "block_deleted_job", return_value=[]),
            mock.patch.object(srv, "block_deleted_jobs_batch", return_value=[]),
            mock.patch.object(srv, "_lock", threading.Lock()),
        ):
            handler = srv.Handler.__new__(srv.Handler)
            sent: dict = {}

            def _send(payload, code=200):
                sent["payload"] = payload
                sent["code"] = code

            handler._send_json = _send  # type: ignore[method-assign]
            handler._handle_empty_deleted_reason({"reason": "management_track"})
            saved = json.loads(jobs_file.read_text())["jobs"]

    by_id = {job["id"]: job for job in saved}
    assert sent["payload"]["ok"] is True
    # Always-on permanent tombstones stay in jobs.db (identity for rematch).
    assert sent["payload"]["purged"] == 0
    assert sent["payload"]["reason"] == "management_track"
    assert "mgr" in by_id
    assert by_id["mgr"]["status"] == "deleted"
    assert "canada" in by_id
    assert "live" in by_id
    assert by_id["live"]["status"] == "discovered"
    assert "closed" in by_id


def test_empty_deleted_reason_purges_excessive_yoe_keeps_other_tombstones() -> None:
    """YOE is visible/Empty-able; hidden always-on rows and URL tombstones stay."""
    jobs = {
        "jobs": [
            {
                "id": "yoe-1",
                "status": "deleted",
                "deleted_reason": "excessive_yoe",
                "apply_url": "https://example.com/yoe-1",
            },
            {
                "id": "yoe-2",
                "status": "deleted",
                "deleted_reason": "excessive_yoe",
                "apply_url": "https://example.com/yoe-2",
            },
            {
                "id": "mgr",
                "status": "deleted",
                "deleted_reason": "management_track",
                "apply_url": "https://example.com/mgr",
            },
            {
                "id": "live",
                "status": "discovered",
                "title": "ML Engineer",
                "apply_url": "https://example.com/live",
            },
        ]
    }
    import jobs_lock
    import threading

    with tempfile.TemporaryDirectory() as td:
        jobs_file = Path(td) / "jobs.json"
        jobs_file.write_text(json.dumps(jobs))
        with (
            mock.patch.object(srv, "JOBS_FILE", jobs_file),
            mock.patch.object(srv, "JOBS_LOCK_FILE", jobs_file.with_suffix(".json.lock")),
            mock.patch.object(srv, "_jl_use_jobs_db", return_value=False),
            mock.patch.object(jobs_lock, "use_jobs_db", return_value=False),
            mock.patch.object(srv, "block_deleted_job", return_value=["k1"]),
            mock.patch.object(srv, "block_deleted_jobs_batch", return_value=["k1", "k2"]) as batch,
            mock.patch.object(srv, "_lock", threading.Lock()),
        ):
            handler = srv.Handler.__new__(srv.Handler)
            sent: dict = {}

            def _send(payload, code=200):
                sent["payload"] = payload
                sent["code"] = code

            handler._send_json = _send  # type: ignore[method-assign]
            handler._handle_empty_deleted_reason({"reason": "excessive_yoe"})
            saved = json.loads(jobs_file.read_text())["jobs"]

    by_id = {job["id"]: job for job in saved}
    assert sent["payload"]["ok"] is True
    assert sent["payload"]["purged"] == 2
    assert sent["payload"]["reason"] == "excessive_yoe"
    assert "yoe-1" not in by_id
    assert "yoe-2" not in by_id
    assert "mgr" in by_id
    assert by_id["mgr"]["status"] == "deleted"
    assert "live" in by_id
    assert by_id["live"]["status"] == "discovered"
    batch.assert_called_once()
    purged_jobs = batch.call_args[0][0]
    assert {j["id"] for j in purged_jobs} == {"yoe-1", "yoe-2"}
    assert batch.call_args.kwargs.get("keep_tombstone") is True


def test_empty_deleted_keeps_excessive_yoe_and_reports_remaining() -> None:
    """Bulk Empty must not wipe YOE / hidden tombstones or claim emptied."""
    jobs = {
        "jobs": [
            {
                "id": "yoe-keep",
                "status": "deleted",
                "deleted_reason": "excessive_yoe",
                "apply_url": "https://example.com/yoe-keep",
            },
            {
                "id": "mgr",
                "status": "deleted",
                "deleted_reason": "management_track",
                "apply_url": "https://example.com/mgr",
            },
            {
                "id": "closed",
                "status": "deleted",
                "deleted_reason": "closed/lever",
                "apply_url": "https://example.com/closed",
            },
            {
                "id": "live",
                "status": "discovered",
                "title": "ML Engineer",
                "apply_url": "https://example.com/live",
            },
        ]
    }
    import jobs_lock
    import threading

    with tempfile.TemporaryDirectory() as td:
        jobs_file = Path(td) / "jobs.json"
        jobs_file.write_text(json.dumps(jobs), encoding="utf-8")
        with (
            mock.patch.object(srv, "JOBS_FILE", jobs_file),
            mock.patch.object(srv, "JOBS_LOCK_FILE", jobs_file.with_suffix(".json.lock")),
            mock.patch.object(srv, "_jl_use_jobs_db", return_value=False),
            mock.patch.object(jobs_lock, "use_jobs_db", return_value=False),
            mock.patch.object(srv, "block_deleted_job", return_value=["k1"]),
            mock.patch.object(srv, "block_deleted_jobs_batch", return_value=["k1"]),
            mock.patch.object(srv, "_lock", threading.Lock()),
        ):
            handler = srv.Handler.__new__(srv.Handler)
            sent: dict = {}

            def _send(payload, code=200):
                sent["payload"] = payload
                sent["code"] = code

            handler._send_json = _send  # type: ignore[method-assign]
            handler._handle_empty_deleted()
            saved = json.loads(jobs_file.read_text(encoding="utf-8"))["jobs"]

    by_id = {job["id"]: job for job in saved}
    assert sent["payload"]["ok"] is True
    assert sent["payload"]["emptied"] is False
    assert sent["payload"]["remaining_deleted"] >= 2
    assert sent["payload"]["purged"] == 1
    assert "yoe-keep" in by_id
    assert by_id["yoe-keep"]["deleted_reason"] == "excessive_yoe"
    assert "mgr" in by_id
    assert "closed" not in by_id
    assert "live" in by_id


def test_empty_deleted_reason_closed_posting_purges_concrete_codes() -> None:
    jobs = {
        "jobs": [
            {
                "id": "lever",
                "status": "deleted",
                "deleted_reason": "closed/lever",
                "apply_url": "https://example.com/lever",
            },
            {
                "id": "dead",
                "status": "deleted",
                "deleted_reason": "dead/404",
                "apply_url": "https://example.com/dead",
            },
            {
                "id": "stale",
                "status": "deleted",
                "deleted_reason": "stale_listing",
                "apply_url": "https://example.com/stale",
            },
        ]
    }
    import jobs_lock
    import threading

    with tempfile.TemporaryDirectory() as td:
        jobs_file = Path(td) / "jobs.json"
        jobs_file.write_text(json.dumps(jobs))
        with (
            mock.patch.object(srv, "JOBS_FILE", jobs_file),
            mock.patch.object(srv, "JOBS_LOCK_FILE", jobs_file.with_suffix(".json.lock")),
            mock.patch.object(srv, "_jl_use_jobs_db", return_value=False),
            mock.patch.object(jobs_lock, "use_jobs_db", return_value=False),
            mock.patch.object(srv, "block_deleted_job", return_value=[]),
            mock.patch.object(srv, "block_deleted_jobs_batch", return_value=[]),
            mock.patch.object(srv, "_lock", threading.Lock()),
        ):
            handler = srv.Handler.__new__(srv.Handler)
            sent: dict = {}
            handler._send_json = (  # type: ignore[method-assign]
                lambda payload, code=200: sent.update(payload=payload, code=code)
            )
            handler._handle_empty_deleted_reason({"reason": "closed_posting"})
            saved = json.loads(jobs_file.read_text())["jobs"]

    ids = {job["id"] for job in saved}
    assert sent["payload"]["purged"] == 2
    assert ids == {"stale"}


def test_app_js_deleted_reason_groups_unified_closed_posting() -> None:
    js = (ROOT / "dashboard" / "static" / "app.js").read_text(encoding="utf-8")
    assert "function isClosedPostingReasonKey(" in js
    assert "if (isClosedPostingReasonKey(first)) return \"closed_posting\";" in js
    assert '"dead/404"' not in js.split("DELETED_REASON_ORDER")[1].split("];")[0]
    assert '"closed/lever"' not in js.split("DELETED_REASON_ORDER")[1].split("];")[0]
    # Filter dropdown + match use the same umbrella (not fragmented ATS codes).
    populate = js.split("function populateDeletedReasonFilter()", 1)[1].split(
        "\nfunction ", 1
    )[0]
    assert 'isClosedPostingReasonKey(code) ? "closed_posting"' in populate
    match_fn = js.split("function jobMatchesDeletedReasonFilter", 1)[1].split(
        "\nfunction ", 1
    )[0]
    assert "jobIsClosedOrDead(j)" in match_fn
    assert "isClosedPostingReasonKey(want)" in match_fn


def test_app_js_empty_deleted_reason_ui_wired() -> None:
    js = (ROOT / "dashboard" / "static" / "app.js").read_text(encoding="utf-8")
    html = (ROOT / "dashboard" / "static" / "index.html").read_text(encoding="utf-8")
    assert "async function emptyDeletedReason(" in js
    assert '"/api/jobs/empty-deleted-reason"' in js
    assert "empty-reason-btn" in js
    assert "empty-reason-btn" in html
    assert "Permanently remove ${n} deleted job(s) in" in js
    assert "Emptying…" in js
    assert "paintDeletedReasonEmptying" in js
    assert "did not remove any rows (tombstones kept)" in js
    assert "remaining_deleted" in js
    assert "tombstone(s) remain" in js


def test_server_wires_empty_deleted_reason_route() -> None:
    """UI Empty category must hit a real POST route (not fall through to 404)."""
    src = (
        (ROOT / "dashboard" / "server.py").read_text(encoding="utf-8")
        + (ROOT / "dashboard" / "http_jobs.py").read_text(encoding="utf-8")
        + (ROOT / "dashboard" / "jobs_store.py").read_text(encoding="utf-8")
        + (ROOT / "dashboard" / "discovery_engine.py").read_text(encoding="utf-8")
    )
    assert 'parts == ["api", "jobs", "empty-deleted-reason"]' in src
    assert "def _handle_empty_deleted_reason(" in src
    assert "def _job_matches_empty_deleted_reason(" in src
    assert "def _job_deleted_reason_group_key(" in src
    assert "list_deleted_slim_jobs" in src
    assert "delete_jobs_by_ids" in src


def test_empty_deleted_reason_purges_column_body_split() -> None:
    """Column deleted + body discovered must leave Deleted, not come back."""
    import jobs_db
    import threading

    prev = jobs_db.get_db_path()
    try:
        with tempfile.TemporaryDirectory() as td:
            db_path = Path(td) / "jobs.db"
            jobs_db.set_db_path(db_path)
            srv._jobs_db_mod.set_db_path(db_path)
            jobs_db.init_db(db_path)
            now = "2026-09-10T00:00:00+00:00"
            jobs_db.upsert_job(
                {
                    "id": "split-cat",
                    "company": "Fixture",
                    "title": "Fixture role",
                    "status": "discovered",
                    "deleted_reason": "not_relevant",
                    "apply_url": "https://example.com/split-cat",
                    "created_at": now,
                    "updated_at": now,
                    "description": "jd" * 2000,
                },
                path=db_path,
            )
            jobs_db.upsert_job(
                {
                    "id": "split-blank",
                    "company": "Fixture",
                    "title": "Other fixture",
                    "status": "discovered",
                    "apply_url": "https://example.com/split-blank",
                    "created_at": now,
                    "updated_at": now,
                },
                path=db_path,
            )
            jobs_db.upsert_job(
                {
                    "id": "keep-easy",
                    "company": "Fixture",
                    "title": "Easy fixture",
                    "status": "deleted",
                    "deleted_reason": "easy_apply",
                    "apply_url": "https://example.com/easy",
                    "created_at": now,
                    "updated_at": now,
                },
                path=db_path,
            )
            with jobs_db.connect(db_path) as conn:
                conn.execute(
                    "UPDATE jobs SET status = 'deleted' WHERE id IN (?, ?)",
                    ("split-cat", "split-blank"),
                )
            assert jobs_db.get_db_path() == db_path
            assert srv._jobs_db_mod.get_db_path() == db_path
            with (
                mock.patch.object(srv, "_jl_use_jobs_db", return_value=True),
                mock.patch.object(srv, "block_deleted_jobs_batch", return_value=["k"]),
                mock.patch.object(srv, "block_deleted_job", return_value=[]),
                mock.patch.object(srv, "_lock", threading.Lock()),
            ):
                handler = srv.Handler.__new__(srv.Handler)
                sent: dict = {}

                def _send(payload, code=200):
                    sent["payload"] = payload
                    sent["code"] = code

                handler._send_json = _send  # type: ignore[method-assign]
                handler._handle_empty_deleted_reason({"reason": "not_relevant"})

            assert sent["payload"]["ok"] is True
            assert sent["payload"]["purged"] == 1
            assert jobs_db.get_job("split-cat", path=db_path) is None
            blank = jobs_db.get_job("split-blank", path=db_path)
            assert blank is not None
            assert blank["status"] == "discovered"
            with jobs_db.connect(db_path) as conn:
                col = conn.execute(
                    "SELECT status FROM jobs WHERE id = ?",
                    ("split-blank",),
                ).fetchone()
            assert col["status"] == "deleted"
            easy = jobs_db.get_job("keep-easy", path=db_path)
            assert easy is not None
            assert easy["deleted_reason"] == "easy_apply"
    finally:
        jobs_db.set_db_path(prev)
        srv._jobs_db_mod.set_db_path(prev)


def test_nest_auto_prune_loop_started_in_main() -> None:
    """Nest loop: daily ET stale + soft Nest; no hourly always-on Open rescan."""
    src = (
        (ROOT / "dashboard" / "server.py").read_text(encoding="utf-8")
        + (ROOT / "dashboard" / "discovery_engine.py").read_text(encoding="utf-8")
        + (ROOT / "dashboard" / "jobs_store.py").read_text(encoding="utf-8")
    )
    assert "target=_backfill_auto_delete_loop" in src
    assert 'name="nest-auto-prune"' in src
    start = src.find("def _backfill_auto_delete_loop")
    assert start > 0
    end = src.find("\ndef _stamp_jd_incomplete_into_jobs", start)
    if end < 0:
        end = src.find("\ndef _run_closed_posting_liveness_once", start)
    loop_src = src[start:end]
    assert "_run_daily_stale_prune_once" in loop_src
    assert "seconds_until_next_midnight_et" in loop_src
    assert "et_today_iso" in loop_src
    assert "strip_ingest_static=True" in loop_src
    assert "ALWAYS_ON_PRUNE_IDLE_INTERVAL_S" not in loop_src
    assert "always-on idle" not in loop_src
    assert "waiting for settings" not in loop_src


def test_no_hourly_always_on_management_idle_sweep() -> None:
    """Schedule Off must not hourly re-scan Open for management/non_us."""
    assert not hasattr(srv, "ALWAYS_ON_PRUNE_IDLE_INTERVAL_S")
    assert "management_track" in srv.INGEST_TITLE_LOCATION_PRUNE_REASONS
    assert "non_us_location" in srv.INGEST_TITLE_LOCATION_PRUNE_REASONS
    assert "stale_listing" not in srv.POST_INGEST_EVENT_PRUNE_REASONS
    assert "management_track" not in srv.POST_INGEST_EVENT_PRUNE_REASONS


def test_soft_nest_strips_title_location_and_stale() -> None:
    reasons = srv.soft_nest_prune_reasons(
        [
            "management_track",
            "non_us_location",
            "stale_listing",
            "excessive_yoe",
            "not_relevant",
            "closed_posting",
            "clearance_or_intel",
        ]
    )
    assert "management_track" not in reasons
    assert "non_us_location" not in reasons
    assert "stale_listing" not in reasons
    assert "excessive_yoe" not in reasons
    assert "not_relevant" in reasons
    assert "closed_posting" in reasons
    assert "clearance_or_intel" in reasons


def test_seconds_until_next_midnight_et_positive() -> None:
    from datetime import datetime
    from zoneinfo import ZoneInfo

    et = ZoneInfo("America/New_York")
    # 11pm ET → ~1 hour to midnight
    now = datetime(2026, 9, 11, 23, 0, 0, tzinfo=et)
    secs = srv.seconds_until_next_midnight_et(now=now)
    assert 3500 <= secs <= 3700
    assert srv.et_today_iso(now=now) == "2026-09-11"


def test_daily_stale_prune_only_stale_reason() -> None:
    too_old = (datetime.now(timezone.utc) - timedelta(days=11)).date().isoformat()
    jobs = {
        "jobs": [
            {
                "id": "old-role",
                "title": "Data Scientist",
                "location": "Remote, US",
                "date_posted": too_old,
                "status": "discovered",
                "apply_url": "https://example.com/old-role",
            },
            {
                "id": "mgr",
                "title": "Engineering Manager",
                "location": "Remote, US",
                "status": "discovered",
                "apply_url": "https://example.com/mgr",
            },
        ]
    }
    with tempfile.TemporaryDirectory() as td:
        jobs_file = Path(td) / "jobs.json"
        jobs_file.write_text(json.dumps(jobs))
        with _isolated_jobs_file(jobs_file):
            summary = srv._run_daily_stale_prune_once()
            saved = {j["id"]: j for j in json.loads(jobs_file.read_text())["jobs"]}
    assert summary["moved"] == 1
    assert saved["old-role"]["status"] == "deleted"
    assert saved["old-role"]["deleted_reason"] == "stale_listing"
    # Daily stale must not also tombstone management (ingest-only trigger).
    assert saved["mgr"]["status"] == "discovered"


def test_soft_nest_prune_skips_title_location_rescan() -> None:
    jobs = {
        "jobs": [
            {
                "id": "mgr",
                "title": "Engineering Manager",
                "location": "Remote, US",
                "status": "discovered",
                "apply_url": "https://example.com/mgr",
            },
        ]
    }
    with tempfile.TemporaryDirectory() as td:
        jobs_file = Path(td) / "jobs.json"
        jobs_file.write_text(json.dumps(jobs))
        with _isolated_jobs_file(jobs_file):
            summary = srv._run_prune_once(
                {"reasons": ["management_track", "not_relevant", "stale_listing"]},
                manual=False,
                force_always_on=False,
                strip_ingest_static=True,
            )
            saved = json.loads(jobs_file.read_text())["jobs"][0]
    assert summary["moved"] == 0
    assert saved["status"] == "discovered"


def test_manual_prune_still_forces_always_on() -> None:
    jobs = {
        "jobs": [
            {
                "id": "mgr",
                "title": "Engineering Manager",
                "location": "Remote, US",
                "status": "discovered",
                "apply_url": "https://example.com/mgr",
            },
        ]
    }
    with tempfile.TemporaryDirectory() as td:
        jobs_file = Path(td) / "jobs.json"
        jobs_file.write_text(json.dumps(jobs))
        with _isolated_jobs_file(jobs_file):
            summary = srv._run_prune_once(
                {"reasons": ["not_relevant"]},
                manual=True,
            )
            saved = json.loads(jobs_file.read_text())["jobs"][0]
    assert summary["moved"] == 1
    assert saved["status"] == "deleted"
    assert saved["deleted_reason"] == "management_track"


def test_prune_on_jd_update_excessive_yoe() -> None:
    """JD backfill path must prune when new JD reveals excessive YOE."""
    from backfill_missing_jds import apply_jd_fields

    job = {
        "id": "yoe-job",
        "title": "Data Scientist",
        "location": "Remote, US",
        "company": "Acme",
        "status": "discovered",
        "apply_url": "https://example.com/yoe",
    }
    jd = (
        "We are hiring a Data Scientist. Requirements: "
        "minimum 8 years of experience in machine learning."
    )
    reason = apply_jd_fields(job, jd)
    assert reason == "excessive_yoe"
    assert job["status"] == "deleted"
    assert job["deleted_reason"] == "excessive_yoe"


def test_nest_auto_prune_runs_when_interval_positive() -> None:
    """Persisted interval_s > 0 must schedule Nest prune (not stay manual-only)."""
    settings = {
        "interval_s": 86400,
        "reasons": ["stale_listing", "management_track"],
    }
    with mock.patch.object(srv, "load_prune_settings", return_value=settings):
        with mock.patch.object(
            srv, "_run_prune_once", return_value={"moved": 3, "by_reason": {"stale_listing": 3}},
        ) as prune:
            moved = srv._run_scheduled_prune_once(settings)
    assert moved == 3
    prune.assert_called_once()
    assert prune.call_args.kwargs.get("strip_ingest_static") is True
    assert prune.call_args.kwargs.get("manual") is False


def test_post_ingest_cleanup_prunes_nest_reasons_not_unresolved_by_default() -> None:
    """Heal cleanup uses soft Nest reasons; no stale/title Open rescan."""
    with mock.patch.object(
        srv,
        "load_prune_settings",
        return_value={
            "interval_s": 86400,
            "reasons": ["stale_listing", "not_relevant", "management_track"],
        },
    ):
        with mock.patch.object(
            srv, "_run_subprocess_step", return_value=(0, Path("/tmp/x.log")),
        ):
            with mock.patch.object(
                srv,
                "_run_prune_once",
                return_value={"moved": 2, "by_reason": {"not_relevant": 2}},
            ) as prune:
                with mock.patch.object(
                    srv, "_discovery_actively_running", return_value=False,
                ):
                    with mock.patch.object(
                        srv, "_discovery_running_blocks_poll", return_value=False,
                    ):
                        out = srv._run_post_ingest_cleanup(reason="unit")
    assert out["ok"] is True
    assert out["prune"]["moved"] == 2
    reasons = set(prune.call_args[0][0].get("reasons") or [])
    assert "not_relevant" in reasons
    assert "stale_listing" not in reasons
    assert "management_track" not in reasons
    assert "unresolved_apply_url" not in reasons
    assert prune.call_args.kwargs.get("strip_ingest_static") is True


def test_hidden_from_deleted_ui_reasons_are_exactly_three() -> None:
    """Display-hide is the three Yogesh listed — not excessive_yoe."""
    from discovery_complete import (
        ALWAYS_ON_PRUNE_REASONS,
        HIDDEN_FROM_DELETED_UI_REASONS,
    )

    assert HIDDEN_FROM_DELETED_UI_REASONS == frozenset(
        {"management_track", "non_us_location", "stale_listing"}
    )
    assert "excessive_yoe" in ALWAYS_ON_PRUNE_REASONS
    assert "excessive_yoe" not in HIDDEN_FROM_DELETED_UI_REASONS
    assert HIDDEN_FROM_DELETED_UI_REASONS <= set(ALWAYS_ON_PRUNE_REASONS)
    assert "HIDDEN_FROM_DELETED_UI_REASONS" in srv.__dict__ or hasattr(
        srv, "HIDDEN_FROM_DELETED_UI_REASONS"
    )


def test_jobs_list_hides_always_on_noise_from_deleted_counts() -> None:
    import jobs_list as jl

    jobs = [
        {"id": "1", "status": "deleted", "deleted_reason": "management_track"},
        {"id": "2", "status": "deleted", "deleted_reason": "stale_listing"},
        {"id": "3", "status": "deleted", "deleted_reason": "non_us_location"},
        {"id": "4", "status": "deleted", "deleted_reason": "excessive_yoe"},
        {"id": "5", "status": "deleted", "deleted_reason": "closed/lever"},
        {"id": "6", "status": "discovered", "title": "ML"},
    ]
    counts = jl.jobs_list_counts(jobs)
    assert counts["deleted"] == 2
    assert counts["open"] == 1
    reason_counts = jl.deleted_reason_counts_from_jobs(jobs)
    assert reason_counts == {"excessive_yoe": 1, "closed_posting": 1}
    assert "management_track" not in reason_counts
    deleted_q = jl.jobs_for_queue(jobs, "deleted")
    assert {j["id"] for j in deleted_q} == {"4", "5"}


def test_rollup_deleted_reason_counts_excludes_hidden() -> None:
    import jobs_list as jl

    rolled = jl.rollup_deleted_reason_counts(
        [
            ("management_track", False, 10),
            ("seniority", False, 2),
            ("stale_listing", False, 5),
            ("non_us_location", False, 3),
            ("dead/404", False, 4),
            ("clearance_or_intel", False, 1),
            ("clearance", False, 3),
            ("manual", False, 2),
            ("apply_resolve_failed", False, 4),
            ("", True, 2),
            ("excessive_yoe", False, 7),
        ]
    )
    assert rolled == {
        "closed_posting": 6,
        "clearance_or_intel": 4,
        "user": 2,
        "unresolved_apply_url": 4,
        "excessive_yoe": 7,
    }


def test_app_js_uses_server_deleted_reason_totals() -> None:
    js = (ROOT / "dashboard" / "static" / "app.js").read_text(encoding="utf-8")
    assert "HIDDEN_FROM_DELETED_UI_REASONS" in js
    assert "deleted_reason_counts" in js
    assert "function deletedReasonGroupTotal(" in js
    assert "const total = deletedReasonGroupTotal(key);" in js
    assert "Server purges the full category" in js
    assert "function deletedCategoryNeedsMoreFetch(" in js
    assert "function filteredListStillShortOfTotal(" in js
    assert "fillDeletedCategory" in js
    assert "reason-header[data-reason-key]" in js
    # Confirm dialog must prefer DB total over loaded page length.
    assert "const n = total != null ? total : matched.length;" in js
    # Deleted sidebar categories collapse; expand reveals nested jobs.
    assert "function isDeletedReasonExpanded(" in js
    assert "function toggleDeletedReason(" in js
    assert "let expandedDeletedReasons = new Set()" in js
    assert "deletedCollapsedIdle" in js


def test_index_html_deleted_reason_header_clickable() -> None:
    html = (ROOT / "dashboard" / "static" / "index.html").read_text(encoding="utf-8")
    assert "cursor: pointer" in html
    # Headers must receive clicks for expand/collapse (Empty keeps its own button).
    reason_block = html.split(".job-row.reason-header {", 1)[1].split("#queue-pane.deleted-theme", 1)[0]
    assert "pointer-events: none" not in reason_block
    assert ".job-row.reason-header .expand-icon" in html


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print(f"ok {name}")
    print("OK test_prune_controls")
