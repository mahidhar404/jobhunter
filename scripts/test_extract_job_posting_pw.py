#!/usr/bin/env python3
"""Tests for extract_job_posting Playwright tier (mocked)."""
from __future__ import annotations

import sys
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))

import extract_job_posting as ejp  # noqa: E402


def test_playwright_tier_after_thin_http() -> None:
    thin = "<html><body><nav>Home Careers</nav></body></html>"
    rich = (
        "<html><head><title>ML Engineer at Acme</title></head><body>"
        + ("<p>We are hiring an ML engineer with deep learning experience. " * 30)
        + "</p></body></html>"
    )
    with patch.object(ejp, "fetch_html", return_value=thin):
        with patch.object(ejp, "KNOWN_ATS_TRIERS", []):
            with patch("scrapling_fetch.scrapling_available", return_value=False):
                with patch(
                    "pw_fetch_html.fetch_html_playwright", return_value=rich
                ) as pw:
                    result = ejp.extract(
                        "https://careers.example.com/jobs/ml-1",
                        allow_playwright=True,
                    )
    assert result is not None
    assert result.get("description")
    assert len(result["description"]) >= ejp.MIN_DESCRIPTION_CHARS
    pw.assert_called_once()


def test_workday_uses_cxs_api_not_playwright() -> None:
    sample = {
        "jobPostingInfo": {
            "title": "Applied Researcher I",
            "jobDescription": "<p>" + ("Build trustworthy AI systems. " * 40) + "</p>",
            "location": "New York, NY",
        },
        "hiringOrganization": {"name": "Capital One"},
    }
    url = (
        "https://capitalone.wd12.myworkdayjobs.com/Capital_One/job/"
        "New-York-NY/Applied-Researcher-I--AI-Foundations--VLM-_R999796-1"
    )
    with patch.object(ejp, "fetch_json", return_value=sample):
        with patch("pw_fetch_html.fetch_html_playwright") as pw:
            result = ejp.extract(url, allow_playwright=True)
    assert result is not None
    assert "trustworthy AI systems" in (result.get("description") or "")
    pw.assert_not_called()


def test_jazzhr_html_job_description() -> None:
    html = """
    <html><head><title>Senior Data Engineer - Acme</title>
    <script type="application/ld+json">{"@type":"Organization","name":"Acme"}</script>
    </head><body>
    <div id="job-description">
      Architect data models across SAP Core and PostgreSQL for a new platform.
      """ + ("Experience with ETL pipelines and warehouse design. " * 20) + """
    </div></body></html>
    """
    with patch.object(ejp, "fetch_html", return_value=html):
        result = ejp.extract(
            "https://acme.applytojob.com/apply/abc/Senior-Data-Engineer",
            allow_playwright=False,
        )
    assert result is not None
    assert "Architect data models" in (result.get("description") or "")


def test_posting_url_strips_ats_apply_suffixes() -> None:
    assert ejp.posting_url(
        "https://jobs.lever.co/nextgenfed/335cfd8f-003b-4051-ba96-bce990df5e80/apply"
    ) == "https://jobs.lever.co/nextgenfed/335cfd8f-003b-4051-ba96-bce990df5e80"
    assert ejp.posting_url(
        "https://boards.greenhouse.io/acme/jobs/12345/apply?gh_jid=12345"
    ) == "https://boards.greenhouse.io/acme/jobs/12345"
    assert ejp.posting_url(
        "https://jobs.ashbyhq.com/acme/aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee/application"
    ) == "https://jobs.ashbyhq.com/acme/aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"
    # JazzHR job pages use /apply/{id}/title — that is the posting, not a suffix.
    jazz = "https://acme.applytojob.com/apply/abc/Senior-Data-Engineer"
    assert ejp.posting_url(jazz) == jazz


def test_try_lever_apply_url_uses_postings_api_lists() -> None:
    apply = (
        "https://jobs.lever.co/nextgenfed/335cfd8f-003b-4051-ba96-bce990df5e80/apply"
    )
    intro = (
        "NextGen is seeking an Application/Agentic AI Engineer to support "
        "mission objectives using ReadiChat. Translate mission requirements "
        "into scalable AI-enabled solutions."
    )
    api = {
        "text": "Application/Agentic AI Engineer",
        "categories": {"location": "Remote"},
        "descriptionPlain": intro,
        "lists": [
            {
                "text": "Position Requirements",
                "content": "<ul><li>" + ("Python and agent orchestration. " * 20) + "</li></ul>",
            }
        ],
    }
    apply_html = "<html><body><p>" + intro + "</p></body></html>"

    def fake_json(url, *args, **kwargs):
        assert "api.lever.co/v0/postings/nextgenfed/335cfd8f-003b-4051-ba96-bce990df5e80" in url
        return api

    with patch.object(ejp, "fetch_json", side_effect=fake_json):
        with patch.object(ejp, "fetch_html", return_value=apply_html) as html:
            result = ejp.extract(apply, allow_playwright=False)
    assert result is not None
    desc = result.get("description") or ""
    assert "Position Requirements" in desc
    assert "Python and agent orchestration" in desc
    assert len(desc) > len(intro)
    html.assert_not_called()


