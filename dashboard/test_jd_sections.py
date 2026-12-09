"""JD heading split and requirement bullets. No applicant scoring."""

from __future__ import annotations

import ast
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import jd_sections as js  # noqa: E402

JD = """
We are hiring a careful engineer.

About Us
We build ranking tools.

What you'll do
- Ship models
- Review metrics

Basic Qualifications
- Python
- SQL
* 5+ years with data

Benefits
401(k) and medical
"""


def test_known_headings_and_preamble_unsectioned():
    out = js.split_sections(JD)
    assert out["ok"] and out["llm_free"]
    assert out["found"] == ["about", "responsibilities", "requirements", "benefits"]
    assert out["unsectioned"] == "We are hiring a careful engineer."
    assert "ranking tools" in out["sections"]["about"]
    assert "Ship models" in out["sections"]["responsibilities"]
    assert "Python" in out["sections"]["requirements"]
    assert "401(k)" in out["sections"]["benefits"]
    assert out["chars"]["requirements"] > 0


def test_unknown_heading_stays_unsectioned():
    text = "About the role\nOwn the roadmap.\n\nRequirements\n- Python\n"
    out = js.split_sections(text)
    assert out["found"] == ["requirements"]
    assert "About the role" in out["unsectioned"]
    assert "Own the roadmap." in out["unsectioned"]
    assert out["sections"]["about"] == ""
    assert out["sections"]["requirements"] == "- Python"


def test_duplicate_requirements_append():
    text = "Requirements\n- Python\nRequirements\n- SQL\n"
    out = js.split_sections(text)
    assert out["found"] == ["requirements"]
    assert "Python" in out["sections"]["requirements"]
    assert "SQL" in out["sections"]["requirements"]


def test_requirement_bullets_cap_and_absent_heading():
    lines = "\n".join(f"- skill {i}" for i in range(15))
    got = js.requirement_bullets("Requirements\n" + lines)
    assert got["present"] is True
    assert got["bullets"] == [f"skill {i}" for i in range(12)]
    assert got["truncated"] is True
    assert got["total"] == 15
    assert got["llm_free"] is True

    bare = js.requirement_bullets("Responsibilities\n- Python\n")
    assert bare["present"] is False
    assert bare["bullets"] == []
    assert bare["truncated"] is False

    empty = js.requirement_bullets("Requirements\n\n")
    assert empty["present"] is True and empty["bullets"] == []


def test_bullets_from_sample_and_rejects_bad_limit():
    got = js.requirement_bullets(JD, limit=2)
    assert got["bullets"] == ["Python", "SQL"]
    assert got["truncated"] is True
    try:
        js.requirement_bullets("Requirements\n- Python\n", limit=0)
    except ValueError:
        pass
    else:
        raise AssertionError("expected ValueError")
    try:
        js.split_sections(12)  # type: ignore[arg-type]
    except TypeError:
        pass
    else:
        raise AssertionError("expected TypeError")


def test_module_has_no_model_or_profile_imports():
    src = (HERE / "jd_sections.py").read_text(encoding="utf-8").lower()
    tree = ast.parse(src)
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(a.name.split(".")[0] for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module.split(".")[0])
    assert imported <= {"__future__", "re", "typing"}
    for banned in ("profile.json", "openai", "jobs.db"):
        assert banned not in src
