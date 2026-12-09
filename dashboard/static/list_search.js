/* Catalog search for the OmniDex list column.
 * Plain words rank jobs already on the card. Operators stay strict.
 * Light fold: case, punctuation, simple singular/plural, 1-edit vs
 * company names already in the ranked list. No fuzzy library.
 * jd: searches card snippet / title / tags only — portal users cannot
 * call owner-only GET /api/jobs/search (403), so full JD store grep is
 * blocked here. No network calls. Loaded before portal.js.
 */
(function (root, factory) {
  "use strict";
  var api = factory();
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  if (root) root.JHListSearch = api;
  if (root && root.document) {
    var start = function () { api.boot(); };
    if (root.document.readyState === "loading") {
      root.document.addEventListener("DOMContentLoaded", start);
    } else {
      start();
    }
  }
})(typeof globalThis !== "undefined" ? globalThis : this, function () {
  "use strict";

  var FIELD_RE = /^(jd|description|title|company|id|source|location|tag|mode):(.*)$/i;
  var ALIAS = {
    jd: "jd",
    description: "jd",
    title: "title",
    company: "company",
    id: "id",
    source: "source",
    location: "location",
    tag: "tag",
    mode: "tag"
  };
  var OPS = ["company:", "title:", "location:", "jd:", "tag:", "source:", "id:"];
  /** Operators that become removable chips (free text stays in the input). */
  var CHIP_OPS = { company: 1, title: 1, location: 1, tag: 1, source: 1 };
  var KIND_TO_CHIP = {
    company: "company",
    title: "title",
    location: "location",
    skill: "tag",
    tag: "tag",
    source: "source"
  };
  var STAMP = "list-search-7";
  var FINDBAR_STAMP = "findbar-chips-1";
  var SUGGEST_DEBOUNCE_MS = 100;
  var SUGGEST_LIMIT = 10;
  var RECENT_KEY = "jh.list-search.recent";
  var catalog = [];
  var companyIndex = [];
  var companyNorms = [];
  var titleIndex = [];
  var locationIndex = [];
  var skillIndex = [];
  var phraseIndex = [];
  var cardCache = Object.create(null);
  var indexKey = "";
  var indexBuilds = 0;
  var lastStats = { matched: 0, total: 0, mode: "empty", query: "", reason: "" };
  var pendingTimer = null;
  var activeSuggest = -1;
  var wantDrawer = false;
  var committedChips = [];

  function norm(value) {
    return String(value || "")
      .toLowerCase()
      .replace(/[^a-z0-9+#.]+/g, " ")
      .replace(/\s+/g, " ")
      .trim();
  }

  /** Case + punctuation already in norm; add simple singular/plural alts. */
  function foldVariants(value) {
    var base = norm(value);
    if (!base) return [];
    var out = [base];
    function add(v) {
      if (v && out.indexOf(v) === -1) out.push(v);
    }
    if (base.length < 3) return out;
    if (base.slice(-3) === "ies" && base.length > 4) {
      add(base.slice(0, -3) + "y");
    } else if (
      base.slice(-3) === "ses" ||
      base.slice(-3) === "xes" ||
      base.slice(-3) === "zes" ||
      base.slice(-4) === "ches" ||
      base.slice(-4) === "shes"
    ) {
      add(base.slice(0, -2));
    } else if (base.charAt(base.length - 1) === "s" && base.slice(-2) !== "ss") {
      add(base.slice(0, -1));
    } else {
      add(base + "s");
      if (base.charAt(base.length - 1) === "y" && base.length > 3) {
        var before = base.charAt(base.length - 2);
        if ("aeiou".indexOf(before) === -1) add(base.slice(0, -1) + "ies");
      }
    }
    return out;
  }

  /** True when a and b differ by at most one insert/delete/substitute/adjacent swap. */
  function editDistanceAtMost1(a, b) {
    a = String(a || "");
    b = String(b || "");
    if (a === b) return true;
    var la = a.length;
    var lb = b.length;
    if (Math.abs(la - lb) > 1) return false;
    if (la === lb) {
      var d0 = -1;
      var d1 = -1;
      for (var k = 0; k < la; k++) {
        if (a.charAt(k) === b.charAt(k)) continue;
        if (d0 < 0) d0 = k;
        else if (d1 < 0) d1 = k;
        else return false;
      }
      if (d0 < 0) return true;
      if (d1 < 0) return true; // one substitute
      // Adjacent transposition (stirpe ↔ stripe)
      return (
        d1 === d0 + 1 &&
        a.charAt(d0) === b.charAt(d1) &&
        a.charAt(d1) === b.charAt(d0)
      );
    }
    if (la > lb) return editDistanceAtMost1(b, a);
    var i = 0;
    var j = 0;
    var edits = 0;
    while (i < la && j < lb) {
      if (a.charAt(i) === b.charAt(j)) {
        i += 1;
        j += 1;
        continue;
      }
      edits += 1;
      if (edits > 1) return false;
      j += 1;
    }
    return edits + (lb - j) <= 1;
  }

  function collectCompanyNorms(jobs) {
    var seen = {};
    var out = [];
    var list = Array.isArray(jobs) ? jobs : [];
    for (var i = 0; i < list.length; i++) {
      var key = norm(list[i] && list[i].company);
      if (!key || seen[key]) continue;
      seen[key] = true;
      out.push(key);
    }
    return out;
  }

  /** Map query token → matched company norm when 1 edit away (len ≥ 4). */
  function fuzzyCompanyMap(tokens, companies) {
    var map = {};
    var names = Array.isArray(companies) ? companies : [];
    var toks = Array.isArray(tokens) ? tokens : [];
    for (var t = 0; t < toks.length; t++) {
      var folded = norm(toks[t]);
      if (!folded || folded.length < 4 || map[folded] !== undefined) continue;
      var hit = "";
      for (var c = 0; c < names.length; c++) {
        if (editDistanceAtMost1(folded, names[c])) {
          hit = names[c];
          break;
        }
      }
      map[folded] = hit;
    }
    return map;
  }

  function needleInHay(hay, needle) {
    var blob = String(hay || "");
    if (!blob) return false;
    var variants = foldVariants(needle);
    for (var i = 0; i < variants.length; i++) {
      if (variants[i] && blob.indexOf(variants[i]) !== -1) return true;
    }
    var raw = String(needle || "").toLowerCase();
    if (raw && raw !== norm(needle) && blob.indexOf(raw) !== -1) return true;
    return false;
  }

  function esc(value) {
    return String(value == null ? "" : value)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function tokenize(raw) {
    var text = String(raw || "");
    var out = [];
    var i = 0;
    while (i < text.length) {
      while (i < text.length && /\s/.test(text.charAt(i))) i++;
      if (i >= text.length) break;
      if (text.charAt(i) === '"') {
        i++;
        var startQ = i;
        while (i < text.length && text.charAt(i) !== '"') i++;
        out.push({ quoted: true, text: text.slice(startQ, i) });
        if (i < text.length && text.charAt(i) === '"') i++;
        continue;
      }
      var start = i;
      while (i < text.length && !/\s/.test(text.charAt(i)) && text.charAt(i) !== '"') i++;
      out.push({ quoted: false, text: text.slice(start, i) });
    }
    return out;
  }

  function pushParts(value, into) {
    String(value || "").split(",").forEach(function (part) {
      var v = part.trim().toLowerCase();
      if (v && into.indexOf(v) === -1) into.push(v);
    });
  }

  function fieldBody(token) {
    if (!token || token.quoted) return null;
    var body = token.text;
    var neg = false;
    if (body.charAt(0) === "-" && body.length > 1) {
      neg = true;
      body = body.slice(1);
    }
    var match = FIELD_RE.exec(body);
    if (!match) return null;
    return { neg: neg, key: match[1], rest: match[2] || "" };
  }

  function interpret(raw) {
    var text = String(raw || "").slice(0, 500);
    var tokens = tokenize(text);
    var fields = {};
    var excludeFields = {};
    var bare = [];
    var excludeBare = [];

    function add(map, key, alts) {
      var canon = ALIAS[String(key || "").toLowerCase()];
      if (!canon) return;
      if (!map[canon]) map[canon] = [];
      for (var i = 0; i < alts.length; i++) {
        var low = String(alts[i] || "").trim().toLowerCase();
        if (low && map[canon].indexOf(low) === -1) map[canon].push(low);
      }
    }

    var i = 0;
    while (i < tokens.length) {
      var parsed = fieldBody(tokens[i]);
      if (parsed) {
        var alts = [];
        if (parsed.rest) pushParts(parsed.rest, alts);
        i++;
        while (i < tokens.length && !fieldBody(tokens[i])) {
          if (tokens[i].quoted) {
            var quoted = tokens[i].text.trim().toLowerCase();
            if (quoted && alts.indexOf(quoted) === -1) alts.push(quoted);
          } else {
            pushParts(tokens[i].text, alts);
          }
          i++;
        }
        add(parsed.neg ? excludeFields : fields, parsed.key, alts);
        continue;
      }
      var tok = tokens[i];
      if (tok.quoted) {
        var phrase = tok.text.trim().toLowerCase();
        if (phrase && bare.indexOf(phrase) === -1) bare.push(phrase);
      } else if (tok.text.charAt(0) === "-" && tok.text.length > 1) {
        pushParts(tok.text.slice(1), excludeBare);
      } else {
        pushParts(tok.text, bare);
      }
      i++;
    }

    function filled(map) {
      for (var key in map) {
        if (map[key] && map[key].length) return true;
      }
      return false;
    }

    var power = filled(fields) || filled(excludeFields) || excludeBare.length > 0;
    return {
      empty: !String(raw || "").trim(),
      power: power,
      fields: fields,
      excludeFields: excludeFields,
      bare: bare,
      excludeBare: excludeBare
    };
  }

  function card(job) {
    var tags = [];
    if (job) {
      if (Array.isArray(job.skill_tags)) tags = job.skill_tags;
      else if (Array.isArray(job.tags)) tags = job.tags;
    }
    var sources = "";
    if (job && Array.isArray(job.source_names)) sources = job.source_names.join(" ");
    else if (job && job.source) sources = String(job.source);
    var description = job && (job.job_description || job.description || "");
    return {
      company: norm(job && job.company),
      companyRaw: String(job && job.company || "").toLowerCase(),
      title: norm(job && job.title),
      titleRaw: String(job && job.title || "").toLowerCase(),
      location: norm(job && job.location),
      tags: norm(tags.join(" ")),
      mode: norm(job && (job.work_mode || job.work_mode_fallback)),
      id: String(job && job.id || "").toLowerCase(),
      source: norm(sources),
      snippet: norm(description).slice(0, 800),
      staffing: !!(job && (job.staffing_agency === true || job.staffing_agency === 1 || job.staffing_agency === "1"))
    };
  }

  function hayHas(hay, alts, companyFuzzy) {
    if (!alts || !alts.length) return true;
    for (var i = 0; i < alts.length; i++) {
      if (needleInHay(hay, alts[i])) return true;
      var folded = norm(alts[i]);
      if (companyFuzzy && folded && companyFuzzy[folded] && needleInHay(hay, companyFuzzy[folded])) {
        return true;
      }
    }
    return false;
  }

  function jdBag(view) {
    return [
      view.snippet,
      view.tags,
      view.title,
      view.titleRaw,
      view.company,
      view.companyRaw,
      view.location,
      view.mode,
      view.source
    ].join(" ");
  }

  function fieldsOk(view, fields, companyFuzzy) {
    fields = fields || {};
    if (!hayHas(view.company + " " + view.companyRaw, fields.company, companyFuzzy)) return false;
    if (!hayHas(view.title + " " + view.titleRaw, fields.title)) return false;
    if (!hayHas(view.location, fields.location)) return false;
    if (!hayHas(view.tags + " " + view.mode, fields.tag)) return false;
    // Card fields only — catalog rows have no jd_full; portal cannot call /api/jobs/search.
    if (!hayHas(jdBag(view), fields.jd)) return false;
    if (!hayHas(view.source, fields.source)) return false;
    if (!hayHas(view.id, fields.id)) return false;
    return true;
  }

  function excluded(view, query) {
    var i;
    var token;
    for (i = 0; i < query.excludeBare.length; i++) {
      token = norm(query.excludeBare[i]);
      if (!token) continue;
      if (token === "staffing" && view.staffing) return true;
      var bag = view.company + " " + view.title + " " + view.tags + " " + view.location + " " + view.mode;
      if (needleInHay(bag, query.excludeBare[i])) return true;
    }
    return false;
  }

  function hitsExcludeField(view, fields, companyFuzzy) {
    fields = fields || {};
    var keys = ["company", "title", "location", "tag", "jd", "source", "id"];
    var bags = {
      company: view.company + " " + view.companyRaw,
      title: view.title + " " + view.titleRaw,
      location: view.location,
      tag: view.tags + " " + view.mode,
      jd: jdBag(view),
      source: view.source,
      id: view.id
    };
    for (var k = 0; k < keys.length; k++) {
      var alts = fields[keys[k]];
      var fuzzy = keys[k] === "company" ? companyFuzzy : null;
      if (alts && alts.length && hayHas(bags[keys[k]], alts, fuzzy)) return true;
    }
    return false;
  }

  function tokenScore(view, token, companyFuzzy) {
    var folded = norm(token);
    var raw = String(token || "").toLowerCase();
    if (!folded && !raw) return { score: 0, why: "" };
    var score = 0;
    var why = "";
    function keep(n, name) {
      if (n > score) {
        score = n;
        why = name;
      }
    }
    function anyVariantIn(hay, weight, name) {
      if (needleInHay(hay, token)) keep(weight, name);
    }
    if (folded && view.company === folded) keep(100, "company");
    else if (folded && view.company.indexOf(folded) === 0) keep(60, "company");
    else anyVariantIn(view.company + " " + view.companyRaw, 40, "company");
    if (companyFuzzy && companyFuzzy[folded] && view.company === companyFuzzy[folded]) {
      keep(35, "company");
    }
    if (folded && view.title === folded) keep(80, "title");
    else anyVariantIn(view.title + " " + view.titleRaw, 30, "title");
    anyVariantIn(view.location, 20, "location");
    anyVariantIn(view.mode, 25, "mode");
    anyVariantIn(view.tags, 15, "skill");
    anyVariantIn(view.id, 10, "id");
    anyVariantIn(view.snippet, 8, "text");
    return { score: score, why: why };
  }

  function rank(jobs, raw) {
    var list = Array.isArray(jobs) ? jobs : [];
    var query = interpret(raw);
    if (query.empty) {
      return {
        jobs: list.slice(),
        matched: list.length,
        total: list.length,
        mode: "empty",
        reason: "",
        query: query
      };
    }
    var fuzzyTokens = query.bare.slice();
    if (query.fields && query.fields.company) {
      for (var fc = 0; fc < query.fields.company.length; fc++) {
        fuzzyTokens.push(query.fields.company[fc]);
      }
    }
    if (query.excludeFields && query.excludeFields.company) {
      for (var ec = 0; ec < query.excludeFields.company.length; ec++) {
        fuzzyTokens.push(query.excludeFields.company[ec]);
      }
    }
    // Prefer norms from noteCatalog; fall back only when ranking a foreign list.
    var norms = companyNorms.length ? companyNorms : collectCompanyNorms(list);
    var companyFuzzy = fuzzyCompanyMap(fuzzyTokens, norms);
    var andHits = [];
    var orHits = [];
    for (var i = 0; i < list.length; i++) {
      var job = list[i];
      var view = viewFor(job);
      if (!fieldsOk(view, query.fields, companyFuzzy)) continue;
      if (excluded(view, query)) continue;
      if (hitsExcludeField(view, query.excludeFields, companyFuzzy)) continue;
      var score = 0;
      var whys = {};
      var all = true;
      var any = query.bare.length === 0;
      if (query.bare.length === 0) score = 1;
      for (var t = 0; t < query.bare.length; t++) {
        var hit = tokenScore(view, query.bare[t], companyFuzzy);
        if (hit.score > 0) {
          score += hit.score;
          if (hit.why) whys[hit.why] = true;
          any = true;
        } else {
          all = false;
        }
      }
      var row = { job: job, score: score, index: i, whys: whys };
      if (all) andHits.push(row);
      else if (any) orHits.push(row);
    }
    var mode = "and";
    var chosen = andHits;
    if (!query.power && query.bare.length > 1 && andHits.length === 0) {
      chosen = orHits;
      mode = "or";
    }
    chosen.sort(function (a, b) {
      if (b.score !== a.score) return b.score - a.score;
      return a.index - b.index;
    });
    var reason = "";
    if (mode === "or") reason = "Broadened to any word";
    else if (chosen.length) {
      var top = chosen[0].whys;
      if (top.company) reason = "Company match";
      else if (top.title) reason = "Title match";
      else if (top.location) reason = "Location match";
      else if (top.skill) reason = "Skill match";
      else reason = "Matched";
    }
    var ordered = [];
    for (var n = 0; n < chosen.length; n++) ordered.push(chosen[n].job);
    return {
      jobs: ordered,
      matched: ordered.length,
      total: list.length,
      mode: mode,
      reason: reason,
      query: query
    };
  }

  function emptyHint(raw) {
    var text = String(raw || "").trim();
    var shown = text.length > 80 ? text.slice(0, 77) + "…" : text;
    return "No jobs for “" + shown + "” — clear search, drop a word, or widen Filters";
  }

  function emptyHtml(raw) {
    return (
      '<div class="dossier-empty jh-search-empty"><p>' + esc(emptyHint(raw)) + "</p>" +
      '<div class="jh-search-empty-actions">' +
      '<button type="button" id="jh-search-empty-clear">Clear search</button>' +
      '<button type="button" id="jh-search-empty-widen">Widen (drop a word)</button>' +
      '<button type="button" id="jh-search-empty-filters">Open Filters</button>' +
      "</div></div>"
    );
  }

  function dropLastWord(raw) {
    var parts = String(raw || "").trim().split(/\s+/);
    if (!parts.length || !parts[0]) return "";
    parts.pop();
    return parts.join(" ");
  }

  function shouldFocusSearch(event) {
    if (!event) return false;
    if (event.metaKey || event.ctrlKey || event.altKey) return false;
    var key = String(event.key || "");
    if (key !== "/" && key !== "f" && key !== "F") return false;
    var target = event.target;
    if (target && target.closest && target.closest("input, textarea, select, [contenteditable='true']")) {
      return false;
    }
    var tag = target && target.tagName ? String(target.tagName).toUpperCase() : "";
    if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return false;
    return true;
  }

  function cheatsheet() {
    return [
      { label: "company:", insert: "company:" },
      { label: "title:", insert: "title:" },
      { label: "location:", insert: "location:" },
      { label: "jd:", insert: "jd:" },
      { label: "tag:", insert: "tag:" },
      { label: "\"exact phrase\"", insert: '""' },
      { label: "-word", insert: "-" }
    ];
  }

  function formatChipToken(chip) {
    var op = String(chip && chip.op || "");
    var value = String(chip && chip.value || "").trim();
    if (!op || !value) return "";
    return op + ":" + (/\s/.test(value) ? '"' + value.replace(/"/g, "") + '"' : value);
  }

  function composeQuery(freeText, chips) {
    var parts = [];
    var list = Array.isArray(chips) ? chips : committedChips;
    for (var i = 0; i < list.length; i++) {
      var tok = formatChipToken(list[i]);
      if (tok) parts.push(tok);
    }
    var free = String(freeText == null ? "" : freeText).trim();
    if (free) parts.push(free);
    return parts.join(" ");
  }

  function chipKey(chip) {
    return String(chip && chip.op || "") + ":" + String(chip && chip.value || "").toLowerCase();
  }

  function mergeChips(existing, incoming) {
    var out = [];
    var seen = {};
    function push(chip) {
      if (!chip || !chip.op || !chip.value) return;
      var key = chipKey(chip);
      if (seen[key]) return;
      seen[key] = true;
      out.push({
        op: String(chip.op),
        value: String(chip.value).toLowerCase(),
        display: String(chip.display || chip.value)
      });
    }
    var a = Array.isArray(existing) ? existing : [];
    var b = Array.isArray(incoming) ? incoming : [];
    for (var i = 0; i < a.length; i++) push(a[i]);
    for (var j = 0; j < b.length; j++) push(b[j]);
    return out;
  }

  /**
   * Peel completed CHIP_OPS into chips. Incomplete trailing field stays free
   * unless opts.force (Enter / absorb). jd:/id:/negations stay in free text.
   */
  function peelChips(raw, opts) {
    var force = !!(opts && opts.force);
    var text = String(raw || "").slice(0, 500);
    var trailingSpace = /\s$/.test(text);
    var tokens = tokenize(text);
    var chips = [];
    var free = [];
    var i = 0;

    function pushFreeToken(tok) {
      if (!tok) return;
      if (tok.quoted) free.push('"' + tok.text + '"');
      else free.push(tok.text);
    }

    while (i < tokens.length) {
      var parsed = fieldBody(tokens[i]);
      if (parsed && !parsed.neg) {
        var op = ALIAS[String(parsed.key || "").toLowerCase()];
        if (op && CHIP_OPS[op]) {
          var values = [];
          var displays = [];
          function addVal(rawVal) {
            var display = String(rawVal || "").trim();
            if (!display) return;
            var low = display.toLowerCase();
            if (values.indexOf(low) !== -1) return;
            values.push(low);
            displays.push(display);
          }
          var start = i;
          if (parsed.rest) {
            String(parsed.rest).split(",").forEach(function (part) {
              addVal(part.trim());
            });
            i += 1;
          } else {
            // company: Stripe  /  title: "ML Eng" — take one following token only.
            i += 1;
            if (i < tokens.length && !fieldBody(tokens[i])) {
              var t = tokens[i];
              if (!(!t.quoted && t.text.charAt(0) === "-" && t.text.length > 1)) {
                if (t.quoted) addVal(t.text);
                else {
                  String(t.text).split(",").forEach(function (part) {
                    addVal(part.trim());
                  });
                }
                i += 1;
              }
            }
          }
          var isLastGroup = i >= tokens.length;
          var complete = values.length > 0;
          if (complete && (force || trailingSpace || !isLastGroup)) {
            for (var v = 0; v < values.length; v++) {
              chips.push({ op: op, value: values[v], display: displays[v] || values[v] });
            }
            continue;
          }
          for (var r = start; r < i; r++) pushFreeToken(tokens[r]);
          continue;
        }
      }
      pushFreeToken(tokens[i]);
      i += 1;
    }
    return {
      chips: chips,
      free: free.join(" ").replace(/\s+/g, " ").trim()
    };
  }

  function getCommittedChips() {
    return committedChips.slice();
  }

  function setCommittedChips(chips) {
    committedChips = mergeChips([], chips);
    return committedChips.slice();
  }

  function removeCommittedChip(index) {
    var next = committedChips.slice();
    if (index < 0 || index >= next.length) return committedChips.slice();
    next.splice(index, 1);
    committedChips = next;
    return committedChips.slice();
  }

  function chipFromSuggest(item) {
    if (!item) return null;
    var op = KIND_TO_CHIP[item.kind];
    if (!op) return null;
    var display = String(item.label || "").trim();
    if (!display) return null;
    return { op: op, value: display.toLowerCase(), display: display };
  }

  function rememberRecent(list, query) {
    var nextQuery = String(query || "").trim().slice(0, 180);
    var src = Array.isArray(list) ? list : [];
    if (!nextQuery) return src.slice(0, 8);
    var next = [nextQuery];
    for (var i = 0; i < src.length && next.length < 8; i++) {
      if (src[i] && src[i] !== nextQuery) next.push(String(src[i]));
    }
    return next;
  }

  function rebuildCardCache() {
    var next = Object.create(null);
    for (var i = 0; i < catalog.length; i++) {
      var job = catalog[i];
      if (!job) continue;
      var id = job.id != null ? String(job.id) : "";
      if (!id) continue;
      // Keep the job reference so viewFor only hits when portal reuses
      // the same catalog row object (avoids id collisions in tests/fixtures).
      next[id] = { job: job, view: card(job) };
    }
    cardCache = next;
  }

  function viewFor(job) {
    if (job && job.id != null) {
      var cached = cardCache[String(job.id)];
      if (cached && cached.job === job) return cached.view;
    }
    return card(job);
  }

  function bumpFacet(map, order, display) {
    var label = String(display || "").trim();
    var key = norm(label);
    if (!key) return;
    if (!map[key]) {
      map[key] = { label: label, key: key, count: 0 };
      order.push(key);
    }
    map[key].count += 1;
  }

  function facetList(map, order, limit) {
    var out = order.map(function (key) { return map[key]; });
    out.sort(function (a, b) {
      if (b.count !== a.count) return b.count - a.count;
      return a.label.localeCompare(b.label);
    });
    return limit ? out.slice(0, limit) : out;
  }

  function rebuildIndex() {
    var companies = {};
    var titles = {};
    var locations = {};
    var skills = {};
    var phrases = {};
    var companyOrder = [];
    var titleOrder = [];
    var locationOrder = [];
    var skillOrder = [];
    for (var i = 0; i < catalog.length; i++) {
      var job = catalog[i] || {};
      bumpFacet(companies, companyOrder, job.company);
      bumpFacet(titles, titleOrder, job.title);
      bumpFacet(locations, locationOrder, job.location);
      var tags = Array.isArray(job.skill_tags) ? job.skill_tags : (Array.isArray(job.tags) ? job.tags : []);
      for (var t = 0; t < tags.length; t++) bumpFacet(skills, skillOrder, tags[t]);
      var title = norm(job.title);
      var words = title ? title.split(" ") : [];
      for (var w = 0; w < words.length - 1 && w < 6; w++) {
        var phrase = words[w] + " " + words[w + 1];
        if (phrase.length < 5) continue;
        phrases[phrase] = (phrases[phrase] || 0) + 1;
      }
    }
    companyNorms = companyOrder.slice();
    companyIndex = facetList(companies, companyOrder);
    titleIndex = facetList(titles, titleOrder, 400);
    locationIndex = facetList(locations, locationOrder, 120);
    skillIndex = facetList(skills, skillOrder, 120);
    phraseIndex = [];
    for (var phraseKey in phrases) {
      if (phrases[phraseKey] >= 2) phraseIndex.push({ label: phraseKey, key: phraseKey, count: phrases[phraseKey] });
    }
    phraseIndex.sort(function (a, b) { return b.count - a.count; });
    phraseIndex = phraseIndex.slice(0, 80);
    rebuildCardCache();
    indexBuilds += 1;
  }

  function noteCatalog(jobs) {
    var next = Array.isArray(jobs) ? jobs : [];
    var first = next[0] && next[0].id;
    var last = next.length && next[next.length - 1] && next[next.length - 1].id;
    var key = next.length + ":" + first + ":" + last;
    catalog = next;
    if (key === indexKey) return false;
    indexKey = key;
    rebuildIndex();
    return true;
  }

  function indexStats() {
    var cards = 0;
    for (var id in cardCache) {
      if (Object.prototype.hasOwnProperty.call(cardCache, id)) cards += 1;
    }
    return {
      key: indexKey,
      builds: indexBuilds,
      companies: companyIndex.length,
      titles: titleIndex.length,
      locations: locationIndex.length,
      skills: skillIndex.length,
      cards: cards,
      stamp: STAMP
    };
  }

  function currentToken(raw) {
    var text = String(raw || "");
    if (!text || /\s$/.test(text)) return "";
    var parts = text.split(/\s+/);
    return parts[parts.length - 1] || "";
  }

  function quoteIfNeeded(label) {
    var text = String(label || "").trim();
    if (!text) return "";
    return text.indexOf(" ") === -1 ? text : '"' + text + '"';
  }

  /** Escape label and wrap the first case-insensitive needle hit in <mark>. */
  function highlightMatch(label, needle) {
    var text = String(label == null ? "" : label);
    var raw = String(needle || "").trim();
    if (!text) return "";
    if (!raw) return esc(text);
    var lower = text.toLowerCase();
    var want = raw.toLowerCase();
    var at = lower.indexOf(want);
    if (at < 0) {
      var foldedNeedle = norm(raw);
      var foldedHay = norm(text);
      if (foldedNeedle && foldedHay.indexOf(foldedNeedle) !== -1) {
        // Fall back to whole-label escape when only folded form matches.
        return esc(text);
      }
      return esc(text);
    }
    return (
      esc(text.slice(0, at)) +
      "<mark>" + esc(text.slice(at, at + raw.length)) + "</mark>" +
      esc(text.slice(at + raw.length))
    );
  }

  function matchScore(key, folded) {
    if (!key || !folded) return 0;
    if (key === folded) return 100;
    if (key.indexOf(folded) === 0) return 90;
    if (key.indexOf(folded) !== -1) return 60;
    return 0;
  }

  function suggest(raw, recents) {
    var text = String(raw || "").slice(0, 500);
    var trimmed = text.trim();
    var token = currentToken(text);
    var folded = norm(trimmed);
    var tokenFolded = norm(token).replace(/:$/, "");
    var recentList = Array.isArray(recents) ? recents : [];
    var scored = [];
    var seen = {};

    function push(item) {
      var id = item.kind + ":" + String(item.label || "").toLowerCase();
      if (seen[id]) return;
      seen[id] = true;
      scored.push(item);
    }

    if (!trimmed) {
      for (var r = 0; r < recentList.length && scored.length < SUGGEST_LIMIT; r++) {
        push({
          kind: "recent",
          label: String(recentList[r]),
          insert: String(recentList[r]),
          score: 1000 - r,
          replaceAll: true
        });
      }
      return scored;
    }

    // Operator chip assist only while the last token looks like a field prefix.
    if (token && token.indexOf(":") === -1 && token.charAt(0) !== "-" && tokenFolded.length >= 1 && tokenFolded.length <= 8) {
      for (var o = 0; o < OPS.length; o++) {
        if (OPS[o].indexOf(tokenFolded) === 0 && tokenFolded.length < OPS[o].length) {
          push({ kind: "operator", label: OPS[o], insert: OPS[o], score: 40, replaceAll: false });
        }
      }
    }

    var needle = folded || tokenFolded;
    if (!needle) return scored.slice(0, SUGGEST_LIMIT);

    function considerFacet(list, kind, prefixScore, containsScore, insertFn) {
      var rows = Array.isArray(list) ? list : [];
      for (var i = 0; i < rows.length; i++) {
        var row = rows[i];
        var key = row.key || norm(row.label);
        var hit = matchScore(key, needle);
        if (!hit) continue;
        var score = hit >= 90 ? prefixScore : containsScore;
        score += Math.min(20, row.count || 0);
        push({
          kind: kind,
          label: row.label,
          insert: insertFn(row.label),
          score: score,
          replaceAll: true,
          count: row.count || 0
        });
      }
    }

    considerFacet(companyIndex, "company", 100, 70, quoteIfNeeded);
    considerFacet(titleIndex, "title", 95, 65, quoteIfNeeded);
    considerFacet(phraseIndex, "role", 88, 55, function (label) { return '"' + label + '"'; });
    considerFacet(locationIndex, "location", 80, 50, function (label) { return label; });
    considerFacet(skillIndex, "skill", 75, 45, function (label) { return label; });

    if (needle.length >= 4) {
      for (var f = 0; f < companyIndex.length; f++) {
        var fuzzyCo = companyIndex[f];
        if (editDistanceAtMost1(needle, fuzzyCo.key || norm(fuzzyCo.label))) {
          push({
            kind: "company",
            label: fuzzyCo.label,
            insert: quoteIfNeeded(fuzzyCo.label),
            score: 72,
            replaceAll: true,
            count: fuzzyCo.count || 0
          });
        }
      }
    }

    for (var q = 0; q < recentList.length; q++) {
      var recent = String(recentList[q] || "");
      var recentKey = norm(recent);
      var recentHit = matchScore(recentKey, needle);
      if (!recentHit && recentKey.indexOf(needle) === -1) continue;
      push({
        kind: "recent",
        label: recent,
        insert: recent,
        score: 35 + (recentHit >= 90 ? 10 : 0),
        replaceAll: true
      });
    }

    scored.sort(function (a, b) {
      if (b.score !== a.score) return b.score - a.score;
      return String(a.label).localeCompare(String(b.label));
    });
    return scored.slice(0, SUGGEST_LIMIT);
  }

  function readRecents() {
    try {
      var raw = rootStorage().getItem(RECENT_KEY);
      var parsed = raw ? JSON.parse(raw) : [];
      return Array.isArray(parsed) ? parsed.slice(0, 8) : [];
    } catch (err) {
      return [];
    }
  }

  function rootStorage() {
    try {
      if (typeof localStorage !== "undefined") return localStorage;
    } catch (err) { /* private mode */ }
    return { getItem: function () { return null; }, setItem: function () {} };
  }

  function writeRecents(list) {
    try { rootStorage().setItem(RECENT_KEY, JSON.stringify(list.slice(0, 8))); } catch (err) { /* ignore */ }
  }

  function saveRecent(query) {
    writeRecents(rememberRecent(readRecents(), query));
  }

  function publish(stats) {
    lastStats = stats || lastStats;
    if (typeof document === "undefined") return;
    var count = document.getElementById("jh-search-count");
    var reason = document.getElementById("jh-search-reason");
    var query = String((stats && stats.query) || "").trim();
    if (count) {
      if (!query) {
        count.hidden = true;
      } else {
        var text = String(stats.matched) + " of " + String(stats.total);
        if (count.textContent !== text) count.textContent = text;
        count.hidden = false;
      }
    }
    if (reason) {
      var line = "";
      if (query && stats && stats.mode === "or") line = "Broadened to any word";
      else if (query && stats && stats.reason) line = stats.reason;
      if (reason.textContent !== line) reason.textContent = line;
    }
  }

  function markPending(on) {
    if (typeof document === "undefined") return;
    if (pendingTimer) clearTimeout(pendingTimer);
    pendingTimer = null;
    var bar = document.getElementById("jh-findbar");
    if (!bar) return;
    if (!on) {
      bar.classList.remove("is-pending");
      return;
    }
    pendingTimer = setTimeout(function () {
      pendingTimer = null;
      var live = document.getElementById("jh-findbar");
      if (live) live.classList.add("is-pending");
    }, 120);
  }

  function boot() {
    if (typeof document === "undefined") return;
    var pane = document.getElementById("queue-pane");
    var input = document.getElementById("search");
    if (!pane || !input || document.getElementById("jh-findbar")) return;
    document.body.classList.add("jh-list-search");

    var bar = document.createElement("div");
    bar.id = "jh-findbar";
    bar.className = "jh-findbar";
    var searchWrap = pane.querySelector(".list-search");
    var toggle = document.getElementById("filters-toggle");
    /* Map/globe stays in header (#mission-stats), left of OPEN — never duplicate it here. */
    var mapBtn = document.getElementById("map-toggle");
    if (mapBtn && mapBtn.closest && mapBtn.closest("#jh-findbar, #queue-pane, .list-filters-toolbar")) {
      var mission = document.getElementById("mission-stats");
      if (mission) mission.insertBefore(mapBtn, mission.firstChild);
    }
    if (searchWrap) bar.appendChild(searchWrap);
    if (toggle) bar.appendChild(toggle);
    pane.insertBefore(bar, pane.firstChild);

    input.placeholder = "Search titles, companies, skills…";
    input.setAttribute("aria-autocomplete", "list");
    input.setAttribute("aria-controls", "jh-search-suggest");
    input.setAttribute("aria-expanded", "false");
    input.setAttribute("aria-keyshortcuts", "/");
    input.spellcheck = false;

    var field = document.createElement("div");
    field.className = "jh-search-field";
    var chipsEl = document.createElement("div");
    chipsEl.id = "jh-op-chips";
    chipsEl.className = "jh-op-chips";
    chipsEl.hidden = true;
    if (searchWrap) {
      searchWrap.insertBefore(field, input);
      field.appendChild(chipsEl);
      field.appendChild(input);
    }

    var clear = document.createElement("button");
    clear.type = "button";
    clear.id = "jh-search-clear";
    clear.className = "jh-search-clear";
    clear.setAttribute("aria-label", "Clear search");
    clear.textContent = "×";
    clear.hidden = !input.value;
    field.appendChild(clear);

    var meta = document.createElement("div");
    meta.className = "jh-search-meta";
    meta.innerHTML = '<span id="jh-search-count" class="jh-search-count" hidden></span><span id="jh-search-reason" class="jh-search-reason"></span>';
    bar.appendChild(meta);

    var sheet = document.createElement("div");
    sheet.id = "jh-search-help";
    sheet.className = "jh-search-help";
    sheet.hidden = true;
    var chips = cheatsheet();
    var chipHtml = "";
    for (var c = 0; c < chips.length; c++) {
      chipHtml += '<button type="button" class="jh-search-chip" data-insert="' + esc(chips[c].insert) + '">' + esc(chips[c].label) + "</button>";
    }
    sheet.innerHTML = chipHtml;
    if (searchWrap) searchWrap.appendChild(sheet);

    var list = document.createElement("div");
    list.id = "jh-search-suggest";
    list.className = "jh-search-suggest";
    list.setAttribute("role", "listbox");
    list.hidden = true;
    if (searchWrap) searchWrap.appendChild(list);

    var link = document.getElementById("jh-list-search-css");
    if (!link) {
      link = document.createElement("link");
      link.id = "jh-list-search-css";
      link.rel = "stylesheet";
      link.href = "/list_search.css?v=" + STAMP;
      document.head.appendChild(link);
    } else if (link.href && link.href.indexOf(STAMP) === -1) {
      link.href = "/list_search.css?v=" + STAMP;
    }

    var suggestTimer = null;
    var lastSuggestItems = [];

    function currentQuery() {
      return composeQuery(input.value, committedChips);
    }

    function suggestions() {
      lastSuggestItems = suggest(input.value, readRecents());
      return lastSuggestItems;
    }

    function hideSuggest() {
      activeSuggest = -1;
      list.hidden = true;
      list.innerHTML = "";
      list.classList.remove("is-open");
      searchWrap && searchWrap.classList.remove("has-suggest");
      input.setAttribute("aria-expanded", "false");
    }

    function hideHelp() {
      sheet.hidden = true;
    }

    function hideChrome() {
      hideSuggest();
      hideHelp();
    }

    function paintOpChips() {
      if (!committedChips.length) {
        chipsEl.hidden = true;
        chipsEl.innerHTML = "";
        searchWrap && searchWrap.classList.remove("has-op-chips");
        return;
      }
      var html = "";
      for (var i = 0; i < committedChips.length; i++) {
        var chip = committedChips[i];
        var label = chip.op + ":" + (chip.display || chip.value);
        html += '<span class="jh-op-chip" data-i="' + i + '">' +
          '<span class="jh-op-chip-label">' + esc(label) + "</span>" +
          '<button type="button" class="jh-op-chip-x" data-i="' + i + '" aria-label="Remove ' + esc(label) + '">×</button>' +
          "</span>";
      }
      chipsEl.innerHTML = html;
      chipsEl.hidden = false;
      if (searchWrap) searchWrap.classList.add("has-op-chips");
    }

    function syncTitle() {
      var full = currentQuery();
      if (!full) {
        input.removeAttribute("title");
        return;
      }
      var clipped = input.scrollWidth > input.clientWidth + 1;
      if (clipped || committedChips.length) input.setAttribute("title", full);
      else input.removeAttribute("title");
    }

    function syncClear() {
      clear.hidden = !(String(input.value || "") || committedChips.length);
      syncTitle();
    }

    function emitQuery(flushNow) {
      syncClear();
      paintOpChips();
      input.dispatchEvent(new Event("input", { bubbles: true }));
      if (flushNow && window.__jhSearchFlush) window.__jhSearchFlush();
    }

    function commitPeel(force) {
      var peeled = peelChips(input.value, { force: !!force });
      if (!peeled.chips.length) {
        syncClear();
        return false;
      }
      committedChips = mergeChips(committedChips, peeled.chips);
      if (String(input.value || "").trim() !== peeled.free) input.value = peeled.free;
      paintOpChips();
      syncClear();
      return true;
    }

    function absorbRaw(raw, flushNow) {
      var peeled = peelChips(raw, { force: true });
      committedChips = mergeChips(committedChips, peeled.chips);
      input.value = peeled.free;
      paintOpChips();
      emitQuery(!!flushNow);
    }

    function paintSuggest() {
      var items = suggestions();
      var emptyQuery = !String(input.value || "").trim() && !committedChips.length;
      // Operator cheatsheet only when idle/empty — typeahead owns the dropdown while typing.
      sheet.hidden = !(emptyQuery && document.activeElement === input);
      if (!items.length || document.activeElement !== input) {
        hideSuggest();
        return;
      }
      if (activeSuggest >= items.length) activeSuggest = items.length - 1;
      var needle = String(input.value || "").trim();
      var html = '<div class="jh-search-suggest-head">Suggestions</div>';
      for (var i = 0; i < items.length; i++) {
        var item = items[i];
        var metaN = item.count ? '<span class="jh-search-meta-count">' + esc(String(item.count)) + "</span>" : "";
        html += '<button type="button" role="option" class="jh-search-option' + (i === activeSuggest ? " is-active" : "") + '" data-i="' + i + '">' +
          '<span class="jh-search-kind">' + esc(item.kind) + "</span>" +
          '<span class="jh-search-label">' + highlightMatch(item.label, needle) + "</span>" +
          metaN +
          "</button>";
      }
      list.innerHTML = html;
      list.hidden = false;
      list.classList.add("is-open");
      if (searchWrap) searchWrap.classList.add("has-suggest");
      input.setAttribute("aria-expanded", "true");
    }

    function scheduleSuggest() {
      if (suggestTimer) clearTimeout(suggestTimer);
      suggestTimer = setTimeout(function () {
        suggestTimer = null;
        paintSuggest();
      }, SUGGEST_DEBOUNCE_MS);
    }

    function applyInsert(item) {
      if (!item) return;
      var asChip = chipFromSuggest(item);
      if (asChip && item.replaceAll !== false) {
        committedChips = mergeChips(committedChips, [asChip]);
        input.value = "";
        paintOpChips();
        emitQuery(true);
        hideSuggest();
        input.focus();
        return;
      }
      if (item.kind === "recent" && item.replaceAll) {
        committedChips = [];
        absorbRaw(item.insert || item.label || "", true);
        hideSuggest();
        input.focus();
        return;
      }
      var insert = item.insert;
      var current = String(input.value || "");
      var next = insert;
      if (item.replaceAll === false) {
        var prefix = current.replace(/\S+$/, "");
        next = prefix + insert;
      }
      input.value = next;
      commitPeel(/\s$/.test(next));
      emitQuery(true);
      hideSuggest();
      input.focus();
    }

    function ensureCatalogThenSuggest() {
      var go = typeof window.__jhEnsureCatalog === "function"
        ? window.__jhEnsureCatalog("search-focus")
        : Promise.resolve();
      Promise.resolve(go).then(function () {
        paintSuggest();
      }).catch(function () {
        paintSuggest();
      });
    }

    window.__jhSuggestRefresh = function () {
      if (document.activeElement === input) paintSuggest();
    };
    window.__jhSearchQuery = currentQuery;
    window.__jhSearchSetQuery = function (raw) {
      committedChips = [];
      absorbRaw(raw || "", false);
    };

    input.addEventListener("input", function () {
      if (/\s$/.test(String(input.value || ""))) commitPeel(false);
      syncClear();
      activeSuggest = -1;
      scheduleSuggest();
    });
    input.addEventListener("focus", function () {
      ensureCatalogThenSuggest();
    });
    input.addEventListener("blur", function () {
      setTimeout(function () {
        if (document.activeElement === input) return;
        hideChrome();
      }, 140);
    });
    clear.addEventListener("click", function () {
      input.value = "";
      committedChips = [];
      paintOpChips();
      emitQuery(true);
      hideSuggest();
      input.focus();
    });
    chipsEl.addEventListener("click", function (event) {
      var btn = event.target.closest && event.target.closest(".jh-op-chip-x");
      if (!btn) return;
      event.preventDefault();
      removeCommittedChip(Number(btn.getAttribute("data-i")));
      paintOpChips();
      emitQuery(true);
      input.focus();
    });
    sheet.addEventListener("mousedown", function (event) {
      var btn = event.target.closest && event.target.closest(".jh-search-chip");
      if (!btn) return;
      event.preventDefault();
      var insert = btn.getAttribute("data-insert") || "";
      var current = String(input.value || "");
      var glue = current && !/\s$/.test(current) ? " " : "";
      if (insert === '""') {
        input.value = current + glue + '""';
        var pos = input.value.length - 1;
        input.focus();
        if (input.setSelectionRange) input.setSelectionRange(pos, pos);
      } else {
        input.value = current + glue + insert;
        input.focus();
      }
      input.dispatchEvent(new Event("input", { bubbles: true }));
      scheduleSuggest();
    });
    list.addEventListener("mousedown", function (event) {
      var btn = event.target.closest && event.target.closest(".jh-search-option");
      if (!btn) return;
      event.preventDefault();
      var items = lastSuggestItems.length ? lastSuggestItems : suggestions();
      var item = items[Number(btn.getAttribute("data-i"))];
      if (!item) return;
      saveRecent(item.kind === "recent" ? item.label : item.insert);
      applyInsert(item);
    });
    input.addEventListener("keydown", function (event) {
      if (event.isComposing) return;
      var items = list.hidden ? [] : (lastSuggestItems.length ? lastSuggestItems : suggestions());
      if (event.key === "ArrowDown" && items.length) {
        event.preventDefault();
        activeSuggest = Math.min(items.length - 1, activeSuggest + 1);
        paintSuggest();
        return;
      }
      if (event.key === "ArrowUp" && items.length) {
        event.preventDefault();
        activeSuggest = Math.max(0, activeSuggest - 1);
        paintSuggest();
        return;
      }
      if (event.key === "Enter") {
        event.preventDefault();
        if (activeSuggest >= 0 && items[activeSuggest]) {
          var picked = items[activeSuggest];
          saveRecent(picked.kind === "recent" ? picked.label : picked.insert);
          applyInsert(picked);
          return;
        }
        commitPeel(true);
        saveRecent(currentQuery());
        emitQuery(true);
        hideSuggest();
        return;
      }
      if (event.key === " " || event.code === "Space") {
        // Peel after the space lands (input event); keep default.
        return;
      }
      if (event.key === "?" && !event.metaKey && !event.ctrlKey && !event.altKey) {
        event.preventDefault();
        sheet.hidden = false;
      }
      if (event.key === "Escape") {
        if (!list.hidden || !sheet.hidden) {
          event.preventDefault();
          event.stopPropagation();
          hideChrome();
          return;
        }
        if (String(input.value || "") || committedChips.length) {
          event.preventDefault();
          event.stopPropagation();
          clear.click();
          return;
        }
        input.blur();
        setDrawer(false);
      }
    });

    document.addEventListener("keydown", function (event) {
      if (!shouldFocusSearch(event)) return;
      var box = document.getElementById("search");
      if (!box) return;
      event.preventDefault();
      box.focus();
      if (box.select) box.select();
    }, true);

    document.addEventListener("click", function (event) {
      if (event.target.closest && event.target.closest("#jh-findbar")) return;
      hideChrome();
      if (event.target.id === "jh-search-empty-clear") {
        clear.click();
      } else if (event.target.id === "jh-search-empty-widen") {
        input.value = dropLastWord(input.value);
        input.dispatchEvent(new Event("input", { bubbles: true }));
        if (window.__jhSearchFlush) window.__jhSearchFlush();
        input.focus();
      } else if (event.target.id === "jh-search-empty-filters") {
        setDrawer(true);
      }
    });

    wireDrawer();
    placeDrawer();
    window.addEventListener("resize", function () {
      placeDrawer();
      syncTitle();
    });
    if (String(input.value || "").trim()) {
      absorbRaw(input.value, false);
    } else {
      paintOpChips();
      syncClear();
    }
    publish(lastStats);
  }

  function placeDrawer() {
    var header = document.querySelector(".ops-header");
    var height = header ? Math.round(header.getBoundingClientRect().height) : 0;
    document.documentElement.style.setProperty("--jh-drawer-top", height + "px");
  }

  function setDrawer(open) {
    wantDrawer = !!open;
    var filters = document.getElementById("list-filters");
    var toggle = document.getElementById("filters-toggle");
    if (filters) filters.classList.toggle("open", wantDrawer);
    if (toggle) toggle.setAttribute("aria-expanded", wantDrawer ? "true" : "false");
    document.body.classList.toggle("jh-filter-drawer", wantDrawer);
  }

  function wireDrawer() {
    var filters = document.getElementById("list-filters");
    var toggle = document.getElementById("filters-toggle");
    if (!filters || !toggle || toggle.getAttribute("data-jh-drawer") === "1") return;
    toggle.setAttribute("data-jh-drawer", "1");
    toggle.addEventListener("click", function (event) {
      event.preventDefault();
      event.stopPropagation();
      event.stopImmediatePropagation();
      setDrawer(!wantDrawer);
    }, true);
    document.addEventListener("click", function (event) {
      if (!wantDrawer) return;
      if (filters.contains(event.target) || toggle.contains(event.target)) return;
      if (event.target.closest && event.target.closest("#jh-search-empty-filters")) return;
      setDrawer(false);
    });
    document.addEventListener("keydown", function (event) {
      if (event.key === "Escape") setDrawer(false);
    });
    new MutationObserver(function () {
      var open = filters.classList.contains("open");
      if (open !== wantDrawer) filters.classList.toggle("open", wantDrawer);
    }).observe(filters, { attributes: true, attributeFilter: ["class"] });
    var backdrop = document.getElementById("filters-mobile-backdrop");
    if (backdrop) {
      backdrop.addEventListener("click", function () { setDrawer(false); }, true);
    }
  }

  return {
    interpret: interpret,
    rank: rank,
    emptyHint: emptyHint,
    emptyHtml: emptyHtml,
    dropLastWord: dropLastWord,
    shouldFocusSearch: shouldFocusSearch,
    cheatsheet: cheatsheet,
    rememberRecent: rememberRecent,
    noteCatalog: noteCatalog,
    indexStats: indexStats,
    suggest: suggest,
    highlightMatch: highlightMatch,
    publish: publish,
    markPending: markPending,
    boot: boot,
    foldVariants: foldVariants,
    editDistanceAtMost1: editDistanceAtMost1,
    peelChips: peelChips,
    composeQuery: composeQuery,
    formatChipToken: formatChipToken,
    mergeChips: mergeChips,
    chipFromSuggest: chipFromSuggest,
    getCommittedChips: getCommittedChips,
    setCommittedChips: setCommittedChips,
    removeCommittedChip: removeCommittedChip,
    stamp: STAMP,
    findbarStamp: FINDBAR_STAMP,
    suggestDebounceMs: SUGGEST_DEBOUNCE_MS,
    /** Portal cannot call owner /api/jobs/search; jd: is card text only. */
    jdSearchBlocked: true
  };
});
