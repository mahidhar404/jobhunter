"""LLM-free extra aggregators: hour heat, HHI family, title nouns/verbs.

Synthetic jobs only — no jobs.db, no network, no profile/PII, no fills.
"""

from __future__ import annotations

import io
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import http_market_explore as hme
import market_more as mm
import market_stats as ms

NOW = datetime(2026, 10, 30, 16, 0, tzinfo=timezone.utc)  # Fri 12:00 ET


def _iso(dt: datetime) -> str:
    return dt.isoformat().replace("+00:00", "Z")


def _job(i: int, **kw) -> dict:
    created = NOW - timedelta(hours=i)
    j = {
        "id": f"m{i}",
        "company": f"Co{i % 3}",
        "title": "Data Engineer",
        "status": "discovered",
        "location": "Austin, TX",
        "source": "greenhouse",
        "apply_url": "https://boards.greenhouse.io/x/jobs/1",
        "created_at": _iso(created),
        "date_posted": _iso(created.replace(hour=0, minute=0, second=0, microsecond=0)),
    }
    j.update(kw)
    return j


class FakeHandler:
    def __init__(self, *, guest=False, authed=True):
        self.guest, self.authed = guest, authed
        self.sent: list[tuple[int, object]] = []
        self.raw_code: int | None = None
        self.raw_headers: dict[str, str] = {}
        self.wfile = io.BytesIO()

    def send_response(self, code: int) -> None:
        self.raw_code = code

    def send_header(self, key: str, value: str) -> None:
        self.raw_headers[key.lower()] = value

    def end_headers(self) -> None:
        pass

    def _reject_if_unauthenticated(self):
        if not self.authed:
            self.sent.append((401, {"error": "unauthorized"}))
            return True
        return False

    def _reject_if_guest(self, action=""):
        if self.guest:
            self.sent.append((403, {"error": "forbidden", "role": "guest", "action": action}))
            return True
        return False

    def _request_is_guest(self):
        return self.guest

    def _send_json(self, body, code=200):
        self.sent.append((code, body))


class _Parsed:
    def __init__(self, q=""):
        self.query = q


def _loader(jobs):
    def f():
        return ms.load_from_job_dicts(jobs)

    return f


def _get(parts, q="", *, jobs=None, handler=None):
    h = handler or FakeHandler()
    load = _loader(jobs or [_job(1), _job(2)])
    ok = hme.try_handle_get(h, parts, _Parsed(q), static_dir=HERE / "static", load_data=load)
    return ok, h


def test_hour_heat_uses_et_clock_and_skips_undated():
    # 16:00 UTC Fri = 12:00 ET; 04:00 UTC Fri = 00:00 ET Thursday night? 04:00 UTC = 00:00 ET
    jobs = [
        _job(1, created_at="2026-10-30T16:00:00Z"),  # Fri 12 ET
        _job(2, created_at="2026-10-30T16:30:00Z"),  # Fri 12 ET
        _job(3, created_at="2026-10-30T04:00:00Z"),  # Fri 00 ET
        _job(4, created_at=""),
    ]
    heat = mm.build_posting_hour_heat(jobs, now=NOW)
    assert heat["hours"] == list(mm.HOUR_LABELS)
    assert heat["n_with_ingest_timestamp"] == 3
    assert heat["ingested"][12] == 2
    assert heat["ingested"][0] == 1
    assert heat["busiest_ingest_hour"] == "12"
    assert heat["coverage_pct"] == 75.0


def test_weekend_share_splits_sat_sun():
    # Sat Oct 24 2026 and Wed Oct 28 2026
    jobs = [
        _job(1, date_posted="2026-10-24T12:00:00Z", created_at="2026-10-24T12:00:00Z"),
        _job(2, date_posted="2026-10-25T12:00:00Z", created_at="2026-10-28T12:00:00Z"),
        _job(3, date_posted="2026-10-28T12:00:00Z", created_at="2026-10-28T12:00:00Z"),
        _job(4, date_posted=None, created_at=""),
    ]
    block = mm.build_weekend_share(jobs, now=NOW)
    assert block["posted_weekend"] == 2  # Sat + Sun
    assert block["posted_weekday"] == 1
    assert block["posted_weekend_pct"] == 66.7
    assert block["ingested_weekend"] == 1
    assert block["ingested_weekday"] == 2


