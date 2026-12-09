"""Unit tests for open-queue employer concentration (HHI + alert)."""

from __future__ import annotations

from open_employer_concentration import (
    MIN_JOBS_FOR_ALERT,
    compute_open_employer_concentration,
    iter_open_queue_jobs,
)


def _job(job_id: str, *, status: str = "discovered", company: str = "Co", **fields):
    return {"id": job_id, "status": status, "company": company, **fields}


def test_open_queue_excludes_stubs_and_non_open():
    jobs = [
        _job("open", company="Alpha"),
        _job("ready", status="ready_for_review", company="Beta"),
        _job("stub", company="StubCo", needs_url=True),
        _job("recovered", company="Rec", source="recovered", apply_url="", job_url=""),
        _job("deleted", status="deleted", company="Del"),
    ]
    assert len(iter_open_queue_jobs(jobs)) == 1
    out = compute_open_employer_concentration(jobs, min_alert_n=1)
    assert out["n_open"] == 1 and out["top"][0]["name"] == "Alpha"
    assert out["alert"] is True and "top1_share" in out["alert_reasons"]


def test_hhi_and_top_employers():
    jobs = [
        _job("a1", company="Alpha"),
        _job("a2", company="Alpha"),
        _job("b1", company="Beta"),
        _job("c1", company="Gamma"),
        _job("d1", company="Delta"),
        _job("e1", company="Epsilon"),
    ]
    out = compute_open_employer_concentration(jobs, min_alert_n=1)
    assert out["distinct"] == 5
    assert out["top"][0] == {"name": "Alpha", "count": 2, "pct": 33.3, "cum_pct": 33.3}
    expect_hhi = round(sum((100 * c / 6) ** 2 for c in (2, 1, 1, 1, 1)))
    assert out["hhi"] == expect_hhi
    assert out["label"] == "concentrated"
    assert out["alert"] is True


def test_diffuse_large_pool_no_alert():
    jobs = [_job(str(i), company=f"C{i % 50}") for i in range(200)]
    out = compute_open_employer_concentration(jobs)
    assert out["label"] == "diffuse"
    assert out["alert"] is False
    assert out["alert_reasons"] == []


def test_alert_requires_minimum_open_count():
    jobs = [_job(str(i), company="OnlyCo") for i in range(10)]
    out = compute_open_employer_concentration(jobs)
    assert out["label"] == "concentrated"
    assert out["n_open"] == 10
    assert out["n_open"] < MIN_JOBS_FOR_ALERT
    assert out["alert"] is False


def test_empty_jobs_safe():
    out = compute_open_employer_concentration([])
    assert out["n_open"] == 0
    assert out["hhi"] is None
    assert out["label"] is None
    assert out["alert"] is False
    assert out["top"] == []


def test_http_open_employers_route():
    from unittest import mock

    import server as srv

    handler = object.__new__(srv.Handler)
    handler.client_address = ("127.0.0.1", 9)
    handler.headers = {"Host": "127.0.0.1:8787"}
    handler.request_version = "HTTP/1.1"
    handler.path = "/api/open-employers"
    handler._send_json = mock.MagicMock()
    payload = {"n_open": 3, "alert": False}
    with (
        mock.patch.object(srv, "read_jobs", return_value={"jobs": []}) as read_jobs,
        mock.patch(
            "open_employer_concentration.compute_open_employer_concentration",
            return_value=payload,
        ) as compute,
    ):
        handler.do_GET()
    read_jobs.assert_called_once_with()
    compute.assert_called_once()
    handler._send_json.assert_called_once_with(payload)
