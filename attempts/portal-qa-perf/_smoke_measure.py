#!/usr/bin/env python3
"""Throwaway QA smoke timings for portal-qa-perf. No secrets printed."""
from __future__ import annotations

import json
import re
import subprocess
import sys
import time
from pathlib import Path

BASE = sys.argv[1] if len(sys.argv) > 1 else "https://orangepizero3w.tail393012.ts.net"
COOKIE = sys.argv[2] if len(sys.argv) > 2 else ""


def curl(path: str, *, headers: list[str] | None = None, cookie: str = "", method: str = "GET", data: str | None = None) -> dict:
    cmd = [
        "curl", "-sS", "-D", "-", "-o", "/tmp/jh_qa4_body.bin",
        "-w", "__META__ ttfb=%{time_starttransfer} total=%{time_total} size=%{size_download} code=%{http_code}\n",
        "-H", "Accept-Encoding: gzip", "--compressed",
        "-X", method,
        BASE + path,
    ]
    if cookie:
        cmd[1:1] = []  # keep index stable unused
        cmd.extend(["-H", f"Cookie: {cookie}"])
    for h in headers or []:
        cmd.extend(["-H", h])
    if data is not None:
        cmd.extend(["-H", "Content-Type: application/json", "--data-binary", data])
    out = subprocess.check_output(cmd, text=True, errors="replace")
    headers_text, _, meta = out.partition("__META__")
    hmap: dict[str, str] = {}
    status_line = None
    for line in headers_text.splitlines():
        if line.startswith("HTTP/"):
            status_line = line.strip()
        elif ":" in line:
            k, v = line.split(":", 1)
            hmap[k.strip().lower()] = v.strip()
    m = re.search(r"ttfb=([0-9.]+) total=([0-9.]+) size=([0-9.]+) code=([0-9]+)", meta)
    body = Path("/tmp/jh_qa4_body.bin").read_bytes()
    return {
        "status_line": status_line,
        "code": int(m.group(4)) if m else None,
        "ttfb": float(m.group(1)) if m else None,
        "total": float(m.group(2)) if m else None,
        "size": int(float(m.group(3))) if m else len(body),
        "cache_control": hmap.get("cache-control"),
        "etag": hmap.get("etag"),
        "encoding": hmap.get("content-encoding"),
        "ctype": hmap.get("content-type"),
        "vary": hmap.get("vary"),
        "body_len": len(body),
        "body_head": body[:120],
    }


def multi(path: str, n: int = 3, **kw) -> list[dict]:
    rows = []
    for _ in range(n):
        rows.append(curl(path, **kw))
        time.sleep(0.05)
    return rows


def fmt(s: dict) -> str:
    return (
        f"code={s['code']} ttfb={s['ttfb']:.3f}s total={s['total']:.3f}s "
        f"size={s['size']} enc={s['encoding']} cc={s['cache_control']} etag={s['etag']}"
    )