def test_source_and_ats_hhi_match_share_formula():
    jobs = [
        _job(1, source="greenhouse", apply_url="https://boards.greenhouse.io/a/jobs/1"),
        _job(2, source="greenhouse", apply_url="https://boards.greenhouse.io/a/jobs/2"),
        _job(3, source="lever", apply_url="https://jobs.lever.co/b/3"),
        _job(4, source="workday", apply_url="https://acme.wd1.myworkdayjobs.com/en-US/4"),
    ]
    src = mm.build_source_concentration(jobs)
    assert src["n"] == 4 and src["distinct"] == 3
    expect = round(sum((100 * c / 4) ** 2 for c in (2, 1, 1)))
    assert src["hhi"] == expect
    assert src["top"][0]["name"] == "greenhouse" and src["top"][0]["count"] == 2
    assert src["label"] in ("diffuse", "moderate", "concentrated")

    ats = mm.build_ats_concentration(jobs)
    assert ats["hhi"] == expect
    assert {r["name"] for r in ats["top"]} >= {"Greenhouse", "Lever", "Workday"}


def test_employer_hhi_by_family_omits_tiny_groups():
    jobs = [
        _job(1, company="Alpha", title="Senior Machine Learning Engineer"),
        _job(2, company="Alpha", title="ML Engineer"),
        _job(3, company="Beta", title="Machine Learning Engineer"),
        _job(4, company="Gamma", title="Machine Learning Engineer"),
        _job(5, company="Delta", title="Machine Learning Engineer"),
        _job(6, company="Solo", title="Product Manager"),
    ]
    block = mm.build_employer_hhi_by_family(jobs, min_n=5)
    fams = {r["family"]: r for r in block["families"]}
    assert "ML / AI Engineering" in fams
    assert fams["ML / AI Engineering"]["n"] == 5
    assert fams["ML / AI Engineering"]["top1_pct"] == 40.0
    assert "Other" not in fams  # Product Manager n=1


def test_pay_by_seniority_uses_disclosed_only_and_floor():
    jobs = [
        _job(i, title="Senior Data Engineer", salary_min=100000 + i * 2000, salary_max=120000 + i * 2000)
        for i in range(1, 6)
    ] + [
        _job(20, title="Junior Data Engineer", salary_min=80000, salary_max=90000),
        _job(21, title="Senior Data Engineer", salary_min_fallback=999999, salary_max_fallback=999999),
    ]
    block = mm.build_pay_by_seniority(jobs, min_group_n=5)
    levels = {r["level"]: r for r in block["levels"]}
    assert "Senior" in levels and levels["Senior"]["n_disclosed"] == 5
    assert "Junior / Entry" not in levels  # n=1
    assert block["excluded_implausible"] == 0
    assert block["n_disclosed_usable"] == 6


def test_remote_share_wow_needs_floors_and_is_directional():
    recent = [
        _job(i, work_mode="remote", created_at=_iso(NOW - timedelta(days=1, hours=i)))
        for i in range(30)
    ]
    prev = [
        _job(100 + i, work_mode="onsite", created_at=_iso(NOW - timedelta(days=10, hours=i)))
        for i in range(30)
    ]
    extra_unknown = [_job(200, work_mode="", created_at=_iso(NOW - timedelta(days=1)))]
    block = mm.build_remote_share_wow(recent + prev + extra_unknown, now=NOW)
    assert block["sufficient"] is True
    assert block["recent_7d"]["remote_share_of_known_pct"] == 100.0
    assert block["previous_7d"]["remote_share_of_known_pct"] == 0.0
    assert block["delta_pp"] == 100.0
    assert block["direction"] == "up"

    thin = mm.build_remote_share_wow([_job(1, work_mode="remote")], now=NOW)
    assert thin["sufficient"] is False and thin["direction"] is None and thin["delta_pp"] is None


