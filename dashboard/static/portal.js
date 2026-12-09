/* Job Hunter User Portal client.
 * Boot paints PAGE_SIZE Open rows from /api/u/jobs first; full /api/u/catalog
 * loads only when search/filter/map/load-more needs it (or idle prefetch).
 * Heavy scripts (jd_format, skills, map, extras) load on first use.
 */
(function () {
  "use strict";

  var PAGE_SIZE = 80;
  var ROW_EST_PX = 97;
  var VIRT_OVERSCAN = 10;
  var LIVE_SYNC_MS = 60000;
  var LIVE_SYNC_MAX_MS = 300000;
  // /api/u/stamp serves the old revision while the server rebuilds the catalog, so the first poll
  // after the tab returns can look unchanged. Recheck soon instead of waiting an idle interval.
  var LIVE_RETURN_RECHECK_MS = [2000, 6000];
  var CATALOG_IDLE_PREFETCH_MS = 4000;
  // Stored "stuck" rows stay in user_portal.db. The portal does not offer Stuck;
  // those rows are counted and listed with In Progress.
  var STATUS_LABELS = {
    open: "Open",
    in_progress: "In Progress",
    applied: "Applied",
  };

  var state = {
    mode: "signin", // signin | signup
    user: null,
    catalog: [],
    catalogPartial: false, // true while showing /api/u/jobs first page only
    serverCounts: null, // queue counts from /api/u/jobs while catalogPartial
    catalogEtag: null,
    catalogRev: null,
    statuses: {}, // { job_id: { status, updated_at } }
    stateEtag: null,
    liveStampEtag: null,
    meEtag: null,
    queue: "open",
    region: "",
    hideClearance: false,
    hideYoe6: false,
    hideCitizenship: false,
    hideManagement: false,
    hideNonUs: false,
    hideNonFt: false,
    hideAppliedCo: false,
    workMode: "",
    source: "",
    yoe: "",
    posted: "",
    salary: "",
    postedAccuracy: "",
    apply: "",
    flags: "",
    query: "",
    selectedId: null,
    visibleLimit: PAGE_SIZE,
    jdCache: {},
    jdHtmlCache: {},
    toastTimer: null,
    sameCoFor: null,
    sameCoPage: 1,
    jdCopyFlash: null,
    catalogFullWanted: false,
    catalogFetchGen: 0,
  };

  var filteredCacheKey = "";
  var filteredCacheVal = null;
  var baseFilterCacheKey = "";
  var baseFilterCacheVal = null;
  var rowHtmlCache = Object.create(null);
  // Measured row heights (job id -> px) so virtual spacers match real rows; reset when list width changes.
  var rowHeights = Object.create(null);
  var rowHeightsWidth = 0;
  var listHtmlWritten = "";
  var regionFilterKey = "";
  var catalogFlight = null;
  var listVirtOnly = false;
  var lazyScriptWait = {};
  var lazyCssWait = {};
  var jdToolsReady = null;
  var mapToolsReady = null;
  var extrasReady = null;
  var perf = (window.__jhPerf = window.__jhPerf || { marks: {}, measures: {} });
  function perfNow() {
    return typeof performance !== "undefined" && performance.now ? performance.now() : Date.now();
  }
  function perfMark(name) {
    perf.marks[name] = perfNow();
  }
  function perfMeasure(name, startMark) {
    var t0 = perf.marks[startMark];
    if (t0 == null) return null;
    var ms = Math.round((perfNow() - t0) * 100) / 100;
    perf.measures[name] = ms;
    return ms;
  }
  perfMark("boot_start");

  function $(id) {
    return document.getElementById(id);
  }

  function loadStylesheet(href) {
    if (lazyCssWait[href]) return lazyCssWait[href];
    lazyCssWait[href] = new Promise(function (resolve) {
      if (document.querySelector('link[data-portal-lazy="' + href + '"]')) {
        resolve();
        return;
      }
      var link = document.createElement("link");
      link.rel = "stylesheet";
      link.href = href;
      link.setAttribute("data-portal-lazy", href);
      link.onload = function () { resolve(); };
      link.onerror = function () { resolve(); };
      document.head.appendChild(link);
    });
    return lazyCssWait[href];
  }

  function loadScriptOnce(src) {
    if (lazyScriptWait[src]) return lazyScriptWait[src];
    lazyScriptWait[src] = new Promise(function (resolve, reject) {
      if (document.querySelector('script[data-portal-lazy="' + src + '"]')) {
        resolve();
        return;
      }
      var s = document.createElement("script");
      s.src = src;
      s.async = true;
      s.setAttribute("data-portal-lazy", src);
      s.onload = function () { resolve(); };
      s.onerror = function () { reject(new Error("lazy script " + src)); };
      document.head.appendChild(s);
    });
    return lazyScriptWait[src];
  }

  function ensureJdTools() {
    if (typeof formatJdHtml === "function" && typeof extractSkillGroups === "function") {
      return Promise.resolve();
    }
    if (jdToolsReady) return jdToolsReady;
    jdToolsReady = Promise.all([
      loadScriptOnce("/jd_format.js?v=jd-links-1"),
      loadScriptOnce("/skills_extract.js?v=skills-tags-6&sc=skill-caps-1"),
    ]).catch(function () { /* detail still shows plain text */ });
    return jdToolsReady;
  }

  function ensureMapTools() {
    if (window.JobsMap && window.JobsGeo) return Promise.resolve();
    if (mapToolsReady) return mapToolsReady;
    mapToolsReady = Promise.all([
      loadStylesheet("/vendor/leaflet/leaflet.css?v=1.9.4"),
      loadStylesheet("/vendor/leaflet.markercluster/MarkerCluster.css?v=1.5.3"),
      loadStylesheet("/jobs_map.css?v=jobs-map-17"),
    ])
      .then(function () {
        return loadScriptOnce("/vendor/leaflet/leaflet.js?v=1.9.4");
      })
      .then(function () {
        return loadScriptOnce("/vendor/leaflet.markercluster/leaflet.markercluster.js?v=1.5.3");
      })
      .then(function () {
        return loadScriptOnce("/jobs_geo.js?v=jobs-map-1");
      })
      .then(function () {
        return loadScriptOnce("/jobs_map.js?v=jobs-map-17");
      })
      .then(function () {
        if (window.JobsMap && JobsMap.bind) {
          JobsMap.bind({
            getJobs: function () {
              return computeFiltered().list;
            },
          });
        }
      });
    return mapToolsReady;
  }

  function ensureExtras() {
    if (window.PortalExtras) return Promise.resolve();
    if (extrasReady) return extrasReady;
    extrasReady = loadStylesheet("/portal_extras.css?v=new-since-1&edge=row-edge-1&glitch=glitch-1&feed=live-feed-1&nb=new-banner-1&bo=banner-overlay-1&pc=pill-close-1&hr=hide-removal-1&sg=show-green-1").then(function () {
      return loadScriptOnce("/portal_extras.js?v=new-since-1&glitch=glitch-1&feed=live-feed-1&ft=filters-tags-1&ct=country-tag-1&nb=new-banner-1&seen=seen-eye-1&loc=location-title-1&hr=hide-removal-1&pa=pills-audit-1&sc=skill-caps-1");
    });
    return extrasReady;
  }

  function esc(str) {
    return String(str == null ? "" : str)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  var JD_COPY_ICON_SVG = '<svg viewBox="0 0 16 16" aria-hidden="true" focusable="false"><path fill="currentColor" d="M5.5 1.5A1.5 1.5 0 0 0 4 3v8a1.5 1.5 0 0 0 1.5 1.5h6A1.5 1.5 0 0 0 13 11V5.31a1.5 1.5 0 0 0-.44-1.06l-2.31-2.31a1.5 1.5 0 0 0-1.06-.44H5.5zm0 1.25h3v2.13c0 .48.39.87.87.87h2.38V11a.25.25 0 0 1-.25.25h-6A.25.25 0 0 1 5.25 11V3a.25.25 0 0 1 .25-.25zM3 4.75a.625.625 0 0 0-.625.625V13A1.5 1.5 0 0 0 3.875 14.5H10a.625.625 0 0 0 0-1.25H3.875A.25.25 0 0 1 3.625 13V5.375A.625.625 0 0 0 3 4.75z"/></svg>';
  var JD_COPIED_ICON_SVG = '<svg viewBox="0 0 16 16" aria-hidden="true" focusable="false"><path fill="currentColor" d="M13.53 4.22a.75.75 0 0 1 0 1.06l-6.5 6.5a.75.75 0 0 1-1.06 0l-3-3a.75.75 0 1 1 1.06-1.06L6.5 10.19l5.97-5.97a.75.75 0 0 1 1.06 0z"/></svg>';
  var SEARCH_OPEN = "\uE002";
  var SEARCH_CLOSE = "\uE003";
  var parsedQueryCache = "";
  var parsedQueryValue = null;

  function parsedQuery() {
    var raw = String(state.query || "");
    if (parsedQueryValue && parsedQueryCache === raw) return parsedQueryValue;
    parsedQueryCache = raw;
    parsedQueryValue = parsePortalSearch(raw);
    return parsedQueryValue;
  }

  function searchNeedles(surface) {
    var parsed = parsedQuery();
    var out = (parsed.bare || []).slice();
    var fields = parsed.fields || {};
    var extra = [];
    if (surface === "company") extra = fields.company || [];
    else if (surface === "title") extra = fields.title || [];
    else if (surface === "location") extra = fields.location || [];
    else if (surface === "source") extra = fields.source || [];
    else if (surface === "tag") extra = fields.tag || [];
    else if (surface === "jd") extra = fields.jd || [];
    for (var i = 0; i < extra.length; i++) {
      if (out.indexOf(extra[i]) === -1) out.push(extra[i]);
    }
    return out;
  }

  function highlightPlain(text, surface) {
    var raw = String(text == null ? "" : text).replace(/[\uE000-\uE003]/g, "");
    if (!raw) return "";
    var needles = searchNeedles(surface);
    if (!needles.length) return esc(raw);
    var lower = raw.toLowerCase();
    var ranges = [];
    for (var n = 0; n < needles.length; n++) {
      var needle = String(needles[n] || "").toLowerCase();
      if (!needle) continue;
      var from = 0;
      while (from < lower.length) {
        var idx = lower.indexOf(needle, from);
        if (idx < 0) break;
        ranges.push([idx, idx + needle.length]);
        from = idx + needle.length;
      }
    }
    if (!ranges.length) return esc(raw);
    ranges.sort(function (a, b) { return a[0] - b[0] || a[1] - b[1]; });
    var merged = [ranges[0].slice()];
    for (var r = 1; r < ranges.length; r++) {
      var last = merged[merged.length - 1];
      if (ranges[r][0] <= last[1]) last[1] = Math.max(last[1], ranges[r][1]);
      else merged.push(ranges[r].slice());
    }
    var marked = raw;
    for (var m = merged.length - 1; m >= 0; m--) {
      var start = merged[m][0];
      var end = merged[m][1];
      marked = marked.slice(0, start) + SEARCH_OPEN + marked.slice(start, end) + SEARCH_CLOSE + marked.slice(end);
    }
    return esc(marked).split(SEARCH_OPEN).join('<mark class="search-hit">').split(SEARCH_CLOSE).join("</mark>");
  }

  function jdHtmlText(text, html) {
    if (html && typeof renderStoredJdHtml === "function") {
      var safe = renderStoredJdHtml(html);
      if (safe) return safe;
    }
    if (!text) return esc("No job description available.");
    if (typeof highlightJdPlain === "function") {
      return highlightJdPlain(text, { needles: searchNeedles("jd"), keywords: true });
    }
    if (typeof formatJdHtml === "function") return formatJdHtml(text);
    return esc(text);
  }

  function pushTag(tags, cls, label, title) {
    if (!label) return;
    var titleAttr = title ? ' title="' + esc(title) + '"' : "";
    tags.push(
      '<span class="tag ' + cls + '"' + titleAttr + ">" + highlightPlain(label, "tag") + "</span>"
    );
  }

  // Hosts that are not a resolved apply/listing URL. Same set as
  // scripts/apply_urls.py AGGREGATOR_HOST_HINTS + INTERMEDIATE_BOARD_HOST_HINTS.
  // isAggregator() stays the short list used by older filters.
  var LISTING_AGGREGATOR_MARKERS = [
    "linkedin.com", "indeed.com", "glassdoor.com", "ziprecruiter.com", "simplyhired.com",
    "monster.com", "dice.com", "careerbuilder.com", "builtin.com", "wellfound.com", "angel.co",
    "jooble.org", "snagajob.com", "talent.com", "remoteok.com", "remotive.com", "jobicy.com",
    "adzuna.", "weworkremotely.com", "authenticjobs.com", "jobspresso.co", "workingnomads.com",
    "workingnomads.co", "tryjeremy.com", "theladders.com", "opentalent.in", "opentalent.com",
    "himalayas.app", "shine.com", "jobright.ai", "tealhq.com", "jobleads.com",
    "pulsjob.com", "nodeflair.com", "gamesjobsdirect.com", "agenticcareers.com", "agenticcareers.io",
    "sterlingapply.com", "apply.sterling", "appcast.io",
  ];

  function listingHost(url) {
    try {
      return new URL(String(url)).hostname.replace(/^www\./, "").toLowerCase();
    } catch (err) {
      return "";
    }
  }

  function isDirectListingUrl(url) {
    var href = String(url || "").trim();
    if (!/^https?:\/\//i.test(href)) return false;
    if (/\.(png|jpe?g|gif|webp|svg|css|js|mjs|woff2?|ttf|eot|ico)(\?|$)/i.test(href)) return false;
    var host = listingHost(href);
    if (!host) return false;
    for (var i = 0; i < LISTING_AGGREGATOR_MARKERS.length; i++) {
      if (host.indexOf(LISTING_AGGREGATOR_MARKERS[i]) !== -1) return false;
    }
    return true;
  }

  function jobHasDirectListingUrl(job) {
    var urls = [job && job.apply_url, job && job.job_url, job && job.source_url];
    var alts = job && job.alternate_urls;
    if (Array.isArray(alts)) {
      for (var i = 0; i < alts.length; i++) {
        var item = alts[i];
        urls.push(typeof item === "string" ? item : item && (item.url || item.href));
      }
    }
    for (var u = 0; u < urls.length; u++) {
      if (isDirectListingUrl(urls[u])) return true;
    }
    return false;
  }

  // Unresolved URL shows when no direct ATS or company listing URL is stored
  // and the row is still stamped, or the only link is an aggregator.
  // grnh.se, greenhouse, lever, ashby, workday, and other non-aggregator
  // http(s) URLs count as resolved. A stale unresolved_apply_url flag does not
  // override them. LinkedIn / Indeed / Dice / BuiltIn / Adzuna stay unresolved
  // when that is all the job has.
  function showsUnresolvedUrl(job) {
    if (!job || jobHasDirectListingUrl(job)) return false;
    var href = String(job.apply_url || job.job_url || "").trim();
    return !!(job.unresolved_apply_url || (!job.apply_resolved && href && isAggregator(href)));
  }

  function flagTags(job, opts) {
    var tags = [];
    if (job.multi_opening) {
      pushTag(tags, "multi", "Multi-opening", "JD advertises multiple openings");
    }
    if (job.clearance) {
      pushTag(tags, "clearance", "Clearance", "Security clearance / eligibility to obtain");
    }
    if (job.us_person) {
      pushTag(tags, "us-person", "US Person", "U.S. Person / ITAR / export-controlled");
    }
    if (job.staffing_agency) {
      pushTag(tags, "staffing-agency", "Staffing agency", "Staffing / recruiting agency");
    }
    if (job.visa_sponsorship === "no") {
      pushTag(tags, "visa-sponsorship visa-no", "no visa", "No visa sponsorship");
    } else if (job.visa_sponsorship === "yes") {
      pushTag(tags, "visa-sponsorship visa-yes", "yes visa", "Visa sponsorship available");
    }
    if (job.c2c) pushTag(tags, "c2c", "C2C", "Contract / C2C employment");
    if (job.jd_incomplete || job.has_description === false) {
      pushTag(tags, "incomplete-jd", "Incomplete JD", "Empty or truncated job description");
    }
    if (!(opts && opts.skipApply)) tags = tags.concat(applyKindTags(job));
    if (job.closed_posting) {
      var closedLabel = String(job.closed_posting_label || "Closed").trim() || "Closed";
      pushTag(tags, "closed-posting", closedLabel, "Apply/listing URL dead or closed posting");
    }
    return tags;
  }

  /** Easy Apply / Direct apply / Unresolved URL / No apply link. */
  function applyKindTags(job) {
    var tags = [];
    var kind = String(job.apply_kind || "").toLowerCase().replace(/-/g, "_");
    if (job.easy_apply || kind === "easy_apply") {
      pushTag(tags, "easy-apply", "Easy Apply", "Easy Apply / aggregator apply");
    } else if (kind === "direct") {
      pushTag(tags, "apply-direct", "Direct apply", "Company apply link");
    }
    var href = String(job.apply_url || job.job_url || "").trim();
    var unresolved = showsUnresolvedUrl(job);
    if (kind === "easy_apply" || kind === "direct" || job.easy_apply) {
      return tags;
    }
    if (unresolved) {
      pushTag(tags, "unresolved-url", "Unresolved URL", "Apply URL still an aggregator");
    } else if (job.apply_resolved) {
      pushTag(tags, "apply-direct", "Direct apply", "Company apply link");
    } else if (!href) {
      pushTag(tags, "unresolved-url", "No apply link", "No apply or listing URL");
    }
    return tags;
  }

  function showToast(msg) {
    var host = $("toast-host");
    if (!host) return;
    host.innerHTML = '<div class="toast">' + esc(msg) + "</div>";
    if (state.toastTimer) clearTimeout(state.toastTimer);
    state.toastTimer = setTimeout(function () {
      host.innerHTML = "";
    }, 2400);
  }

  function showAuthMsg(text, kind) {
    var el = $("auth-msg");
    if (!el) return;
    if (!text) {
      el.classList.add("hidden");
      el.textContent = "";
      return;
    }
    el.textContent = text;
    el.className = "auth-msg " + (kind === "info" ? "info" : "error");
    el.classList.remove("hidden");
  }

  function setAuthTab(mode) {
    state.mode = mode === "signup" ? "signup" : "signin";
    var isSignup = state.mode === "signup";
    $("tab-signin").classList.toggle("active", !isSignup);
    $("tab-signin").setAttribute("aria-selected", String(!isSignup));
    $("tab-signup").classList.toggle("active", isSignup);
    $("tab-signup").setAttribute("aria-selected", String(isSignup));
    $("field-name").classList.toggle("hidden", !isSignup);
    $("auth-submit").textContent = isSignup ? "Create account" : "Sign in";
    $("auth-password").setAttribute(
      "autocomplete",
      isSignup ? "new-password" : "current-password"
    );
    showAuthMsg("", "");
  }

  // ---- Password reveal (sign-in card) ----
  // The toggle never submits, keeps the caret, and is reset before any submit, on the
  // auth view (sign-out) and when the tab is hidden. The password is never read here.
  function setPasswordShown(btn, show) {
    var input = document.getElementById(btn.getAttribute("aria-controls"));
    if (!input) return;
    var focused = document.activeElement === input;
    var start = input.selectionStart;
    var end = input.selectionEnd;
    input.type = show ? "text" : "password";
    btn.setAttribute("aria-pressed", show ? "true" : "false");
    btn.setAttribute("aria-label", show ? "Hide password" : "Show password");
    if (focused && start != null) {
      try {
        input.setSelectionRange(start, end);
      } catch (e) {}
    }
  }

  function hideRevealedPasswords() {
    var btns = document.querySelectorAll(".pw-toggle");
    for (var i = 0; i < btns.length; i++) {
      if (btns[i].getAttribute("aria-pressed") === "true") setPasswordShown(btns[i], false);
    }
  }

  function bindPasswordToggles() {
    var btns = document.querySelectorAll(".pw-toggle");
    for (var i = 0; i < btns.length; i++) {
      btns[i].addEventListener("mousedown", function (e) {
        e.preventDefault();
      });
      btns[i].addEventListener("click", function () {
        setPasswordShown(this, this.getAttribute("aria-pressed") !== "true");
      });
    }
    document.addEventListener("submit", hideRevealedPasswords, true);
    document.addEventListener("visibilitychange", function () {
      if (document.visibilityState === "hidden") hideRevealedPasswords();
    });
  }
  // ---- end password reveal ----

  function showAuthView() {
    hideRevealedPasswords();
    stopLiveSync();
    stopAgeTick();
    $("portal-app").classList.add("hidden");
    $("portal-auth").classList.remove("hidden");
  }

  function profileInitials(user) {
    var name = user && user.display_name ? String(user.display_name).trim() : "";
    if (name) {
      var parts = name.split(/\s+/).filter(Boolean);
      if (parts.length >= 2) {
        return (parts[0].charAt(0) + parts[1].charAt(0)).toUpperCase();
      }
      return name.slice(0, 2).toUpperCase();
    }
    var email = user && user.email ? String(user.email).trim() : "";
    if (email) return email.slice(0, 2).toUpperCase();
    return "?";
  }

  function paintProfile() {
    var user = state.user || {};
    var name = user.display_name ? String(user.display_name).trim() : "";
    var email = user.email ? String(user.email) : "";
    var initials = profileInitials(user);
    var nameEl = $("profile-name");
    var emailEl = $("portal-user-email");
    var mark = $("profile-initials");
    var avatar = $("profile-avatar");
    if (nameEl) nameEl.textContent = name || "Account";
    if (emailEl) emailEl.textContent = email;
    if (mark) mark.textContent = initials;
    if (avatar) avatar.textContent = initials;
    var btn = $("profile-symbol");
    if (btn) {
      btn.setAttribute("aria-label", name ? "Account menu for " + name : "Account menu");
    }
  }

  function formatResumeWhen(iso) {
    if (!iso) return "";
    var d = new Date(iso);
    if (isNaN(d.getTime())) return String(iso);
    try {
      return d.toLocaleString(undefined, {
        month: "short",
        day: "numeric",
        hour: "numeric",
        minute: "2-digit",
      });
    } catch (err) {
      return String(iso);
    }
  }

  function paintResume(meta) {
    var box = $("portal-resume-meta");
    var action = $("portal-resume-action");
    var remove = $("portal-resume-remove");
    var has = !!(meta && meta.filename);
    if (box) {
      if (!has) {
        box.textContent = "No resume";
      } else {
        box.textContent = "";
        var name = document.createElement("span");
        name.className = "profile-resume-name";
        name.textContent = String(meta.filename);
        var when = document.createElement("span");
        when.className = "profile-resume-when";
        when.textContent = formatResumeWhen(meta.uploaded_at);
        box.appendChild(name);
        box.appendChild(when);
      }
    }
    if (action) action.textContent = has ? "Replace" : "Upload";
    if (remove) remove.hidden = !has;
    var settingsMeta = $("portal-settings-resume-meta");
    if (settingsMeta) {
      settingsMeta.textContent = has
        ? String(meta.filename) + (meta.uploaded_at ? " · " + formatResumeWhen(meta.uploaded_at) : "")
        : "No resume on file";
    }
    var settingsAction = $("portal-settings-resume-action");
    if (settingsAction) settingsAction.textContent = has ? "Replace" : "Upload";
    var settingsRemove = $("portal-settings-resume-remove");
    if (settingsRemove) settingsRemove.hidden = !has;
    var settingsDownload = $("portal-settings-resume-download");
    if (settingsDownload) settingsDownload.hidden = !has;
  }

  function loadPortalResume() {
    if (!$("portal-resume-meta")) return;
    fetch("/api/u/resume", { credentials: "same-origin", cache: "no-store" })
      .then(function (r) {
        if (!r.ok) return null;
        return r.json();
      })
      .then(function (data) {
        paintResume(data && data.resume ? data.resume : null);
      })
      .catch(function () { /* keep the last status */ });
  }

  function showAppView() {
    $("portal-auth").classList.add("hidden");
    $("portal-app").classList.remove("hidden");
    paintProfile();
    paintSettingsAccount();
    loadPortalResume();
    applySettingsRoute();
    if (window.PortalExtras && PortalExtras.start) PortalExtras.start(uxBridge());
    initPortalFavorites();
  }

  function userStatusOf(jobId) {
    var entry = state.statuses[jobId];
    return entry && entry.status ? entry.status : "open";
  }

  function formatCompactK(n) {
    var num = Number(n);
    if (!isFinite(num) || num <= 0) return "";
    var k = num / 1000;
    var nearest = Math.round(k);
    if (Math.abs(k - nearest) < 0.05) return nearest + "K";
    var oneDec = Math.round(k * 10) / 10;
    if (Math.abs(oneDec - Math.round(oneDec)) < 0.05) return Math.round(oneDec) + "K";
    return oneDec + "K";
  }

  function formatSalary(job) {
    var lo = job.salary_min != null && job.salary_min !== "" ? Number(job.salary_min) : null;
    var hi = job.salary_max != null && job.salary_max !== "" ? Number(job.salary_max) : null;
    var loOk = lo != null && !isNaN(lo) && lo > 0;
    var hiOk = hi != null && !isNaN(hi) && hi > 0;
    if (!loOk && !hiOk) return "";
    var fmt = function (n) {
      return "$" + formatCompactK(n);
    };
    if (loOk && hiOk && lo !== hi) return fmt(lo) + "–" + fmt(hi);
    return fmt(loOk ? lo : hi);
  }

  function portalWorkMode(job) {
    var m = String((job && job.work_mode) || "").toLowerCase();
    if (m === "remote" || m === "hybrid" || m === "onsite") return m;
    var fb = String((job && job.work_mode_fallback) || "").toLowerCase();
    if (fb === "remote" || fb === "hybrid" || fb === "onsite") return fb;
    var loc = String((job && job.location) || "");
    if (/\bhybrid\b/i.test(loc)) return "hybrid";
    if (/\bon[\s\-]?site\b|\bonsite\b|\bin[\s\-]?office\b|\bin[\s\-]?person\b/i.test(loc)) return "onsite";
    var text = job && state.jdCache[job.id];
    if (text && typeof catalogWorkModeFromJd === "function") {
      return catalogWorkModeFromJd(job.title, text) || "";
    }
    return "";
  }

  function regionChipLabel(job) {
    if (typeof catalogRegionForJob === "function") {
      var slug = catalogRegionForJob(job);
      if (!slug) return "";
      return typeof catalogRegionLabel === "function" ? catalogRegionLabel(slug) : slug.toUpperCase();
    }
    var raw = String((job && job.region) || "").trim().toLowerCase();
    if (!raw || raw === "unknown") return "";
    if (raw === "us" || raw === "usa") return "US";
    if (raw === "india") return "India";
    return raw.toUpperCase();
  }

  function formatWorkMode(mode) {
    var m = String(mode || "").toLowerCase();
    if (m.indexOf("remote") !== -1) return "Remote";
    if (m.indexOf("hybrid") !== -1) return "Hybrid";
    if (
      m.indexOf("onsite") !== -1 ||
      m.indexOf("on-site") !== -1 ||
      m.indexOf("in-person") !== -1 ||
      m.indexOf("in person") !== -1
    ) {
      return "In-person";
    }
    return "";
  }

  function compactAge(iso, dateOnly) {
    if (!iso) return "";
    var t = new Date(iso).getTime();
    if (isNaN(t)) return "";
    if (dateOnly) {
      var posted = new Date(t);
      var now = new Date();
      var start = Date.UTC(posted.getFullYear(), posted.getMonth(), posted.getDate());
      var end = Date.UTC(now.getFullYear(), now.getMonth(), now.getDate());
      var daysOnly = Math.max(0, Math.round((end - start) / 86400000));
      return daysOnly + "d";
    }
    var mins = Math.max(0, Math.floor((Date.now() - t) / 60000));
    if (mins === 0) return "<1m";
    var days = Math.floor(mins / (24 * 60));
    var rem = mins % (24 * 60);
    var hours = Math.floor(rem / 60);
    var remM = rem % 60;
    var parts = [];
    if (days) parts.push(days + "d");
    if (hours) parts.push(hours + "h");
    if (remM || !parts.length) parts.push(remM + "m");
    return parts.join(" ");
  }

  function listAge(job) {
    var pulled = job.created_at;
    if (pulled && !/^\d{4}-\d{2}-\d{2}$/.test(String(pulled).trim())) {
      var rel = compactAge(pulled, false);
      if (rel) return rel;
    }
    var posted = job.date_posted || job.date_posted_fallback || "";
    if (!posted) return "";
    var only = /^\d{4}-\d{2}-\d{2}$/.test(String(posted).trim());
    var relPosted = compactAge(posted, only);
    if (!relPosted) return "";
    return only ? "~" + relPosted : relPosted;
  }

  function sourceLabel(job) {
    if (Array.isArray(job.source_names) && job.source_names.length) {
      return String(job.source_names[0] || "");
    }
    return job.source ? String(job.source) : "";
  }

  function workModeClass(mode) {
    var m = String(mode || "").toLowerCase();
    if (m.indexOf("remote") !== -1) return "remote";
    if (m.indexOf("hybrid") !== -1) return "hybrid";
    if (
      m.indexOf("onsite") !== -1 ||
      m.indexOf("on-site") !== -1 ||
      m.indexOf("in-person") !== -1 ||
      m.indexOf("in person") !== -1
    ) {
      return "onsite";
    }
    return "";
  }

  function displayQueue(st) {
    if (st === "stuck") return "in_progress";
    return st || "open";
  }

  function statusLabel(st) {
    var key = displayQueue(st);
    return STATUS_LABELS[key] || key;
  }

  function railClass(st) {
    var key = displayQueue(st);
    if (key === "in_progress") return "progress";
    if (key === "applied") return "applied";
    return "open";
  }

  function formatShortDate(iso) {
    if (!iso) return "";
    var d = new Date(iso);
    if (isNaN(d.getTime())) return String(iso).slice(0, 10);
    return d.toLocaleDateString(undefined, { month: "short", day: "numeric" });
  }

  var SEARCH_FIELD_RE = /^(jd|description|title|company|id|source|location|tag|mode):(.*)$/i;
  var SEARCH_ALIAS = {
    jd: "jd",
    description: "jd",
    title: "title",
    company: "company",
    id: "id",
    source: "source",
    location: "location",
    tag: "tag",
    mode: "tag",
  };
  var AGGREGATOR_MARKERS = ["linkedin.", "indeed.", "glassdoor.", "ziprecruiter.", "simplyhired.", "monster."];

  function sourceNames(job) {
    var names = [];
    var seen = {};
    function add(raw) {
      var name = String(raw || "").trim();
      if (!name) return;
      var key = name.toLowerCase();
      if (seen[key]) return;
      seen[key] = true;
      names.push(name);
    }
    if (Array.isArray(job.source_names)) {
      for (var i = 0; i < job.source_names.length; i++) add(job.source_names[i]);
    }
    if (job.source) add(job.source);
    return names;
  }

  function postedEpoch(raw) {
    var text = String(raw || "").trim();
    if (text.length < 10 || text.charAt(4) !== "-" || text.charAt(7) !== "-") return null;
    var year = parseInt(text.slice(0, 4), 10);
    var month = parseInt(text.slice(5, 7), 10);
    var day = parseInt(text.slice(8, 10), 10);
    if (!isFinite(year) || month < 1 || month > 12 || day < 1 || day > 31) return null;
    return Date.UTC(year, month - 1, day);
  }

  function postedInfo(job) {
    var exact = postedEpoch(job.date_posted);
    if (exact != null) return { at: exact, approx: false };
    var fallback = postedEpoch(job.date_posted_fallback);
    if (fallback != null) return { at: fallback, approx: true };
    return { at: null, approx: false };
  }

  function modeKey(job) {
    var mode = portalWorkMode(job);
    if (mode === "remote" || mode === "hybrid" || mode === "onsite") return mode;
    if (!mode || mode === "unknown") return "unknown";
    return mode;
  }

  function asNum(value) {
    if (value == null || value === "") return null;
    var n = Number(value);
    return isFinite(n) ? n : null;
  }

  function applyHref(job) {
    return String(job.apply_url || job.job_url || "").trim();
  }

  function isAggregator(url) {
    var host = String(url || "").toLowerCase();
    for (var i = 0; i < AGGREGATOR_MARKERS.length; i++) {
      if (host.indexOf(AGGREGATOR_MARKERS[i]) !== -1) return true;
    }
    return false;
  }

  function parsePortalSearch(raw) {
    var text = String(raw || "");
    var tokens = [];
    var i = 0;
    while (i < text.length) {
      while (i < text.length && /\s/.test(text.charAt(i))) i++;
      if (i >= text.length) break;
      if (text.charAt(i) === '"') {
        i++;
        var startQ = i;
        while (i < text.length && text.charAt(i) !== '"') i++;
        tokens.push([true, text.slice(startQ, i)]);
        if (i < text.length && text.charAt(i) === '"') i++;
        continue;
      }
      var start = i;
      while (i < text.length && !/\s/.test(text.charAt(i)) && text.charAt(i) !== '"') i++;
      tokens.push([false, text.slice(start, i)]);
    }
    var fields = {};
    var bare = [];
    function addField(key, alts) {
      var canon = SEARCH_ALIAS[String(key || "").toLowerCase()];
      if (!canon) return;
      if (!fields[canon]) fields[canon] = [];
      for (var a = 0; a < alts.length; a++) {
        var val = String(alts[a] || "").trim().toLowerCase();
        if (val && fields[canon].indexOf(val) === -1) fields[canon].push(val);
      }
    }
    function isField(tok) {
      return !tok[0] && SEARCH_FIELD_RE.test(tok[1]);
    }
    var idx = 0;
    while (idx < tokens.length) {
      var quoted = tokens[idx][0];
      var value = tokens[idx][1];
      if (!quoted) {
        var match = SEARCH_FIELD_RE.exec(value);
        if (match) {
          var alts = [];
          if (match[2]) {
            match[2].split(",").forEach(function (part) {
              if (part.trim()) alts.push(part.trim());
            });
          }
          idx++;
          while (idx < tokens.length && !isField(tokens[idx])) {
            var nq = tokens[idx][0];
            var nv = tokens[idx][1];
            if (nq) {
              if (nv.trim()) alts.push(nv.trim());
            } else {
              nv.split(",").forEach(function (part) {
                if (part.trim()) alts.push(part.trim());
              });
            }
            idx++;
          }
          addField(match[1], alts);
          continue;
        }
      }
      if (quoted) {
        var qv = value.trim().toLowerCase();
        if (qv && bare.indexOf(qv) === -1) bare.push(qv);
      } else {
        value.split(",").forEach(function (part) {
          var bv = part.trim().toLowerCase();
          if (bv && bare.indexOf(bv) === -1) bare.push(bv);
        });
      }
      idx++;
    }
    return { fields: fields, bare: bare };
  }

  function fieldOr(hay, alts) {
    if (!alts || !alts.length) return true;
    var blob = String(hay || "").toLowerCase();
    for (var i = 0; i < alts.length; i++) {
      if (blob.indexOf(alts[i]) !== -1) return true;
    }
    return false;
  }

  function jobMatchesPortalSearch(job, parsed) {
    if (!parsed) return true;
    var fields = parsed.fields || {};
    var bare = parsed.bare || [];
    var hasField = false;
    for (var key in fields) {
      if (Object.prototype.hasOwnProperty.call(fields, key) && fields[key] && fields[key].length) {
        hasField = true;
      }
    }
    if (!hasField && !bare.length) return true;
    var company = String(job.company || "");
    var title = String(job.title || "");
    var location = String(job.location || "");
    var jid = String(job.id || "");
    var sources = sourceNames(job).join(" ");
    var tags = Array.isArray(job.skill_tags) ? job.skill_tags.join(" ") : "";
    var mode = String(job.work_mode || "");
    var slim = [title, company, location, mode, tags, sources, jid].join(" ").toLowerCase();
    if (!fieldOr(company, fields.company)) return false;
    if (!fieldOr(title, fields.title)) return false;
    if (!fieldOr(jid, fields.id)) return false;
    if (!fieldOr(sources, fields.source)) return false;
    if (!fieldOr(location, fields.location)) return false;
    if (!fieldOr(tags + " " + mode, fields.tag)) return false;
    if (!fieldOr(tags, fields.jd)) return false;
    for (var b = 0; b < bare.length; b++) {
      if (slim.indexOf(bare[b]) === -1) return false;
    }
    return true;
  }

  function jobMatchesPortalFilters(job) {
    var wantMode = String(state.workMode || "").trim().toLowerCase();
    if (wantMode && wantMode !== "all" && modeKey(job) !== wantMode) return false;

    var wantSource = String(state.source || "").trim().toLowerCase();
    if (wantSource) {
      var names = sourceNames(job);
      var hit = false;
      for (var s = 0; s < names.length; s++) {
        if (String(names[s]).toLowerCase() === wantSource) hit = true;
      }
      if (!hit) return false;
    }

    var yoe = String(state.yoe || "").trim().toLowerCase();
    var ymin = asNum(job.min_yoe);
    if (yoe === "has" && ymin == null) return false;
    if (yoe === "unknown" && ymin != null) return false;
    if (yoe === "le3" && (ymin == null || ymin > 3)) return false;
    if (yoe === "lt5" && (ymin == null || ymin >= 5)) return false;
    if (yoe === "le5" && (ymin == null || ymin > 5)) return false;
    if (yoe === "le6" && (ymin == null || ymin > 6)) return false;

    var salary = String(state.salary || "").trim().toLowerCase();
    var pay = asNum(job.salary_min);
    if (salary === "has" && pay == null) return false;
    if (salary === "unknown" && pay != null) return false;
    if (salary === "ge100" && (pay == null || pay < 100000)) return false;
    if (salary === "ge150" && (pay == null || pay < 150000)) return false;
    if (salary === "ge200" && (pay == null || pay < 200000)) return false;
    if (salary === "le120" && (pay == null || pay > 120000)) return false;

    var info = postedInfo(job);
    var posted = String(state.posted || "").trim().toLowerCase();
    if (posted) {
      if (info.at == null) return false;
      var ageDays = (Date.now() - info.at) / 86400000;
      if (posted === "older") {
        if (ageDays <= 30) return false;
      } else {
        var window = /^(\d+)d$/.exec(posted);
        if (window && ageDays > parseInt(window[1], 10)) return false;
      }
    }

    var accuracy = String(state.postedAccuracy || "").trim().toLowerCase();
    if (accuracy === "exact" && (info.at == null || info.approx)) return false;
    if (accuracy === "approx" && (info.at == null || !info.approx)) return false;
    if (accuracy === "unknown" && info.at != null) return false;

    var href = applyHref(job);
    var apply = String(state.apply || "").trim().toLowerCase();
    if (apply === "has_url" && !href) return false;
    if (apply === "missing_url" && href) return false;
    if (apply === "easy_apply" && !job.easy_apply) return false;
    if (apply === "unresolved_url" && !showsUnresolvedUrl(job)) return false;
    if (apply === "aggregator_url" && !(href && isAggregator(href) && !job.easy_apply)) return false;
    if (
      apply === "resolved_ats" &&
      !(href && !job.easy_apply && !showsUnresolvedUrl(job) && !isAggregator(href))
    ) {
      return false;
    }

    var flags = String(state.flags || "").trim().toLowerCase();
    if (flags === "clearance" && !job.clearance) return false;
    if (flags === "us_person" && !job.us_person) return false;
    if (flags === "staffing_agency" && !job.staffing_agency) return false;
    if (flags === "no_visa" && job.visa_sponsorship !== "no") return false;
    if (flags === "yes_visa" && job.visa_sponsorship !== "yes") return false;
    if (flags === "c2c" && !job.c2c) return false;
    if (flags === "has_jd" && !(job.has_description && !job.jd_incomplete)) return false;
    if (flags === "no_jd" && !(job.jd_incomplete || !job.has_description)) return false;
    if (flags === "closed_dead" && !job.closed_posting) return false;
    if (flags === "multi_source" && sourceNames(job).length < 2) return false;
    if (flags === "stale") {
      var posted = postedInfo(job);
      if (posted.at == null || (Date.now() - posted.at) / 86400000 < 15) return false;
    }
    if (typeof FitFilters !== "undefined" && FitFilters.hiddenByFit(job, portalFitSpec())) {
      return false;
    }
    // Drawer-only bounds (several regions, skills, exact ranges) apply with or without a search.
    // Bare global: this function's posted-window var shadows `window`.
    var drawer = typeof JHFilterDrawer !== "undefined" ? JHFilterDrawer : null;
    if (drawer && drawer.passes && !drawer.passes(job, drawer.state)) return false;
    return true;
  }

  function portalFitSpec() {
    var applied = null;
    if (state.hideAppliedCo) {
      applied = {};
      for (var i = 0; i < state.catalog.length; i++) {
        var job = state.catalog[i];
        if (userStatusOf(job.id) === "applied") {
          applied[FitFilters.normCo(job.company)] = true;
        }
      }
    }
    return {
      hide_clearance: state.hideClearance ? "1" : "",
      hide_yoe6: state.hideYoe6 ? "1" : "",
      hide_citizenship: state.hideCitizenship ? "1" : "",
      hide_management: state.hideManagement ? "1" : "",
      hide_non_us: state.hideNonUs ? "1" : "",
      hide_non_ft: state.hideNonFt ? "1" : "",
      hide_applied_co: state.hideAppliedCo ? "1" : "",
      appliedCompanies: applied,
    };
  }

  function capturePortalFilters() {
    return {
      region: state.region || "",
      source: state.source || "",
      mode: state.workMode || "",
      yoe: state.yoe || "",
      date: state.posted || "",
      salary: state.salary || "",
      postedAccuracy: state.postedAccuracy || "",
      apply: state.apply || "",
      flags: state.flags || "",
      hide_clearance: state.hideClearance ? "1" : "",
      hide_yoe6: state.hideYoe6 ? "1" : "",
      hide_citizenship: state.hideCitizenship ? "1" : "",
      hide_management: state.hideManagement ? "1" : "",
      hide_non_us: state.hideNonUs ? "1" : "",
      hide_non_ft: state.hideNonFt ? "1" : "",
      hide_applied_co: state.hideAppliedCo ? "1" : "",
    };
  }

  function applyPortalFilterBlob(filters) {
    assignPortalFilterBlob(filters);
    state.visibleLimit = PAGE_SIZE;
    syncFilterControls();
    render();
  }

  function assignPortalFilterBlob(filters) {
    filters = filters || {};
    function on(v) { return v === true || v === "1" || v === 1; }
    state.region = filters.region || "";
    state.source = filters.source || "";
    state.workMode = filters.mode || filters.workMode || "";
    state.yoe = filters.yoe || "";
    state.posted = filters.date || filters.posted || "";
    state.salary = filters.salary || "";
    state.postedAccuracy = filters.postedAccuracy || "";
    state.apply = filters.apply || "";
    state.flags = filters.flags || "";
    state.hideClearance = on(filters.hide_clearance);
    state.hideYoe6 = on(filters.hide_yoe6);
    state.hideCitizenship = on(filters.hide_citizenship);
    state.hideManagement = on(filters.hide_management);
    state.hideNonUs = on(filters.hide_non_us);
    state.hideNonFt = on(filters.hide_non_ft);
    state.hideAppliedCo = on(filters.hide_applied_co);
  }

  // ---- Last-used filters, per user: server copy rides /api/u/auth/me, localStorage mirrors it ----
  var FILTERS_LS_PREFIX = "jh-portal-filters:";
  var FILTERS_SAVE_MS = 2500;
  var filtersSaveTimer = null;
  var filtersSavedJson = null;
  var filtersLocalJson = null;
  var filtersReady = false;
  var filtersLastPost = 0;

  function portalLegacyValues() {
    return {
      yoe: state.yoe || "",
      salary: state.salary || "",
      mode: state.workMode || "",
      date: state.posted || "",
      region: state.region || "",
      source: state.source || "",
      flags: state.flags || "",
      apply: state.apply || "",
      hideClearance: !!state.hideClearance,
      hideYoe6: !!state.hideYoe6,
      hideCitizenship: !!state.hideCitizenship,
      hideManagement: !!state.hideManagement,
      hideNonUs: !!state.hideNonUs,
      hideNonFt: !!state.hideNonFt,
      hideApplied: !!state.hideAppliedCo,
    };
  }

  function syncDrawerFromPortal() {
    if (window.JHFilterDrawer && JHFilterDrawer.adoptLegacy) JHFilterDrawer.adoptLegacy(portalLegacyValues());
  }

  function savedFiltersBlob() {
    var blob = {};
    var portal = capturePortalFilters();
    var kept = {};
    var n = 0;
    for (var key in portal) {
      if (portal[key]) {
        kept[key] = portal[key];
        n++;
      }
    }
    if (n) blob.p = kept;
    var q = String(state.query || "").trim();
    if (q) blob.q = q.slice(0, 500);
    var drawer = window.JHFilterDrawer && JHFilterDrawer.snapshot ? JHFilterDrawer.snapshot() : null;
    if (drawer) blob.d = drawer;
    return blob;
  }

  function savedFiltersActive(blob) {
    return !!(blob && (blob.p || blob.q || blob.d));
  }

  function filtersLocalKey(userId) {
    return userId == null ? "" : FILTERS_LS_PREFIX + String(userId);
  }

  function readLocalFilters(userId) {
    var key = filtersLocalKey(userId);
    if (!key) return null;
    try {
      var raw = localStorage.getItem(key);
      var data = raw ? JSON.parse(raw) : null;
      return data && typeof data === "object" ? data : null;
    } catch (err) {
      return null;
    }
  }

  function writeLocalFilters(json) {
    var key = filtersLocalKey(state.user && state.user.id);
    if (!key || json === filtersLocalJson) return;
    filtersLocalJson = json;
    try { localStorage.setItem(key, json); } catch (err) { /* ignore */ }
  }

  /** Apply one saved blob to portal state, drawer, search box and chips. No render. */
  function applySavedFilters(blob) {
    blob = blob && typeof blob === "object" ? blob : {};
    if (window.JHFilterDrawer && JHFilterDrawer.restore) JHFilterDrawer.restore(blob.d || null);
    assignPortalFilterBlob(blob.p && typeof blob.p === "object" ? blob.p : {});
    state.query = typeof blob.q === "string" ? blob.q : "";
    state.visibleLimit = PAGE_SIZE;
    syncFilterControls();
  }

  /** Before the first render. Returns true when the restored filters narrow the list. */
  function restoreSavedFilters(user) {
    if (filtersSaveTimer) clearTimeout(filtersSaveTimer);
    filtersSaveTimer = null;
    filtersReady = false;
    var hasServer = !!user && Object.prototype.hasOwnProperty.call(user, "ui_filters");
    var blob = hasServer ? user.ui_filters || null : readLocalFilters(user && user.id);
    if (blob) applySavedFilters(blob);
    else syncDrawerFromPortal();
    var current = savedFiltersBlob();
    filtersSavedJson = filtersKey(current);
    filtersLocalJson = null;
    if (blob) writeLocalFilters(JSON.stringify(current));
    filtersReady = true;
    invalidateFilteredCache();
    return savedFiltersActive(blob);
  }

  /* Search chips lowercase operator text on restore; a case-only change is not a change. */
  function filtersKey(blob) {
    var copy = {};
    for (var k in blob) copy[k] = k === "q" ? String(blob.q).toLowerCase() : blob[k];
    return JSON.stringify(copy);
  }

  function filtersUntouched() {
    return filtersKey(savedFiltersBlob()) === filtersSavedJson;
  }

  /** Record the current filters as already saved (no POST). */
  function markFiltersSaved() {
    filtersSavedJson = filtersKey(savedFiltersBlob());
    if (filtersSaveTimer) clearTimeout(filtersSaveTimer);
    filtersSaveTimer = null;
  }

  function scheduleFiltersSave() {
    if (!filtersReady || !state.user) return;
    var blob = savedFiltersBlob();
    var json = JSON.stringify(blob);
    if (filtersKey(blob) === filtersSavedJson) {
      if (filtersSaveTimer) clearTimeout(filtersSaveTimer);
      filtersSaveTimer = null;
      return;
    }
    writeLocalFilters(json);
    if (filtersSaveTimer) clearTimeout(filtersSaveTimer);
    var wait = Math.max(FILTERS_SAVE_MS, filtersLastPost + FILTERS_SAVE_MS - Date.now());
    filtersSaveTimer = setTimeout(flushFiltersSave, wait);
  }

  function flushFiltersSave() {
    if (filtersSaveTimer) clearTimeout(filtersSaveTimer);
    filtersSaveTimer = null;
    if (!filtersReady || !state.user) return Promise.resolve(false);
    var blob = savedFiltersBlob();
    var key = filtersKey(blob);
    if (key === filtersSavedJson) return Promise.resolve(false);
    filtersLastPost = Date.now();
    var user = state.user;
    return fetch("/api/u/ui-filters", {
      method: "POST",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ filters: blob }),
      keepalive: true,
    })
      .then(function (r) {
        if (!r.ok || state.user !== user) return false;
        filtersSavedJson = key;
        user.ui_filters = blob;
        return true;
      })
      .catch(function () { return false; });
  }

  // ---- Opened ("seen") jobs, per user: ids ride /api/u/auth/me; marks batch to /api/u/extras/seen ----
  // A job counts as opened once its detail stays selected for SEEN_DWELL_MS, so j/k skimming marks nothing.
  var SEEN_DWELL_MS = 1000;
  var SEEN_FLUSH_MS = 2000;
  var SEEN_BATCH_MAX = 100;
  var SEEN_LOCAL_MAX = 2000;
  var SEEN_MAX_FAILS = 3;
  var seenIds = new Set();
  var seenPending = [];
  var seenFlushTimer = null;
  var seenDwell = null;
  var seenLastPost = 0;
  var seenFails = 0;
  var SEEN_EYE_SVG =
    '<svg viewBox="0 0 16 16" width="13" height="13" aria-hidden="true" focusable="false">' +
    '<path fill="currentColor" fill-rule="evenodd" d="M8 3C4.5 3 1.7 5.1.5 8c1.2 2.9 4 5 7.5 5s6.3-2.1 7.5-5C14.3 5.1 11.5 3 8 3zm0 2a3 3 0 1 0 0 6a3 3 0 1 0 0-6zm0 1.4a1.6 1.6 0 1 0 0 3.2a1.6 1.6 0 1 0 0-3.2z"/>' +
    "</svg>";

  function seenEyeHtml(cls) {
    return '<span class="' + cls + '" role="img" aria-label="Seen" title="Seen">' + SEEN_EYE_SVG + "</span>";
  }

  function isJobSeen(id) {
    return seenIds.has(String(id));
  }

  function seenLocalKey(userId) {
    return "jh-seen:" + String(userId == null ? "" : userId);
  }

  function readSeenLocal(userId) {
    try {
      var raw = JSON.parse(localStorage.getItem(seenLocalKey(userId)) || "[]");
      return Array.isArray(raw) ? raw.map(String) : [];
    } catch (err) {
      return [];
    }
  }

  function writeSeenLocal() {
    if (!state.user) return;
    var ids = Array.from(seenIds);
    if (ids.length > SEEN_LOCAL_MAX) ids = ids.slice(ids.length - SEEN_LOCAL_MAX);
    try {
      localStorage.setItem(seenLocalKey(state.user.id), JSON.stringify(ids));
    } catch (err) {
      /* quota: the server copy is the source of truth */
    }
  }

  /** Before the first render: server ids when present, else this device's mirror. */
  function restoreSeen(user) {
    clearSeenState();
    var ids = user && Array.isArray(user.seen) ? user.seen : readSeenLocal(user && user.id);
    for (var i = ids.length - 1; i >= 0; i--) seenIds.add(String(ids[i]));
    if (user && Array.isArray(user.seen)) writeSeenLocal();
  }

  function clearSeenState() {
    if (seenDwell) clearTimeout(seenDwell.timer);
    if (seenFlushTimer) clearTimeout(seenFlushTimer);
    seenDwell = null;
    seenFlushTimer = null;
    seenPending = [];
    seenFails = 0;
    seenIds = new Set();
  }

  function armSeenDwell(id) {
    if (seenDwell && seenDwell.id === id) return;
    if (seenDwell) clearTimeout(seenDwell.timer);
    seenDwell = null;
    if (id == null || !state.user || isJobSeen(id)) return;
    seenDwell = {
      id: id,
      timer: setTimeout(function () {
        var dwell = seenDwell;
        seenDwell = null;
        if (dwell && state.selectedId === dwell.id) markJobSeen(dwell.id);
      }, SEEN_DWELL_MS),
    };
  }

  function markJobSeen(id) {
    var key = String(id);
    if (!state.user || seenIds.has(key)) return;
    seenIds.add(key);
    seenPending.push(key);
    seenFails = 0;
    writeSeenLocal();
    paintSeenIds([key]);
    scheduleSeenFlush();
  }

  /** Ids from the extras bundle (it can hold more than the auth payload cap). */
  function mergeSeen(ids) {
    var added = [];
    (ids || []).forEach(function (id) {
      var key = String(id);
      if (!seenIds.has(key)) {
        seenIds.add(key);
        added.push(key);
      }
    });
    if (added.length) {
      writeSeenLocal();
      paintSeenIds(added);
    }
  }

  /* In place: drop those ids' cached row HTML and add the eye to rendered rows, no list re-render. */
  function paintSeenIds(keys) {
    var want = Object.create(null);
    keys.forEach(function (k) { want[k] = true; });
    for (var cacheKey in rowHtmlCache) {
      if (want[cacheKey.split("\u001f", 1)[0]]) delete rowHtmlCache[cacheKey];
    }
    var listEl = $("job-list");
    var rows = listEl ? listEl.querySelectorAll(".job-row[data-id]") : [];
    for (var i = 0; i < rows.length; i++) {
      var row = rows[i];
      var rowId = row.getAttribute("data-id");
      if (!want[rowId]) continue;
      var trailing = row.querySelector(":scope > .row-trailing");
      if (trailing && !trailing.querySelector(".row-seen")) trailing.insertAdjacentHTML("beforeend", seenEyeHtml("row-seen"));
      var job = catalogJob(rowId);
      if (job && row.__jhHtml) row.__jhHtml = jobRowHtml(job);
    }
    // Last in the one-line meta: nothing moves, and an overflowing line clips it with the ellipsis.
    if (state.selectedId != null && want[String(state.selectedId)]) {
      var meta = document.querySelector("#dossier .id-band .id-meta");
      if (meta && !meta.querySelector(".id-seen")) meta.insertAdjacentHTML("beforeend", seenEyeHtml("id-seen"));
    }
  }

  function scheduleSeenFlush() {
    if (seenFlushTimer || !seenPending.length || seenFails >= SEEN_MAX_FAILS) return;
    var wait = Math.max(SEEN_FLUSH_MS, seenLastPost + SEEN_FLUSH_MS - Date.now());
    seenFlushTimer = setTimeout(function () {
      seenFlushTimer = null;
      flushSeen(false);
    }, wait);
  }

  function flushSeen(keepalive) {
    if (seenFlushTimer) clearTimeout(seenFlushTimer);
    seenFlushTimer = null;
    if (!seenPending.length || !state.user) return Promise.resolve(false);
    var ids = seenPending.splice(0, SEEN_BATCH_MAX);
    var user = state.user;
    seenLastPost = Date.now();
    var retry = function () {
      if (state.user !== user) return;
      seenFails += 1;
      seenPending = ids.concat(seenPending);
    };
    return fetch("/api/u/extras/seen", {
      method: "POST",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ids: ids }),
      keepalive: !!keepalive,
    })
      .then(function (r) {
        if (r.ok) seenFails = 0;
        else if (r.status !== 400 && r.status !== 401) retry();
        return r.ok;
      })
      .catch(function () {
        retry();
        return false;
      })
      .then(function (ok) {
        if (state.user === user) scheduleSeenFlush();
        return ok;
      });
  }

  function uxShareFromUrl() {
    try {
      return new URLSearchParams(window.location.search).get("share") || "";
    } catch (err) {
      return "";
    }
  }

  var portalFavoritesReady = false;
  function initPortalFavorites() {
    var share = uxShareFromUrl();
    if (portalFavoritesReady || typeof OpsFilterPresets === "undefined") {
      if (window.PortalExtras && PortalExtras.consumeShare) PortalExtras.consumeShare(share);
      return;
    }
    portalFavoritesReady = true;
    OpsFilterPresets.init({
      api: "/api/u/filter-presets",
      forceServer: true,
      ids: {
        "ops-preset-select": "portal-fav-select",
        "ops-preset-apply": "portal-fav-apply",
        "ops-preset-save": "portal-fav-save",
        "ops-preset-rename": "portal-fav-rename",
        "ops-preset-default": "portal-fav-default",
        "ops-preset-none": "portal-fav-none",
        "ops-preset-delete": "portal-fav-delete",
        "ops-preset-note": "portal-fav-note",
      },
      $: $,
      getFamily: function () { return "open"; },
      capture: capturePortalFilters,
      apply: function (filters) { applyPortalFilterBlob(filters); },
      applyEmpty: function () { clearPortalFilters(); },
      onReady: function (store) {
        var presets = (store && store.presets) || [];
        var preset = null;
        for (var i = 0; i < presets.length; i++) {
          if (presets[i].id === store.default_id) preset = presets[i];
        }
        // Last-used filters (even a saved "cleared" state) win over the default preset.
        var saved = state.user && state.user.ui_filters;
        if (!saved && filtersUntouched()) {
          if (preset) applyPortalFilterBlob(preset.filters || {});
          else clearPortalFilters({ quiet: true });
          markFiltersSaved();
        }
        if (window.PortalExtras && PortalExtras.consumeShare) PortalExtras.consumeShare(share);
      },
    }).catch(function () {
      if (window.PortalExtras && PortalExtras.consumeShare) PortalExtras.consumeShare(share);
    });
  }

  function activePortalFilterCount() {
    var n = 0;
    if (String(state.query || "").trim()) n++;
    if (state.source) n++;
    if (state.workMode) n++;
    if (state.yoe) n++;
    if (state.posted) n++;
    if (state.salary) n++;
    if (state.postedAccuracy) n++;
    if (state.apply) n++;
    if (state.flags) n++;
    if (state.region) n++;
    if (state.hideClearance) n++;
    if (state.hideYoe6) n++;
    if (state.hideCitizenship) n++;
    if (state.hideManagement) n++;
    if (state.hideNonUs) n++;
    if (state.hideNonFt) n++;
    if (state.hideAppliedCo) n++;
    if (portalOnlyNew()) n++;
    return n;
  }

  function portalOnlyNew() {
    return !!(window.PortalExtras && PortalExtras.onlyNewActive && PortalExtras.onlyNewActive());
  }

  window.__jhFiltersActive = function () {
    return activePortalFilterCount() > 0;
  };

  function portalTodayActive() {
    return (state.region || "") === "us"
      && state.yoe === "le5"
      && state.posted === "2d"
      && !state.workMode
      && !state.source
      && !state.salary
      && !state.apply
      && !state.flags
      && !state.postedAccuracy;
  }

  function portalFiltersPhrase(active, visible) {
    var n = Number(active) || 0;
    /* Locked findbar: idle "Filters"; active "Filters · N" (N = active filter count). */
    if (n > 0) return "Filters · " + n;
    return "Filters";
  }

  function portalFiltersChrome(active, visible) {
    var phrase = portalFiltersPhrase(active, visible);
    return {
      word: phrase,
      badge: "",
      count: "",
    };
  }

  function portalFiltersLabel(active, visible) {
    return portalFiltersChrome(active, visible).word;
  }

  function paintPortalFiltersToggle(active, visible) {
    var c = portalFiltersChrome(active, visible);
    var word = $("filters-toggle-word");
    var badge = $("filters-active-badge");
    var count = $("filters-match-count");
    if (word) word.textContent = c.word;
    if (badge) {
      badge.hidden = !c.badge;
      badge.textContent = c.badge;
    }
    if (count) {
      count.hidden = !c.count;
      count.textContent = c.count;
    }
    var label = $("filters-toggle-label");
    if (label && !word) label.textContent = portalFiltersLabel(active, visible);
  }

  function fillSourceFilter() {
    var sel = $("source-filter");
    if (!sel) return;
    var key = String(state.catalogRev) + ":" + state.catalog.length;
    if (sel.getAttribute("data-built") === key) {
      if (sel.value !== (state.source || "")) sel.value = state.source || "";
      return;
    }
    var counts = {};
    var order = [];
    for (var i = 0; i < state.catalog.length; i++) {
      var names = sourceNames(state.catalog[i]);
      var seen = {};
      for (var n = 0; n < names.length; n++) {
        var name = String(names[n] || "").trim();
        var low = name.toLowerCase();
        if (!low || seen[low]) continue;
        seen[low] = true;
        if (!counts[low]) {
          counts[low] = 0;
          order.push(name);
        }
        counts[low] += 1;
      }
    }
    order.sort(function (a, b) {
      return a.toLowerCase().localeCompare(b.toLowerCase());
    });
    var html = '<option value="">All sources</option>';
    for (var s = 0; s < order.length; s++) {
      var lowName = order[s].toLowerCase();
      html +=
        '<option value="' +
        esc(lowName) +
        '">' +
        esc(order[s]) +
        " (" +
        counts[lowName] +
        ")</option>";
    }
    if (state.source && !counts[String(state.source).toLowerCase()]) {
      html += '<option value="' + esc(state.source) + '">' + esc(state.source) + "</option>";
    }
    sel.innerHTML = html;
    sel.value = state.source || "";
    sel.setAttribute("data-built", key);
  }

  function syncSearchBox(query) {
    var raw = query == null ? "" : String(query);
    if (typeof window.__jhSearchSetQuery === "function") {
      window.__jhSearchSetQuery(raw);
      return;
    }
    var el = $("search");
    if (el) el.value = raw;
  }

  function syncFilterControls() {
    function setVal(id, val) {
      var el = $(id);
      if (el) el.value = val == null ? "" : val;
    }
    syncSearchBox(state.query);
    setVal("source-filter", state.source);
    setVal("work-mode-filter", state.workMode);
    setVal("yoe-filter", state.yoe);
    setVal("date-filter", state.posted);
    setVal("salary-filter", state.salary);
    setVal("posted-accuracy-filter", state.postedAccuracy);
    setVal("apply-filter", state.apply);
    setVal("flags-filter", state.flags);
    var regionSel = $("region-filter");
    if (regionSel && state.region && !regionSel.querySelector('option[value="' + String(state.region).replace(/"/g, "") + '"]')) {
      var extra = document.createElement("option");
      extra.value = state.region;
      extra.textContent = typeof catalogRegionLabel === "function" ? catalogRegionLabel(state.region) || state.region : state.region;
      regionSel.appendChild(extra);
    }
    setVal("region-filter", state.region);
    function setCheck(id, on) {
      var el = $(id);
      if (el) el.checked = !!on;
    }
    setCheck("hide-clearance", state.hideClearance);
    setCheck("hide-yoe6", state.hideYoe6);
    setCheck("hide-citizenship", state.hideCitizenship);
    setCheck("hide-management", state.hideManagement);
    setCheck("hide-non-us", state.hideNonUs);
    setCheck("hide-non-ft", state.hideNonFt);
    setCheck("hide-applied-co", state.hideAppliedCo);
    syncDrawerFromPortal();
  }

  function applyTodayFilters() {
    state.region = "us";
    state.yoe = "le5";
    state.posted = "2d";
    state.workMode = "";
    state.source = "";
    state.salary = "";
    state.apply = "";
    state.flags = "";
    state.postedAccuracy = "";
    state.visibleLimit = PAGE_SIZE;
    syncFilterControls();
    render();
  }

  /**
   * Clear all: portal filters, drawer, search text, operator chips, the "new
   * since last visit" toggle and the selected preset.
   * opts.quiet (presets load) leaves the toggle and preset UI alone.
   */
  function clearPortalFilters(opts) {
    var quiet = !!(opts && opts.quiet === true);
    if (window.JHFilterDrawer && JHFilterDrawer.reset) JHFilterDrawer.reset();
    if (!quiet) {
      if (window.PortalExtras && PortalExtras.clearOnlyNew) PortalExtras.clearOnlyNew();
      var fav = $("portal-fav-select");
      if (fav && fav.value) fav.value = "";
    }
    state.region = "";
    state.workMode = "";
    state.source = "";
    state.yoe = "";
    state.posted = "";
    state.salary = "";
    state.postedAccuracy = "";
    state.apply = "";
    state.flags = "";
    state.hideClearance = false;
    state.hideYoe6 = false;
    state.hideCitizenship = false;
    state.hideManagement = false;
    state.hideNonUs = false;
    state.hideNonFt = false;
    state.hideAppliedCo = false;
    state.query = "";
    state.visibleLimit = PAGE_SIZE;
    syncFilterControls();
    invalidateFilteredCache();
    render();
  }
  window.__jhClearAllFilters = function () { clearPortalFilters(); };

  function baseFilterSignature() {
    var drawerSig =
      window.JHFilterDrawer && typeof JHFilterDrawer.signature === "function"
        ? JHFilterDrawer.signature()
        : "";
    return [
      state.catalogRev,
      state.catalog.length,
      state.catalogPartial ? 1 : 0,
      state.region,
      state.hideClearance ? 1 : 0,
      state.hideYoe6 ? 1 : 0,
      state.hideCitizenship ? 1 : 0,
      state.hideManagement ? 1 : 0,
      state.hideNonUs ? 1 : 0,
      state.hideNonFt ? 1 : 0,
      state.hideAppliedCo ? 1 : 0,
      state.workMode,
      state.source,
      state.yoe,
      state.posted,
      state.salary,
      state.postedAccuracy,
      state.apply,
      state.flags,
      state.stateEtag || "",
      drawerSig,
      portalOnlyNew() ? 1 : 0,
    ].join("\u001f");
  }

  function filterSignature() {
    return [
      baseFilterSignature(),
      state.queue,
      state.query,
    ].join("\u001f");
  }

  function invalidateFilteredCache() {
    filteredCacheKey = "";
    filteredCacheVal = null;
    baseFilterCacheKey = "";
    baseFilterCacheVal = null;
    rowHtmlCache = Object.create(null);
  }

  function computeFiltered() {
    var sig = filterSignature();
    if (filteredCacheVal && filteredCacheKey === sig) return filteredCacheVal;

    var counts = { open: 0, in_progress: 0, applied: 0 };
    var list = [];
    var activeQueue = state.queue === "stuck" ? "in_progress" : state.queue;
    var query = String(state.query || "");
    var baseSig = baseFilterSignature();
    var base = baseFilterCacheVal && baseFilterCacheKey === baseSig ? baseFilterCacheVal : null;

    if (!base) {
      var poolByQueue = { open: 0, in_progress: 0, applied: 0 };
      var buckets = { open: [], in_progress: [], applied: [] };
      for (var i = 0; i < state.catalog.length; i++) {
        var job = state.catalog[i];
        if (state.region && state.region !== "all") {
          var regionOk = typeof jobMatchesCatalogRegion === "function"
            ? jobMatchesCatalogRegion(job, state.region)
            : (job.region || "us") === state.region;
          if (!regionOk) continue;
        }
        var bucket = displayQueue(userStatusOf(job.id));
        if (bucket !== "open" && bucket !== "in_progress" && bucket !== "applied") bucket = "open";
        poolByQueue[bucket] += 1;
        if (window.PortalExtras && PortalExtras.excludesJob && PortalExtras.excludesJob(job.id)) continue;
        if (!jobMatchesPortalFilters(job)) continue;
        buckets[bucket].push(job);
      }
      base = { buckets: buckets, poolByQueue: poolByQueue };
      if (window.JHListSearch && JHListSearch.noteCatalog) JHListSearch.noteCatalog(state.catalog);
      baseFilterCacheKey = baseSig;
      baseFilterCacheVal = base;
    }

    var bucketsUse = base.buckets;
    var poolUse = (base.poolByQueue && base.poolByQueue[activeQueue]) || 0;

    function take(rows) {
      if (!query.trim()) {
        return {
          jobs: rows,
          matched: rows.length,
          total: rows.length,
          mode: "empty",
          reason: ""
        };
      }
      if (window.JHListSearch && JHListSearch.rank) return JHListSearch.rank(rows, query);
      var parsed = parsePortalSearch(query);
      var kept = [];
      for (var n = 0; n < rows.length; n++) {
        if (jobMatchesPortalSearch(rows[n], parsed)) kept.push(rows[n]);
      }
      return {
        jobs: kept,
        matched: kept.length,
        total: rows.length,
        mode: "and",
        reason: ""
      };
    }

    var names = ["open", "in_progress", "applied"];
    var activeRank = null;
    for (var b = 0; b < names.length; b++) {
      var ranked = take(bucketsUse[names[b]] || []);
      counts[names[b]] = ranked.matched;
      if (names[b] === activeQueue) activeRank = ranked;
    }
    list = activeRank ? activeRank.jobs : [];
    if (window.JHListSearch && JHListSearch.publish) {
      JHListSearch.publish({
        matched: activeRank ? activeRank.matched : list.length,
        total: activeRank ? activeRank.total : list.length,
        mode: activeRank ? activeRank.mode : "empty",
        query: query,
        reason: activeRank ? activeRank.reason : ""
      });
    }

    if (state.queue !== "open" && !query.trim()) {
      list.sort(function (a, b) {
        var ua = (state.statuses[a.id] && state.statuses[a.id].updated_at) || "";
        var ub = (state.statuses[b.id] && state.statuses[b.id].updated_at) || "";
        return ub.localeCompare(ua);
      });
    }

    var out = { counts: counts, list: list, pool: poolUse };
    filteredCacheKey = sig;
    filteredCacheVal = out;
    return out;
  }

  function uxSnapshotFilters() {
    return {
      region: state.region,
      workMode: state.workMode,
      source: state.source,
      yoe: state.yoe,
      posted: state.posted,
      salary: state.salary,
      postedAccuracy: state.postedAccuracy,
      apply: state.apply,
      flags: state.flags,
      query: state.query,
      hideClearance: state.hideClearance,
      hideYoe6: state.hideYoe6,
      hideCitizenship: state.hideCitizenship,
      hideManagement: state.hideManagement,
      hideNonUs: state.hideNonUs,
      hideNonFt: state.hideNonFt,
      hideAppliedCo: state.hideAppliedCo,
    };
  }

  function uxRestoreFilters(saved) {
    state.region = saved.region;
    state.workMode = saved.workMode;
    state.source = saved.source;
    state.yoe = saved.yoe;
    state.posted = saved.posted;
    state.salary = saved.salary;
    state.postedAccuracy = saved.postedAccuracy;
    state.apply = saved.apply;
    state.flags = saved.flags;
    state.query = saved.query;
    state.hideClearance = saved.hideClearance;
    state.hideYoe6 = saved.hideYoe6;
    state.hideCitizenship = saved.hideCitizenship;
    state.hideManagement = saved.hideManagement;
    state.hideNonUs = saved.hideNonUs;
    state.hideNonFt = saved.hideNonFt;
    state.hideAppliedCo = saved.hideAppliedCo;
  }

  function uxClearKey(key) {
    if (key === "region") state.region = "";
    else if (key === "source") state.source = "";
    else if (key === "mode") state.workMode = "";
    else if (key === "yoe") state.yoe = "";
    else if (key === "date") state.posted = "";
    else if (key === "salary") state.salary = "";
    else if (key === "postedAccuracy") state.postedAccuracy = "";
    else if (key === "apply") state.apply = "";
    else if (key === "flags") state.flags = "";
    else if (key === "query") state.query = "";
    else if (key === "hide_clearance") state.hideClearance = false;
    else if (key === "hide_yoe6") state.hideYoe6 = false;
    else if (key === "hide_citizenship") state.hideCitizenship = false;
    else if (key === "hide_management") state.hideManagement = false;
    else if (key === "hide_non_us") state.hideNonUs = false;
    else if (key === "hide_non_ft") state.hideNonFt = false;
    else if (key === "hide_applied_co") state.hideAppliedCo = false;
  }

  function uxTightenKey(key) {
    if (key === "date") state.posted = "7d";
    else if (key === "yoe") state.yoe = "le5";
    else if (key === "salary") state.salary = "ge100";
    else if (key === "mode") state.workMode = "remote";
  }

  function uxProbeCount(mutate) {
    var saved = uxSnapshotFilters();
    state._uxProbe = true;
    try {
      mutate();
      return computeFiltered().list.length;
    } finally {
      uxRestoreFilters(saved);
      state._uxProbe = false;
    }
  }

  function uxApplyShared(filters) {
    applyPortalFilterBlob(filters || {});
    if (filters && typeof filters.query === "string") {
      state.query = filters.query;
      syncSearchBox(state.query);
      render();
    }
  }

  function uxOpenFiltered() {
    var saved = state.queue;
    state.queue = "open";
    try {
      return computeFiltered().list.slice();
    } finally {
      state.queue = saved;
    }
  }

  function uxSelectOffset(delta) {
    var list = computeFiltered().list;
    if (!list.length) return;
    var idx = -1;
    for (var i = 0; i < list.length; i++) {
      if (list[i].id === state.selectedId) idx = i;
    }
    if (idx < 0) idx = delta < 0 ? list.length - 1 : 0;
    else idx = Math.max(0, Math.min(list.length - 1, idx + delta));
    state.selectedId = list[idx].id;
    document.body.classList.add("has-selected-job");
    if (idx >= state.visibleLimit) state.visibleLimit = idx + 1;
    render();
    var row = document.querySelector("#job-list .job-row.selected");
    if (row && row.scrollIntoView) row.scrollIntoView({ block: "nearest" });
  }

  function uxBridge() {
    return {
      probing: function () { return !!state._uxProbe; },
      selectedId: function () { return state.selectedId; },
      userId: function () { return state.user && state.user.id; },
      jobById: catalogJob,
      isSeen: isJobSeen,
      mergeSeen: mergeSeen,
      filters: capturePortalFilters,
      query: function () { return state.query || ""; },
      jdText: function (id) { return state.jdCache[id]; },
      render: function () { render(); },
      catalogPartial: function () { return !!state.catalogPartial; },
      loadFullCatalog: function () { return ensureFullCatalog("only-new"); },
      filtersChanged: function () {
        state.visibleLimit = PAGE_SIZE;
        render();
        var listEl = $("job-list");
        if (listEl && listEl.scrollTop) listEl.scrollTop = 0;
      },
      probeDrop: function (key) { return uxProbeCount(function () { uxClearKey(key); }); },
      probeTighten: function (key) { return uxProbeCount(function () { uxTightenKey(key); }); },
      dropFilter: function (key) {
        uxClearKey(key);
        state.visibleLimit = PAGE_SIZE;
        syncFilterControls();
        render();
      },
      tighten: function (key) {
        uxTightenKey(key);
        state.visibleLimit = PAGE_SIZE;
        syncFilterControls();
        render();
      },
      clearFilters: clearPortalFilters,
      applyFilters: uxApplyShared,
      openFiltered: uxOpenFiltered,
      selectId: function (id) {
        state.selectedId = id;
        document.body.classList.add("has-selected-job");
        render();
      },
      selectOffset: uxSelectOffset,
      focusFilters: function () {
        setFiltersOpen(true);
        var search = $("search");
        if (search) search.focus();
      },
      copyDescription: function () {
        if (state.selectedId) copyJobDescription(state.selectedId);
      },
    };
  }

  function rowHeightOf(job) {
    var h = rowHeights[job.id];
    return h > 0 ? h : ROW_EST_PX;
  }

  function measureRowHeights(listEl) {
    var rows = listEl.querySelectorAll(".job-row[data-id]");
    for (var i = 0; i < rows.length; i++) {
      var h = rows[i].getBoundingClientRect().height;
      if (h > 0) rowHeights[rows[i].getAttribute("data-id")] = h;
    }
  }

  function uxAfterRender(res, selectedJob, opts) {
    if (!window.PortalExtras || !PortalExtras.afterRender) return;
    PortalExtras.afterRender({
      rowsOnly: !!(opts && opts.rowsOnly),
      partial: !!state.catalogPartial,
      list: res.list,
      shown: res.list.slice(0, state.visibleLimit),
      pool: res.pool || 0,
      queueLabel: statusLabel(state.queue),
      filters: capturePortalFilters(),
      query: state.query,
      catalog: state.catalog,
      rev: state.catalogRev,
      statusOf: userStatusOf,
      selected: selectedJob,
    });
  }

  function syncPortalMap(list) {
    if (!window.JobsMap || !JobsMap.isOpen()) return;
    JobsMap.setJobs(list || [], {
      onSelect: function (id) {
        state.selectedId = id;
        JobsMap.close();
        render();
      },
    });
  }

  /** Display only: "London, gb" → "London, GB". Uppercases a trailing 2-letter code after a comma, per place. */
  function capCountry(text) {
    return String(text == null ? "" : text).replace(/(,\s*)([A-Za-z]{2})(?=\s*(?:[;|\n]|$))/g, function (_m, sep, cc) {
      return sep + cc.toUpperCase();
    });
  }

  function foldPlace(text) {
    return String(text || "").toLowerCase().replace(/[.\s]+/g, " ").trim();
  }

  /** "Berlin, Berlin, Germany" → "Berlin, Germany": drops case-insensitive repeated segments only. */
  function dedupePlace(place) {
    var segs = [];
    var seen = Object.create(null);
    var raw = String(place || "").split(",");
    for (var i = 0; i < raw.length; i++) {
      var seg = raw[i].trim();
      var key = foldPlace(seg);
      if (!key || seen[key]) continue;
      seen[key] = 1;
      segs.push(seg);
    }
    return segs.join(", ");
  }

  /* list-place-tags:start
     List chips only. Detail keeps the raw location string.
     One city → one tag. "City or City" and ";" / "/" / "|" splits → one tag each.
     Street, suite, floor, and ZIP are dropped. State abbreviations stay uppercase.
     Missing state/country is filled only when the city or admin code is known. */
  var US_STATE_NAME = {
    alabama: "AL", alaska: "AK", arizona: "AZ", arkansas: "AR", california: "CA",
    colorado: "CO", connecticut: "CT", delaware: "DE", florida: "FL", georgia: "GA",
    hawaii: "HI", idaho: "ID", illinois: "IL", indiana: "IN", iowa: "IA",
    kansas: "KS", kentucky: "KY", louisiana: "LA", maine: "ME", maryland: "MD",
    massachusetts: "MA", michigan: "MI", minnesota: "MN", mississippi: "MS",
    missouri: "MO", montana: "MT", nebraska: "NE", nevada: "NV",
    "new hampshire": "NH", "new jersey": "NJ", "new mexico": "NM", "new york": "NY",
    "north carolina": "NC", "north dakota": "ND", ohio: "OH", oklahoma: "OK",
    oregon: "OR", pennsylvania: "PA", "rhode island": "RI", "south carolina": "SC",
    "south dakota": "SD", tennessee: "TN", texas: "TX", utah: "UT", vermont: "VT",
    virginia: "VA", washington: "WA", "west virginia": "WV", wisconsin: "WI",
    wyoming: "WY", "district of columbia": "DC", "d.c.": "DC", "d.c": "DC", dc: "DC"
  };
  var US_ABBR = {
    AL: 1, AK: 1, AZ: 1, AR: 1, CA: 1, CO: 1, CT: 1, DC: 1, DE: 1, FL: 1, GA: 1,
    HI: 1, ID: 1, IL: 1, IN: 1, IA: 1, KS: 1, KY: 1, LA: 1, ME: 1, MD: 1, MA: 1,
    MI: 1, MN: 1, MS: 1, MO: 1, MT: 1, NE: 1, NV: 1, NH: 1, NJ: 1, NM: 1, NY: 1,
    NC: 1, ND: 1, OH: 1, OK: 1, OR: 1, PA: 1, RI: 1, SC: 1, SD: 1, TN: 1, TX: 1,
    UT: 1, VT: 1, VA: 1, WA: 1, WV: 1, WI: 1, WY: 1
  };
  var CA_PROV = { ON: 1, BC: 1, AB: 1, QC: 1, MB: 1, SK: 1, NS: 1, NB: 1, NL: 1, PE: 1, NT: 1, YT: 1, NU: 1 };
  var INDIA_ADMIN_NAME = {
    AN: "Andaman and Nicobar", AP: "Andhra Pradesh", AR: "Arunachal Pradesh",
    AS: "Assam", BR: "Bihar", CG: "Chhattisgarh", CH: "Chandigarh",
    CT: "Chhattisgarh", DD: "Daman and Diu", DH: "Dadra and Nagar Haveli and Daman and Diu",
    DL: "Delhi", DN: "Dadra and Nagar Haveli", GA: "Goa", GJ: "Gujarat",
    HP: "Himachal Pradesh", HR: "Haryana", JH: "Jharkhand", JK: "Jammu and Kashmir",
    KA: "Karnataka", KL: "Kerala", LA: "Ladakh", LD: "Lakshadweep",
    MH: "Maharashtra", ML: "Meghalaya", MN: "Manipur", MP: "Madhya Pradesh",
    MZ: "Mizoram", NL: "Nagaland", OD: "Odisha", OR: "Odisha", PB: "Punjab",
    PY: "Puducherry", RJ: "Rajasthan", SK: "Sikkim", TG: "Telangana",
    TN: "Tamil Nadu", TR: "Tripura", TS: "Telangana", UK: "Uttarakhand",
    UP: "Uttar Pradesh", WB: "West Bengal"
  };
  var INDIA_STATE_NAME = {
    karnataka: "Karnataka", telangana: "Telangana", telengana: "Telangana",
    maharashtra: "Maharashtra", "tamil nadu": "Tamil Nadu", kerala: "Kerala",
    gujarat: "Gujarat", haryana: "Haryana", "uttar pradesh": "Uttar Pradesh",
    "west bengal": "West Bengal", "andhra pradesh": "Andhra Pradesh",
    rajasthan: "Rajasthan", "madhya pradesh": "Madhya Pradesh", odisha: "Odisha",
    orissa: "Odisha", assam: "Assam", jharkhand: "Jharkhand", punjab: "Punjab",
    bihar: "Bihar", chhattisgarh: "Chhattisgarh", uttarakhand: "Uttarakhand",
    goa: "Goa", delhi: "Delhi", chandigarh: "Chandigarh"
  };
  var CITY_STATE = {
    "san francisco": "CA", "palo alto": "CA", "mountain view": "CA", sunnyvale: "CA",
    "san jose": "CA", "santa clara": "CA", "los angeles": "CA", "san diego": "CA",
    oakland: "CA", irvine: "CA", cupertino: "CA", "menlo park": "CA",
    "foster city": "CA", "redwood city": "CA", berkeley: "CA",
    seattle: "WA", redmond: "WA", bellevue: "WA", austin: "TX", dallas: "TX",
    houston: "TX", "fort worth": "TX", plano: "TX", irving: "TX", boston: "MA",
    cambridge: "MA", chicago: "IL", denver: "CO", atlanta: "GA", miami: "FL",
    phoenix: "AZ", portland: "OR", philadelphia: "PA", pittsburgh: "PA",
    "plymouth meeting": "PA", raleigh: "NC", durham: "NC", charlotte: "NC",
    nashville: "TN", minneapolis: "MN", detroit: "MI", "ann arbor": "MI",
    "kansas city": "MO", "st louis": "MO", "saint louis": "MO",
    "salt lake city": "UT", reston: "VA", "new york": "NY", brooklyn: "NY",
    manhattan: "NY", queens: "NY", bronx: "NY", "staten island": "NY",
    alhambra: "CA", emeryville: "CA"
  };
  var CITY_ALIAS = {
    "new york city": { city: "New York", state: "NY", country: "USA" },
    nyc: { city: "New York", state: "NY", country: "USA" },
    manhattan: { city: "New York", state: "NY", country: "USA" },
    "washington dc": { city: "Washington", state: "DC", country: "USA" },
    "washington d.c.": { city: "Washington", state: "DC", country: "USA" },
    "washington d.c": { city: "Washington", state: "DC", country: "USA" }
  };
  var INDIA_CITY = {
    bengaluru: "Karnataka", bangalore: "Karnataka", bengalore: "Karnataka",
    mumbai: "Maharashtra", bombay: "Maharashtra", pune: "Maharashtra",
    hyderabad: "Telangana", madhapur: "Telangana", chennai: "Tamil Nadu",
    madras: "Tamil Nadu", delhi: "Delhi", "new delhi": "Delhi", noida: "Uttar Pradesh",
    gurgaon: "Haryana", gurugram: "Haryana", kolkata: "West Bengal",
    calcutta: "West Bengal",     ahmedabad: "Gujarat", jaipur: "Rajasthan"
  };
  var COUNTRY_NAME = {
    "united states": "USA", "united states of america": "USA", usa: "USA",
    "u.s.a.": "USA", "u.s.a": "USA", "u.s.": "USA", "u.s": "USA", us: "USA",
    india: "India", bharat: "India", "united kingdom": "UK", "great britain": "UK",
    uk: "UK", gb: "UK", gbr: "UK", england: "UK", scotland: "UK", canada: "Canada",
    germany: "Germany", deutschland: "Germany", france: "France",
    netherlands: "Netherlands", nederland: "Netherlands", holland: "Netherlands",
    australia: "Australia", singapore: "Singapore", japan: "Japan", brazil: "Brazil",
    brasil: "Brazil", mexico: "Mexico", ireland: "Ireland", spain: "Spain",
    italy: "Italy", sweden: "Sweden", switzerland: "Switzerland", israel: "Israel",
    poland: "Poland", china: "China", "south africa": "South Africa", ghana: "Ghana",
    morocco: "Morocco", maroc: "Morocco", "new zealand": "New Zealand",
    "south korea": "South Korea", portugal: "Portugal", belgium: "Belgium",
    austria: "Austria", denmark: "Denmark", norway: "Norway", finland: "Finland",
    indonesia: "Indonesia", philippines: "Philippines", vietnam: "Vietnam",
    thailand: "Thailand", malaysia: "Malaysia", taiwan: "Taiwan",
    "hong kong": "Hong Kong", romania: "Romania", hungary: "Hungary",
    czechia: "Czechia", "czech republic": "Czechia", ukraine: "Ukraine",
    argentina: "Argentina", chile: "Chile", colombia: "Colombia", nigeria: "Nigeria",
    kenya: "Kenya", egypt: "Egypt", turkey: "Turkey", turkiye: "Turkey",
    greece: "Greece", pakistan: "Pakistan"
  };
  var COUNTRY_CODE = {
    de: "Germany", fr: "France", nl: "Netherlands", au: "Australia", sg: "Singapore",
    jp: "Japan", br: "Brazil", mx: "Mexico", ie: "Ireland", es: "Spain", it: "Italy",
    se: "Sweden", ch: "Switzerland", il: "Israel", pl: "Poland", cn: "China",
    za: "South Africa", gh: "Ghana", ma: "Morocco", nz: "New Zealand", kr: "South Korea",
    pt: "Portugal", be: "Belgium", at: "Austria", dk: "Denmark", no: "Norway",
    fi: "Finland", id: "Indonesia", ph: "Philippines", vn: "Vietnam", th: "Thailand",
    my: "Malaysia", tw: "Taiwan", hk: "Hong Kong", ro: "Romania", hu: "Hungary",
    cz: "Czechia", ua: "Ukraine", ar: "Argentina", cl: "Chile", co: "Colombia",
    ng: "Nigeria", ke: "Kenya", eg: "Egypt", tr: "Turkey", gr: "Greece", pk: "Pakistan",
    ae: "UAE", gb: "UK", uk: "UK", ie: "Ireland"
  };
  var NOISE_PLACE = /^(?:remote(?:\s+job)?|hybrid|onsite|on[\s-]?site|in[\s-]?person|in[\s-]?office|wfh|work\s+from\s+home|office(?:\s+location)?|multiple\s+locations|various(?:\s+locations)?|worldwide|global|anywhere|n\/a|na|tbd|hq|headquarters|several\s+locations|not\s+specified)$/i;

  function niceCity(s) {
    s = String(s || "").replace(/\s+/g, " ").replace(/^[-–:\s]+|[-–:\s]+$/g, "").trim();
    if (!s) return "";
    if (/[a-z]/.test(s) && /[A-Z]/.test(s)) return s;
    return s.toLowerCase().replace(/(^|[\s.'’-])([a-z])/g, function (_a, sep, ch) {
      return sep + ch.toUpperCase();
    });
  }

  function cityAlias(s) {
    var key = foldPlace(s).replace(/\./g, "");
    return CITY_ALIAS[key] || null;
  }

  function isNoisePlace(s) {
    return NOISE_PLACE.test(String(s || "").trim());
  }

  function isStreetSeg(seg) {
    var s = String(seg || "").trim();
    if (!s) return false;
    if (/^(?:suite|ste|floor|fl|bldg|building|unit|apt|apartment)\b/i.test(s)) return true;
    if (/^\d+(?:st|nd|rd|th)?\s+floor$/i.test(s)) return true;
    if (/^\d+\b/.test(s) && /\b(?:street|st|avenue|ave|road|rd|boulevard|blvd|drive|dr|lane|ln|parkway|pkwy|highway|hwy|court|ct|terrace|ter|circle|cir|plaza|trail|trl|way|place|pl)\b/i.test(s)) {
      return true;
    }
    if (/\b(?:street|avenue|road|boulevard|drive|lane|parkway|highway|court|terrace|circle|plaza|trail)\b/i.test(s)) {
      return true;
    }
    // "Richmond Ave", not "St. Louis".
    if (/\s(?:st|ave|rd|blvd|dr|ln|pkwy|hwy|ct|ter|cir|trl)\.?$/i.test(s) && !/^(?:st|saint)\.?\s/i.test(s)) {
      return true;
    }
    return false;
  }

  function stateFromStreet(seg) {
    var m = String(seg || "").trim().match(/^([A-Za-z]{2})\s*[-–]\s*(.+)$/);
    if (!m || !US_ABBR[m[1].toUpperCase()]) return "";
    if (isStreetSeg(m[2]) || /\d/.test(m[2])) return m[1].toUpperCase();
    return "";
  }

  function countryOf(seg) {
    var key = foldPlace(seg).replace(/\./g, "");
    if (COUNTRY_NAME[key]) return COUNTRY_NAME[key];
    var dotted = String(seg || "").trim().toLowerCase();
    if (COUNTRY_NAME[dotted]) return COUNTRY_NAME[dotted];
    return "";
  }

  function stateToken(seg) {
    var raw = String(seg || "").trim();
    var key = foldPlace(raw);
    if (US_STATE_NAME[key]) return { label: US_STATE_NAME[key], country: "USA", india: false };
    if (INDIA_STATE_NAME[key]) return { label: INDIA_STATE_NAME[key], country: "India", india: true };
    if (/^[A-Za-z]{2}$/.test(raw)) {
      var up = raw.toUpperCase();
      if (US_ABBR[up] && INDIA_ADMIN_NAME[up]) return { label: up, country: "USA", india: false, collide: true };
      if (INDIA_ADMIN_NAME[up] && !US_ABBR[up]) return { label: INDIA_ADMIN_NAME[up], country: "India", india: true };
      if (US_ABBR[up]) return { label: up, country: "USA", india: false };
      if (CA_PROV[up]) return { label: up, country: "Canada", india: false, province: true };
    }
    return null;
  }

  function indiaCityState(city) {
    var key = foldPlace(city);
    if (key === "bangalore" || key === "bengalore") return { city: "Bengaluru", state: "Karnataka" };
    if (key === "bombay") return { city: "Mumbai", state: "Maharashtra" };
    if (key === "madras") return { city: "Chennai", state: "Tamil Nadu" };
    if (key === "calcutta") return { city: "Kolkata", state: "West Bengal" };
    if (INDIA_CITY[key]) return { city: niceCity(key === "new delhi" ? "New Delhi" : city), state: INDIA_CITY[key] };
    return null;
  }

  function peelTail(text, lookup) {
    var keys = Object.keys(lookup).sort(function (a, b) { return b.length - a.length; });
    var low = " " + String(text || "").toLowerCase().replace(/\s+/g, " ").trim();
    for (var i = 0; i < keys.length; i++) {
      var k = keys[i];
      if (k.length < 3) continue;
      if (low.slice(-k.length - 1) === " " + k) {
        return { value: lookup[k], rest: text.slice(0, text.length - k.length).trim() };
      }
    }
    return null;
  }

  function parseLoose(s) {
    if (!s || isNoisePlace(s)) return [];
    if (countryOf(s)) return [];
    if (/^[A-Za-z]{2}$/.test(s) && (US_ABBR[s.toUpperCase()] || CA_PROV[s.toUpperCase()])) return [];
    var dc = s.match(/^washington\s*,?\s*(?:d\.?\s*c\.?|dc)$/i);
    if (dc) return [{ city: "Washington", state: "DC", country: "USA" }];
    var alias = cityAlias(s);
    if (alias) return [{ city: alias.city, state: alias.state, country: alias.country }];
    if (CITY_STATE[foldPlace(s)] || indiaCityState(s)) {
      return [{ city: niceCity(s), state: "", country: "" }];
    }
    var country = "";
    var state = "";
    var rest = s;
    var peeledC = peelTail(rest, COUNTRY_NAME);
    if (peeledC) { country = peeledC.value; rest = peeledC.rest; }
    var peeledS = peelTail(rest, US_STATE_NAME);
    if (peeledS) { state = peeledS.value; country = country || "USA"; rest = peeledS.rest; }
    if (!state) {
      var peeledI = peelTail(rest, INDIA_STATE_NAME);
      if (peeledI) { state = peeledI.value; country = "India"; rest = peeledI.rest; }
    }
    rest = rest.replace(/[,\s]+$/g, "").trim();
    if (!rest || isNoisePlace(rest)) {
      if (state && country && country !== "USA") return [{ city: "", state: state, country: country }];
      return [];
    }
    return [{ city: niceCity(rest), state: state, country: country }];
  }

  function placesFromSegs(segs) {
    var cities = [];
    var state = "";
    var country = "";
    var india = false;
    var i;
    for (i = 0; i < segs.length; i++) {
      var seg = segs[i].replace(/\b\d{5}(?:-\d{4})?\b/g, " ").replace(/\s+/g, " ").trim();
      if (!seg || isNoisePlace(seg)) continue;
      var stStreet = stateFromStreet(seg);
      if (stStreet) { if (!state) state = stStreet; country = country || "USA"; continue; }
      if (isStreetSeg(seg)) continue;
      var combo = seg.match(/^([A-Za-z]{2})\s+(?:usa|u\.s\.a?\.?|us|united states)$/i);
      if (combo && US_ABBR[combo[1].toUpperCase()]) {
        if (!state) state = combo[1].toUpperCase();
        country = "USA";
        continue;
      }
      combo = seg.match(/^(.+?)\s+([A-Za-z]{2})$/);
      if (combo && US_ABBR[combo[2].toUpperCase()] && !isStreetSeg(combo[1]) && /[A-Za-z]/.test(combo[1])) {
        cities.push(niceCity(combo[1]));
        if (!state) state = combo[2].toUpperCase();
        country = country || "USA";
        continue;
      }
      var ctry = countryOf(seg);
      if (ctry) {
        if (ctry === "India") india = true;
        country = ctry;
        continue;
      }
      var code = /^[A-Za-z]{2}$/.test(seg) ? seg.toUpperCase() : "";
      if (code && COUNTRY_CODE[code.toLowerCase()] && !US_ABBR[code] && !INDIA_ADMIN_NAME[code]) {
        country = COUNTRY_CODE[code.toLowerCase()];
        continue;
      }
      if (code === "GB" || code === "UK") { country = "UK"; continue; }
      if (
        !cities.length &&
        i < segs.length - 1 &&
        (CITY_STATE[foldPlace(seg)] || cityAlias(seg) || indiaCityState(seg))
      ) {
        if (indiaCityState(seg)) india = true;
        var early = cityAlias(seg);
        cities.push(early ? early.city : niceCity(seg));
        if (early && !state) state = early.state;
        if (early && !country) country = early.country;
        continue;
      }
      if (foldPlace(seg) === "washington" && i + 1 < segs.length && /^(?:d\.?\s*c\.?|dc)$/i.test(segs[i + 1])) {
        cities.push("Washington");
        state = "DC";
        country = country || "USA";
        i += 1;
        continue;
      }
      if (
        cities.length &&
        (foldPlace(cities[0]) === "tbilisi" || foldPlace(cities[0]) === "batumi") &&
        foldPlace(seg) === "georgia"
      ) {
        country = "Georgia";
        state = "";
        continue;
      }
      var st = stateToken(seg);
      if (st) {
        if (code === "IN" && india) { country = "India"; continue; }
        if (st.india || (india && (st.collide || INDIA_ADMIN_NAME[st.label]))) {
          state = st.india ? st.label : (INDIA_ADMIN_NAME[code] || st.label);
          country = "India";
          india = true;
          continue;
        }
        if (code === "CA" && (country === "Canada" || (state && CA_PROV[state]))) {
          country = "Canada";
          continue;
        }
        if (code === "IN" && india) { country = "India"; continue; }
        if (!state) state = st.label;
        if (!country && st.country) country = st.country;
        if (st.province) country = "Canada";
        continue;
      }
      if (code && COUNTRY_CODE[code.toLowerCase()] && india) {
        country = COUNTRY_CODE[code.toLowerCase()];
        continue;
      }
      if (code === "IN" && !india) {
        if (!state) state = "IN";
        country = country || "USA";
        continue;
      }
      var alias = cityAlias(seg);
      if (alias && cities.length) {
        if (!state) state = alias.state;
        if (!country) country = alias.country;
        continue;
      }
      if (indiaCityState(seg)) india = true;
      cities.push(niceCity(seg));
    }
    if (!cities.length) {
      if (state && country && country !== "USA") return [{ city: "", state: state, country: country }];
      return [];
    }
    var out = [];
    for (i = 0; i < cities.length; i++) {
      var city = cities[i];
      var aliasCity = cityAlias(city);
      var stOut = state;
      var coOut = country;
      if (aliasCity) {
        city = aliasCity.city;
        if (!stOut) stOut = aliasCity.state;
        if (!coOut) coOut = aliasCity.country;
      }
      out.push({ city: city, state: stOut, country: coOut });
    }
    return out;
  }

  function parseLocationChunk(chunk) {
    var s = String(chunk || "").replace(/^(?:hybrid|remote|onsite|on-site|in-person|in person|office(?:\s+location)?)\s*[-–:]+\s*/i, "").trim();
    s = s.replace(/\s*[-–:]\s*(hybrid|remote|onsite|on-site|in-person|in person)$/i, "").trim();
    if (!s || isNoisePlace(s)) return [];
    var parts = s.split(",").map(function (p) { return p.trim(); }).filter(Boolean);
    if (parts.length >= 2 && parts[parts.length - 1].toUpperCase() === "IN") {
      var admin = true;
      var names = [];
      for (var i = 0; i < parts.length - 1; i++) {
        var code = parts[i].toUpperCase();
        if (!/^[A-Z]{2}$/.test(code)) { admin = false; break; }
        names.push(INDIA_ADMIN_NAME[code] || code);
      }
      if (admin) {
        var places = [];
        for (var n = 0; n < names.length; n++) places.push({ city: "", state: names[n], country: "India" });
        return places;
      }
    }
    if (parts.length === 2 && /^(?:remote(?:\s+job)?|hybrid|onsite|on-site|wfh)$/i.test(parts[0]) && parts[1].toUpperCase() === "IN") {
      return [];
    }
    var dc = s.match(/^washington\s*,\s*(?:d\.?\s*c\.?|dc)$/i);
    if (dc) return [{ city: "Washington", state: "DC", country: "USA" }];
    var dashed = s.match(/^(.+?)\s+[-–]\s+(.+)$/);
    if (dashed && s.indexOf(",") === -1 && (stateToken(dashed[2]) || countryOf(dashed[2]))) {
      s = dashed[1].trim() + ", " + dashed[2].trim();
    }
    if (s.indexOf(",") === -1) return parseLoose(s);
    return placesFromSegs(s.split(",").map(function (p) { return p.trim(); }).filter(Boolean));
  }

  function inheritCountry(places) {
    var country = "";
    var mixed = false;
    var i;
    for (i = 0; i < places.length; i++) {
      if (!places[i].country) continue;
      if (!country) country = places[i].country;
      else if (country !== places[i].country) mixed = true;
    }
    if (!country || mixed) return;
    for (i = 0; i < places.length; i++) {
      if (!places[i].country && !places[i].state && places[i].city) places[i].country = country;
    }
  }

  function formatPlace(p) {
    var city = niceCity(p.city || "");
    var state = p.state || "";
    var country = p.country || "";
    var alias = cityAlias(city);
    if (alias) {
      city = alias.city;
      if (!state) state = alias.state;
      if (!country) country = alias.country;
    }
    var ind = indiaCityState(city);
    if (ind) {
      city = ind.city || city;
      if (!state) state = ind.state;
      if (!country || country === "USA") country = "India";
    }
    if (state && state.length > 2) {
      var named = stateToken(state);
      if (named && !named.india) state = named.label;
    }
    if (/^[A-Za-z]{2}$/.test(state)) state = state.toUpperCase();
    if (country === "India" && INDIA_ADMIN_NAME[state]) state = INDIA_ADMIN_NAME[state];
    if (!country && CA_PROV[state]) country = "Canada";
    if (!country && US_ABBR[state]) country = "USA";
    if (city && !state) {
      var inferred = CITY_STATE[foldPlace(city)];
      if (inferred && (!country || country === "USA")) {
        state = inferred;
        country = "USA";
      }
    }
    if (!city && (!state || country === "USA")) return "";
    if (city && foldPlace(city) === "washington" && state === "DC") city = "Washington";
    var bits = [];
    if (city) bits.push(city);
    if (state && foldPlace(state) !== foldPlace(city)) bits.push(state);
    if (country) bits.push(country);
    return bits.join(", ");
  }

  function listPlaceTags(raw) {
    var text = String(raw == null ? "" : raw);
    text = text.replace(/&hellip;|&#8230;|…/gi, " ").replace(/&amp;/gi, "&");
    text = text.replace(/\+\s*\d+\s+more\b/gi, " ");
    text = text.replace(/\([^)]*\)/g, " ");
    text = text.replace(/\s+/g, " ").trim();
    if (!text) return [];
    var primary = text.split(/\s*(?:;|\||\n|\/|•|·)\s*/);
    var chunks = [];
    var i;
    var j;
    for (i = 0; i < primary.length; i++) {
      var bit = primary[i].trim();
      if (!bit) continue;
      var ors = bit.split(/\s+or\s+/i);
      for (j = 0; j < ors.length; j++) {
        var piece = ors[j].trim();
        if (!piece) continue;
        var ands = piece.split(/\s+and\s+/i);
        if (
          ands.length === 2 &&
          (/,/.test(ands[0]) || CITY_STATE[foldPlace(ands[0])] || CITY_STATE[foldPlace(ands[1])] || /,/.test(ands[1]))
        ) {
          chunks.push(ands[0].trim());
          chunks.push(ands[1].trim());
        } else chunks.push(piece);
      }
    }
    var found = [];
    for (i = 0; i < chunks.length; i++) found = found.concat(parseLocationChunk(chunks[i]));
    inheritCountry(found);
    var out = [];
    var seen = Object.create(null);
    for (i = 0; i < found.length; i++) {
      var label = formatPlace(found[i]);
      if (!label) continue;
      var key = foldPlace(label);
      if (!key || seen[key]) continue;
      seen[key] = 1;
      out.push(label);
      if (out.length >= 8) break;
    }
    return out;
  }
  /* list-place-tags:end */

  /**
   * List-row location chips: city, state, country. One tag per city.
   * Empty when nothing remains, or the only token repeats the work-mode chip.
   * The detail header is not this function; it keeps the full address.
   */
  function rowLocationTag(job, modeLabel) {
    var full = String((job && job.location) || "").replace(/\s+/g, " ").trim();
    if (!full) return "";
    var places = listPlaceTags(full);
    if (!places.length) return "";
    var title = esc(full);
    var html = "";
    var n = 0;
    for (var i = 0; i < places.length; i++) {
      if (modeLabel && foldPlace(places[i]) === foldPlace(modeLabel)) continue;
      html += '<span class="tag loc-tag" title="' + title + '">' + highlightPlain(places[i], "location") + "</span>";
      n++;
    }
    return n ? html : "";
  }

  function jobRowHtml(job) {
    var st = userStatusOf(job.id);
    var selected = job.id === state.selectedId;
    var seen = isJobSeen(job.id);
    var cacheKey =
      String(job.id) +
      "\u001f" +
      st +
      "\u001f" +
      (selected ? "1" : "0") +
      (seen ? "s" : "") +
      "\u001f" +
      (state.query || "") +
      "\u001f" +
      (job.company || "") +
      "\u001f" +
      (job.title || "") +
      "\u001f" +
      (job.location || "") +
      "\u001f" +
      (job.posted_at || job.created_at || job.updated_at || "");
    if (rowHtmlCache[cacheKey]) return rowHtmlCache[cacheKey];
    var sel = selected ? " selected" : "";
    var sal = formatSalary(job);
    var mode = portalWorkMode(job);
    var modeLabel = formatWorkMode(mode);
    var age = listAge(job);
    var yoe =
      job.min_yoe != null && job.min_yoe !== "" && !isNaN(Number(job.min_yoe))
        ? String(Number(job.min_yoe)) + "+"
        : "";
    var modeCls = workModeClass(mode);
    var loc = rowLocationTag(job, modeLabel);
    // Fixed order: location, years, work mode, pay, source(s), apply kind, then the rest.
    var tags = [];
    if (loc) tags.push(loc);
    if (yoe) tags.push('<span class="tag yoe">' + highlightPlain(yoe, "tag") + "</span>");
    if (modeLabel) {
      tags.push(
        '<span class="tag work-mode mode-tag' +
          (modeCls ? " " + modeCls : "") +
          '">' +
          highlightPlain(modeLabel, "tag") +
          "</span>"
      );
    }
    if (sal) tags.push('<span class="tag salary">' + highlightPlain(sal, "tag") + "</span>");
    var listSources = typeof sourceChipModels === "function" ? sourceChipModels(job) : [];
    for (var si = 0; si < listSources.length; si++) {
      var chip = listSources[si];
      tags.push(
        typeof renderSourceChip === "function"
          ? renderSourceChip(chip.label, chip.url, "tag source", highlightPlain(chip.label, "source"))
          : '<span class="tag source">' + highlightPlain(chip.label, "source") + "</span>"
      );
    }
    tags = tags.concat(applyKindTags(job), flagTags(job, { skipApply: true }));
    var html =
      '<div class="job-row' +
      sel +
      '" role="button" tabindex="0" data-id="' +
      esc(job.id) +
      '">' +
      '<div class="status-rail ' +
      railClass(st) +
      '" title="' +
      esc(statusLabel(st)) +
      '"></div>' +
      "<div>" +
      '<div class="co">' +
      (job.company ? highlightPlain(job.company, "company") : esc("(fetching…)")) +
      "</div>" +
      '<div class="ttl-line"><div class="ttl">' +
      highlightPlain(job.title || "", "title") +
      "</div>" +
      "</div>" +
      (tags.length ? '<div class="meta-line">' + tags.join("") + "</div>" : "") +
      "</div>" +
      '<div class="row-trailing">' +
      (age ? '<span class="job-age-rel" title="' + esc(age) + '">' + esc(age) + "</span>" : "") +
      (seen ? seenEyeHtml("row-seen") : "") +
      "</div></div>";
    rowHtmlCache[cacheKey] = html;
    return html;
  }

  function listSpacerHtml(px) {
    return '<div class="portal-list-spacer" style="height:' + px + 'px" aria-hidden="true"></div>';
  }

  var listNodeTpl = document.createElement("template");

  // Keyed list write: rows whose HTML is unchanged keep their DOM node (and extras
  // decorations); only changed / new rows are created, spacers resize in place.
  function patchListChildren(listEl, pieces) {
    var want = Object.create(null);
    for (var w = 0; w < pieces.length; w++) want[pieces[w].key] = pieces[w];
    var have = Object.create(null);
    var kid = listEl.firstChild;
    while (kid) {
      var nextKid = kid.nextSibling;
      var piece = kid.__jhKey ? want[kid.__jhKey] : null;
      if (piece && (kid.__jhHtml === piece.html || (piece.pad && kid.__jhPad))) have[kid.__jhKey] = kid;
      else listEl.removeChild(kid);
      kid = nextKid;
    }
    var cursor = listEl.firstChild;
    for (var p = 0; p < pieces.length; p++) {
      var pc = pieces[p];
      var node = have[pc.key];
      if (node && pc.pad && node.__jhHtml !== pc.html) {
        node.style.height = pc.pad + "px";
        node.__jhHtml = pc.html;
      }
      if (!node) {
        listNodeTpl.innerHTML = pc.html;
        node = listNodeTpl.content.firstElementChild;
        node.__jhKey = pc.key;
        node.__jhHtml = pc.html;
        if (pc.pad) node.__jhPad = true;
      }
      if (node === cursor) cursor = cursor.nextSibling;
      else listEl.insertBefore(node, cursor);
    }
    while (cursor) {
      var after = cursor.nextSibling;
      listEl.removeChild(cursor);
      cursor = after;
    }
  }

  function render(opts) {
    opts = opts || {};
    if (ttlTipFor || ttlTipTimer) hideTtlTip();
    var virtOnly = !!(opts.virtOnly || listVirtOnly);
    var firstPaint = !!opts.firstPaint;
    listVirtOnly = false;
    if (!virtOnly && !firstPaint && typeof refreshRegionFilterOptions === "function") {
      var nextRegionKey = String(state.catalogRev) + ":" + state.catalog.length;
      if (nextRegionKey !== regionFilterKey) {
        regionFilterKey = nextRegionKey;
        refreshRegionFilterOptions(state.catalog);
      }
    }
    var tRender0 = perfNow();
    var res = computeFiltered();
    if (!virtOnly) {
      var countIds = {
        open: "stat-open",
        in_progress: "stat-progress",
        applied: "stat-applied",
      };
      var activeN = activePortalFilterCount();
      // First page only holds ~80 Open rows; server counts are exact until the full catalog lands.
      var countSrc = res.counts;
      if (state.catalogPartial) countSrc = !activeN && state.serverCounts ? state.serverCounts : null;
      if (countSrc) {
        Object.keys(countIds).forEach(function (key) {
          var el = $(countIds[key]);
          var next = String(countSrc[key] != null ? countSrc[key] : 0);
          if (el && el.textContent !== next) el.textContent = next;
        });
      }

      var filterToggle = $("filters-toggle");
      /* Prefer active-queue matched count so Filters · N tracks Open when on Open. */
      var visibleN = res.counts && res.counts[state.queue === "stuck" ? "in_progress" : state.queue];
      if (!isFinite(Number(visibleN))) visibleN = res.list.length;
      var matchTitle = portalFiltersPhrase(activeN, visibleN);
      paintPortalFiltersToggle(activeN, visibleN);
      if (filterToggle) {
        filterToggle.classList.toggle("has-active", activeN > 0);
        filterToggle.title = matchTitle;
        filterToggle.setAttribute("aria-label", matchTitle);
      }
      var todayBtn = $("filters-today");
      if (todayBtn) {
        var todayOn = portalTodayActive();
        todayBtn.classList.toggle("is-active", todayOn);
        todayBtn.setAttribute("aria-pressed", todayOn ? "true" : "false");
      }
      var clearBtn = $("filters-popover-clear");
      if (clearBtn) clearBtn.disabled = activeN === 0;
      if (window.JHFilterDrawer && JHFilterDrawer.syncClearAll) JHFilterDrawer.syncClearAll();
      scheduleFiltersSave();
      if (!firstPaint) fillSourceFilter();
      var meta = $("portal-meta");
      if (meta) {
        meta.textContent =
          res.list.length +
          " in " +
          statusLabel(state.queue) +
          (state.catalogPartial ? " · loading…" : "") +
          (state.catalogRev != null ? " · rev " + state.catalogRev : "");
      }

      if (!firstPaint) syncPortalMap(res.list);
    }
    var listEl = $("job-list");
    if (!listEl) return;

    if (!res.list.length) {
      listHtmlWritten = "";
      if (window.JHListSearch && JHListSearch.emptyHtml && String(state.query || "").trim()) {
        listEl.innerHTML = JHListSearch.emptyHtml(state.query);
      } else if (window.PortalExtras && PortalExtras.emptyHtml) {
        listEl.innerHTML = PortalExtras.emptyHtml({ queueLabel: statusLabel(state.queue) });
      } else {
        listEl.innerHTML = '<div class="dossier-empty">No matches in ' + esc(statusLabel(state.queue)) + "</div>";
      }
      var emptyFocus = document.activeElement && document.activeElement.closest && document.activeElement.closest("#ux-detail");
      if (!emptyFocus && !virtOnly && !firstPaint) renderDetail(null);
      if (!virtOnly && !firstPaint) uxAfterRender(res, null);
      if (!virtOnly) liveAfterRender();
      perf.measures.render_ms = Math.round((perfNow() - tRender0) * 100) / 100;
      return;
    }

    var shown = res.list.slice(0, state.visibleLimit);
    var scrollTop = listEl.scrollTop || 0;
    var viewH = listEl.clientHeight || 640;
    if (listEl.clientWidth !== rowHeightsWidth) {
      rowHeightsWidth = listEl.clientWidth;
      rowHeights = Object.create(null);
    }
    var overscanPx = VIRT_OVERSCAN * ROW_EST_PX;
    var start = 0;
    var topPad = 0;
    while (start < shown.length && topPad + rowHeightOf(shown[start]) <= scrollTop - overscanPx) {
      topPad += rowHeightOf(shown[start]);
      start++;
    }
    var end = start;
    var spanPx = topPad;
    while (end < shown.length && spanPx < scrollTop + viewH + overscanPx) {
      spanPx += rowHeightOf(shown[end]);
      end++;
    }
    if (end - start < PAGE_SIZE) end = Math.min(shown.length, start + PAGE_SIZE);
    var bottomPad = 0;
    for (var bp = end; bp < shown.length; bp++) bottomPad += rowHeightOf(shown[bp]);
    var pieces = [];
    if (topPad) pieces.push({ key: "pad-top", pad: topPad, html: listSpacerHtml(topPad) });
    for (var j = start; j < end; j++) {
      pieces.push({ key: "row:" + shown[j].id, html: jobRowHtml(shown[j]) });
    }
    if (bottomPad) pieces.push({ key: "pad-bottom", pad: bottomPad, html: listSpacerHtml(bottomPad) });

    if (res.list.length > shown.length) {
      pieces.push({
        key: "more",
        html:
          '<div class="list-boot-msg"><button type="button" class="icon-btn" id="portal-load-more">Show more (' +
          (res.list.length - shown.length) +
          " remaining)</button></div>",
      });
    }
    var nextHtml = pieces.map(function (p) { return p.html; }).join("");
    var wrote = nextHtml !== listHtmlWritten || !listEl.querySelector(".job-row");
    if (wrote) {
      var prevTop = listEl.scrollTop;
      patchListChildren(listEl, pieces);
      listHtmlWritten = nextHtml;
      if (prevTop) listEl.scrollTop = prevTop;
    }

    if (virtOnly) {
      if (wrote) {
        uxAfterRender(res, null, { rowsOnly: true });
        paintRelativeAges();
        measureRowHeights(listEl);
      }
      perf.measures.render_ms = Math.round((perfNow() - tRender0) * 100) / 100;
      return;
    }

    var selectedJob = null;
    if (state.selectedId) {
      for (var k = 0; k < state.catalog.length; k++) {
        if (state.catalog[k].id === state.selectedId) {
          selectedJob = state.catalog[k];
          break;
        }
      }
    }
    var noteFocus = document.activeElement && document.activeElement.closest && document.activeElement.closest("#ux-detail");
    var keepDetail = firstPaint || (opts.preserveDetail && selectedJob && $("portal-jd-box")) || noteFocus;
    if (!keepDetail) renderDetail(selectedJob);
    if (!firstPaint) uxAfterRender(res, selectedJob);
    liveAfterRender();
    paintRelativeAges();
    measureRowHeights(listEl);
    perf.measures.render_ms = Math.round((perfNow() - tRender0) * 100) / 100;
    if (firstPaint) markFirstOpenRows();
  }

  function hostLabel(url) {
    try {
      return new URL(url).hostname.replace(/^www\./, "");
    } catch (err) {
      return String(url || "");
    }
  }

  function catalogJob(id) {
    for (var i = 0; i < state.catalog.length; i++) {
      if (state.catalog[i].id === id) return state.catalog[i];
    }
    return null;
  }

  function detailBadges(job) {
    var tags = [];
    var modeLabel = formatWorkMode(portalWorkMode(job));
    var modeCls = workModeClass(portalWorkMode(job));
    if (modeLabel) {
      tags.push(
        '<span class="tag work-mode mode-tag' +
          (modeCls ? " " + modeCls : "") +
          '">' +
          highlightPlain(modeLabel, "tag") +
          "</span>"
      );
    }
    if (job.min_yoe != null && job.min_yoe !== "" && !isNaN(Number(job.min_yoe))) {
      pushTag(tags, "yoe", String(Number(job.min_yoe)) + "+ yrs", "Minimum years of experience");
    }
    var sal = formatSalary(job);
    if (sal) pushTag(tags, "salary", sal, "Posted salary");
    var regionLabel = regionChipLabel(job);
    if (regionLabel) pushTag(tags, "region", regionLabel, "Region");
    // Posted date stays on the meta line (renderDetail). Do not repeat it as a chip.
    return tags.concat(flagTags(job));
  }

  function skillsSectionHtml(job, description) {
    if (!job || typeof extractSkillGroups !== "function" || typeof renderSkillSectionsHtml !== "function") {
      return "";
    }
    return renderSkillSectionsHtml(extractSkillGroups({
      title: job.title,
      description: description || "",
      skill_tags: job.skill_tags,
      skills: job.skills,
      tags: job.tags,
      technologies: job.technologies,
      languages: job.languages,
      tools: job.tools,
    }));
  }

  function paintJobSkills(jobId, text) {
    if (state.selectedId !== jobId) return;
    var job = catalogJob(jobId);
    if (!job) return;
    var html = skillsSectionHtml(job, text);
    var existing = $("job-skills");
    if (existing) {
      if (html) existing.outerHTML = html;
      else existing.remove();
      return;
    }
    if (!html) return;
    var box = $("portal-jd-box");
    var section = box && box.parentElement;
    if (section) section.insertAdjacentHTML("beforebegin", html);
  }

  function sourceChipsHtml(job) {
    var chips = [];
    var seen = {};
    function add(label, url) {
      var name = String(label || "").trim();
      if (!name) return;
      var key = name.toLowerCase();
      if (seen[key]) return;
      seen[key] = true;
      chips.push({ label: name, url: url || "" });
    }
    var models = typeof sourceChipModels === "function" ? sourceChipModels(job) : [];
    for (var i = 0; i < models.length; i++) add(models[i].label, models[i].url);
    if (Array.isArray(job.alternate_urls)) {
      for (var u = 0; u < job.alternate_urls.length; u++) {
        var url = String(job.alternate_urls[u] || "").trim();
        if (url) add(hostLabel(url), url);
      }
    }
    if (!chips.length) return "";
    return (
      '<div class="source-chips"><span class="chip-label">Sources</span>' +
      chips
        .map(function (c) {
          return typeof renderSourceChip === "function"
            ? renderSourceChip(c.label, c.url, "source-chip", highlightPlain(c.label, "source"))
            : '<span class="source-chip dead" title="No listing URL for ' +
                esc(c.label) +
                '">' +
                highlightPlain(c.label, "source") +
                "</span>";
        })
        .join("") +
      "</div>"
    );
  }

  function roleEmpty() {
    return '<span class="portal-roles-empty">\u2014</span>';
  }

  function roleChip(cls, text) {
    var label = String(text || "").trim();
    if (!label) return roleEmpty();
    return '<span class="tag ' + cls + '">' + esc(label) + "</span>";
  }

  var ROLES_PAGE_SIZE = 10;

  function rolePosted(job) {
    if (job.date_posted) return formatShortDate(job.date_posted);
    if (job.date_posted_fallback) return "~" + formatShortDate(job.date_posted_fallback);
    return "";
  }

  function rolePostedMs(job) {
    var iso = job.date_posted || job.date_posted_fallback || "";
    if (!iso) return 0;
    var t = new Date(iso).getTime();
    return isNaN(t) ? 0 : t;
  }

  function roleSource(job) {
    var name = sourceLabel(job);
    if (name) return name;
    var href = job.apply_url || job.job_url || "";
    return href ? hostLabel(href) : "";
  }

  function rolesPageBtn(n, page) {
    var on = n === page;
    return (
      '<button type="button" class="portal-roles-pagebtn" data-act="roles-page" data-page="' +
      n +
      '"' +
      (on ? ' aria-current="page"' : "") +
      ">" +
      n +
      "</button>"
    );
  }

  function rolesPagerHtml(page, pages) {
    var btns = [];
    btns.push(
      '<button type="button" data-act="roles-page" data-page="' +
        (page - 1) +
        '"' +
        (page <= 1 ? " disabled" : "") +
        ">Prev</button>"
    );
    var windowStart = 1;
    var windowEnd = pages;
    if (pages > 9) {
      windowStart = Math.max(1, page - 2);
      windowEnd = Math.min(pages, windowStart + 4);
      windowStart = Math.max(1, windowEnd - 4);
    }
    if (windowStart > 1) {
      btns.push(rolesPageBtn(1, page));
      if (windowStart > 2) btns.push('<span class="portal-roles-gap">\u2026</span>');
    }
    for (var n = windowStart; n <= windowEnd; n++) {
      if (windowStart > 1 && n === 1) continue;
      btns.push(rolesPageBtn(n, page));
    }
    if (windowEnd < pages) {
      if (windowEnd < pages - 1) btns.push('<span class="portal-roles-gap">\u2026</span>');
      btns.push(rolesPageBtn(pages, page));
    }
    btns.push(
      '<button type="button" data-act="roles-page" data-page="' +
        (page + 1) +
        '"' +
        (page >= pages ? " disabled" : "") +
        ">Next</button>"
    );
    return (
      '<div class="portal-roles-pager">' +
      btns.join("") +
      '<span class="portal-roles-pagelabel">Page ' +
      page +
      " of " +
      pages +
      "</span></div>"
    );
  }

  /** { toggle, table } for "N other roles at company": the toggle sits at the end of the
   *  actions row, the table (when open) right under it. null when there are no other roles. */
  function sameCompanyParts(job) {
    var key = String(job.company || "").trim().toLowerCase();
    if (!key) return null;
    var others = [];
    for (var i = 0; i < state.catalog.length; i++) {
      var other = state.catalog[i];
      if (!other || other.id === job.id) continue;
      if (String(other.company || "").trim().toLowerCase() === key) others.push(other);
    }
    if (!others.length) return null;
    others.sort(function (a, b) {
      var da = rolePostedMs(a);
      var db = rolePostedMs(b);
      if (da !== db) return db - da;
      return String(a.title || "").localeCompare(String(b.title || ""));
    });
    var open = state.sameCoFor === job.id;
    var company = job.company || "company";
    var label =
      others.length +
      " other role" +
      (others.length === 1 ? "" : "s") +
      " at " +
      company;
    var table = "";
    if (open) {
      var pages = Math.max(1, Math.ceil(others.length / ROLES_PAGE_SIZE));
      var page = state.sameCoPage || 1;
      if (page > pages) page = pages;
      if (page < 1) page = 1;
      var slice = others.slice((page - 1) * ROLES_PAGE_SIZE, page * ROLES_PAGE_SIZE);
      var rows = slice
        .map(function (o) {
          var modeLabel = formatWorkMode(portalWorkMode(o));
          var modeCls = workModeClass(portalWorkMode(o));
          var yoe =
            o.min_yoe != null && o.min_yoe !== "" && !isNaN(Number(o.min_yoe))
              ? String(Number(o.min_yoe)) + "+"
              : "";
          var posted = rolePosted(o);
          var region = regionChipLabel(o);
          var source = roleSource(o);
          var loc = String(o.location || "").trim();
          return (
            '<tr class="portal-roles-row" data-select-id="' +
            esc(o.id) +
            '" tabindex="0">' +
            '<td class="portal-roles-title">' +
            highlightPlain(o.title || "Role", "title") +
            "</td>" +
            "<td>" +
            (posted ? esc(posted) : roleEmpty()) +
            "</td>" +
            "<td>" +
            (loc ? esc(capCountry(loc)) : roleEmpty()) +
            "</td>" +
            "<td>" +
            roleChip("salary", formatSalary(o)) +
            "</td>" +
            "<td>" +
            roleChip("yoe", yoe) +
            "</td>" +
            "<td>" +
            (modeLabel
              ? roleChip("work-mode mode-tag" + (modeCls ? " " + modeCls : ""), modeLabel)
              : roleEmpty()) +
            "</td>" +
            "<td>" +
            roleChip("region", region) +
            "</td>" +
            "<td>" +
            roleChip("source", source) +
            "</td>" +
            "</tr>"
          );
        })
        .join("");
      table =
        '<div class="portal-roles-box">' +
        '<div class="portal-roles-scroll">' +
        '<table class="portal-roles-table">' +
        "<thead><tr>" +
        "<th>Title</th><th>Posted</th><th>Location</th><th>Pay</th><th>YOE</th><th>Mode</th><th>Region</th><th>Source</th>" +
        "</tr></thead><tbody>" +
        rows +
        "</tbody></table></div>" +
        rolesPagerHtml(page, pages) +
        "</div>";
    }
    var toggle =
      '<button type="button" class="portal-roles-toggle" data-act="same-co" data-job-id="' +
      esc(job.id) +
      '" aria-expanded="' +
      (open ? "true" : "false") +
      '" aria-label="' +
      esc(label) +
      '" title="' +
      esc(label) +
      '">' +
      '<span class="portal-roles-count">' +
      others.length +
      "</span>" +
      '<span class="portal-roles-label">' +
      esc(
        "other role" + (others.length === 1 ? "" : "s") + " at " + company
      ) +
      "</span>" +
      '<svg class="portal-roles-chevron" width="12" height="12" viewBox="0 0 12 12" aria-hidden="true"><path d="M2.5 4.5 L6 8 L9.5 4.5" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round"/></svg>' +
      "</button>";
    return { toggle: toggle, table: table ? '<div class="portal-roles">' + table + "</div>" : "" };
  }

  function jdCopyButton(job) {
    var copied = state.jdCopyFlash === job.id;
    var label = copied ? "Job description copied" : "Copy job description";
    return (
      '<button type="button" class="jd-copy-btn' +
      (copied ? " copied" : "") +
      '" id="jd-copy-btn" data-act="copy-jd" data-job-id="' +
      esc(job.id) +
      '" title="' +
      esc(label) +
      '" aria-label="' +
      esc(label) +
      '">' +
      (copied ? JD_COPIED_ICON_SVG : JD_COPY_ICON_SVG) +
      "</button>"
    );
  }

  function renderDetail(job) {
    var pane = $("dossier");
    if (!pane) return;
    armSeenDwell(job ? job.id : null);
    if (!job) {
      pane.innerHTML =
        '<div class="dossier-empty">SELECT A CASE</div>';
      return;
    }

    var st = userStatusOf(job.id);
    var applyHref = job.apply_url || job.job_url || "";
    var metaParts = [];
    if (job.location) {
      metaParts.push(
        '<span class="id-loc" title="' +
          esc(job.location) +
          '">' +
          highlightPlain(capCountry(job.location), "location") +
          "</span>"
      );
    }
    if (job.date_posted) metaParts.push("Posted " + esc(formatShortDate(job.date_posted)));
    var relAge = listAge(job);
    if (relAge) {
      metaParts.push(
        '<span class="job-age-rel" title="' + esc(relAge) + '">' + esc(relAge) + "</span>"
      );
    }
    if (applyHref) {
      metaParts.push(
        '<a class="meta-host" href="' +
          esc(applyHref) +
          '" target="_blank" rel="noopener noreferrer" title="' +
          esc(applyHref) +
          '">' +
          highlightPlain(hostLabel(applyHref), "source") +
          "</a>"
      );
    }

    var queue = displayQueue(st);
    var moveLabels = { open: "Open", in_progress: "In progress", applied: "Applied" };
    var moveAria = {
      open: "Move to Open",
      in_progress: "Add to In progress",
      applied: "Mark applied",
    };
    var statusButtons =
      '<div class="status-seg" role="group" aria-label="Move to">' +
      ["open", "in_progress", "applied"]
        .filter(function (key) {
          return key !== queue;
        })
        .map(function (key) {
          return (
            '<button type="button" class="act status-btn" data-st="' +
            key +
            '" data-job-id="' +
            esc(job.id) +
            '" aria-label="' +
            esc(moveAria[key]) +
            '">' +
            '<span class="status-ico" aria-hidden="true">→</span>' +
            esc(moveLabels[key]) +
            "</button>"
          );
        })
        .join("") +
      "</div>";

    var sameCo = sameCompanyParts(job);
    var badges = detailBadges(job);
    var tagsHtml = badges.length ? '<div class="meta-line detail-tags">' + badges.join("") + "</div>" : "";

    var jdText = state.jdCache[job.id];
    var jdStored = state.jdHtmlCache[job.id];
    var skillsHtml = skillsSectionHtml(job, jdText !== undefined ? jdText : "");
    var jdHtml =
      jdText !== undefined
        ? '<div class="evidence jd-body" id="portal-jd-box">' +
          jdHtmlText(jdText, jdStored) +
          "</div>"
        : '<div class="evidence jd-body" id="portal-jd-box">Loading job description…</div>';

    pane.innerHTML =
      '<header class="id-band">' +
      '<div class="id-title-row">' +
      "<h2>" +
      highlightPlain(job.title || "", "title") +
      "</h2>" +
      "</div>" +
      '<div class="id-meta">' +
      "<strong>" +
      (job.company ? highlightPlain(job.company, "company") : esc("(fetching…)")) +
      "</strong>" +
      (metaParts.length ? " · " + metaParts.join(" · ") : "") +
      (isJobSeen(job.id) ? seenEyeHtml("id-seen") : "") +
      "</div>" +
      tagsHtml +
      sourceChipsHtml(job) +
      "</header>" +
      '<section class="path-band">' +
      '<div class="actions-row">' +
      (applyHref
        ? '<a class="act primary" id="portal-open-apply" href="' +
          esc(applyHref) +
          '" target="_blank" rel="noopener noreferrer">' +
          (job.apply_resolved ? "Apply directly" : "Open listing") +
          "</a>"
        : "") +
      statusButtons +
      (sameCo ? sameCo.toggle : "") +
      "</div>" +
      (sameCo ? sameCo.table : "") +
      "</section>" +
      skillsHtml +
      '<section class="section"><div class="sec-head"><span class="micro">Description</span><div class="sec-head-right"><div class="jd-toolbar">' +
      jdCopyButton(job) +
      "</div></div></div>" +
      jdHtml +
      "</section>";

    if (jdText === undefined) {
      loadDescription(job.id);
    }
  }

  function jdCopyPayload(job) {
    var body = state.jdCache[job.id];
    if (body == null) body = "";
    body = String(body);
    if (!body.trim()) return "";
    var lines = [];
    if (job.title) lines.push(String(job.title));
    var sub = [job.company, job.location].filter(Boolean).join(" — ");
    if (sub) lines.push(sub);
    return lines.length ? lines.join("\n") + "\n\n" + body : body;
  }

  function writeClipboard(text) {
    if (navigator.clipboard && navigator.clipboard.writeText) {
      return navigator.clipboard.writeText(text).then(function () { return true; }).catch(function () {
        return false;
      });
    }
    return Promise.resolve(false);
  }

  var jdCopyTimer = null;
  function flashJdCopy(jobId) {
    state.jdCopyFlash = jobId;
    if (jdCopyTimer) clearTimeout(jdCopyTimer);
    var btn = $("jd-copy-btn");
    if (btn) {
      btn.classList.add("copied");
      btn.innerHTML = JD_COPIED_ICON_SVG;
      btn.title = "Job description copied";
      btn.setAttribute("aria-label", "Job description copied");
    }
    jdCopyTimer = setTimeout(function () {
      state.jdCopyFlash = null;
      var again = $("jd-copy-btn");
      if (again && state.selectedId === jobId) {
        again.classList.remove("copied");
        again.innerHTML = JD_COPY_ICON_SVG;
        again.title = "Copy job description";
        again.setAttribute("aria-label", "Copy job description");
      }
    }, 1500);
  }

  function copyJobDescription(jobId) {
    var job = catalogJob(jobId);
    if (!job) return;
    var text = jdCopyPayload(job);
    if (!text) {
      showToast("No job description to copy.");
      return;
    }
    writeClipboard(text).then(function (ok) {
      if (ok) flashJdCopy(jobId);
      else showToast("Could not copy the job description.");
    });
  }

  function copyApplyLink(jobId) {
    var job = catalogJob(jobId);
    var href = job ? String(job.apply_url || job.job_url || "").trim() : "";
    if (!href) {
      showToast("No link to copy.");
      return;
    }
    writeClipboard(href).then(function (ok) {
      showToast(ok ? "Link copied." : "Could not copy the link.");
    });
  }

  function loadDescription(jobId) {
    var t0 = typeof performance !== "undefined" && performance.now ? performance.now() : Date.now();
    ensureJdTools()
      .catch(function () {})
      .then(function () {
        return fetch("/api/u/jobs/" + encodeURIComponent(jobId) + "/description", {
          credentials: "same-origin",
        });
      })
      .then(function (r) {
        if (!r.ok) return { job_description: "" };
        return r.json();
      })
      .then(function (data) {
        var text = (data && data.job_description) || "";
        var html = (data && data.description_html) || "";
        state.jdCache[jobId] = text;
        state.jdHtmlCache[jobId] = html;
        try {
          state.jdLoadMs = Math.round(
            (typeof performance !== "undefined" && performance.now ? performance.now() : Date.now()) - t0
          );
        } catch (err) {
          state.jdLoadMs = null;
        }
        var loaded = catalogJob(jobId);
        if (loaded && text && typeof catalogWorkModeFromJd === "function") {
          var detected = catalogWorkModeFromJd(loaded.title, text);
          var currentMode = String(loaded.work_mode || "").toLowerCase();
          if (detected && currentMode !== "remote" && currentMode !== "hybrid" && currentMode !== "onsite") {
            loaded.work_mode = detected;
          }
        }
        if (state.selectedId === jobId) {
          // Detail-only rebind (Champion/Current/Super) — avoid full list reflow.
          renderDetail(catalogJob(jobId) || loaded);
        }
      })
      .catch(function () {
        if (state.selectedId === jobId) {
          var box = $("portal-jd-box");
          if (box) box.textContent = "Could not load description.";
        }
      });
  }

  var PORTAL_SNAPSHOT_PREFIX = "jh-portal-snap:v1:";
  var PORTAL_SNAPSHOT_MAX_CHARS = 480000;

  function snapshotKey(userId) {
    return PORTAL_SNAPSHOT_PREFIX + String(userId);
  }

  function sessionGet(key) {
    try {
      return sessionStorage.getItem(key);
    } catch (err) {
      return null;
    }
  }

  function sessionSet(key, value) {
    try {
      sessionStorage.setItem(key, value);
    } catch (err) {
      try {
        sessionStorage.removeItem(key);
      } catch (ignore) {}
    }
  }

  function sessionRemove(key) {
    try {
      sessionStorage.removeItem(key);
    } catch (err) {}
  }

  function portalSnapshotKeys() {
    var keys = [];
    try {
      for (var i = 0; i < sessionStorage.length; i++) {
        var key = sessionStorage.key(i);
        if (key && key.indexOf(PORTAL_SNAPSHOT_PREFIX) === 0) keys.push(key);
      }
    } catch (err) {}
    return keys;
  }

  function clearPortalSnapshots() {
    var keys = portalSnapshotKeys();
    for (var i = 0; i < keys.length; i++) sessionRemove(keys[i]);
  }

  function dropOtherPortalSnapshots(userId) {
    var keep = snapshotKey(userId);
    var keys = portalSnapshotKeys();
    for (var i = 0; i < keys.length; i++) {
      if (keys[i] !== keep) sessionRemove(keys[i]);
    }
  }

  function resetPortalLists() {
    state.catalog = [];
    state.catalogPartial = false;
    state.statuses = {};
    state.catalogEtag = null;
    state.stateEtag = null;
    state.liveStampEtag = null;
    state.meEtag = null;
    state.catalogRev = null;
    state.selectedId = null;
    state.jdCache = {};
    state.jdHtmlCache = {};
    regionFilterKey = "";
    catalogFlight = null;
    // A pending delta, chip or dismissal belongs to the account that saw it.
    liveDelta = null;
    liveRefresh = false;
    liveDismissed = null;
    liveDismissedRev = null;
    liveInvalidRev = null;
    paintLiveChip();
  }

  function adoptSignedInUser(user) {
    var nextId = String(user.id);
    var prevId = state.user && state.user.id != null ? String(state.user.id) : "";
    if (prevId && prevId !== nextId) {
      clearPortalSnapshots();
      resetPortalLists();
    } else {
      dropOtherPortalSnapshots(nextId);
    }
    state.user = user;
  }

  function persistPortalSnapshot() {
    if (!state.user || state.user.id == null) return;
    var payload = {
      v: 1,
      userId: String(state.user.id),
      catalog: state.catalog,
      catalogEtag: state.catalogEtag,
      catalogRev: state.catalogRev,
      statuses: state.statuses,
      stateEtag: state.stateEtag,
    };
    var text;
    try {
      text = JSON.stringify(payload);
    } catch (err) {
      return;
    }
    if (text.length > PORTAL_SNAPSHOT_MAX_CHARS) {
      payload.catalog = [];
      payload.catalogEtag = null;
      payload.catalogRev = null;
      payload.truncated = true;
      try {
        text = JSON.stringify(payload);
      } catch (err) {
        return;
      }
      if (text.length > PORTAL_SNAPSHOT_MAX_CHARS) return;
    }
    sessionSet(snapshotKey(state.user.id), text);
  }

  function restorePortalSnapshot(userId) {
    if (userId == null) return false;
    var raw = sessionGet(snapshotKey(userId));
    if (!raw) return false;
    var data;
    try {
      data = JSON.parse(raw);
    } catch (err) {
      return false;
    }
    if (!data || String(data.userId) !== String(userId)) return false;
    if (data.truncated) {
      state.catalog = [];
      state.catalogPartial = false;
      state.catalogEtag = null;
      state.catalogRev = null;
    } else {
      state.catalog = Array.isArray(data.catalog) ? data.catalog : [];
      state.catalogPartial = false;
      state.catalogEtag = data.catalogEtag || null;
      state.catalogRev = data.catalogRev != null ? data.catalogRev : null;
    }
    state.statuses = data.statuses && typeof data.statuses === "object" ? data.statuses : {};
    state.stateEtag = data.stateEtag || null;
    return true;
  }

  function updateJobStatus(jobId, nextStatus) {
    var prev = state.statuses[jobId] ? Object.assign({}, state.statuses[jobId]) : null;
    if (nextStatus === "open") {
      delete state.statuses[jobId];
    } else {
      state.statuses[jobId] = {
        status: nextStatus,
        updated_at: new Date().toISOString(),
      };
    }
    render();

    fetch("/api/u/jobs/" + encodeURIComponent(jobId) + "/status", {
      method: "POST",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ status: nextStatus }),
    })
      .then(function (r) {
        return r.json().then(function (d) {
          return { ok: r.ok, data: d };
        });
      })
      .then(function (res) {
        if (!res.ok) throw new Error((res.data && res.data.error) || "Update failed");
        if (nextStatus !== "open" && res.data && res.data.updated_at) {
          state.statuses[jobId] = {
            status: nextStatus,
            updated_at: res.data.updated_at,
          };
        }
        state.stateEtag = null;
        persistPortalSnapshot();
        showToast("Moved to " + (STATUS_LABELS[nextStatus] || nextStatus));
        render();
      })
      .catch(function (err) {
        if (prev) state.statuses[jobId] = prev;
        else delete state.statuses[jobId];
        persistPortalSnapshot();
        render();
        showToast(err.message || "Could not update status");
      });
  }

  function fetchCatalog() {
    if (catalogFlight) return catalogFlight;
    var headers = {};
    if (state.catalogEtag) headers["If-None-Match"] = state.catalogEtag;
    catalogFlight = fetch("/api/u/catalog?region=all", {
      credentials: "same-origin",
      headers: headers,
    })
      .then(function (r) {
        if (r.status === 304) return { notModified: true };
        if (r.status === 401) throw new Error("unauthorized");
        if (!r.ok) throw new Error("catalog error");
        var etag = r.headers.get("ETag");
        return r.json().then(function (data) {
          state.catalogEtag = etag;
          state.catalogRev = data.revision;
          state.catalog = Array.isArray(data.jobs) ? data.jobs : [];
          state.catalogPartial = false;
          invalidateFilteredCache();
          liveDelta = null;
          liveDismissed = null;
          liveRefresh = false;
          paintLiveChip();
          return { notModified: false };
        });
      })
      .then(
        function (res) {
          catalogFlight = null;
          return res;
        },
        function (err) {
          catalogFlight = null;
          throw err;
        }
      );
    return catalogFlight;
  }

  function ensureFullCatalog(reason) {
    if (catalogIdleTimer) {
      clearTimeout(catalogIdleTimer);
      catalogIdleTimer = null;
    }
    state.catalogFullWanted = true;
    if (!state.catalogPartial && state.catalog.length && state.catalogEtag) {
      return Promise.resolve({ ok: true, ready: true, reason: reason || "" });
    }
    var gen = ++state.catalogFetchGen;
    return fetchCatalog().then(function (res) {
      if (gen !== state.catalogFetchGen) return { ok: true, raced: true };
      if (res && !res.notModified) {
        persistPortalSnapshot();
        render();
      }
      return { ok: true, reason: reason || "" };
    });
  }

  // ---- Live chip model (pure; pinned by test_portal_pills.js) ----
  /**
   * Ids the "N new jobs" chip counts: arrivals not in the list yet that the current view shows
   * and that Show puts at the top (created_at at or after `newest`, the list's newest row).
   * An older job that resurfaces is placed by date without a chip.
   */
  function liveFreshIds(upserts, inList, shownNow, newest) {
    var ids = [];
    var floor = String(newest || "");
    for (var i = 0; i < (upserts || []).length; i++) {
      var job = upserts[i];
      if (!job || job.id == null || inList(job.id)) continue;
      if (floor && String(job.created_at || "") < floor) continue;
      if (shownNow(job)) ids.push(String(job.id));
    }
    return ids;
  }

  /** × only hides the chip: it stays away until an arrival it did not show turns up. */
  function liveChipCovered(dismissed, freshIds) {
    if (!dismissed) return false;
    for (var i = 0; i < freshIds.length; i++) {
      if (!dismissed[freshIds[i]]) return false;
    }
    return true;
  }
  // ---- end live chip model ----

  // ---- Live catalog delta: the stamp poll pulls /api/u/jobs/delta, never the full catalog ----
  var liveDelta = null;
  var liveRefresh = false;
  // "Job list changed" dismissed with ×: stays quiet until the server revision moves on.
  var liveInvalidRev = null;
  var liveDismissedRev = null;
  // Ids behind a "N new jobs" / "List updated" chip the user closed; they stay pending.
  var liveDismissed = null;
  var catalogIdxFor = null;
  var catalogIdxLen = -1;
  var catalogIdx = null;

  function catalogIdIndex() {
    if (catalogIdxFor !== state.catalog || catalogIdxLen !== state.catalog.length) {
      catalogIdx = Object.create(null);
      for (var i = 0; i < state.catalog.length; i++) catalogIdx[state.catalog[i].id] = i;
      catalogIdxFor = state.catalog;
      catalogIdxLen = state.catalog.length;
    }
    return catalogIdx;
  }

  function canUseCatalogDelta() {
    return !state.catalogPartial && state.catalogRev != null && state.catalog.length > 0;
  }

  function fetchCatalogDelta(since) {
    return fetch("/api/u/jobs/delta?since=" + encodeURIComponent(since), {
      credentials: "same-origin",
    }).then(function (r) {
      if (r.status === 401) throw new Error("unauthorized");
      if (!r.ok) throw new Error("delta error");
      return r.json();
    });
  }

  // Mirrors computeFiltered for one job: region, queue bucket, new-only, filters, search.
  function jobVisibleNow(job) {
    if (state.region && state.region !== "all") {
      var regionOk = typeof jobMatchesCatalogRegion === "function"
        ? jobMatchesCatalogRegion(job, state.region)
        : (job.region || "us") === state.region;
      if (!regionOk) return false;
    }
    var bucket = displayQueue(userStatusOf(job.id));
    if (bucket !== "open" && bucket !== "in_progress" && bucket !== "applied") bucket = "open";
    if (bucket !== (state.queue === "stuck" ? "in_progress" : state.queue)) return false;
    if (window.PortalExtras && PortalExtras.excludesJob && PortalExtras.excludesJob(job.id, job)) return false;
    if (!jobMatchesPortalFilters(job)) return false;
    var query = String(state.query || "").trim();
    if (!query) return true;
    if (window.JHListSearch && JHListSearch.rank) return JHListSearch.rank([job], query).matched > 0;
    return jobMatchesPortalSearch(job, parsePortalSearch(query));
  }

  function newVisibleIds(upserts) {
    var idx = catalogIdIndex();
    // state.catalog is newest first (server ORDER BY created_at DESC; merges re-sort with catalogOrder).
    var newest = state.catalog.length ? state.catalog[0].created_at : "";
    return liveFreshIds(upserts, function (id) { return idx[id] !== undefined; }, jobVisibleNow, newest);
  }

  // A removed or edited row inside the list viewport would move what the user is reading.
  function deltaTouchesViewport(delta) {
    var listEl = $("job-list");
    if (!listEl) return false;
    var ids = Object.create(null);
    var any = false;
    (delta.removed || []).forEach(function (id) {
      ids[id] = true;
      any = true;
    });
    var idx = catalogIdIndex();
    (delta.upserts || []).forEach(function (job) {
      if (job && idx[job.id] !== undefined) {
        ids[job.id] = true;
        any = true;
      }
    });
    if (!any) return false;
    var box = listEl.getBoundingClientRect();
    var rows = listEl.querySelectorAll(".job-row[data-id]");
    for (var i = 0; i < rows.length; i++) {
      if (!ids[rows[i].getAttribute("data-id")]) continue;
      var r = rows[i].getBoundingClientRect();
      if (r.bottom > box.top && r.top < box.bottom) return true;
    }
    return false;
  }

  function catalogOrder(a, b) {
    var ca = String(a.created_at || "");
    var cb = String(b.created_at || "");
    if (ca !== cb) return ca < cb ? 1 : -1;
    var ia = String(a.id);
    var ib = String(b.id);
    return ia < ib ? -1 : ia > ib ? 1 : 0;
  }

  function mergeCatalogDelta(catalog, delta) {
    var removed = Object.create(null);
    var incoming = Object.create(null);
    var touched = [];
    var resort = false;
    var updated = 0;
    (delta.removed || []).forEach(function (id) {
      removed[id] = true;
      touched.push(id);
    });
    (delta.upserts || []).forEach(function (job) {
      if (!job || job.id == null) return;
      incoming[job.id] = job;
      touched.push(job.id);
    });
    var next = [];
    for (var i = 0; i < catalog.length; i++) {
      var cur = catalog[i];
      if (removed[cur.id]) continue;
      var upd = incoming[cur.id];
      if (!upd) {
        next.push(cur);
        continue;
      }
      if (String(upd.created_at || "") !== String(cur.created_at || "")) resort = true;
      next.push(upd);
      delete incoming[cur.id];
      updated++;
    }
    for (var id in incoming) {
      next.push(incoming[id]);
      resort = true;
    }
    if (resort) next.sort(catalogOrder);
    return { catalog: next, touched: touched, updated: updated };
  }

  function listAnchor() {
    var listEl = $("job-list");
    if (!listEl) return null;
    var top = listEl.getBoundingClientRect().top;
    var rows = listEl.querySelectorAll(".job-row[data-id]");
    for (var i = 0; i < rows.length; i++) {
      var r = rows[i].getBoundingClientRect();
      if (r.bottom > top + 1) return { id: rows[i].getAttribute("data-id"), off: r.top - top };
    }
    return null;
  }

  function anchorRow(listEl, id) {
    var rows = listEl.querySelectorAll(".job-row[data-id]");
    for (var i = 0; i < rows.length; i++) {
      if (rows[i].getAttribute("data-id") === id) return rows[i];
    }
    return null;
  }

  // Put the anchored row back at its old viewport offset (synchronously, before paint).
  function restoreListAnchor(anchor) {
    var listEl = $("job-list");
    if (!listEl || !anchor) return;
    var list = computeFiltered().list;
    var y = 0;
    var found = false;
    for (var i = 0; i < list.length && i < state.visibleLimit; i++) {
      if (list[i].id === anchor.id) {
        found = true;
        break;
      }
      y += rowHeightOf(list[i]);
    }
    if (!found) return;
    listEl.scrollTop = Math.max(0, y - anchor.off);
    render({ virtOnly: true });
    var row = anchorRow(listEl, anchor.id);
    if (!row) return;
    var drift = row.getBoundingClientRect().top - listEl.getBoundingClientRect().top - anchor.off;
    if (Math.abs(drift) >= 0.5) listEl.scrollTop += drift;
  }

  function applyCatalogDelta(delta, keepAnchor) {
    var anchor = keepAnchor ? listAnchor() : null;
    var merged = mergeCatalogDelta(state.catalog, delta);
    state.catalog = merged.catalog;
    state.catalogRev = delta.revision;
    if (delta.catalog_etag) state.catalogEtag = delta.catalog_etag;
    var gone = Object.create(null);
    merged.touched.forEach(function (id) {
      gone[id] = true;
      delete rowHeights[id];
    });
    for (var key in rowHtmlCache) {
      if (gone[key.split("\u001f", 1)[0]]) delete rowHtmlCache[key];
    }
    filteredCacheKey = "";
    filteredCacheVal = null;
    baseFilterCacheKey = "";
    baseFilterCacheVal = null;
    // Same length/first/last would keep the typeahead index; edited titles need a rebuild.
    if (merged.updated && window.JHListSearch && JHListSearch.noteCatalog) JHListSearch.noteCatalog([]);
    liveDelta = null;
    liveDismissed = null;
    persistPortalSnapshot();
    render({ preserveDetail: !!state.selectedId && !gone[state.selectedId] });
    if (anchor) restoreListAnchor(anchor);
    paintLiveChip();
  }

  function syncCatalogDelta() {
    var since = state.catalogRev;
    return fetchCatalogDelta(since).then(function (d) {
      if (state.catalogRev !== since || state.catalogPartial) return { notModified: true };
      if (d.invalidate) {
        liveDelta = null;
        liveInvalidRev = d.revision;
        liveRefresh = liveDismissedRev == null || String(d.revision) !== String(liveDismissedRev);
        paintLiveChip();
        return { notModified: true, live: true };
      }
      var upserts = d.upserts || [];
      var removed = d.removed || [];
      if (!upserts.length && !removed.length) {
        state.catalogRev = d.revision;
        if (d.catalog_etag) state.catalogEtag = d.catalog_etag;
        liveDelta = null;
        liveDismissed = null;
        paintLiveChip();
        return { notModified: true };
      }
      var freshIds = newVisibleIds(upserts);
      var listEl = $("job-list");
      if (!freshIds.length && !deltaTouchesViewport(d)) {
        applyCatalogDelta(d, !!(listEl && listEl.scrollTop > 1));
        return { notModified: true, live: true };
      }
      d.freshIds = freshIds;
      d.fresh = freshIds.length;
      liveDelta = d;
      paintLiveChip();
      return { notModified: true, live: true };
    });
  }

  function applyPendingLive() {
    if (!liveDelta) return;
    var listEl = $("job-list");
    applyCatalogDelta(liveDelta, !!(listEl && listEl.scrollTop > 1));
  }

  // × only hides the chip. The waiting jobs stay pending (they land on Show, Refresh or
  // reload); the chip returns, with the full total, when a job it did not show arrives.
  function dismissLiveChip() {
    if (liveRefresh) {
      liveDismissedRev = liveInvalidRev;
      liveRefresh = false;
      paintLiveChip();
      return;
    }
    if (!liveDelta) return;
    liveDismissed = Object.create(null);
    (liveDelta.freshIds || []).forEach(function (id) {
      liveDismissed[id] = true;
    });
    paintLiveChip();
  }

  function refreshLiveCatalog() {
    var listEl = $("job-list");
    var anchor = listEl && listEl.scrollTop > 1 ? listAnchor() : null;
    liveRefresh = false;
    paintLiveChip();
    fetchCatalog()
      .then(function (res) {
        if (res && res.notModified) return;
        persistPortalSnapshot();
        render({ preserveDetail: !!state.selectedId });
        if (anchor) restoreListAnchor(anchor);
      })
      .catch(function () {
        liveRefresh = true;
        paintLiveChip();
      });
  }

  // Filters / search / queue changed while jobs wait behind the chip: recount, and
  // fold them in silently once none of them would show in the current list.
  function liveAfterRender() {
    if (!liveDelta) return;
    var ids = newVisibleIds(liveDelta.upserts || []);
    var n = ids.length;
    if (n !== liveDelta.fresh || ids.join("\u001f") !== (liveDelta.freshIds || []).join("\u001f")) {
      liveDelta.freshIds = ids;
      liveDelta.fresh = n;
      paintLiveChip();
    }
    if (n || deltaTouchesViewport(liveDelta)) return;
    var pending = liveDelta;
    setTimeout(function () {
      if (liveDelta !== pending) return;
      var listEl = $("job-list");
      applyCatalogDelta(pending, !!(listEl && listEl.scrollTop > 1));
    }, 0);
  }

  function paintLiveChip() {
    var slot = $("ux-banner-slot");
    if (!slot) return;
    var chip = $("live-chip");
    var n = liveDelta ? liveDelta.fresh || 0 : 0;
    if (!liveRefresh && (!liveDelta || liveChipCovered(liveDismissed, liveDelta.freshIds || []))) {
      if (chip) chip.hidden = true;
      slot.classList.remove("has-live");
      return;
    }
    if (!chip) {
      chip = document.createElement("div");
      chip.id = "live-chip";
      chip.className = "live-chip";
      chip.setAttribute("role", "status");
      slot.appendChild(chip);
    }
    var key = liveRefresh ? "refresh" : "n" + n;
    if (chip.getAttribute("data-paint") !== key) {
      chip.setAttribute("data-paint", key);
      chip.classList.toggle("is-refresh", liveRefresh);
      chip.classList.toggle("is-quiet", !liveRefresh && !n);
      var label = liveRefresh ? "Job list changed" : n ? n.toLocaleString("en-US") + (n === 1 ? " new job" : " new jobs") : "List updated";
      chip.innerHTML =
        '<span class="live-chip-n">' + label + "</span>" +
        (liveRefresh
          ? '<button type="button" class="live-chip-btn" data-live="refresh" aria-label="Refresh the job list">Refresh</button>'
          : '<button type="button" class="live-chip-btn" data-live="show" aria-label="' +
            (n ? "Show " + label : "Show list updates") + '">Show</button>') +
        '<button type="button" class="live-chip-x" data-live="dismiss" aria-label="Dismiss" title="Dismiss">×</button>';
    }
    chip.hidden = false;
    slot.classList.add("has-live");
  }

  function scheduleCatalogIdlePrefetch() {
    if (catalogIdleTimer) clearTimeout(catalogIdleTimer);
    catalogIdleTimer = setTimeout(function () {
      catalogIdleTimer = null;
      if (!state.user || !portalTabVisible()) return;
      if (!state.catalogPartial) return;
      ensureFullCatalog("idle-prefetch").catch(function () {});
    }, CATALOG_IDLE_PREFETCH_MS);
  }

  // First paint when catalog is empty: ~80 Open rows from the paginated
  // endpoint (~85 KB) instead of blocking on the full pre-gzipped catalog
  // (~1.1 MB). Full /api/u/catalog still arrives via syncAll for search/filter.
  function markFirstOpenRows() {
    if (perf.measures.first_open_rows_ms != null) return;
    var ms = perfMeasure("first_open_rows_ms", "boot_start");
    var listEl = $("job-list");
    perf.measures.first_open_row_count = listEl
      ? listEl.querySelectorAll(".job-row").length
      : 0;
    perf.measures.tti_proxy_ms = ms;
    perfMark("first_open_rows");
  }

  function scheduleExtrasIdle() {
    var run = function () {
      ensureExtras()
        .then(function () {
          // showAppView may have run before extras loaded; start bridge + j/k/f here.
          if (window.PortalExtras && PortalExtras.start) PortalExtras.start(uxBridge());
        })
        .catch(function () {});
    };
    if (typeof requestIdleCallback === "function") {
      requestIdleCallback(run, { timeout: 2500 });
    } else {
      setTimeout(run, 900);
    }
  }

  function finishBootChrome() {
    focusPortalJobLink();
    restoreMapView();
    armLiveSync();
    scheduleCatalogIdlePrefetch();
    scheduleExtrasIdle();
  }

  function refreshStateAfterPaint() {
    return fetchUserState()
      .then(function (res) {
        if (!res || res.notModified) return res;
        invalidateFilteredCache();
        render({ preserveDetail: true });
        return res;
      })
      .catch(function (err) {
        if (err && err.message === "unauthorized") throw err;
        return { ok: false };
      });
  }

  function fetchOpenPageFirstPaint() {
    if (state.catalog.length) return Promise.resolve({ skipped: true });
    return fetch("/api/u/jobs?queue=open&limit=" + PAGE_SIZE + "&offset=0", {
      credentials: "same-origin",
      cache: "no-store",
    })
      .then(function (r) {
        if (r.status === 401) throw new Error("unauthorized");
        if (!r.ok) return { ok: false };
        return r.json().then(function (data) {
          if (state.catalog.length && !state.catalogPartial) {
            return { ok: true, raced: true };
          }
          var jobs = Array.isArray(data.jobs) ? data.jobs : [];
          if (!jobs.length) return { ok: true, empty: true };
          state.catalog = jobs;
          state.catalogPartial = true;
          state.serverCounts = data.counts
            ? { open: data.counts.open, in_progress: (data.counts.in_progress || 0) + (data.counts.stuck || 0), applied: data.counts.applied }
            : null;
          if (data.revision != null) state.catalogRev = data.revision;
          render({ firstPaint: true });
          markFirstOpenRows();
          return { ok: true, painted: true, n: jobs.length };
        });
      })
      .catch(function (err) {
        if (err && err.message === "unauthorized") throw err;
        return { ok: false };
      });
  }

  function fetchUserState() {
    var headers = {};
    if (state.stateEtag) headers["If-None-Match"] = state.stateEtag;
    return fetch("/api/u/state", {
      credentials: "same-origin",
      headers: headers,
    }).then(function (r) {
      if (r.status === 304) return { notModified: true };
      if (r.status === 401) throw new Error("unauthorized");
      if (!r.ok) throw new Error("state error");
      var etag = r.headers.get("ETag");
      return r.json().then(function (data) {
        state.stateEtag = etag;
        state.statuses = (data && data.statuses) || {};
        return { notModified: false };
      });
    });
  }

  var AGE_TICK_MS = 30000;
  var liveSyncTimer = null;
  var liveSyncDelay = LIVE_SYNC_MS;
  var portalSyncFlight = null;
  var liveStampFlight = null;
  var ageTickTimer = null;
  var liveSyncStaleStreak = 0;
  var liveReturnStep = LIVE_RETURN_RECHECK_MS.length;
  var catalogIdleTimer = null;

  function portalTabVisible() {
    return document.visibilityState !== "hidden";
  }

  function stopLiveSync() {
    if (liveSyncTimer) {
      clearTimeout(liveSyncTimer);
      liveSyncTimer = null;
    }
  }

  function idleLiveSyncDelay(streak) {
    var n = typeof streak === "number" ? streak : 0;
    var factor = Math.pow(2, Math.min(3, Math.max(0, n)));
    return Math.min(LIVE_SYNC_MAX_MS, LIVE_SYNC_MS * factor);
  }

  function scheduleLiveSync(delayMs) {
    stopLiveSync();
    if (!state.user || !portalTabVisible()) return;
    var wait = typeof delayMs === "number" ? delayMs : liveSyncDelay;
    liveSyncTimer = setTimeout(runLiveSync, wait);
  }

  function fetchLiveStamp() {
    var headers = {};
    if (state.liveStampEtag) headers["If-None-Match"] = state.liveStampEtag;
    return fetch("/api/u/stamp", {
      credentials: "same-origin",
      headers: headers,
    }).then(function (r) {
      if (r.status === 304) return { notModified: true };
      if (r.status === 401) throw new Error("unauthorized");
      if (!r.ok) throw new Error("stamp error");
      var etag = r.headers.get("ETag");
      return r.json().then(function (data) {
        if (etag) state.liveStampEtag = etag;
        return {
          notModified: false,
          catalog_rev: data.catalog_rev,
          catalog_etag: data.catalog_etag || null,
          user_rev: data.user_rev,
          state_etag: data.state_etag || null,
        };
      });
    });
  }

  function runLiveSync() {
    liveSyncTimer = null;
    if (!state.user || !portalTabVisible()) return;
    if (portalSyncFlight || liveStampFlight) {
      scheduleLiveSync(LIVE_SYNC_MS);
      return;
    }
    liveStampFlight = fetchLiveStamp()
      .then(function (stamp) {
        if (!state.user) return { ok: true, changed: false };
        if (stamp && stamp.notModified) {
          return { ok: true, changed: false };
        }
        var needCatalog = false;
        var needState = false;
        if (stamp && stamp.catalog_etag) {
          if (!state.catalogEtag || stamp.catalog_etag !== state.catalogEtag) {
            // Match syncAll: never pull the full catalog while first-page partial
            // is still showing and nothing has asked for the full list yet.
            needCatalog = !!(state.catalogFullWanted || !state.catalogPartial);
          }
        }
        if (stamp && stamp.state_etag) {
          if (!state.stateEtag || stamp.state_etag !== state.stateEtag) needState = true;
        }
        if (!needCatalog && !needState) {
          return { ok: true, changed: false };
        }
        var listEl = $("job-list");
        var listTop = listEl ? listEl.scrollTop : 0;
        var tasks = [];
        if (needCatalog) tasks.push(canUseCatalogDelta() ? syncCatalogDelta() : fetchCatalog());
        else tasks.push(Promise.resolve({ notModified: true, skipped: true }));
        if (needState) tasks.push(fetchUserState());
        else tasks.push(Promise.resolve({ notModified: true, skipped: true }));
        return Promise.all(tasks).then(function (results) {
          var catalogSame = !!(results[0] && results[0].notModified);
          var stateSame = !!(results[1] && results[1].notModified);
          var changed = !(catalogSame && stateSame);
          if (changed) {
            invalidateFilteredCache();
            persistPortalSnapshot();
            render({
              preserveDetail: !catalogSame && stateSame && !!state.selectedId,
            });
            if (listEl) listEl.scrollTop = listTop;
          }
          return { ok: true, changed: changed || !!(results[0] && results[0].live) };
        });
      })
      .catch(function (err) {
        if (err && err.message === "unauthorized") {
          stopLiveSync();
          clearPortalSnapshots();
          state.user = null;
          state.liveStampEtag = null;
          state.meEtag = null;
          resetPortalLists();
          showAuthView();
          return { ok: false, unauthorized: true };
        }
        return { ok: false, changed: false };
      })
      .then(function (res) {
        liveStampFlight = null;
        if (!state.user) return res;
        if (res && res.unauthorized) return res;
        if (res && res.ok && res.changed === false && liveReturnStep < LIVE_RETURN_RECHECK_MS.length) {
          scheduleLiveSync(LIVE_RETURN_RECHECK_MS[liveReturnStep++]);
          return res;
        }
        liveReturnStep = LIVE_RETURN_RECHECK_MS.length;
        if (!res || !res.ok) {
          liveSyncStaleStreak = 0;
          liveSyncDelay = Math.min(LIVE_SYNC_MAX_MS, Math.max(liveSyncDelay * 2, LIVE_SYNC_MS * 2));
        } else if (res && res.changed === false) {
          liveSyncStaleStreak += 1;
          liveSyncDelay = idleLiveSyncDelay(liveSyncStaleStreak);
        } else {
          liveSyncStaleStreak = 0;
          liveSyncDelay = LIVE_SYNC_MS;
        }
        scheduleLiveSync(liveSyncDelay);
        return res;
      });
  }

  function paintRelativeAges() {
    var rows = document.querySelectorAll("#job-list .job-row[data-id]");
    for (var i = 0; i < rows.length; i++) {
      var row = rows[i];
      var el = row.querySelector(".job-age-rel");
      if (!el) continue;
      var job = catalogJob(row.getAttribute("data-id"));
      if (!job) continue;
      var age = listAge(job);
      if (!age || el.textContent === age) continue;
      el.textContent = age;
      el.setAttribute("title", age);
    }
    var detailAge = document.querySelector("#dossier .job-age-rel");
    if (!detailAge || !state.selectedId) return;
    var selected = catalogJob(state.selectedId);
    if (!selected) return;
    var next = listAge(selected);
    if (!next || detailAge.textContent === next) return;
    detailAge.textContent = next;
    detailAge.setAttribute("title", next);
  }

  function stopAgeTick() {
    if (ageTickTimer) {
      clearTimeout(ageTickTimer);
      ageTickTimer = null;
    }
  }

  function scheduleAgeTick() {
    stopAgeTick();
    if (!state.user || !portalTabVisible()) return;
    ageTickTimer = setTimeout(runAgeTick, AGE_TICK_MS);
  }

  function runAgeTick() {
    ageTickTimer = null;
    if (!state.user || !portalTabVisible()) return;
    paintRelativeAges();
    scheduleAgeTick();
  }

  function armLiveSync() {
    liveSyncDelay = LIVE_SYNC_MS;
    liveSyncStaleStreak = 0;
    liveReturnStep = LIVE_RETURN_RECHECK_MS.length;
    scheduleAgeTick();
    if (!state.user || !portalTabVisible()) return;
    if (liveSyncTimer || portalSyncFlight || liveStampFlight) return;
    scheduleLiveSync(LIVE_SYNC_MS);
  }

  function syncAll(manual) {
    if (portalSyncFlight) return portalSyncFlight;
    var listEl = $("job-list");
    var listTop = listEl ? listEl.scrollTop : 0;
    var wantCatalog = !!(manual || state.catalogFullWanted || !state.catalogPartial);
    var tasks = [fetchUserState()];
    if (wantCatalog) tasks.unshift(fetchCatalog());
    else tasks.unshift(Promise.resolve({ notModified: true, skipped: true }));
    portalSyncFlight = Promise.all(tasks)
      .then(function (results) {
        var catalogSame = !!(results[0] && results[0].notModified);
        var stateSame = !!(results[1] && results[1].notModified);
        var changed = !(catalogSame && stateSame);
        if (changed) state.liveStampEtag = null;
        if (changed || manual) {
          invalidateFilteredCache();
          persistPortalSnapshot();
          render({
            preserveDetail: !manual && !catalogSame && stateSame && !!state.selectedId,
          });
          if (!manual && listEl) listEl.scrollTop = listTop;
        }
        if (manual) {
          showToast(catalogSame && stateSame ? "Up to date (304 cached)" : "Jobs refreshed");
        }
        return { ok: true, changed: changed };
      })
      .catch(function (err) {
        if (err && err.message === "unauthorized") {
          stopLiveSync();
          clearPortalSnapshots();
          state.user = null;
          resetPortalLists();
          showAuthView();
          return { ok: false, unauthorized: true };
        }
        if (manual) showToast("Refresh failed");
        return { ok: false, changed: false };
      })
      .then(function (res) {
        portalSyncFlight = null;
        return res;
      });
    return portalSyncFlight;
  }

  function portalJobFromUrl() {
    try {
      return new URLSearchParams(window.location.search || "").get("job") || "";
    } catch (err) {
      return "";
    }
  }

  var jobLinkAttempt = 0;

  function jobLinkMiss() {
    if (state.selectedId) return;
    var pane = $("dossier");
    if (!pane) return;
    pane.innerHTML = '<div class="dossier-empty">That job is not in the Open list.</div>';
  }

  function focusPortalJobLink() {
    var id = portalJobFromUrl();
    if (!id) return;
    try {
      var url = new URL(window.location.href);
      if (url.searchParams.get("view") === "map") {
        url.searchParams.delete("view");
        history.replaceState({}, "", url.pathname + (url.search || "") + url.hash);
      }
    } catch (err) {}
    state.queue = "open";
    // First paint is only the Open page. A map job is usually past that page.
    if (!catalogJob(id)) {
      if (jobLinkAttempt >= 1) {
        jobLinkMiss();
        return;
      }
      jobLinkAttempt += 1;
      var timer = setTimeout(jobLinkMiss, 12000);
      fetchCatalog()
        .then(function (res) {
          clearTimeout(timer);
          if (res && !res.notModified) persistPortalSnapshot();
          focusPortalJobLink();
        })
        .catch(function () {
          clearTimeout(timer);
          jobLinkMiss();
        });
      return;
    }
    state.selectedId = id;
    document.body.classList.add("has-selected-job");
    function indexInFiltered() {
      var filtered = computeFiltered();
      for (var i = 0; i < filtered.list.length; i++) {
        if (filtered.list[i].id === id) return i;
      }
      return -1;
    }
    var idx = indexInFiltered();
    // Map opens ?job= in a new tab whose default filters may hide that pin.
    if (idx < 0) {
      state.query = "";
      state.region = "";
      state.workMode = "";
      state.source = "";
      state.yoe = "";
      state.posted = "";
      state.salary = "";
      state.postedAccuracy = "";
      state.apply = "";
      state.flags = "";
      state.hideClearance = false;
      state.hideYoe6 = false;
      state.hideCitizenship = false;
      state.hideManagement = false;
      state.hideNonUs = false;
      state.hideNonFt = false;
      state.hideAppliedCo = false;
      if (window.JHFilterDrawer && JHFilterDrawer.reset) {
        JHFilterDrawer.reset();
      } else if (window.JHFilterDrawer && JHFilterDrawer.defaults && JHFilterDrawer.state) {
        var blank = JHFilterDrawer.defaults();
        Object.keys(blank).forEach(function (key) {
          JHFilterDrawer.state[key] = blank[key];
        });
      }
      invalidateFilteredCache();
      syncFilterControls();
      // Opening a pinned job link is not a filter choice: keep the saved filters.
      markFiltersSaved();
      idx = indexInFiltered();
    }
    if (idx >= 0 && idx >= state.visibleLimit) state.visibleLimit = idx + 1;
    var listEl = $("job-list");
    if (idx >= 0 && listEl) listEl.scrollTop = Math.max(0, idx * ROW_EST_PX - 48);
    render();
    if (!listEl) return;
    var rows = listEl.querySelectorAll("[data-id]");
    for (var r = 0; r < rows.length; r++) {
      if (rows[r].getAttribute("data-id") === id && rows[r].scrollIntoView) {
        rows[r].scrollIntoView({ block: "nearest" });
        break;
      }
    }
  }

  // Portal cookies are DB-backed (survive process restarts). Only a real 401
  // means signed out. 502/network blips during web restarts must not clear the
  // session or force the sign-in screen — that was tonight's fake-logout bug.
  var portalAuthBootTimer = null;
  function fetchPortalAuthMe(attempt) {
    var n = typeof attempt === "number" ? attempt : 0;
    var headers = {};
    if (state.meEtag && state.user) headers["If-None-Match"] = state.meEtag;
    return fetch("/api/u/auth/me", {
      credentials: "same-origin",
      cache: "no-store",
      headers: headers,
    })
      .then(function (r) {
        var etag = r.headers.get("ETag");
        if (etag) state.meEtag = etag;
        if (r.status === 401) {
          state.meEtag = null;
          return { kind: "unauth" };
        }
        if (r.status === 304) {
          if (state.user) {
            return { kind: "ok", data: { authenticated: true, user: state.user }, notModified: true };
          }
          state.meEtag = null;
          if (n < 1) return fetchPortalAuthMe(n + 1);
          return { kind: "transient", status: 304 };
        }
        if (!r.ok) {
          if (n < 5) {
            return new Promise(function (resolve) {
              setTimeout(function () {
                resolve(fetchPortalAuthMe(n + 1));
              }, Math.min(4000, 200 * Math.pow(2, n)));
            });
          }
          return { kind: "transient", status: r.status };
        }
        return r.json().then(function (data) {
          return { kind: "ok", data: data };
        });
      })
      .catch(function () {
        if (n < 5) {
          return new Promise(function (resolve) {
            setTimeout(function () {
              resolve(fetchPortalAuthMe(n + 1));
            }, Math.min(4000, 200 * Math.pow(2, n)));
          });
        }
        return { kind: "transient" };
      });
  }

  function boot() {
    if (portalAuthBootTimer) {
      clearTimeout(portalAuthBootTimer);
      portalAuthBootTimer = null;
    }
    fetchPortalAuthMe(0).then(function (res) {
      if (res && res.kind === "ok" && res.data && res.data.authenticated && res.data.user && res.data.user.id != null) {
        adoptSignedInUser(res.data.user);
        var narrowed = restoreSavedFilters(res.data.user);
        restoreSeen(res.data.user);
        var painted = restorePortalSnapshot(res.data.user.id);
        showAppView();
        var firstPaint = firstPaintAfterAuth(painted, narrowed);
        // Paint rows before awaiting /api/u/state; extras load on idle (blaze-4).
        firstPaint
          .then(function () {
            return refreshStateAfterPaint().then(function () {
              finishBootChrome();
            });
          })
          .catch(function () {
            armLiveSync();
            scheduleCatalogIdlePrefetch();
            scheduleExtrasIdle();
          });
        return;
      }
      if (res && res.kind === "transient") {
        // Cookie may still be valid; web was likely restarting. Retry without
        // clearing snapshots or showing sign-in.
        portalAuthBootTimer = setTimeout(boot, 5000);
        return;
      }
      clearPortalSnapshots();
      showAuthView();
    });
  }

  /**
   * Snapshot catalog paints at once. Restored filters that narrow the list wait
   * for the full catalog: an 80-row first page filtered client-side would flash
   * a short list and then grow.
   */
  function firstPaintAfterAuth(painted, narrowed) {
    if (painted && state.catalog.length) {
      render({ firstPaint: true });
      markFirstOpenRows();
      return Promise.resolve({ painted: true, from: "snapshot" });
    }
    if (narrowed) {
      return ensureFullCatalog("restore")
        .then(function (res) {
          if (!state.catalog.length) return fetchOpenPageFirstPaint();
          markFirstOpenRows();
          return res;
        })
        .catch(function (err) {
          if (err && err.message === "unauthorized") throw err;
          return fetchOpenPageFirstPaint();
        });
    }
    return fetchOpenPageFirstPaint();
  }

  // Event bindings
  $("tab-signin").addEventListener("click", function () {
    setAuthTab("signin");
  });
  $("tab-signup").addEventListener("click", function () {
    setAuthTab("signup");
  });

  bindPasswordToggles();

  $("portal-auth-form").addEventListener("submit", function (e) {
    e.preventDefault();
    showAuthMsg("", "");
    var btn = $("auth-submit");
    btn.disabled = true;
    var endpoint =
      state.mode === "signup" ? "/api/u/auth/register" : "/api/u/auth/login";
    var body = {
      email: $("auth-email").value.trim(),
      password: $("auth-password").value,
    };
    if (state.mode === "signup") {
      body.display_name = $("auth-name").value.trim();
    }

    fetch(endpoint, {
      method: "POST",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    })
      .then(function (r) {
        return r.json().then(function (d) {
          return { ok: r.ok, status: r.status, data: d };
        });
      })
      .then(function (res) {
        btn.disabled = false;
        if (!res.ok) {
          showAuthMsg((res.data && res.data.error) || "Authentication failed", "error");
          return;
        }
        if (res.data.verification_required) {
          showAuthMsg(
            "Account created! Check your email to verify your address before signing in.",
            "info"
          );
          setAuthTab("signin");
          return;
        }
        if (!res.data.user || res.data.user.id == null) {
          showAuthMsg("Authentication failed", "error");
          return;
        }
        adoptSignedInUser(res.data.user);
        var narrowed = restoreSavedFilters(res.data.user);
        restoreSeen(res.data.user);
        var painted = restorePortalSnapshot(res.data.user.id);
        $("auth-password").value = "";
        showAppView();
        var firstPaint = firstPaintAfterAuth(painted, narrowed);
        firstPaint
          .then(function () {
            return refreshStateAfterPaint().then(function () {
              finishBootChrome();
            });
          })
          .catch(function () {
            armLiveSync();
            scheduleCatalogIdlePrefetch();
            scheduleExtrasIdle();
          });
      })
      .catch(function () {
        btn.disabled = false;
        showAuthMsg("Network error. Please try again.", "error");
      });
  });

  $("portal-signout").addEventListener("click", function () {
    // Save pending filters and opened-job marks while the cookie is still valid.
    Promise.all([flushFiltersSave(), flushSeen(false)]).then(function () {
      filtersReady = false;
      return fetch("/api/u/auth/logout", {
        method: "POST",
        credentials: "same-origin",
        headers: { "Content-Type": "application/json" },
        body: "{}",
      });
    }).finally(function () {
      clearPortalSnapshots();
      state.user = null;
      clearSeenState();
      if (window.PortalExtras && PortalExtras.clearOnlyNew) PortalExtras.clearOnlyNew();
      clearPortalFilters({ quiet: true });
      resetPortalLists();
      paintResume(null);
      showAuthView();
    });
  });

  function uploadPortalResume(file) {
    if (!file) return;
    var lower = String(file.name || "").toLowerCase();
    var allowed = lower.endsWith(".pdf") || lower.endsWith(".docx");
    if (!allowed) {
      showToast("PDF or DOCX only");
      return;
    }
    if (file.size > 5 * 1024 * 1024) {
      showToast("Resume must be 5 MB or smaller");
      return;
    }
    var body = new FormData();
    body.append("resume", file, file.name);
    var action = $("portal-resume-action");
    var settingsAction = $("portal-settings-resume-action");
    if (action) action.textContent = "Uploading";
    if (settingsAction) settingsAction.textContent = "Uploading";
    fetch("/api/u/resume", {
      method: "POST",
      credentials: "same-origin",
      body: body,
    })
      .then(function (r) {
        return r.json().then(function (data) {
          return { ok: r.ok, data: data };
        }).catch(function () {
          return { ok: false, data: {} };
        });
      })
      .then(function (res) {
        if (!res.ok || !res.data.resume) {
          showToast((res.data && res.data.error) || "Upload failed");
          loadPortalResume();
          return;
        }
        paintResume(res.data.resume);
        showToast("Resume saved");
      })
      .catch(function () {
        showToast("Upload failed");
        loadPortalResume();
      });
  }
  var resumeInput = $("portal-resume-file");
  if (resumeInput) {
    resumeInput.addEventListener("change", function () {
      var file = resumeInput.files && resumeInput.files[0];
      resumeInput.value = "";
      uploadPortalResume(file);
    });
  }
  var resumeRemove = $("portal-resume-remove");
  if (resumeRemove) {
    resumeRemove.addEventListener("click", function () {
      fetch("/api/u/resume", { method: "DELETE", credentials: "same-origin" })
        .then(function (r) {
          if (!r.ok) throw new Error("remove");
          paintResume(null);
          showToast("Resume removed");
        })
        .catch(function () {
          showToast("Could not remove resume");
        });
    });
  }

  document.querySelectorAll(".queue-tab").forEach(function (tab) {
    tab.addEventListener("click", function () {
      state.queue = tab.getAttribute("data-queue") || "open";
      state.visibleLimit = PAGE_SIZE;
      state.selectedId = null;
      document.querySelectorAll(".queue-tab").forEach(function (t) {
        t.classList.toggle("active", t === tab);
      });
      render();
      if (state.catalogPartial) ensureFullCatalog("queue").catch(function () {});
    });
  });

  var FILTERS_HOVER_MS = 667;
  var filtersHoverTimer = null;
  function drawerFilterMode() {
    return !!(document.body && document.body.classList.contains("jh-fd"));
  }
  function setFiltersOpen(open) {
    if (!portalFilters || !portalFiltersToggle) return;
    if (filtersHoverTimer) {
      clearTimeout(filtersHoverTimer);
      filtersHoverTimer = null;
    }
    portalFilters.classList.toggle("open", !!open);
    portalFiltersToggle.setAttribute("aria-expanded", open ? "true" : "false");
  }

  var portalFilters = $("list-filters");
  var portalFiltersToggle = $("filters-toggle");
  if (portalFilters && portalFiltersToggle) {
    portalFiltersToggle.addEventListener("click", function (e) {
      e.stopPropagation();
      setFiltersOpen(!portalFilters.classList.contains("open"));
    });
    portalFilters.addEventListener("mouseenter", function () {
      /* Side drawer is click-to-open; hover would fight fixed-panel hit boxes. */
      if (drawerFilterMode()) return;
      if (filtersHoverTimer) clearTimeout(filtersHoverTimer);
      filtersHoverTimer = setTimeout(function () {
        filtersHoverTimer = null;
        setFiltersOpen(true);
      }, FILTERS_HOVER_MS);
    });
    portalFilters.addEventListener("mouseleave", function () {
      if (drawerFilterMode()) return;
      setFiltersOpen(false);
    });
    document.addEventListener("click", function (e) {
      if (!portalFilters.contains(e.target)) setFiltersOpen(false);
    });
    var filtersBackdrop = $("filters-mobile-backdrop");
    if (filtersBackdrop) {
      filtersBackdrop.addEventListener("click", function () {
        setFiltersOpen(false);
      });
    }
  }

  var searchTimer = null;
  var searchComposing = false;
  function flushSearch() {
    if (searchTimer) clearTimeout(searchTimer);
    searchTimer = null;
    var box = $("search");
    if (typeof window.__jhSearchQuery === "function") {
      state.query = window.__jhSearchQuery() || "";
    } else {
      state.query = box ? (box.value || "") : state.query;
    }
    state.visibleLimit = PAGE_SIZE;
    if (window.JHListSearch && JHListSearch.markPending) JHListSearch.markPending(false);
    var needFull = !!String(state.query || "").trim();
    var go = needFull ? ensureFullCatalog("search") : Promise.resolve();
    go.then(function () {
      // Query-only: keep baseFilterCache buckets; final cache misses via signature.
      filteredCacheKey = "";
      filteredCacheVal = null;
      rowHtmlCache = Object.create(null);
      render();
    }).catch(function () {
      filteredCacheKey = "";
      filteredCacheVal = null;
      rowHtmlCache = Object.create(null);
      render();
    });
  }
  function scheduleSearch() {
    if (window.JHListSearch && JHListSearch.markPending) JHListSearch.markPending(true);
    if (searchTimer) clearTimeout(searchTimer);
    searchTimer = setTimeout(flushSearch, 180);
  }
  var searchBox = $("search");
  if (searchBox) {
    searchBox.addEventListener("compositionstart", function () { searchComposing = true; });
    searchBox.addEventListener("compositionend", function () {
      searchComposing = false;
      scheduleSearch();
    });
    searchBox.addEventListener("input", function (e) {
      if (searchComposing || e.isComposing) return;
      scheduleSearch();
    });
  }
  window.__jhSearchFlush = flushSearch;
  // Findbar typeahead: load full catalog once on first focus, then suggest from memory.
  window.__jhEnsureCatalog = function (reason) {
    return ensureFullCatalog(reason || "search-focus").then(function (res) {
      if (window.JHListSearch && JHListSearch.noteCatalog) JHListSearch.noteCatalog(state.catalog);
      if (window.__jhSuggestRefresh) window.__jhSuggestRefresh();
      return res;
    });
  };

  var filterRenderTimer = null;
  function scheduleFilterRender() {
    if (filterRenderTimer) clearTimeout(filterRenderTimer);
    filterRenderTimer = setTimeout(function () {
      filterRenderTimer = null;
      invalidateFilteredCache();
      render();
    }, 50);
  }
  function onPortalFilter(id, apply) {
    var el = $(id);
    if (!el) return;
    el.addEventListener("change", function () {
      apply(el.value || "");
      state.visibleLimit = PAGE_SIZE;
      /* Drawer batches selects then calls __jhSearchFlush once (blaze-1). */
      if (window.__jhFilterBatch) return;
      scheduleFilterRender();
    });
  }
  onPortalFilter("region-filter", function (v) { state.region = v; });
  onPortalFilter("work-mode-filter", function (v) { state.workMode = v; });
  onPortalFilter("source-filter", function (v) { state.source = v; });
  onPortalFilter("yoe-filter", function (v) { state.yoe = v; });
  onPortalFilter("date-filter", function (v) { state.posted = v; });
  onPortalFilter("salary-filter", function (v) { state.salary = v; });
  onPortalFilter("posted-accuracy-filter", function (v) { state.postedAccuracy = v; });
  onPortalFilter("apply-filter", function (v) { state.apply = v; });
  onPortalFilter("flags-filter", function (v) { state.flags = v; });
  function onPortalHide(id, assign) {
    var el = $(id);
    if (!el) return;
    el.addEventListener("change", function () {
      assign(!!el.checked);
      state.visibleLimit = PAGE_SIZE;
      if (window.__jhFilterBatch) return;
      scheduleFilterRender();
    });
  }
  onPortalHide("hide-clearance", function (v) { state.hideClearance = v; });
  onPortalHide("hide-yoe6", function (v) { state.hideYoe6 = v; });
  onPortalHide("hide-citizenship", function (v) { state.hideCitizenship = v; });
  onPortalHide("hide-management", function (v) { state.hideManagement = v; });
  onPortalHide("hide-non-us", function (v) { state.hideNonUs = v; });
  onPortalHide("hide-non-ft", function (v) { state.hideNonFt = v; });
  onPortalHide("hide-applied-co", function (v) { state.hideAppliedCo = v; });

  var todayFilterBtn = $("filters-today");
  if (todayFilterBtn) todayFilterBtn.addEventListener("click", applyTodayFilters);
  var clearFiltersBtn = $("filters-popover-clear");
  if (clearFiltersBtn) clearFiltersBtn.addEventListener("click", clearPortalFilters);

  $("portal-refresh").addEventListener("click", function () {
    syncAll(true);
  });

  var liveSlotEl = $("ux-banner-slot");
  if (liveSlotEl) {
    liveSlotEl.addEventListener("click", function (e) {
      var btn = e.target.closest && e.target.closest("[data-live]");
      if (!btn) return;
      var act = btn.getAttribute("data-live");
      if (act === "show") applyPendingLive();
      else if (act === "dismiss") dismissLiveChip();
      else refreshLiveCatalog();
    });
  }

  function setMobileList(open) {
    document.body.classList.toggle("mobile-list-open", !!open);
    var toggle = $("mobile-list-toggle");
    if (toggle) toggle.setAttribute("aria-expanded", open ? "true" : "false");
  }

  var listToggle = $("mobile-list-toggle");
  if (listToggle) {
    listToggle.addEventListener("click", function () {
      setMobileList(!document.body.classList.contains("mobile-list-open"));
    });
  }
  var listBackdrop = $("mobile-list-backdrop");
  if (listBackdrop) {
    listBackdrop.addEventListener("click", function () {
      setMobileList(false);
    });
  }

  $("job-list").addEventListener("click", function (e) {
    if (e.target.closest("a")) return;
    var moreBtn = e.target.closest("#portal-load-more");
    if (moreBtn) {
      state.visibleLimit += PAGE_SIZE;
      ensureFullCatalog("load-more")
        .catch(function () {})
        .then(function () {
          invalidateFilteredCache();
          render();
        });
      return;
    }
    var item = e.target.closest(".job-row[data-id]");
    if (!item) return;
    state.selectedId = item.getAttribute("data-id");
    document.body.classList.add("has-selected-job");
    setMobileList(false);
    render();
  });

  // ---- Cropped list titles: one shared tooltip, 10 ms after the pointer lands ----
  // The title text is already in the row for screen readers; the tip is visual only.
  var TTL_TIP_DELAY_MS = 10;
  var TTL_TIP_MARGIN = 8;
  var ttlTip = null;
  var ttlTipFor = null;
  var ttlTipPending = null;
  var ttlTipTimer = 0;

  function ttlCropped(ttl) {
    return ttl.scrollWidth > ttl.clientWidth;
  }

  function hideTtlTip() {
    if (ttlTipTimer) clearTimeout(ttlTipTimer);
    ttlTipTimer = 0;
    ttlTipPending = null;
    if (ttlTipFor) ttlTipFor.removeAttribute("aria-describedby");
    ttlTipFor = null;
    if (ttlTip && !ttlTip.hidden) ttlTip.hidden = true;
  }

  function showTtlTip(ttl) {
    if (!ttl.isConnected || !ttlCropped(ttl)) return;
    if (!ttlTip) {
      ttlTip = document.createElement("div");
      ttlTip.id = "jh-ttl-tip";
      ttlTip.className = "jh-ttl-tip";
      ttlTip.setAttribute("role", "tooltip");
      ttlTip.hidden = true;
      document.body.appendChild(ttlTip);
    }
    ttlTip.textContent = ttl.textContent;
    ttlTip.style.left = "0px";
    ttlTip.style.top = "0px";
    ttlTip.hidden = false;
    var r = ttl.getBoundingClientRect();
    var w = ttlTip.offsetWidth;
    var h = ttlTip.offsetHeight;
    var vw = document.documentElement.clientWidth;
    var vh = document.documentElement.clientHeight;
    var left = Math.max(TTL_TIP_MARGIN, Math.min(r.left - 9, vw - w - TTL_TIP_MARGIN));
    var top = r.bottom + 4;
    if (top + h > vh - TTL_TIP_MARGIN) top = r.top - 4 - h;
    top = Math.max(TTL_TIP_MARGIN, top);
    ttlTip.style.left = Math.round(left) + "px";
    ttlTip.style.top = Math.round(top) + "px";
    ttl.setAttribute("aria-describedby", ttlTip.id);
    ttlTipFor = ttl;
  }

  $("job-list").addEventListener("pointerover", function (e) {
    if (e.pointerType === "touch") return;
    var ttl = e.target.closest && e.target.closest(".ttl");
    if (!ttl || ttl === ttlTipFor || ttl === ttlTipPending) return;
    hideTtlTip();
    if (!ttlCropped(ttl)) return;
    ttlTipPending = ttl;
    ttlTipTimer = setTimeout(function () {
      ttlTipTimer = 0;
      ttlTipPending = null;
      showTtlTip(ttl);
    }, TTL_TIP_DELAY_MS);
  });
  $("job-list").addEventListener("pointerout", function (e) {
    var ttl = e.target.closest && e.target.closest(".ttl");
    if (!ttl || (e.relatedTarget && ttl.contains(e.relatedTarget))) return;
    if (ttl === ttlTipFor || ttl === ttlTipPending) hideTtlTip();
  });
  document.addEventListener(
    "scroll",
    function () {
      if (ttlTipFor || ttlTipTimer) hideTtlTip();
    },
    { capture: true, passive: true }
  );
  document.addEventListener(
    "pointerdown",
    function () {
      if (ttlTipFor || ttlTipTimer) hideTtlTip();
    },
    true
  );
  document.addEventListener("keydown", function (e) {
    if (e.key === "Escape" && (ttlTipFor || ttlTipTimer)) hideTtlTip();
  });
  window.addEventListener("blur", function () {
    if (ttlTipFor || ttlTipTimer) hideTtlTip();
  });

  $("dossier").addEventListener("click", function (e) {
    var select = e.target.closest("[data-select-id]");
    if (select) {
      state.selectedId = select.getAttribute("data-select-id");
      document.body.classList.add("has-selected-job");
      render();
      return;
    }
    var act = e.target.closest("[data-act]");
    if (act) {
      var kind = act.getAttribute("data-act");
      var actId = act.getAttribute("data-job-id");
      if (kind === "copy-jd") copyJobDescription(actId);
      else if (kind === "copy-link") copyApplyLink(actId);
      else if (kind === "same-co") {
        if (state.sameCoFor === actId) state.sameCoFor = null;
        else {
          state.sameCoFor = actId;
          state.sameCoPage = 1;
        }
        render();
      } else if (kind === "roles-page") {
        var nextPage = parseInt(act.getAttribute("data-page"), 10);
        if (nextPage > 0) state.sameCoPage = nextPage;
        render();
      }
      return;
    }
    var btn = e.target.closest(".status-btn");
    if (!btn) return;
    var jid = btn.getAttribute("data-job-id");
    var st = btn.getAttribute("data-st");
    if (jid && st) updateJobStatus(jid, st);
  });

  var PROFILE_QUEUE_KEY = "jh-portal-default-queue";
  var PROFILE_DENSITY_KEY = "jh-portal-density";
  var PROFILE_REGION_KEY = "jh-portal-default-region";
  var PROFILE_QUEUES = ["open", "in_progress", "applied"];
  var profileMenu = $("profile-menu");
  var profileSymbol = $("profile-symbol");

  function setProfileOpen(open) {
    if (!profileMenu) return;
    profileMenu.classList.toggle("open", !!open);
    if (profileSymbol) profileSymbol.setAttribute("aria-expanded", open ? "true" : "false");
  }

  function applyDensity(mode, persist) {
    var compact = mode === "compact";
    var app = $("portal-app");
    if (app) app.classList.toggle("density-compact", compact);
    var btn = $("portal-density");
    if (btn) btn.setAttribute("aria-pressed", compact ? "true" : "false");
    var label = $("portal-density-label");
    if (label) label.textContent = compact ? "Compact" : "Comfortable";
    var settingsDensity = $("portal-settings-density");
    if (settingsDensity) settingsDensity.value = compact ? "compact" : "comfortable";
    if (persist) {
      try {
        localStorage.setItem(PROFILE_DENSITY_KEY, compact ? "compact" : "comfortable");
      } catch (err) { /* ignore */ }
    }
  }

  try {
    var savedQueue = localStorage.getItem(PROFILE_QUEUE_KEY);
    if (savedQueue === "stuck") {
      savedQueue = "in_progress";
      try { localStorage.setItem(PROFILE_QUEUE_KEY, savedQueue); } catch (err) { /* ignore */ }
    }
    if (PROFILE_QUEUES.indexOf(savedQueue) >= 0) {
      state.queue = savedQueue;
      document.querySelectorAll(".queue-tab").forEach(function (t) {
        t.classList.toggle("active", t.getAttribute("data-queue") === savedQueue);
      });
      var queueSel = $("portal-default-queue");
      if (queueSel) queueSel.value = savedQueue;
      var settingsQueue = $("portal-settings-queue");
      if (settingsQueue) settingsQueue.value = savedQueue;
    }
    var savedRegion = localStorage.getItem(PROFILE_REGION_KEY);
    if (savedRegion === "" || savedRegion === "us" || savedRegion === "india") {
      state.region = savedRegion;
      var regionFilter = $("region-filter");
      if (regionFilter) regionFilter.value = savedRegion;
      var settingsRegion = $("portal-settings-region");
      if (settingsRegion) settingsRegion.value = savedRegion;
    }
    applyDensity(localStorage.getItem(PROFILE_DENSITY_KEY) === "compact" ? "compact" : "comfortable", false);
  } catch (err) { /* ignore */ }

  if (profileSymbol) {
    profileSymbol.addEventListener("click", function (e) {
      e.stopPropagation();
      var coarse = window.matchMedia && window.matchMedia("(max-width: 900px)").matches;
      if (coarse) setProfileOpen(!profileMenu.classList.contains("open"));
      else setProfileOpen(true);
    });
  }
  document.addEventListener("click", function (e) {
    if (profileMenu && !profileMenu.contains(e.target)) setProfileOpen(false);
  });
  document.addEventListener("keydown", function (e) {
    if (e.key !== "Escape") return;
    setProfileOpen(false);
    setFiltersOpen(false);
    ["portal-about-dialog", "portal-contact-dialog"].forEach(function (id) {
      var sheet = $(id);
      if (sheet && sheet.open && sheet.close) sheet.close();
    });
  });

  var densityBtn = $("portal-density");
  if (densityBtn) {
    densityBtn.addEventListener("click", function () {
      var compact = !$("portal-app").classList.contains("density-compact");
      applyDensity(compact ? "compact" : "comfortable", true);
    });
  }
  var queuePref = $("portal-default-queue");
  if (queuePref) {
    queuePref.addEventListener("change", function () {
      var next = queuePref.value;
      if (PROFILE_QUEUES.indexOf(next) < 0) return;
      try { localStorage.setItem(PROFILE_QUEUE_KEY, next); } catch (err) { /* ignore */ }
      var settingsQueueLive = $("portal-settings-queue");
      if (settingsQueueLive && settingsQueueLive.value !== next) settingsQueueLive.value = next;
      state.queue = next;
      state.visibleLimit = PAGE_SIZE;
      document.querySelectorAll(".queue-tab").forEach(function (t) {
        t.classList.toggle("active", t.getAttribute("data-queue") === next);
      });
      render();
    });
  }
  function openSheet(id) {
    var sheet = $(id);
    setProfileOpen(false);
    if (sheet && sheet.showModal && !sheet.open) sheet.showModal();
  }
  var aboutBtn = $("portal-about");
  if (aboutBtn) aboutBtn.addEventListener("click", function () { openSheet("portal-about-dialog"); });
  var contactBtn = $("portal-contact");
  if (contactBtn) contactBtn.addEventListener("click", function () { openSheet("portal-contact-dialog"); });

  function settingsHashOn() {
    return (window.location.hash || "") === "#settings";
  }

  function applySettingsRoute() {
    var panel = $("portal-settings");
    var body = $("ops-body");
    var on = settingsHashOn();
    if (panel) panel.hidden = !on;
    if (body) body.hidden = !!on;
    if (on) {
      paintSettingsAccount();
      paintThemePicker();
      loadPortalResume();
    }
  }

  function paintSettingsAccount() {
    var user = state.user || {};
    var nameInput = $("portal-settings-name");
    var emailInput = $("portal-settings-email");
    if (nameInput && document.activeElement !== nameInput) {
      nameInput.value = user.display_name ? String(user.display_name) : "";
    }
    if (emailInput) emailInput.value = user.email ? String(user.email) : "";
  }

  function paintThemePicker() {
    var cur = "classic";
    if (window.JHTheme && window.JHTheme.get) cur = window.JHTheme.get();
    else cur = document.documentElement.getAttribute("data-theme") || "classic";
    document.querySelectorAll("[data-theme-choice]").forEach(function (btn) {
      var on = btn.getAttribute("data-theme-choice") === cur;
      btn.setAttribute("aria-pressed", on ? "true" : "false");
      btn.classList.toggle("active", on);
    });
  }

  function setSettingsMsg(id, text, kind) {
    var el = $(id);
    if (!el) return;
    if (!text) {
      el.classList.add("hidden");
      el.textContent = "";
      return;
    }
    el.textContent = text;
    el.className = "auth-msg " + (kind === "info" ? "info" : "error");
    el.classList.remove("hidden");
  }

  function openAccountSettings() {
    setProfileOpen(false);
    if (window.location.hash !== "#settings") window.location.hash = "settings";
    else applySettingsRoute();
  }

  var accountSettingsBtn = $("portal-account-settings");
  if (accountSettingsBtn) {
    accountSettingsBtn.addEventListener("click", function (e) {
      e.preventDefault();
      openAccountSettings();
    });
  }
  var settingsBack = $("portal-settings-back");
  if (settingsBack) {
    settingsBack.addEventListener("click", function () {
      if (window.location.hash) history.pushState("", document.title, window.location.pathname + window.location.search);
      applySettingsRoute();
    });
  }
  window.addEventListener("hashchange", applySettingsRoute);
  window.addEventListener("jh-theme-change", paintThemePicker);

  var themePicker = $("portal-settings-themes");
  if (themePicker) {
    themePicker.addEventListener("click", function (e) {
      var btn = e.target.closest("[data-theme-choice]");
      if (!btn || !window.JHTheme || !window.JHTheme.set) return;
      window.JHTheme.set(btn.getAttribute("data-theme-choice"));
      paintThemePicker();
    });
  }
  var settingsDensitySel = $("portal-settings-density");
  if (settingsDensitySel) {
    settingsDensitySel.addEventListener("change", function () {
      applyDensity(settingsDensitySel.value === "compact" ? "compact" : "comfortable", true);
    });
  }
  var settingsQueueSel = $("portal-settings-queue");
  if (settingsQueueSel) {
    settingsQueueSel.addEventListener("change", function () {
      var next = settingsQueueSel.value;
      if (PROFILE_QUEUES.indexOf(next) < 0) return;
      try { localStorage.setItem(PROFILE_QUEUE_KEY, next); } catch (err) { /* ignore */ }
      var pop = $("portal-default-queue");
      if (pop && pop.value !== next) pop.value = next;
      state.queue = next;
      state.visibleLimit = PAGE_SIZE;
      document.querySelectorAll(".queue-tab").forEach(function (t) {
        t.classList.toggle("active", t.getAttribute("data-queue") === next);
      });
      render();
    });
  }
  var settingsRegionSel = $("portal-settings-region");
  if (settingsRegionSel) {
    settingsRegionSel.addEventListener("change", function () {
      var next = settingsRegionSel.value;
      if (next !== "" && next !== "us" && next !== "india") return;
      state.region = next;
      try { localStorage.setItem(PROFILE_REGION_KEY, next); } catch (err) { /* ignore */ }
      var filter = $("region-filter");
      if (filter) filter.value = next;
      syncDrawerFromPortal();
      state.visibleLimit = PAGE_SIZE;
      render();
    });
  }

  var nameForm = $("portal-settings-name-form");
  if (nameForm) {
    nameForm.addEventListener("submit", function (e) {
      e.preventDefault();
      setSettingsMsg("portal-settings-name-msg", "", "");
      var save = $("portal-settings-name-save");
      if (save) save.disabled = true;
      fetch("/api/u/auth/me", {
        method: "PATCH",
        credentials: "same-origin",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ display_name: $("portal-settings-name").value }),
      })
        .then(function (r) {
          return r.json().then(function (data) { return { ok: r.ok, data: data }; });
        })
        .then(function (res) {
          if (save) save.disabled = false;
          if (!res.ok || !res.data.user) {
            setSettingsMsg("portal-settings-name-msg", (res.data && res.data.error) || "Could not save name", "error");
            return;
          }
          state.user = res.data.user;
          paintProfile();
          paintSettingsAccount();
          setSettingsMsg("portal-settings-name-msg", "Name saved", "info");
        })
        .catch(function () {
          if (save) save.disabled = false;
          setSettingsMsg("portal-settings-name-msg", "Could not save name", "error");
        });
    });
  }
  var passwordForm = $("portal-settings-password-form");
  if (passwordForm) {
    passwordForm.addEventListener("submit", function (e) {
      e.preventDefault();
      setSettingsMsg("portal-settings-password-msg", "", "");
      var save = $("portal-settings-password-save");
      if (save) save.disabled = true;
      fetch("/api/u/auth/password", {
        method: "POST",
        credentials: "same-origin",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          current_password: $("portal-settings-current-password").value,
          new_password: $("portal-settings-new-password").value,
        }),
      })
        .then(function (r) {
          return r.json().then(function (data) { return { ok: r.ok, data: data }; }).catch(function () {
            return { ok: false, data: {} };
          });
        })
        .then(function (res) {
          if (save) save.disabled = false;
          if (!res.ok) {
            setSettingsMsg("portal-settings-password-msg", (res.data && res.data.error) || "Could not change password", "error");
            return;
          }
          $("portal-settings-current-password").value = "";
          $("portal-settings-new-password").value = "";
          setSettingsMsg("portal-settings-password-msg", "Password updated", "info");
        })
        .catch(function () {
          if (save) save.disabled = false;
          setSettingsMsg("portal-settings-password-msg", "Could not change password", "error");
        });
    });
  }

  var settingsResumeFile = $("portal-settings-resume-file");
  if (settingsResumeFile) {
    settingsResumeFile.addEventListener("change", function () {
      var file = settingsResumeFile.files && settingsResumeFile.files[0];
      settingsResumeFile.value = "";
      uploadPortalResume(file);
    });
  }
  var settingsResumeRemove = $("portal-settings-resume-remove");
  if (settingsResumeRemove) {
    settingsResumeRemove.addEventListener("click", function () {
      fetch("/api/u/resume", { method: "DELETE", credentials: "same-origin" })
        .then(function (r) {
          if (!r.ok) throw new Error("remove");
          paintResume(null);
          showToast("Resume removed");
        })
        .catch(function () {
          showToast("Could not remove resume");
        });
    });
  }
  var settingsSignout = $("portal-settings-signout");
  if (settingsSignout) {
    settingsSignout.addEventListener("click", function () {
      var pop = $("portal-signout");
      if (pop) pop.click();
    });
  }
  var settingsSignoutAll = $("portal-settings-signout-all");
  if (settingsSignoutAll) {
    settingsSignoutAll.addEventListener("click", function () {
      fetch("/api/u/auth/logout-all", {
        method: "POST",
        credentials: "same-origin",
        headers: { "Content-Type": "application/json" },
        body: "{}",
      }).finally(function () {
        clearPortalSnapshots();
        state.user = null;
        resetPortalLists();
        paintResume(null);
        if (window.location.hash) history.pushState("", document.title, window.location.pathname + window.location.search);
        showAuthView();
      });
    });
  }
  var settingsAbout = $("portal-settings-about-link");
  if (settingsAbout) settingsAbout.addEventListener("click", function () { openSheet("portal-about-dialog"); });
  var settingsContact = $("portal-settings-contact-link");
  if (settingsContact) settingsContact.addEventListener("click", function () { openSheet("portal-contact-dialog"); });

  window.addEventListener("pagehide", function () { flushSeen(true); });
  document.addEventListener("visibilitychange", function () {
    if (!state.user) return;
    if (!portalTabVisible()) {
      flushSeen(true);
      stopLiveSync();
      stopAgeTick();
      return;
    }
    stopLiveSync();
    paintRelativeAges();
    scheduleAgeTick();
    liveSyncStaleStreak = 0;
    liveSyncDelay = LIVE_SYNC_MS;
    liveReturnStep = 0;
    runLiveSync();
  });

  var mapToggle = $("map-toggle");
  var mapBoundOnce = false;
  function bindPortalMap() {
    return ensureFullCatalog("map")
      .catch(function () {})
      .then(function () {
        return ensureMapTools();
      })
      .then(function () {
        if (!window.JobsMap) throw new Error("map missing");
        JobsMap.bind({
          button: mapToggle,
          getJobs: function () {
            return computeFiltered().list;
          },
          onSelect: function (id) {
            state.selectedId = id;
            JobsMap.close();
            render();
          },
        });
        mapBoundOnce = true;
      });
  }
  function mapViewInUrl() {
    return /(?:^|[?&])view=map(?:&|$)/.test(window.location.search || "");
  }
  // Reload or history entry on ?view=map before map tools loaded: bind() opens it from the URL.
  function restoreMapView() {
    if (mapBoundOnce || !mapToggle || !state.user || !mapViewInUrl()) return;
    bindPortalMap().catch(function () {
      showToast("Map failed to load");
    });
  }
  window.addEventListener("popstate", restoreMapView);
  if (mapToggle) {
    mapToggle.addEventListener("click", function (e) {
      if (mapBoundOnce && window.JobsMap) return;
      e.preventDefault();
      e.stopImmediatePropagation();
      var openAfterBind = !mapViewInUrl();
      bindPortalMap()
        .then(function () {
          if (openAfterBind && typeof JobsMap.toggle === "function") JobsMap.toggle();
        })
        .catch(function () {
          showToast("Map failed to load");
        });
    }, true);
  }

  var listVirtTimer = null;
  var jobListEl = $("job-list");
  if (jobListEl) {
    jobListEl.addEventListener("scroll", function () {
      if (listVirtTimer) return;
      var schedule = typeof requestAnimationFrame === "function" ? requestAnimationFrame : function (fn) {
        return setTimeout(fn, 16);
      };
      listVirtTimer = schedule(function () {
        listVirtTimer = null;
        listVirtOnly = true;
        render({ virtOnly: true });
      });
    }, { passive: true });
  }

  // Filter controls that need the full catalog (region/source chips, non-default filters).
  function onFilterNeedsCatalog() {
    ensureFullCatalog("filter").catch(function () {});
  }
  ["work-mode-filter", "source-filter", "yoe-filter", "date-filter", "salary-filter", "apply-filter", "flags-filter", "region-filter"].forEach(function (id) {
    var el = $(id);
    if (el) el.addEventListener("change", onFilterNeedsCatalog);
  });
  if (portalFiltersToggle) {
    portalFiltersToggle.addEventListener("click", onFilterNeedsCatalog);
  }

  boot();
})();