def test_lever_apply_fetches_posting_html_after_api_miss() -> None:
    apply = "https://jobs.lever.co/acme/aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee/apply"
    posting = "https://jobs.lever.co/acme/aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"
    rich = (
        "<html><head><title>ML Engineer</title></head><body>"
        '<div id="job-description"><h2>Requirements</h2><p>'
        + ("Build and ship models with Python and SQL. " * 40)
        + "</p></div></body></html>"
    )
    fetched: list[str] = []

    def fake_html(url: str):
        fetched.append(url)
        if url == posting:
            return rich
        return "<html><body>Apply now</body></html>"

    with patch.object(ejp, "try_lever", return_value=None), patch.object(
        ejp, "KNOWN_ATS_TRIERS", [ejp.try_lever]
    ):
        with patch.object(ejp, "fetch_html", side_effect=fake_html):
            with patch("pw_fetch_html.fetch_html_playwright") as pw:
                result = ejp.extract(apply, allow_playwright=True)
    assert result is not None
    assert "Requirements" in (result.get("description") or "")
    assert posting in fetched
    pw.assert_not_called()


def test_lever_skips_playwright_on_apply_url_after_api_and_html_miss() -> None:
    apply = "https://jobs.lever.co/jobgether/0daa94cf-2173-427e-a18f-4bbea57e7c7b/apply"
    posting = "https://jobs.lever.co/jobgether/0daa94cf-2173-427e-a18f-4bbea57e7c7b"
    called: list[str] = []

    def fake_pw(url: str):
        called.append(url)
        return None

    with patch.object(ejp, "try_lever", return_value=None), patch.object(
        ejp, "KNOWN_ATS_TRIERS", [ejp.try_lever]
    ):
        with patch.object(ejp, "fetch_html", return_value=None):
            with patch("scrapling_fetch.scrapling_available", return_value=False):
                with patch("pw_fetch_html.fetch_html_playwright", side_effect=fake_pw):
                    result = ejp.extract(apply, allow_playwright=True)
    assert result is None
    assert apply not in called
    assert posting in called


def test_allow_playwright_false() -> None:
    with patch.object(ejp, "fetch_html", return_value=None):
        with patch.object(ejp, "KNOWN_ATS_TRIERS", []):
            with patch("pw_fetch_html.fetch_html_playwright") as pw:
                result = ejp.extract(
                    "https://careers.example.com/jobs/x",
                    allow_playwright=False,
                )
    assert result is None
    pw.assert_not_called()


def test_aggregator_landing_destinations_parses_js_redirect() -> None:
    html = """
    <html><body><script>
    window.location.replace("https://www.ziprecruiter.com/kn/abc123?tsid=1");
    </script></body></html>
    """
    dests = ejp.aggregator_landing_destinations(html, "https://www.adzuna.com/land/ad/1")
    assert dests == ["https://www.ziprecruiter.com/kn/abc123?tsid=1"]


def test_aggregator_landing_skips_appcast_click_tracking() -> None:
    html = """
    <html><body><a href="https://click.appcast.io/t/abc123?ppt=token">Apply</a></body></html>
    """
    dests = ejp.aggregator_landing_destinations(html, "https://www.adzuna.com/land/ad/1")
    assert dests == []


def test_aggregator_landing_finds_sprockets_apply_href() -> None:
    sprockets = (
        "https://jobs.sprockets.ai/en-US/roseinternational/ap-in/"
        "eyJfcmFpbHMiOnsibWVzc2FnZSI6Ik1lWWpnNak01In19"
    )
    html = f'<html><body><a href="{sprockets}">Apply for this job</a></body></html>'
    dests = ejp.aggregator_landing_destinations(html, "https://www.adzuna.com/details/5870516267")
    assert any("sprockets.ai" in d for d in dests)


def test_jd_fetch_urls_rewrites_adzuna_land_to_details() -> None:
    land = (
        "https://www.adzuna.com/land/ad/5857140767"
        "?se=uhe5ZHGh8RG33rXCGBHijQ&utm_medium=api"
    )
    urls = ejp.jd_fetch_urls(land)
    # Prefer land/posting first — /details/{id} is often 404 now.
    assert urls[0] == land or urls[0].startswith(
        "https://www.adzuna.com/land/ad/5857140767"
    )
    assert "https://www.adzuna.com/details/5857140767" in urls
    assert land in urls


