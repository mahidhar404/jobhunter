#!/usr/bin/env python3
"""Pilot: test openly available free/public rotating proxies for job-hunter HTTP.

Fetches fresh proxy lists from public sources, probes a sample for connectivity
(httpbin), HTTPS, and HTML SERP reachability (DDG/Bing/Brave). Rotates working
proxies through benign SERP queries. Logs metrics only — NEVER routes credentials
or LinkedIn cookies through untrusted proxies.

Security: free public proxies are often MITM, log traffic, inject ads, and
may be honeypots. Do NOT wire into production without a paid/residential pool.

Usage:
  .venv/bin/python3 scripts/pilot_free_proxy_rotate.py
  .venv/bin/python3 scripts/pilot_free_proxy_rotate.py --sample 30 --serp-rounds 8
"""
from __future__ import annotations

import argparse
import json
import random
import re
import statistics
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

import requests

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from resolve_apply_urls import parse_ddg_html  # noqa: E402

LOGS = ROOT / "logs"
OUT_JSON = LOGS / "pilot_free_proxy_rotate.json"
OUT_MD = LOGS / "pilot_free_proxy_rotate.md"

USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36"
)

# Public free proxy list sources (no API key).
PROXY_SOURCES: tuple[dict[str, str], ...] = (
    {
        "name": "geonode",
        "url": (
            "https://proxylist.geonode.com/api/proxy-list"
            "?limit=200&page=1&sort_by=lastChecked&sort_type=desc"
            "&protocols=http,https"
        ),
        "format": "geonode_json",
    },
    {
        "name": "proxyscrape",
        "url": (
            "https://api.proxyscrape.com/v2/"
            "?request=displayproxies&protocol=http&timeout=5000"
            "&country=all&ssl=all&anonymity=all"
        ),
        "format": "plain_lines",
    },
)

_CAPTCHA_RE = re.compile(
    r"(unusual\s+traffic|are\s+you\s+a\s+robot|captcha|recaptcha|"
    r"verify\s+you\s+are\s+human|g-recaptcha|cf-challenge|"
    r"attention\s+required|access\s+denied|enable\s+javascript)",
    re.I,
)

_BENIGN_SERP_QUERIES = (
    "python software engineer greenhouse jobs",
    "machine learning engineer lever careers",
    "data scientist ashbyhq job posting",
    "remote backend developer workable",
    "site:greenhouse.io software engineer",
)


@dataclass
class ProxyRecord:
    host: str
    port: int
    source: str
    protocols: list[str] = field(default_factory=list)
    anonymity: str = ""
    country: str = ""

    @property
    def http_url(self) -> str:
        return f"http://{self.host}:{self.port}"

    @property
    def https_url(self) -> str:
        return f"http://{self.host}:{self.port}"  # CONNECT tunnel via http proxy


@dataclass
class ProbeResult:
    proxy: str
    test: str
    ok: bool
    latency_ms: float | None
    status_code: int | None
    error: str | None = None
    signal: str | None = None  # captcha, blocked, ssl, timeout, empty_results
    detail: str | None = None


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def log(msg: str) -> None:
    print(msg, flush=True)


def fetch_proxy_list(source: dict[str, str], *, timeout: float = 20.0) -> list[ProxyRecord]:
    """Download proxies from one public list (direct connection, no proxy)."""
    name = source["name"]
    url = source["url"]
    fmt = source["format"]
    out: list[ProxyRecord] = []
    try:
        resp = requests.get(
            url,
            headers={"User-Agent": USER_AGENT},
            timeout=timeout,
        )
        resp.raise_for_status()
    except requests.RequestException as exc:
        log(f"warn: proxy source {name} fetch failed: {exc}")
        return out

    if fmt == "geonode_json":
        try:
            data = resp.json()
        except ValueError:
            log(f"warn: proxy source {name} returned non-JSON")
            return out
        for row in data.get("data") or []:
            if not isinstance(row, dict):
                continue
            ip = str(row.get("ip") or "").strip()
            port = row.get("port")
            if not ip or not port:
                continue
            try:
                port_i = int(port)
            except (TypeError, ValueError):
                continue
            protos = row.get("protocols") or []
            if isinstance(protos, str):
                protos = [protos]
            out.append(
                ProxyRecord(
                    host=ip,
                    port=port_i,
                    source=name,
                    protocols=[str(p).lower() for p in protos],
                    anonymity=str(row.get("anonymityLevel") or row.get("anonymity") or ""),
                    country=str(row.get("country") or ""),
                )
            )
    elif fmt == "plain_lines":
        for line in resp.text.splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            if ":" not in line:
                continue
            host, _, port_s = line.partition(":")
            try:
                port_i = int(port_s.strip())
            except ValueError:
                continue
            out.append(ProxyRecord(host=host.strip(), port=port_i, source=name))
    return out


