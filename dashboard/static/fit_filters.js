/* Personal-fit list filters. Former hard prunes. Empty means show the job. */
(function (root) {
  "use strict";

  var NON_FT = {
    parttime: 1,
    temporary: 1,
    temp: 1,
    intern: 1,
    internship: 1,
    freelance: 1,
    volunteer: 1,
    seasonal: 1,
  };

  function normCo(value) {
    return String(value || "").trim().toLowerCase().replace(/\s+/g, " ");
  }

  function yoeFloor(job) {
    if (!job) return null;
    var raw = job.min_yoe;
    if (raw == null || raw === "") raw = job.min_yoe_fallback;
    var n = Number(raw);
    return isFinite(n) ? n : null;
  }

  function nonFt(job) {
    var jt = String((job && job.job_type) || "").toLowerCase().replace(/[^a-z]/g, "");
    return !!NON_FT[jt];
  }

  function managementTitle(title) {
    if (typeof isExcludedTitle === "function") return isExcludedTitle(title);
    if (typeof SENIORITY_EXCLUDE_RE !== "undefined") {
      var text = String(title || "");
      if (typeof OFFICE_OF_CXO_RE !== "undefined") text = text.replace(OFFICE_OF_CXO_RE, " ");
      return SENIORITY_EXCLUDE_RE.test(text);
    }
    return false;
  }

  function flagOn(spec, key) {
    if (!spec) return false;
    var v = spec[key];
    return v === true || v === 1 || v === "1" || v === "true" || v === "on";
  }

  function hiddenByFit(job, spec) {
    if (!job || !spec) return false;
    if (flagOn(spec, "hide_clearance") && job.clearance) return true;
    if (flagOn(spec, "hide_yoe6")) {
      var y = yoeFloor(job);
      if (y != null && y >= 6) return true;
    }
    if (flagOn(spec, "hide_citizenship") && job.us_person) return true;
    if (flagOn(spec, "hide_management") && managementTitle(job.title)) return true;
    if (flagOn(spec, "hide_non_us")) {
      var region = String(job.region || "").trim().toLowerCase();
      if (region && region !== "us") return true;
    }
    if (flagOn(spec, "hide_non_ft") && nonFt(job)) return true;
    if (flagOn(spec, "hide_applied_co") && spec.appliedCompanies) {
      var key = normCo(job.company);
      if (key && spec.appliedCompanies[key]) return true;
    }
    return false;
  }

  root.FitFilters = {
    hiddenByFit: hiddenByFit,
    normCo: normCo,
    yoeFloor: yoeFloor,
    flagOn: flagOn,
  };
})(typeof window !== "undefined" ? window : globalThis);
