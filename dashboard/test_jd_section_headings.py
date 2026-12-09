"""Section-heading promotion. Dummy fixtures only — does not read jobs.db."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

JS = Path(__file__).resolve().parent / "static" / "jd_format.js"

# Gold headings are substrings of the source. Negatives must emit none.
TRUE = [
    ("About us\nWe build forecasting tools for retail teams.", ["About us"], 0),
    ("About the company: Acme makes sensors for labs.", ["About the company"], 0),
    ("About the team\nScientists and engineers ship together.", ["About the team"], 0),
    ("About the job\nOwn the weekly forecast.", ["About the job"], 0),
    (
        "Responsibilities\n- Ship forecasting models each week\n- Review data quality with analysts",
        ["Responsibilities"],
        2,
    ),
    ("Key responsibilities: own production systems.", ["Key responsibilities"], 0),
    ("Qualifications\n- Python\n- SQL", ["Qualifications"], 2),
    ("Basic qualifications\n- 3 years of Python", ["Basic qualifications"], 1),
    ("Preferred qualifications\n- PhD in statistics", ["Preferred qualifications"], 1),
    ("Requirements:\n- Docker experience in production", ["Requirements"], 1),
    ("Minimum qualifications\n- A BS degree in a quantitative field", ["Minimum qualifications"], 1),
    ("Benefits\n- Medical coverage for the team\n- Dental coverage for the team", ["Benefits"], 2),
    (
        "Equal Opportunity Employer\n"
        "We are an equal opportunity employer and do not discriminate on the basis of "
        "race, color, religion, sex, national origin, disability, or age.",
        ["Equal Opportunity Employer"],
        0,
    ),
    (
        "EEO\nAcme is an equal opportunity employer and this legal sentence stays whole.",
        ["EEO"],
        0,
    ),
    (
        "EOE\nThis employer is an equal opportunity employer in every public posting.",
        ["EOE"],
        0,
    ),
    ("What you will do\n- Train forecasting models", ["What you will do"], 1),
    ("Who you are\nA builder who ships models.", ["Who you are"], 0),
    ("Nice to have:\n- Spark pipelines", ["Nice to have"], 1),
    ("Must have\n- Python\n- SQL", ["Must have"], 2),
    ("Compensation\nThe range is discussed with the recruiter later.", ["Compensation"], 0),
    ("Location:\nRemote, United States", ["Location"], 0),
    ("QualificationsWe are looking for a scientist who ships models.", ["Qualifications"], 0),
    (
        "We closed the loop.QualificationsWe are looking for a scientist who ships.",
        ["Qualifications"],
        0,
    ),
    ("about the role\nYou will partner with analysts on weekly forecasts.", ["about the role"], 0),
    (
        "We ship models.BenefitsMedical and dental stay in the description for readers.",
        ["Benefits"],
        0,
    ),
    ("Requirements\nPython and SQL.", ["Requirements"], 0),
    ("COMPENSATION & BENEFITS\nPay is discussed with the recruiter.", ["COMPENSATION & BENEFITS"], 0),
    (
        "Work Environment & Benefits\nThis position is collaborative and professional.",
        ["Work Environment & Benefits"],
        0,
    ),
]

NEGATIVE = [
    "Our benefits package includes medical, dental, and vision coverage.",
    "The benefits of working here are flexible hours and steady growth.",
    "The requirements for this role are broad and include teamwork.",
    "- Requirements gathering with stakeholders is part of the analyst job.",
    "• Requirements include SQL and Python for this analyst role.",
    "You must have Python experience to succeed in this research role.",
    "We are an equal opportunity employer and welcome all applicants to apply today.",
    "The work location is Austin or remote within the United States.",
    "Please read the compensation details in the offer letter after interviews.",
    "Nice to have a window seat is not how this team describes the job.",
    "Who you are matters less than what you ship each week on the team.",
    "This posting lists the benefits package near the end of the description.",
    "Candidates should discuss location preferences with the recruiter later.",
    "A strong requirements document helps the team ship the model.",
    "We reviewed minimum experience and preferred tools in the last meeting.",
    "The EEO statement is available from the recruiter upon request today.",
    "See EOE language in the employee handbook after you join the team.",
    "You will enjoy the responsibilities of mentoring one junior analyst here.",
    "About the company picnic last summer was a fun day for the staff.",
    "Key responsibilities are shared across the research pod each week.",
    "Qualifications include a degree and a portfolio of shipped work.",
    "- Build dashboards for the team. Requirements inside this bullet stay body text.",
    "EEOC forms are stored with the recruiting team after the hire.",
    "US employee benefits\n: Medical, dental, and vision insurance with a company contribution.",
]

LEGAL = (
    "We are an equal opportunity employer and do not discriminate on the basis of "
    "race, color, religion, sex, national origin, disability, or age."
)

GREENHOUSE = (
    "<h2>About the Role</h2><p>Train models.</p>"
    "<ul><li>Python</li><li>SQL</li><li>Statistics</li></ul>"
    "<h3>Benefits</h3><ul><li>Medical coverage</li></ul>"
)

_NODE = r"""
const fs = require("fs");
let buf = "";
process.stdin.on("data", (d) => { buf += d; });
process.stdin.on("end", () => {
  const payload = JSON.parse(buf);
  const mod = require(payload.js);
  const src = fs.readFileSync(payload.js, "utf8");
  function heads(html) {
    const out = [];
    const re = /<h[1-4][^>]*>([\s\S]*?)<\/h[1-4]>/gi;
    let m;
    while ((m = re.exec(html))) {
      out.push(m[1].replace(/<[^>]+>/g, "")
        .replace(/&amp;/g, "&")
        .replace(/&lt;/g, "<")
        .replace(/&gt;/g, ">")
        .replace(/&quot;/g, '"')
        .replace(/&#39;/g, "'"));
    }
    return out;
  }
  function li(html) { return (String(html).match(/<li\b/gi) || []).length; }
  const positive = payload.trueCases.map(([text, gold, bullets]) => {
    const html = mod.formatJdHtml(text);
    return { heads: heads(html), li: li(html), html, gold, bullets, text };
  });
  const negative = payload.negative.map((text) => {
    const html = mod.formatJdHtml(text);
    return { heads: heads(html), li: li(html), text };
  });
  const safe = mod.renderStoredJdHtml(payload.greenhouse);
  const choice = mod.selectJdChampion({
    plain: "About the Role Train models. Python SQL Statistics Benefits Medical coverage",
    html: payload.greenhouse,
    currentHtml: safe
  });
  const start = src.indexOf("function formatJdHtml(");
  const fn = src.slice(start, src.indexOf("\n  function ", start));
  process.stdout.write(JSON.stringify({
    positive,
    negative,
    greenhouseHeads: heads(safe),
    greenhouseLi: li(safe),
    greenhouseHtml: safe,
    championSource: choice.source,
    championHeads: heads(choice.html),
    championLi: li(choice.html),
    championHtml: choice.html,
    callsChampion: fn.indexOf("selectJdChampion") !== -1 || fn.indexOf("formatJdChampionHtml") !== -1,
    sectionCss: src.indexOf(".jd-body h2.jd-section") !== -1,
    marker: src.indexOf("jd-section-headings-1") !== -1
  }));
});
"""


def _run():
    proc = subprocess.run(
        ["node", "-e", _NODE],
        input=json.dumps({
            "js": str(JS),
            "trueCases": TRUE,
            "negative": NEGATIVE,
            "greenhouse": GREENHOUSE,
        }),
        text=True,
        capture_output=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    return json.loads(proc.stdout)


def test_section_heading_precision_recall_and_lists():
    out = _run()
    assert len(TRUE) >= 20
    assert len(NEGATIVE) >= 20
    gold_n = 0
    hit = 0
    false_pos = 0
    invented = []
    list_fail = []
    for row in out["positive"]:
        got = row["heads"]
        gold = row["gold"]
        gold_n += len(gold)
        for label in gold:
            if label in got:
                hit += 1
        for heading in got:
            if heading not in gold:
                false_pos += 1
            if heading not in row["text"]:
                invented.append(heading)
        if row["li"] < row["bullets"]:
            list_fail.append((row["text"][:40], row["li"], row["bullets"]))
    neg_bad = [row for row in out["negative"] if row["heads"]]
    for row in neg_bad:
        false_pos += len(row["heads"])
    recall = hit / gold_n
    neg_precision = (len(NEGATIVE) - len(neg_bad)) / len(NEGATIVE)
    predicted = hit + false_pos
    precision = 1.0 if predicted == 0 else hit / predicted
    assert not invented, invented
    assert not list_fail, list_fail
    assert recall >= 0.90, (recall, hit, gold_n)
    assert precision >= 0.95, (precision, false_pos)
    assert neg_precision >= 0.95, (neg_precision, [row["heads"] for row in neg_bad])
    assert out["callsChampion"] is False
    legal_row = next(row for row in out["positive"] if "Equal Opportunity Employer" in row["gold"])
    assert LEGAL in legal_row["html"]
    assert "Equal Opportunity Employer" in legal_row["heads"]
    assert legal_row["heads"] == ["Equal Opportunity Employer"]


def test_structured_html_is_not_flattened():
    out = _run()
    assert out["greenhouseHeads"] == ["About the Role", "Benefits"]
    assert out["greenhouseLi"] == 4
    assert "jd-section" in out["greenhouseHtml"]
    assert "<li>Python</li>" in out["greenhouseHtml"]
    assert "<li>Medical coverage</li>" in out["greenhouseHtml"]
    assert out["championSource"] == "current"
    assert out["championHeads"] == ["About the Role", "Benefits"]
    assert out["championLi"] == 4
    assert "&quot;" not in out["championHtml"]
    assert "</h2>" in out["championHtml"]
    assert "</li>" in out["championHtml"]
    assert out["sectionCss"] is True
    assert out["marker"] is True


def test_bullet_trap_stays_a_bullet():
    out = _run()
    trap = next(row for row in out["negative"] if row["text"].startswith("- Requirements gathering"))
    assert trap["heads"] == []
    assert trap["li"] >= 1