def dedupe_proxies(proxies: list[ProxyRecord]) -> list[ProxyRecord]:
    seen: set[tuple[str, int]] = set()
    out: list[ProxyRecord] = []
    for p in proxies:
        key = (p.host, p.port)
        if key in seen:
            continue
        seen.add(key)
        out.append(p)
    return out


def _proxy_dict(p: ProxyRecord) -> dict[str, str]:
    u = p.http_url
    return {"http": u, "https": u}


def _looks_blocked(html: str, status: int | None) -> str | None:
    if status in (403, 429, 503):
        return "blocked"
    blob = (html or "")[:8000]
    if _CAPTCHA_RE.search(blob):
        return "captcha"
    if status == 200 and len(blob) < 200:
        return "thin_body"
    return None


def probe_httpbin(p: ProxyRecord, *, timeout: float) -> ProbeResult:
    proxy_label = f"{p.host}:{p.port}"
    proxies = _proxy_dict(p)
    t0 = time.monotonic()
    try:
        resp = requests.get(
            "https://httpbin.org/ip",
            headers={"User-Agent": USER_AGENT},
            proxies=proxies,
            timeout=timeout,
        )
        latency = (time.monotonic() - t0) * 1000
        body = resp.text or ""
        if resp.status_code != 200:
            return ProbeResult(
                proxy=proxy_label,
                test="httpbin_ip",
                ok=False,
                latency_ms=latency,
                status_code=resp.status_code,
                error=f"http_{resp.status_code}",
            )
        try:
            data = resp.json()
            origin = str(data.get("origin") or "")
        except ValueError:
            origin = ""
        if not origin:
            return ProbeResult(
                proxy=proxy_label,
                test="httpbin_ip",
                ok=False,
                latency_ms=latency,
                status_code=resp.status_code,
                signal="bad_json",
            )
        return ProbeResult(
            proxy=proxy_label,
            test="httpbin_ip",
            ok=True,
            latency_ms=latency,
            status_code=resp.status_code,
            detail=f"origin={origin[:80]}",
        )
    except requests.exceptions.SSLError as exc:
        return ProbeResult(
            proxy=proxy_label,
            test="httpbin_ip",
            ok=False,
            latency_ms=(time.monotonic() - t0) * 1000,
            status_code=None,
            error=str(exc)[:120],
            signal="ssl",
        )
    except requests.exceptions.Timeout:
        return ProbeResult(
            proxy=proxy_label,
            test="httpbin_ip",
            ok=False,
            latency_ms=None,
            status_code=None,
            error="timeout",
            signal="timeout",
        )
    except requests.RequestException as exc:
        return ProbeResult(
            proxy=proxy_label,
            test="httpbin_ip",
            ok=False,
            latency_ms=(time.monotonic() - t0) * 1000,
            status_code=None,
            error=str(exc)[:120],
            signal="connect",
        )


