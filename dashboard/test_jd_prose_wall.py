"""Champion prose walls. Public JD wording only — no profile or credentials."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

JS = Path(__file__).resolve().parent / "static" / "jd_format.js"

# Flattened Parallel Bio posting (stored jd_full, markdown markers already gone).
PROSE = """
No amount of AI compute can fix bad bio data.
More than 95% of drugs that pass animal testing fail in human trials.
But most AI for drug discovery still learns from the same inputs behind that failure rate:
animal data, which has never tracked human outcomes
published human data, most of which can't be reproduced
cell lines that don't respond like living tissue
A model can only learn the biology it's trained on.
Our approach is already working. The quality of our biology has been validated by five Fortune 500 companies.
The role
You'll be our founding computational immunologist, and your job comes down to three things:
Generate the most valuable human immune data in the world.
You'll decide what we run on our organoids and why the data should exist.
Interpret it.
You'll prove the data reflects real human biology and work out what it's telling us.
Whom it's for
Your data and your reasoning serve:
our internal AI team, who train and evaluate models on it
frontier AI labs and world-model companies who license it
the AI and biology community, and anyone following our public evals and benchmarks
Everything else in the role serves those three jobs and the scientists who run them.
What you'll own
Experimental design.
Turn gaps in what our models can predict into experiments that close them for the next study.
Who you are
PhD in immunology, systems immunology, or a closely related field.
You use agentic coding tools to do rigorous biostatistics on donor-aware designs.
Bonus points
Organoid experience
Single-cell or spatial immunology at scale
You've built benchmarks, evals, or training datasets for biological AI
Human immune profiling or vaccine systems biology
Startup experience
Parallel Bio is an equal opportunity employer committed to fostering an inclusive and respectful workplace.
""".strip()

NEGATIVES = [
    "Our benefits package includes medical, dental, and vision coverage.",
    "The requirements for this role are broad and include teamwork.",
    "You must have Python experience to succeed in this research role.",
    "Who you are matters less than what you ship each week on the team.",
    "About the company picnic last summer was a fun day for the staff.",
    "Key responsibilities are shared across the research pod each week.",
    "Qualifications include a degree and a portfolio of shipped work.",
    "San Francisco",
    "The team ships models from the office each week and reviews them together.",
    "Build radar models for the team each week",
]

ANDURIL = (
    "<p>About Acme</p><ul>"
    "<li>Build radar models for the team.</li>"
    "<li>Test prototypes in the lab.</li>"
    "<li>Share results with the group.</li>"
    "</ul><h3>About the Job</h3>"
    "<p>Turn a mission question into a tractable problem.</p>"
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
        .replace(/&amp;/g, "&").replace(/&#39;/g, "'").replace(/&quot;/g, '"'));
    }
    return out;
  }
  function li(html) { return (String(html).match(/<li\b/gi) || []).length; }
  function paras(lines) {
    return lines.filter(Boolean).map((line) => "<p>" + line.replace(/&/g, "&amp;").replace(/</g, "&lt;") + "</p>").join("");
  }
  const proseCurrent = mod.formatJdHtml(payload.prose);
  const prose = mod.selectJdChampion({ plain: payload.prose, html: "", currentHtml: proseCurrent });
  const proseParas = mod.selectJdChampion({
    plain: payload.prose,
    html: "",
    currentHtml: paras(payload.prose.split("\n"))
  });
  const negative = payload.negatives.map((text) => {
    const parts = text.split("\n");
    const current = parts.map((line) => "<p>" + line + "</p>").join("")
      + "<p>The team ships models from the office each week and reviews them together.</p>";
    const choice = mod.selectJdChampion({ plain: text, html: "", currentHtml: current });
    return { heads: heads(choice.html), text };
  });
  const known = mod.selectJdChampion({
    plain: payload.knownPlain,
    html: "",
    currentHtml: paras(payload.knownPlain.split("\n"))
  });
  const glued = mod.selectJdChampion({
    plain: payload.glued,
    html: "",
    currentHtml: "<p>" + payload.glued + "</p><p>The scientist ships models every week for the team.</p>"
  });
  const clean = mod.selectJdChampion({
    plain: payload.cleanPlain,
    html: "",
    currentHtml: paras(payload.cleanPlain.split("\n"))
  });
  const andurilCurrent = mod.renderStoredJdHtml(payload.anduril);
  const anduril = mod.selectJdChampion({
    plain: "About Acme\nBuild radar models for the team.\n---\n",
    html: payload.anduril,
    currentHtml: andurilCurrent
  });
  const start = src.indexOf("function formatJdHtml(");
  const fn = src.slice(start, src.indexOf("\n  function ", start));
  process.stdout.write(JSON.stringify({
    beforeHeads: heads(proseCurrent),
    beforeLi: li(proseCurrent),
    heads: heads(prose.html),
    li: li(prose.html),
    note: prose.note,
    paraHeads: heads(proseParas.html),
    paraLi: li(proseParas.html),
    negative,
    knownHeads: heads(known.html),
    knownLi: li(known.html),
    gluedHeads: heads(glued.html),
    cleanNote: clean.note,
    cleanHeads: heads(clean.html),
    cleanLi: li(clean.html),
    andurilLi: li(anduril.html),
    andurilHeads: heads(anduril.html).length,
    andurilHtml: anduril.html,
    callsChampion: fn.indexOf("selectJdChampion") !== -1 || fn.indexOf("formatJdChampionHtml") !== -1,
    marker: src.indexOf("jd-prose-wall-1") !== -1
  }));
});
"""


