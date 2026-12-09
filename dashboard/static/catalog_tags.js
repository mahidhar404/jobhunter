/* Region filter + source-chip URLs for portal and OmniDex.
   Region options come from the jobs currently loaded. US and India stay.
   A region chip is omitted when the value is still unknown. */
(function (root) {
  "use strict";

  var LABELS = {
    us: "US", india: "India", ae: "UAE", ar: "Argentina", at: "Austria",
    au: "Australia", bd: "Bangladesh", be: "Belgium", bg: "Bulgaria",
    bh: "Bahrain", br: "Brazil", by: "Belarus", ca: "Canada", ch: "Switzerland",
    cl: "Chile", cn: "China", co: "Colombia", cr: "Costa Rica", cz: "Czechia",
    de: "Germany", dk: "Denmark", do: "Dominican Republic", eg: "Egypt",
    es: "Spain", fi: "Finland", fr: "France", gb: "UK", uk: "UK", gr: "Greece",
    gt: "Guatemala", hk: "Hong Kong", hr: "Croatia", hu: "Hungary",
    id: "Indonesia", ie: "Ireland", il: "Israel", "in": "India", it: "Italy",
    jo: "Jordan", jp: "Japan", ke: "Kenya", kr: "South Korea", kw: "Kuwait",
    kz: "Kazakhstan", lk: "Sri Lanka", lt: "Lithuania", lu: "Luxembourg",
    lv: "Latvia", ma: "Morocco", mg: "Madagascar", mx: "Mexico", my: "Malaysia",
    ng: "Nigeria", nl: "Netherlands", no: "Norway", nz: "New Zealand",
    pa: "Panama", pe: "Peru", ph: "Philippines", pk: "Pakistan", pl: "Poland",
    pt: "Portugal", qa: "Qatar", ro: "Romania", rs: "Serbia", ru: "Russia",
    sa: "Saudi Arabia", se: "Sweden", sg: "Singapore", si: "Slovenia",
    sk: "Slovakia", sv: "El Salvador", th: "Thailand", tr: "Turkey", tw: "Taiwan",
    ua: "Ukraine", uy: "Uruguay", ve: "Venezuela", vn: "Vietnam", za: "South Africa"
  };

  /* Longer names first. Slugs match the filter values. */
  var NAMES = [
    ["united states of america", "us"],
    ["united states", "us"],
    ["united kingdom", "gb"],
    ["united arab emirates", "ae"],
    ["czech republic", "cz"],
    ["costa rica", "cr"],
    ["south korea", "kr"],
    ["south africa", "za"],
    ["new zealand", "nz"],
    ["hong kong", "hk"],
    ["sri lanka", "lk"],
    ["el salvador", "sv"],
    ["dominican republic", "do"],
    ["saudi arabia", "sa"],
    ["indonesia", "id"],
    ["czechia", "cz"],
    ["czech", "cz"],
    ["germany", "de"],
    ["deutschland", "de"],
    ["france", "fr"],
    ["brazil", "br"],
    ["brasil", "br"],
    ["bulgaria", "bg"],
    ["canada", "ca"],
    ["poland", "pl"],
    ["spain", "es"],
    ["belgium", "be"],
    ["singapore", "sg"],
    ["japan", "jp"],
    ["china", "cn"],
    ["israel", "il"],
    ["hungary", "hu"],
    ["romania", "ro"],
    ["morocco", "ma"],
    ["maroc", "ma"],
    ["australia", "au"],
    ["netherlands", "nl"],
    ["ireland", "ie"],
    ["italy", "it"],
    ["sweden", "se"],
    ["switzerland", "ch"],
    ["austria", "at"],
    ["portugal", "pt"],
    ["mexico", "mx"],
    ["vietnam", "vn"],
    ["philippines", "ph"],
    ["taiwan", "tw"],
    ["thailand", "th"],
    ["turkey", "tr"],
    ["ukraine", "ua"],
    ["argentina", "ar"],
    ["chile", "cl"],
    ["colombia", "co"],
    ["denmark", "dk"],
    ["finland", "fi"],
    ["greece", "gr"],
    ["norway", "no"],
    ["pakistan", "pk"],
    ["malaysia", "my"],
    ["england", "gb"],
    ["scotland", "gb"],
    ["india", "india"],
    ["bharat", "india"]
  ];

  var INDIA_CITY = /\b(?:bengaluru|bangalore|mumbai|bombay|hyderabad|pune|chennai|madras|delhi|noida|gurgaon|gurugram|kolkata|ahmedabad|jaipur)\b/i;

  var SOURCE_HOSTS = {
    rippling: ["rippling.com"],
    breezy: ["breezy.hr"],
    ashby: ["ashbyhq.com"],
    greenhouse: ["greenhouse.io"],
    smartrecruiters: ["smartrecruiters.com"],
    indeed: ["indeed."],
    linkedin: ["linkedin.com"],
    lever: ["lever.co"],
    workday: ["myworkdayjobs.com", "workday.com"],
    pinpoint: ["pinpointhq.com", "pinpoint"],
    icims: ["icims.com"],
    adzuna: ["adzuna."],
    dice: ["dice.com"],
    ziprecruiter: ["ziprecruiter.com"],
    glassdoor: ["glassdoor."],
    builtin: ["builtin.com"],
    wellfound: ["wellfound.com"],
    jobvite: ["jobvite.com"],
    taleo: ["taleo.net"],
    eightfold: ["eightfold.ai"],
    workable: ["workable.com"],
    recruitee: ["recruitee.com"],
    comeet: ["comeet.com"],
    gem: ["gem.com"],
    ashbyhq: ["ashbyhq.com"],
    expresskaam: ["expresskaam.com"],
    internshala: ["internshala.com"],
    bamboohr: ["bamboohr.com"],
    jazzhr: ["jazzhr.com", "applytojob.com"],
    jobicy: ["jobicy.com"],
    teamtailor: ["teamtailor.com"],
    personio: ["personio.com", "personio.de"],
    remoteok: ["remoteok.com"],
    remotive: ["remotive.com"],
    himalayas: ["himalayas.app"]
  };

  function fold(value) {
    var s = String(value == null ? "" : value);
    try {
      return s.normalize("NFKD").replace(/\p{M}/gu, "");
    } catch (err) {
      return s;
    }
  }

  function canon(slug) {
    var s = String(slug || "").trim().toLowerCase();
    if (s === "usa" || s === "united states") return "us";
    if (s === "uk" || s === "gb") return "gb";
    if (s === "in") return "india";
    return s;
  }

  function catalogRegionLabel(slug) {
    var key = canon(slug);
    return LABELS[key] || LABELS[slug] || "";
  }

  function nameRegion(loc) {
    var i;
    var name;
    var re;
    for (i = 0; i < NAMES.length; i++) {
      name = NAMES[i][0];
      re = new RegExp("(?:^|[^a-z])" + name.replace(/[.*+?^${}()|[\]\\]/g, "\\$&") + "(?:[^a-z]|$)", "i");
      if (re.test(loc)) return NAMES[i][1];
    }
    return "";
  }

  function indiaAdminCodeLocation(loc) {
    var codes = typeof INDIA_ADMIN_CODES !== "undefined" ? INDIA_ADMIN_CODES : null;
    if (!codes) return false;
    var parts = String(loc || "").split(",").map(function (p) { return p.trim(); }).filter(Boolean);
    if (parts.length < 2 || !/^[A-Za-z]{2}$/.test(parts[parts.length - 1])) return false;
    if (parts[parts.length - 1].toUpperCase() !== "IN") return false;
    // Any 2-letter code, then IN: "KA, IN" and unknown codes like "UL, IN".
    // A city name ("Indianapolis, IN") is not this shape. `codes` is unused
    // for the match; names still come from the set where a label exists.
    void codes;
    for (var i = 0; i < parts.length - 1; i++) {
      if (!/^[A-Za-z]{2}$/.test(parts[i])) return false;
    }
    return true;
  }

  function workmodeInTail(loc) {
    var parts = String(loc || "").split(",").map(function (p) { return p.trim(); }).filter(Boolean);
    if (parts.length !== 2 || !/^[A-Za-z]{2}$/.test(parts[1])) return false;
    if (parts[1].toUpperCase() !== "IN") return false;
    return /^(?:remote(?:\s+job)?|hybrid|on[\s-]?site|onsite|in[\s-]?person|in[\s-]?office|wfh|work\s+from\s+home)$/i.test(parts[0]);
  }

  function workmodeInFeed(job) {
    var loc = job && job.location != null ? String(job.location) : "";
    if (!workmodeInTail(loc)) return "";
    var href = String((job && (job.apply_url || job.job_url || job.source_url)) || "");
    if (/indeed\.co\.in|\/\/(?:[a-z0-9-]+\.)?in\.indeed\.com|adzuna\.in|internshala\.com/i.test(href)) return "india";
    if (/adzuna\.com|(?:^|\/\/|www\.)indeed\.com/i.test(href)) return "us";
    return "";
  }

  function tailCode(loc) {
    var parts = loc.split(",").map(function (p) { return p.trim(); });
    if (parts.length < 2) return null;
    var tail = parts[parts.length - 1];
    if (!/^[A-Za-z]{2}$/.test(tail)) return null;
    return { tail: tail, head: parts.slice(0, -1).join(", "), parts: parts };
  }

  function isoRegion(loc) {
    var hit = tailCode(loc);
    if (!hit) return "";
    var code = hit.tail.toLowerCase();
    if (code === "us" || code === "pr" || code === "vi" || code === "gu") return "us";
    var states = typeof US_STATE_ABBREVS !== "undefined" ? US_STATE_ABBREVS : null;
    if (states && states.has(hit.tail.toUpperCase()) && hit.tail !== code) {
      if (!indiaAdminCodeLocation(loc) && !workmodeInTail(loc)) return "us";
    }
    var iso = typeof NON_US_ISO2_CODES !== "undefined" ? NON_US_ISO2_CODES : null;
    if (!iso || !iso.has(code)) return "";
    var collides = states ? states.has(hit.tail.toUpperCase()) : false;
    var nonUs = typeof NON_US_LOCATION_RE !== "undefined" && NON_US_LOCATION_RE.test(hit.head);
    var decisive = !collides || (hit.tail === code && (hit.parts.length >= 3 || nonUs));
    if (!decisive && code === "ca" && /\bcanada\b/i.test(hit.head)) decisive = true;
    var strong = typeof US_LOCATION_STRONG_RE !== "undefined" && US_LOCATION_STRONG_RE.test(hit.head);
    if (decisive && !strong) return canon(code);
    return "";
  }

  function catalogRegionFromLocation(location) {
    var loc = fold(location).trim();
    if (!loc) return "";
    var screened = loc.replace(/\b(?:indianapolis|indiana)\b/gi, " ");
    var named = nameRegion(screened);
    if (named) return named;
    var iso = isoRegion(loc);
    if (iso) return iso;
    if (indiaAdminCodeLocation(loc)) return "india";
    if (workmodeInTail(loc)) return "";
    if (INDIA_CITY.test(screened)) return "india";
    var usRe = typeof US_LOCATION_RE !== "undefined" ? US_LOCATION_RE : null;
    var nonUs = typeof NON_US_LOCATION_RE !== "undefined" && NON_US_LOCATION_RE.test(screened);
    if (usRe && usRe.test(loc) && !nonUs) return "us";
    return "";
  }

  function catalogRegionForJob(job) {
    var loc = job && job.location != null ? String(job.location) : "";
    if (indiaAdminCodeLocation(loc)) return "india";
    var feed = workmodeInFeed(job);
    if (feed) return feed;
    var fromLoc = catalogRegionFromLocation(loc);
    if (fromLoc) return fromLoc;
    var stamped = canon(job && job.region);
    if (stamped === "unknown" || !stamped) return "";
    if (LABELS[stamped] || stamped === "us" || stamped === "india") return stamped;
    return "";
  }

  function locationClearlyNonUs(location) {
    if (typeof isClearlyNonUsLocation === "function") return isClearlyNonUsLocation(location);
    var loc = fold(location);
    if (catalogRegionFromLocation(loc) && catalogRegionFromLocation(loc) !== "us") return true;
    if (typeof NON_US_LOCATION_RE !== "undefined" && NON_US_LOCATION_RE.test(loc)) return true;
    return false;
  }

  function jobMatchesCatalogRegion(job, want) {
    var filter = canon(want);
    if (!filter || filter === "all") return true;
    var cat = catalogRegionForJob(job);
    if (filter === "us" || filter === "india") {
      if (cat === filter) return true;
      if (cat) return false;
      return !locationClearlyNonUs(job && job.location);
    }
    return cat === filter;
  }

  function refreshRegionFilterOptions(jobs) {
    var counts = { us: 0, india: 0 };
    var list = jobs || [];
    var i;
    for (i = 0; i < list.length; i++) {
      var cat = catalogRegionForJob(list[i]);
      if (!cat) continue;
      counts[cat] = (counts[cat] || 0) + 1;
    }
    var slugs = Object.keys(counts).filter(function (slug) {
      return slug === "us" || slug === "india" || counts[slug] > 0;
    });
    slugs.sort(function (a, b) {
      if (a === "us") return -1;
      if (b === "us") return 1;
      if (a === "india") return -1;
      if (b === "india") return 1;
      return catalogRegionLabel(a).localeCompare(catalogRegionLabel(b));
    });
    var ids = ["region-filter", "portal-settings-region"];
    for (i = 0; i < ids.length; i++) {
      var sel = typeof document !== "undefined" ? document.getElementById(ids[i]) : null;
      if (!sel) continue;
      var current = sel.value;
      var html = '<option value="">All</option>';
      var s;
      for (s = 0; s < slugs.length; s++) {
        var slug = slugs[s];
        html += '<option value="' + slug + '">' + catalogRegionLabel(slug) + "</option>";
      }
      if (sel.getAttribute("data-region-html") !== html) {
        sel.innerHTML = html;
        sel.setAttribute("data-region-html", html);
      }
      var known = !current || slugs.indexOf(current) !== -1;
      if (!known) {
        var extra = document.createElement("option");
        extra.value = current;
        extra.textContent = catalogRegionLabel(current) || current;
        sel.appendChild(extra);
      }
      sel.value = current || "";
    }
  }

  function pushUrl(out, seen, raw) {
    var url = String(raw || "").trim();
    if (!/^https?:\/\//i.test(url)) return;
    var key = url.split("#")[0];
    if (seen[key]) return;
    seen[key] = true;
    out.push(url);
  }

  function jobHttpUrls(job) {
    var out = [];
    var seen = {};
    if (!job) return out;
    pushUrl(out, seen, job.apply_url);
    pushUrl(out, seen, job.job_url);
    pushUrl(out, seen, job.source_url);
    var alts = job.alternate_urls;
    var i;
    if (Array.isArray(alts)) {
      for (i = 0; i < alts.length; i++) {
        var item = alts[i];
        pushUrl(out, seen, typeof item === "string" ? item : item && (item.url || item.href || item.apply_url));
      }
    }
    if (Array.isArray(job.sources)) {
      for (i = 0; i < job.sources.length; i++) {
        var src = job.sources[i];
        if (!src) continue;
        pushUrl(out, seen, src.apply_url || src.job_url || src.url);
      }
    }
    return out;
  }

  function hostOf(url) {
    try {
      return new URL(url).hostname.replace(/^www\./, "").toLowerCase();
    } catch (err) {
      return String(url || "").toLowerCase();
    }
  }

  function sourceKey(name) {
    var key = String(name || "").toLowerCase().replace(/[^a-z0-9]+/g, "");
    if (key === "expresskaamin") return "expresskaam";
    if (key === "adzunaus" || key === "adzunain") return "adzuna";
    return key;
  }

  function escapeHtml(value) {
    return String(value == null ? "" : value)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function catalogSourceNames(job) {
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
    if (!job) return names;
    if (Array.isArray(job.source_names)) {
      for (var i = 0; i < job.source_names.length; i++) add(job.source_names[i]);
    }
    if (Array.isArray(job.sources)) {
      for (var s = 0; s < job.sources.length; s++) {
        var src = job.sources[s];
        if (!src) continue;
        add(typeof src === "string" ? src : (src.name || src.id || src.source));
      }
    }
    if (job.source) add(job.source);
    return names;
  }

  function httpUrl(raw) {
    var url = String(raw || "").trim();
    return /^https?:\/\//i.test(url) ? url : "";
  }

  function primaryListingUrl(job) {
    if (!job) return "";
    var prefs = [job.apply_url, job.job_url, job.source_url];
    var i;
    for (i = 0; i < prefs.length; i++) {
      var url = httpUrl(prefs[i]);
      if (url) return url;
    }
    var urls = jobHttpUrls(job);
    return urls.length ? urls[0] : "";
  }

  function matchedSourceUrl(job, name) {
    var urls = jobHttpUrls(job);
    var key = sourceKey(name);
    var hosts = SOURCE_HOSTS[key] || (key ? [key] : []);
    var i;
    var h;
    for (i = 0; i < urls.length; i++) {
      h = hostOf(urls[i]);
      var k;
      for (k = 0; k < hosts.length; k++) {
        if (hosts[k] && h.indexOf(hosts[k]) !== -1) return urls[i];
      }
    }
    if (job && Array.isArray(job.sources)) {
      var want = sourceKey(name);
      for (i = 0; i < job.sources.length; i++) {
        var src = job.sources[i];
        if (!src || typeof src === "string") continue;
        var label = sourceKey(src.name || src.id || src.source || "");
        if (label && label === want) {
          var direct = httpUrl(src.apply_url || src.job_url || src.url);
          if (direct) return direct;
        }
      }
    }
    return "";
  }

  /* Path/query token match when the host is a company career site, not ATS. */
  function pathHeuristicUrl(job, name) {
    var key = sourceKey(name);
    if (!key || key.length < 3) return "";
    var urls = jobHttpUrls(job);
    var i;
    for (i = 0; i < urls.length; i++) {
      var url = urls[i];
      var hay = "";
      try {
        var u = new URL(url);
        hay = ((u.pathname || "") + " " + (u.search || "")).toLowerCase();
      } catch (err) {
        hay = String(url || "").toLowerCase();
      }
      hay = hay.replace(/[^a-z0-9]+/g, " ");
      if (hay.indexOf(key) !== -1) return url;
    }
    return "";
  }

  function sourceUrlForName(job, name) {
    if (!job) return "";
    var matched = matchedSourceUrl(job, name);
    if (matched) return matched;
    var pathHit = pathHeuristicUrl(job, name);
    if (pathHit) return pathHit;
    /* Multi-source rows used to return "" when the host did not contain the
       source name, which left a dead chip even though a listing URL existed. */
    return primaryListingUrl(job);
  }

  function sourceChipModels(job) {
    return catalogSourceNames(job).map(function (label) {
      var url = sourceUrlForName(job, label);
      return {
        label: label,
        url: url,
        title: url ? url : ("No listing URL for " + label)
      };
    });
  }

  /* Shared by portal and OmniDex. labelHtml is already escaped. */
  function renderSourceChip(label, url, className, labelHtml) {
    var cls = className || "source-chip";
    var inner = labelHtml != null ? labelHtml : escapeHtml(label);
    var href = httpUrl(url);
    if (href) {
      return '<a class="' + cls + '" href="' + escapeHtml(href) +
        '" target="_blank" rel="noopener noreferrer" title="' + escapeHtml(href) +
        '">' + inner + "</a>";
    }
    var why = "No listing URL for " + String(label || "this source");
    return '<span class="' + cls + ' dead" title="' + escapeHtml(why) + '">' + inner + "</span>";
  }

  function openSourceChipFromEvent(e) {
    var t = e && e.target;
    if (!t || !t.closest) return "";
    var a = t.closest("a.source-chip, a.tag.source");
    if (!a || !a.getAttribute) return "";
    var href = httpUrl(a.getAttribute("href") || "");
    if (!href) return "";
    /* Keep the anchor's new tab. Stop the row click and the later Brave
       opener. preventDefault plus window.open opened zero tabs when the
       browser blocked the popup. */
    if (e.stopPropagation) e.stopPropagation();
    if (e.stopImmediatePropagation) e.stopImmediatePropagation();
    return href;
  }

  function bindSourceChipClicks() {
    if (typeof document === "undefined" || !document.addEventListener) return;
    if (document.__jhSourceChipClicks) return;
    document.__jhSourceChipClicks = true;
    document.addEventListener("click", function (e) {
      openSourceChipFromEvent(e);
    }, true);
  }

  bindSourceChipClicks();

  function catalogWorkModeFromJd(title, description) {
    var blob = String(title || "") + "\n" + String(description || "");
    if (!blob.trim()) return "";
    blob = blob.replace(/\bnon[\s\-]?remote\b/gi, " ");
    if (/\bhybrid\b/i.test(blob)) return "hybrid";
    var remoteRe = /\b(?:fully\s+remote|remote[\s\-]?first|work\s+from\s+home|\bwfh\b|remote)\b/gi;
    var onsiteRe = /\b(?:on[\s\-]?site|onsite|in[\s\-]?person|in[\s\-]?office)\b/gi;
    var remote = false;
    var onsite = false;
    var m;
    while ((m = remoteRe.exec(blob))) {
      var post = blob.slice(m.index + m[0].length, m.index + m[0].length + 24);
      if (/^\s*(?:access|support|desktop|monitoring|procedure|control|session|tools?)\b/i.test(post)) continue;
      var pre = blob.slice(Math.max(0, m.index - 6), m.index);
      if (/non[\s\-]?$/i.test(pre)) continue;
      remote = true;
      break;
    }
    while ((m = onsiteRe.exec(blob))) {
      var after = blob.slice(m.index + m[0].length, m.index + m[0].length + 28);
      if (/^\s*(?:gym|fitness|cafeteria|interview|screening)\b/i.test(after)) continue;
      onsite = true;
      break;
    }
    if (remote && onsite) return "";
    if (remote) return "remote";
    if (onsite) return "onsite";
    return "";
  }

  root.catalogRegionLabel = catalogRegionLabel;
  root.catalogRegionForJob = catalogRegionForJob;
  root.catalogRegionFromLocation = catalogRegionFromLocation;
  root.jobMatchesCatalogRegion = jobMatchesCatalogRegion;
  root.refreshRegionFilterOptions = refreshRegionFilterOptions;
  root.sourceUrlForName = sourceUrlForName;
  root.sourceChipModels = sourceChipModels;
  root.renderSourceChip = renderSourceChip;
  root.openSourceChipFromEvent = openSourceChipFromEvent;
  root.catalogSourceNames = catalogSourceNames;
  root.jobHttpUrls = jobHttpUrls;
  root.catalogWorkModeFromJd = catalogWorkModeFromJd;
})(typeof globalThis !== "undefined" ? globalThis : this);