def main() -> None:
    cookie = COOKIE
    print(f"BASE={BASE}")
    print(f"cookie_present={bool(cookie)}")

    print("\n=== UNAUTH / STATIC (first paint path assets) ===")
    for p in [
        "/portal",
        "/static/portal.js",
        "/static/portal.css",
        "/static/theme.css",
        "/static/theme.js",
        "/api/u/auth/me",
    ]:
        print(p)
        for s in multi(p, 3):
            print(" ", fmt(s))

    print("\n=== STATIC REPEAT CACHE /static/portal.js ===")
    first = curl("/static/portal.js")
    print("first", fmt(first))
    etag = first.get("etag") or ""
    for i in range(3):
        s = curl("/static/portal.js", headers=[f"If-None-Match: {etag}"] if etag else None)
        print(f"inm{i+1}", fmt(s))
    # also plain repeats without INM (browser disk cache not visible; server still 200)
    for i in range(2):
        s = curl("/static/portal.js")
        print(f"rep{i+1}", fmt(s))

    html = subprocess.check_output(["curl", "-sS", BASE + "/portal"], text=True, errors="replace")
    print("\n=== PORTAL HTML STAMPS ===")
    for needle in [
        "blaze-1",
        "speed=blaze-1",
        "list-density-4",
        "filter-drawer-3",
        "list-search-4",
        "header-compact-4",
        "jobs-map-15",
        "me-cookie-refresh-1",
    ]:
        print(f"  {needle}: {needle in html}")

    js = subprocess.check_output(
        ["curl", "-sS", "--compressed", BASE + "/static/portal.js"],
        text=True,
        errors="replace",
    )
    print("\n=== FIRST PAINT PATH (portal.js) ===")
    for needle in [
        "fetchOpenPageFirstPaint",
        "/api/u/jobs",
        "queue=open",
        "limit=",
        "PAGE_SIZE",
        "ensureJdTools",
        "catalogPartial",
    ]:
        print(f"  {needle}: {needle in js}")
    print(f"  portal.js decoded_chars={len(js)}")

    if not cookie:
        print("\n=== AUTH PATHS SKIPPED (no cookie) ===")
        return

    print("\n=== AUTH /api/u/auth/me ===")
    for s in multi("/api/u/auth/me", 3, cookie=cookie):
        print(" ", fmt(s), "body=", s["body_head"][:80])

    print("\n=== AUTH /api/u/jobs?queue=open&limit=80&offset=0 ===")
    jobs_path = "/api/u/jobs?queue=open&limit=80&offset=0"
    first_jobs = curl(jobs_path, cookie=cookie)
    print("warm1", fmt(first_jobs))
    etag_j = first_jobs.get("etag") or ""
    # decode job count without dumping PII
    try:
        raw = Path("/tmp/jh_qa4_body.bin").read_bytes()
        # gunzip if needed already handled by curl --compressed into file? curl -o writes decoded when --compressed
        data = json.loads(raw)
        jobs = data.get("jobs") or data.get("items") or []
        print(f"  jobs_n={len(jobs)} total={data.get('total')} keys={sorted(data.keys())[:12]}")
    except Exception as e:
        print(f"  parse_err={type(e).__name__}: {e}")
        print(f"  body_head={first_jobs['body_head']!r}")

    for i in range(2):
        s = curl(jobs_path, cookie=cookie)
        print(f"warm{i+2}", fmt(s))
    if etag_j:
        for i in range(3):
            s = curl(jobs_path, cookie=cookie, headers=[f"If-None-Match: {etag_j}"])
            print(f"jobs304_{i+1}", fmt(s))

    print("\n=== AUTH /api/u/catalog?region=all ===")
    cat = "/api/u/catalog?region=all"
    first_c = curl(cat, cookie=cookie)
    print("warm1", fmt(first_c))
    etag_c = first_c.get("etag") or ""
    try:
        raw = Path("/tmp/jh_qa4_body.bin").read_bytes()
        data = json.loads(raw)
        jobs = data.get("jobs") or data.get("items") or data.get("catalog") or []
        if isinstance(jobs, list):
            print(f"  catalog_n={len(jobs)} keys={sorted(data.keys())[:12]}")
        else:
            print(f"  keys={sorted(data.keys())[:12]}")
    except Exception as e:
        print(f"  parse_err={type(e).__name__}")
    for i in range(2):
        s = curl(cat, cookie=cookie)
        print(f"warm{i+2}", fmt(s))
    if etag_c:
        for i in range(3):
            s = curl(cat, cookie=cookie, headers=[f"If-None-Match: {etag_c}"])
            print(f"cat304_{i+1}", fmt(s))

    print("\n=== AUTH /api/u/state ===")
    for s in multi("/api/u/state", 2, cookie=cookie):
        print(" ", fmt(s))


if __name__ == "__main__":
    main()