def test_prose_wall_promotes_grounded_labels_and_keeps_lists():
    proc = subprocess.run(
        ["node", "-e", _NODE],
        input=json.dumps({
            "js": str(JS),
            "prose": PROSE,
            "negatives": NEGATIVES,
            "knownPlain": (
                "About the team\n"
                "Scientists and engineers ship models together each week.\n"
                "What you'll do\n"
                "Train forecasting models for the retail team every week.\n"
                "Requirements\n"
                "Python and SQL for this analyst role.\n"
                "Benefits\n"
                "Medical coverage for the team stays in the description.\n"
                "EEO\n"
                "Acme is an equal opportunity employer and this legal sentence stays whole.\n"
                "Preferred qualifications\n"
                "A PhD in statistics is welcome on this team.\n"
                "Key responsibilities\n"
                "Own the weekly forecast for the retail team.\n"
            ),
            "glued": "We closed the loop.QualificationsWe are looking for a scientist who ships.",
            "cleanPlain": (
                "First sentence about the work in the lab.\n"
                "Second sentence about the team that ships the model."
            ),
            "anduril": ANDURIL,
        }),
        text=True,
        capture_output=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    out = json.loads(proc.stdout)
    assert out["beforeHeads"] == ["Who you are"]
    assert out["beforeLi"] == 0
    for label in ("The role", "Whom it's for", "What you'll own", "Who you are", "Bonus points"):
        assert label in out["heads"]
    assert "Responsibilities" not in out["heads"]
    assert "Single-cell or spatial immunology at scale" not in out["heads"]
    assert "Our approach is already working." not in " ".join(out["heads"])
    assert out["li"] >= 3
    assert "animal data, which has never tracked human outcomes" in out["paraHeads"] or out["li"] >= 3
    assert out["note"].startswith("Champion")
    assert "no upgrade" not in out["note"].lower()
    assert "display repair" not in out["note"]
    assert len(out["heads"]) >= 4
    false_heads = [row for row in out["negative"] if row["heads"]]
    assert false_heads == []
    for label in (
        "About the team",
        "What you'll do",
        "Requirements",
        "Benefits",
        "EEO",
        "Preferred qualifications",
        "Key responsibilities",
    ):
        assert label in out["knownHeads"]
    assert "Qualifications" in out["gluedHeads"]
    assert out["cleanHeads"] == []
    assert out["cleanLi"] == 0
    assert out["cleanNote"] == "No safe cleanup \u2014 text already clean"
    assert out["andurilLi"] >= 3
    assert out["andurilHeads"] >= 1
    assert "Build radar models for the team." in out["andurilHtml"]
    assert "---" in out["andurilHtml"]
    assert out["callsChampion"] is False
    assert out["marker"] is True