def test_title_nouns_and_verbs_by_family():
    jobs = [
        _job(1, title="Build and Deploy ML Platform Engineer"),
        _job(2, title="Lead Data Scientist"),
        _job(3, title="Analyze Customer Trends Analyst"),
        _job(4, title="Staff Software Engineer"),
        _job(5, title="Mystery Role"),
    ]
    nouns = mm.build_title_nouns(jobs, min_count=1)
    nmap = {r["noun"]: r["count"] for r in nouns["nouns"]}
    assert nmap.get("engineer") == 2
    assert nmap.get("scientist") == 1
    assert nmap.get("analyst") == 1
    assert nouns["titles_with_any_noun"] == 4

    verbs = mm.build_title_verbs_by_family(jobs, min_count=1)
    fams = {r["family"]: r for r in verbs["families"]}
    ml = fams.get("ML / AI Engineering") or next(iter(fams.values()))
    verb_names = {v["verb"] for v in ml["verbs"]}
    assert "build" in verb_names or "lead" in {v["verb"] for r in verbs["families"] for v in r["verbs"]}


def test_empty_and_no_mutate():
    jobs = [_job(1)]
    original = dict(jobs[0])
    empty = mm.build_more_panels([], now=NOW)
    assert empty["posting_hour_heat"]["n_with_ingest_timestamp"] == 0
    assert empty["source_concentration"]["hhi"] is None
    assert empty["title_nouns"]["nouns"] == []
    assert empty["remote_share_wow"]["sufficient"] is False
    mm.build_more_panels(jobs, now=NOW)
    assert jobs[0] == original


def test_csv_writers_and_formula_guard():
    jobs = [
        _job(1, company="=cmd", title="Build Data Engineer", source="greenhouse",
             salary_min=110000, salary_max=130000, work_mode="remote",
             created_at="2026-10-30T16:00:00Z", date_posted="2026-10-24T12:00:00Z"),
        _job(2, company="=cmd", title="Lead Data Engineer", source="greenhouse",
             salary_min=140000, salary_max=160000, work_mode="hybrid",
             created_at="2026-10-23T16:00:00Z", date_posted="2026-10-28T12:00:00Z"),
    ]
    more = mm.build_more_panels(jobs, now=NOW)
    hour_csv = mm.posting_hour_heat_export_csv(more["posting_hour_heat"], scope="all")
    assert "12" in hour_csv and "hour" in hour_csv
    assert "weekend" in mm.weekend_share_export_csv(more["weekend_share"], scope="all")
    src_csv = mm.source_concentration_export_csv(more["source_concentration"], scope="all")
    assert "hhi" in src_csv.lower()
    fam_csv = mm.employer_hhi_by_family_export_csv(
        {
            "families": [
                {
                    "family": "=cmd",
                    "n": 2,
                    "distinct": 1,
                    "hhi": 10000,
                    "top1_pct": 100,
                    "top10_pct": 100,
                    "label": "concentrated",
                }
            ]
        },
        scope="all",
    )
    assert "'=cmd" in fam_csv
    assert "=cmd" in fam_csv
    guarded = ms.csv_cell("=cmd")
    assert guarded == "'=cmd"
    assert "noun" in mm.title_nouns_export_csv(more["title_nouns"], scope="all")
    assert "family" in mm.title_verbs_by_family_export_csv(more["title_verbs_by_family"], scope="all")
    assert "delta_pp" in mm.remote_share_wow_export_csv(more["remote_share_wow"], scope="all")
    assert "median_usd" in mm.pay_by_seniority_export_csv(more["pay_by_seniority"], scope="all")
    assert "hhi" in mm.ats_concentration_export_csv(more["ats_concentration"], scope="all").lower()


