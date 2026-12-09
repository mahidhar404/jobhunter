#!/usr/bin/env python3
"""Turn the anonymized Pi extract plus rare-issue fixtures into the corpus."""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import jd_html  # noqa: E402

HERE = Path(__file__).resolve().parent
RAW = HERE / "corpus_raw.jsonl"
CORPUS = HERE / "corpus"
JS = ROOT / "dashboard" / "static" / "jd_format.js"
BRIDGE = HERE / "format_bridge.js"

FAMILIES = {
    "greenhouse": "greenhouse",
    "lever": "lever",
    "ashby": "ashby",
    "linkedin": "linkedin",
    "adzuna": "adzuna",
    "indeed": "indeed",
}

STRUCT = re.compile(r"<(?:p|ul|ol|li|h[1-4]|table|br|div)\b", re.I)


def html_to_md(fragment: str) -> str:
    soup = BeautifulSoup(fragment or "", "html.parser")

    def inline(node) -> str:
        bits = []
        for child in getattr(node, "children", []):
            if isinstance(child, str):
                bits.append(str(child))
            elif getattr(child, "name", None) in {"strong", "b"}:
                inner = inline(child).strip()
                if inner:
                    bits.append(f"**{inner}**")
            elif getattr(child, "name", None) in {"em", "i"}:
                inner = inline(child).strip()
                if inner:
                    bits.append(f"*{inner}*")
            elif getattr(child, "name", None) == "br":
                bits.append("\n")
            else:
                bits.append(inline(child))
        text = "".join(bits)
        return re.sub(r"[ \t]+", " ", text)

    parts: list[str] = []

    def walk(node) -> None:
        for child in getattr(node, "children", []):
            if isinstance(child, str):
                text = child.strip()
                if text:
                    parts.append(text)
                continue
            name = getattr(child, "name", None)
            if name in {"h1", "h2", "h3", "h4"}:
                level = int(name[1])
                title = inline(child).strip()
                if title:
                    parts.append("#" * level + " " + title)
            elif name == "p":
                text = inline(child).strip()
                if text:
                    parts.append(text)
            elif name in {"ul", "ol"}:
                items = child.find_all("li", recursive=False)
                for index, item in enumerate(items, 1):
                    text = inline(item).strip()
                    if not text:
                        continue
                    prefix = f"{index}. " if name == "ol" else "- "
                    parts.append(prefix + text)
            elif name == "li":
                text = inline(child).strip()
                if text:
                    parts.append("- " + text)
            elif name == "br":
                continue
            elif name == "table":
                rows = []
                for tr in child.find_all("tr"):
                    cells = [
                        inline(cell).strip().replace("|", "/")
                        for cell in tr.find_all(["th", "td"])
                    ]
                    cells = [cell for cell in cells if cell]
                    if cells:
                        rows.append("| " + " | ".join(cells) + " |")
                if rows:
                    parts.append("\n".join(rows))
            else:
                walk(child)

    walk(soup)
    text = "\n\n".join(part for part in parts if part and part.strip())
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def plain_from(text: str) -> str:
    if text and STRUCT.search(text):
        return jd_html.plain_from_fragment(text)
    return (text or "").strip()


def issue_tags(text: str, html: str, source: str, title: str) -> list[str]:
    tags = []
    plain = plain_from(text) or text
    if len(plain) < 500:
        tags.append("short")
    if len(plain) > 2400:
        tags.append("long")
    newlines = plain.count("\n")
    longest = max((len(line) for line in plain.splitlines()), default=len(plain))
    if longest > 500 or (newlines < 4 and len(plain) > 800):
        tags.append("wall")
    glued = len(re.findall(r" - [A-Za-z]", plain)) >= 3 and "\n- " not in plain
    bullets_inline = plain.count("•") >= 3 and "\n•" not in plain and "\n- " not in plain
    if glued or bullets_inline:
        tags.append("glued_lists")
    blob = html or text
    if re.search(r"<(?:div|span|table|td)\b", blob or "", re.I):
        tags.append("html_nested")
    if re.search(r"^#{1,4} |\*\*|^\s*[-*] ", plain, re.M):
        tags.append("markdown")
    if re.search(r"equal opportunity|eeo\b|veteran status|without regard to", plain, re.I):
        tags.append("boilerplate")
    if re.search(
        r"basic qualifications|key job responsibilities|a day in the life",
        plain,
        re.I,
    ) or "amazon" in f"{source} {title}".lower():
        tags.append("amazon_style")
    if re.search(r"<table\b|\| --- \|", blob or "", re.I):
        tags.append("tableish")
    non_ascii = re.findall(r"[\u0400-\u04FF\u0900-\u097F\u4E00-\u9FFF\u0600-\u06FF]", plain)
    accent = re.findall(r"[áéíóúñü¿¡]", plain, re.I)
    if len(non_ascii) >= 8 or len(accent) >= 4:
        tags.append("non_english")
    if not tags:
        tags.append("plain")
    return sorted(set(tags))


