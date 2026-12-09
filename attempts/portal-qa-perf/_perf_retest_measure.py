#!/usr/bin/env python3
"""Post-QA blazing-fast retest. Cookie from /tmp/jh_perf_cookie.txt. No secrets printed."""
from __future__ import annotations

import json
import re
import subprocess
import time
from pathlib import Path

BASE = "http://127.0.0.1:8788"
COOKIE = Path("/tmp/jh_perf_cookie.txt").read_text().strip()


def curl(path: str, headers: list[str] | None = None, cookie: str | None = COOKIE) -> dict:
    cmd = [
        "curl", "-sS", "-D", "-", "-o", "/tmp/jh_perf_body.bin",
        "-w", "__META__ ttfb=%{time_starttransfer} total=%{time_total} size=%{size_download} code=%{http_code}\n",
        "-H", "Accept-Encoding: gzip", "--compressed",
        BASE + path,
    ]
    if cookie:
        cmd[cmd.index("--compressed") + 1 : cmd.index("--compressed") + 1] = []  # noop keep structure
        cmd.extend(["-H", f"Cookie: {cookie}"])
    for h in headers or []:
        cmd.extend(["-H", h])
    # rebuild cleanly
    cmd = [
        "curl", "-sS", "-D", "-", "-o", "/tmp/jh_perf_body.bin",
        "-w", "__META__ ttfb=%{time_starttransfer} total=%{time_total} size=%{size_download} code=%{http_code}\n",
        "-H", "Accept-Encoding: gzip", "--compressed",
    ]
    if cookie:
        cmd.extend(["-H", f"Cookie: {cookie}"])
    for h in headers or []:
        cmd.extend(["-H", h])
    cmd.append(BASE + path)
    out = subprocess.check_output(cmd, text=True, errors="replace")
    ht, _, meta = out.partition("__META__")
    hmap: dict[str, str] = {}
    for line in ht.splitlines():
        if ":" in line and not line.startswith("HTTP/"):
            k, v = line.split(":", 1)
            hmap[k.strip().lower()] = v.strip()
    m = re.search(r"ttfb=([0-9.]+) total=([0-9.]+) size=([0-9.]+) code=([0-9]+)", meta)
    body = Path("/tmp/jh_perf_body.bin").read_bytes()
    return {
        "code": int(m.group(4)),
        "ttfb": float(m.group(1)),
        "total": float(m.group(2)),
        "size": int(float(m.group(3))),
        "enc": hmap.get("content-encoding"),
        "etag": hmap.get("etag"),
        "cc": hmap.get("cache-control"),
        "vary": hmap.get("vary"),
        "body": body,
    }


def show(label: str, s: dict) -> None:
    print(
        f"{label}: code={s['code']} ttfb={s['ttfb']:.3f}s total={s['total']:.3f}s "
        f"size={s['size']} enc={s['enc']} etag_set={bool(s['etag'])} cc={s['cc']}"
    )


def main() -> None:
    build = subprocess.check_output(["curl", "-sS", BASE + "/api/build"], text=True).strip()
    print("BUILD", build)
    started = json.loads(build).get("started_at")
    print("started_at", started)

    print("\n=== AUTH/ME ===")
    for i in range(3):
        show(f"me{i+1}", curl("/api/u/auth/me"))
        time.sleep(0.02)
    me = curl("/api/u/auth/me")
    etag_me = me.get("etag") or ""
    if etag_me:
        for i in range(3):
            show(f"me_304_{i+1}", curl("/api/u/auth/me", [f"If-None-Match: {etag_me}"]))
    else:
        print("me_etag: none")

    print("\n=== JOBS limit=80 ===")
    j = "/api/u/jobs?queue=open&limit=80&offset=0"
    show("jobs_first", curl(j))
    data = json.loads(Path("/tmp/jh_perf_body.bin").read_bytes())
    print(" jobs_n", len(data.get("jobs") or []), "total", data.get("total"))
    for i in range(3):
        show(f"jobs_warm{i+1}", curl(j))
        time.sleep(0.03)
    etag_j = curl(j)["etag"] or ""
    for i in range(3):
        show(f"jobs_304_{i+1}", curl(j, [f"If-None-Match: {etag_j}"]))
        time.sleep(0.02)

    print("\n=== CATALOG ===")
    c = "/api/u/catalog?region=all"
    show("cat_first", curl(c))
    raw = Path("/tmp/jh_perf_body.bin").read_bytes()
    data = json.loads(raw)
    print(" catalog_n", len(data.get("jobs") or []), "decoded", len(raw))
    for i in range(2):
        show(f"cat_warm{i+1}", curl(c))
        time.sleep(0.03)
    etag_c = curl(c)["etag"] or ""
    for i in range(3):
        show(f"cat_304_{i+1}", curl(c, [f"If-None-Match: {etag_c}"]))
        time.sleep(0.02)

    print("\n=== STAMP POLL ===")
    st = "/api/u/stamp"
    show("stamp_first", curl(st))
    raw = Path("/tmp/jh_perf_body.bin").read_bytes()
    print(" stamp_decoded", len(raw), "preview", raw[:120])
    for i in range(2):
        show(f"stamp_warm{i+1}", curl(st))
    etag_s = curl(st)["etag"] or ""
    for i in range(3):
        show(f"stamp_304_{i+1}", curl(st, [f"If-None-Match: {etag_s}"]))
        time.sleep(0.02)

    print("\n=== HTML / STATIC ===")
    for p in ["/portal", "/portal.js", "/portal.css", "/theme.css"]:
        show(p, curl(p))
    html = curl("/portal")["body"].decode("utf-8", "replace")
    print("html_len", len(html))
    for n in [
        "blaze-1", "blaze-2", "blaze-3", "portal-live-4", "list-search",
        "filter-drawer", "list-density", "gzip",
    ]:
        print(f" html_needle {n}: {n in html}")
    # extract stamps from script/link
    urls = re.findall(r'(?:src|href)="([^"]+)"', html)
    urls = [u.replace("&amp;", "&") for u in urls]
    for u in urls:
        if any(x in u for x in ("portal.js", "portal.css", "theme.css", "portal_extras")):
            print(" asset", u[:140])

    js = curl("/portal.js")
    show("portal.js", js)
    etag_js = js.get("etag") or ""
    for i in range(2):
        show(f"portal.js_inm{i+1}", curl("/portal.js", [f"If-None-Match: {etag_js}"] if etag_js else None))
    js_text = js["body"].decode("utf-8", "replace")
    print("portal.js_chars", len(js_text))
    for n in [
        "fetchOpenPageFirstPaint", "PAGE_SIZE", "ensureJdTools",
        "catalogPartial", "syncAll", "/api/u/stamp", "LIVE_SYNC",
    ]:
        print(" needle", n, n in js_text)


if __name__ == "__main__":
    main()
