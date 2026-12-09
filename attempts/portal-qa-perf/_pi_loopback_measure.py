#!/usr/bin/env python3
"""Pi loopback portal smoke timings. Cookie from /tmp/jh_qa4_cookie.txt. No secrets printed."""
from __future__ import annotations

import json
import re
import subprocess
import time
from pathlib import Path

BASE = "http://127.0.0.1:8788"
COOKIE = Path("/tmp/jh_qa4_cookie.txt").read_text().strip()


def curl(path: str, headers: list[str] | None = None) -> dict:
    cmd = [
        "curl", "-sS", "-D", "-", "-o", "/tmp/jh_qa4_body.bin",
        "-w", "__META__ ttfb=%{time_starttransfer} total=%{time_total} size=%{size_download} code=%{http_code}\n",
        "-H", "Accept-Encoding: gzip", "--compressed",
        "-H", f"Cookie: {COOKIE}",
        BASE + path,
    ]
    for h in headers or []:
        cmd.extend(["-H", h])
    out = subprocess.check_output(cmd, text=True, errors="replace")
    ht, _, meta = out.partition("__META__")
    hmap: dict[str, str] = {}
    for line in ht.splitlines():
        if ":" in line and not line.startswith("HTTP/"):
            k, v = line.split(":", 1)
            hmap[k.strip().lower()] = v.strip()
    m = re.search(r"ttfb=([0-9.]+) total=([0-9.]+) size=([0-9.]+) code=([0-9]+)", meta)
    return {
        "code": int(m.group(4)),
        "ttfb": float(m.group(1)),
        "total": float(m.group(2)),
        "size": int(float(m.group(3))),
        "enc": hmap.get("content-encoding"),
        "etag": hmap.get("etag"),
        "cc": hmap.get("cache-control"),
    }


def show(label: str, s: dict) -> None:
    print(
        "{label}: code={code} ttfb={ttfb:.3f}s total={total:.3f}s size={size} enc={enc} etag_set={etag} cc={cc}".format(
            label=label,
            code=s["code"],
            ttfb=s["ttfb"],
            total=s["total"],
            size=s["size"],
            enc=s["enc"],
            etag=bool(s["etag"]),
            cc=s["cc"],
        )
    )


def main() -> None:
    build = subprocess.check_output(["curl", "-sS", BASE + "/api/build"], text=True).strip()
    print("BUILD", build)
    show("me1", curl("/api/u/auth/me"))
    show("me2", curl("/api/u/auth/me"))

    j = "/api/u/jobs?queue=open&limit=80&offset=0"
    show("jobs_first", curl(j))
    data = json.loads(Path("/tmp/jh_qa4_body.bin").read_bytes())
    print(" jobs_n", len(data.get("jobs") or []), "total", data.get("total"))
    for i in range(3):
        show(f"jobs_warm{i+1}", curl(j))
        time.sleep(0.03)
    etag = curl(j)["etag"]
    for i in range(3):
        show(f"jobs_304_{i+1}", curl(j, [f"If-None-Match: {etag}"]))
        time.sleep(0.03)

    c = "/api/u/catalog?region=all"
    show("cat_first", curl(c))
    raw = Path("/tmp/jh_qa4_body.bin").read_bytes()
    data = json.loads(raw)
    print(" catalog_n", len(data.get("jobs") or []), "decoded", len(raw))
    for i in range(2):
        show(f"cat_warm{i+1}", curl(c))
    etag = curl(c)["etag"]
    for i in range(3):
        show(f"cat_304_{i+1}", curl(c, [f"If-None-Match: {etag}"]))

    for p in ["/portal", "/portal.js", "/portal.css", "/theme.css"]:
        show(p, curl(p))
    pj = curl("/portal.js")
    etag = pj.get("etag") or ""
    show("portal.js_refetch", pj)
    for i in range(3):
        show(f"portal.js_304_{i+1}", curl("/portal.js", [f"If-None-Match: {etag}"]))
    curl("/portal.js")
    js = Path("/tmp/jh_qa4_body.bin").read_text(encoding="utf-8", errors="replace")
    print("portal.js_chars", len(js))
    for n in [
        "fetchOpenPageFirstPaint",
        "/api/u/jobs",
        "PAGE_SIZE",
        "ensureJdTools",
        "catalogPartial",
        "visibleLimit",
        "syncAll",
    ]:
        print("needle", n, n in js)
    html = subprocess.check_output(["curl", "-sS", BASE + "/portal"], text=True)
    for n in [
        "blaze-1",
        "speed=blaze-1",
        "list-density-4",
        "filter-drawer-3",
        "list-search-4",
        "me-cookie-refresh-1",
    ]:
        print("html", n, n in html)


if __name__ == "__main__":
    main()