def test_build_panels_includes_more_blocks():
    geo = ms.build_geo([_job(1)])
    panels = ms.build_panels([_job(1, title="Build Data Engineer")], geo, now=NOW)
    for key in (
        "posting_weekday_heat",
        "employer_concentration",
        "title_verbs",
        "posting_hour_heat",
        "weekend_share",
        "source_concentration",
        "ats_concentration",
        "employer_hhi_by_family",
        "pay_by_seniority",
        "remote_share_wow",
        "title_nouns",
        "title_verbs_by_family",
    ):
        assert key in panels, key


def test_http_slices_and_csv_export():
    ms.reset_cache()
    jobs = [
        _job(1, title="Build Data Engineer", salary_min=120000, salary_max=140000, work_mode="remote"),
        _job(2, title="Lead Data Scientist", salary_min=150000, salary_max=170000, work_mode="hybrid"),
    ]
    routes = (
        (["api", "market", "hour-heat"], "posting_hour_heat"),
        (["api", "market", "weekend-share"], "weekend_share"),
        (["api", "market", "source-concentration"], "source_concentration"),
        (["api", "market", "ats-concentration"], "ats_concentration"),
        (["api", "market", "employer-hhi-by-family"], "employer_hhi_by_family"),
        (["api", "market", "pay-by-seniority"], "pay_by_seniority"),
        (["api", "market", "remote-share-wow"], "remote_share_wow"),
        (["api", "market", "title-nouns"], "title_nouns"),
        (["api", "market", "title-verbs-by-family"], "title_verbs_by_family"),
    )
    for parts, key in routes:
        ok, h = _get(parts, "scope=active", jobs=jobs)
        assert ok and h.sent[0][0] == 200, parts
        body = h.sent[0][1]
        assert body["ok"] is True and key in body and isinstance(body[key], dict)

    ok, h = _get(["api", "market", "hour-heat"], handler=FakeHandler(guest=True), jobs=jobs)
    assert ok and h.sent[0][0] == 200

    ok, h = _get(["api", "market", "hour-heat"], handler=FakeHandler(authed=False), jobs=jobs)
    assert ok and h.sent[0][0] == 401

    exports = (
        (["api", "market", "hour-heat", "export"], "market_hour_heat_active.csv", "hour"),
        (["api", "market", "weekend-share", "export"], "market_weekend_share_active.csv", "weekend"),
        (["api", "market", "source-concentration", "export"], "market_source_concentration_active.csv", "hhi"),
        (["api", "market", "title-nouns", "export"], "market_title_nouns_active.csv", "noun"),
    )
    for parts, fname, needle in exports:
        ok, h = _get(parts, "scope=active", jobs=jobs)
        assert ok and h.raw_code == 200, parts
        assert fname in h.raw_headers.get("content-disposition", "")
        text = h.wfile.getvalue().decode("utf-8-sig")
        assert needle in text.lower(), (parts, needle)
    ms.reset_cache()


def test_explorer_ui_mentions_new_panels():
    page = (HERE / "static" / "market_explore.html").read_text(encoding="utf-8")
    for needle in (
        "Ingest hour heat (ET)",
        "Weekend vs weekday (ET)",
        "Source concentration (HHI)",
        "ATS concentration (HHI)",
        "Employer HHI by role family",
        "Pay by seniority (disclosed only)",
        "Remote share week-over-week",
        "Title role nouns",
        "Title verbs by role family",
        "/api/market/hour-heat/export",
        "/api/market/title-nouns/export",
        "/api/market/pay-by-seniority/export",
        "Posting weekday heat",
        "Employer concentration (HHI)",
        "Title action verbs",
    ):
        assert needle in page, needle


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print(f"ok {name}")
    print("OK test_market_more")
