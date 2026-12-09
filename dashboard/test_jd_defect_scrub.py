"""Current-path display scrub. Dummy fixtures only — does not read jobs.db."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

JS = Path(__file__).resolve().parent / "static" / "jd_format.js"

CLEAN_HTML = (
    "<h3>About the Job</h3>"
    "<ul>"
    "<li>Build radar models for the team.</li>"
    "<li>Test prototypes in the lab.</li>"
    "<li>Share results with the group.</li>"
    "</ul>"
    "<p>Turn a mission question into a tractable problem.</p>"
)
CLEAN_EXPECTED = (
    '<h3 class="jd-heading jd-section">About the Job</h3>'
    '<ul class="jd-list">'
    "<li>Build radar models for the team.</li>"
    "<li>Test prototypes in the lab.</li>"
    "<li>Share results with the group.</li>"
    "</ul>"
    '<p class="jd-p">Turn a mission question into a tractable problem.</p>'
)

_NODE = r"""
const fs = require("fs");
let buf = "";
process.stdin.on("data", (d) => { buf += d; });
process.stdin.on("end", () => {
  const payload = JSON.parse(buf);
  const mod = require(payload.js);
  const out = {};
  for (const [key, spec] of Object.entries(payload.samples)) {
    if (spec.kind === "html") {
      const html = mod.renderStoredJdHtml(spec.text);
      out[key] = { html, stable: mod.renderStoredJdHtml(spec.text) === html };
    } else if (spec.kind === "champion") {
      const current = mod.renderStoredJdHtml(spec.html);
      const choice = mod.selectJdChampion({
        plain: spec.plain,
        html: spec.html,
        currentHtml: spec.useRaw ? spec.html : current
      });
      out[key] = {
        html: choice.html,
        note: choice.note,
        source: choice.source,
        li: (choice.html.match(/<li\b/gi) || []).length,
        heads: (choice.html.match(/<h[1-4]\b/gi) || []).length
      };
    } else {
      const html = mod.formatJdHtml(spec.text);
      out[key] = { html, stable: mod.formatJdHtml(spec.text) === html };
    }
  }
  process.stdout.write(JSON.stringify(out));
});
"""


def render_all() -> dict:
    samples = {
        "travoom_latin1": {"text": (
            "Company Description\n"
            "Build the AI that replaces search with conversation.\n"
            "AskOle is building something fundamentally different from today\u00e2\u0080\u0099s ticket exchanges.\n"
            "We\u00e2\u0080\u0099re eliminating that entire experience.\n"
            "Company Description\u00c2\n"
            "What You\u00e2\u0080\u0099ll Build\n"
            "\u00c2\n"
            "You\u00e2\u0080\u0099ll architect the layer.\n"
        )},
        "travoom_cp1252": {"text": "today\u00e2\u20ac\u2122s ticket \u00e2\u20ac\u0153quote\u00e2\u20ac\u009d and a \u00e2\u20ac\u00a2 bullet"},
        "c1_quotes": {"text": "He said \u0093hello\u0094 and it\u0092s fine \u0095 item"},
        "bullet_latin1": {"text": "Bring\n\u00e2\u0080\u00a2 Python\n\u00e2\u0080\u00a2 SQL"},
        "dashes": {"text": "Range \u00e2\u0080\u0093 short \u00e2\u0080\u0094 long \u00e2\u0080\u00a6 more"},
        "blank_lines": {"text": "Para one stays.\n\n\n\n\nPara two stays."},
        "kept_break": {"text": "First sentence about the work.\n\nSecond sentence about the team."},
        "colon_heading": {"text": "WHAT YOU WILL DO\n:\nContribute to the direction of the team and the roadmap."},
        "semi_heading": {"text": "Requirements\n;\nPython and SQL for the pipeline."},
        "orphan_period": {"text": "Explore Our Benefits\n.\nProtecting yourself from recruitment scams matters to every applicant here."},
        "salary_dash": {"text": "US Salary Range\n$165,000\n\u2014\n$218,000 USD\nThe salary range is wide for this role."},
        "social_comma": {"text": "Follow the company on\nFacebook\n,\nInstagram\n,\nX"},
        "lead_period": {"text": "Check speed at\nhttps://www.speedtest.net/\n. This gives you an update as to how fast the link is."},
        "place_hyphen": {"text": "Location\n-\nToronto, Pittsburgh, Montreal or Boston"},
        "place_hyphen_tail": {"text": "Location -\nToronto, Pittsburgh, Montreal or Boston"},
        "zero_width": {"text": "preparing applications.\n\n\u200d\nThe team you will join works daily on models."},
        "soft_hyphen": {"text": "Take responsi\u00adbility for the model quality."},
        "rtl_mark": {"text": "Meet the team\u200e today in the lab."},
        "nbsp_plain": {"text": "full-time\u00a0employees including benefits"},
        "entity_plain": {"text": "today&#8217;s work &amp; research"},
        "hash_heading": {"text": "Intro sentence about the work we do.\n\n### **ABOUT THE TEAM**\n\nWe build models for operators."},
        "clean_sentence": {"text": "It's a clean sentence with an apostrophe and a list marker below.\n- Keep this bullet intact for the team."},
        "split_salary": {"text": "Location\nJoint Base, VA, On-Site\n\nS\nalary Range\n$85,000-$105,000"},
        "unrelated_lines": {"text": "A\nthe team meets daily.\n\nDo\nnot invent a heading here."},
        "html_link": {"kind": "html", "text": (
            "<p>Learn more about the ITAR <a href=\"https://example.com/itar\">here</a>.</p>"
            "<p>Ignore <a href=\"javascript:alert(1)\">this</a>.</p>"
        )},
        "plain_link": {"text": "Read the policy <a href=\"https://example.com/policy\">here</a> before you apply."},
        "html_clean": {"kind": "html", "text": CLEAN_HTML},
        "html_nbsp": {"kind": "html", "text": (
            "<p>full-time employees, including:\u00a0</p><p>\u00a0</p>"
            "<h3>Benefits</h3><ul><li>Medical</li><li>Dental</li></ul>"
        )},
        "html_entity": {"kind": "html", "text": (
            "<p>Data &amp; Operations team</p><ul><li>SQL</li><li>Python</li></ul>"
        )},
        "html_blank": {"kind": "html", "text": (
            "<p>Intro paragraph for the role.</p><p></p><p><br><br><br></p>"
            "<ul><li>First duty for the team.</li><li>Second duty for the team.</li></ul>"
        )},
        "html_colon": {"kind": "html", "text": (
            "<h2>WHAT YOU WILL DO</h2><p>:</p><p>Contribute to the direction of the team.</p>"
        )},
        "html_mojibake": {"kind": "html", "text": (
            "<ul><li>Build radar models.</li><li>Test prototypes.</li></ul>"
            "<p>today\u00e2\u0080\u0099s work</p>"
        )},
        "champ_mojibake": {
            "kind": "champion",
            "useRaw": True,
            "html": (
                "<ul><li>Build radar models.</li><li>Test prototypes.</li></ul>"
                "<p>today\u00e2\u0080\u0099s work</p>"
            ),
            "plain": "Build radar models.\nTest prototypes.\ntoday's work\n",
        },
        "champ_clean": {
            "kind": "champion",
            "useRaw": False,
            "html": CLEAN_HTML,
            "plain": (
                "About the Job\n"
                "Build radar models for the team.\n"
                "Test prototypes in the lab.\n"
                "Share results with the group.\n"
                "Turn a mission question into a tractable problem.\n"
            ),
        },
    }
    proc = subprocess.run(
        ["node", "-e", _NODE],
        input=json.dumps({"js": str(JS), "samples": samples}),
        text=True,
        capture_output=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    return json.loads(proc.stdout)


def test_travoom_latin1_mojibake_and_lone_acirc():
    html = render_all()["travoom_latin1"]["html"]
    assert "\u00e2" not in html
    assert "\u00c2" not in html
    assert "today\u2019s ticket exchanges" in html
    assert "We\u2019re eliminating" in html
    assert "You\u2019ll architect" in html
    assert "ticket exchanges" in html
    assert "conversation" in html


def test_cp1252_quotes_and_dashes_and_c1_and_bullets():
    rows = render_all()
    cp = rows["travoom_cp1252"]["html"]
    assert "today\u2019s ticket" in cp
    assert "\u201cquote\u201d" in cp
    assert "\u2022" in cp
    assert "\u00e2" not in cp
    c1 = rows["c1_quotes"]["html"]
    assert "\u201chello\u201d" in c1
    assert "it\u2019s fine" in c1
    assert "\u2022" in c1
    assert "\u0093" not in c1
    bullets = rows["bullet_latin1"]["html"]
    assert "<li>Python</li>" in bullets
    assert "<li>SQL</li>" in bullets
    dashes = rows["dashes"]["html"]
    assert "\u2013" in dashes and "\u2014" in dashes and "\u2026" in dashes


def test_blank_lines_collapse_but_paragraphs_stay():
    rows = render_all()
    blank = rows["blank_lines"]["html"]
    assert blank.count("<p") == 2
    assert "Para one stays." in blank and "Para two stays." in blank
    kept = rows["kept_break"]["html"]
    assert kept.count("<p") == 2
    assert "First sentence about the work." in kept
    assert "Second sentence about the team." in kept


def test_stranded_punctuation():
    rows = render_all()
    colon = rows["colon_heading"]["html"]
    assert ">WHAT YOU WILL DO<" in colon or ">WHAT YOU WILL DO:<" in colon
    assert "<p>:</p>" not in colon
    assert "Contribute to the direction" in colon
    semi = rows["semi_heading"]["html"]
    assert ">Requirements<" in semi or ">Requirements;<" in semi
    assert "Python and SQL" in semi
    period = rows["orphan_period"]["html"]
    assert ">Explore Our Benefits<" in period
    assert "recruitment scams" in period
    assert "<p>.</p>" not in period
    salary = rows["salary_dash"]["html"]
    assert "$165,000 \u2014 $218,000 USD" in salary
    social = rows["social_comma"]["html"]
    assert "Facebook," in social and "Instagram," in social
    lead = rows["lead_period"]["html"]
    assert "<p>.</p>" not in lead and ">.</p>" not in lead
    assert "speedtest.net/." in lead
    assert "This gives you an update" in lead
    place = rows["place_hyphen"]["html"]
    assert "<p>-</p>" not in place
    assert ">Location<" in place
    assert "<li>Toronto, Pittsburgh, Montreal or Boston</li>" in place
    tail = rows["place_hyphen_tail"]["html"]
    assert "<p>-</p>" not in tail
    assert ">Location<" in tail
    assert "Toronto, Pittsburgh, Montreal or Boston" in tail


def test_invisible_nbsp_entities_and_markdown_hashes():
    rows = render_all()
    zw = rows["zero_width"]["html"]
    assert "\u200d" not in zw
    assert "preparing applications." in zw
    assert "works daily" in zw
    soft = rows["soft_hyphen"]["html"]
    assert "\u00ad" not in soft
    assert "responsibility" in soft
    rtl = rows["rtl_mark"]["html"]
    assert "\u200e" not in rtl
    assert "Meet the team today" in rtl
    nbsp = rows["nbsp_plain"]["html"]
    assert "\u00a0" not in nbsp
    assert "full-time employees" in nbsp
    ent = rows["entity_plain"]["html"]
    assert "&#8217;" not in ent
    assert "today\u2019s work" in ent
    assert "&amp; research" in ent
    hashed = rows["hash_heading"]["html"]
    assert "###" not in hashed
    assert "ABOUT THE TEAM" in hashed
    clean = rows["clean_sentence"]["html"]
    assert "It&#39;s a clean sentence" in clean
    assert "<li>Keep this bullet intact for the team.</li>" in clean
    assert rows["clean_sentence"]["stable"] is True


def test_html_path_keeps_clean_lists_and_scrubs_defects():
    rows = render_all()
    clean = rows["html_clean"]["html"]
    assert clean == CLEAN_EXPECTED
    assert rows["html_clean"]["stable"] is True
    nbsp = rows["html_nbsp"]["html"]
    assert nbsp.count("<li") == 2
    assert nbsp.count("<h3") == 1
    assert "\u00a0" not in nbsp
    assert "<p></p>" not in nbsp
    assert "<p> </p>" not in nbsp.replace("\u00a0", " ")
    assert "Medical" in nbsp and "Dental" in nbsp
    entity = rows["html_entity"]["html"]
    assert "Data &amp; Operations" in entity
    assert "&amp;amp;" not in entity
    assert entity.count("<li") == 2
    blank = rows["html_blank"]["html"]
    assert blank.count("<li") == 2
    assert "<p></p>" not in blank
    assert "<br><br><br>" not in blank
    colon = rows["html_colon"]["html"]
    assert "WHAT YOU WILL DO:" in colon
    assert "<p>:</p>" not in colon
    assert colon.count("<h2") == 1
    moji = rows["html_mojibake"]["html"]
    assert moji.count("<li") == 2
    assert "today\u2019s work" in moji
    assert "\u00e2" not in moji
    salary = rows["split_salary"]["html"]
    assert "Salary Range" in salary
    assert ">S<" not in salary
    assert "alary Range" not in salary.replace("Salary Range", "")
    unrelated = rows["unrelated_lines"]["html"]
    assert "Athe" not in unrelated
    assert "Donot" not in unrelated
    link = rows["html_link"]["html"]
    assert 'href="https://example.com/itar"' in link
    assert 'target="_blank"' in link
    assert "noopener" in link
    assert ">here</a>" in link
    assert "javascript:" not in link
    plain_link = rows["plain_link"]["html"]
    assert 'href="https://example.com/policy"' in plain_link
    assert ">here</a>" in plain_link


def test_champion_scrubs_structured_mojibake_and_keeps_clean_lists():
    rows = render_all()
    bad = rows["champ_mojibake"]
    assert bad["li"] == 2
    assert "no upgrade" not in bad["note"]
    assert "today\u2019s work" in bad["html"]
    assert "\u00e2" not in bad["html"]
    assert "Build radar models." in bad["html"]
    clean = rows["champ_clean"]
    assert clean["li"] == 3
    assert clean["heads"] >= 1
    assert "Build radar models for the team." in clean["html"]
    assert "Test prototypes in the lab." in clean["html"]
    assert "Share results with the group." in clean["html"]
    assert clean["note"] == "No safe cleanup \u2014 text already clean"