def probe_ddg_serp(p: ProxyRecord, query: str, *, timeout: float) -> ProbeResult:
    proxy_label = f"{p.host}:{p.port}"
    proxies = _proxy_dict(p)
    url = "https://html.duckduckgo.com/html/?" + urlencode({"q": query})
    t0 = time.monotonic()
    try:
        resp = requests.get(
            url,
            headers={
                "User-Agent": USER_AGENT,
                "Accept": "text/html",
            },
            proxies=proxies,
            timeout=timeout,
        )
        latency = (time.monotonic() - t0) * 1000
        html = resp.text or ""
        blocked = _looks_blocked(html, resp.status_code)
        urls = parse_ddg_html(html) if resp.status_code == 200 else []
        if blocked:
            return ProbeResult(
                proxy=proxy_label,
                test="ddg_html",
                ok=False,
                latency_ms=latency,
                status_code=resp.status_code,
                signal=blocked,
                detail=f"results={len(urls)}",
            )
        if resp.status_code == 200 and urls:
            return ProbeResult(
                proxy=proxy_label,
                test="ddg_html",
                ok=True,
                latency_ms=latency,
                status_code=resp.status_code,
                detail=f"results={len(urls)}",
            )
        return ProbeResult(
            proxy=proxy_label,
            test="ddg_html",
            ok=False,
            latency_ms=latency,
            status_code=resp.status_code,
            signal="empty_results" if resp.status_code == 200 else "blocked",
            detail=f"results={len(urls)}",
        )
    except requests.exceptions.Timeout:
        return ProbeResult(
            proxy=proxy_label,
            test="ddg_html",
            ok=False,
            latency_ms=None,
            status_code=None,
            error="timeout",
            signal="timeout",
        )
    except requests.RequestException as exc:
        return ProbeResult(
            proxy=proxy_label,
            test="ddg_html",
            ok=False,
            latency_ms=(time.monotonic() - t0) * 1000,
            status_code=None,
            error=str(exc)[:120],
            signal="connect",
        )


def probe_bing_serp(p: ProxyRecord, query: str, *, timeout: float) -> ProbeResult:
    proxy_label = f"{p.host}:{p.port}"
    proxies = _proxy_dict(p)
    url = "https://www.bing.com/search?" + urlencode({"q": query, "count": "10"})
    t0 = time.monotonic()
    try:
        resp = requests.get(
            url,
            headers={"User-Agent": USER_AGENT, "Accept": "text/html"},
            proxies=proxies,
            timeout=timeout,
        )
        latency = (time.monotonic() - t0) * 1000
        html = (resp.text or "").replace("&amp;", "&")
        blocked = _looks_blocked(html, resp.status_code)
        # Minimal result detection — bing hrefs in HTML.
        hits = len(re.findall(r'<a[^>]+href="https?://[^"]+"', html[:50000]))
        if blocked:
            return ProbeResult(
                proxy=proxy_label,
                test="bing_html",
                ok=False,
                latency_ms=latency,
                status_code=resp.status_code,
                signal=blocked,
                detail=f"link_hits={hits}",
            )
        if resp.status_code == 200 and hits >= 3:
            return ProbeResult(
                proxy=proxy_label,
                test="bing_html",
                ok=True,
                latency_ms=latency,
                status_code=resp.status_code,
                detail=f"link_hits={hits}",
            )
        return ProbeResult(
            proxy=proxy_label,
            test="bing_html",
            ok=False,
            latency_ms=latency,
            status_code=resp.status_code,
            signal="empty_results" if resp.status_code == 200 else "blocked",
            detail=f"link_hits={hits}",
        )
    except requests.exceptions.Timeout:
        return ProbeResult(
            proxy=proxy_label,
            test="bing_html",
            ok=False,
            latency_ms=None,
            status_code=None,
            error="timeout",
            signal="timeout",
        )
    except requests.RequestException as exc:
        return ProbeResult(
            proxy=proxy_label,
            test="bing_html",
            ok=False,
            latency_ms=(time.monotonic() - t0) * 1000,
            status_code=None,
            error=str(exc)[:120],
            signal="connect",
        )


