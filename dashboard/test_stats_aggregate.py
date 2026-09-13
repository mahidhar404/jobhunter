from datetime import datetime, timezone
from unittest import mock
from zoneinfo import ZoneInfo

import server as srv
from stats_aggregate import aggregate_stats, count_open_pulled_today


NOW = datetime(2026, 8, 17, 12, tzinfo=timezone.utc)
ET = ZoneInfo("America/New_York")


def _job(job_id, status, **fields):
    return {"id": job_id, "status": status, "company": f"Company {job_id}", "title": f"Role {job_id}", **fields}


def test_aggregate_stats_covers_dates_funnel_aging_sources_cities_and_followups():
    jobs = [
        _job(
            "recent-follow-up",
            "applied",
            applied_at="2026-08-10T12:00:00Z",
            source="LinkedIn",
            applied_address="10 Main St, Austin, TX 78701",
        ),
        _job(
            "recent-not-due",
            "applied",
            applied_at="2026-08-12",
            site="linkedin",
            applied_address="22 Oak St, Austin, TX 78702",
        ),
        _job(
            "month-follow-up",
            "applied",
            applied_at="2026-07-20T09:00:00-04:00",
            source="Indeed",
            applied_address={"city": "Chicago", "state": "IL"},
        ),
        _job(
            "old-follow-up",
            "applied",
            applied_at="2026-06-01",
            source="Indeed",
            applied_address="Chicago, IL",
        ),
        _job("open-15", "discovered", created_at="2026-08-02T11:00:00Z", source="Indeed"),
        _job("open-31", "cancelled", created_at="2026-07-17", site="Greenhouse"),
        _job("unknown-open", "unexpected", created_at="not-a-date", source=""),
        _job("ready", "ready_for_review", created_at="2026-01-01", source="LinkedIn"),
        _job("stuck", "blocked_captcha", created_at="2026-01-01", source="Greenhouse"),
        _job("progress", "filling", created_at="2026-01-01", source="Indeed"),
        _job("deleted", "deleted", created_at="2020-01-01", source="DeletedSite"),
        _job("legacy-deleted", "skipped_manual", created_at="2020-01-01", source="DeletedSite"),
        _job("bad-applied-date", "applied", applied_at="not-a-date", source="Manual"),
    ]

    stats = aggregate_stats(jobs, now=NOW)

    assert stats["applied_week"] == 2
    assert stats["applied_month"] == 3
    assert stats["funnel"] == {
        "open": 3,
        "ready": 1,
        "stuck": 1,
        "progress": 1,
        "applied": 5,
    }
    assert stats["open_aging"] == {"over_14d": 2, "over_30d": 1}
    assert stats["open_pulled_today"] == 0
    assert stats["by_source"][:5] == [
        {"name": "Indeed", "count": 4},
        {"name": "LinkedIn", "count": 3},
        {"name": "Greenhouse", "count": 2},
        {"name": "Manual", "count": 1},
        {"name": "Unknown", "count": 1},
    ]
    assert stats["by_city"] == [
        {"name": "Austin", "count": 2},
        {"name": "Chicago", "count": 2},
    ]
    assert stats["follow_ups_due"] == [
        {
            "id": "old-follow-up",
            "company": "Company old-follow-up",
            "title": "Role old-follow-up",
            "applied_at": "2026-06-01",
        },
        {
            "id": "month-follow-up",
            "company": "Company month-follow-up",
            "title": "Role month-follow-up",
            "applied_at": "2026-07-20T09:00:00-04:00",
        },
        {
            "id": "recent-follow-up",
            "company": "Company recent-follow-up",
            "title": "Role recent-follow-up",
            "applied_at": "2026-08-10T12:00:00Z",
        },
    ]


def test_aggregate_stats_does_not_mutate_jobs_and_handles_empty_input():
    jobs = [{"id": "one", "status": "discovered"}]
    original = [dict(jobs[0])]

    aggregate_stats(jobs, now=NOW)

    assert jobs == original
    assert aggregate_stats([], now=NOW) == {
        "applied_week": 0,
        "applied_month": 0,
        "funnel": {"open": 0, "ready": 0, "stuck": 0, "progress": 0, "applied": 0},
        "open_aging": {"over_14d": 0, "over_30d": 0},
        "open_pulled_today": 0,
        "by_source": [],
        "by_city": [],
        "follow_ups_due": [],
    }


