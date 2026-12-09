#!/usr/bin/env python3
"""Read-only count of Unresolved URL stamps that already have a direct URL.

Runs against jobs.db via a mode=ro URI. Prints counts only (no descriptions,
no contact fields). Host hints match scripts/apply_urls.py plus grnh.se,
which is a Greenhouse short link and is not in ATS_HOST_HINTS.
"""
from __future__ import annotations

import json
import sqlite3
import sys
from urllib.parse import urlparse

AGGREGATORS = (
    "linkedin.com", "indeed.com", "glassdoor.com", "ziprecruiter.com",
    "simplyhired.com", "monster.com", "dice.com", "careerbuilder.com",
    "builtin.com", "wellfound.com", "angel.co", "jooble.org", "snagajob.com",
    "talent.com", "remoteok.com", "remotive.com", "jobicy.com", "adzuna.com",
    "adzuna.in", "adzuna.co.uk", "adzuna.", "weworkremotely.com",
    "authenticjobs.com", "jobspresso.co", "workingnomads.com", "workingnomads.co",
    "tryjeremy.com", "theladders.com", "opentalent.in", "opentalent.com",
    "himalayas.app", "shine.com", "jobright.ai", "tealhq.com", "jobleads.com",
    "pulsjob.com", "nodeflair.com", "gamesjobsdirect.com", "agenticcareers.com",
    "agenticcareers.io", "sterlingapply.com", "apply.sterling", "appcast.io",
)
ATS = (
    "grnh.se", "greenhouse.io", "greenhouse.com", "lever.co", "ashbyhq.com",
    "myworkdayjobs.com", "myworkdaysite.com", "icims.com", "smartrecruiters.com",
    "workable.com", "bamboohr.com", "recruitee.com", "personio.com", "personio.de",
    "jobvite.com", "taleo.net", "successfactors.com", "dayforcehcm.com",
    "ultipro.com", "ukg.net", "oraclecloud.com", "rippling.com", "teamtailor.com",
    "pinpointhq.com", "applytojob.com", "breezy.hr", "jobscore.com", "gem.com",
    "dover.io", "phenom.com", "sprockets.ai", "catsone.com",
)
EXCLUDED = {
    "deleted", "skipped_manual", "skipped_duplicate", "skipped_contract",
    "skipped_easy_apply", "cancelled",
}
STATIC = (".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".css", ".js", ".ico")


def host_of(url: str) -> str:
    try:
        host = (urlparse(url).hostname or "").lower()
    except ValueError:
        return ""
    if host.startswith("www."):
        host = host[4:]
    return host


def is_static(url: str) -> bool:
    path = (urlparse(url).path or "").lower()
    return any(path.endswith(ext) or (ext + "?") in path for ext in STATIC)


def is_aggregator(url: str) -> bool:
    host = host_of(url)
    if not host:
        return False
    return any(h in host for h in AGGREGATORS)


def is_concrete(url: str) -> bool:
    url = (url or "").strip()
    if not url:
        return False
    try:
        parsed = urlparse(url)
    except ValueError:
        return False
    if parsed.scheme not in ("http", "https"):
        return False
    if is_static(url) or is_aggregator(url):
        return False
    return bool(parsed.netloc)


def collect_urls(apply_url, job_url, source_url, alternates, description) -> list[str]:
    urls = []
    for raw in (apply_url, job_url, source_url):
        if raw:
            urls.append(str(raw).strip())
    if alternates:
        try:
            parsed = json.loads(alternates) if isinstance(alternates, str) else alternates
        except json.JSONDecodeError:
            parsed = None
        if isinstance(parsed, list):
            for item in parsed:
                if isinstance(item, str):
                    urls.append(item.strip())
                elif isinstance(item, dict):
                    urls.append(str(item.get("url") or item.get("href") or "").strip())
    if description:
        text = str(description)
        low = text.lower()
        if any(h in low for h in ("grnh.se", "greenhouse.", "lever.co", "ashbyhq.com", "myworkday")):
            # Cheap scan: pull http(s) tokens only when an ATS hint is present.
            start = 0
            while True:
                idx = low.find("http", start)
                if idx < 0:
                    break
                end = idx
                while end < len(text) and text[end] not in " \t\r\n<>\"')]}":
                    end += 1
                urls.append(text[idx:end].rstrip(".,;:!?"))
                start = end
    return [u for u in urls if u]


def main() -> int:
    db = sys.argv[1] if len(sys.argv) > 1 else "/home/yoges/job-hunter-staging/data/jobs.db"
    conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA query_only=ON")
    rows = conn.execute(
        """
        SELECT status,
               apply_url,
               job_url,
               json_extract(payload_json, '$.source_url') AS source_url,
               json_extract(payload_json, '$.alternate_urls') AS alternate_urls,
               json_extract(payload_json, '$.unresolved_apply_url') AS unresolved,
               json_extract(payload_json, '$.easy_apply') AS easy_apply,
               CASE
                 WHEN instr(lower(payload_json), 'grnh.se') > 0
                   OR instr(lower(payload_json), 'greenhouse.io') > 0
                   OR instr(lower(payload_json), 'greenhouse.com') > 0
                   OR instr(lower(payload_json), 'lever.co') > 0
                   OR instr(lower(payload_json), 'ashbyhq.com') > 0
                   OR instr(lower(payload_json), 'myworkdayjobs') > 0
                 THEN substr(COALESCE(json_extract(payload_json, '$.job_description'), ''), 1, 2000)
                 ELSE ''
               END AS description_head
        FROM jobs
        """
    ).fetchall()
    conn.close()

    def flagged(val) -> bool:
        if val is None:
            return False
        if isinstance(val, (int, float)):
            return bool(val)
        return str(val).strip().lower() in ("1", "true", "yes")

    portal = 0
    stamp_all = 0
    stamp_portal = 0
    false_url_fields = 0
    false_url_fields_portal = 0
    false_with_text = 0
    false_with_text_portal = 0
    still = 0
    still_all = 0
    ats_hosts: dict[str, int] = {}
    talkdesk = None
    for row in rows:
        status = str(row["status"] or "discovered").strip().lower()
        in_portal = status not in EXCLUDED
        if in_portal:
            portal += 1
        urls = collect_urls(
            row["apply_url"], row["job_url"], row["source_url"],
            row["alternate_urls"], "",
        )
        concrete_fields = [u for u in urls if is_concrete(u)]
        urls_text = collect_urls(
            row["apply_url"], row["job_url"], row["source_url"],
            row["alternate_urls"], row["description_head"],
        )
        concrete_text = [u for u in urls_text if is_concrete(u)]
        is_stamp = flagged(row["unresolved"])
        if not is_stamp:
            continue
        stamp_all += 1
        if in_portal:
            stamp_portal += 1
        if concrete_fields:
            false_url_fields += 1
            if in_portal:
                false_url_fields_portal += 1
            host = host_of(concrete_fields[0]) or "?"
            ats_hosts[host] = ats_hosts.get(host, 0) + 1
        elif concrete_text:
            false_with_text += 1
            if in_portal:
                false_with_text_portal += 1
        else:
            still_all += 1
            if in_portal:
                still += 1
        if talkdesk is None:
            # Filled below only when company matches; company not selected.
            pass

    # Second pass for the screenshot company only: host + stamp, no description.
    conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    conn.execute("PRAGMA query_only=ON")
    sample = conn.execute(
        """
        SELECT apply_url, job_url,
               json_extract(payload_json, '$.unresolved_apply_url') AS unresolved,
               json_extract(payload_json, '$.easy_apply') AS easy_apply
        FROM jobs
        WHERE lower(company) = 'talkdesk'
          AND lower(title) LIKE '%applied ai engineer%'
        LIMIT 5
        """
    ).fetchall()
    conn.close()
    samples = []
    for row in sample:
        samples.append({
            "apply_host": host_of(row[0] or ""),
            "job_host": host_of(row[1] or ""),
            "unresolved": row[2],
            "easy_apply": row[3],
            "apply_concrete": is_concrete(row[0] or ""),
            "job_concrete": is_concrete(row[1] or ""),
        })

    top = sorted(ats_hosts.items(), key=lambda kv: (-kv[1], kv[0]))[:15]
    print(json.dumps({
        "rows": len(rows),
        "portal_eligible": portal,
        "stamped_unresolved_all_statuses": stamp_all,
        "stamped_unresolved_portal_eligible": stamp_portal,
        "false_unresolved_url_fields": false_url_fields,
        "false_unresolved_url_fields_portal": false_url_fields_portal,
        "false_only_in_description_text": false_with_text,
        "false_only_in_description_text_portal": false_with_text_portal,
        "still_unresolved_no_concrete_url": still_all,
        "portal_still_unresolved_no_concrete_url": still,
        "top_concrete_hosts_among_stamped": top,
        "talkdesk_applied_ai_engineer": samples,
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
