/* Filter drawer controls. Drives the existing list selects and applies
 * precise bounds the selects cannot express. No network calls.
 * Stamp: filter-drawer-6
 */
(function (root, factory) {
  "use strict";
  var api = factory();
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  if (root) {
    root.JHFilterDrawer = api;
    root.JHSkillLabel = api.skillLabel;
    root.__JH_FD_VER = api.version;
  }
  if (root && root.document) {
    var start = function () {
      api.boot();
      root.setTimeout(api.boot, 400);
      root.setTimeout(api.boot, 1200);
    };
    if (root.document.readyState === "loading") root.document.addEventListener("DOMContentLoaded", start);
    else start();
  }
})(typeof globalThis !== "undefined" ? globalThis : this, function () {
  "use strict";

  var FD_VER = "filter-drawer-6";


  /* Shared skill display formatter (also exported as window.JHSkillLabel for the detail skills list and
     portal_extras.js). Display only: stored values, saved filters and matching never use it.
     skillLabel("machine learning") -> "Machine Learning".
     Acronyms and brands whose casing must survive. Keys are lower case. */
  var WORDS = {};
  (
    "SQL AWS GCP NLP NLU ETL ELT ML AI LLM LLMs API APIs REST CI CD UI UX SDK SRE OOP GPU GPUs CPU CNN RNN LSTM BERT GPT RAG MCP OCR KPI KPIs BI " +
    "JSON HTML CSS XML YAML SOAP VBA SAS SAP PHP MATLAB CUDA IAM EC2 EKS ECS EMR S3 CDK JS " +
    "NoSQL MySQL PostgreSQL MongoDB DynamoDB SQLite GraphQL gRPC JavaScript TypeScript " +
    "PyTorch TensorFlow NumPy XGBoost LightGBM LangChain LangGraph LlamaIndex AutoGen CrewAI vLLM OpenAI OpenCV spaCy " +
    "dbt Spark PySpark Hadoop Kafka Airflow Docker Kubernetes Kubeflow MLflow MLOps DevOps SageMaker BigQuery Databricks " +
    "Tableau Looker Qlik Snowflake Redshift GitHub GitLab jQuery PowerShell PowerPoint SharePoint ServiceNow " +
    "CloudFormation CloudWatch OpenShift OpenTelemetry RabbitMQ FastAPI iOS macOS R C Go " +
    "C++ C# .NET Node.js Next.js Express.js Vue.js React.js D3.js"
  ).split(" ").forEach(function (w) { WORDS[w.toLowerCase()] = w; });

  /* Whole-phrase overrides (checked before the word rules). */
  var PHRASES = {
    "ci/cd": "CI/CD",
    "a/b testing": "A/B Testing",
    "ab testing": "A/B Testing",
    "a/b test": "A/B Test",
    "power bi": "Power BI",
    "vs code": "VS Code",
    "t-sql": "T-SQL",
    "pl/sql": "PL/SQL",
    "pub/sub": "Pub/Sub",
    "scikit-learn": "Scikit-learn",
    "sklearn": "Scikit-learn",
    "hugging face": "Hugging Face",
    "azure devops": "Azure DevOps",
    "vertex ai": "Vertex AI",
    "generative ai": "Generative AI",
    "gen ai": "Gen AI",
    "genai": "GenAI",
    "sql server": "SQL Server",
    "ruby on rails": "Ruby on Rails",
    "microsoft fabric": "Microsoft Fabric",
    "pandas": "Pandas",
    "c/c++": "C/C++"
  };

  var SMALL = { a: 1, an: 1, and: 1, as: 1, at: 1, by: 1, for: 1, from: 1, in: 1, into: 1, of: 1, on: 1, or: 1, the: 1, to: 1, vs: 1, via: 1, with: 1 };

  function capFirst(lower) {
    var m = /[a-z]/.exec(lower);
    if (!m) return lower;
    return lower.slice(0, m.index) + lower.charAt(m.index).toUpperCase() + lower.slice(m.index + 1);
  }

  /* One word with no spaces, slashes or hyphens inside. */
  function word(w, first) {
    var lw = w.toLowerCase();
    if (WORDS[lw]) return WORDS[lw];
    if (!first && SMALL[lw]) return lw;
    /* Mixed case such as LangChain or iPhone already carries intent: keep it. */
    if (/[a-z]/.test(w) && /[A-Z]/.test(w.slice(1))) return w;
    /* Short all-caps words are acronyms. */
    if (w === w.toUpperCase() && /[A-Z]/.test(w) && w.length <= 4) return w;
    return capFirst(lw);
  }

  /* Split "a-b/c" while keeping separators; a hyphen continuation stays lower case
     unless it is a known acronym/brand (Scikit-learn, Event-driven, ETL-ELT). */
  function token(tok, first) {
    var wrap = /^([(\[]*)(.*?)([)\]:;,]*)$/.exec(tok);
    if (wrap && (wrap[1] || wrap[3]) && wrap[2]) return wrap[1] + token(wrap[2], first) + wrap[3];
    var lt = tok.toLowerCase();
    if (WORDS[lt]) return WORDS[lt];
    var parts = tok.split(/([\/\-])/);
    var out = "";
    var afterHyphen = false;
    for (var i = 0; i < parts.length; i++) {
      var p = parts[i];
      if (p === "/" || p === "-") {
        out += p;
        afterHyphen = p === "-";
        continue;
      }
      if (!p) continue;
      var lp = p.toLowerCase();
      if (afterHyphen && !WORDS[lp]) {
        out += /[a-z]/.test(p) && /[A-Z]/.test(p.slice(1)) ? p : (p === p.toUpperCase() && p.length <= 4 && /[A-Z]/.test(p) ? p : lp);
      } else {
        out += word(p, first && i === 0);
      }
      afterHyphen = false;
    }
    return out;
  }

  function skillLabel(value) {
    var text = String(value == null ? "" : value).replace(/\s+/g, " ").trim();
    if (!text) return "";
    var whole = PHRASES[text.toLowerCase()];
    if (whole) return whole;
    var toks = text.split(" ");
    var out = [];
    for (var i = 0; i < toks.length; i++) {
      var pair = i + 1 < toks.length ? PHRASES[(toks[i] + " " + toks[i + 1]).toLowerCase()] : null;
      if (pair) {
        out.push(pair);
        i += 1;
        continue;
      }
      out.push(token(toks[i], i === 0));
    }
    return out.join(" ");
  }

  /* No upper cap: Infinity = "no max". JSON turns it into null, which restore() reads back as the default. */
  var YOE_MAX = Infinity;
  var SALARY_MAX = Infinity;
  var SKILLS_SEED = ["Python", "SQL", "PyTorch", "TensorFlow", "Spark", "AWS", "Java", "Go", "Kubernetes", "pandas", "LangChain", "dbt"];
  var SKILLS = SKILLS_SEED.slice();
  var harvestKey = "";
  var CLEAR_ALL_TIP = "Clear all filters, search text and chips.";
  var state = defaults();
  var writing = false;
  var timer = null;
  var wrapTries = 0;

  function defaults() {
    return {
      yoeMin: 0,
      yoeMax: YOE_MAX,
      salaryMin: 0,
      salaryMax: SALARY_MAX,
      mode: "",
      jobType: "",
      easy: "",
      staffing: "",
      clearance: "",
      posted: "",
      regions: [],
      sources: [],
      skills: [],
      hideCitizenship: false,
      hideManagement: false,
      hideNonUs: false,
      hideNonFt: false,
      hideApplied: false
    };
  }

  function num(value) {
    if (value == null || value === "") return null;
    var n = Number(value);
    return isFinite(n) ? n : null;
  }

  function on(value) {
    return value === true || value === 1 || value === "1" || value === "true" || value === "yes";
  }

  function regionOf(job) {
    var raw = String(job && job.region || "").trim().toLowerCase();
    if (raw === "usa" || raw === "united states" || raw === "u.s." || raw === "u.s") return "us";
    if (raw === "in") return "india";
    return raw;
  }

  function modeOf(job) {
    var raw = String(job && (job.work_mode || job.work_mode_fallback) || "").toLowerCase();
    if (raw.indexOf("remote") !== -1) return "remote";
    if (raw.indexOf("hybrid") !== -1) return "hybrid";
    if (raw.indexOf("onsite") !== -1 || raw.indexOf("on-site") !== -1 || raw.indexOf("in person") !== -1 || raw.indexOf("in-person") !== -1) return "onsite";
    return "";
  }

  function kindOf(job) {
    var title = String(job && job.title || "").toLowerCase();
    if (on(job && job.c2c) || title.indexOf("contract") !== -1 || title.indexOf("c2c") !== -1) return "contract";
    if (title.indexOf("intern") !== -1) return "intern";
    return "fulltime";
  }

  function sourcesOf(job) {
    var names = job && Array.isArray(job.source_names) ? job.source_names : (job && job.source ? [job.source] : []);
    var out = [];
    for (var i = 0; i < names.length; i++) out.push(String(names[i] || "").toLowerCase());
    return out;
  }

  function skillBlob(job) {
    var tags = job && Array.isArray(job.skill_tags) ? job.skill_tags.join(" ") : "";
    return (tags + " " + String(job && job.title || "")).toLowerCase();
  }

  function ageDays(job, now) {
    var raw = job && (job.date_posted || job.date_posted_fallback) || "";
    var t = Date.parse(raw);
    if (!isFinite(t)) return null;
    return (now - t) / 86400000;
  }

  /* Same region rule as the portal list (catalog_tags.js) so the drawer and the
   * region select never disagree on which jobs a region holds. */
  function inRegion(job, want) {
    if (typeof jobMatchesCatalogRegion === "function") return jobMatchesCatalogRegion(job, want);
    return regionOf(job) === want;
  }

  function inRegions(job, regions) {
    for (var i = 0; i < regions.length; i++) {
      if (inRegion(job, regions[i])) return true;
    }
    return false;
  }

  function yoeAny(spec) { return spec.yoeMin <= 0 && spec.yoeMax >= YOE_MAX; }
  function salaryAny(spec) { return spec.salaryMin <= 0 && spec.salaryMax >= SALARY_MAX; }

  function passes(job, spec, now) {
    spec = spec || defaults();
    job = job || {};
    var clock = now || Date.now();
    if (!yoeAny(spec)) {
      var years = num(job.min_yoe);
      if (years == null) years = num(job.min_yoe_fallback);
      if (years == null || years < Math.min(spec.yoeMin, spec.yoeMax) || years > Math.max(spec.yoeMin, spec.yoeMax)) return false;
    }
    if (!salaryAny(spec)) {
      var pay = num(job.salary_min);
      if (pay == null) pay = num(job.salary_min_fallback);
      var payLo = Math.min(spec.salaryMin, spec.salaryMax) * 1000;
      var payHi = Math.max(spec.salaryMin, spec.salaryMax) * 1000;
      if (pay == null || pay < payLo || pay > payHi) return false;
    }
    if (spec.posted) {
      var windowDays = spec.posted === "3d" ? 3 : spec.posted === "7d" ? 7 : 15;
      var age = ageDays(job, clock);
      if (age == null || age > windowDays) return false;
    }
    if (spec.mode && modeOf(job) !== spec.mode) return false;
    if (spec.jobType && kindOf(job) !== spec.jobType) return false;
    if (spec.easy === "only" && !on(job.easy_apply)) return false;
    if (spec.easy === "hide" && on(job.easy_apply)) return false;
    if (spec.staffing === "only" && !on(job.staffing_agency)) return false;
    if (spec.staffing === "hide" && on(job.staffing_agency)) return false;
    if (spec.clearance === "require" && !on(job.clearance)) return false;
    if (spec.clearance === "hide" && on(job.clearance)) return false;
    if (spec.regions.length && !inRegions(job, spec.regions)) return false;
    if (spec.sources.length) {
      var have = sourcesOf(job);
      var hit = false;
      for (var s = 0; s < spec.sources.length; s++) {
        if (have.indexOf(String(spec.sources[s]).toLowerCase()) !== -1) hit = true;
      }
      if (!hit) return false;
    }
    var blob = skillBlob(job);
    for (var k = 0; k < spec.skills.length; k++) {
      if (blob.indexOf(String(spec.skills[k]).toLowerCase()) === -1) return false;
    }
    var title = String(job.title || "").toLowerCase();
    if (spec.hideCitizenship && (on(job.us_person) || on(job.citizenship))) return false;
    if (spec.hideManagement && /\b(staff|manager|director|principal)\b/.test(title)) return false;
    if (spec.hideNonUs) {
      if (typeof jobMatchesCatalogRegion === "function") {
        if (!jobMatchesCatalogRegion(job, "us")) return false;
      } else if (regionOf(job) && regionOf(job) !== "us") {
        return false;
      }
    }
    if (spec.hideNonFt && kindOf(job) !== "fulltime") return false;
    return true;
  }

  function legacy(spec) {
    spec = spec || defaults();
    var yoe = "";
    if (spec.yoeMin === 0 && spec.yoeMax <= 3) yoe = "le3";
    else if (spec.yoeMin === 0 && spec.yoeMax <= 5) yoe = "le5";
    else if (spec.yoeMin === 0 && spec.yoeMax <= 6) yoe = "le6";
    var salary = "";
    if (spec.salaryMin >= 200 && spec.salaryMax >= SALARY_MAX) salary = "ge200";
    else if (spec.salaryMin >= 150 && spec.salaryMax >= SALARY_MAX) salary = "ge150";
    else if (spec.salaryMin >= 100 && spec.salaryMax >= SALARY_MAX) salary = "ge100";
    else if (spec.salaryMin <= 0 && spec.salaryMax <= 120 && spec.salaryMax > 0) salary = "le120";
    var date = spec.posted === "3d" || spec.posted === "7d" ? spec.posted : "";
    var flags = "";
    if (spec.clearance === "require") flags = "clearance";
    else if (spec.staffing === "only") flags = "staffing_agency";
    return {
      yoe: yoe,
      salary: salary,
      mode: spec.mode || "",
      date: date,
      region: spec.regions.length === 1 ? spec.regions[0] : "",
      source: spec.sources.length === 1 ? spec.sources[0] : "",
      flags: flags,
      apply: spec.easy === "only" ? "easy_apply" : "",
      hideClearance: spec.clearance === "hide",
      hideYoe6: spec.yoeMax < 6 && spec.yoeMax < YOE_MAX,
      hideCitizenship: !!spec.hideCitizenship,
      hideManagement: !!spec.hideManagement,
      hideNonUs: !!spec.hideNonUs,
      hideNonFt: !!spec.hideNonFt || spec.jobType === "fulltime",
      hideApplied: !!spec.hideApplied
    };
  }

  function activeCount(spec) {
    spec = spec || defaults();
    var n = 0;
    if (!yoeAny(spec)) n += 1;
    if (!salaryAny(spec)) n += 1;
    if (spec.mode) n += 1;
    if (spec.jobType) n += 1;
    if (spec.easy) n += 1;
    if (spec.staffing) n += 1;
    if (spec.clearance) n += 1;
    if (spec.posted) n += 1;
    if (spec.regions.length) n += 1;
    if (spec.sources.length) n += 1;
    if (spec.skills.length) n += 1;
    if (spec.hideCitizenship || spec.hideManagement || spec.hideNonUs || spec.hideApplied) n += 1;
    return n;
  }

  function signature(spec) {
    spec = spec || state;
    return [
      spec.yoeMin, spec.yoeMax, spec.salaryMin, spec.salaryMax,
      spec.mode || "", spec.jobType || "", spec.easy || "",
      spec.staffing || "", spec.clearance || "", spec.posted || "",
      (spec.regions || []).slice().sort().join(","),
      (spec.sources || []).slice().sort().join(","),
      (spec.skills || []).slice().sort().join(","),
      spec.hideCitizenship ? 1 : 0,
      spec.hideManagement ? 1 : 0,
      spec.hideNonUs ? 1 : 0,
      spec.hideNonFt ? 1 : 0,
      spec.hideApplied ? 1 : 0
    ].join("\u001f");
  }

  /** Merge seed skills with catalog skill_tags. No skills_extract, no network. */
  function harvestSkills(jobs) {
    var counts = {};
    var i;
    for (i = 0; i < SKILLS_SEED.length; i++) counts[SKILLS_SEED[i]] = counts[SKILLS_SEED[i]] || 0;
    var src = Array.isArray(jobs) ? jobs : [];
    for (i = 0; i < src.length; i++) {
      var tags = src[i] && src[i].skill_tags;
      if (!Array.isArray(tags)) continue;
      for (var t = 0; t < tags.length; t++) {
        var name = String(tags[t] || "").trim();
        if (!name || name.length > 40) continue;
        counts[name] = (counts[name] || 0) + 1;
      }
    }
    for (i = 0; i < state.skills.length; i++) {
      if (state.skills[i]) counts[state.skills[i]] = counts[state.skills[i]] || 1;
    }
    var names = Object.keys(counts);
    names.sort(function (a, b) {
      var d = (counts[b] || 0) - (counts[a] || 0);
      if (d) return d;
      return a.toLowerCase().localeCompare(b.toLowerCase());
    });
    if (names.length > 80) names = names.slice(0, 80);
    SKILLS = names.length ? names : SKILLS_SEED.slice();
    return SKILLS.slice();
  }

  function boot() {
    if (typeof document === "undefined") return;
    var pop = document.getElementById("filters-popover");
    if (!pop) return;
    document.body.classList.add("jh-fd");
    if (typeof window !== "undefined") window.__JH_FD_VER = FD_VER;
    ensureStyle();
    holdDrawerOpen();
    if (!document.getElementById("jh-filter-drawer")) {
      build(pop);
      hideLegacy();
      wireSelects();
      watchOptions();
    } else {
      hideLegacy();
    }
    wrapRank();
    paint();
  }

  function ensureStyle() {
    var style = document.getElementById("jh-fd-critical");
    if (!style) {
      style = document.createElement("style");
      style.id = "jh-fd-critical";
      document.head.appendChild(style);
    }
    style.textContent =
      "#list-filters.open #filters-popover{display:flex !important;flex-direction:column !important;position:fixed !important;top:var(--jh-drawer-top,48px) !important;right:0 !important;bottom:0 !important;left:auto !important;width:min(440px,100vw) !important;min-width:0 !important;max-width:100vw !important;max-height:none !important;height:auto !important;z-index:90 !important;overflow:auto !important;background:var(--panel,var(--bg,#000)) !important;color:var(--text,#eee) !important;}" +
      "#jh-filter-drawer{display:block !important;width:100% !important;box-sizing:border-box;}" +
      "#filters-popover .jh-fd-legacy,#filters-popover .list-filter-controls.jh-fd-legacy,#filters-popover select.jh-fd-legacy{display:none !important;}" +
      "#filters-today,#ux-filter-tools,.ux-shortcuts,.list-filter-presets,.filters-popover-actions{display:block !important;}" +
      "body.jh-fd #list-filters.open::before{content:\"\";position:fixed;top:var(--jh-drawer-top,48px);right:0;bottom:0;width:min(440px,100vw);z-index:89;pointer-events:none;}";
  }

  /** Fixed popover sits outside #list-filters layout box; portal mouseleave would close it. */
  function holdDrawerOpen() {
    if (typeof document === "undefined" || document.documentElement.getAttribute("data-jh-fd-hold") === "1") return;
    document.documentElement.setAttribute("data-jh-fd-hold", "1");
    var filters = document.getElementById("list-filters");
    if (!filters) return;
    filters.addEventListener("mouseleave", function (event) {
      if (!document.body.classList.contains("jh-fd")) return;
      if (!filters.classList.contains("open")) return;
      /* Keep open while using the side drawer or list. Click-outside / Escape / Close dismiss. */
      event.stopImmediatePropagation();
    }, true);
  }

  function build(pop) {
    var rootEl = document.createElement("div");
    rootEl.id = "jh-filter-drawer";
    rootEl.innerHTML =
      '<header class="jh-fd-head">' +
      '<h2>Filters</h2><span id="jh-filter-count">All jobs</span>' +
      '<button type="button" class="jh-fd-clear-all" id="jh-fd-clear-all" hidden title="' + CLEAR_ALL_TIP + '" aria-label="' + CLEAR_ALL_TIP + '">Clear all</button>' +
      '<button type="button" class="jh-fd-close" id="jh-fd-close">Close</button></header>' +
      '<div class="jh-fd-active" id="jh-fd-active" role="group" aria-label="Active filters" hidden></div>' +
      row("Posted", pills("posted", [
        ["", "Anytime"], ["3d", "3 days"], ["7d", "7 days"], ["15d", "15 days"]
      ])) +
      section("Location", picker(PICKERS.regions, "Search regions")) +
      row("Work mode", pills("mode", [["", "Any"], ["remote", "Remote"], ["hybrid", "Hybrid"], ["onsite", "On-site"]])) +
      section("Experience", dual("yoe", 0, 1, { unit: "yrs", noun: "Years of experience" })) +
      section("Pay", dual("salary", 0, 10, { unit: "$K", noun: "Salary", help: "per year, in thousands of USD; empty Max = no limit" })) +
      row("Job type", pills("jobType", [["", "Any"], ["fulltime", "Full-time"], ["contract", "Contract"], ["intern", "Intern"]])) +
      row("Easy Apply", pills("easy", [["", "Any"], ["only", "Only"], ["hide", "Hide"]])) +
      section("Skills", picker(PICKERS.skills, "Search skills, e.g. Python")) +
      section("Sources", picker(PICKERS.sources, "Search sources, e.g. greenhouse")) +
      row("Clearance", pills("clearance", [["", "Any"], ["require", "Required"], ["hide", "Hide"]])) +
      row("Staffing", pills("staffing", [["", "Any"], ["hide", "Hide"], ["only", "Only"]])) +
      switchRow("hideCitizenship", "Hide citizenship / ITAR") +
      switchRow("hideManagement", "Hide management / staff+") +
      switchRow("hideNonUs", "Hide non-US") +
      switchRow("hideApplied", "Hide companies I've applied to") +
      '<details class="jh-fd-more"><summary>More filters: posted-date accuracy, apply link</summary><div id="jh-fd-more"></div></details>';
    pop.insertBefore(rootEl, pop.firstChild);
    paintSkills();
    paintRegions();
    paintFromSelect("source-filter", "jh-fd-sources", "sources");
    rootEl.addEventListener("click", onClick);
    rootEl.addEventListener("input", onInput);
    rootEl.addEventListener("change", onNumChange);
    rootEl.addEventListener("focusout", onNumChange);
    rootEl.addEventListener("keydown", onPickKey);
    rootEl.addEventListener("focusin", onPickFocus);
    var close = document.getElementById("jh-fd-close");
    if (close) close.addEventListener("click", function () {
      var toggle = document.getElementById("filters-toggle");
      if (toggle) toggle.click();
    });
    var clearAll = document.getElementById("jh-fd-clear-all");
    if (clearAll) clearAll.addEventListener("click", function () {
      /* The portal owns search, chips and saved state; OmniDex only has the selects. */
      closePickers(true);
      if (typeof window.__jhClearAllFilters === "function") window.__jhClearAllFilters();
      else {
        reset();
        push();
      }
    });
    moveMore();
  }

  function anyActive() {
    if (activeCount(state) > 0) return true;
    return typeof window !== "undefined" && typeof window.__jhFiltersActive === "function" && !!window.__jhFiltersActive();
  }

  /* Hidden keeps its box (filter_drawer.css) so the header never shifts. */
  function syncClearAll() {
    if (typeof document === "undefined") return;
    var btn = document.getElementById("jh-fd-clear-all");
    if (!btn) return;
    var show = anyActive();
    if (btn.hidden === !show) return;
    btn.hidden = !show;
    btn.setAttribute("aria-hidden", show ? "false" : "true");
    btn.tabIndex = show ? 0 : -1;
  }

  function section(title, html) {
    var slug = title.toLowerCase().replace(/[^a-z]+/g, "-");
    return '<section class="jh-fd-sec" data-sec="' + slug + '"><h3 class="jh-fd-label">' +
      '<button type="button" class="jh-fd-sec-toggle" aria-expanded="true" aria-controls="jh-fd-sec-' + slug + '">' +
      '<span class="jh-fd-sec-title">' + title + '</span><span class="jh-fd-badge" hidden></span>' +
      '<span class="jh-fd-chev" aria-hidden="true">\u25be</span></button></h3>' +
      '<div class="jh-fd-sec-body" id="jh-fd-sec-' + slug + '">' + html + "</div></section>";
  }
  /* One blue heading on the left, the control on the right. No nested sub-label. */
  function row(title, html) {
    var slug = title.toLowerCase().replace(/[^a-z]+/g, "-");
    return '<div class="jh-fd-row" data-sec="' + slug + '"><span class="jh-fd-label jh-fd-label-inline">' + title +
      '<span class="jh-fd-badge" hidden></span></span><div class="jh-fd-row-ctrl">' + html + "</div></div>";
  }
  function pills(key, options) {
    PILL_LABELS[key] = {};
    for (var p = 0; p < options.length; p++) PILL_LABELS[key][options[p][0]] = options[p][1];
    var html = '<div class="jh-fd-pills" role="radiogroup" aria-label="' + key + '">';
    for (var i = 0; i < options.length; i++) {
      html += '<button type="button" class="jh-fd-pill" data-key="' + key + '" data-value="' + options[i][0] + '" aria-pressed="false">' + options[i][1] + "</button>";
    }
    return html + "</div>";
  }
  function dual(key, min, step, o) {
    function box(end, caption) {
      return '<label class="jh-fd-num"><span class="jh-fd-cap">' + caption + "</span>" +
        '<span class="jh-fd-box"><input type="number" inputmode="numeric" data-num="' + key + '" data-end="' + end + '" min="' + min + '" step="' + step +
        '" value="' + (end === "min" ? min : "") + '" placeholder="' + (end === "min" ? "0" : "Any") +
        '" aria-label="' + o.noun + " " + (end === "min" ? "minimum" : "maximum, empty for no limit") + '">' +
        '<em class="jh-fd-unit">' + o.unit + "</em></span></label>";
    }
    return '<div class="jh-fd-field jh-fd-range">' +
      '<div class="jh-fd-read" id="jh-fd-' + key + '-read">Any</div>' +
      '<div class="jh-fd-nums">' + box("min", "Min") + '<span class="jh-fd-to">to</span>' + box("max", "Max") + "</div>" +
      (o.help ? '<div class="jh-fd-help">' + o.help + "</div>" : "") +
      "</div>";
  }
  function switchRow(key, label) {
    SWITCH_LABELS[key] = label;
    return '<button type="button" class="jh-fd-switch" data-switch="' + key + '" role="switch" aria-checked="false"><span class="jh-fd-switch-name">' +
      label + '</span><span class="jh-fd-knob" aria-hidden="true"></span></button>';
  }

  /* Same chips → flip is-on in place. Rebuilding would detach the clicked chip, and
     document click-outside handlers would then close the drawer. */
  function fillChips(host, key, items, emptyText) {
    var kids = host.children || [];
    var same = items.length > 0 && kids.length === items.length;
    for (var k = 0; same && k < items.length; k++) {
      same = kids[k].getAttribute("data-multi") === key && kids[k].getAttribute("data-value") === items[k].value;
    }
    if (same) {
      for (var j = 0; j < items.length; j++) {
        kids[j].classList.toggle("is-on", items[j].on);
        kids[j].setAttribute("aria-pressed", items[j].on ? "true" : "false");
      }
      return;
    }
    var html = "";
    for (var i = 0; i < items.length; i++) {
      html += '<button type="button" class="jh-fd-chip' + (items[i].on ? " is-on" : "") + '" data-multi="' + key +
        '" data-value="' + items[i].value.replace(/"/g, "&quot;") + '" aria-pressed="' + (items[i].on ? "true" : "false") + '">' +
        items[i].label + "</button>";
    }
    host.innerHTML = items.length ? html : '<p class="jh-fd-empty">' + emptyText + "</p>";
  }

  function paintSkills() {
    paintPicker(PICKERS.skills);
  }

  /* Sources is the only select-backed list left; regions has its own picker too. */
  function paintFromSelect(selectId, hostId, key) {
    paintPicker(key === "regions" ? PICKERS.regions : PICKERS.sources);
  }

  function yoeText(a, b) {
    if (a > b) { var t = a; a = b; b = t; }
    if (a <= 0 && b >= YOE_MAX) return "Any";
    if (b >= YOE_MAX) return a + "+ years";
    if (a <= 0) return "Up to " + b + (b === 1 ? " year" : " years");
    if (a === b) return a + (a === 1 ? " year" : " years");
    return a + " to " + b + " years";
  }
  function salaryText(a, b) {
    if (a > b) { var t = a; a = b; b = t; }
    if (a <= 0 && b >= SALARY_MAX) return "Any";
    if (b >= SALARY_MAX) return "$" + a + "K+";
    if (a <= 0) return "Up to $" + b + "K";
    return "$" + a + "K to $" + b + "K";
  }

  /* Search pickers (regions, skills, sources): type to see matching bubbles, click one to add it,
     click a selected chip to drop it. state[key] keeps the same array shape as before. */
  var PILL_LABELS = {};
  var SWITCH_LABELS = { hideNonFt: "Hide non-full-time" };
  var PICKERS = {
    regions: { key: "regions", input: "jh-fd-region-q", chips: "jh-fd-regions", list: "jh-fd-rs-list", wrap: "jh-fd-rs", noun: "region",
      empty: "No matching region", focusOpen: false, options: function () { return selectOptions("region-filter"); } },
    skills: { key: "skills", input: "jh-fd-skill-q", chips: "jh-fd-skills", list: "jh-fd-skl-list", wrap: "jh-fd-skl", noun: "skill",
      empty: "No matching skill", focusOpen: true, options: function () {
        return SKILLS.map(function (name) { return { value: String(name), label: skillText(name) }; });
      } },
    sources: { key: "sources", input: "jh-fd-source-q", chips: "jh-fd-sources", list: "jh-fd-src-list", wrap: "jh-fd-src", noun: "source",
      empty: "No matching source", focusOpen: true, stayOpen: true, options: function () { return selectOptions("source-filter"); } }
  };
  var pickOpen = {};
  var pickActive = {};
  var inClick = false;
  var rankCounts = false;
  var deferred = {};

  /* Re-rendering inside a click would detach the clicked node, and the portal's
     click-outside handler would then close the drawer. Run those paints after the click. */
  function later(name, fn) {
    if (!inClick) { fn(); return; }
    if (deferred[name]) return;
    deferred[name] = true;
    setTimeout(function () {
      deferred[name] = false;
      fn();
    }, 0);
  }

  function attr(text) {
    return String(text).replace(/&/g, "&amp;").replace(/"/g, "&quot;").replace(/</g, "&lt;");
  }

  function selectOptions(id) {
    var sel = document.getElementById(id);
    var out = [];
    if (!sel) return out;
    for (var i = 0; i < sel.options.length; i++) {
      var value = sel.options[i].value;
      if (!value) continue;
      out.push({ value: value.replace(/"/g, ""), label: sel.options[i].textContent || value });
    }
    return out;
  }

  /* "indeed (12)" → "indeed" for chips; suggestions keep the count. */
  function bareLabel(label) {
    return String(label).replace(/\s*\(\d[\d,]*\)\s*$/, "");
  }

  /* Display-only skill casing via skillLabel above. Stored values are never changed. */
  function skillText(name) {
    return skillLabel(name);
  }

  function pickLabel(cfg, value, opts) {
    for (var i = 0; i < opts.length; i++) if (opts[i].value === value) return bareLabel(opts[i].label);
    return cfg && cfg.key === "skills" ? skillText(value) : value;
  }

  function picker(cfg, placeholder) {
    return '<div class="jh-fd-rs" id="' + cfg.wrap + '" data-pick="' + cfg.key + '"><div class="jh-fd-rs-box">' +
      '<span class="jh-fd-rs-chips" id="' + cfg.chips + '" role="group" aria-label="Selected ' + cfg.noun + 's"></span>' +
      '<input type="text" id="' + cfg.input + '" class="jh-fd-rs-input" role="combobox" aria-expanded="false" aria-controls="' + cfg.list +
      '" aria-autocomplete="list" autocomplete="off" spellcheck="false" placeholder="' + placeholder + '" aria-label="Search ' + cfg.noun + 's"></div>' +
      '<div class="jh-fd-rs-list" id="' + cfg.list + '" role="listbox" aria-label="Matching ' + cfg.noun + 's" hidden></div></div>';
  }

  function pickerFor(el) {
    if (!el || !el.id) return null;
    for (var name in PICKERS) if (PICKERS[name].input === el.id) return PICKERS[name];
    return null;
  }

  /* Contains match, case-insensitive; prefix matches first; selected values are left out. */
  function pickMatches(cfg, opts, q) {
    var lq = String(q || "").toLowerCase();
    var chosen = state[cfg.key] || [];
    var starts = [];
    var inside = [];
    for (var i = 0; i < opts.length; i++) {
      if (chosen.indexOf(opts[i].value) !== -1) continue;
      var l = String(opts[i].label).toLowerCase();
      var v = String(opts[i].value).toLowerCase();
      if (!lq) inside.push(opts[i]);
      else if (l.indexOf(lq) === 0 || v.indexOf(lq) === 0) starts.push(opts[i]);
      else if (l.indexOf(lq) !== -1 || v.indexOf(lq) !== -1) inside.push(opts[i]);
    }
    return starts.concat(inside).slice(0, 12);
  }

  function paintRegions() {
    paintPicker(PICKERS.regions);
  }

  function paintPicker(cfg) {
    if (typeof document === "undefined" || !cfg) return;
    later("pick-" + cfg.key, function () { renderPicker(cfg); });
  }

  function renderPicker(cfg) {
    var chips = document.getElementById(cfg.chips);
    var list = document.getElementById(cfg.list);
    var input = document.getElementById(cfg.input);
    if (!chips || !list || !input) return;
    var opts = cfg.options();
    var chosen = state[cfg.key] || [];
    var html = "";
    for (var i = 0; i < chosen.length; i++) {
      var lab = pickLabel(cfg, chosen[i], opts);
      html += '<button type="button" class="jh-fd-chip jh-fd-pchip is-on" data-multi="' + cfg.key + '" data-value="' + attr(chosen[i]) +
        '" aria-pressed="true" aria-label="Remove ' + cfg.noun + " " + attr(lab) + '">' + attr(lab) + '<span class="jh-fd-x" aria-hidden="true">\u00d7</span></button>';
    }
    if (chips.getAttribute("data-sig") !== html) {
      chips.innerHTML = html;
      chips.setAttribute("data-sig", html);
    }
    if (!pickOpen[cfg.key]) {
      list.hidden = true;
      input.setAttribute("aria-expanded", "false");
      input.removeAttribute("aria-activedescendant");
      return;
    }
    var matches = pickMatches(cfg, opts, String(input.value || "").trim());
    var active = pickActive[cfg.key] == null ? -1 : pickActive[cfg.key];
    if (active >= matches.length) active = pickActive[cfg.key] = matches.length - 1;
    var out = "";
    for (var m = 0; m < matches.length; m++) {
      out += '<button type="button" role="option" id="' + cfg.list + "-" + m + '" class="jh-fd-sug' + (m === active ? " is-active" : "") +
        '" data-pick="' + cfg.key + '" data-value="' + attr(matches[m].value) + '" aria-selected="' + (m === active ? "true" : "false") +
        '" tabindex="-1">' + attr(matches[m].label) + "</button>";
    }
    list.innerHTML = matches.length ? out : '<p class="jh-fd-empty" role="status">' + cfg.empty + "</p>";
    list.hidden = false;
    input.setAttribute("aria-expanded", "true");
    if (active >= 0) input.setAttribute("aria-activedescendant", cfg.list + "-" + active);
    else input.removeAttribute("aria-activedescendant");
  }

  function addPick(cfg, value) {
    if (!cfg || !value) return;
    if (state[cfg.key].indexOf(value) === -1) state[cfg.key] = state[cfg.key].concat([value]);
    var input = document.getElementById(cfg.input);
    if (input) input.value = "";
    /* Sources keep the list open: remaining unselected bubbles stay, and a query
       still narrows them the same way region search does. Other pickers close. */
    pickOpen[cfg.key] = cfg.stayOpen ? true : false;
    pickActive[cfg.key] = -1;
    if (input) input.focus();
    applyNow();
  }

  function closePickers(clearText) {
    for (var name in PICKERS) {
      pickOpen[name] = false;
      pickActive[name] = -1;
      var input = document.getElementById(PICKERS[name].input);
      if (input && clearText) input.value = "";
      paintPicker(PICKERS[name]);
    }
  }

  function onPickFocus(event) {
    var cfg = pickerFor(event.target);
    if (!cfg || !cfg.focusOpen || pickOpen[cfg.key]) return;
    pickOpen[cfg.key] = true;
    pickActive[cfg.key] = -1;
    paintPicker(cfg);
  }

  function onPickKey(event) {
    var cfg = pickerFor(event.target);
    if (!cfg) return;
    var input = event.target;
    var key = event.key;
    var q = String(input.value || "").trim();
    var matches = pickOpen[cfg.key] ? pickMatches(cfg, cfg.options(), q) : [];
    if (key === "ArrowDown" || key === "ArrowUp") {
      event.preventDefault();
      if (!pickOpen[cfg.key]) {
        pickOpen[cfg.key] = true;
        pickActive[cfg.key] = -1;
        matches = pickMatches(cfg, cfg.options(), q);
      }
      var n = matches.length;
      var a = pickActive[cfg.key] == null ? -1 : pickActive[cfg.key];
      if (n) pickActive[cfg.key] = key === "ArrowDown" ? (a + 1) % n : (a <= 0 ? n - 1 : a - 1);
      paintPicker(cfg);
    } else if (key === "Enter") {
      if (!pickOpen[cfg.key] || !matches.length) return;
      event.preventDefault();
      var at = pickActive[cfg.key] >= 0 ? pickActive[cfg.key] : 0;
      addPick(cfg, matches[at].value);
    } else if (key === "Escape") {
      if (pickOpen[cfg.key]) {
        event.preventDefault();
        event.stopPropagation();
        pickOpen[cfg.key] = false;
        pickActive[cfg.key] = -1;
        paintPicker(cfg);
      }
    } else if (key === "Backspace" && !input.value && state[cfg.key].length) {
      state[cfg.key] = state[cfg.key].slice(0, -1);
      applyNow();
    }
  }

  /* Active-filter chips under the header: one per non-default value; click to remove just that one. */
  function activeChips() {
    var d = defaults();
    var out = [];
    function add(field, value, label) { out.push({ field: field, value: value == null ? "" : value, label: label }); }
    var pl = function (key) { return (PILL_LABELS[key] || {})[state[key]] || state[key]; };
    if (state.posted) add("posted", "", "Posted: " + pl("posted"));
    var ro = selectOptions("region-filter");
    for (var r = 0; r < state.regions.length; r++) add("regions", state.regions[r], pickLabel(PICKERS.regions, state.regions[r], ro));
    if (state.mode) add("mode", "", pl("mode"));
    if (!yoeAny(state)) add("yoe", "", yoeText(state.yoeMin, state.yoeMax));
    if (!salaryAny(state)) add("salary", "", salaryText(state.salaryMin, state.salaryMax));
    if (state.jobType) add("jobType", "", pl("jobType"));
    if (state.easy) add("easy", "", "Easy Apply: " + pl("easy"));
    for (var k = 0; k < state.skills.length; k++) add("skills", state.skills[k], skillText(state.skills[k]));
    var so = selectOptions("source-filter");
    for (var q = 0; q < state.sources.length; q++) add("sources", state.sources[q], "Source: " + pickLabel(PICKERS.sources, state.sources[q], so));
    if (state.clearance) add("clearance", "", "Clearance: " + pl("clearance"));
    if (state.staffing) add("staffing", "", "Staffing: " + pl("staffing"));
    for (var sw in SWITCH_LABELS) if (state[sw] && state[sw] !== d[sw]) add(sw, "", SWITCH_LABELS[sw]);
    return out;
  }

  function clearOne(field, value) {
    var d = defaults();
    if (field === "yoe") { state.yoeMin = d.yoeMin; state.yoeMax = d.yoeMax; return; }
    if (field === "salary") { state.salaryMin = d.salaryMin; state.salaryMax = d.salaryMax; return; }
    if (Array.isArray(state[field])) {
      state[field] = state[field].filter(function (v) { return v !== value; });
      return;
    }
    if (Object.prototype.hasOwnProperty.call(d, field)) state[field] = d[field];
  }

  function paintActive() {
    later("active", function () {
      var host = document.getElementById("jh-fd-active");
      if (!host) return;
      var chips = activeChips();
      var html = "";
      for (var i = 0; i < chips.length; i++) {
        html += '<button type="button" class="jh-fd-achip" data-clear="' + chips[i].field + '" data-value="' + attr(chips[i].value) +
          '" aria-label="Remove filter ' + attr(chips[i].label) + '">' + attr(chips[i].label) + '<span class="jh-fd-x" aria-hidden="true">\u00d7</span></button>';
      }
      if (host.getAttribute("data-sig") !== html) {
        host.innerHTML = html;
        host.setAttribute("data-sig", html);
      }
      host.hidden = !chips.length;
    });
  }

  var SECTION_COUNTS = {
    posted: function (st) { return st.posted ? 1 : 0; },
    location: function (st) { return st.regions.length; },
    "work-mode": function (st) { return st.mode ? 1 : 0; },
    experience: function (st) { return yoeAny(st) ? 0 : 1; },
    pay: function (st) { return salaryAny(st) ? 0 : 1; },
    "job-type": function (st) { return st.jobType ? 1 : 0; },
    "easy-apply": function (st) { return st.easy ? 1 : 0; },
    skills: function (st) { return st.skills.length; },
    sources: function (st) { return st.sources.length; },
    clearance: function (st) { return st.clearance ? 1 : 0; },
    staffing: function (st) { return st.staffing ? 1 : 0; }
  };

  function paintSections() {
    var secs = document.querySelectorAll("#jh-filter-drawer .jh-fd-sec, #jh-filter-drawer .jh-fd-row");
    for (var i = 0; i < secs.length; i++) {
      var fn = SECTION_COUNTS[secs[i].getAttribute("data-sec")];
      var badge = secs[i].querySelector(".jh-fd-badge");
      if (!fn || !badge) continue;
      var n = fn(state);
      var text = n ? String(n) : "";
      if (badge.textContent !== text) badge.textContent = text;
      badge.hidden = !n;
      badge.setAttribute("aria-label", n + " active");
    }
    /* Pages that never route through JHListSearch.rank get an active-filter count instead of a stale "All jobs". */
    var count = document.getElementById("jh-filter-count");
    if (count && !rankCounts) {
      var a = activeCount(state);
      var label = a ? (a === 1 ? "1 filter on" : a + " filters on") : "All jobs";
      if (count.textContent !== label) count.textContent = label;
    }
    var more = document.getElementById("jh-fd-more");
    var details = more && more.parentElement;
    if (details) details.hidden = !more.children.length;
  }

  function paint() {
    if (typeof document === "undefined") return;
    var pills = document.querySelectorAll(".jh-fd-pill");
    for (var i = 0; i < pills.length; i++) {
      var key = pills[i].getAttribute("data-key");
      var pressed = String(state[key] || "") === pills[i].getAttribute("data-value");
      pills[i].setAttribute("aria-pressed", pressed ? "true" : "false");
      pills[i].classList.toggle("is-on", pressed);
    }
    var switches = document.querySelectorAll(".jh-fd-switch");
    for (var s = 0; s < switches.length; s++) {
      var onSwitch = !!state[switches[s].getAttribute("data-switch")];
      switches[s].setAttribute("aria-checked", onSwitch ? "true" : "false");
    }
    syncRange("yoe", state.yoeMin, state.yoeMax, yoeText);
    syncRange("salary", state.salaryMin, state.salaryMax, salaryText);
    paintSkills();
    paintRegions();
    paintFromSelect("source-filter", "jh-fd-sources", "sources");
    syncToggleWord(activeCount(state));
    syncClearAll();
    paintSections();
    paintActive();
  }

  /* Portal owns "FILTERS · N jobs". Only fill a bare Filters label when no job count is present. */
  function syncToggleWord(activeN) {
    var word = document.getElementById("filters-toggle-word");
    if (!word) return;
    var cur = String(word.textContent || "");
    if (/\bjobs?\b/i.test(cur)) return;
    var next = activeN ? "Filters · " + activeN : "Filters";
    if (cur !== next) word.textContent = next;
  }

  function syncRange(key, min, max, label) {
    var read = document.getElementById("jh-fd-" + key + "-read");
    if (read) read.textContent = label(min, max);
    var nums = document.querySelectorAll('[data-num="' + key + '"]');
    for (var n = 0; n < nums.length; n++) {
      if (nums[n] === document.activeElement) continue;
      var v = nums[n].getAttribute("data-end") === "min" ? min : max;
      var text = isFinite(v) ? String(v) : "";
      if (nums[n].value !== text) nums[n].value = text;
    }
  }

  function onClick(event) {
    inClick = true;
    try {
      onClickInner(event);
    } finally {
      inClick = false;
    }
  }

  function onClickInner(event) {
    var secBtn = event.target.closest && event.target.closest(".jh-fd-sec-toggle");
    if (secBtn) {
      var sec = secBtn.closest(".jh-fd-sec");
      var open = secBtn.getAttribute("aria-expanded") !== "true";
      secBtn.setAttribute("aria-expanded", open ? "true" : "false");
      if (sec) sec.classList.toggle("is-collapsed", !open);
      return;
    }
    var achip = event.target.closest && event.target.closest(".jh-fd-achip");
    if (achip) {
      clearOne(achip.getAttribute("data-clear"), achip.getAttribute("data-value"));
      applyNow();
      return;
    }
    var pill = event.target.closest && event.target.closest(".jh-fd-pill");
    if (pill) {
      state[pill.getAttribute("data-key")] = pill.getAttribute("data-value") || "";
      applyNow();
      return;
    }
    var sug = event.target.closest && event.target.closest(".jh-fd-sug");
    if (sug) {
      addPick(PICKERS[sug.getAttribute("data-pick")], sug.getAttribute("data-value"));
      return;
    }
    var chip = event.target.closest && event.target.closest(".jh-fd-chip");
    if (chip) {
      var pk = PICKERS[chip.getAttribute("data-multi")];
      toggleList(chip.getAttribute("data-multi"), chip.getAttribute("data-value"));
      applyNow();
      if (pk) {
        var pin = document.getElementById(pk.input);
        if (pin) pin.focus();
      }
      return;
    }
    var wrapEl = event.target.closest && event.target.closest(".jh-fd-rs");
    for (var name in PICKERS) {
      if (pickOpen[name] && (!wrapEl || wrapEl.getAttribute("data-pick") !== name)) {
        pickOpen[name] = false;
        paintPicker(PICKERS[name]);
      }
    }
    var sw = event.target.closest && event.target.closest(".jh-fd-switch");
    if (sw) {
      var key = sw.getAttribute("data-switch");
      state[key] = !state[key];
      applyNow();
      return;
    }
    var all = event.target.closest && event.target.closest("[data-all]");
    if (all) {
      fillAll(all.getAttribute("data-all"));
      applyNow();
      return;
    }
    var none = event.target.closest && event.target.closest("[data-none]");
    if (none) {
      state[none.getAttribute("data-none")] = [];
      applyNow();
    }
  }

  function toggleList(key, value) {
    if (!value) return;
    var list = state[key].slice();
    var at = list.indexOf(value);
    if (at === -1) list.push(value);
    else list.splice(at, 1);
    state[key] = list;
  }

  function fillAll(key) {
    var id = key === "regions" ? "region-filter" : "source-filter";
    var sel = document.getElementById(id);
    var list = [];
    if (!sel) return;
    for (var i = 0; i < sel.options.length; i++) {
      if (sel.options[i].value) list.push(sel.options[i].value);
    }
    state[key] = list;
  }

  function onInput(event) {
    var t = event.target;
    if (!t) return;
    var pq = pickerFor(t);
    if (pq) { pickOpen[pq.key] = true; pickActive[pq.key] = -1; paintPicker(pq); return; }
    var end = t.getAttribute("data-end");
    var range = t.getAttribute("data-num");
    if (!range || !end) return;
    var raw = String(t.value).trim();
    var value = raw === "" ? (end === "min" ? 0 : Infinity) : Number(raw);
    if (isNaN(value)) return;
    value = Math.max(0, value);
    state[range + (end === "min" ? "Min" : "Max")] = value;
    paint();
    if (timer) clearTimeout(timer);
    timer = setTimeout(push, 180);
  }

  /* On commit, a min above max swaps so the boxes read low → high. */
  function onNumChange(event) {
    var key = event.target && event.target.getAttribute("data-num");
    if (!key) return;
    var lo = key + "Min";
    var hi = key + "Max";
    if (state[lo] > state[hi]) {
      var t = state[lo];
      state[lo] = state[hi];
      state[hi] = t;
    }
    syncRange("yoe", state.yoeMin, state.yoeMax, yoeText);
    syncRange("salary", state.salaryMin, state.salaryMax, salaryText);
    applyNow();
  }

  function clamp(value, min, max) {
    return Math.min(max, Math.max(min, value));
  }

  function applyNow() {
    paint();
    if (timer) clearTimeout(timer);
    timer = setTimeout(push, 180);
  }

  function push() {
    timer = null;
    var spec = legacy(state);
    writing = true;
    if (typeof window !== "undefined") window.__jhFilterBatch = true;
    setVal("yoe-filter", spec.yoe);
    setVal("salary-filter", spec.salary);
    setVal("work-mode-filter", spec.mode);
    setVal("date-filter", spec.date);
    setVal("region-filter", spec.region);
    setVal("source-filter", spec.source);
    setVal("flags-filter", spec.flags);
    setVal("apply-filter", spec.apply);
    setCheck("hide-clearance", spec.hideClearance);
    setCheck("hide-yoe6", spec.hideYoe6);
    setCheck("hide-citizenship", spec.hideCitizenship);
    setCheck("hide-management", spec.hideManagement);
    setCheck("hide-non-us", spec.hideNonUs);
    setCheck("hide-non-ft", spec.hideNonFt);
    setCheck("hide-applied-co", spec.hideApplied);
    writing = false;
    if (typeof window !== "undefined") window.__jhFilterBatch = false;
    /* One blaze-1 path: flush uses invalidateFilteredCache + debounce-friendly render. No catalog refetch. */
    if (window.__jhSearchFlush) window.__jhSearchFlush();
    else {
      var search = document.getElementById("search");
      if (search) search.dispatchEvent(new Event("input", { bubbles: true }));
    }
    paint();
  }

  function setVal(id, value) {
    var el = document.getElementById(id);
    if (!el || el.value === value) return;
    el.value = value;
    el.dispatchEvent(new Event("change", { bubbles: true }));
  }

  function setCheck(id, value) {
    var el = document.getElementById(id);
    if (!el || el.checked === !!value) return;
    el.checked = !!value;
    el.dispatchEvent(new Event("change", { bubbles: true }));
  }

  var LEGACY_FIELDS = {
    "yoe-filter": "yoe",
    "salary-filter": "salary",
    "work-mode-filter": "mode",
    "date-filter": "date",
    "region-filter": "region",
    "source-filter": "source",
    "flags-filter": "flags",
    "apply-filter": "apply",
    "hide-clearance": "hideClearance",
    "hide-yoe6": "hideYoe6",
    "hide-citizenship": "hideCitizenship",
    "hide-management": "hideManagement",
    "hide-non-us": "hideNonUs",
    "hide-non-ft": "hideNonFt",
    "hide-applied-co": "hideApplied"
  };
  /* hide* before yoe so a "≤ N years" select wins over hide-yoe6 being off. */
  var ADOPT_ORDER = [
    "hideClearance", "hideYoe6", "hideCitizenship", "hideManagement", "hideNonUs", "hideNonFt", "hideApplied",
    "flags", "apply", "yoe", "salary", "mode", "date", "region", "source"
  ];

  /**
   * Take one legacy select/checkbox value. No-op when the drawer already maps
   * to it, so multi-select regions and precise bounds survive. An empty value
   * clears the field (a cleared region select empties the region list).
   */
  function adoptField(key, value) {
    var cur = legacy(state);
    if (!Object.prototype.hasOwnProperty.call(cur, key)) return false;
    var isBool = typeof cur[key] === "boolean";
    var next = isBool ? on(value) : (value == null ? "" : String(value));
    if (cur[key] === next) return false;
    switch (key) {
      case "yoe":
        state.yoeMin = 0;
        state.yoeMax = next === "le3" ? 3 : (next === "lt5" || next === "le5") ? 5 : next === "le6" ? 6 : YOE_MAX;
        break;
      case "salary":
        if (next === "ge100" || next === "ge150" || next === "ge200") {
          state.salaryMin = Number(next.slice(2));
          state.salaryMax = SALARY_MAX;
        } else if (next === "le120") {
          state.salaryMin = 0;
          state.salaryMax = 120;
        } else {
          state.salaryMin = 0;
          state.salaryMax = SALARY_MAX;
        }
        break;
      case "mode":
        state.mode = next === "remote" || next === "hybrid" || next === "onsite" ? next : "";
        break;
      case "date":
        state.posted = next === "3d" || next === "7d" || next === "15d" ? next : "";
        break;
      case "region":
        state.regions = next ? [next] : [];
        break;
      case "source":
        state.sources = next ? [next] : [];
        break;
      case "flags":
        if (cur.flags === "clearance") state.clearance = "";
        if (cur.flags === "staffing_agency") state.staffing = "";
        if (next === "clearance") state.clearance = "require";
        else if (next === "staffing_agency") state.staffing = "only";
        break;
      case "apply":
        if (next === "easy_apply") state.easy = "only";
        else if (state.easy === "only") state.easy = "";
        break;
      case "hideClearance":
        if (next) state.clearance = "hide";
        else if (state.clearance === "hide") state.clearance = "";
        break;
      case "hideYoe6":
        if (next) {
          if (state.yoeMax >= 6) state.yoeMax = 5;
          if (state.yoeMin > state.yoeMax) state.yoeMin = 0;
        } else if (state.yoeMax < 6) {
          state.yoeMax = YOE_MAX;
        }
        break;
      case "hideNonFt":
        state.hideNonFt = next;
        if (!next && state.jobType === "fulltime") state.jobType = "";
        break;
      default:
        state[key] = next;
    }
    return true;
  }

  /** Portal pushes its own filter state here after any programmatic change. */
  function adoptLegacy(values) {
    if (!values || typeof values !== "object") return false;
    if (timer) {
      clearTimeout(timer);
      timer = null;
    }
    var changed = false;
    for (var i = 0; i < ADOPT_ORDER.length; i++) {
      var key = ADOPT_ORDER[i];
      if (Object.prototype.hasOwnProperty.call(values, key) && adoptField(key, values[key])) changed = true;
    }
    if (changed) paint();
    else syncClearAll();
    return changed;
  }

  function wireSelects() {
    Object.keys(LEGACY_FIELDS).forEach(function (id) {
      var el = document.getElementById(id);
      if (!el) return;
      el.addEventListener("change", function () {
        if (writing) return;
        pull(id);
        paint();
      });
    });
  }

  /** One control changed: adopt only that field. */
  function pull(id) {
    var key = LEGACY_FIELDS[id];
    var el = typeof document !== "undefined" ? document.getElementById(id) : null;
    if (!key || !el) return false;
    var changed = adoptField(key, el.type === "checkbox" ? el.checked : el.value);
    if (key === "hideYoe6") {
      var yoeSel = document.getElementById("yoe-filter");
      if (yoeSel && adoptField("yoe", yoeSel.value)) changed = true;
    }
    return changed;
  }

  /** Back to defaults in place (portal and tests hold a reference to state). */
  function reset() {
    if (timer) {
      clearTimeout(timer);
      timer = null;
    }
    var fresh = defaults();
    for (var key in fresh) {
      if (Object.prototype.hasOwnProperty.call(fresh, key)) state[key] = fresh[key];
    }
    paint();
  }

  /** Non-default fields only, or null. Small enough to persist per user. */
  function snapshot() {
    var base = defaults();
    var out = {};
    var n = 0;
    for (var key in base) {
      if (!Object.prototype.hasOwnProperty.call(base, key)) continue;
      var value = state[key];
      if (Array.isArray(base[key])) {
        if (value && value.length) {
          out[key] = value.slice(0, 40);
          n += 1;
        }
      } else if (value !== base[key]) {
        out[key] = value;
        n += 1;
      }
    }
    return n ? out : null;
  }

  /** Replace state from a snapshot(); unknown keys and bad types fall back to defaults. */
  function restore(spec) {
    if (timer) {
      clearTimeout(timer);
      timer = null;
    }
    var fresh = defaults();
    var src = spec && typeof spec === "object" ? spec : {};
    for (var key in fresh) {
      if (!Object.prototype.hasOwnProperty.call(fresh, key)) continue;
      var base = fresh[key];
      var value = src[key];
      if (Array.isArray(base)) {
        var list = [];
        if (Array.isArray(value)) {
          for (var i = 0; i < value.length && list.length < 40; i++) {
            if (typeof value[i] === "string" && value[i]) list.push(value[i]);
          }
        }
        state[key] = list;
      } else if (typeof base === "number") {
        var n = num(value);
        state[key] = n == null ? base : clamp(n, 0, key.indexOf("yoe") === 0 ? YOE_MAX : SALARY_MAX);
      } else if (typeof base === "boolean") {
        state[key] = value === true;
      } else {
        state[key] = typeof value === "string" ? value : base;
      }
    }
    if (state.yoeMin > state.yoeMax) { var ty = state.yoeMin; state.yoeMin = state.yoeMax; state.yoeMax = ty; }
    if (state.salaryMin > state.salaryMax) { var ts = state.salaryMin; state.salaryMin = state.salaryMax; state.salaryMax = ts; }
    paint();
  }

  function hideLegacy() {
    ["yoe-filter", "salary-filter", "work-mode-filter", "date-filter", "region-filter", "source-filter", "flags-filter"].forEach(function (id) {
      var el = document.getElementById(id);
      if (!el) return;
      if (el.closest && (el.closest("#ux-filter-tools") || el.closest(".ux-shortcuts") || el.closest(".list-filter-presets") || el.closest("#jh-fd-more"))) return;
      el.classList.add("jh-fd-legacy");
      el.style.display = "none";
      var group = el.closest ? el.closest(".list-filter-group") : null;
      if (group) {
        group.classList.add("jh-fd-legacy");
        group.style.display = "none";
      }
      var row = el.closest ? el.closest(".list-filter-controls") : null;
      if (row) {
        var visible = 0;
        var kids = row.querySelectorAll(".list-filter-group");
        for (var i = 0; i < kids.length; i++) {
          if (!kids[i].classList.contains("jh-fd-legacy") && kids[i].style.display !== "none") visible += 1;
        }
        if (!visible) {
          row.classList.add("jh-fd-legacy");
          row.style.display = "none";
        }
      }
    });
    var grid = document.getElementById("fit-hide-grid");
    if (grid && !(grid.closest && grid.closest("#ux-filter-tools"))) {
      grid.classList.add("jh-fd-legacy");
      grid.style.display = "none";
    }
  }

  function moveMore() {
    var more = document.getElementById("jh-fd-more");
    ["posted-accuracy-filter", "apply-filter"].forEach(function (id) {
      var el = document.getElementById(id);
      var group = el && el.closest ? (el.closest(".list-filter-group") || el) : null;
      if (group && more) more.appendChild(group);
    });
  }

  function watchOptions() {
    ["region-filter", "source-filter"].forEach(function (id) {
      var el = document.getElementById(id);
      if (!el) return;
      new MutationObserver(function () {
        if (id === "region-filter") paintRegions();
        else paintFromSelect(id, "jh-fd-sources", "sources");
      }).observe(el, { childList: true });
    });
    /* Do not MutationObserver-stomp filters-toggle-word — portal paints "FILTERS · N jobs". */
  }

  function wrapRank() {
    if (!window.JHListSearch || !JHListSearch.rank) {
      if (wrapTries < 8 && typeof window !== "undefined") {
        wrapTries += 1;
        window.setTimeout(wrapRank, 250);
      }
      return;
    }
    if (JHListSearch.noteCatalog && !JHListSearch.noteCatalog.__jhDrawer) {
      var prevNote = JHListSearch.noteCatalog;
      var noted = function (jobs) {
        var next = Array.isArray(jobs) ? jobs : [];
        var first = next[0] && next[0].id;
        var last = next.length && next[next.length - 1] && next[next.length - 1].id;
        var key = next.length + ":" + first + ":" + last;
        // Match list_search noteCatalog short-circuit — do not re-walk skill_tags
        // on every base-filter rebuild when the catalog identity is unchanged.
        if (key !== harvestKey) {
          harvestKey = key;
          var before = SKILLS.length;
          harvestSkills(next);
          if (SKILLS.length !== before) paintSkills();
        }
        return prevNote.apply(this, arguments);
      };
      noted.__jhDrawer = true;
      JHListSearch.noteCatalog = noted;
    }
    if (!JHListSearch.rank.__jhDrawer) {
      var prev = JHListSearch.rank;
      var wrapped = function (jobs, raw) {
        var src = Array.isArray(jobs) ? jobs : [];
        var narrowed = [];
        for (var i = 0; i < src.length; i++) {
          if (passes(src[i], state)) narrowed.push(src[i]);
        }
        var ranked = prev(narrowed, raw);
        var count = document.getElementById("jh-filter-count");
        rankCounts = true;
        if (count && ranked) {
          var n = typeof ranked.matched === "number" ? ranked.matched : (ranked.jobs ? ranked.jobs.length : 0);
          var text = n === 1 ? "1 job" : String(n) + " jobs";
          if (count.textContent !== text) count.textContent = text;
        }
        return ranked;
      };
      wrapped.__jhDrawer = true;
      JHListSearch.rank = wrapped;
    }
    if (typeof window.jobMatchesListFilters === "function" && !window.jobMatchesListFilters.__jhDrawer) {
      var orig = window.jobMatchesListFilters;
      var next = function (job) {
        return orig(job) && passes(job, state);
      };
      next.__jhDrawer = true;
      window.jobMatchesListFilters = next;
    }
  }

  return {
    version: FD_VER,
    defaults: defaults,
    passes: passes,
    legacy: legacy,
    activeCount: activeCount,
    signature: signature,
    harvestSkills: harvestSkills,
    skillsList: function () { return SKILLS.slice(); },
    skillText: skillText,
    skillLabel: skillLabel,
    boot: boot,
    reset: reset,
    snapshot: snapshot,
    restore: restore,
    adoptLegacy: adoptLegacy,
    syncClearAll: syncClearAll,
    state: state
  };
});