def probe_brave_serp(p: ProxyRecord, query: str, *, timeout: float) -> ProbeResult:
    proxy_label = f"{p.host}:{p.port}"
    proxies = _proxy_dict(p)
    url = "https://search.brave.com/search?" + urlencode({"q": query})
    t0 = time.monotonic()
    try:
        resp = requests.get(
            url,
            headers={"User-Agent": USER_AGENT, "Accept": "text/html"},
            proxies=proxies,
            timeout=timeout,
        )
        latency = (time.monotonic() - t0) * 1000
        html = resp.text or ""
        blocked = _looks_blocked(html, resp.status_code)
        hits = len(re.findall(r'data-url="https?://[^"]+"', html[:80000]))
        if blocked:
            return ProbeResult(
                proxy=proxy_label,
                test="brave_html",
                ok=False,
                latency_ms=latency,
                status_code=resp.status_code,
                signal=blocked,
                detail=f"data_url_hits={hits}",
            )
        if resp.status_code == 200 and hits >= 2:
            return ProbeResult(
                proxy=proxy_label,
                test="brave_html",
                ok=True,
                latency_ms=latency,
                status_code=resp.status_code,
                detail=f"data_url_hits={hits}",
            )
        return ProbeResult(
            proxy=proxy_label,
            test="brave_html",
            ok=False,
            latency_ms=latency,
            status_code=resp.status_code,
            signal="empty_results" if resp.status_code == 200 else "blocked",
            detail=f"data_url_hits={hits}",
        )
    except requests.exceptions.Timeout:
        return ProbeResult(
            proxy=proxy_label,
            test="brave_html",
            ok=False,
            latency_ms=None,
            status_code=None,
            error="timeout",
            signal="timeout",
        )
    except requests.RequestException as exc:
        return ProbeResult(
            proxy=proxy_label,
            test="brave_html",
            ok=False,
            latency_ms=(time.monotonic() - t0) * 1000,
            status_code=None,
            error=str(exc)[:120],
            signal="connect",
        )


def probe_proxy(
    p: ProxyRecord,
    *,
    timeout: float,
    serp_query: str,
) -> list[ProbeResult]:
    return [
        probe_httpbin(p, timeout=timeout),
        probe_ddg_serp(p, serp_query, timeout=timeout),
        probe_bing_serp(p, serp_query, timeout=timeout),
        probe_brave_serp(p, serp_query, timeout=timeout),
    ]


def summarize_probes(results: list[ProbeResult]) -> dict[str, Any]:
    by_test: dict[str, list[ProbeResult]] = {}
    for r in results:
        by_test.setdefault(r.test, []).append(r)

    summary: dict[str, Any] = {}
    for test, rows in by_test.items():
        ok_rows = [x for x in rows if x.ok]
        latencies = [x.latency_ms for x in ok_rows if x.latency_ms is not None]
        signals: dict[str, int] = {}
        for x in rows:
            if not x.ok and x.signal:
                signals[x.signal] = signals.get(x.signal, 0) + 1
        summary[test] = {
            "attempts": len(rows),
            "success": len(ok_rows),
            "success_rate": round(len(ok_rows) / len(rows), 3) if rows else 0.0,
            "latency_ms_p50": round(statistics.median(latencies), 1) if latencies else None,
            "latency_ms_p90": round(
                sorted(latencies)[max(0, int(len(latencies) * 0.9) - 1)], 1
            )
            if latencies
            else None,
            "failure_signals": signals,
        }
    return summary


def rotate_serp_rounds(
    working: list[ProxyRecord],
    *,
    rounds: int,
    timeout: float,
) -> list[dict[str, Any]]:
    """Rotate through working proxies for benign DDG queries."""
    if not working or rounds <= 0:
        return []
    out: list[dict[str, Any]] = []
    for i in range(rounds):
        proxy = working[i % len(working)]
        query = _BENIGN_SERP_QUERIES[i % len(_BENIGN_SERP_QUERIES)]
        r = probe_ddg_serp(proxy, query, timeout=timeout)
        out.append(
            {
                "round": i + 1,
                "proxy": f"{proxy.host}:{proxy.port}",
                "query": query,
                "ok": r.ok,
                "latency_ms": r.latency_ms,
                "status_code": r.status_code,
                "signal": r.signal,
                "detail": r.detail,
            }
        )
        time.sleep(0.5)
    return out


