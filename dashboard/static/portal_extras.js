/* Portal user-centric tools. Pure helpers mirror dashboard/portal_extras_logic.py.
 * Loaded by portal.html. Personal OmniDex (index.html) does not load this file.
 * List utilities live in the Filters popover. m opens the map when one is on the page.
 * No outbound email. No match percentages.
 */
(function (root, factory) {
  var api = factory();
  if (typeof module === "object" && module.exports) module.exports = api;
  if (root) root.PortalExtras = api;
})(typeof globalThis !== "undefined" ? globalThis : this, function () {
  "use strict";

  var HUGE_COUNT = 250;
  var STALE_DAYS = 7;
  var SIMILAR_CAP = 5;
  var TIGHTEN_FLOOR = 8;
  var TIGHTEN_MIN_CUT = 0.2;
  var SHORTCUTS = [
    ["j / k", "Next or previous job"],
    ["f", "Focus search"],
    ["c", "Copy the description"],
    ["m", "Map"]
  ];

  var SHARE_KEYS = {
    region: 1, source: 1, mode: 1, yoe: 1, date: 1, salary: 1, postedAccuracy: 1,
    apply: 1, flags: 1, query: 1, hide_clearance: 1, hide_yoe6: 1, hide_citizenship: 1,
    hide_management: 1, hide_non_us: 1, hide_non_ft: 1, hide_applied_co: 1
  };
  var YOE_LABEL = {
    le3: "≤3 YOE", lt5: "<5 YOE", le5: "≤5 YOE", le6: "≤6 YOE",
    has: "YOE listed", unknown: "YOE not listed"
  };
  var SALARY_LABEL = {
    has: "pay listed", unknown: "pay not listed", ge100: "≥$100k",
    ge150: "≥$150k", ge200: "≥$200k", le120: "≤$120k"
  };
  var REGION_LABEL = { us: "US", india: "India" };
  var DROP_LABEL = {
    region: "region", source: "source", mode: "work mode", yoe: "years of experience",
    date: "posted window", salary: "pay", postedAccuracy: "posted-date accuracy",
    apply: "apply URL", flags: "flags", query: "search",
    hide_clearance: "clearance hide", hide_yoe6: "YOE ≥ 6 hide",
    hide_citizenship: "citizenship hide", hide_management: "management hide",
    hide_non_us: "non-US hide", hide_non_ft: "part-time hide",
    hide_applied_co: "applied-company hide"
  };
  var TIGHTEN_LABEL = {
    date: "posted in the last 7 days",
    yoe: "≤5 years of experience",
    salary: "pay at or above $100k",
    mode: "remote",
    query: "a search term"
  };
  var CSV_COLUMNS = [
    "id", "title", "company", "location", "region", "source", "date_posted",
    "salary_min", "salary_max", "min_yoe", "work_mode", "apply_url"
  ];
  var HEADING = /\b(requirements|responsibilities|qualifications|what you.?ll|about the role|minimum qualifications|preferred qualifications|benefits)\b/i;
  var BULLET = /^\s*(?:[-*•]|\d+[.)])\s+\S/;

  var bridge = null;
  var model = null;
  var sinceMs = null;
  var onlyNew = false;
  var loadingNew = false;
  var bannerDismissed = false;
  var planCache = { sig: "", plan: null };
  var painting = false;
  var noteTimer = null;
  var authFailed = false;

  function esc(str) {
    return String(str == null ? "" : str)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function companyKey(name) {
    return String(name || "").trim().toLowerCase().replace(/\s+/g, " ");
  }

  function hiddenByFilters(pool, shown) {
    var value = Number(pool) - Number(shown);
    if (!isFinite(value) || value < 0) return 0;
    return value;
  }

  function isStale(postedMs, nowMs) {
    if (postedMs == null || nowMs == null) return false;
    var age = (Number(nowMs) - Number(postedMs)) / 86400000;
    return isFinite(age) && age > STALE_DAYS;
  }

  function isNew(createdMs, since) {
    if (createdMs == null || since == null) return false;
    var created = Number(createdMs);
    var mark = Number(since);
    if (!isFinite(created) || !isFinite(mark) || mark <= 0) return false;
    return created > mark;
  }

  function epochMs(value) {
    if (value == null || value === "") return null;
    if (typeof value === "number" && isFinite(value)) {
      if (value > 10000000000) return Math.round(value);
      if (value > 1000000000) return Math.round(value * 1000);
      return null;
    }
    var text = String(value).trim();
    if (!text) return null;
    if (/^\d+$/.test(text)) return epochMs(Number(text));
    var parsed = Date.parse(text);
    return isFinite(parsed) ? parsed : null;
  }

  function postedMs(job) {
    if (!job) return null;
    var exact = epochMs(job.date_posted);
    if (exact != null && String(job.date_posted || "").length <= 10) {
      /* date-only ISO is UTC midnight via Date.parse of YYYY-MM-DD in ES5 as UTC. */
    }
    if (job.date_posted) {
      var raw = String(job.date_posted).trim();
      if (/^\d{4}-\d{2}-\d{2}$/.test(raw)) {
        var bits = raw.split("-");
        return Date.UTC(Number(bits[0]), Number(bits[1]) - 1, Number(bits[2]));
      }
    }
    var primary = epochMs(job.date_posted);
    if (primary != null) return primary;
    return epochMs(job.date_posted_fallback);
  }

  function createdMs(job) {
    if (!job) return null;
    var created = epochMs(job.created_at);
    if (created != null) return created;
    return postedMs(job);
  }

  function tagsOf(job) {
    var raw = job && job.skill_tags;
    if (!Array.isArray(raw)) return [];
    var out = [];
    var seen = {};
    for (var i = 0; i < raw.length; i++) {
      var text = String(raw[i] || "").trim().toLowerCase();
      if (!text || seen[text]) continue;
      seen[text] = 1;
      out.push(text);
    }
    return out;
  }

  function tagParts(tag) {
    var bits = String(tag || "").split(/[^a-z0-9+#.]+/);
    var out = {};
    for (var i = 0; i < bits.length; i++) {
      if (bits[i].length >= 2) out[bits[i]] = 1;
    }
    return out;
  }

  function querySkillTokens(query) {
    var tokens = [];
    var parts = String(query || "").split(/\s+/);
    for (var i = 0; i < parts.length; i++) {
      var raw = parts[i];
      if (!raw) continue;
      var low = raw.toLowerCase();
      if (low === "and" || low === "or" || low === "not") continue;
      if (raw.indexOf(":") >= 0) {
        var field = raw.split(":")[0].toLowerCase();
        if (field !== "tag" && field !== "skill" && field !== "skills") continue;
        raw = raw.slice(raw.indexOf(":") + 1);
      }
      var text = raw.replace(/^["']+|["']+$/g, "").toLowerCase();
      if (text.length < 2 || text.indexOf("@") >= 0) continue;
      tokens.push(text);
      if (tokens.length >= 12) break;
    }
    return tokens;
  }

  function skillOverlap(job, query) {
    var tags = tagsOf(job);
    if (!tags.length) return [];
    var found = [];
    var seen = {};
    var tokens = querySkillTokens(query);
    for (var t = 0; t < tokens.length; t++) {
      var token = tokens[t];
      for (var i = 0; i < tags.length; i++) {
        var parts = tagParts(tags[i]);
        if (token === tags[i] || parts[token]) {
          if (!seen[tags[i]]) {
            seen[tags[i]] = 1;
            found.push(tags[i]);
          }
          break;
        }
      }
    }
    return found;
  }

  function payLabel(amount) {
    var thousands = Math.round(Number(amount) / 1000);
    if (!isFinite(thousands) || thousands <= 0) return "$" + String(Math.round(Number(amount) || 0));
    return "$" + thousands + "k";
  }

  function matchReasons(job, filters) {
    filters = filters || {};
    if (!job || typeof job !== "object") return [];
    var reasons = [];
    var region = String(filters.region || "").trim().toLowerCase();
    if (region && region !== "all") {
      var jobRegion = String(job.region || "").trim().toLowerCase();
      if (jobRegion === region) reasons.push(REGION_LABEL[region] || region);
      else if (!jobRegion) reasons.push("Region not listed");
    }
    var yoe = String(filters.yoe || "").trim().toLowerCase();
    if (YOE_LABEL[yoe]) {
      var ymin = job.min_yoe;
      if (ymin == null || ymin === "" || isNaN(Number(ymin))) reasons.push("YOE not listed");
      else reasons.push(String(parseInt(Number(ymin), 10)) + " YOE · " + YOE_LABEL[yoe]);
    }
    var salary = String(filters.salary || "").trim().toLowerCase();
    if (SALARY_LABEL[salary]) {
      var pay = job.salary_min;
      if (pay == null || pay === "" || isNaN(Number(pay))) reasons.push("Pay not listed");
      else reasons.push(payLabel(pay) + " · " + SALARY_LABEL[salary]);
    }
    var overlap = skillOverlap(job, filters.query || "");
    if (overlap.length) {
      var shown = overlap.slice(0, 3).map(function (name) {
        return typeof globalThis !== "undefined" && typeof globalThis.JHSkillLabel === "function" ? globalThis.JHSkillLabel(name) : name;
      });
      reasons.push(shown.join(", "));
    }
    return reasons.slice(0, 4);
  }

  function sourceNames(job) {
    var names = [];
    var seen = {};
    function add(raw) {
      var text = String(raw || "").trim();
      if (!text) return;
      var key = text.toLowerCase();
      if (seen[key]) return;
      seen[key] = 1;
      names.push(text);
    }
    if (job && Array.isArray(job.source_names)) {
      for (var i = 0; i < job.source_names.length; i++) add(job.source_names[i]);
    }
    if (job && Array.isArray(job.sources)) {
      for (var s = 0; s < job.sources.length; s++) {
        var item = job.sources[s];
        if (item && typeof item === "object") add(item.name || item.id || item.source);
        else if (typeof item === "string") add(item);
      }
    }
    if (job) add(job.source);
    return names;
  }

  function duplicateLabel(job) {
    var names = sourceNames(job || {});
    if (names.length < 2) return "";
    var rest = names.slice(1);
    if (rest.length === 1) return "Also on " + rest[0];
    return "Also on " + rest[0] + " +" + (rest.length - 1);
  }

  function jdQuality(text, flags) {
    flags = flags || {};
    var labels = [];
    if (flags.has_note || flags.hasNote) labels.push("Has note");
    var body = String(text || "");
    var stripped = body.trim();
    var quality = "unknown";
    if (stripped) {
      var lines = body.split("\n");
      var bullets = 0;
      var heads = 0;
      for (var i = 0; i < lines.length; i++) {
        if (BULLET.test(lines[i])) bullets += 1;
        if (lines[i].length < 80 && HEADING.test(lines[i])) heads += 1;
      }
      var newlines = (body.match(/\n/g) || []).length;
      if (heads >= 2 || bullets >= 4) {
        quality = "structured";
        labels.push("Structured");
      } else if (stripped.length > 700 && newlines < 3 && heads === 0 && bullets < 2) {
        quality = "wall";
        labels.push("Wall of text");
      } else if (stripped.length < 180) {
        quality = "thin";
        labels.push("Thin JD");
      } else {
        quality = "plain";
      }
    } else if (flags.has_description === false) {
      quality = "none";
      labels.push("No JD");
    } else if (flags.jd_incomplete) {
      quality = "thin";
      labels.push("Incomplete JD");
    }
    return { quality: quality, labels: labels };
  }

  function similarJobs(job, catalog, cap) {
    if (!job || typeof job !== "object") return [];
    var limit = cap > 0 ? cap : SIMILAR_CAP;
    var company = companyKey(job.company);
    var tagList = tagsOf(job);
    var tagSet = {};
    for (var t = 0; t < tagList.length; t++) tagSet[tagList[t]] = 1;
    var jobId = String(job.id || "");
    var ranked = [];
    var rows = catalog || [];
    for (var i = 0; i < rows.length; i++) {
      var other = rows[i];
      if (!other) continue;
      var otherId = String(other.id || "");
      if (!otherId || otherId === jobId) continue;
      var same = !!(company && companyKey(other.company) === company);
      var otherTags = tagsOf(other);
      var overlap = [];
      for (var k = 0; k < otherTags.length; k++) {
        if (tagSet[otherTags[k]]) overlap.push(otherTags[k]);
      }
      if (!same && !overlap.length) continue;
      ranked.push({
        score: (same ? 100 : 0) + overlap.length,
        index: i,
        id: otherId,
        title: String(other.title || "Role"),
        company: String(other.company || ""),
        same_company: same,
        overlap: overlap.slice(0, 3)
      });
    }
    ranked.sort(function (a, b) {
      if (b.score !== a.score) return b.score - a.score;
      return a.index - b.index;
    });
    return ranked.slice(0, limit);
  }

  function adjustmentPlan(opts) {
    opts = opts || {};
    var shown = Number(opts.shown);
    var pool = Number(opts.pool);
    if (!isFinite(shown) || shown < 0) shown = 0;
    if (!isFinite(pool) || pool < 0) pool = 0;
    var active = {};
    var activeList = opts.active || [];
    for (var i = 0; i < activeList.length; i++) {
      if (activeList[i]) active[activeList[i]] = 1;
    }
    if (shown === 0) {
      var bestKey = "";
      var bestN = 0;
      var drops = opts.drops || {};
      for (var key in drops) {
        if (!Object.prototype.hasOwnProperty.call(drops, key)) continue;
        if (!active[key]) continue;
        var count = Number(drops[key]);
        if (isFinite(count) && count > bestN) {
          bestKey = key;
          bestN = count;
        }
      }
      if (bestKey && bestN > 0) return { mode: "widen", key: bestKey, would: bestN };
      var any = false;
      for (var name in active) {
        if (Object.prototype.hasOwnProperty.call(active, name)) any = true;
      }
      if (any) return { mode: "clear", key: "", would: pool };
      return { mode: "none", key: "", would: 0 };
    }
    if (shown >= HUGE_COUNT) {
      var best = null;
      var tightens = opts.tightens || {};
      for (var tKey in tightens) {
        if (!Object.prototype.hasOwnProperty.call(tightens, tKey)) continue;
        var next = Number(tightens[tKey]);
        if (!isFinite(next) || next >= shown || next < TIGHTEN_FLOOR) continue;
        if ((shown - next) / shown < TIGHTEN_MIN_CUT) continue;
        if (!best || next < best.would) best = { key: tKey, would: next };
      }
      if (best) return { mode: "tighten", key: best.key, would: best.would };
      return { mode: "tighten-hint", key: "query", would: shown };
    }
    return { mode: "none", key: "", would: shown };
  }

  function followBadge(company, followed, openCount) {
    if (!followed || !companyKey(company)) return "";
    var count = Number(openCount);
    if (!isFinite(count) || count < 1) return "";
    return count === 1 ? "1 open" : String(count) + " open";
  }

  function sanitizeShareFilters(raw) {
    if (raw == null) return {};
    if (typeof raw !== "object" || Array.isArray(raw)) {
      var err = new Error("filters must be an object");
      err.code = "bad_filters";
      throw err;
    }
    var out = {};
    for (var key in raw) {
      if (!Object.prototype.hasOwnProperty.call(raw, key)) continue;
      if (!SHARE_KEYS[key]) continue;
      var value = raw[key];
      var text = "";
      if (typeof value === "boolean") text = value ? "1" : "";
      else if (typeof value === "number" && isFinite(value)) text = String(value);
      else if (typeof value === "string") text = value.trim();
      else continue;
      if (key === "query") {
        if (text.indexOf("@") >= 0) continue;
        text = text.slice(0, 200);
      } else {
        text = text.slice(0, 40);
      }
      if (text && text.toLowerCase() !== "all") out[key] = text;
    }
    return out;
  }

  function csvCell(value) {
    var text = value == null ? "" : String(value);
    if (/^[=+\-@\t\r]/.test(text)) text = "'" + text;
    if (/[",\n\r]/.test(text)) text = '"' + text.replace(/"/g, '""') + '"';
    return text;
  }

  function jobsCsv(jobs) {
    var lines = [CSV_COLUMNS.join(",")];
    var rows = jobs || [];
    for (var i = 0; i < rows.length; i++) {
      var job = rows[i] || {};
      var names = sourceNames(job);
      var record = {
        id: job.id || "",
        title: job.title || "",
        company: job.company || "",
        location: job.location || "",
        region: job.region || "",
        source: names[0] || "",
        date_posted: job.date_posted || "",
        salary_min: job.salary_min == null ? "" : job.salary_min,
        salary_max: job.salary_max == null ? "" : job.salary_max,
        min_yoe: job.min_yoe == null ? "" : job.min_yoe,
        work_mode: job.work_mode || "",
        apply_url: job.apply_url || job.job_url || ""
      };
      var cells = [];
      for (var c = 0; c < CSV_COLUMNS.length; c++) cells.push(csvCell(record[CSV_COLUMNS[c]]));
      lines.push(cells.join(","));
    }
    return lines.join("\n") + "\n";
  }

  function typingTarget(el) {
    if (!el || !el.tagName) return false;
    var tag = el.tagName.toLowerCase();
    if (tag === "input" || tag === "textarea" || tag === "select") return true;
    if (el.isContentEditable) return true;
    return false;
  }

  function mapHref() {
    if (root && typeof root.JH_GLOBE_ROUTE === "string" && root.JH_GLOBE_ROUTE.charAt(0) === "/") {
      return root.JH_GLOBE_ROUTE;
    }
    if (typeof document === "undefined") return "";
    var el = document.querySelector("[data-globe-href]");
    if (!el) return "";
    var href = el.getAttribute("data-globe-href") || "";
    if (href.charAt(0) === "/" || href.indexOf("http://") === 0 || href.indexOf("https://") === 0) return href;
    return "";
  }

  function noteFor(id) {
    var notes = (model && model.notes) || {};
    return notes[String(id)] || null;
  }

  function followedMap() {
    var map = {};
    var rows = (model && model.follows) || [];
    for (var i = 0; i < rows.length; i++) map[rows[i].key] = rows[i];
    return map;
  }

  /** The strip's Show filter: while it is on, jobs older than the last visit drop out.
   *  `job` lets callers vet live-delta rows that are not in the catalog yet. */
  function excludesJob(id, job) {
    if (!onlyNew || !bridge || !bridge.jobById) return false;
    if (bridge.probing && bridge.probing()) return false;
    return !isNew(createdMs(job || bridge.jobById(id)), sinceMs);
  }

  /** N for the strip: Open jobs created after the last visit. */
  function freshTotal(catalog, statusOf) {
    var n = 0;
    for (var i = 0; i < (catalog || []).length; i++) {
      var job = catalog[i];
      if (!isNew(createdMs(job), sinceMs)) continue;
      if (statusOf && (statusOf(job.id) || "open") !== "open") continue;
      n += 1;
    }
    return n;
  }

  /**
   * The strip's Show / Show all. Session only: never saved, reset on sign-in and
   * sign-out. A partial catalog is completed first so the filter sees every job.
   */
  function setOnlyNew(on) {
    onlyNew = !!on;
    loadingNew = false;
    if (!bridge) return;
    if (onlyNew && bridge.catalogPartial && bridge.catalogPartial() && bridge.loadFullCatalog) {
      loadingNew = true;
      paintBannerLoading();
      Promise.resolve(bridge.loadFullCatalog()).then(function () {
        loadingNew = false;
        if (onlyNew && bridge.filtersChanged) bridge.filtersChanged();
      }, function () {
        loadingNew = false;
        if (bridge.filtersChanged) bridge.filtersChanged();
      });
    }
    if (bridge.filtersChanged) bridge.filtersChanged();
    else if (bridge.render) bridge.render();
  }

  function activeKeys(filters, query) {
    filters = filters || {};
    var keys = [];
    ["region", "source", "mode", "yoe", "date", "salary", "postedAccuracy", "apply", "flags",
      "hide_clearance", "hide_yoe6", "hide_citizenship", "hide_management",
      "hide_non_us", "hide_non_ft", "hide_applied_co"].forEach(function (key) {
      if (String(filters[key] || "").trim()) keys.push(key);
    });
    if (String(query || "").trim()) keys.push("query");
    return keys;
  }

  function openCounts(catalog, statusOf) {
    var map = {};
    var rows = catalog || [];
    for (var i = 0; i < rows.length; i++) {
      var key = companyKey(rows[i] && rows[i].company);
      if (!key) continue;
      var st = statusOf ? statusOf(rows[i].id) : "open";
      if (st && st !== "open") continue;
      map[key] = (map[key] || 0) + 1;
    }
    return map;
  }

  function planFor(ctx) {
    var shown = (ctx.list || []).length;
    var keys = activeKeys(ctx.filters, ctx.query);
    var sig = [
      ctx.rev, shown, ctx.pool, keys.join(","),
      JSON.stringify(ctx.filters || {}), String(ctx.query || "")
    ].join("|");
    if (planCache.sig === sig && planCache.plan) return planCache.plan;
    var drops = {};
    var tightens = {};
    if (shown === 0 && bridge && bridge.probeDrop) {
      for (var i = 0; i < keys.length; i++) drops[keys[i]] = bridge.probeDrop(keys[i]);
    }
    if (shown >= HUGE_COUNT && bridge && bridge.probeTighten) {
      ["date", "yoe", "salary", "mode"].forEach(function (key) {
        if (keys.indexOf(key) >= 0) return;
        tightens[key] = bridge.probeTighten(key);
      });
    }
    var plan = adjustmentPlan({
      shown: shown,
      pool: ctx.pool,
      active: keys,
      drops: drops,
      tightens: tightens
    });
    planCache = { sig: sig, plan: plan };
    return plan;
  }

  function emptyHtml(ctx) {
    ctx = ctx || {};
    var queue = ctx.queueLabel || "this queue";
    return (
      '<div class="dossier-empty ux-empty">' +
      "<p>No matches in " + esc(queue) + ".</p>" +
      "<p>Open Filters and use Widen, or clear the filters.</p>" +
      "</div>"
    );
  }

  function shortcutHtml() {
    var rows = "";
    for (var i = 0; i < SHORTCUTS.length; i++) {
      rows += "<li><kbd>" + esc(SHORTCUTS[i][0]) + "</kbd> " + esc(SHORTCUTS[i][1]) + "</li>";
    }
    return rows;
  }

  function ensureBar() {
    if (typeof document === "undefined") return null;
    var stray = document.getElementById("ux-bar");
    if (stray && stray.parentNode) stray.parentNode.removeChild(stray);
    var pop = document.getElementById("filters-popover");
    if (!pop) return null;
    var host = document.getElementById("ux-filter-tools");
    if (host) return host;
    host = document.createElement("div");
    host.id = "ux-filter-tools";
    host.className = "ux-filter-tools";
    host.innerHTML =
      '<div class="ux-actions">' +
      '<button type="button" class="ux-btn" id="ux-only-new" hidden>Show new</button>' +
      '<button type="button" class="ux-btn" id="ux-widen" hidden>Widen</button>' +
      '<button type="button" class="ux-btn" id="ux-tighten" hidden>Tighten</button>' +
      '<button type="button" class="ux-btn" id="ux-export">Export CSV</button>' +
      '<button type="button" class="ux-btn" id="ux-share">Copy filter link</button>' +
      '<button type="button" class="ux-btn" id="ux-share-json">Copy filter JSON</button>' +
      "</div>" +
      '<button type="button" class="ux-quiet" id="ux-filters-hide" hidden>Filters hide 0</button>' +
      '<div id="ux-drawer" class="ux-drawer" hidden></div>' +
      '<p id="ux-status" class="ux-status" role="status"></p>' +
      '<details class="ux-shortcuts"><summary>Shortcuts</summary><ul>' + shortcutHtml() + "</ul></details>";
    // actions sit inside .list-filter-extra (not a direct child of #filters-popover).
    // insertBefore on pop with a nested anchor throws NotFoundError and aborts afterRender,
    // which skipped Files for this role / notes / filter tools / j-k-f shortcuts.
    var anchor = pop.querySelector(".filters-popover-actions");
    try {
      if (anchor && anchor.parentNode && anchor.parentNode.contains(anchor)) {
        anchor.parentNode.insertBefore(host, anchor);
      } else {
        pop.appendChild(host);
      }
    } catch (err) {
      try {
        if (!host.parentNode) pop.appendChild(host);
      } catch (err2) {
        /* bar optional — shortcuts still bind in start() */
      }
    }
    return host;
  }

  function countText(n) {
    return Number(n || 0).toLocaleString("en-US");
  }

  /** Strip copy for N new jobs, M of them left by the other filters, and the toggle state. */
  function bannerModel(total, matched, on, loading) {
    return {
      count: countText(total) + " new",
      note: matched < total ? " · " + countText(matched) + " match filters" : "",
      label: loading ? "Loading…" : on ? "Show all" : "Show",
      name: loading ? "Loading new jobs" : on ? "Show all jobs" : "Show only the " + countText(matched) + (matched === 1 ? " new job" : " new jobs"),
      pressed: !!on,
      title: on ? "Show every job again" : "Show only the jobs that are new since your last visit"
    };
  }

  function paintBannerLoading() {
    var btn = typeof document === "undefined" ? null : document.querySelector('#ux-banner [data-ux="only-new"]');
    if (btn) {
      btn.textContent = "Loading…";
      btn.setAttribute("aria-label", "Loading new jobs");
      btn.setAttribute("aria-busy", "true");
    }
  }

  function paintBanner(total, matched) {
    if (typeof document === "undefined") return;
    var list = document.getElementById("job-list");
    var banner = document.getElementById("ux-banner");
    if (!list || !list.parentNode) return;
    if (total <= 0 || bannerDismissed) {
      if (banner && banner.parentNode) banner.parentNode.removeChild(banner);
      return;
    }
    if (!banner) {
      banner = document.createElement("div");
      banner.id = "ux-banner";
      banner.className = "ux-banner";
      banner.setAttribute("role", "status");
      var slot = document.getElementById("ux-banner-slot");
      if (slot) slot.insertBefore(banner, slot.firstChild);
      else list.parentNode.insertBefore(banner, list);
    }
    /* One line: green "N new" + " since last visit" (+ " · M match filters") + Show / Show all + ×. */
    var m = bannerModel(total, matched, onlyNew, loadingNew);
    var paintKey = m.count + "|" + m.note + "|" + m.label + "|" + m.name;
    if (banner.getAttribute("data-paint") === paintKey) return;
    banner.setAttribute("data-paint", paintKey);
    banner.innerHTML =
      '<span class="ux-banner-fresh">' +
      esc(m.count) +
      '</span><span class="ux-banner-rest"> since last visit</span>' +
      (m.note ? '<span class="ux-banner-note">' + esc(m.note) + "</span>" : "") +
      '<button type="button" class="ux-btn ux-banner-show" data-ux="only-new" aria-pressed="' +
      (m.pressed ? "true" : "false") +
      '" aria-label="' +
      esc(m.name) +
      '" title="' +
      esc(m.title) +
      '">' +
      esc(m.label) +
      "</button>" +
      '<button type="button" class="ux-banner-x" data-ux="dismiss-banner" aria-label="Dismiss" title="Dismiss until your next visit">×</button>';
  }

  function setStatus(text) {
    var el = typeof document === "undefined" ? null : document.getElementById("ux-status");
    if (el) el.textContent = text || "";
  }

  function postJson(url, body) {
    return fetch(url, {
      method: "POST",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body || {})
    }).then(function (res) {
      return res.json().then(function (data) {
        return { ok: res.ok, status: res.status, data: data || {} };
      }).catch(function () {
        return { ok: res.ok, status: res.status, data: {} };
      });
    });
  }

  function applyBundle(bundle) {
    model = {
      rev: bundle.rev || 0,
      follows: bundle.follows || [],
      notes: bundle.notes || {},
      files: bundle.files || {}
    };
  }

  function fileSlot(id) {
    var files = (model && model.files) || {};
    return files[String(id)] || {};
  }

  function rememberVisit(bundle, userId) {
    var key = "jh-ux-visit:" + String(userId || "");
    var stored = "";
    try { stored = sessionStorage.getItem(key) || ""; } catch (err) { stored = ""; }
    if (stored === "0") {
      sinceMs = null;
    } else if (stored) {
      sinceMs = Number(stored);
    } else {
      var last = bundle.last_visit_at ? Number(bundle.last_visit_at) * 1000 : null;
      sinceMs = last;
      try { sessionStorage.setItem(key, last ? String(last) : "0"); } catch (err) { /* ignore */ }
      postJson("/api/u/extras/visit", {}).catch(function () {});
    }
    bannerDismissed = readDismissed(userId) === String(sinceMs);
  }

  /* × hides the strip for this visit only (keyed by the visit mark, so a new visit shows it again). */
  function dismissKey(userId) {
    return "jh-ux-banner-x:" + String(userId || "");
  }

  function readDismissed(userId) {
    try { return sessionStorage.getItem(dismissKey(userId)) || ""; } catch (err) { return ""; }
  }

  function writeDismissed() {
    var uid = bridge && bridge.userId ? bridge.userId() : "";
    try { sessionStorage.setItem(dismissKey(uid), String(sinceMs)); } catch (err) { /* ignore */ }
  }

  function loadBundle() {
    return fetch("/api/u/extras", { credentials: "same-origin", cache: "no-store" })
      .then(function (res) {
        if (res.status === 401) {
          authFailed = true;
          model = null;
          return null;
        }
        if (!res.ok) return null;
        authFailed = false;
        return res.json();
      })
      .then(function (bundle) {
        if (!bundle || !bundle.ok) return;
        applyBundle(bundle);
        if (bridge && bridge.mergeSeen) bridge.mergeSeen(seenIdsOf(bundle));
        var userId = bridge && bridge.userId ? bridge.userId() : "";
        rememberVisit(bundle, userId);
        if (bridge && bridge.render) bridge.render();
      })
      .catch(function () {});
  }

  function chip(cls, text) {
    if (!text) return "";
    return '<span class="ux-chip ' + cls + '">' + esc(text) + "</span>";
  }

  function listMetaHasIncomplete(row) {
    if (!row || !row.querySelector) return false;
    return !!row.querySelector(".meta-line .tag.incomplete-jd");
  }

  function quietListBits(job, filters, row, follows, counts) {
    var bits = [];
    // The row's location tag already shows where the job is; keep "Region not listed" only.
    var listFilters = filters && filters.region && String((job && job.region) || "").trim()
      ? Object.assign({}, filters, { region: "" })
      : filters;
    var reasons = matchReasons(job, listFilters);
    if (reasons.length) bits.push(reasons.join(" · "));
    var dup = duplicateLabel(job);
    if (dup) bits.push(dup);
    var note = noteFor(String(job.id || ""));
    var quality = jdQuality("", {
      has_description:
        job.has_description === false || job.has_description === 0
          ? false
          : job.has_description === true || job.has_description === 1
            ? true
            : null,
      jd_incomplete: !!(job.jd_incomplete),
      has_note: !!(note && String(note.note || "").trim())
    });
    var skipIncomplete = listMetaHasIncomplete(row);
    for (var q = 0; q < quality.labels.length; q++) {
      var label = quality.labels[q];
      if (skipIncomplete && (label === "Incomplete JD" || label === "No JD" || label === "Thin JD")) continue;
      if (label === "Has note" || label === "Structured" || label === "Wall of text") continue;
      bits.push(label);
    }
    var badge = followBadge(job.company, !!follows[companyKey(job.company)], counts[companyKey(job.company)] || 0);
    if (badge) bits.push(badge);
    if (note && note.reminder_date) bits.push("Remind " + note.reminder_date);
    return bits;
  }

  function metaLineMaxHeight(line) {
    var sample = line && line.querySelector(".tag:not([hidden])");
    var chipH = sample ? sample.getBoundingClientRect().height : 16;
    if (!chipH || chipH < 10) chipH = 16;
    var styles = typeof window !== "undefined" && window.getComputedStyle ? window.getComputedStyle(line) : null;
    var gap = styles ? parseFloat(styles.rowGap || styles.gap || "7") : 7;
    if (!isFinite(gap) || gap < 0) gap = 7;
    return chipH * 2 + gap + 1;
  }

  function countClippedMetaTags(line) {
    if (!line || !line.getBoundingClientRect) return 0;
    var box = line.getBoundingClientRect();
    var tags = line.querySelectorAll(".tag:not(.meta-more):not([hidden])");
    var clipped = 0;
    for (var i = 0; i < tags.length; i++) {
      var r = tags[i].getBoundingClientRect();
      if (r.width < 1 || r.height < 1) continue;
      if (r.right > box.right + 0.5 || r.left < box.left - 0.5) clipped += 1;
    }
    return clipped;
  }

  function compactMetaLine(line) {
    if (!line || !line.querySelectorAll) return 0;
    var more = line.querySelector(".tag.meta-more");
    if (more) more.remove();
    var tags = [];
    var nodes = line.querySelectorAll(".tag");
    for (var i = 0; i < nodes.length; i++) {
      nodes[i].hidden = false;
      tags.push(nodes[i]);
    }
    if (!tags.length) return 0;
    var maxH = metaLineMaxHeight(line);
    if (line.scrollHeight <= maxH + 0.5 && countClippedMetaTags(line) === 0) return 0;
    var hiddenN = 0;
    for (var t = tags.length - 1; t >= 1; t--) {
      if (line.scrollHeight <= maxH + 0.5 && countClippedMetaTags(line) === 0) break;
      tags[t].hidden = true;
      hiddenN += 1;
    }
    if (hiddenN > 0) {
      var chip = document.createElement("span");
      chip.className = "tag meta-more";
      chip.textContent = "+" + hiddenN;
      chip.title = hiddenN + " more tags";
      line.appendChild(chip);
      if (line.scrollHeight > maxH + 0.5 || countClippedMetaTags(line) > 0) {
        for (var u = tags.length - 1; u >= 1 && (line.scrollHeight > maxH + 0.5 || countClippedMetaTags(line) > 0); u--) {
          if (tags[u].hidden) continue;
          tags[u].hidden = true;
          hiddenN += 1;
          chip.textContent = "+" + hiddenN;
          chip.title = hiddenN + " more tags";
        }
      }
    }
    return countClippedMetaTags(line);
  }

  function compactMetaLines(root) {
    if (typeof document === "undefined") return 0;
    var scope = root && root.querySelectorAll ? root : document;
    var lines = scope.querySelectorAll("#job-list .job-row .meta-line, .job-row .meta-line");
    var clipped = 0;
    for (var i = 0; i < lines.length; i++) clipped += compactMetaLine(lines[i]);
    return clipped;
  }

  function paintList(ctx) {
    if (typeof document === "undefined") return;
    var follows = followedMap();
    var counts = openCounts(ctx.catalog, ctx.statusOf);
    var filters = Object.assign({}, ctx.filters || {});
    filters.query = ctx.query || "";
    var rows = document.querySelectorAll("#job-list .job-row[data-id]");
    var now = Date.now();
    for (var i = 0; i < rows.length; i++) {
      var row = rows[i];
      var id = row.getAttribute("data-id");
      var job = null;
      var shown = ctx.shown || [];
      for (var s = 0; s < shown.length; s++) {
        if (String(shown[s].id) === String(id)) { job = shown[s]; break; }
      }
      if (!job) continue;
      row.classList.toggle("is-stale", isStale(postedMs(job), now));
      row.classList.toggle("is-new", isNew(createdMs(job), sinceMs));
      var host = row.querySelector(":scope > div:nth-child(2)") || row;
      var bits = quietListBits(job, filters, row, follows, counts);
      var line = host.querySelector(".ux-reasons");
      if (!bits.length) {
        if (line) line.remove();
      } else {
        if (!line) {
          line = document.createElement("div");
          line.className = "ux-reasons";
          host.appendChild(line);
        }
        var why = bits.join(" · ");
        if (line.textContent !== why) line.innerHTML = '<span class="ux-why">' + esc(why) + "</span>";
      }
    }
    compactMetaLines();
  }

  function paintBar(ctx, plan) {
    ensureBar();
    var list = ctx.list || [];
    var listFresh = 0;
    for (var i = 0; i < list.length; i++) {
      if (isNew(createdMs(list[i]), sinceMs)) listFresh += 1;
    }
    // The first Open page is ~80 rows; counting new rows there flashes a smaller N.
    var total = ctx.partial ? 0 : freshTotal(ctx.catalog, ctx.statusOf);
    if (!ctx.partial) paintBanner(total, onlyNew ? list.length : Math.min(listFresh, total));
    var onlyBtn = document.getElementById("ux-only-new");
    if (onlyBtn) {
      onlyBtn.hidden = total <= 0 && !onlyNew;
      onlyBtn.textContent = onlyNew ? "Show all jobs" : countText(total) + " new";
      onlyBtn.setAttribute("aria-pressed", onlyNew ? "true" : "false");
    }
    var widen = document.getElementById("ux-widen");
    if (widen) {
      var showWiden = plan.mode === "widen" || plan.mode === "clear";
      widen.hidden = !showWiden;
      if (plan.mode === "widen") {
        widen.textContent = "Widen: drop " + (DROP_LABEL[plan.key] || plan.key) + " (" + plan.would + ")";
        widen.setAttribute("data-key", plan.key);
      } else if (plan.mode === "clear") {
        widen.textContent = "Clear filters" + (plan.would ? " (" + plan.would + ")" : "");
        widen.setAttribute("data-key", "");
      }
    }
    var tighten = document.getElementById("ux-tighten");
    if (tighten) {
      var showTight = plan.mode === "tighten" || plan.mode === "tighten-hint";
      tighten.hidden = !showTight;
      if (plan.mode === "tighten") {
        tighten.textContent = "Tighten: " + (TIGHTEN_LABEL[plan.key] || plan.key) + " (" + plan.would + ")";
        tighten.setAttribute("data-key", plan.key);
      } else if (plan.mode === "tighten-hint") {
        tighten.textContent = "Tighten with a search term";
        tighten.setAttribute("data-key", "query");
      }
    }
    var hiddenN = hiddenByFilters(ctx.pool, list.length);
    var filtersBtn = document.getElementById("ux-filters-hide");
    if (filtersBtn) {
      filtersBtn.hidden = hiddenN <= 0;
      filtersBtn.textContent = "Filters hide " + hiddenN;
    }
    var drawer = document.getElementById("ux-drawer");
    if (drawer && drawer.getAttribute("data-open") === "1") {
      var names = activeKeys(ctx.filters, ctx.query).map(function (key) {
        return DROP_LABEL[key] || key;
      });
      drawer.innerHTML =
        "<p>" + esc(String(hiddenN)) + " roles in this queue are outside the current filters.</p>" +
        (names.length ? "<p>Active: " + esc(names.join(", ")) + ".</p>" : "<p>No filters are active.</p>");
    }
  }

  function detailBlock(job, ctx) {
    var id = String(job.id || "");
    var note = noteFor(id) || { note: "", checklist: [], reminder_date: "" };
    var follows = followedMap();
    var key = companyKey(job.company);
    var following = !!follows[key];
    var counts = openCounts(ctx.catalog, ctx.statusOf);
    var badge = followBadge(job.company, following, counts[key] || 0);
    var text = "";
    if (bridge && bridge.jdText) text = bridge.jdText(id) || "";
    var quality = jdQuality(text, {
      has_description: job.has_description === false || job.has_description === 0 ? false : (text ? true : null),
      jd_incomplete: !!(job.jd_incomplete),
      has_note: !!String(note.note || "").trim()
    });
    var dup = duplicateLabel(job);
    var reasons = matchReasons(job, Object.assign({ query: ctx.query || "" }, ctx.filters || {}));
    var similar = similarJobs(job, ctx.catalog || [], SIMILAR_CAP);
    var simHtml = "";
    if (!similar.length) {
      simHtml = '<p class="ux-muted">No similar roles. Same company and shared skill tags are the only links, and this row has neither in the current list.</p>';
    } else {
      simHtml = '<ul class="ux-similar">';
      for (var i = 0; i < similar.length; i++) {
        var item = similar[i];
        var why = item.same_company ? "Same company" : item.overlap.join(", ");
        simHtml +=
          '<li><button type="button" data-ux="open-job" data-id="' + esc(item.id) + '">' +
          esc(item.title) + "</button> <span class=\"ux-muted\">" + esc(why) + "</span></li>";
      }
      simHtml += "</ul>";
    }
    var checks = "";
    var items = Array.isArray(note.checklist) ? note.checklist : [];
    for (var c = 0; c < items.length; c++) {
      checks +=
        '<li><label><input type="checkbox" data-ux="check" data-id="' + esc(id) +
        '" data-check="' + esc(items[c].id) + '"' + (items[c].done ? " checked" : "") + "> " +
        esc(items[c].text) + '</label> <button type="button" data-ux="check-remove" data-id="' +
        esc(id) + '" data-check="' + esc(items[c].id) + '">Remove</button></li>';
    }
    var chips = "";
    if (reasons.length) chips += chip("ux-why", reasons.join(" · "));
    if (dup) chips += chip("ux-dup", dup);
    for (var q = 0; q < quality.labels.length; q++) chips += chip("ux-jd", quality.labels[q]);
    if (badge) chips += chip("ux-follow", badge);
    var signedOut = authFailed || !model;
    var slot = fileSlot(id);
    function fileRow(kind, label, accept) {
      var meta = slot[kind];
      var have = meta
        ? '<a href="/api/u/extras/files/' + encodeURIComponent(id) + "/" + kind + '">' + esc(meta.filename) + "</a>" +
          ' <button type="button" data-ux="file-remove" data-id="' + esc(id) + '" data-kind="' + kind + '">Remove</button>'
        : '<span class="ux-muted">None yet</span>';
      return (
        '<div class="ux-file"><span class="ux-file-label">' + esc(label) + "</span> " + have +
        ' <input type="file" data-ux="file" data-id="' + esc(id) + '" data-kind="' + kind +
        '" accept="' + accept + '" aria-label="' + esc(label) + '"></div>'
      );
    }
    var filesHtml = signedOut
      ? ""
      : '<div class="ux-files" id="ux-files" tabindex="-1">' +
        '<h3 class="ux-h">Files for this role</h3>' +
        '<p class="ux-muted">The resume and posting you keep for this role stay on your account. They are not the shared catalog description and they are not emailed.</p>' +
        fileRow("resume", "Resume", ".pdf,.docx,application/pdf") +
        fileRow("jd", "Job description", ".pdf,.docx,.txt,text/plain") +
        "</div>";
    var filesBtn = signedOut
      ? ""
      : '<button type="button" data-ux="files-focus">Files</button>';
    return (
      '<section class="ux-detail" id="ux-detail">' +
      (chips ? '<div class="ux-detail-chips">' + chips + "</div>" : "") +
      '<div class="ux-detail-actions">' +
      '<button type="button" data-ux="follow" data-id="' + esc(id) + '" data-company="' + esc(job.company || "") + '">' +
      (following ? "Following" : "Follow company") + "</button>" +
      filesBtn +
      "</div>" +
      filesHtml +
      '<h3 class="ux-h">Similar</h3>' + simHtml +
      '<h3 class="ux-h">Your notes</h3>' +
      (signedOut
        ? '<p class="ux-muted">Sign in on the portal to keep notes, reminders, follows, and per-job files on this account.</p>'
        : '<label class="ux-note-label" for="ux-note">Note</label>' +
          '<textarea id="ux-note" data-ux="note" data-id="' + esc(id) + '" maxlength="4000">' + esc(note.note || "") + "</textarea>" +
          '<ul class="ux-checks" id="ux-checks">' + checks + "</ul>" +
          '<div class="ux-check-add"><input id="ux-check-input" type="text" maxlength="200" placeholder="Checklist item" aria-label="Checklist item">' +
          '<button type="button" data-ux="check-add" data-id="' + esc(id) + '">Add</button></div>' +
          '<label class="ux-note-label" for="ux-reminder">Reminder</label>' +
          '<input id="ux-reminder" data-ux="reminder" data-id="' + esc(id) + '" type="date" value="' + esc(note.reminder_date || "") + '">'
      ) +
      "</section>"
    );
  }

  function paintDetail(job, ctx) {
    if (typeof document === "undefined" || !job) return;
    var focused = document.activeElement && document.activeElement.closest && document.activeElement.closest("#ux-detail");
    if (focused) return;
    var pane = document.getElementById("dossier");
    if (!pane) return;
    var old = document.getElementById("ux-detail");
    if (old) old.remove();
    var wrap = document.createElement("div");
    wrap.innerHTML = detailBlock(job, ctx || {});
    var section = wrap.firstChild;
    if (section) pane.appendChild(section);
  }

  function seenIdsOf(bundle) {
    var rows = (bundle && bundle.seen) || [];
    var out = [];
    for (var i = 0; i < rows.length; i++) if (rows[i] != null && rows[i] !== "") out.push(String(rows[i]));
    return out;
  }

  function saveNoteNow(id) {
    if (!model || authFailed) return;
    var note = noteFor(id);
    if (!note) note = { note: "", checklist: [], reminder_date: "" };
    postJson("/api/u/extras/notes", {
      job_id: id,
      note: note.note || "",
      checklist: note.checklist || [],
      reminder_date: note.reminder_date || ""
    }).then(function (res) {
      if (!res.ok) setStatus((res.data && res.data.error) || "Could not save the note");
      else setStatus("");
    }).catch(function () {
      setStatus("Could not save the note");
    });
  }

  function scheduleNote(id) {
    if (noteTimer) clearTimeout(noteTimer);
    noteTimer = setTimeout(function () { saveNoteNow(id); }, 450);
  }

  function mutateNote(id, fn) {
    if (!model) return;
    var current = noteFor(id) || { note: "", checklist: [], reminder_date: "" };
    var next = {
      note: current.note || "",
      checklist: (current.checklist || []).map(function (item) {
        return { id: item.id, text: item.text, done: !!item.done };
      }),
      reminder_date: current.reminder_date || ""
    };
    fn(next);
    if (!next.note && !next.checklist.length && !next.reminder_date) delete model.notes[String(id)];
    else model.notes[String(id)] = next;
    scheduleNote(id);
  }

  function downloadCsv(filename, text) {
    var blob = new Blob([text], { type: "text/csv;charset=utf-8" });
    var url = URL.createObjectURL(blob);
    var link = document.createElement("a");
    link.href = url;
    link.download = filename;
    document.body.appendChild(link);
    link.click();
    link.remove();
    setTimeout(function () { URL.revokeObjectURL(url); }, 1000);
  }

  function copyText(text) {
    if (navigator.clipboard && navigator.clipboard.writeText) {
      return navigator.clipboard.writeText(text).then(function () { return true; }).catch(function () { return false; });
    }
    return Promise.resolve(false);
  }

  function currentFilters() {
    if (!bridge || !bridge.filters) return {};
    var filters = Object.assign({}, bridge.filters() || {});
    var query = bridge.query ? bridge.query() : "";
    if (query) filters.query = query;
    try {
      return sanitizeShareFilters(filters);
    } catch (err) {
      return {};
    }
  }

  function onClick(event) {
    var target = event.target && event.target.closest ? event.target.closest("[data-ux]") : null;
    if (!target) return;
    event.preventDefault();
    event.stopPropagation();
    var act = target.getAttribute("data-ux");
    var id = target.getAttribute("data-id") || "";
    if (act === "check" || act === "note" || act === "reminder" || act === "file") {
      event.stopPropagation();
      return;
    }
    if (act === "dismiss-banner") {
      bannerDismissed = true;
      writeDismissed();
      var banner = document.getElementById("ux-banner");
      if (banner && banner.parentNode) banner.parentNode.removeChild(banner);
      // Never leave the new-only filter on with its only control gone.
      if (onlyNew) setOnlyNew(false);
      return;
    }
    if (act === "only-new") {
      if (!loadingNew) setOnlyNew(!onlyNew);
      return;
    }
    if (act === "open-job" && bridge && bridge.selectId) {
      bridge.selectId(id);
      return;
    }
    if (act === "files-focus") {
      var filesBox = document.getElementById("ux-files");
      if (filesBox) {
        if (filesBox.scrollIntoView) filesBox.scrollIntoView({ block: "nearest", behavior: "smooth" });
        if (filesBox.focus) filesBox.focus();
      }
      return;
    }
    if (act === "follow") {
      if (!model) {
        setStatus("Sign in to follow companies on this account.");
        return;
      }
      var company = target.getAttribute("data-company") || "";
      var key = companyKey(company);
      var on = !!followedMap()[key];
      if (on) {
        model.follows = (model.follows || []).filter(function (row) { return row.key !== key; });
      } else if (key) {
        model.follows = model.follows || [];
        model.follows.push({ key: key, label: company });
      }
      postJson("/api/u/extras/follow", { company: company, follow: !on }).then(function (res) {
        if (!res.ok) setStatus((res.data && res.data.error) || "Could not update follow");
      });
      if (bridge && bridge.render) bridge.render();
      return;
    }
    if (act === "file-remove") {
      var kind = target.getAttribute("data-kind");
      if (!model || !model.files) return;
      var slot = fileSlot(id);
      var nextSlot = {};
      if (slot.resume && kind !== "resume") nextSlot.resume = slot.resume;
      if (slot.jd && kind !== "jd") nextSlot.jd = slot.jd;
      if (nextSlot.resume || nextSlot.jd) model.files[String(id)] = nextSlot;
      else delete model.files[String(id)];
      postJson("/api/u/extras/files/remove", { job_id: id, kind: kind }).then(function (res) {
        if (!res.ok) setStatus((res.data && res.data.error) || "Could not remove the file");
        else setStatus("");
      });
      if (bridge && bridge.render) bridge.render();
      return;
    }
    if (act === "check-remove") {
      var removeId = target.getAttribute("data-check");
      mutateNote(id, function (next) {
        next.checklist = next.checklist.filter(function (item) { return item.id !== removeId; });
      });
      if (bridge && bridge.render) bridge.render();
      return;
    }
    if (act === "check-add") {
      var input = document.getElementById("ux-check-input");
      var text = input ? String(input.value || "").trim() : "";
      if (!text) return;
      var ident = "c" + Math.random().toString(36).slice(2, 10);
      mutateNote(id, function (next) {
        if (next.checklist.length >= 20) return;
        next.checklist.push({ id: ident, text: text, done: false });
      });
      if (input) input.value = "";
      if (bridge && bridge.render) bridge.render();
      return;
    }
  }

  function uploadJobFile(id, kind, file) {
    if (!model || authFailed || !id || !file) {
      setStatus("Sign in to keep a file on this role.");
      return;
    }
    var body = new FormData();
    body.append("job_id", id);
    body.append("kind", kind);
    body.append("file", file, file.name);
    fetch("/api/u/extras/files", { method: "POST", credentials: "same-origin", body: body })
      .then(function (res) {
        return res.json().then(function (data) {
          return { ok: res.ok, data: data || {} };
        }).catch(function () { return { ok: false, data: {} }; });
      })
      .then(function (res) {
        if (!res.ok || !res.data.file) {
          setStatus((res.data && res.data.error) || "Could not store the file");
          return;
        }
        model.files = model.files || {};
        var slot = fileSlot(id);
        slot[kind] = res.data.file;
        model.files[String(id)] = slot;
        setStatus("");
        if (bridge && bridge.render) bridge.render();
      })
      .catch(function () { setStatus("Could not store the file"); });
  }

  function onInput(event) {
    var target = event.target;
    if (!target || !target.getAttribute) return;
    var act = target.getAttribute("data-ux");
    if (act === "file") {
      var picked = target.files && target.files[0];
      target.value = "";
      if (picked) uploadJobFile(target.getAttribute("data-id"), target.getAttribute("data-kind"), picked);
      return;
    }
    if (act === "check") {
      var checkJob = target.getAttribute("data-id");
      var checkId = target.getAttribute("data-check");
      mutateNote(checkJob, function (next) {
        for (var i = 0; i < next.checklist.length; i++) {
          if (next.checklist[i].id === checkId) next.checklist[i].done = !!target.checked;
        }
      });
      return;
    }
    if (act !== "note" && act !== "reminder") return;
    var id = target.getAttribute("data-id");
    mutateNote(id, function (next) {
      if (act === "note") next.note = target.value || "";
      if (act === "reminder") next.reminder_date = target.value || "";
    });
  }

  function onKey(event) {
    if (!event || event.metaKey || event.ctrlKey || event.altKey) return;
    if (typingTarget(event.target)) return;
    var key = event.key;
    if (key !== "j" && key !== "k" && key !== "f" && key !== "c" && key !== "m") return;
    if (!bridge) return;
    if (key === "j" || key === "k") {
      event.preventDefault();
      if (bridge.selectOffset) bridge.selectOffset(key === "j" ? 1 : -1);
      return;
    }
    if (key === "f") {
      event.preventDefault();
      if (bridge.focusFilters) bridge.focusFilters();
      return;
    }
    if (key === "c") {
      event.preventDefault();
      if (bridge.copyDescription) bridge.copyDescription();
      return;
    }
    if (key === "m") {
      event.preventDefault();
      if (root && root.JobsMap && typeof root.JobsMap.toggle === "function") {
        root.JobsMap.toggle();
        return;
      }
      var href = mapHref();
      if (!href) {
        setStatus("No map on this page.");
        return;
      }
      if (root && root.location) root.location.assign(href);
    }
  }

  function bindBar() {
    var onlyBtn = document.getElementById("ux-only-new");
    if (onlyBtn) {
      onlyBtn.addEventListener("click", function () {
        if (!loadingNew) setOnlyNew(!onlyNew);
      });
    }
    var widen = document.getElementById("ux-widen");
    if (widen) {
      widen.addEventListener("click", function () {
        var key = widen.getAttribute("data-key") || "";
        if (!key && bridge && bridge.clearFilters) bridge.clearFilters();
        else if (key && bridge && bridge.dropFilter) bridge.dropFilter(key);
      });
    }
    var tighten = document.getElementById("ux-tighten");
    if (tighten) {
      tighten.addEventListener("click", function () {
        var key = tighten.getAttribute("data-key") || "";
        if (key === "query" && bridge && bridge.focusFilters) bridge.focusFilters();
        else if (key && bridge && bridge.tighten) bridge.tighten(key);
      });
    }
    var filtersBtn = document.getElementById("ux-filters-hide");
    if (filtersBtn) {
      filtersBtn.addEventListener("click", function () {
        var drawer = document.getElementById("ux-drawer");
        if (!drawer) return;
        var open = drawer.getAttribute("data-open") === "1";
        drawer.setAttribute("data-open", open ? "0" : "1");
        drawer.hidden = open;
        if (bridge && bridge.render) bridge.render();
      });
    }
    var exportBtn = document.getElementById("ux-export");
    if (exportBtn) {
      exportBtn.addEventListener("click", function () {
        var jobs = bridge && bridge.openFiltered ? bridge.openFiltered() : [];
        downloadCsv("open-roles.csv", jobsCsv(jobs));
        setStatus(jobs.length ? "Exported " + jobs.length + " open roles" : "Exported a header-only CSV");
      });
    }
    var shareBtn = document.getElementById("ux-share");
    if (shareBtn) {
      shareBtn.addEventListener("click", function () {
        var filters = currentFilters();
        if (authFailed || !model) {
          copyText(JSON.stringify(filters)).then(function (ok) {
            setStatus(ok ? "Copied filter JSON. Sign in to store a link." : "Sign in to store a filter link.");
          });
          return;
        }
        postJson("/api/u/extras/share", { filters: filters }).then(function (res) {
          if (!res.ok) {
            setStatus((res.data && res.data.error) || "Could not store the filter link");
            return;
          }
          var path = res.data.path || ("/portal?share=" + res.data.code);
          var abs = (root.location ? root.location.origin : "") + path;
          copyText(abs).then(function (ok) {
            setStatus(ok ? "Copied " + abs : abs);
          });
        });
      });
    }
    var jsonBtn = document.getElementById("ux-share-json");
    if (jsonBtn) {
      jsonBtn.addEventListener("click", function () {
        var filters = currentFilters();
        copyText(JSON.stringify(filters)).then(function (ok) {
          setStatus(ok ? "Copied filter JSON" : JSON.stringify(filters));
        });
      });
    }
  }

  var bound = false;
  var startedFor = null;
  function start(nextBridge) {
    bridge = nextBridge || bridge;
    var uid = bridge && bridge.userId ? String(bridge.userId() || "") : "";
    if (uid !== startedFor) {
      var switched = !!startedFor;
      startedFor = uid;
      onlyNew = false;
      loadingNew = false;
      if (switched) {
        // The notice belongs to the previous account until this one's visit mark loads.
        sinceMs = null;
        bannerDismissed = false;
        var stale = typeof document === "undefined" ? null : document.getElementById("ux-banner");
        if (stale && stale.parentNode) stale.parentNode.removeChild(stale);
      }
    }
    if (typeof document === "undefined") return;
    // Bind shortcuts before chrome mount so a Filters DOM race cannot skip j/k/f.
    if (!bound) {
      bound = true;
      document.addEventListener("click", onClick, true);
      document.addEventListener("input", onInput, true);
      document.addEventListener("change", onInput, true);
      document.addEventListener("keydown", onKey, true);
    }
    // Re-entry after sign-in must retry extras even if an earlier 401 latched.
    authFailed = false;
    try {
      ensureBar();
      bindBar();
    } catch (err) {
      /* ensureBar is defensive; keep bridge + keydown alive */
    }
    loadBundle();
  }

  var shareConsumed = "";
  function consumeShare(code) {
    var token = String(code || "").trim();
    if (!token || shareConsumed === token) return;
    shareConsumed = token;
    fetch("/api/u/extras/share/" + encodeURIComponent(token), { credentials: "same-origin" })
      .then(function (res) {
        if (res.status === 401) {
          authFailed = true;
          setStatus("Sign in to open a saved filter link.");
          return null;
        }
        return res.json().then(function (data) { return { ok: res.ok, data: data }; });
      })
      .then(function (res) {
        if (!res) return;
        if (!res.ok || !res.data || !res.data.filters) {
          setStatus("That filter link is not available.");
          return;
        }
        if (bridge && bridge.applyFilters) bridge.applyFilters(res.data.filters);
      })
      .catch(function () {
        setStatus("That filter link is not available.");
      });
  }

  function afterRender(ctx) {
    ctx = ctx || {};
    if (painting) return;
    painting = true;
    try {
      if (ctx.rowsOnly) {
        paintList(ctx);
        return;
      }
      ensureBar();
      var plan = planFor(ctx);
      ctx.plan = plan;
      paintBar(ctx, plan);
      paintList(ctx);
      if (ctx.selected) paintDetail(ctx.selected, ctx);
    } finally {
      painting = false;
    }
  }

  return {
    HUGE_COUNT: HUGE_COUNT,
    STALE_DAYS: STALE_DAYS,
    SIMILAR_CAP: SIMILAR_CAP,
    SHORTCUTS: SHORTCUTS,
    shortcutText: function () {
      return SHORTCUTS.map(function (row) { return row[0] + " — " + row[1]; }).join("\n");
    },
    companyKey: companyKey,
    hiddenByFilters: hiddenByFilters,
    isStale: isStale,
    isNew: isNew,
    epochMs: epochMs,
    postedMs: postedMs,
    createdMs: createdMs,
    matchReasons: matchReasons,
    skillOverlap: skillOverlap,
    duplicateLabel: duplicateLabel,
    jdQuality: jdQuality,
    listMetaHasIncomplete: listMetaHasIncomplete,
    quietListBits: quietListBits,
    compactMetaLine: compactMetaLine,
    compactMetaLines: compactMetaLines,
    countClippedMetaTags: countClippedMetaTags,
    similarJobs: similarJobs,
    adjustmentPlan: adjustmentPlan,
    followBadge: followBadge,
    sanitizeShareFilters: sanitizeShareFilters,
    jobsCsv: jobsCsv,
    csvCell: csvCell,
    typingTarget: typingTarget,
    mapHref: mapHref,
    emptyHtml: emptyHtml,
    detailHtml: function (job, ctx, opts) {
      opts = opts || {};
      var prevAuth = authFailed;
      var prevModel = model;
      if (opts.signedIn) {
        authFailed = false;
        model = model || { files: {}, notes: {}, follows: [] };
      }
      try {
        return detailBlock(job || {}, ctx || {});
      } finally {
        authFailed = prevAuth;
        model = prevModel;
      }
    },
    excludesJob: excludesJob,
    seenIdsOf: seenIdsOf,
    onlyNewActive: function () { return onlyNew; },
    clearOnlyNew: function () {
      loadingNew = false;
      if (!onlyNew) return false;
      onlyNew = false;
      return true;
    },
    setOnlyNew: setOnlyNew,
    bannerModel: bannerModel,
    freshTotal: freshTotal,
    _setSince: function (ms) { sinceMs = ms; },
    start: start,
    afterRender: afterRender,
    consumeShare: consumeShare,
    DROP_LABEL: DROP_LABEL,
    TIGHTEN_LABEL: TIGHTEN_LABEL
  };
});