def test_resume_ready_counts_as_progress_matching_app_js():
    """Parked cancel/generate-only jobs stay In Progress, not Open or Ready."""
    stats = aggregate_stats(
        [
            _job("parked", "resume_ready"),
            _job("live", "filling"),
            _job("ready", "ready_for_review"),
            _job("captcha", "blocked_captcha"),
        ],
        now=NOW,
    )
    assert stats["funnel"] == {
        "open": 0,
        "ready": 1,
        "stuck": 1,
        "progress": 2,
        "applied": 0,
    }


def test_stats_route_reads_jobs_once_and_returns_aggregate():
    data = {"jobs": [{"id": "one", "status": "discovered"}]}
    expected = {"applied_week": 0}
    handler = object.__new__(srv.Handler)
    handler.client_address = ("127.0.0.1", 9)
    handler.headers = {**(getattr(handler, "headers", None) or {}), "Host": "127.0.0.1:8787"}
    handler.request_version = "HTTP/1.1"
    handler.path = "/api/stats"
    handler._send_json = mock.MagicMock()

    with (
        mock.patch.object(srv, "read_jobs", return_value=data) as read_jobs,
        mock.patch.object(srv, "aggregate_stats", return_value=expected) as aggregate,
    ):
        handler.do_GET()

    read_jobs.assert_called_once_with()
    aggregate.assert_called_once_with(data["jobs"])
    handler._send_json.assert_called_once_with(expected)


def test_open_funnel_excludes_needs_url_stubs():
    jobs = [
        _job("real-open", "discovered", created_at="2026-08-16T12:00:00Z"),
        _job("stub", "discovered", source="recovered", needs_url=True),
        _job(
            "recovered-no-url",
            "discovered",
            source="recovered",
            apply_url="",
            job_url="",
        ),
    ]
    stats = aggregate_stats(jobs, now=NOW)
    assert stats["funnel"]["open"] == 1


def test_open_pulled_today_uses_et_calendar_and_open_only():
    """+N today = Open jobs first-ingested on today's America/New_York date."""
    # 2026-08-17 02:30 UTC = still 2026-08-16 evening ET — "today" is Aug 16 ET.
    now = datetime(2026, 8, 17, 2, 30, tzinfo=timezone.utc)
    assert now.astimezone(ET).date().isoformat() == "2026-08-16"

    jobs = [
        # Today ET (Aug 16 evening UTC → Aug 16 ET)
        _job("today-open", "discovered", created_at="2026-08-16T20:00:00Z"),
        # Still today ET via discovered_at fallback
        _job(
            "today-fallback",
            "cancelled",
            discovered_at="2026-08-16T10:00:00-04:00",
        ),
        # UTC Aug 17 01:00 = Aug 16 21:00 ET → still today
        _job("today-late-utc", "discovered", created_at="2026-08-17T01:00:00Z"),
        # Aug 17 06:00 UTC = Aug 17 02:00 ET → next ET day
        _job("next-et-day", "discovered", created_at="2026-08-17T06:00:00Z"),
        # Yesterday ET
        _job("yesterday", "discovered", created_at="2026-08-15T23:00:00-04:00"),
        # Today but already left Open
        _job("today-ready", "ready_for_review", created_at="2026-08-16T18:00:00Z"),
        # Today stub — not Open work
        _job("today-stub", "discovered", created_at="2026-08-16T18:00:00Z", needs_url=True),
        # Deleted today — not net
        _job("today-deleted", "deleted", created_at="2026-08-16T18:00:00Z"),
    ]

    assert count_open_pulled_today(jobs, now=now) == 3
    assert aggregate_stats(jobs, now=now)["open_pulled_today"] == 3


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print(f"ok {name}")
    print("OK test_stats_aggregate")