def write_markdown_report(payload: dict[str, Any], path: Path) -> None:
    s = payload.get("summary") or {}
    sec = payload.get("security_warnings") or []
    rotate = payload.get("rotate_rounds") or []
    working = payload.get("working_proxies") or []

    lines = [
        "# Free proxy rotation pilot",
        "",
        f"Run at: {payload.get('started_at')}",
        "",
        "## Verdict",
        "",
        payload.get("verdict", ""),
        "",
        "## Security warnings",
        "",
    ]
    lines.extend(f"- {w}" for w in sec)
    lines.extend(["", "## Success rates by test", ""])
    for test, stats in s.items():
        lines.append(
            f"- **{test}**: {stats['success']}/{stats['attempts']} "
            f"({stats['success_rate']*100:.1f}%) "
            f"p50={stats.get('latency_ms_p50')}ms "
            f"failures={stats.get('failure_signals')}"
        )
    lines.extend(["", "## Working proxies (httpbin + at least one SERP)", ""])
    if working:
        for w in working[:15]:
            lines.append(f"- `{w['proxy']}` source={w['source']} serp_ok={w['serp_tests_ok']}")
        if len(working) > 15:
            lines.append(f"- … and {len(working) - 15} more")
    else:
        lines.append("- none")
    lines.extend(["", "## Rotation rounds (DDG)", ""])
    ok_rot = sum(1 for r in rotate if r.get("ok"))
    lines.append(f"- {ok_rot}/{len(rotate)} successful")
    for r in rotate:
        mark = "ok" if r.get("ok") else "fail"
        lines.append(
            f"- round {r['round']}: `{r['proxy']}` {mark} "
            f"latency={r.get('latency_ms')}ms signal={r.get('signal')}"
        )
    lines.extend(["", "## Recommendation", "", payload.get("recommendation", ""), ""])
    path.write_text("\n".join(lines), encoding="utf-8")


