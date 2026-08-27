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
  };
  if (typeof module === "object" && module.exports) module.exports = api;
  else Object.assign(root, api);
})(typeof globalThis !== "undefined" ? globalThis : this);
