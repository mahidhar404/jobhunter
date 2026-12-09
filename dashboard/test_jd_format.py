"""Render-time JD formatter. Dummy fixtures only — does not read jobs.db."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

JS = Path(__file__).resolve().parent / "static" / "jd_format.js"

NUCOT = """**Company:** NUCOT

**Program:** Data Science with Python & Generative AI

**Build Your Career in Data Science, AI & Generative AI!**
-----------------------------------------------------------

Are you a fresher or recent graduate?

**What Will You Learn?**
------------------------

* Python Programming
* Machine Learning
- Generative AI
"""

UNCLEAN = (
    "We build forecasting models for retail teams.About the Role "
    "You will partner with analysts on weekly forecasts."
    "Requirements 3 years of Python. You will: design pipelines; "
    "write tests; review model quality.Benefits Medical coverage."
)

XSS = (
    '<script>alert(1)</script>\n'
    '<img src=x onerror="alert(1)">\n'
    '[click](javascript:alert(1))\n'
    '**Company:** <b>Nope</b>'
)

_NODE = r"""
const fs = require("fs");
let buf = "";
process.stdin.on("data", (d) => { buf += d; });
process.stdin.on("end", () => {
  const payload = JSON.parse(buf);
  const { formatJdHtml, renderStoredJdHtml } = require(payload.js);
  const out = {};
  for (const [key, value] of Object.entries(payload.samples)) {
    const render = key.indexOf("html:") === 0 ? renderStoredJdHtml : formatJdHtml;
    const html = render(value);
    out[key] = { html, stable: render(value) === html };
  }
  process.stdout.write(JSON.stringify(out));
});
"""


def render_all() -> dict:
    proc = subprocess.run(
        ["node", "-e", _NODE],
        input=json.dumps({"js": str(JS), "samples": {
            "nucot": NUCOT,
            "unclean": UNCLEAN,
            "xss": XSS,
            "case": CASE,
            "apos": APOS,
            "numbered": NUMBERED,
            "md_numbered": MD_NUMBERED,
            "wall": WALL,
            "amazon": AMAZON_WALL,
            "html:greenhouse": GREENHOUSE_HTML,
        }}),
        text=True,
        capture_output=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    return json.loads(proc.stdout)


def test_nucot_markdown_fields_heading_bullets():
    html = render_all()["nucot"]["html"]
    assert 'class="jd-field"' in html
    assert "<strong class=\"jd-strong\">Company:</strong> NUCOT" in html
    assert "Python &amp; Generative AI" in html
    assert "jd-heading" in html
    assert "Build Your Career in Data Science" in html
    assert "<ul class=\"jd-list\">" in html
    assert "<li>Python Programming</li>" in html
    assert "<li>Generative AI</li>" in html
    assert "<a " not in html
    assert "<img" not in html
    assert "<script" not in html.lower()


def test_unclean_paragraph_breaks_headers_and_duties():
    row = render_all()["unclean"]
    html = row["html"]
    assert row["stable"] is True
    assert html.count("jd-heading") >= 3
    assert ">About the Role<" in html
    assert ">Requirements<" in html
    assert ">Benefits<" in html
    assert "<li>design pipelines</li>" in html
    assert "<li>write tests</li>" in html
    assert "<li>review model quality</li>" in html
    assert "forecasting models" in html
    assert "<script" not in html.lower()


CASE = (
    "We build forecasting models for retail teams.\n"
    "about the role\n"
    "You will partner with analysts on weekly forecasts.\n"
    "ABOUT US\n"
    "A research group in Austin.\n"
    "Minimum qualifications\n"
    "3 years of Python."
)

APOS = "WHAT YOU'LL DO\nShip forecasting models.\nWhat You'll Do\nReview model quality."

NUMBERED = (
    "Requirements\n"
    "1. Design pipelines\n"
    "2. Write tests\n"
    "3. Review model quality."
)

MD_NUMBERED = "**Team:** Research\n\n1. Design pipelines\n2. Write tests\n"


def test_case_and_apostrophe_headers():
    rows = render_all()
    case = rows["case"]["html"]
    apos = rows["apos"]["html"]
    assert case.count("jd-heading") >= 3
    assert ">about the role<" in case
    assert ">ABOUT US<" in case
    assert ">Minimum qualifications<" in case
    assert apos.count("jd-heading") >= 2
    assert "YOU&#39;LL DO" in apos or "You&#39;ll Do" in apos
    assert "<script" not in case.lower()
    assert rows["case"]["stable"] is True


def test_own_line_numbered_list():
    rows = render_all()
    html = rows["numbered"]["html"]
    md = rows["md_numbered"]["html"]
    assert "<ol class=\"jd-list jd-ol\">" in html
    assert html.count("<li>") >= 3
    assert "<li>Design pipelines</li>" in html
    assert "<li>Write tests</li>" in html
    assert "<ol class=\"jd-list jd-ol\">" in md
    assert md.count("<li>") >= 2
    assert rows["numbered"]["stable"] is True


WALL = (
    "We train models for messaging. THE ROLE You own production ML systems daily.\n"
    "Team Culture\n"
    "We hire researchers who ship.\n"
    "Benefits Medical and dental coverage."
)

AMAZON_WALL = (
    "Do you want to use science to protect customer trust every day? Do you enjoy "
    "solving ambiguous problems with models? The prevention team builds systems so "
    "customers can shop with confidence. Key job responsibilities - Own model "
    "development from problem definition to production. - Analyze historical datasets "
    "to uncover new patterns. A day in the life No two days are the same. You might "
    "dig into data, then meet engineers to plan a launch. About the team The group "
    "brings scientists and engineers together to ship prevention models. "
    "BASIC QUALIFICATIONS - 3+ years of building machine learning models for business "
    "applications - Experience programming in Python or a related language "
    "PREFERRED QUALIFICATIONS - PhD in computer science or a related field "
    "- Experience using Unix or Linux We are open to hiring candidates to work out "
    "of one of the following locations: City A or City B. 1. Publish the method. "
    "2. Review the model."
)

GREENHOUSE_HTML = (
    "<h2>About the Role</h2><p>Train models.</p>"
    "<ul><li>Python</li><li>SQL</li></ul>"
    "<script>alert(1)</script>"
    '<img src=x onerror="alert(1)">'
    '<p onclick="alert(2)">Safe</p>'
)


def test_zero_newline_wall_and_title_case_heading():
    row = render_all()["wall"]
    html = row["html"]
    assert row["stable"] is True
    assert ">THE ROLE<" in html
    assert ">Team Culture<" in html
    assert ">Benefits<" in html
    assert "production ML systems" in html
    assert "<script" not in html.lower()


def test_amazon_wall_sections_paragraphs_and_lists():
    row = render_all()["amazon"]
    html = row["html"]
    assert row["stable"] is True
    assert html.count("<h2") >= 6
    assert ">Key job responsibilities<" in html
    assert ">A day in the life<" in html
    assert ">About the team<" in html
    assert ">BASIC QUALIFICATIONS<" in html
    assert ">PREFERRED QUALIFICATIONS<" in html
    assert ">We are open to hiring candidates<" in html
    assert html.count("<p") >= 4
    assert html.count("<li>") >= 6
    assert "<li>Own model development from problem definition to production.</li>" in html
    assert "<li>Publish the method</li>" in html
    assert "<li>Review the model</li>" in html
    assert "<script" not in html.lower()
    assert "<img" not in html.lower()


def test_greenhouse_html_fixture_is_sanitized():
    row = render_all()["html:greenhouse"]
    html = row["html"]
    assert row["stable"] is True
    assert "jd-heading" in html
    assert ">About the Role<" in html
    assert "<li>Python</li>" in html
    assert "<li>SQL</li>" in html
    assert "Safe" in html
    assert "<script" not in html.lower()
    assert "onerror" not in html.lower()
    assert "onclick" not in html.lower()
    assert "<img" not in html.lower()


def test_xss_stays_escaped():
    html = render_all()["xss"]["html"]
    assert "&lt;script&gt;" in html
    assert "&lt;img" in html
    assert "&lt;b&gt;Nope&lt;/b&gt;" in html
    assert "<script" not in html.lower()
    assert "<img" not in html.lower()
    assert "<a " not in html
    assert "javascript:" in html
    assert 'class="jd-field"' in html
    assert render_all()["xss"]["stable"] is True