def main() -> int:
    ap = argparse.ArgumentParser(description="Pilot free/public proxy rotation")
    ap.add_argument("--sample", type=int, default=40, help="Max proxies to probe")
    ap.add_argument("--timeout", type=float, default=12.0, help="Per-request timeout (s)")
    ap.add_argument("--workers", type=int, default=8, help="Parallel probe workers")
    ap.add_argument("--serp-rounds", type=int, default=8, help="Rotation test rounds")
    ap.add_argument("--seed", type=int, default=0, help="RNG seed (0 = random)")
    args = ap.parse_args()

    started = now_iso()
    log("=== pilot_free_proxy_rotate ===")
    log("SECURITY: testing anonymous endpoints only — no LinkedIn/credentials.")

    all_proxies: list[ProxyRecord] = []
    source_counts: dict[str, int] = {}
    for src in PROXY_SOURCES:
        batch = fetch_proxy_list(src)
        source_counts[src["name"]] = len(batch)
        log(f"fetched {len(batch)} from {src['name']}")
        all_proxies.extend(batch)

    all_proxies = dedupe_proxies(all_proxies)
    log(f"unique proxies: {len(all_proxies)}")

    if args.seed:
        random.seed(args.seed)
    sample = all_proxies[:]
    random.shuffle(sample)
    sample = sample[: max(1, args.sample)]

    serp_query = _BENIGN_SERP_QUERIES[0]
    probe_results: list[ProbeResult] = []
    proxy_by_label: dict[str, ProxyRecord] = {
        f"{p.host}:{p.port}": p for p in sample
    }

    log(f"probing {len(sample)} proxies (workers={args.workers})…")
    with ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
        futs = {
            pool.submit(probe_proxy, p, timeout=args.timeout, serp_query=serp_query): p
            for p in sample
        }
        for fut in as_completed(futs):
            try:
                probe_results.extend(fut.result())
            except Exception as exc:
                p = futs[fut]
                probe_results.append(
                    ProbeResult(
                        proxy=f"{p.host}:{p.port}",
                        test="probe_error",
                        ok=False,
                        latency_ms=None,
                        status_code=None,
                        error=str(exc)[:120],
                        signal="exception",
                    )
                )

    summary = summarize_probes(probe_results)

    # Proxies that pass httpbin AND at least one SERP engine.
    serp_tests = ("ddg_html", "bing_html", "brave_html")
    ok_by_proxy: dict[str, set[str]] = {}
    for r in probe_results:
        if r.ok:
            ok_by_proxy.setdefault(r.proxy, set()).add(r.test)

    working: list[dict[str, Any]] = []
    for label, tests in ok_by_proxy.items():
        if "httpbin_ip" not in tests:
            continue
        serp_ok = [t for t in serp_tests if t in tests]
        if not serp_ok:
            continue
        p = proxy_by_label.get(label)
        working.append(
            {
                "proxy": label,
                "source": p.source if p else "?",
                "country": p.country if p else "",
                "anonymity": p.anonymity if p else "",
                "serp_tests_ok": serp_ok,
            }
        )

    working_proxies = [proxy_by_label[w["proxy"]] for w in working if w["proxy"] in proxy_by_label]
    rotate_rounds = rotate_serp_rounds(
        working_proxies,
        rounds=args.serp_rounds,
        timeout=args.timeout,
    )

    httpbin_rate = summary.get("httpbin_ip", {}).get("success_rate", 0.0)
    ddg_rate = summary.get("ddg_html", {}).get("success_rate", 0.0)
    any_serp_rate = max(
        summary.get(t, {}).get("success_rate", 0.0) for t in serp_tests
    )

    if httpbin_rate >= 0.15 and ddg_rate >= 0.10 and len(working) >= 3:
        verdict = (
            "MARGINAL: a small subset of free proxies worked for benign SERP, "
            "but success rates are low and unstable — not production-ready."
        )
        recommendation = (
            "Do not wire free public lists into job-hunter production. "
            "If experimenting further, isolate behind env PROXY_LIST_URL with "
            "rotate-on-failure, never for LinkedIn/credentials, and prefer "
            "paid residential/datacenter pools with HTTPS CONNECT support."
        )
    elif len(working) >= 1:
        verdict = (
            "NO: occasional working proxies exist but reliability is far below "
            "what batch SERP/resolve needs."
        )
        recommendation = (
            "Abandon free public proxy lists for job-hunter. Keep direct HTTP + "
            "throttling + API keys (Brave CSE/JSearch) and Playwright SERP pilot path."
        )
    else:
        verdict = "NO: no proxy passed httpbin + SERP in this sample."
        recommendation = (
            "Abandon free public proxies. Invest in official search APIs, "
            "polite rate limits, and optional paid proxy pool if IP blocks persist."
        )

    security_warnings = [
        "Free public proxies frequently MITM HTTPS traffic — never send li_at, "
        "profile.json, or applicant PII through them.",
        "Many free proxies are slow, dead, or honeypots; lists rot within minutes.",
        "SERP engines actively block datacenter/proxy IPs — CAPTCHA/empty results "
        "are common even when httpbin succeeds.",
        "Injected ads/malware and traffic logging are routine on unpaid proxy networks.",
    ]

    payload: dict[str, Any] = {
        "started_at": started,
        "finished_at": now_iso(),
        "args": vars(args),
        "proxy_sources": source_counts,
        "unique_proxies_fetched": len(all_proxies),
        "sample_size": len(sample),
        "probe_results": [asdict(r) for r in probe_results],
        "summary": summary,
        "working_proxies": working,
        "rotate_rounds": rotate_rounds,
        "verdict": verdict,
        "recommendation": recommendation,
        "security_warnings": security_warnings,
        "metrics": {
            "httpbin_success_rate": httpbin_rate,
            "ddg_success_rate": ddg_rate,
            "best_serp_success_rate": any_serp_rate,
            "working_count": len(working),
            "rotate_success": sum(1 for r in rotate_rounds if r.get("ok")),
            "rotate_total": len(rotate_rounds),
        },
    }

    LOGS.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    write_markdown_report(payload, OUT_MD)

    log("")
    log(f"verdict: {verdict}")
    log(f"httpbin ok rate: {httpbin_rate*100:.1f}%")
    log(f"ddg ok rate: {ddg_rate*100:.1f}%")
    log(f"working (httpbin+serp): {len(working)}")
    log(f"rotate: {payload['metrics']['rotate_success']}/{len(rotate_rounds)}")
    log(f"wrote {OUT_JSON}")
    log(f"wrote {OUT_MD}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
