#!/usr/bin/env python3
"""Tailscale + local asset/API smoke for portal-qa-perf (no secrets in output)."""
from __future__ import annotations

import json
import re
import subprocess
import time
import urllib.parse
from pathlib import Path

BASE = "https://orangepizero3w.tail393012.ts.net"
COOKIE_FILE = Path("/tmp/jh_qa4_ts_cookie.txt")  # optional Cookie: header value


def curl(url: str, *, headers: list[str] | None = None, cookie: str = "") -> dict:
    cmd = [
        "/usr/bin/curl", "-sS", "-D", "-", "-o", "/tmp/jh_qa4_body.bin",
        "-w", "__META__ ttfb=%{time_starttransfer} total=%{time_total} size=%{size_download} code=%{http_code}\n",
        "-H", "Accept-Encoding: gzip", "--compressed",
        url,
    ]
    if cookie:
        cmd.extend(["-H", f"Cookie: {cookie}"])
    for h in headers or []:
        cmd.extend(["-H", h])
    out = subprocess.check_output(cmd, text=True, errors="replace")
    headers_text, _, meta = out.partition("__META__")
    hmap: dict[str, str] = {}
    for line in headers_text.splitlines():
        if ":" in line and not line.startswith("HTTP/"):
            k, v = line.split(":", 1)
            hmap[k.strip().lower()] = v.strip()
    m = re.search(r"ttfb=([0-9.]+) total=([0-9.]+) size=([0-9.]+) code=([0-9]+)", meta)
    body = Path("/tmp/jh_qa4_body.bin").read_bytes()
    return {
        "code": int(m.group(4)) if m else None,
        "ttfb": float(m.group(1)) if m else None,
        "total": float(m.group(2)) if m else None,
        "size": int(float(m.group(3))) if m else len(body),
        "enc": hmap.get("content-encoding"),
        "cc": hmap.get("cache-control"),
        "etag": hmap.get("etag"),
        "ctype": hmap.get("content-type"),
        "body": body,
    }


def show(label: str, s: dict) -> None:
    print(
        f"{label}: code={s['code']} ttfb={s['ttfb']:.3f}s total={s['total']:.3f}s "
        f"size={s['size']} enc={s['enc']} cc={s['cc']} etag_set={bool(s['etag'])}"
    )


def main() -> None:
    cookie = COOKIE_FILE.read_text().strip() if COOKIE_FILE.exists() else ""
    print(f"cookie_present={bool(cookie)}")

    html = curl(BASE + "/portal")["body"].decode("utf-8", "replace")
    urls = re.findall(r'(?:src|href)="([^"]+)"', html)
    # HTML entities in attrs
    urls = [u.replace("&amp;", "&") for u in urls]
    js_url = next((u for u in urls if u.startswith("/portal.js")), "")
    css_url = next((u for u in urls if u.startswith("/portal.css")), "")
    theme_css = next((u for u in urls if u.startswith("/theme.css")), "")
    print("js_url", js_url[:120])
    print("css_url", css_url[:120])

    print("\n=== FIRST PAINT ASSETS (Tailscale) ===")
    for label, path in [
        ("portal.html", "/portal"),
        ("portal.js", js_url),
        ("portal.css", css_url),
        ("theme.css", theme_css),
        ("auth/me_unauth", "/api/u/auth/me"),
    ]:
        if not path:
            print(label, "MISSING")
            continue
        samples = []
        for _ in range(3):
            samples.append(curl(BASE + path))
            time.sleep(0.05)
        for i, s in enumerate(samples, 1):
            show(f"{label}_{i}", s)

    print("\n=== STATIC REPEAT CACHE (portal.js If-None-Match) ===")
    first = curl(BASE + js_url)
    show("first", first)
    etag = first.get("etag") or ""
    for i in range(3):
        show(f"inm{i+1}", curl(BASE + js_url, headers=[f"If-None-Match: {etag}"]))
    for i in range(2):
        show(f"rep{i+1}", curl(BASE + js_url))

    js = first["body"].decode("utf-8", "replace")
    print("\n=== FIRST PAINT PATH NEEDLES ===")
    print("decoded_chars", len(js))
    for n in [
        "fetchOpenPageFirstPaint",
        "/api/u/jobs",
        "queue=open",
        "PAGE_SIZE",
        "ensureJdTools",
        "catalogPartial",
        "visibleLimit",
        "syncAll",
    ]:
        print(f"  {n}: {n in js}")
    for n in ["blaze-1", "speed=blaze-1", "list-density-4", "filter-drawer-3", "list-search-4"]:
        print(f"  html {n}: {n in html}")

    if not cookie:
        print("\n=== AUTH SKIPPED ===")
        return

    print("\n=== AUTH TS ===")
    for i in range(3):
        show(f"me{i+1}", curl(BASE + "/api/u/auth/me", cookie=cookie))
    jobs = "/api/u/jobs?queue=open&limit=80&offset=0"
    j1 = curl(BASE + jobs, cookie=cookie)
    show("jobs1", j1)
    try:
        data = json.loads(j1["body"])
        print("  jobs_n", len(data.get("jobs") or []), "total", data.get("total"))
    except Exception as e:
        print("  parse", type(e).__name__)
    for i in range(2):
        show(f"jobs{i+2}", curl(BASE + jobs, cookie=cookie))
    etag_j = j1.get("etag") or ""
    for i in range(3):
        show(f"jobs_inm{i+1}", curl(BASE + jobs, cookie=cookie, headers=[f"If-None-Match: {etag_j}"]))

    cat = "/api/u/catalog?region=all"
    c1 = curl(BASE + cat, cookie=cookie)
    show("cat1", c1)
    try:
        data = json.loads(c1["body"])
        print("  catalog_n", len(data.get("jobs") or []), "decoded", len(c1["body"]))
    except Exception as e:
        print("  parse", type(e).__name__, "wire", c1["size"])
    for i in range(2):
        show(f"cat{i+2}", curl(BASE + cat, cookie=cookie))
    etag_c = c1.get("etag") or ""
    for i in range(3):
        show(f"cat_inm{i+1}", curl(BASE + cat, cookie=cookie, headers=[f"If-None-Match: {etag_c}"]))


if __name__ == "__main__":
    main()
