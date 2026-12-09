"""Market Explorer HTTP wiring (read-only). No fcntl, no job-store writes.

Complements ``http_market`` (``/market`` + ``/api/market/intel`` = metro trends,
brief, advisory adjustments) with: a Leaflet city-bubble map, JD-skill demand,
optional free-RSS headlines and hyper-stats from local data.

GET /market/explore                                  page shell (data auth-gated)
GET /market/vendor/leaflet/leaflet.{js,css}          vendored Leaflet 1.9.4 (BSD-2)
GET /api/market/summary[?scope=active|open|all]      geo + skills + stats (one snapshot)
GET /api/market/geo     [?scope=]                    city/state bubbles + coverage
GET /api/jobs/geo       [?scope=]                    alias of /api/market/geo
GET /api/market/skills  [?scope=]                    skill demand + trend (directional)
GET /api/market/stats   [?scope=]                    hyper-stats (honest denominators)
GET /api/market/panels  [?scope=]                    llm-free panels (n-grams, verbs, weekday heat, HHI, …)
GET /api/market/weekday-heat[?scope=]                posting + ingest weekday heat (ET)
GET /api/market/employer-concentration[?scope=]      employer HHI + top-N share
GET /api/market/title-verbs[?scope=]                 title action-verb lexicon hits
GET /api/market/salary-insights[?scope=]             disclosed pay percentiles by family / metro
GET /api/market/salary-insights/export[?scope=]      salary insights CSV download
GET /api/market/remote-by-metro/export[?scope=]      remote/hybrid/onsite mix by metro CSV
GET /api/market/metros/export[?scope=]               city metro rankings CSV (BOM + no-store, same as other panel CSVs)
GET /api/market/freshness-digest[?scope=]            new open jobs 24h/7d by metro & family
GET /api/market/freshness-digest/export[?scope=]     freshness digest CSV download
GET /api/market/ghost-jobs[?scope=]                  ghost-job heuristic flags (long-open + low freshness + reposts)
GET /api/market/ghost-jobs/export[?scope=]           ghost-job CSV (owner; per-job sample rows)
GET /api/market/seniority/export[?scope=]            seniority mix CSV download
GET /api/market/visa-keywords/export[?scope=]        visa title-keywords CSV download
GET /api/market/stale-jobs/export[?scope=]           stale >90d jobs CSV (owner; per-job rows)
GET /api/market/skills/export[?scope=]               JD skill demand CSV download
GET /api/market/source-yield/export[?scope=]         source open-yield CSV
GET /api/market/apply-ease/export[?scope=]           ATS apply-ease proxy CSV
GET /api/market/title-ngrams/export[?scope=]         title bigram/trigram CSV
GET /api/market/title-verbs/export[?scope=]          title action-verb CSV
GET /api/market/title-density[?scope=]               title unigram document-frequency (titles only)
GET /api/market/title-density/export[?scope=]        title keyword density CSV
GET /api/market/sponsorship-stance[?scope=]          JD-preview sponsorship stance rollups
GET /api/market/sponsorship-stance/export[?scope=]   sponsorship stance CSV
GET /api/market/weekday-heat/export[?scope=]         posting/ingest weekday heat CSV
GET /api/market/employer-concentration/export[?scope=] employer HHI / top-N CSV
GET /api/market/hour-heat[?scope=]                   ingest hour-of-day heat (ET)
GET /api/market/weekend-share[?scope=]               Sat+Sun vs weekday posted/ingest
GET /api/market/source-concentration[?scope=]        ingest-source HHI
GET /api/market/ats-concentration[?scope=]           apply-URL ATS HHI
GET /api/market/employer-hhi-by-family[?scope=]      employer HHI per role family
GET /api/market/pay-by-seniority[?scope=]            disclosed pay by title seniority
GET /api/market/remote-share-wow[?scope=]            remote share last-7d vs prev-7d
GET /api/market/title-nouns[?scope=]                 title role-noun lexicon hits
GET /api/market/title-verbs-by-family[?scope=]       title verbs rolled up by family
GET /api/market/hour-heat/export[?scope=]            ingest hour heat CSV
GET /api/market/weekend-share/export[?scope=]        weekend share CSV
GET /api/market/source-concentration/export[?scope=] source HHI CSV
GET /api/market/ats-concentration/export[?scope=]    ATS HHI CSV
GET /api/market/employer-hhi-by-family/export[?scope=] employer HHI-by-family CSV
GET /api/market/pay-by-seniority/export[?scope=]     pay-by-seniority CSV
GET /api/market/remote-share-wow/export[?scope=]     remote share WoW CSV
GET /api/market/title-nouns/export[?scope=]          title noun CSV
GET /api/market/title-verbs-by-family/export[?scope=] title verbs-by-family CSV
GET /api/market/news[?refresh=1]                     free RSS headlines (fail-soft, opt-out)
GET /api/market/export.csv[?scope=&kind=intel&jobs=1] snapshot CSV (jobs=1 and kind=jobs are owner-only)
GET /api/market/explore/presets                      saved Remote/ATS/Metro chip presets (owner JSON + local mirror)
POST /api/market/explore/presets                      owner-only persist to local/owner/market_explore_presets.json

Auth: authenticated (guests allowed for aggregate read, like /api/stats).
``refresh=1`` (forces recompute / outbound RSS fetch) is owner-only.
Per-job CSV exports (``export.csv`` with ``kind=jobs`` or ``jobs=1``,
stale-jobs export, ghost-jobs export) are owner-only.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs

_VENDOR = {
    "leaflet.js": ("application/javascript", "leaflet.js"),
    "leaflet.css": ("text/css", "leaflet.css"),
}
_ASSETS = {
    "market.css": "text/css",
    "market.js": "application/javascript",
    "market_map.js": "application/javascript",
    "market_viz.js": "application/javascript",
    "market_explore_presets.js": "application/javascript",
}
_SLICES = {
    ("api", "market", "geo"): "geo",
    ("api", "jobs", "geo"): "geo",
    ("api", "market", "skills"): "skills",
    ("api", "market", "stats"): "stats",
    ("api", "market", "panels"): "panels",
    ("api", "market", "seniority"): "seniority_mix",
    ("api", "market", "visa-keywords"): "visa_title_keywords",
    ("api", "market", "remote-by-metro"): "remote_by_metro",
    ("api", "market", "stale-jobs"): "stale_jobs",
    ("api", "market", "apply-ease"): "apply_ease",
    ("api", "market", "salary-insights"): "salary_insights",
    ("api", "market", "freshness-digest"): "freshness_digest",
    ("api", "market", "ghost-jobs"): "ghost_jobs",
    ("api", "market", "weekday-heat"): "posting_weekday_heat",
    ("api", "market", "employer-concentration"): "employer_concentration",
    ("api", "market", "title-verbs"): "title_verbs",
    ("api", "market", "title-density"): "title_keyword_density",
    ("api", "market", "sponsorship-stance"): "sponsorship_stance",
    ("api", "market", "hour-heat"): "posting_hour_heat",
    ("api", "market", "weekend-share"): "weekend_share",
    ("api", "market", "source-concentration"): "source_concentration",
    ("api", "market", "ats-concentration"): "ats_concentration",
    ("api", "market", "employer-hhi-by-family"): "employer_hhi_by_family",
    ("api", "market", "pay-by-seniority"): "pay_by_seniority",
    ("api", "market", "remote-share-wow"): "remote_share_wow",
    ("api", "market", "title-nouns"): "title_nouns",
    ("api", "market", "title-verbs-by-family"): "title_verbs_by_family",
    ("api", "market", "summary"): None,
}


def _qs(parsed: Any) -> dict[str, list[str]]:
    return parse_qs(getattr(parsed, "query", "") or "")


def _scope(qs: dict[str, list[str]]) -> str:
    import market_stats

    raw = (qs.get("scope") or ["active"])[0].strip().lower()
    return raw if raw in market_stats.SCOPES else "active"


def _wants_refresh(handler: Any, qs: dict[str, list[str]]) -> bool:
    if (qs.get("refresh") or ["0"])[0] not in ("1", "true", "yes"):
        return False
    # Forcing a recompute / outbound fetch is an owner action; guests get cache.
    return not handler._request_is_guest()


def _truthy(qs: dict[str, list[str]], key: str) -> bool:
    return (qs.get(key) or ["0"])[0].strip().lower() in ("1", "true", "yes")


def _reject_guest_job_rows(handler: Any, action: str = "export job rows") -> bool:
    """Guests cannot download per-job CSV rows. Missing guest probe fails closed."""
    probe = getattr(handler, "_request_is_guest", None)
    reject = getattr(handler, "_reject_if_guest", None)
    if callable(probe):
        try:
            is_guest = bool(probe())
        except TypeError:
            is_guest = True
    else:
        is_guest = True
    if not is_guest:
        return False
    rejected = False
    if callable(reject):
        try:
            rejected = bool(reject(action=action))
        except TypeError:
            rejected = bool(reject())
    if not rejected:
        handler._send_json({"error": "forbidden", "role": "guest", "action": action}, 403)
    return True


def _send_csv(handler: Any, body: str, filename: str, *, status: int = 200) -> None:
    """Attachment response (UTF-8 BOM so Excel opens it correctly)."""
    raw = ("\ufeff" + body).encode("utf-8")
    wfile = getattr(handler, "wfile", None)
    if wfile is not None and callable(getattr(handler, "send_response", None)):
        handler.send_response(status)
        flush = getattr(handler, "_flush_session_cookie_header", None)
        if callable(flush):
            flush()
        handler.send_header("Content-Type", "text/csv; charset=utf-8")
        handler.send_header("Content-Disposition", f'attachment; filename="{filename}"')
        handler.send_header("Content-Length", str(len(raw)))
        handler.send_header("Cache-Control", "no-store")
        handler.end_headers()
        wfile.write(raw)
        return
    send = getattr(handler, "_send_csv", None)
    if callable(send):
        send(raw, filename, status)
        return
    handler._send_json({"error": "csv transport unavailable"}, 500)


def _explore_inputs(handler: Any, qs: dict[str, list[str]], load_data: Callable[[], dict] | None):
    """(snapshot, pool, memo, filters) or None after sending a 503."""
    import market_facets
    import market_stats

    scope = _scope(qs)
    try:
        loader = load_data or market_stats.load_market_data
        snap, pool, memo = market_stats.cached_entry(scope, loader, force=_wants_refresh(handler, qs))
    except Exception as exc:  # noqa: BLE001 - never 500 with a traceback
        handler._send_json({"ok": False, "error": f"{type(exc).__name__}: {str(exc)[:160]}"}, 503)
        return None
    return snap, pool, memo, market_facets.parse_filters(qs)


def try_handle_get(
    handler: Any,
    parts: list[str],
    parsed: Any,
    *,
    static_dir: Path,
    load_data: Callable[[], dict] | None = None,
) -> bool:
    """True when the path was handled (including auth rejects and errors)."""
    if parts == ["market", "explore"]:
        if handler._reject_if_unauthenticated():
            return True
        page = static_dir / "market_explore.html"
        if page.is_file():
            handler._send_file(page, "text/html")
        else:
            handler._send_json({"error": "not found"}, 404)
        return True
    if len(parts) == 4 and parts[:3] == ["market", "vendor", "leaflet"]:
        spec = _VENDOR.get(parts[3])
        if spec is None:
            handler._send_json({"error": "not found"}, 404)
            return True
        path = static_dir / "vendor" / "leaflet" / spec[1]
        if path.is_file():
            handler._send_file(path, spec[0])
        else:
            handler._send_json({"error": "not found"}, 404)
        return True

    if parts == ["api", "market", "metros", "export"]:
        if handler._reject_if_unauthenticated():
            return True
        import market_stats

        qs = _qs(parsed)
        scope = _scope(qs)
        try:
            loader = load_data or market_stats.load_market_data
            snap = market_stats.cached_snapshot(scope, loader, force=_wants_refresh(handler, qs))
            rankings = (snap.get("panels") or {}).get("metro_rankings") or market_stats.metro_rankings(snap["geo"])
            body = market_stats.metros_export_csv(rankings, scope=snap.get("scope") or scope)
        except Exception as exc:  # noqa: BLE001
            handler._send_json({"ok": False, "error": f"{type(exc).__name__}: {str(exc)[:160]}"}, 503)
            return True
        fname = f"market_metros_{scope}.csv"
        _send_csv(handler, body, fname)
        return True

    if parts == ["api", "market", "freshness-digest", "export"]:
        if handler._reject_if_unauthenticated():
            return True
        import market_stats

        qs = _qs(parsed)
        scope = _scope(qs)
        try:
            loader = load_data or market_stats.load_market_data
            snap = market_stats.cached_snapshot(scope, loader, force=_wants_refresh(handler, qs))
            digest = (snap.get("panels") or {}).get("freshness_digest") or {}
            body = market_stats.freshness_digest_export_csv(digest, scope=snap.get("scope") or scope)
        except Exception as exc:  # noqa: BLE001
            handler._send_json({"ok": False, "error": f"{type(exc).__name__}: {str(exc)[:160]}"}, 503)
            return True
        fname = f"market_freshness_digest_{scope}.csv"
        _send_csv(handler, body, fname)
        return True

    if parts == ["api", "market", "ghost-jobs", "export"]:
        if handler._reject_if_unauthenticated() or _reject_guest_job_rows(
            handler, action="export ghost-job rows"
        ):
            return True
        import market_stats

        qs = _qs(parsed)
        scope = _scope(qs)
        try:
            loader = load_data or market_stats.load_market_data
            snap = market_stats.cached_snapshot(scope, loader, force=_wants_refresh(handler, qs))
            ghost = (snap.get("panels") or {}).get("ghost_jobs") or {}
            body = market_stats.ghost_jobs_export_csv(ghost, scope=snap.get("scope") or scope)
        except Exception as exc:  # noqa: BLE001
            handler._send_json({"ok": False, "error": f"{type(exc).__name__}: {str(exc)[:160]}"}, 503)
            return True
        fname = f"market_ghost_jobs_{scope}.csv"
        _send_csv(handler, body, fname)
        return True

    _PANEL_CSV = {
        ("api", "market", "seniority", "export"): (
            "seniority_mix",
            "seniority_export_csv",
            "market_seniority",
        ),
        ("api", "market", "visa-keywords", "export"): (
            "visa_title_keywords",
            "visa_title_keywords_export_csv",
            "market_visa_keywords",
        ),
        ("api", "market", "stale-jobs", "export"): (
            "stale_jobs",
            "stale_jobs_export_csv",
            "market_stale_jobs",
        ),
        ("api", "market", "skills", "export"): (
            "skills",
            "skills_export_csv",
            "market_skills",
        ),
        ("api", "market", "salary-insights", "export"): (
            "salary_insights",
            "salary_insights_export_csv",
            "market_salary_insights",
        ),
        ("api", "market", "remote-by-metro", "export"): (
            "remote_by_metro",
            "remote_by_metro_export_csv",
            "market_remote_by_metro",
        ),
        ("api", "market", "source-yield", "export"): (
            "source_yield",
            "source_yield_export_csv",
            "market_source_yield",
        ),
        ("api", "market", "apply-ease", "export"): (
            "apply_ease",
            "apply_ease_export_csv",
            "market_apply_ease",
        ),
        ("api", "market", "title-ngrams", "export"): (
            "title_ngrams",
            "title_ngrams_export_csv",
            "market_title_ngrams",
        ),
        ("api", "market", "title-verbs", "export"): (
            "title_verbs",
            "title_verbs_export_csv",
            "market_title_verbs",
        ),
        ("api", "market", "weekday-heat", "export"): (
            "posting_weekday_heat",
            "posting_weekday_heat_export_csv",
            "market_weekday_heat",
        ),
        ("api", "market", "employer-concentration", "export"): (
            "employer_concentration",
            "employer_concentration_export_csv",
            "market_employer_concentration",
        ),
        ("api", "market", "title-density", "export"): (
            "title_keyword_density",
            "title_keyword_density_export_csv",
            "market_title_density",
        ),
        ("api", "market", "sponsorship-stance", "export"): (
            "sponsorship_stance",
            "sponsorship_stance_export_csv",
            "market_sponsorship_stance",
        ),
        ("api", "market", "hour-heat", "export"): (
            "posting_hour_heat",
            "posting_hour_heat_export_csv",
            "market_hour_heat",
        ),
        ("api", "market", "weekend-share", "export"): (
            "weekend_share",
            "weekend_share_export_csv",
            "market_weekend_share",
        ),
        ("api", "market", "source-concentration", "export"): (
            "source_concentration",
            "source_concentration_export_csv",
            "market_source_concentration",
        ),
        ("api", "market", "ats-concentration", "export"): (
            "ats_concentration",
            "ats_concentration_export_csv",
            "market_ats_concentration",
        ),
        ("api", "market", "employer-hhi-by-family", "export"): (
            "employer_hhi_by_family",
            "employer_hhi_by_family_export_csv",
            "market_employer_hhi_by_family",
        ),
        ("api", "market", "pay-by-seniority", "export"): (
            "pay_by_seniority",
            "pay_by_seniority_export_csv",
            "market_pay_by_seniority",
        ),
        ("api", "market", "remote-share-wow", "export"): (
            "remote_share_wow",
            "remote_share_wow_export_csv",
            "market_remote_share_wow",
        ),
        ("api", "market", "title-nouns", "export"): (
            "title_nouns",
            "title_nouns_export_csv",
            "market_title_nouns",
        ),
        ("api", "market", "title-verbs-by-family", "export"): (
            "title_verbs_by_family",
            "title_verbs_by_family_export_csv",
            "market_title_verbs_by_family",
        ),
    }
    panel_csv = _PANEL_CSV.get(tuple(parts))
    if panel_csv is not None:
        if handler._reject_if_unauthenticated():
            return True
        # stale-jobs CSV includes per-listing rows (id, company, title).
        if tuple(parts) == ("api", "market", "stale-jobs", "export") and _reject_guest_job_rows(
            handler, action="export stale job rows"
        ):
            return True
        import market_stats

        block_key, writer_name, fname_prefix = panel_csv
        qs = _qs(parsed)
        scope = _scope(qs)
        try:
            loader = load_data or market_stats.load_market_data
            snap = market_stats.cached_snapshot(scope, loader, force=_wants_refresh(handler, qs))
            if block_key == "skills":
                block_data = snap.get("skills") or {}
            else:
                block_data = (snap.get("panels") or {}).get(block_key) or {}
            writer = getattr(market_stats, writer_name)
            body = writer(block_data, scope=snap.get("scope") or scope)
        except Exception as exc:  # noqa: BLE001
            handler._send_json({"ok": False, "error": f"{type(exc).__name__}: {str(exc)[:160]}"}, 503)
            return True
        fname = f"{fname_prefix}_{scope}.csv"
        _send_csv(handler, body, fname)
        return True

    if len(parts) == 3 and parts[:2] == ["market", "assets"]:
        ctype = _ASSETS.get(parts[2])
        path = static_dir / parts[2] if ctype else None
        if ctype and path is not None and path.is_file():
            handler._send_file(path, ctype)
        else:
            handler._send_json({"error": "not found"}, 404)
        return True

    if parts == ["api", "market", "explore", "presets"]:
        return try_handle_presets_get(handler)

    if parts == ["api", "market", "explore"] or parts == ["api", "market", "export.csv"]:
        if handler._reject_if_unauthenticated():
            return True
        qs = _qs(parsed)
        is_csv = parts[-1] == "export.csv"
        if is_csv:
            kind = (qs.get("kind") or ["snapshot"])[0].strip().lower()
            if _truthy(qs, "jobs"):
                kind = "jobs"
            if kind == "intel":
                if handler._reject_if_guest(action="export intel snapshot"):
                    return True
                import market_facets
                import market_intel

                payload = market_intel.cached_payload(force=_wants_refresh(handler, qs))
                if not payload.get("ok"):
                    handler._send_json(payload, 503)
                    return True
                _send_csv(handler, market_facets.intel_snapshot_csv(payload), "market-intel-snapshot.csv")
                return True
            if kind not in ("snapshot", "jobs"):
                handler._send_json({"ok": False, "error": "kind must be snapshot, jobs, or intel"}, 400)
                return True
            if kind == "jobs" and _reject_guest_job_rows(handler, action="export job rows"):
                return True
        got = _explore_inputs(handler, qs, load_data)
        if got is None:
            return True
        snap, pool, memo, flt = got
        import market_facets

        try:
            if not is_csv:
                res = market_facets.cached_explore(
                    pool, memo, flt, scope=snap["scope"], generated_at=snap["generated_at"]
                )
                handler._send_json({**res, "stale": bool(snap.get("stale")), "rows_in_scope": snap["rows_in_scope"],
                                    "compute_ms": snap.get("compute_ms")})
            elif kind == "jobs":
                _send_csv(handler, market_facets.jobs_csv(pool, flt), f"market_jobs_{snap['scope']}.csv")
            else:
                res = market_facets.cached_explore(
                    pool, memo, flt, scope=snap["scope"], generated_at=snap["generated_at"]
                )
                _send_csv(handler, market_facets.snapshot_csv(res), f"market_snapshot_{snap['scope']}.csv")
        except Exception as exc:  # noqa: BLE001
            handler._send_json({"ok": False, "error": f"{type(exc).__name__}: {str(exc)[:160]}"}, 503)
        return True

    key = tuple(parts)
    if key in _SLICES:
        if handler._reject_if_unauthenticated():
            return True
        import market_stats

        qs = _qs(parsed)
        scope = _scope(qs)
        try:
            loader = load_data or market_stats.load_market_data
            snap = market_stats.cached_snapshot(scope, loader, force=_wants_refresh(handler, qs))
        except Exception as exc:  # noqa: BLE001 - never 500 with a traceback
            handler._send_json({"ok": False, "error": f"{type(exc).__name__}: {str(exc)[:160]}"}, 503)
            return True
        block = _SLICES[key]
        if block is None:
            handler._send_json(snap)
        else:
            block_data = snap[block] if block in snap else (snap.get("panels") or {}).get(block)
            if block_data is None:
                handler._send_json({"ok": False, "error": f"unknown block {block}"}, 404)
                return True
            handler._send_json(
                {
                    "ok": True,
                    "scope": snap["scope"],
                    "generated_at": snap["generated_at"],
                    "rows_in_scope": snap["rows_in_scope"],
                    "stale": bool(snap.get("stale")),
                    block: block_data,
                }
            )
        return True

    if parts == ["api", "market", "news"]:
        if handler._reject_if_unauthenticated():
            return True
        import market_news

        qs = _qs(parsed)
        try:
            handler._send_json(market_news.cached_payload(force=_wants_refresh(handler, qs)))
        except Exception as exc:  # noqa: BLE001 - news is optional; fail soft
            handler._send_json(
                {"ok": True, "enabled": market_news.enabled(), "items": [], "feeds": [], "degraded": True,
                 "error": f"{type(exc).__name__}: {str(exc)[:120]}",
                 "signals": {"n_headlines": 0, "themes": [], "skills_mentioned": []}}
            )
        return True

    return False

def _presets_public(store: dict[str, Any]) -> dict[str, Any]:
    import market_explore_presets as mep

    return {**store, "ok": True, "source": "owner", "local_storage_key": "jh.market_explore_presets.v1"}


def try_handle_presets_get(handler: Any) -> bool:
    if handler._reject_if_unauthenticated():
        return True
    import market_explore_presets as mep

    store = mep.load_presets()
    handler._send_json(_presets_public(store))
    return True


def try_handle_presets_put(handler: Any, payload: dict | None) -> bool:
    if handler._reject_if_not_owner("save market explore presets"):
        return True
    import market_explore_presets as mep

    if not isinstance(payload, dict):
        handler._send_json({"ok": False, "error": "expected JSON object"}, 400)
        return True
    try:
        saved = mep.save_presets(payload)
    except ValueError as exc:
        handler._send_json({"ok": False, "error": str(exc)[:160]}, 400)
        return True
    handler._send_json(_presets_public(saved))
    return True


def try_handle_post(handler: Any, parts: list[str], payload: dict | None) -> bool:
    if parts == ["api", "market", "explore", "presets"]:
        return try_handle_presets_put(handler, payload)
    return False
