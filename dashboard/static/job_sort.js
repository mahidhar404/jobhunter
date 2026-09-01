/* Posted-date sorting shared by the ops UI (app.js). Classic UI is frozen (UI-033).
   Loaded as a plain script in the browser (globals) and required in node tests.

   This file is also the single source of truth for what a job's *displayed*
   posted date is. Sorting on one value while the row renders another is what
   made the Posted sort look broken when sort and label used different fields.
   Any posted-date label must come from jobPostedDisplay() so the two can't
   drift apart again.

   Honesty rule: only real listing dates count — ``date_posted`` (exact) or
   ``date_posted_fallback`` (relative / discovery-day → "~"). Never invent a
   posted date from ``created_at`` at display time. Undated → null / "—".

   ``~`` marks uncertainty: any ``date_posted_fallback``, or
   ``date_posted_source`` of ``discovered_at`` (even if a stale client only
   has the fallback day). Exact source ``date_posted`` never gets ``~``. */
(function (root) {
  /** True when the resolved day is approximate (show "~" in age / Posted). */
  function isPostedApprox(job) {
    if (!job) return false;
    if (job.date_posted != null && job.date_posted !== "") return false;
    if (job.date_posted_fallback != null && job.date_posted_fallback !== "") return true;
    return String(job.date_posted_source || "") === "discovered_at";
  }

  /** Parse a posted stamp to epoch ms. YYYY-MM-DDalone = local midnight so
   *  "posted today" stays 0d through the evening (UTC midnight would flip to 1d). */
  function parsePostedInstant(raw) {
    const s = String(raw == null ? "" : raw).trim();
    if (!s) return NaN;
    const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(s);
    if (m) return new Date(+m[1], +m[2] - 1, +m[3]).getTime();
    const t = Date.parse(s);
    return Number.isNaN(t) ? NaN : t;
  }

  /** Resolved posted date: { time, iso, approx }; time is null when unknown.
   *  date_posted is the exact date from the source; date_posted_fallback is
   *  derived (relative "Posted N Days Ago", discovery day, etc.) → "~". */
  function jobPostedDisplay(job) {
    const exact = job && job.date_posted;
    if (exact != null && exact !== "") {
      const t = parsePostedInstant(exact);
      if (!Number.isNaN(t)) return { time: t, iso: exact, approx: false };
    }
    const fb = job && job.date_posted_fallback;
    if (fb != null && fb !== "") {
      const t = parsePostedInstant(fb);
      if (!Number.isNaN(t)) return { time: t, iso: fb, approx: true };
    }
    return { time: null, iso: null, approx: false };
  }

  /** Epoch ms for a usable posted date, or null when absent/unparseable. */
  function datePostedTime(job) {
    return jobPostedDisplay(job).time;
  }

  /** Sort key for legacy callers: missing dates rank below every real date. */
  function datePostedSortKey(job) {
    const t = datePostedTime(job);
    return t == null ? -Infinity : t;
  }

  /** Fallback recency used only to break ties between equal posted dates. */
  function jobRecencyTime(job) {
    if (!job) return 0;
    const t = Date.parse(job.updated_at || job.created_at || "");
    return Number.isNaN(t) ? 0 : t;
  }

  /** Newest posted first; unknown posted dates always last; stable tie-breaks. */
  function compareByPosted(a, b) {
    const at = datePostedTime(a);
    const bt = datePostedTime(b);
    if (at == null || bt == null) {
      if (at !== bt) return at == null ? 1 : -1;
    } else if (at !== bt) {
      return bt - at;
    }
    const ar = jobRecencyTime(a);
    const br = jobRecencyTime(b);
    if (ar !== br) return br - ar;
    const title = String((a && a.title) || "").localeCompare(String((b && b.title) || ""));
    if (title !== 0) return title;
    return String((a && a.id) || "").localeCompare(String((b && b.id) || ""));
  }

  /** Whole calendar days since the posted date (local), or null when unknown.
   *  Uses local Y-M-D for both sides so date-only stamps and evening local
   *  time don't report "1d" for a posting still dated today. */
  function postedAgeDays(job, now) {
    const { time } = jobPostedDisplay(job);
    if (time == null) return null;
    const refMs = now == null ? Date.now() : now;
    const posted = new Date(time);
    const ref = new Date(refMs);
    const start = Date.UTC(posted.getFullYear(), posted.getMonth(), posted.getDate());
    const end = Date.UTC(ref.getFullYear(), ref.getMonth(), ref.getDate());
    return Math.max(0, Math.round((end - start) / 86400000));
  }

  /** Age column text: "3d", "~3d" for a derived date, "—" when unknown. */
  function postedAgeLabel(job, now) {
    const days = postedAgeDays(job, now);
    if (days == null) return "—";
    const approx = jobPostedDisplay(job).approx || isPostedApprox(job);
    return (approx ? "~" : "") + days + "d";
  }

  /** True when the stamp is calendar-day only (no honest hour/minute). */
  function isDateOnlyStamp(raw) {
    return /^\d{4}-\d{2}-\d{2}$/.test(String(raw == null ? "" : raw).trim());
  }

  /** Absolute wall time: `2026-09-01 06:15` or date-only `2026-08-30`. */
  function formatAbsoluteTimestamp(raw) {
    const s = String(raw == null ? "" : raw).trim();
    if (!s) return "";
    if (isDateOnlyStamp(s)) return s;
    const t = parsePostedInstant(s);
    if (Number.isNaN(t)) return "";
    const d = new Date(t);
    const pad = (n) => String(n).padStart(2, "0");
    return (
      `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`
      + ` ${pad(d.getHours())}:${pad(d.getMinutes())}`
    );
  }

  /**
   * Compact relative age. With time: `45m`, `5h12m`, `2d3h5m`.
   * Date-only: calendar days only (`2d`) — never invent hours/minutes.
   * Returns "" for zero/noise crumbs (`0d`, `0m`) so callers can omit the suffix.
   */
  function compactRelativeAge(fromMs, opts) {
    if (fromMs == null || Number.isNaN(fromMs)) return "";
    const o = opts || {};
    const refMs = o.now == null ? Date.now() : o.now;
    if (o.dateOnly) {
      const posted = new Date(fromMs);
      const ref = new Date(refMs);
      const start = Date.UTC(posted.getFullYear(), posted.getMonth(), posted.getDate());
      const end = Date.UTC(ref.getFullYear(), ref.getMonth(), ref.getDate());
      const days = Math.max(0, Math.round((end - start) / 86400000));
      return days > 0 ? days + "d" : "";
    }
    const mins = Math.max(0, Math.floor((refMs - fromMs) / 60000));
    if (mins < 60) return mins > 0 ? mins + "m" : "";
    const hours = Math.floor(mins / 60);
    const remM = mins % 60;
    if (hours < 24) return remM ? `${hours}h${remM}m` : `${hours}h`;
    const days = Math.floor(hours / 24);
    const remH = hours % 24;
    let out = days + "d";
    if (remH) out += remH + "h";
    if (remM) out += remM + "m";
    return out;
  }

  /** First-seen / ingest instant: created_at, else discovered_at / first_seen. */
  function jobPulledInstant(job) {
    if (!job) return { time: null, iso: null };
    const raw = job.created_at || job.discovered_at || job.first_seen || "";
    const s = String(raw).trim();
    if (!s) return { time: null, iso: null };
    const t = Date.parse(s);
    if (Number.isNaN(t)) return { time: null, iso: null };
    return { time: t, iso: s };
  }

  /**
   * Parts for dossier stamps: absolute + optional relative (no zero crumbs).
   * `{ abs, rel, relSuffix, tilde }` — empty abs when unknown.
   */
  function jobPulledDisplayParts(job, now) {
    const { time, iso } = jobPulledInstant(job);
    if (time == null) return { abs: "", rel: "", relSuffix: " ago", tilde: "" };
    const abs = formatAbsoluteTimestamp(iso);
    if (!abs) return { abs: "", rel: "", relSuffix: " ago", tilde: "" };
    const rel = compactRelativeAge(time, { dateOnly: false, now });
    return { abs, rel, relSuffix: " ago", tilde: "" };
  }

  function jobPostedDisplayParts(job, now) {
    const { time, iso, approx } = jobPostedDisplay(job);
    if (time == null || !iso) {
      return { abs: "", rel: "", relSuffix: "", tilde: "" };
    }
    const dateOnly = isDateOnlyStamp(iso);
    const abs = formatAbsoluteTimestamp(iso);
    if (!abs) return { abs: "", rel: "", relSuffix: "", tilde: "" };
    const rel = compactRelativeAge(time, { dateOnly, now });
    const tilde = approx || isPostedApprox(job) ? "~" : "";
    return { abs, rel, relSuffix: "", tilde };
  }

  /** `Pulled 2026-09-01 06:15 · 2h14m ago` (empty when unknown). */
  function jobPulledDisplayLine(job, now) {
    const { abs, rel, relSuffix } = jobPulledDisplayParts(job, now);
    if (!abs) return "";
    return rel ? `Pulled ${abs} · ${rel}${relSuffix}` : `Pulled ${abs}`;
  }

  /**
   * `Posted 2026-08-30 14:02 · 2d3h5m` or date-only `Posted 2026-08-30 · 2d`.
   * Approximate source dates get a leading `~` on the absolute day/time.
   * Same-day date-only omits relative (`0d` suppressed). Empty when unknown.
   */
  function jobPostedDisplayLine(job, now) {
    const { abs, rel, tilde } = jobPostedDisplayParts(job, now);
    if (!abs) return "";
    return rel ? `Posted ${tilde}${abs} · ${rel}` : `Posted ${tilde}${abs}`;
  }

  /**
   * Dossier / profile date lines (not list cards). Live relative from ISO;
   * falls back to server-precomputed pulled_at_display / posted_at_display.
   */
  function jobListDateLines(job, now) {
    let posted = jobPostedDisplayLine(job, now);
    let pulled = jobPulledDisplayLine(job, now);
    if (!posted && job && job.posted_at_display) {
      posted = String(job.posted_at_display);
    }
    if (!pulled && job && job.pulled_at_display) {
      pulled = String(job.pulled_at_display);
    }
    return { posted, pulled };
  }

  const api = {
    parsePostedInstant,
    jobPostedDisplay,
    isPostedApprox,
    datePostedTime,
    datePostedSortKey,
    jobRecencyTime,
    compareByPosted,
    postedAgeDays,
    postedAgeLabel,
    isDateOnlyStamp,
    formatAbsoluteTimestamp,
    compactRelativeAge,
    jobPulledInstant,
    jobPulledDisplayParts,
    jobPostedDisplayParts,
    jobPulledDisplayLine,
    jobPostedDisplayLine,
    jobListDateLines,
  };
  if (typeof module === "object" && module.exports) module.exports = api;
  else Object.assign(root, api);
})(typeof globalThis !== "undefined" ? globalThis : this);