def test_extract_unwraps_aggregator_to_ziprecruiter_http() -> None:
    adzuna = "https://www.adzuna.com/land/ad/999"
    zr = "https://www.ziprecruiter.com/jobs/v2/eyJ0ZXN0IjoxfQ==?tsid=1"
    adzuna_html = f'<html><script>window.location.replace("{zr}");</script></html>'
    rich = (
        "<html><head><title>Business Analyst</title></head><body>"
        "<h2>Job description</h2><h3>Business Analyst I</h3>"
        "<h4>Key Responsibilities</h4><ul>"
        + ("<li>Analyze data and build dashboards.</li>" * 30)
        + "</ul></body></html>"
    )

    def fake_html(url: str):
        if url == adzuna:
            return adzuna_html
        if url == zr:
            return rich
        return None

    with patch.object(ejp, "fetch_html", side_effect=fake_html):
        with patch.object(ejp, "KNOWN_ATS_TRIERS", []):
            with patch("pw_fetch_html.fetch_html_playwright") as pw:
                result = ejp.extract(adzuna, allow_playwright=False)
    assert result is not None
    desc = result.get("description") or ""
    assert "Key Responsibilities" in desc
    assert len(desc) >= ejp.MIN_DESCRIPTION_CHARS
    pw.assert_not_called()


def test_jazzhr_prefers_longer_html_over_short_ldjson() -> None:
    html = """
    <html><head><title>Senior Data Engineer - Acme</title>
    <script type="application/ld+json">
    {"@type":"JobPosting","title":"Senior Data Engineer",
     "description":"<p>Acme is hiring in Austin.</p>"}
    </script>
    </head><body>
    <div id="job-description">
      <p>Acme is hiring in Austin.</p>
      <h2>Responsibilities</h2>
      <ul><li>Architect data models across SAP Core and PostgreSQL.</li></ul>
      <h2>Requirements</h2>
      <p>""" + ("Experience with ETL pipelines and warehouse design. " * 25) + """</p>
    </div></body></html>
    """
    with patch.object(ejp, "fetch_html", return_value=html):
        result = ejp.extract(
            "https://acme.applytojob.com/apply/abc/Senior-Data-Engineer",
            allow_playwright=False,
        )
    assert result is not None
    desc = result.get("description") or ""
    assert "Responsibilities" in desc
    assert "Architect data models" in desc
    assert len(desc) > 400


IBEGIN_SPA_GARBAGE = (
    ": {{job.dateApplyBy}}x{{(4 newIndex) + 1}} "
    "{{4 (newIndex + 1) > savedJobsList.length ? savedJobsList.length "
    ": 4 * (newIndex + 1)}} {{savedJobsList.length}}"
)


def test_extract_rejects_ibegin_spa_template_shell() -> None:
    """HTTP scrape of the iBegin Angular shell is not a job description."""
    html = f"""
    <html><head><title>TCS iBegin</title></head><body>
    <div id="job-description">{IBEGIN_SPA_GARBAGE}</div>
    </body></html>
    """
    with patch.object(ejp, "fetch_html", return_value=html):
        with patch.object(ejp, "KNOWN_ATS_TRIERS", []):
            result = ejp.extract(
                "https://ibegin.tcsapps.com/candidate/jobs/search",
                allow_playwright=False,
            )
    desc = (result or {}).get("description") or ""
    assert IBEGIN_SPA_GARBAGE not in desc
    assert result is None or not desc.strip()


def test_extract_keeps_normal_jd_paragraph() -> None:
    body = (
        "About the role. Design production LLM applications for US clients. "
        "Requirements. Experience with Python, RAG pipelines, and evaluation. "
        * 8
    )
    html = f"""
    <html><head><title>Gen AI Developer</title></head><body>
    <div id="job-description">{body}</div>
    </body></html>
    """
    with patch.object(ejp, "fetch_html", return_value=html):
        result = ejp.extract(
            "https://acme.applytojob.com/apply/abc/Gen-AI-Developer",
            allow_playwright=False,
        )
    assert result is not None
    assert "RAG pipelines" in (result.get("description") or "")


if __name__ == "__main__":
    test_playwright_tier_after_thin_http()
    test_workday_uses_cxs_api_not_playwright()
    test_jazzhr_html_job_description()
    test_jazzhr_prefers_longer_html_over_short_ldjson()
    test_posting_url_strips_ats_apply_suffixes()
    test_try_lever_apply_url_uses_postings_api_lists()
    test_lever_apply_fetches_posting_html_after_api_miss()
    test_lever_skips_playwright_on_apply_url_after_api_and_html_miss()
    test_allow_playwright_false()
    test_aggregator_landing_destinations_parses_js_redirect()
    test_aggregator_landing_finds_sprockets_apply_href()
    test_extract_unwraps_aggregator_to_ziprecruiter_http()
    test_extract_rejects_ibegin_spa_template_shell()
    test_extract_keeps_normal_jd_paragraph()
    print("ok")
