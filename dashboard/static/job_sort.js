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

  /** Newest pull/seen first (`created_at` / discovered / first_seen); missing last. */
  function compareByPulled(a, b) {
    const at = jobPulledInstant(a).time;
    const bt = jobPulledInstant(b).time;
    if (at == null || bt == null) {
      if (at !== bt) return at == null ? 1 : -1;
    } else if (at !== bt) {
      return bt - at;
    }
    return compareByPosted(a, b);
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

  /** Absolute wall time: `09/01/26 1:30 PM` or date-only `08/30/26`. */
  function formatAbsoluteTimestamp(raw) {
    const s = String(raw == null ? "" : raw).trim();
    if (!s) return "";
    const pad = (n) => String(n).padStart(2, "0");
    const mdY = (d) => {
      const yy = String(d.getFullYear()).slice(-2);
      return `${pad(d.getMonth() + 1)}/${pad(d.getDate())}/${yy}`;
    };
    if (isDateOnlyStamp(s)) {
      const t = parsePostedInstant(s);
      if (Number.isNaN(t)) return "";
      return mdY(new Date(t));
    }
    const t = parsePostedInstant(s);
    if (Number.isNaN(t)) return "";
    const d = new Date(t);
    let h = d.getHours();
    const ampm = h >= 12 ? "PM" : "AM";
    h = h % 12;
    if (h === 0) h = 12;
    return `${mdY(d)} ${h}:${pad(d.getMinutes())} ${ampm}`;
  }

  function englishUnit(n, singular) {
    const v = Math.max(0, Number(n) || 0);
    return v === 1 ? `1 ${singular}` : `${v} ${singular}s`;
  }

  /**
   * @deprecated Legacy English age (kept for tests only). UI list + dossier
   * use compactRelativeAge — never wire this into user-visible paint paths.
   */
  function englishRelativeAge(fromMs, opts) {
    if (fromMs == null || Number.isNaN(fromMs)) return "";
    const o = opts || {};
    const refMs = o.now == null ? Date.now() : o.now;
    if (o.dateOnly) {
      const posted = new Date(fromMs);
      const ref = new Date(refMs);
      const start = Date.UTC(posted.getFullYear(), posted.getMonth(), posted.getDate());
      const end = Date.UTC(ref.getFullYear(), ref.getMonth(), ref.getDate());
      const days = Math.max(0, Math.round((end - start) / 86400000));
      const weeks = Math.floor(days / 7);
      const remD = days % 7;
      if (weeks > 0) {
        return remD
          ? `${englishUnit(weeks, "week")} ${englishUnit(remD, "day")}`
          : englishUnit(weeks, "week");
      }
      return englishUnit(days, "day");
    }
    const secs = Math.max(0, Math.floor((refMs - fromMs) / 1000));
    const weeks = Math.floor(secs / 604800);
    let rem = secs % 604800;
    const days = Math.floor(rem / 86400);
    rem %= 86400;
    const hours = Math.floor(rem / 3600);
    rem %= 3600;
    const mins = Math.floor(rem / 60);
    const s = rem % 60;
    const parts = [];
    if (weeks) parts.push(englishUnit(weeks, "week"));
    if (days) parts.push(englishUnit(days, "day"));
    if (hours) parts.push(englishUnit(hours, "hour"));
    if (mins) parts.push(englishUnit(mins, "minute"));
    if (s || !parts.length) parts.push(englishUnit(s, "second"));
    return parts.join(" ");
  }

  /** True when English age is a useless zero crumb (`0 seconds` / `0 days`). */
  function isZeroEnglishAge(rel) {
    return !rel || /^0 (second|day)s?$/.test(String(rel));
  }

  /**
   * Spaced unit crumbs for all user-visible ages (sidebar + dossier):
   * `41m`, `5h 12m`, `1d 10m`, `1w 2d 3h`. Weeks/days/hours/minutes only —
   * never seconds (poll-rate granularity makes seconds misleading). Omit
   * leading zero units; omit trailing zero minutes when a larger unit is
   * present. Date-only: weeks+days (`2d`, `1w 2d`) — never invent h/m.
   * Sub-minute (or clock-skew clamp) → `<1m`, never bare `0m`. Date-only
   * same calendar day still returns `0d` (callers may suppress).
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
      const weeks = Math.floor(days / 7);
      const remD = days % 7;
      if (weeks > 0) {
        return remD ? `${weeks}w ${remD}d` : `${weeks}w`;
      }
      return days + "d";
    }
    const mins = Math.max(0, Math.floor((refMs - fromMs) / 60000));
    if (mins === 0) return "<1m";
    const weeks = Math.floor(mins / (7 * 24 * 60));
    let rem = mins % (7 * 24 * 60);
    const days = Math.floor(rem / (24 * 60));
    rem %= 24 * 60;
    const hours = Math.floor(rem / 60);
    const remM = rem % 60;
    const parts = [];
    if (weeks) parts.push(weeks + "w");
    if (days) parts.push(days + "d");
    if (hours) parts.push(hours + "h");
    if (remM || !parts.length) parts.push(remM + "m");
    return parts.join(" ");
  }

  /** True when compact age is a useless zero crumb (`0m` / `0d`). */
  function isZeroCompactAge(rel) {
    return !rel || /^0[md]$/.test(String(rel));
  }

  /** @deprecated alias — prefer compactRelativeAge. */
  function detailedRelativeAge(fromMs, opts) {
    return compactRelativeAge(fromMs, opts);
  }

  /** First-seen / ingest instant: created_at, else discovered_at / first_seen.
   *  Date-only stamps are rejected (no honest hour/minute) so sort + crumb agree. */
  function jobPulledInstant(job) {
    if (!job) return { time: null, iso: null };
    const raw = job.created_at || job.discovered_at || job.first_seen || "";
    const s = String(raw).trim();
    if (!s || isDateOnlyStamp(s)) return { time: null, iso: null };
    const t = Date.parse(s);
    if (Number.isNaN(t)) return { time: null, iso: null };
    return { time: t, iso: s };
  }

  /**
   * Parts for dossier stamps: absolute + compact relative (no zero crumbs).
   * `{ abs, rel, relSuffix, tilde }` — empty abs when unknown.
   * Example rel: `41m`, `1d 10m`, `5h 12m` (no "ago", no seconds).
   */
  function jobPulledDisplayParts(job, now) {
    const { time, iso } = jobPulledInstant(job);
    if (time == null) return { abs: "", rel: "", relSuffix: "", tilde: "" };
    const abs = formatAbsoluteTimestamp(iso);
    if (!abs) return { abs: "", rel: "", relSuffix: "", tilde: "" };
    const raw = compactRelativeAge(time, { dateOnly: false, now });
    const rel = isZeroCompactAge(raw) ? "" : raw;
    return { abs, rel, relSuffix: "", tilde: "" };
  }

  function jobPostedDisplayParts(job, now) {
    const { time, iso, approx } = jobPostedDisplay(job);
    if (time == null || !iso) {
      return { abs: "", rel: "", relSuffix: "", tilde: "" };
    }
    const dateOnly = isDateOnlyStamp(iso);
    const abs = formatAbsoluteTimestamp(iso);
    if (!abs) return { abs: "", rel: "", relSuffix: "", tilde: "" };
    const raw = compactRelativeAge(time, { dateOnly, now });
    const rel = isZeroCompactAge(raw) ? "" : raw;
    const tilde = approx || isPostedApprox(job) ? "~" : "";
    return { abs, rel, relSuffix: "", tilde };
  }

  /** `Pulled 2026-09-01 06:15 · 2h 14m` (empty when unknown). */
  function jobPulledDisplayLine(job, now) {
    const { abs, rel } = jobPulledDisplayParts(job, now);
    if (!abs) return "";
    return rel ? `Pulled ${abs} · ${rel}` : `Pulled ${abs}`;
  }

  /**
   * `Posted 2026-08-30 14:02 · 2d 3h 5m` or date-only `Posted 2026-08-30 · 2d`.
   * Approximate → leading `~` on absolute. Same-day date-only omits relative
   * (`0d` suppressed). Empty when unknown.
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

  /** Posted crumb for list trailing age (`2d`, `~2d`, timed `5h 12m` / `<1m`). */
  function jobListPostedAgeLabel(job, now) {
    const { time, iso, approx } = jobPostedDisplay(job);
    if (time == null || !iso) return "";
    const dateOnly = isDateOnlyStamp(iso);
    const rel = compactRelativeAge(time, { dateOnly, now });
    if (!rel) return "";
    const tilde = approx || isPostedApprox(job) ? "~" : "";
    return `${tilde}${rel}`;
  }

  /** Pull/seen crumb (`28m`, `<1m`); skips date-only pull stamps. */
  function jobListPulledAgeLabel(job, now) {
    const pulled = jobPulledInstant(job);
    if (pulled.time == null || !pulled.iso || isDateOnlyStamp(pulled.iso)) return "";
    return compactRelativeAge(pulled.time, { dateOnly: false, now }) || "";
  }

  /**
   * Sidebar trailing age — PRODUCT LOCK (do not regress):
   * Always prefer timed pull/seen (`created_at` / discovered / first_seen) over
   * posted. Date-only posted alone yields `0d` for "today" — wrong UX whenever
   * a pull clock exists. `opts.sortKey` is ignored for the crumb (list may
   * still sort by Posted; crumb stays pull). Falls back to posted only when
   * pull is missing/date-only. Approx posted → leading `~`. No "ago" / no
   * seconds. Undated → empty. Never bare `0m`.
   */
  function jobListTrailingAgeLabel(job, now, opts) {
    void opts; // sortKey deliberately unused — crumb locked to pull-first
    const pulled = jobListPulledAgeLabel(job, now);
    if (pulled) return pulled;
    return jobListPostedAgeLabel(job, now);
  }

  const api = {
    parsePostedInstant,
    jobPostedDisplay,
    isPostedApprox,
    datePostedTime,
    datePostedSortKey,
    jobRecencyTime,
    compareByPosted,
    compareByPulled,
    postedAgeDays,
    postedAgeLabel,
    isDateOnlyStamp,
    formatAbsoluteTimestamp,
    englishUnit,
    englishRelativeAge,
    isZeroEnglishAge,
    compactRelativeAge,
    isZeroCompactAge,
    detailedRelativeAge,
    jobPulledInstant,
    jobPulledDisplayParts,
    jobPostedDisplayParts,
    jobPulledDisplayLine,
    jobPostedDisplayLine,
    jobListDateLines,
    jobListPostedAgeLabel,
    jobListPulledAgeLabel,
    jobListTrailingAgeLabel,
  };
  if (typeof module === "object" && module.exports) module.exports = api;
  else Object.assign(root, api);
})(typeof globalThis !== "undefined" ? globalThis : this);
