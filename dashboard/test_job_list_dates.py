"""Unit tests for dashboard/job_list_dates.py compact pulled/posted stamps."""

from __future__ import annotations

import sys
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from job_list_dates import (  # noqa: E402
    attach_list_date_displays,
    compact_relative_age,
    format_absolute_timestamp,
    job_posted_display_line,
    job_pulled_display_line,
)
from jobs_list import slim_job_for_list  # noqa: E402


def test_compact_relative_shapes() -> None:
    now = datetime(2026, 9, 1, 12, 0, 0)
    assert compact_relative_age(datetime(2026, 9, 1, 11, 15, 0), now=now) == "45m"
    assert compact_relative_age(datetime(2026, 9, 1, 6, 48, 0), now=now) == "5h12m"
    assert compact_relative_age(datetime(2026, 9, 1, 7, 0, 0), now=now) == "5h"
    assert (
        compact_relative_age(datetime(2026, 8, 30, 8, 55, 0), now=now) == "2d3h5m"
    )
    assert (
        compact_relative_age(
            datetime(2026, 8, 30),
            date_only=True,
            now=datetime(2026, 9, 1, 15, 0, 0),
        )
        == "2d"
    )
    assert (
        compact_relative_age(
            datetime(2026, 9, 1),
            date_only=True,
            now=datetime(2026, 9, 1, 18, 0, 0),
        )
        == ""
    )
    assert compact_relative_age(datetime(2026, 9, 1, 12, 0, 0), now=now) == ""


def test_absolute_date_only_vs_datetime() -> None:
    assert format_absolute_timestamp("2026-08-30") == "2026-08-30"
    abs_s = format_absolute_timestamp("2026-09-01T06:15:00+00:00")
    assert abs_s.startswith("2026-09-01 ")
    assert len(abs_s) == len("2026-09-01 06:15")


def test_display_lines_and_slim_attach() -> None:
    now = datetime(2026, 9, 1, 8, 29, 0, tzinfo=timezone.utc)
    job = {
        "id": "fixture",
        "created_at": "2026-09-01T06:15:00+00:00",
        "date_posted": "2026-08-30T14:02:00+00:00",
        "job_description": "x" * 20,
    }
    pulled = job_pulled_display_line(job, now=now)
    posted = job_posted_display_line(job, now=now)
    assert pulled.startswith("Pulled ")
    assert " ago" in pulled
    assert posted.startswith("Posted ")
    assert "·" in posted

    approx = job_posted_display_line(
        {
            "date_posted_fallback": "2026-08-30",
            "date_posted_source": "discovered_at",
        },
        now=datetime(2026, 9, 1, 12, 0, 0),
    )
    assert approx == "Posted ~2026-08-30 · 2d"

    same_day = job_posted_display_line(
        {"date_posted": "2026-09-01"},
        now=datetime(2026, 9, 1, 18, 0, 0),
    )
    assert same_day == "Posted 2026-09-01"
    assert "0d" not in same_day

    slim = slim_job_for_list(job)
    assert "pulled_at_display" in slim
    assert "posted_at_display" in slim
    assert slim["pulled_at_display"].startswith("Pulled ")
    assert slim["posted_at_display"].startswith("Posted ")

    out: dict = {"id": "x"}
    attach_list_date_displays(out, {"created_at": "2026-09-01T06:15:00+00:00"}, now=now)
    assert "pulled_at_display" in out
    assert "posted_at_display" not in out


if __name__ == "__main__":
    test_compact_relative_shapes()
    test_absolute_date_only_vs_datetime()
    test_display_lines_and_slim_attach()
    print("OK test_job_list_dates")
