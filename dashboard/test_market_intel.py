#!/usr/bin/env python3
"""market_intel: synthetic rows only (no jobs.db, no PII)."""
from __future__ import annotations

import sqlite3
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "dashboard"))

import market_intel as mi  # noqa: E402

NOW = datetime(2026, 10, 29, 12, 0, tzinfo=timezone.utc)


def _row(i, *, title="Data Scientist", loc="New York, NY", status="discovered", days_ago=1.0,
         company="Acme", source="indeed", sal=None):
    ts = (NOW - timedelta(days=days_ago)).isoformat()
    return {"id": i, "company": company, "title": title, "status": status, "location": loc, "source": source,
            "date_posted": ts[:10], "created_at": ts, "salary_min": sal, "salary_max": sal,
            "salary_min_fallback": None, "salary_max_fallback": None}


def test_india_region_code_is_not_indiana():
    assert mi.place_location("KA, IN")["kind"] == "international"
    assert mi.place_location("Hyderabad, TS, IN")["kind"] == "international"
    assert mi.place_location("Toronto, ON, CA")["kind"] == "international"
    assert mi.place_location("Indianapolis, IN")["name"] == "Indianapolis"
    assert mi.place_location("Fort Wayne, IN")["state"] == "IN"


def test_new_mexico_is_not_mexico():
    assert mi.place_location("New Mexico, United States")["state"] == "NM"
    assert mi.place_location("Remote, India")["kind"] == "international"


def test_location_kinds():
    assert mi.place_location("")["kind"] == "unknown"
    assert mi.place_location("US")["kind"] == "us"
    assert mi.place_location("Remote, US")["kind"] == "remote"
    assert mi.place_location("Grand Central, Manhattan")["name"] == "New York"
    assert mi.place_location("Charlotte, Mecklenburg County")["name"] == "Charlotte"
    assert mi.place_location("Boise, ID")["kind"] == "state"


def test_family_and_seniority():
    assert mi.title_family("Senior Data Scientist") == "Data Scientist"
    assert mi.title_family("Machine Learning Engineer") == "ML Engineer"
    assert mi.title_family("Staff Research Scientist") == "Research / Applied Science"
    assert mi.title_family("Barista") == "Other"
    assert mi.title_seniority("Senior ML Engineer") == "Senior / Lead"
    assert mi.title_seniority("Data Science Intern") == "Intern / New grad"
    assert mi.title_seniority("Data Scientist") == "Mid / unspecified"


def test_wow_delta_and_open_only_bubbles():
    rows = []
    for i in range(10):
        rows.append(_row(i, days_ago=2))          # this week
    for i in range(10, 15):
        rows.append(_row(i, days_ago=10))         # prior week
    rows.append(_row(99, status="deleted", days_ago=1))
    out = mi.compute(rows, now=NOW)
    ny = next(b for b in out["bubbles"] if b["name"] == "New York")
    assert ny["open"] == 15 and ny["new_7d"] == 10 and ny["new_prev_7d"] == 5
    assert ny["delta_7d_pct"] == 100.0
    fam = next(f for f in out["families"] if f["family"] == "Data Scientist")
    assert fam["deleted"] == 1 and fam["total_seen"] == 16


def test_recovered_backfill_excluded_from_trends():
    rows = [_row(i, source="recovered", days_ago=2) for i in range(40)]
    out = mi.compute(rows, now=NOW)
    assert sum(d["surfaced"] for d in out["trends"]["daily"]) == 0


def test_hyper_rollups_remote_salary_freshness_and_employers():
    rows = [
        _row(1, loc="Remote, US", company="Alpha", days_ago=1, sal=120000),
        _row(2, loc="Remote", company="Beta", days_ago=3, sal=130000),
        _row(3, loc="Austin, TX", company="Alpha", days_ago=2, sal=140000),
        _row(4, loc="Seattle, WA", company="Gamma", days_ago=10, sal=150000),
        _row(5, loc="New York, NY", company="Gamma", days_ago=40, sal=160000),
        _row(6, loc="Boise, ID", company="Delta", days_ago=0, sal=170000),
        _row(7, loc="Denver, CO", company="Eta", days_ago=5, sal=180000),
        _row(8, loc="San Jose, CA", company="Eta", days_ago=15, sal=190000),
        _row(9, status="deleted", loc="Remote", company="Ghost", days_ago=1, sal=999999),
    ]
    out = mi.compute(rows, now=NOW)
    hyper = out["hyper"]

    assert hyper["remote_share_pct"] == 25.0
    assert hyper["salary"]["coverage_pct"] == 100.0
    assert hyper["salary"]["median_mid"] == 155000
    assert hyper["salary"]["p25_mid"] == 132500
    assert hyper["salary"]["p75_mid"] == 177500

    fresh = hyper["freshness"]
    assert fresh["open_with_posted_date"] == 8
    assert fresh["median_age_days"] == 4
    assert fresh["pct_posted_7d"] == 62.5
    assert fresh["pct_older_30d"] == 12.5

    assert out["trends"]["top_hiring"][0]["company"] == "Alpha"
    assert out["trends"]["top_hiring"][0]["new_7d"] == 2