def format_jd_batch(texts: list[str]) -> list[str]:
    payload = json.dumps(texts)
    proc = subprocess.run(
        ["node", str(BRIDGE), str(JS)],
        input=payload,
        text=True,
        capture_output=True,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr[-500:])
    data = json.loads(proc.stdout)
    if len(data) != len(texts):
        raise RuntimeError(f"bridge returned {len(data)} for {len(texts)}")
    return data


SYNTHETIC = [
    {
        "source": "other",
        "company": "Northwind Analytics",
        "title": "Data Scientist",
        "issue_extra": ["wall", "amazon_style", "boilerplate"],
        "text": (
            "Northwind Analytics is hiring a Data Scientist. Key job responsibilities "
            "include building ranking models, reviewing feature pipelines, and writing "
            "decision memos for the marketplace team. Basic Qualifications 3 or more years "
            "with Python and SQL. Preferred Qualifications experience with experiment "
            "readouts. A day in the life starts with a standup and ends with a written note. "
            "We do not state a salary in this posting. This role is not on-call. "
            "Equal Opportunity Employer Northwind does not ask for a photo."
        ),
        "html": "",
    },
    {
        "source": "other",
        "company": "Paperkite",
        "title": "Analytics Engineer",
        "issue_extra": ["glued_lists", "wall"],
        "text": (
            "Paperkite builds internal metrics. You will: - maintain the orders mart "
            "- document grain in the README - reject dashboards that hide refunds "
            "- pair with finance on month close. We do not require a PhD. "
            "Visa sponsorship is not offered. Spark is preferred, not required."
        ),
        "html": "",
    },
    {
        "source": "greenhouse",
        "company": "Cedar Clinic",
        "title": "Machine Learning Engineer",
        "issue_extra": ["html_nested", "boilerplate"],
        "text": "",
        "html": (
            "<div><h4>About the role</h4><div><p>Cedar Clinic models care pathways.</p>"
            "<p>You will own the cohort notebook and review each pull request.</p></div>"
            "<h1>Requirements</h1><ul><li>4 years with claims data</li>"
            "<li>dbt models checked in</li><li>Comfort with Boise hybrid weeks</li></ul>"
            "<p>Equal Opportunity Employer. We do not list a salary.</p></div>"
        ),
    },
    {
        "source": "other",
        "company": "Harbor Labs",
        "title": "Research Engineer",
        "issue_extra": ["markdown", "short"],
        "text": (
            "## Harbor Labs\n\nRemote. Team of six.\n\n"
            "- Friday written updates\n- No on-call\n\n"
            "We do not require a PhD."
        ),
        "html": "",
    },
    {
        "source": "other",
        "company": "Lumen Freight",
        "title": "BI Analyst",
        "issue_extra": ["tableish", "html_nested"],
        "text": "",
        "html": (
            "<table><tr><th>Area</th><th>Tool</th></tr>"
            "<tr><td>Warehouse</td><td>Snowflake</td></tr>"
            "<tr><td>Transforms</td><td>SQL</td></tr></table>"
            "<p>Lumen Freight reports on dock dwell. The posting lists no bonus.</p>"
        ),
    },
    {
        "source": "other",
        "company": "Solstice",
        "title": "Data Engineer",
        "issue_extra": ["non_english", "short"],
        "text": (
            "Solstice is a small data team in Lyon. "
            "El equipo escribe en español a veces: pipelines de pedidos y calidad. "
            "English writing is required. No visa line is stated."
        ),
        "html": "",
    },
    {
        "source": "lever",
        "company": "Brightline",
        "title": "Product Analyst",
        "issue_extra": ["glued_lists"],
        "text": (
            "Brightline looks for a Product Analyst. Responsibilities • define the weekly "
            "funnel • reconcile ad spend • write a one-page readout • sit with support on "
            "Mondays. Qualifications • SQL • a shipped dashboard • clear writing. "
            "Benefits are not listed here."
        ),
        "html": "",
    },
    {
        "source": "ashby",
        "company": "Kite Health",
        "title": "Senior Data Scientist",
        "issue_extra": ["html_nested"],
        "text": "",
        "html": (
            "<div><h2>The role</h2><p>Kite Health forecasts clinic volume.</p>"
            "<h3>What you will do</h3><p>Build the weekly forecast. Review outliers with ops. "
            "Leave a short note in the repo.</p><h3>What you bring</h3>"
            "<ul><li>Python</li><li>time-series practice</li></ul></div>"
        ),
    },
    {
        "source": "indeed",
        "company": "Example Retail",
        "title": "Reporting Analyst",
        "issue_extra": ["boilerplate", "wall"],
        "text": (
            "Example Retail needs a Reporting Analyst who can refresh the Monday pack, "
            "trace a metric back to the source table, and explain a miss without a slide "
            "deck. The team is four people. Tools already in use are Excel and SQL. "
            "This employer is an equal opportunity employer and recruits without regard to "
            "race, color, religion, sex, or veteran status. Salary is not stated. "
            "No degree is named beyond the work itself."
        ),
        "html": "",
    },
    {
        "source": "other",
        "company": "Tiny Shop",
        "title": "Data Assistant",
        "issue_extra": ["short"],
        "text": "Tiny Shop needs help totaling daily orders in a spreadsheet. Two days a week. No travel.",
        "html": "",
    },
    {
        "source": "linkedin",
        "company": "Fieldnote",
        "title": "ML Ops",
        "issue_extra": ["wall", "long"],
        "text": (
            "Fieldnote keeps models in production for a logistics client. "
            + " ".join(
                [
                    "You will watch drift dashboards, file a ticket when a feature goes null, and roll back a bad deploy.",
                    "You will not own the sales forecast.",
                    "The stack today is Python, a feature store, and a nightly batch.",
                    "On-call is one week in six and is stated here so it is not a surprise.",
                    "We do not list equity.",
                ]
                * 4
            )
        ),
        "html": "",
    },
    {
        "source": "greenhouse",
        "company": "Oak Library",
        "title": "Catalog Analyst",
        "issue_extra": ["markdown"],
        "text": "",
        "html": (
            "<h2>About the job</h2><p>Oak Library is retagging its catalog.</p>"
            "<h3>Responsibilities</h3><ul><li>Sample records each week</li>"
            "<li>Write the mismatch list</li><li>Stop when the rule is unclear</li></ul>"
            "<h3>Requirements</h3><ul><li>Comfort with spreadsheets</li>"
            "<li>Careful reading</li></ul><p>No salary is listed.</p>"
        ),
    },
]


