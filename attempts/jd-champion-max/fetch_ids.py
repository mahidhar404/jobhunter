"""Read-only fetch of specific public jd_full/jd_html sidecars. JSONL on stdout."""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path("/home/yoges/job-hunter-staging")
DB = ROOT / "data" / "jobs.db"
RES = ROOT / "resumes"
IDS = [
    "a19lab-senior-computer-vision-engineer",
    "ajax-data-analyst",
    "ajax-data-qa-engineer",
    "ajax-middle-python-developer-ai-team",
    "boosters-middle-data-engineer-justdone",
    "boosters-trainee-data-analyst-justdone",
    "alten-ing-nieur-ia-s-nior-ai-engineering",
    "artefactlinkedin-senior-data-engineer",
    "capco-senior-python-agentic-ai-engineer-h-f",
    "cnh-industrial-ai-engineer-i-2",
    "albo-ai-engineer",
    "babel-data-ai-engineer-junior",
    "capgemini-sr-data-engineer-databricks",
    "capgemini-sr-data-engineer-gcp",
    "codea-it-sr-data-scientist",
    "angeheuert-gmbh-ai-platform-engineer-m-w-d",
    "bertelsmann-jobs-senior-sap-business-intelligence-consultant-m-w-d",
    "billigence-consultant-m-d-w-data-engineering",
    "blcks-ai-ai-engineer-m-w-d",
    "ampace-machine-learning-algorithm-engineer",
    "canva-senior-analytics-engineer-finance-2",
    "celanese-senior-engineer-digital-innovation",
    "welo-global-ai-trainers-network-chinese-simplified",
    "ramboll-teamleiter-in-perspektive-teamleitung-br-ckenbau-teamaufbau-und-projektverantwortung-m-w-d",
    "wavestone-consultant-e-data-et-ai-engineer-jeune-dipl-m-e-h-f",
    "imagemaker-data-scientist-cl-h-brido-stgo",
    "coac-gmbh-werkstudent-data-ai-strategy",
    "metro-makro-teamleiter-service-maintenance-m-w-d",
    "flbe-health-gmbh-data-analyst-business-intelligence-manager-m-w-d-2",
    "imagemaker-desarrollador-python-etl-semi-senior-co",
    "rexel-data-engineer-marketing-digital-ecommerce-h-f-cdi-paris-17-me",
    "alten-data-engineer-plateforme-data-engineering-h-f",
    "deutsches-promotionszentrum-quantitative-researcher-statistiker-data-analyst-m-w-d",
    "tsmg-fotodaten-sammler",
    "sqli-data-engineer-java-kafka",
    "otto-fuchs-kg-bachelorarbeit-data-science",
    "devoteam-ai-project-manager-h-f",
    "sia-consultant-analytics-engineer",
    "flux-it-sa-data-engineer-ssr",
    "capgemini-google-agentic-ai-engineer",
    "zeely-data-analyst",
    "cirque-du-soleil-data-scientist-data-scientist",
]
HOST_PLATFORM = (
    ("greenhouse.io", "greenhouse"),
    ("lever.co", "lever"),
    ("ashbyhq.com", "ashby"),
    ("smartrecruiters.com", "smartrecruiters"),
    ("myworkdayjobs.com", "workday"),
    ("linkedin.com", "linkedin"),
    ("indeed.com", "indeed"),
    ("adzuna.com", "adzuna"),
)


def platform_of(url: str, source: str) -> str:
    host = ""
    try:
        host = (urlparse(url).hostname or "").lower()
    except Exception:
        host = ""
    for needle, name in HOST_PLATFORM:
        if needle in host:
            return name
    return (source or "").strip().lower() or "unknown"


def length_bin(n: int) -> str:
    if n < 400:
        return "short"
    if n <= 1500:
        return "mid"
    if n <= 4000:
        return "typ"
    if n <= 8000:
        return "long"
    return "xlong"


def main() -> None:
    con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    qmarks = ",".join("?" for _ in IDS)
    sql = (
        "SELECT id, coalesce(source,''), coalesce(title,''), coalesce(company,''), "
        "length(coalesce(json_extract(payload_json, '$.job_description'), '')), "
        "coalesce(json_extract(payload_json, '$.job_url'), ''), "
        "coalesce(json_extract(payload_json, '$.source_url'), ''), "
        "coalesce(json_extract(payload_json, '$.apply_url'), '') "
        f"FROM jobs WHERE id IN ({qmarks})"
    )
    found = {}
    for jid, source, title, company, jdlen, job_url, source_url, apply_url in con.execute(sql, IDS):
        found[jid] = (source, title, company, jdlen, job_url, source_url, apply_url)
    con.close()
    for jid in IDS:
        if jid not in found:
            continue
        source, title, company, jdlen, job_url, source_url, apply_url = found[jid]
        fp = RES / jid / "jd_full.txt"
        if not fp.is_file():
            continue
        text = fp.read_text(encoding="utf-8", errors="replace")[:200_000]
        if len(text.strip()) < 40:
            continue
        hp = RES / jid / "jd_html.txt"
        html = hp.read_text(encoding="utf-8", errors="replace")[:80_000] if hp.is_file() else ""
        source_n = (source or "").strip().lower() or "(blank)"
        url = job_url or source_url or apply_url or ""
        fb = fp.stat().st_size
        row = {
            "id": jid,
            "source": source_n,
            "platform": platform_of(url, source_n),
            "title": (title or "")[:180],
            "company": (company or "")[:120],
            "payload_len": int(jdlen or 0),
            "full_bytes": fb,
            "full_chars": len(text),
            "html_bytes": hp.stat().st_size if hp.is_file() else 0,
            "html_present": bool(html.strip()),
            "length_bin": length_bin(fb),
            "supplement": "non_english_hunt",
            "text": text,
            "html": html,
        }
        print(json.dumps(row, ensure_ascii=True))


if __name__ == "__main__":
    main()