def test_single_employer_burst_flagged_and_not_headline():
    rows = [_row(i, loc="Boise, ID", company="OneCo", days_ago=1) for i in range(40)]
    rows += [_row(100 + i, loc="Austin, TX", company=f"C{i}", days_ago=1 + (i % 5)) for i in range(30)]
    rows += [_row(200 + i, loc="Austin, TX", company=f"D{i}", days_ago=9) for i in range(30)]
    out = mi.compute(rows, now=NOW)
    boise = next(b for b in out["bubbles"] if b["key"] == "state:ID")
    assert boise["burst"] is True
    brief = " ".join(x["text"] for x in out["news"]["internal_brief"] if x["tag"] == "MAP")
    assert "Austin" in brief and "Boise" not in brief and "Idaho" not in brief


def test_rising_terms_need_employer_diversity():
    rows = [_row(i, title="Zzyzx Data Scientist", company="Spam", days_ago=1) for i in range(30)]
    rows += [_row(100 + i, title="Quokka Data Scientist", company=f"Co{i}", days_ago=1) for i in range(30)]
    rows += [_row(200 + i, title="Data Scientist", company=f"Old{i}", days_ago=15) for i in range(60)]
    terms = {t["term"] for t in mi.compute(rows, now=NOW)["trends"]["rising_terms"]}
    assert "quokka" in terms and "zzyzx" not in terms


def test_external_news_is_off_and_no_payload_json_read(tmp_path):
    db = tmp_path / "jobs.db"
    conn = sqlite3.connect(db)
    conn.execute(
        "CREATE TABLE jobs (id INTEGER, company TEXT, title TEXT, status TEXT, location TEXT, source TEXT, "
        "date_posted TEXT, created_at TEXT, salary_min REAL, salary_max REAL, salary_min_fallback REAL, "
        "salary_max_fallback REAL, payload_json TEXT)"
    )
    conn.execute("INSERT INTO jobs VALUES (1,'Acme','Data Scientist','discovered','Seattle, WA','indeed',"
                 "'2026-10-28','2026-10-28T10:00:00+00:00',150000,170000,NULL,NULL,'SECRET-PAYLOAD')")
    conn.commit()
    conn.close()
    out = mi.build_payload(db, now=NOW)
    assert out["ok"] and out["news"]["external"]["enabled"] is False
    assert "SECRET-PAYLOAD" not in str(out)
    assert out["bubbles"][0]["name"] == "Seattle"
    assert mi.build_payload(tmp_path / "missing.db")["ok"] is False


class _H:
    def __init__(self, authed=True, guest=False):
        self.authed, self.guest, self.sent, self.files = authed, guest, [], []

    def _reject_if_unauthenticated(self):
        if not self.authed:
            self.sent.append(({"error": "authentication required"}, 401))
        return not self.authed

    def _reject_if_guest(self, action="modify dashboard state"):
        if self.guest:
            self.sent.append(({"error": "forbidden", "role": "guest", "action": action}, 403))
        return self.guest

    def _send_json(self, body, code=200):
        self.sent.append((body, code))

    def _send_file(self, path, ctype):
        self.files.append((Path(path).name, ctype))


def test_http_market_routes(monkeypatch):
    import http_market

    monkeypatch.setattr(mi, "cached_payload", lambda force=False: {"ok": True, "bubbles": []})
    static = ROOT / "dashboard" / "static"

    class P:
        query = "refresh=1"

    h = _H()
    assert http_market.try_handle_get(h, ["market"], P, static_dir=static)
    assert h.files == [("market.html", "text/html")]  # shell only, no data
    h = _H(authed=False)
    assert http_market.try_handle_get(h, ["market"], P, static_dir=static)
    assert h.sent[0][1] == 401 and not h.files
    h = _H()
    assert http_market.try_handle_get(h, ["api", "market", "intel"], P, static_dir=static)
    assert h.sent[0][1] == 200
    for kw, code in (({"authed": False}, 401), ({"guest": True}, 403)):
        h = _H(**kw)
        assert http_market.try_handle_get(h, ["api", "market", "intel"], P, static_dir=static)
        assert h.sent[0][1] == code
        if kw.get("guest"):
            assert h.sent[0][0]["action"] == "read market intel"
    assert not http_market.try_handle_get(_H(), ["api", "jobs"], P, static_dir=static)
