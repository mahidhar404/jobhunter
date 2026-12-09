/* Portal setup wizard and default-filter mask.
   Matcher stays aligned with dashboard/portal_onboarding.py. */
(function (root) {
  "use strict";

  var FX = { USD: 1, EUR: 1.08, GBP: 1.27, INR: 0.012, CAD: 0.74 };
  var REGION_LABELS = {
    us: "US", india: "India", ae: "UAE", ar: "Argentina", at: "Austria",
    au: "Australia", bd: "Bangladesh", be: "Belgium", bg: "Bulgaria",
    bh: "Bahrain", br: "Brazil", by: "Belarus", ca: "Canada", ch: "Switzerland",
    cl: "Chile", cn: "China", co: "Colombia", cr: "Costa Rica", cz: "Czechia",
    de: "Germany", dk: "Denmark", do: "Dominican Republic", eg: "Egypt",
    es: "Spain", fi: "Finland", fr: "France", gb: "UK", gr: "Greece",
    gt: "Guatemala", hk: "Hong Kong", hr: "Croatia", hu: "Hungary",
    id: "Indonesia", ie: "Ireland", il: "Israel", it: "Italy", jo: "Jordan",
    jp: "Japan", ke: "Kenya", kr: "South Korea", kw: "Kuwait", kz: "Kazakhstan",
    lk: "Sri Lanka", lt: "Lithuania", lu: "Luxembourg", lv: "Latvia",
    ma: "Morocco", mg: "Madagascar", mx: "Mexico", my: "Malaysia", ng: "Nigeria",
    nl: "Netherlands", no: "Norway", nz: "New Zealand", pa: "Panama", pe: "Peru",
    ph: "Philippines", pk: "Pakistan", pl: "Poland", pt: "Portugal", qa: "Qatar",
    ro: "Romania", rs: "Serbia", ru: "Russia", sa: "Saudi Arabia", se: "Sweden",
    sg: "Singapore", si: "Slovenia", sk: "Slovakia", sv: "El Salvador",
    th: "Thailand", tr: "Turkey", tw: "Taiwan", ua: "Ukraine", uy: "Uruguay",
    ve: "Venezuela", vn: "Vietnam", za: "South Africa"
  };
  var FAMILIES = {
    ml: ["machine learning", "ml engineer", "ml scientist"],
    ds: ["data scientist", "data science"],
    de: ["data engineer", "data engineering"],
    analytics: ["data analyst", "analytics", "business intelligence"],
    research: ["research scientist", "research engineer"],
    mlops: ["mlops", "ml ops", "ml platform"],
    applied: ["applied scientist", "applied science"],
    swe: ["software engineer", "backend engineer", "full stack", "fullstack"]
  };
  var BANDS = [
    ["intern", /\b(intern|internship|new grad)\b/i],
    ["junior", /\b(junior|jr\.?|entry[- ]level)\b/i],
    ["mid", /\b(mid[- ]level|intermediate)\b/i],
    ["senior", /\b(senior|sr\.?)\b/i],
    ["staff", /\b(staff|principal|director|head of|manager)\b/i]
  ];
  var INDUSTRIES = {
    healthcare: ["health", "hospital", "pharma", "clinic"],
    finance: ["bank", "fintech", "capital markets", "hedge"],
    defense: ["defense", "defence", "aerospace"],
    retail: ["retail", "e-commerce", "ecommerce"],
    tech: ["software", "semiconductor"],
    education: ["university", "education"],
    energy: ["energy", "solar", "utility"],
    government: ["government", "federal", "public sector"],
    telecom: ["telecom", "wireless"],
    automotive: ["automotive", "vehicle"],
    biotech: ["biotech", "biopharm"],
    media: ["media", "streaming"]
  };
  var METROS = {
    nyc: ["new york", "nyc", "brooklyn"],
    sf: ["san francisco", "bay area", "oakland", "san jose"],
    sea: ["seattle", "bellevue"],
    aus: ["austin"],
    bos: ["boston"],
    chi: ["chicago"],
    den: ["denver"],
    atl: ["atlanta"],
    dal: ["dallas"],
    dc: ["washington", "district of columbia"],
    blr: ["bengaluru", "bangalore"],
    hyd: ["hyderabad"]
  };
  var AGG = ["linkedin.com", "indeed.", "ziprecruiter.", "glassdoor.", "dice.com", "builtin.com", "simplyhired.", "monster.com"];

  function flag(job, key) {
    var v = job && job[key];
    return v === true || v === 1 || v === "1" || v === "true" || v === "True" || v === "yes" || v === "on";
  }

  function regionStamp(job) {
    var raw = String((job && job.region) || "").trim().toLowerCase();
    if (raw === "usa" || raw === "united states" || raw === "u.s." || raw === "u.s") return "us";
    if (raw === "in" || raw === "ind") return "india";
    if (raw === "uk" || raw === "great britain") return "gb";
    if (!raw || raw === "unknown" || raw === "remote" || raw === "worldwide" || raw === "global") return "";
    return raw;
  }

  function labelIn(hay, label) {
    if (label.length < 4) return new RegExp("\\b" + label.replace(/[.*+?^${}()|[\]\\]/g, "\\$&") + "\\b", "i").test(hay);
    return hay.toLowerCase().indexOf(label.toLowerCase()) !== -1;
  }

  function regionsOk(job, wanted) {
    if (!wanted || !wanted.length) return true;
    var stamp = regionStamp(job);
    if (stamp) return wanted.indexOf(stamp) !== -1;
    var loc = String((job && job.location) || "");
    for (var i = 0; i < wanted.length; i++) {
      var label = REGION_LABELS[wanted[i]] || wanted[i];
      if (labelIn(loc, label)) return true;
    }
    return false;
  }

  function modeOf(job) {
    var raw = String((job && (job.work_mode || job.work_mode_fallback)) || "").trim().toLowerCase();
    raw = raw.replace(/_/g, " ").replace(/-/g, " ");
    if (raw === "in person" || raw === "in office" || raw === "on site" || raw === "onsite") return "onsite";
    if (raw.indexOf("hybrid") !== -1) return "hybrid";
    if (raw.indexOf("remote") !== -1) return "remote";
    if (raw === "remote" || raw === "hybrid" || raw === "onsite") return raw;
    return "unknown";
  }

  function modesOk(job, modes) {
    if (!modes || !modes.length) return true;
    if (modes.indexOf("remote") !== -1 && modes.indexOf("hybrid") !== -1 && modes.indexOf("onsite") !== -1) return true;
    return modes.indexOf(modeOf(job)) !== -1;
  }

  function titleOf(job) {
    return String((job && job.title) || "");
  }

  function rolesOk(job, prefs) {
    var families = prefs.role_families || [];
    var titles = prefs.titles || [];
    if (!families.length && !titles.length) return true;
    var title = titleOf(job).toLowerCase();
    var i, j, phrases;
    for (i = 0; i < families.length; i++) {
      phrases = FAMILIES[families[i]] || [];
      for (j = 0; j < phrases.length; j++) {
        if (title.indexOf(phrases[j]) !== -1) return true;
      }
    }
    for (i = 0; i < titles.length; i++) {
      if (titles[i] && title.indexOf(String(titles[i]).toLowerCase()) !== -1) return true;
    }
    return false;
  }

  function seniorityOk(job, selected) {
    if (!selected || !selected.length) return true;
    var title = titleOf(job);
    var found = [];
    for (var i = 0; i < BANDS.length; i++) {
      if (BANDS[i][1].test(title)) found.push(BANDS[i][0]);
    }
    if (!found.length) return true;
    for (i = 0; i < found.length; i++) {
      if (selected.indexOf(found[i]) !== -1) return true;
    }
    return false;
  }

  function asNum(value) {
    if (value == null || value === "") return null;
    var n = Number(value);
    return isFinite(n) ? n : null;
  }

  function yoeOf(job) {
    var n = asNum(job && job.min_yoe);
    if (n == null) n = asNum(job && job.min_yoe_fallback);
    return n;
  }

  function yoeOk(job, prefs) {
    if (prefs.yoe_min == null && prefs.yoe_max == null) return true;
    var years = yoeOf(job);
    if (years == null) return true;
    if (prefs.yoe_min != null && years < prefs.yoe_min) return false;
    if (prefs.yoe_max != null && years > prefs.yoe_max) return false;
    return true;
  }

  function salaryOf(job) {
    var n = asNum(job && job.salary_min);
    if (n == null) n = asNum(job && job.salary_min_fallback);
    return n;
  }

  function salaryOk(job, prefs) {
    var pay = salaryOf(job);
    if (pay == null) return !prefs.hide_unknown_salary;
    if (prefs.salary_floor == null) return true;
    var rate = FX[prefs.salary_currency] || 1;
    var need = Math.round(Number(prefs.salary_floor) * rate);
    return pay >= need;
  }

  function tagsOf(job) {
    var tags = job && job.skill_tags;
    if (!tags || !tags.length || typeof tags === "string") return [];
    return tags;
  }

  function skillBlob(job) {
    return (titleOf(job) + " " + tagsOf(job).join(" ")).toLowerCase();
  }

  function skillsOk(job, prefs) {
    var blob = skillBlob(job);
    var hide = prefs.skills_hide || [];
    var must = prefs.skills_must || [];
    var i;
    for (i = 0; i < hide.length; i++) {
      if (blob.indexOf(String(hide[i]).toLowerCase()) !== -1) return false;
    }
    for (i = 0; i < must.length; i++) {
      if (blob.indexOf(String(must[i]).toLowerCase()) === -1) return false;
    }
    return true;
  }

  function textBlob(job) {
    return [titleOf(job), job && job.company, job && job.location, tagsOf(job).join(" ")].join(" ").toLowerCase();
  }

  function termsHit(blob, terms) {
    for (var i = 0; i < terms.length; i++) {
      if (terms[i] && blob.indexOf(String(terms[i]).toLowerCase()) !== -1) return true;
    }
    return false;
  }

  function clearanceOk(job, mode) {
    var has = flag(job, "clearance");
    if (mode === "require") return has;
    if (mode === "exclude") return !has;
    return true;
  }

  function yesNoOk(present, mode) {
    if (mode === "include") return present;
    if (mode === "exclude") return !present;
    return true;
  }

  function kindsOf(job) {
    var title = titleOf(job);
    var jt = String((job && job.job_type) || "").toLowerCase().replace(/[^a-z]/g, "");
    var kinds = [];
    function add(k) { if (kinds.indexOf(k) === -1) kinds.push(k); }
    if (flag(job, "c2c") || /\bc2c\b|corp[- ]to[- ]corp/i.test(title)) add("c2c");
    if (jt.indexOf("intern") !== -1 || /\bintern(ship)?\b/i.test(title)) add("intern");
    if (jt === "contract" || jt === "contractor" || jt === "temporary" || jt === "temp" || jt === "freelance" || /\b(contract|contractor)\b/i.test(title)) add("contract");
    if (jt === "fulltime" || jt === "full" || jt === "permanent" || jt === "employee") add("fulltime");
    if (!kinds.length) add("fulltime");
    return kinds;
  }

  function intersects(a, b) {
    for (var i = 0; i < a.length; i++) if (b.indexOf(a[i]) !== -1) return true;
    return false;
  }

  function applyUrl(job) {
    return String((job && (job.apply_url || job.job_url)) || "").toLowerCase();
  }

  function isAgg(job) {
    var url = applyUrl(job);
    for (var i = 0; i < AGG.length; i++) if (url.indexOf(AGG[i]) !== -1) return true;
    return false;
  }

  function sourcesOf(job) {
    var names = [];
    if (job && job.source) names.push(String(job.source).toLowerCase());
    var raw = (job && job.source_names) || [];
    if (raw && raw.length) {
      for (var i = 0; i < raw.length; i++) if (raw[i]) names.push(String(raw[i]).toLowerCase());
    }
    return names;
  }

  function postedUtc(job) {
    var raw = String((job && (job.date_posted || job.date_posted_fallback)) || "").slice(0, 10);
    var m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(raw);
    if (!m) return null;
    return Date.UTC(+m[1], +m[2] - 1, +m[3]);
  }

  function dayUtc(iso) {
    var raw = String(iso || "").slice(0, 10);
    var m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(raw);
    if (!m) {
      var d = new Date();
      return Date.UTC(d.getUTCFullYear(), d.getUTCMonth(), d.getUTCDate());
    }
    return Date.UTC(+m[1], +m[2] - 1, +m[3]);
  }

  function metrosApply(prefs) {
    var modes = prefs.modes || [];
    if (!modes.length) return true;
    return modes.indexOf("onsite") !== -1 || modes.indexOf("hybrid") !== -1;
  }

  function metrosOk(job, prefs) {
    var metros = prefs.metros || [];
    if (!metros.length || !metrosApply(prefs)) return true;
    var loc = String((job && job.location) || "").toLowerCase();
    for (var i = 0; i < metros.length; i++) {
      var aliases = METROS[metros[i]] || [metros[i]];
      for (var j = 0; j < aliases.length; j++) {
        if (loc.indexOf(aliases[j]) !== -1) return true;
      }
    }
    return false;
  }

  function jobMatches(job, prefs, today) {
    prefs = prefs || {};
    if (!job || typeof job !== "object") return false;
    if (!regionsOk(job, prefs.regions || [])) return false;
    if (!modesOk(job, prefs.modes || [])) return false;
    if (!rolesOk(job, prefs)) return false;
    if (!seniorityOk(job, prefs.seniority || [])) return false;
    if (!yoeOk(job, prefs)) return false;
    if (!salaryOk(job, prefs)) return false;
    if (!skillsOk(job, prefs)) return false;
    if (!clearanceOk(job, prefs.clearance || "ok")) return false;
    if (!yesNoOk(flag(job, "us_person"), prefs.citizenship || "either")) return false;
    var itar = /\bitar\b/i.test(titleOf(job));
    if (!yesNoOk(itar, prefs.itar || "either")) return false;
    var visa = String((job && job.visa_sponsorship) || "").trim().toLowerCase();
    if ((prefs.visa || "either") === "include" && visa !== "yes") return false;
    if ((prefs.visa || "either") === "exclude" && visa === "yes") return false;
    var kinds = prefs.job_types || [];
    if (kinds.length && !intersects(kindsOf(job), kinds)) return false;
    if (prefs.exclude_staffing && flag(job, "staffing_agency")) return false;
    if (prefs.easy_apply === "hide" && flag(job, "easy_apply")) return false;
    if (prefs.aggregator === "hide" && isAgg(job)) return false;
    var sources = prefs.sources || [];
    if (sources.length && !intersects(sources, sourcesOf(job))) return false;
    var blob = textBlob(job);
    var industries = prefs.industries || [];
    if (industries.length) {
      var phrases = [];
      for (var i = 0; i < industries.length; i++) {
        var extra = INDUSTRIES[industries[i]] || [];
        for (var j = 0; j < extra.length; j++) phrases.push(extra[j]);
      }
      if (!termsHit(blob, phrases)) return false;
    }
    if ((prefs.jd_include || []).length && !termsHit(blob, prefs.jd_include)) return false;
    if ((prefs.jd_exclude || []).length && termsHit(blob, prefs.jd_exclude)) return false;
    if (prefs.posted_days) {
      var posted = postedUtc(job);
      if (posted != null) {
        var age = Math.round((dayUtc(today) - posted) / 86400000);
        if (age > Number(prefs.posted_days)) return false;
      }
    }
    var lang = String(prefs.language || "");
    var jobLang = String((job && (job.language || job.posting_language)) || "").trim().toLowerCase().slice(0, 8);
    if (lang && jobLang && jobLang !== lang) return false;
    if (!metrosOk(job, prefs)) return false;
    return true;
  }

  root.PortalOnboardMatch = { jobMatches: jobMatches };

  if (typeof document === "undefined") return;

  var STEPS = ["Place", "Experience", "Skills", "Limits", "More", "Review"];
  var draft = emptyDraft();
  var options = null;
  var step = 0;
  var busy = false;
  var skillBucket = "must";

  function emptyDraft() {
    return {
      regions: [], modes: [], role_families: [], titles: [], seniority: [],
      yoe_min: "", yoe_max: "", salary_floor: "", salary_currency: "USD",
      hide_unknown_salary: false, skills_must: [], skills_nice: [], skills_hide: [],
      clearance: "ok", citizenship: "either", itar: "either", visa: "either",
      job_types: [], exclude_staffing: false, easy_apply: "show", aggregator: "show",
      sources: [], industries: [], jd_include: [], jd_exclude: [],
      posted_days: "", language: "", metros: [], name: "My default"
    };
  }

  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }

  function sessionGet(key) {
    try { return sessionStorage.getItem(key); } catch (err) { return null; }
  }
  function sessionSet(key, value) {
    try { sessionStorage.setItem(key, value); } catch (err) { /* private mode */ }
  }
  function sessionDel(key) {
    try { sessionStorage.removeItem(key); } catch (err) { /* ignore */ }
  }

  function requestUrl(input) {
    try { return typeof input === "string" ? input : (input && input.url) || ""; } catch (err) { return ""; }
  }

  function sameOriginInit(init) {
    var next = {};
    var key;
    if (init) {
      for (key in init) {
        if (Object.prototype.hasOwnProperty.call(init, key)) next[key] = init[key];
      }
    }
    next.credentials = "same-origin";
    next.cache = "no-store";
    return next;
  }

  function installMask(prefs) {
    if (!prefs || root.__jhOnboardFetch) return;
    root.__jhOnboardMask = prefs;
    var native = root.fetch.bind(root);
    root.__jhOnboardFetch = native;
    root.fetch = function (input, init) {
      var url = requestUrl(input);
      var portalApi = url.indexOf("/api/u/") >= 0;
      function send(attempt) {
        return native(input, portalApi ? sameOriginInit(init) : init).then(function (res) {
          if (portalApi && res.status === 401 && attempt < 1) {
            return new Promise(function (resolve) {
              root.setTimeout(function () { resolve(send(attempt + 1)); }, 200);
            });
          }
          if (!root.__jhOnboardMask || url.indexOf("/api/u/catalog") < 0 || res.status !== 200) return res;
          return res.clone().json().then(function (data) {
            if (!data || !Array.isArray(data.jobs)) return res;
            var today = new Date().toISOString().slice(0, 10);
            data.jobs = data.jobs.filter(function (job) {
              return jobMatches(job, root.__jhOnboardMask, today);
            });
            data.count = data.jobs.length;
            var headers = new Headers(res.headers);
            headers.delete("content-length");
            headers.delete("content-encoding");
            return new Response(JSON.stringify(data), { status: 200, headers: headers });
          }).catch(function () { return res; });
        });
      }
      return send(0);
    };
  }

  function clearSnaps() {
    try {
      var keys = [];
      var i;
      for (i = 0; i < localStorage.length; i++) {
        var key = localStorage.key(i);
        if (key && key.indexOf("jh-portal-snap:v1:") === 0) keys.push(key);
      }
      for (i = 0; i < keys.length; i++) localStorage.removeItem(keys[i]);
    } catch (err) { /* ignore */ }
  }

  (function bootMask() {
    if (sessionGet("jh-onboard-apply") !== "1") return;
    // Drop any catalog snapshot captured before the mask existed.
    clearSnaps();
    try {
      var prefs = JSON.parse(sessionGet("jh-onboard-mask") || "null");
      if (prefs && typeof prefs === "object") installMask(prefs);
    } catch (err) { /* ignore bad session */ }
  })();

  var force = /(?:^|[?&])setup=1(?:&|$)/.test(root.location.search || "");
  if (force || sessionGet("jh-onboard-state") !== "ready") {
    document.documentElement.classList.add("jh-setup-hold");
  }
  root.setTimeout(function () {
    document.documentElement.classList.remove("jh-setup-hold");
  }, 5000);

  function $(id) { return document.getElementById(id); }

  function ensureShell() {
    if ($("jh-onboarding")) return;
    var el = document.createElement("section");
    el.id = "jh-onboarding";
    el.className = "jh-ob";
    el.hidden = true;
    el.setAttribute("role", "dialog");
    el.setAttribute("aria-modal", "true");
    el.setAttribute("aria-labelledby", "jh-ob-title");
    el.innerHTML =
      '<div class="jh-ob-card">' +
      '<header class="jh-ob-head">' +
      '<div class="jh-ob-brand"><h1 class="mark" id="jh-ob-title">OmniDex</h1><p>Open list setup</p></div>' +
      '<button type="button" class="jh-ob-text" id="jh-ob-skip-all">Skip setup</button>' +
      '<ol class="jh-ob-progress" id="jh-ob-progress"></ol>' +
      "</header>" +
      '<div class="jh-ob-body" id="jh-ob-body"></div>' +
      '<p class="jh-ob-err" id="jh-ob-err" role="alert"></p>' +
      '<footer class="jh-ob-foot" id="jh-ob-foot"></footer>' +
      "</div>";
    document.body.appendChild(el);
    $("jh-ob-skip-all").addEventListener("click", function () { save(true, false); });
  }

  function showWizard() {
    ensureShell();
    document.documentElement.classList.add("jh-setup-open");
    document.documentElement.classList.remove("jh-setup-hold");
    $("jh-onboarding").hidden = false;
    var bar = $("jh-onboard-bar");
    if (bar) bar.hidden = true;
    render();
  }

  function hideWizard() {
    document.documentElement.classList.remove("jh-setup-open");
    document.documentElement.classList.remove("jh-setup-hold");
    var el = $("jh-onboarding");
    if (el) el.hidden = true;
  }

  function showBar() {
    if (sessionGet("jh-onboard-apply") !== "1") return;
    if ($("jh-onboard-bar")) {
      $("jh-onboard-bar").hidden = false;
      return;
    }
    var bar = document.createElement("div");
    bar.id = "jh-onboard-bar";
    bar.className = "jh-onboard-bar";
    bar.innerHTML = 'Default filter is on. <a href="/portal?setup=1">Edit setup</a>';
    var app = $("portal-app");
    if (app) app.insertBefore(bar, app.firstChild);
    else document.body.appendChild(bar);
  }

  function ensureEditLink() {
    var box = document.querySelector(".list-filter-presets");
    if (!box || $("portal-onboarding-edit")) return;
    var link = document.createElement("a");
    link.id = "portal-onboarding-edit";
    link.className = "jh-ob-edit";
    link.href = "/portal?setup=1";
    link.textContent = "Edit setup";
    box.appendChild(link);
  }

  function copyPrefs(prefs) {
    draft = emptyDraft();
    if (!prefs) return;
    var keys = ["regions", "modes", "role_families", "titles", "seniority", "skills_must", "skills_nice", "skills_hide", "job_types", "sources", "industries", "jd_include", "jd_exclude", "metros"];
    for (var i = 0; i < keys.length; i++) {
      var key = keys[i];
      if (Array.isArray(prefs[key])) draft[key] = prefs[key].slice();
    }
    ["clearance", "citizenship", "itar", "visa", "easy_apply", "aggregator", "salary_currency", "language"].forEach(function (key) {
      if (prefs[key] != null && prefs[key] !== "") draft[key] = prefs[key];
    });
    if (prefs.yoe_min != null) draft.yoe_min = String(prefs.yoe_min);
    if (prefs.yoe_max != null) draft.yoe_max = String(prefs.yoe_max);
    if (prefs.salary_floor != null) draft.salary_floor = String(prefs.salary_floor);
    if (prefs.posted_days != null) draft.posted_days = String(prefs.posted_days);
    draft.hide_unknown_salary = !!prefs.hide_unknown_salary;
    draft.exclude_staffing = !!prefs.exclude_staffing;
  }

  function usable() {
    return draft.regions.length || draft.modes.length || draft.role_families.length || draft.titles.length;
  }

  function prefsBody() {
    function num(v) {
      if (v === "" || v == null) return null;
      var n = Number(v);
      return isFinite(n) ? n : null;
    }
    return {
      regions: draft.regions.slice(),
      modes: draft.modes.slice(),
      role_families: draft.role_families.slice(),
      titles: draft.titles.slice(),
      seniority: draft.seniority.slice(),
      yoe_min: num(draft.yoe_min),
      yoe_max: num(draft.yoe_max),
      salary_floor: num(draft.salary_floor),
      salary_currency: draft.salary_currency,
      hide_unknown_salary: !!draft.hide_unknown_salary,
      skills_must: draft.skills_must.slice(),
      skills_nice: draft.skills_nice.slice(),
      skills_hide: draft.skills_hide.slice(),
      clearance: draft.clearance,
      citizenship: draft.citizenship,
      itar: draft.itar,
      visa: draft.visa,
      job_types: draft.job_types.slice(),
      exclude_staffing: !!draft.exclude_staffing,
      easy_apply: draft.easy_apply,
      aggregator: draft.aggregator,
      sources: draft.sources.slice(),
      industries: draft.industries.slice(),
      jd_include: draft.jd_include.slice(),
      jd_exclude: draft.jd_exclude.slice(),
      posted_days: draft.posted_days ? Number(draft.posted_days) : null,
      language: draft.language || "",
      metros: draft.metros.slice()
    };
  }

  function finishSession(body) {
    sessionSet("jh-onboard-state", "ready");
    sessionSet("jh-onboard-apply", body && body.apply_mask ? "1" : "0");
    if (body && body.apply_mask) sessionSet("jh-onboard-mask", JSON.stringify(body.prefs || {}));
    else sessionDel("jh-onboard-mask");
    sessionSet("jh-onboard-reconcile", body && body.apply_mask ? "1" : "0");
    clearSnaps();
    root.location.replace("/portal");
  }

  function save(skip, asDefault) {
    if (busy) return;
    busy = true;
    setErr("");
    var body = skip ? { skip: true } : { prefs: prefsBody(), name: draft.name || "My default", as_default: !!asDefault };
    fetch("/api/u/onboarding", {
      method: "POST",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body)
    }).then(function (r) {
      return r.json().then(function (data) { return { ok: r.ok, data: data }; });
    }).then(function (res) {
      busy = false;
      if (!res.ok) {
        setErr((res.data && res.data.error) || "Could not save setup");
        render();
        return;
      }
      finishSession(res.data);
    }).catch(function () {
      busy = false;
      setErr("Network error. Try again.");
      render();
    });
  }

  function setErr(msg) {
    var el = $("jh-ob-err");
    if (el) el.textContent = msg || "";
  }

  function optList(key) {
    return (options && options[key]) || [];
  }

  function chipHost(list, selected, onPick) {
    var html = '<div class="jh-ob-chips">';
    for (var i = 0; i < list.length; i++) {
      var item = list[i];
      var on = selected.indexOf(item.id) !== -1;
      var count = item.count ? ' <span class="jh-ob-count">' + item.count + "</span>" : "";
      html += '<button type="button" class="jh-ob-chip' + (on ? " on" : "") + '" data-id="' + esc(item.id) + '">' + esc(item.label) + count + "</button>";
    }
    html += "</div>";
    return html;
  }

  function bindChips(rootEl, listName) {
    var buttons = rootEl.querySelectorAll(".jh-ob-chip");
    for (var i = 0; i < buttons.length; i++) {
      buttons[i].addEventListener("click", function (ev) {
        var id = ev.currentTarget.getAttribute("data-id");
        var arr = draft[listName];
        var at = arr.indexOf(id);
        if (at >= 0) arr.splice(at, 1);
        else arr.push(id);
        render();
      });
    }
  }

  function broad() {
    draft.regions = ["us", "india"];
    draft.modes = ["remote"];
    render();
  }

  function renderProgress() {
    var html = "";
    for (var i = 0; i < STEPS.length; i++) {
      var cls = i === step ? "current" : (i < step ? "done" : "");
      html += '<li class="' + cls + '"><span>' + (i + 1) + "</span>" + esc(STEPS[i]) + "</li>";
    }
    $("jh-ob-progress").innerHTML = html;
  }

  function field(label, inner) {
    return '<label class="jh-ob-field"><span>' + esc(label) + "</span>" + inner + "</label>";
  }

  function seg(name, value, choices) {
    var html = '<div class="jh-ob-seg" data-seg="' + esc(name) + '">';
    for (var i = 0; i < choices.length; i++) {
      var on = value === choices[i][0];
      html += '<button type="button" data-value="' + esc(choices[i][0]) + '"' + (on ? ' aria-pressed="true"' : ' aria-pressed="false"') + ">" + esc(choices[i][1]) + "</button>";
    }
    html += "</div>";
    return html;
  }

  function bindSeg(rootEl) {
    var groups = rootEl.querySelectorAll(".jh-ob-seg");
    for (var i = 0; i < groups.length; i++) {
      groups[i].addEventListener("click", function (ev) {
        var btn = ev.target.closest("button");
        if (!btn) return;
        var key = ev.currentTarget.getAttribute("data-seg");
        var value = btn.getAttribute("data-value");
        if (key === "skillBucket") skillBucket = value;
        else draft[key] = value;
        render();
      });
    }
  }

  function summary() {
    var lines = [];
    function labels(list, selected) {
      var map = {};
      for (var i = 0; i < list.length; i++) map[list[i].id] = list[i].label;
      return selected.map(function (id) { return map[id] || id; }).join(", ");
    }
    if (draft.regions.length) lines.push("Places: " + labels(optList("regions"), draft.regions));
    if (draft.modes.length) lines.push("Work mode: " + labels(optList("modes"), draft.modes));
    if (draft.role_families.length) lines.push("Roles: " + labels(optList("families"), draft.role_families));
    if (draft.titles.length) lines.push("Titles: " + draft.titles.join(", "));
    if (draft.seniority.length) lines.push("Seniority: " + draft.seniority.join(", "));
    if (draft.yoe_min !== "" || draft.yoe_max !== "") {
      lines.push("Years asked: " + (draft.yoe_min !== "" ? draft.yoe_min : "any") + "–" + (draft.yoe_max !== "" ? draft.yoe_max : "any"));
    }
    if (draft.salary_floor !== "") {
      lines.push("Pay at least " + draft.salary_floor + " " + draft.salary_currency + (draft.hide_unknown_salary ? " (hide unknown)" : ""));
    }
    if (draft.skills_must.length) lines.push("Must have: " + draft.skills_must.join(", "));
    if (draft.skills_nice.length) lines.push("Nice to have: " + draft.skills_nice.join(", "));
    if (draft.skills_hide.length) lines.push("Hide skills: " + draft.skills_hide.join(", "));
    if (draft.clearance !== "ok") lines.push("Clearance: " + draft.clearance);
    if (draft.citizenship !== "either") lines.push("Citizenship-only roles: " + draft.citizenship);
    if (draft.itar !== "either") lines.push("ITAR roles: " + draft.itar);
    if (draft.visa !== "either") lines.push("Visa-sponsorship roles: " + draft.visa);
    if (draft.job_types.length) lines.push("Job type: " + draft.job_types.join(", "));
    if (draft.exclude_staffing) lines.push("Staffing agencies hidden");
    if (draft.easy_apply === "hide") lines.push("Easy Apply hidden");
    if (draft.aggregator === "hide") lines.push("Aggregator-only posts hidden");
    if (draft.sources.length) lines.push("Sources: " + draft.sources.join(", "));
    if (draft.industries.length) lines.push("Industries: " + draft.industries.join(", "));
    if (draft.jd_include.length) lines.push("Include words: " + draft.jd_include.join(", "));
    if (draft.jd_exclude.length) lines.push("Exclude words: " + draft.jd_exclude.join(", "));
    if (draft.posted_days) lines.push("Posted within " + draft.posted_days + " days");
    if (draft.language) lines.push("Language: " + draft.language);
    if (draft.metros.length) lines.push("Cities: " + draft.metros.join(", "));
    if (!lines.length) lines.push("No limits yet. Add a place, a mode, or a role before saving the default.");
    return "<ul class=\"jh-ob-summary\">" + lines.map(function (line) { return "<li>" + esc(line) + "</li>"; }).join("") + "</ul>";
  }

  function renderPlace(body) {
    body.innerHTML =
      "<h2>Where should Open look?</h2>" +
      "<p class=\"jh-ob-lead\">Pick at least one place, work mode, or role. This becomes your default filter. You can change it later from Filters.</p>" +
      "<p class=\"jh-ob-label\">Countries and regions</p>" +
      '<input class="jh-ob-input" id="jh-ob-region-q" type="search" placeholder="Search regions" aria-label="Search regions">' +
      '<div id="jh-ob-regions"></div>' +
      "<p class=\"jh-ob-label\">Work mode</p>" +
      chipHost(optList("modes"), draft.modes) +
      "<p class=\"jh-ob-label\">Role families</p>" +
      chipHost(optList("families"), draft.role_families) +
      field("Also match these titles", '<input class="jh-ob-input" id="jh-ob-title" type="text" maxlength="48" placeholder="Applied scientist">') +
      '<div class="jh-ob-inline"><button type="button" class="jh-ob-text" id="jh-ob-add-title">Add title</button>' +
      draft.titles.map(function (t) { return '<button type="button" class="jh-ob-chip on" data-title="' + esc(t) + '">' + esc(t) + "</button>"; }).join("") +
      "</div>" +
      '<button type="button" class="jh-ob-text" id="jh-ob-broad">Use US, India, and remote</button>';
    var regionBox = $("jh-ob-regions");
    var regions = optList("regions");
    regionBox.innerHTML = chipHost(regions, draft.regions);
    bindChips(regionBox, "regions");
    var chipSets = body.querySelectorAll(".jh-ob-chips");
    if (chipSets[1]) bindChips(chipSets[1], "modes");
    if (chipSets[2]) bindChips(chipSets[2], "role_families");
    $("jh-ob-region-q").addEventListener("input", function (ev) {
      var q = String(ev.target.value || "").trim().toLowerCase();
      var buttons = regionBox.querySelectorAll(".jh-ob-chip");
      for (var i = 0; i < buttons.length; i++) {
        var text = buttons[i].textContent.toLowerCase();
        buttons[i].hidden = q && text.indexOf(q) === -1;
      }
    });
    $("jh-ob-add-title").addEventListener("click", function () {
      var value = $("jh-ob-title").value.trim();
      if (!value) return;
      if (draft.titles.indexOf(value) === -1) draft.titles.push(value);
      render();
    });
    var titleChips = body.querySelectorAll("[data-title]");
    for (var t = 0; t < titleChips.length; t++) {
      titleChips[t].addEventListener("click", function (ev) {
        var value = ev.currentTarget.getAttribute("data-title");
        draft.titles = draft.titles.filter(function (item) { return item !== value; });
        render();
      });
    }
    $("jh-ob-broad").addEventListener("click", broad);
  }

  function renderExperience(body) {
    body.innerHTML =
      "<h2>Experience and pay</h2>" +
      "<p class=\"jh-ob-lead\">Optional. Skip this if you only care about place and role. Unknown years stay visible. Unknown pay stays visible unless you hide it.</p>" +
      "<p class=\"jh-ob-label\">Seniority</p>" +
      chipHost(optList("seniority"), draft.seniority) +
      '<div class="jh-ob-grid">' +
      field("Years asked, at least", '<input class="jh-ob-input" id="jh-ob-yoe-min" inputmode="numeric" value="' + esc(draft.yoe_min) + '">') +
      field("Show roles asking up to", '<input class="jh-ob-input" id="jh-ob-yoe-max" inputmode="numeric" value="' + esc(draft.yoe_max) + '">') +
      "</div>" +
      '<div class="jh-ob-grid">' +
      field("Salary floor", '<input class="jh-ob-input" id="jh-ob-pay" inputmode="numeric" value="' + esc(draft.salary_floor) + '">') +
      field("Currency", currencySelect()) +
      "</div>" +
      '<label class="jh-ob-check"><input type="checkbox" id="jh-ob-pay-unk"' + (draft.hide_unknown_salary ? " checked" : "") + "> Hide roles with no salary</label>" +
      '<p class="jh-ob-note">Non-USD floors use a rough conversion into the catalog’s USD numbers.</p>';
    bindChips(body.querySelector(".jh-ob-chips"), "seniority");
    $("jh-ob-yoe-min").addEventListener("change", function (ev) { draft.yoe_min = ev.target.value.trim(); });
    $("jh-ob-yoe-max").addEventListener("change", function (ev) { draft.yoe_max = ev.target.value.trim(); });
    $("jh-ob-pay").addEventListener("change", function (ev) { draft.salary_floor = ev.target.value.trim(); });
    $("jh-ob-currency").addEventListener("change", function (ev) { draft.salary_currency = ev.target.value; });
    $("jh-ob-pay-unk").addEventListener("change", function (ev) { draft.hide_unknown_salary = ev.target.checked; });
  }

  function currencySelect() {
    var list = (options && options.currencies) || ["USD", "EUR", "GBP", "INR", "CAD"];
    var html = '<select class="jh-ob-input" id="jh-ob-currency">';
    for (var i = 0; i < list.length; i++) {
      html += '<option value="' + esc(list[i]) + '"' + (draft.salary_currency === list[i] ? " selected" : "") + ">" + esc(list[i]) + "</option>";
    }
    html += "</select>";
    return html;
  }

  function renderSkills(body) {
    var groups = optList("skills");
    var html = "<h2>Skills</h2><p class=\"jh-ob-lead\">Must-have skills hide roles that lack them. Nice-to-have skills are saved and do not hide roles. Hide drops a role that mentions the skill.</p>";
    html += seg("skillBucket", skillBucket, [["must", "Must-have"], ["nice", "Nice to have"], ["hide", "Hide"]]);
    for (var g = 0; g < groups.length; g++) {
      html += '<p class="jh-ob-label">' + esc(groups[g].label) + "</p><div class=\"jh-ob-chips\">";
      var items = groups[g].items || [];
      for (var i = 0; i < items.length; i++) {
        var name = items[i];
        var bucket = skillState(name);
        html += '<button type="button" class="jh-ob-chip' + (bucket ? " on " + bucket : "") + '" data-skill="' + esc(name) + '">' + esc(name) + (bucket ? " · " + bucketLabel(bucket) : "") + "</button>";
      }
      html += "</div>";
    }
    html += field("Custom skill", '<input class="jh-ob-input" id="jh-ob-skill" maxlength="48" placeholder="dbt">');
    html += '<button type="button" class="jh-ob-text" id="jh-ob-add-skill">Add custom skill</button>';
    html += selectedSkills();
    body.innerHTML = html;
    bindSeg(body);
    var buttons = body.querySelectorAll("[data-skill]");
    for (var s = 0; s < buttons.length; s++) {
      buttons[s].addEventListener("click", function (ev) {
        setSkill(ev.currentTarget.getAttribute("data-skill"), skillBucket);
        render();
      });
    }
    $("jh-ob-add-skill").addEventListener("click", function () {
      var value = $("jh-ob-skill").value.trim();
      if (!value) return;
      setSkill(value, skillBucket);
      render();
    });
  }

  function bucketKey(bucket) {
    if (bucket === "nice") return "skills_nice";
    if (bucket === "hide") return "skills_hide";
    return "skills_must";
  }
  function bucketLabel(bucket) {
    if (bucket === "nice") return "nice";
    if (bucket === "hide") return "hide";
    return "must";
  }
  function skillState(name) {
    var key = String(name).toLowerCase();
    var lists = [["must", draft.skills_must], ["nice", draft.skills_nice], ["hide", draft.skills_hide]];
    for (var i = 0; i < lists.length; i++) {
      for (var j = 0; j < lists[i][1].length; j++) {
        if (String(lists[i][1][j]).toLowerCase() === key) return lists[i][0];
      }
    }
    return "";
  }
  function setSkill(name, bucket) {
    var current = skillState(name);
    var key = String(name).toLowerCase();
    ["skills_must", "skills_nice", "skills_hide"].forEach(function (list) {
      draft[list] = draft[list].filter(function (item) { return String(item).toLowerCase() !== key; });
    });
    if (current === bucket) return;
    draft[bucketKey(bucket)].push(name);
  }
  function selectedSkills() {
    var all = draft.skills_must.map(function (n) { return n + " (must)"; })
      .concat(draft.skills_nice.map(function (n) { return n + " (nice)"; }))
      .concat(draft.skills_hide.map(function (n) { return n + " (hide)"; }));
    if (!all.length) return "";
    return '<p class="jh-ob-note">' + esc(all.join(" · ")) + "</p>";
  }

  function renderLimits(body) {
    body.innerHTML =
      "<h2>Constraints</h2>" +
      "<p class=\"jh-ob-lead\">Optional. Leave a row on Either or Show when you do not want it to hide roles.</p>" +
      "<p class=\"jh-ob-label\">Clearance</p>" + seg("clearance", draft.clearance, [["require", "Require"], ["ok", "Either"], ["exclude", "Hide"]]) +
      "<p class=\"jh-ob-label\">Citizenship-only roles</p>" + seg("citizenship", draft.citizenship, [["include", "Only these"], ["either", "Either"], ["exclude", "Hide"]]) +
      "<p class=\"jh-ob-label\">ITAR in the title</p>" + seg("itar", draft.itar, [["include", "Only these"], ["either", "Either"], ["exclude", "Hide"]]) +
      "<p class=\"jh-ob-label\">Visa-sponsorship roles</p>" + seg("visa", draft.visa, [["include", "Only these"], ["either", "Either"], ["exclude", "Hide"]]) +
      "<p class=\"jh-ob-label\">Job type</p>" + chipHost(optList("job_types"), draft.job_types) +
      '<label class="jh-ob-check"><input type="checkbox" id="jh-ob-staff"' + (draft.exclude_staffing ? " checked" : "") + "> Exclude staffing agencies</label>" +
      "<p class=\"jh-ob-label\">Easy Apply</p>" + seg("easy_apply", draft.easy_apply, [["show", "Show"], ["hide", "Hide"]]) +
      "<p class=\"jh-ob-label\">Aggregator-only posts</p>" + seg("aggregator", draft.aggregator, [["show", "Show"], ["hide", "Hide"]]);
    bindSeg(body);
    bindChips(body.querySelector(".jh-ob-chips"), "job_types");
    $("jh-ob-staff").addEventListener("change", function (ev) { draft.exclude_staffing = ev.target.checked; });
  }

  function renderPower(body) {
    var remoteOnly = draft.modes.length === 1 && draft.modes[0] === "remote";
    var days = (options && options.posted_days) || [1, 3, 7, 14];
    var dayHtml = '<option value="">Any age in the pool</option>';
    for (var i = 0; i < days.length; i++) {
      dayHtml += '<option value="' + days[i] + '"' + (String(draft.posted_days) === String(days[i]) ? " selected" : "") + ">Within " + days[i] + " days</option>";
    }
    var langs = optList("languages");
    var langHtml = "";
    for (var L = 0; L < langs.length; L++) {
      langHtml += '<option value="' + esc(langs[L].id) + '"' + (draft.language === langs[L].id ? " selected" : "") + ">" + esc(langs[L].label) + "</option>";
    }
    body.innerHTML =
      "<h2>Fine print</h2>" +
      "<p class=\"jh-ob-lead\">Optional. Keyword and industry checks use the title, company, location, and skill tags. The shared list already drops posts older than 15 days.</p>" +
      "<p class=\"jh-ob-label\">Sources</p>" + chipHost(optList("sources"), draft.sources) +
      "<p class=\"jh-ob-label\">Industries</p>" + chipHost(optList("industries"), draft.industries) +
      field("Title words to include", '<input class="jh-ob-input" id="jh-ob-in" value="' + esc(draft.jd_include.join(", ")) + '">') +
      field("Title words to exclude", '<input class="jh-ob-input" id="jh-ob-out" value="' + esc(draft.jd_exclude.join(", ")) + '">') +
      field("Posted within", '<select class="jh-ob-input" id="jh-ob-days">' + dayHtml + "</select>") +
      field("Posting language", '<select class="jh-ob-input" id="jh-ob-lang">' + langHtml + "</select>") +
      "<p class=\"jh-ob-label\">Onsite cities</p>" +
      (remoteOnly ? '<p class="jh-ob-note">Cities apply when Hybrid or Onsite is selected.</p>' : "") +
      chipHost(optList("metros"), draft.metros);
    var sets = body.querySelectorAll(".jh-ob-chips");
    if (sets[0]) bindChips(sets[0], "sources");
    if (sets[1]) bindChips(sets[1], "industries");
    if (sets[2]) bindChips(sets[2], "metros");
    $("jh-ob-in").addEventListener("change", function (ev) { draft.jd_include = splitWords(ev.target.value); });
    $("jh-ob-out").addEventListener("change", function (ev) { draft.jd_exclude = splitWords(ev.target.value); });
    $("jh-ob-days").addEventListener("change", function (ev) { draft.posted_days = ev.target.value; });
    $("jh-ob-lang").addEventListener("change", function (ev) { draft.language = ev.target.value; });
  }

  function splitWords(value) {
    return String(value || "").split(/[,;\n]/).map(function (part) { return part.trim(); }).filter(Boolean).slice(0, 12);
  }

  function renderReview(body) {
    body.innerHTML =
      "<h2>Save your default</h2>" +
      "<p class=\"jh-ob-lead\">A fresh visit to Open uses this favorite. Choose no filter if you want the full list instead.</p>" +
      summary() +
      '<p class="jh-ob-count" id="jh-ob-count">Counting open roles…</p>' +
      field("Favorite name", '<input class="jh-ob-input" id="jh-ob-name" maxlength="64" value="' + esc(draft.name || "My default") + '">') +
      '<p class="jh-ob-note">Edit anytime from Filters, or open <a href="/portal?setup=1">setup</a> again.</p>';
    $("jh-ob-name").addEventListener("input", function (ev) { draft.name = ev.target.value; });
    fetch("/api/u/onboarding/preview", {
      method: "POST",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ prefs: prefsBody() })
    }).then(function (r) { return r.json(); }).then(function (data) {
      var el = $("jh-ob-count");
      if (!el || !data) return;
      if (data.matched == null) {
        el.textContent = "Count unavailable. You can still save.";
        return;
      }
      el.textContent = "About " + data.matched + " of " + data.total + " open roles match.";
    }).catch(function () {
      var el = $("jh-ob-count");
      if (el) el.textContent = "Count unavailable. You can still save.";
    });
  }

  function render() {
    ensureShell();
    renderProgress();
    var body = $("jh-ob-body");
    if (step === 0) renderPlace(body);
    else if (step === 1) renderExperience(body);
    else if (step === 2) renderSkills(body);
    else if (step === 3) renderLimits(body);
    else if (step === 4) renderPower(body);
    else renderReview(body);
    var foot = $("jh-ob-foot");
    var back = step > 0 ? '<button type="button" class="jh-ob-text" id="jh-ob-back">Back</button>' : "<span></span>";
    var skip = step > 0 && step < 5 ? '<button type="button" class="jh-ob-text" id="jh-ob-skip">Skip</button>' : "";
    var next = "";
    if (step < 5) {
      var blocked = step === 0 && !usable();
      next = '<button type="button" class="jh-ob-go" id="jh-ob-next"' + (blocked ? " disabled" : "") + ">Continue</button>";
    } else {
      next = '<button type="button" class="jh-ob-text" id="jh-ob-none">No filter</button>' +
        '<button type="button" class="jh-ob-go" id="jh-ob-save"' + (usable() ? "" : " disabled") + ">Save as my default</button>";
    }
    foot.innerHTML = back + skip + next;
    var backBtn = $("jh-ob-back");
    if (backBtn) backBtn.addEventListener("click", function () { step -= 1; setErr(""); render(); });
    var skipBtn = $("jh-ob-skip");
    if (skipBtn) skipBtn.addEventListener("click", function () { step += 1; setErr(""); render(); });
    var nextBtn = $("jh-ob-next");
    if (nextBtn) nextBtn.addEventListener("click", function () {
      if (step === 0 && !usable()) return;
      step += 1;
      setErr("");
      render();
    });
    var none = $("jh-ob-none");
    if (none) none.addEventListener("click", function () { save(false, false); });
    var saveBtn = $("jh-ob-save");
    if (saveBtn) saveBtn.addEventListener("click", function () { save(false, true); });
    var heading = body.querySelector("h2");
    if (heading) heading.focus && heading.setAttribute("tabindex", "-1");
    if (heading && heading.focus) heading.focus();
  }

  function applyState(data) {
    if (data && data.preset_name) draft.name = data.preset_name;
    if (data && data.prefs) copyPrefs(data.prefs);
    if (data && data.preset_name) draft.name = data.preset_name;
  }

  function reconcile(data) {
    if (!data || data.needs_setup || force) return false;
    var want = data.apply_mask ? "1" : "0";
    var have = sessionGet("jh-onboard-apply") || "0";
    sessionSet("jh-onboard-state", "ready");
    sessionSet("jh-onboard-apply", want);
    if (want === "1") sessionSet("jh-onboard-mask", JSON.stringify(data.prefs || {}));
    else sessionDel("jh-onboard-mask");
    if (want !== have && sessionGet("jh-onboard-reconcile") !== want) {
      sessionSet("jh-onboard-reconcile", want);
      clearSnaps();
      root.location.reload();
      return true;
    }
    return false;
  }

  function start(data) {
    options = data.options || fallbackOptions();
    applyState(data.state || {});
    if (force || (data.state && data.state.needs_setup)) {
      sessionSet("jh-onboard-state", "needed");
      showWizard();
      return;
    }
    if (reconcile(data.state)) return;
    sessionSet("jh-onboard-state", "ready");
    hideWizard();
    if (data.state && data.state.apply_mask) showBar();
    ensureEditLink();
  }

  function fallbackOptions() {
    return {
      regions: [
        { id: "us", label: "US", count: 0 }, { id: "india", label: "India", count: 0 },
        { id: "gb", label: "UK", count: 0 }, { id: "ca", label: "Canada", count: 0 },
        { id: "de", label: "Germany", count: 0 }, { id: "fr", label: "France", count: 0 },
        { id: "au", label: "Australia", count: 0 }, { id: "sg", label: "Singapore", count: 0 }
      ],
      modes: [{ id: "remote", label: "Remote" }, { id: "hybrid", label: "Hybrid" }, { id: "onsite", label: "Onsite" }],
      families: [
        { id: "ml", label: "Machine learning" }, { id: "ds", label: "Data science" },
        { id: "de", label: "Data engineering" }, { id: "analytics", label: "Analytics" },
        { id: "research", label: "Research" }, { id: "mlops", label: "MLOps" },
        { id: "applied", label: "Applied science" }, { id: "swe", label: "Software engineering" }
      ],
      seniority: [
        { id: "intern", label: "Intern" }, { id: "junior", label: "Junior" },
        { id: "mid", label: "Mid" }, { id: "senior", label: "Senior" },
        { id: "staff", label: "Staff and above" }
      ],
      skills: [
        { id: "languages", label: "Languages", items: ["Python", "SQL", "R", "Java", "Scala", "Go"] },
        { id: "frameworks", label: "Frameworks", items: ["PyTorch", "TensorFlow", "pandas", "Spark"] },
        { id: "cloud", label: "Cloud and data tools", items: ["AWS", "Docker", "Kubernetes", "Snowflake"] }
      ],
      job_types: [
        { id: "fulltime", label: "Full-time" }, { id: "contract", label: "Contract" },
        { id: "c2c", label: "C2C" }, { id: "intern", label: "Intern" }
      ],
      sources: [{ id: "greenhouse", label: "Greenhouse" }, { id: "lever", label: "Lever" }, { id: "ashby", label: "Ashby" }],
      industries: [{ id: "healthcare", label: "Healthcare" }, { id: "finance", label: "Finance" }, { id: "tech", label: "Software" }],
      languages: [{ id: "", label: "Any language" }, { id: "en", label: "English" }],
      metros: [{ id: "nyc", label: "New York" }, { id: "sf", label: "SF Bay" }, { id: "blr", label: "Bengaluru" }],
      currencies: ["USD", "EUR", "GBP", "INR", "CAD"],
      posted_days: [1, 3, 7, 14]
    };
  }

  function load() {
    var stateReq = fetch("/api/u/onboarding", { credentials: "same-origin", cache: "no-store" });
    var optReq = fetch("/api/u/onboarding/options", { credentials: "same-origin", cache: "no-store" });
    Promise.all([stateReq, optReq]).then(function (pair) {
      if (pair[0].status === 401) {
        document.documentElement.classList.remove("jh-setup-hold");
        return null;
      }
      return pair[0].json().then(function (state) {
        return pair[1].json().then(function (opts) {
          return { state: state, options: opts };
        }).catch(function () { return { state: state, options: fallbackOptions() }; });
      });
    }).then(function (data) {
      if (!data) return;
      start(data);
    }).catch(function () {
      document.documentElement.classList.remove("jh-setup-hold");
    });
  }

  function watchApp() {
    var app = $("portal-app");
    if (!app || !root.MutationObserver) return;
    var obs = new MutationObserver(function () {
      ensureEditLink();
      if (app.classList.contains("hidden")) return;
      if ($("jh-onboarding") && !$("jh-onboarding").hidden) return;
      if (sessionGet("jh-onboard-state") === "ready" && !force) {
        ensureEditLink();
        if (sessionGet("jh-onboard-apply") === "1") showBar();
        return;
      }
      load();
    });
    obs.observe(app, { attributes: true, attributeFilter: ["class"] });
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", function () { load(); watchApp(); });
  } else {
    load();
    watchApp();
  }
})(typeof globalThis !== "undefined" ? globalThis : this);