def synthetic_records() -> list[dict]:
    records = []
    for index, item in enumerate(SYNTHETIC, 1):
        html = item["html"]
        text = item["text"] or plain_from(html)
        records.append(
            {
                "source": item["source"],
                "company": item["company"],
                "title": item["title"],
                "text": text[:3200],
                "html": html,
                "orig_len": len(text or html),
                "key": f"synth{index:02d}",
                "synthetic": True,
                "issue_extra": item["issue_extra"],
            }
        )
    return records


def gold_for(plain: str, html: str, rendered_html: str) -> tuple[str, str]:
    if html and STRUCT.search(html):
        fragment = jd_html.sanitize_description_html(html)
        markdown = html_to_md(fragment) if fragment else ""
        if markdown:
            return markdown, "html_sanitize_md"
    markdown = html_to_md(rendered_html) if rendered_html else ""
    if markdown:
        return markdown, "formatJdHtml_md"
    return plain, "plain_unchanged"


def main() -> None:
    rows = []
    if RAW.exists():
        for line in RAW.read_text(encoding="utf-8").splitlines():
            if line.strip():
                item = json.loads(line)
                item["synthetic"] = False
                item["issue_extra"] = []
                rows.append(item)
    rows.extend(synthetic_records())
    plains = [plain_from(item["text"] or item.get("html") or "") for item in rows]
    rendered = format_jd_batch(plains)
    CORPUS.mkdir(parents=True, exist_ok=True)
    for old in CORPUS.glob("*.json"):
        old.unlink()
    manifest = []
    for index, item in enumerate(rows, 1):
        plain = plains[index - 1]
        html = item.get("html") or ""
        has_html = bool(html and STRUCT.search(html))
        gold, provenance = gold_for(plain, html if has_html else "", rendered[index - 1])
        tags = issue_tags(plain, html, item["source"], item.get("title") or "")
        for extra in item.get("issue_extra") or []:
            if extra not in tags:
                tags.append(extra)
        tags = sorted(set(tags))
        sample_id = f"s{index:04d}"
        record = {
            "id": sample_id,
            "key": item["key"],
            "source": item["source"],
            "source_family": FAMILIES.get(item["source"], "other"),
            "company": item.get("company") or "",
            "title": item.get("title") or "",
            "issue_tags": tags,
            "has_html": has_html,
            "synthetic": bool(item.get("synthetic")),
            "orig_len": item.get("orig_len") or len(plain),
            "text": plain[:3200],
            "html": html if has_html else "",
            "gold": gold,
            "gold_provenance": provenance,
            "silver": None,
            "silver_note": "phi4-mini outputs are scored as P2, not stored as gold",
        }
        (CORPUS / f"{sample_id}.json").write_text(
            json.dumps(record, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        manifest.append(
            {
                "id": sample_id,
                "source_family": record["source_family"],
                "source": record["source"],
                "issue_tags": tags,
                "has_html": has_html,
                "synthetic": record["synthetic"],
                "gold_provenance": provenance,
                "chars": len(record["text"]),
            }
        )
    (HERE / "corpus_index.json").write_text(
        json.dumps(manifest, indent=2),
        encoding="utf-8",
    )
    print(
        json.dumps(
            {
                "n": len(manifest),
                "html": sum(1 for row in manifest if row["has_html"]),
                "synthetic": sum(1 for row in manifest if row["synthetic"]),
                "families": sorted({row["source_family"] for row in manifest}),
            }
        )
    )


if __name__ == "__main__":
    main()
