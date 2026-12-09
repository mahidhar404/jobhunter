"use strict";

const assert = require("assert");
const ux = require("./static/portal_extras.js");

assert.deepStrictEqual(
  ux.matchReasons({ region: "us", min_yoe: 3, salary_min: 160000, skill_tags: ["Python"] }, {}),
  []
);
const reasons = ux.matchReasons(
  { region: "us", min_yoe: 3, salary_min: 160000, skill_tags: ["Python"] },
  { region: "us", yoe: "le5", salary: "ge150", query: "python company:Acme" }
);
assert.strictEqual(reasons[0], "US");
assert.ok(reasons[1].indexOf("3 YOE") >= 0);
assert.ok(reasons.join(" ").indexOf("98") < 0);
assert.deepStrictEqual(ux.skillOverlap({ skill_tags: [] }, "python"), []);
assert.strictEqual(ux.duplicateLabel({ source: "LinkedIn", apply_url: "https://www.indeed.com/view" }), "");
assert.strictEqual(ux.duplicateLabel({ source_names: ["LinkedIn", "Indeed"] }), "Also on Indeed");
assert.strictEqual(ux.jdQuality("word ".repeat(200)).quality, "wall");
assert.deepStrictEqual(
  ux.jdQuality("Requirements\n- Python\n- SQL\n- Spark\n- Airflow\nBenefits\n- Health\n", { hasNote: true }).labels,
  ["Has note", "Structured"]
);
assert.deepStrictEqual(ux.jdQuality("", { has_description: false }).labels, ["No JD"]);
assert.deepStrictEqual(ux.jdQuality("", { jd_incomplete: true }).labels, ["Incomplete JD"]);
assert.strictEqual(typeof ux.listMetaHasIncomplete, "function");
assert.strictEqual(typeof ux.quietListBits, "function");
assert.strictEqual(ux.paintHideControl, undefined, "rows have no Hide control");
assert.strictEqual(typeof ux.compactMetaLine, "function");
assert.strictEqual(typeof ux.countClippedMetaTags, "function");
{
  const bits = ux.quietListBits(
    { id: "dup", company: "Arminus", jd_incomplete: true, has_description: false },
    {},
    { querySelector: (sel) => (sel.indexOf("incomplete-jd") >= 0 ? {} : null) },
    {},
    {}
  );
  assert.ok(bits.every((b) => b !== "Incomplete JD" && b !== "No JD"), "list skips Incomplete JD when meta already has it");
}
const catalog = [];
for (let i = 0; i < 8; i++) {
  catalog.push({
    id: String(i),
    company: i < 3 ? "Acme" : "Other",
    skill_tags: i >= 3 ? ["python"] : [],
    title: "Role " + i,
  });
}
const similar = ux.similarJobs({ id: "0", company: "Acme", skill_tags: ["python"], title: "Role 0" }, catalog);
assert.ok(similar.length > 0 && similar.length <= ux.SIMILAR_CAP);
assert.deepStrictEqual(ux.similarJobs({ id: "z", company: "", skill_tags: [], title: "x" }, catalog), []);
assert.strictEqual(ux.adjustmentPlan({ shown: 0, pool: 12, active: ["salary"], drops: { salary: 9 } }).mode, "widen");
assert.strictEqual(ux.adjustmentPlan({ shown: 40, pool: 40, active: ["yoe"] }).mode, "none");
assert.strictEqual(ux.adjustmentPlan({ shown: 0, pool: 0, active: [] }).mode, "none");
assert.strictEqual(ux.hiddenByFilters(10, 3), 7, "filters hide pool minus shown; nothing is user-hidden");
assert.strictEqual(ux.hiddenByFilters(1, 4), 0);
assert.strictEqual(ux.jobListed, undefined);
{
  // The hide feature is gone: no Hide control, no Show hidden / Hide opened, no hide writes.
  const src = require("fs").readFileSync(require("path").join(__dirname, "static", "portal_extras.js"), "utf8");
  for (const gone of ["ux-show-hidden", "ux-hide-seen", 'data-ux="hide"', "ux-hide", "/api/u/extras/hidden",
    "/api/u/extras/prefs", "show_hidden", "hide_seen", "hidesJob", "noteSeen"]) {
    assert.ok(src.indexOf(gone) < 0, "portal_extras.js no longer has " + gone);
  }
  const css = require("fs").readFileSync(require("path").join(__dirname, "static", "portal_extras.css"), "utf8");
  assert.ok(css.indexOf(".ux-hide") < 0, "no Hide control CSS");
  const portalSrc = require("fs").readFileSync(require("path").join(__dirname, "static", "portal.js"), "utf8");
  assert.ok(!/hidesJob|noteSeen|hiddenUser|hiddenByQueue/.test(portalSrc), "portal.js keeps no hidden-job path");
  assert.ok(!/class="ttl" title=/.test(portalSrc), "list titles use the shared tooltip, not a native title");
  assert.ok(/data-live="dismiss" aria-label="Dismiss"/.test(portalSrc), "live chip has a Dismiss ×");
  const drawer = require("fs").readFileSync(require("path").join(__dirname, "static", "filter_drawer.js"), "utf8");
  assert.ok(!/Jobs you hid|stay hidden/.test(drawer), "Clear all tip no longer mentions hidden jobs");
}
assert.strictEqual(ux.isStale(null, Date.now()), false);
assert.strictEqual(ux.isNew(1000, null), false);
assert.strictEqual(ux.isNew(2000, 1000), true);
assert.deepStrictEqual(ux.sanitizeShareFilters({ email: "a@b.c", query: "pat@example.test", salary: "ge150" }), {
  salary: "ge150",
});
const csv = ux.jobsCsv([{ id: "1", title: "=cmd", company: "Acme", apply_url: "" }]);
assert.ok(csv.indexOf("email") < 0);
assert.ok(csv.indexOf("'=cmd") >= 0);
assert.strictEqual(ux.typingTarget({ tagName: "INPUT" }), true);
assert.strictEqual(ux.typingTarget({ tagName: "DIV" }), false);
assert.strictEqual(ux.followBadge("Acme", true, 0), "");
assert.strictEqual(ux.followBadge("Acme", true, 2), "2 open");
const help = ux.shortcutText();
assert.ok(help.indexOf("j / k — Next or previous job") >= 0);
assert.ok(help.indexOf("m — Map") >= 0);
assert.ok(help.indexOf("JH_GLOBE_ROUTE") < 0);
assert.ok(help.indexOf("data-globe-href") < 0);
assert.ok(help.indexOf("JobsMap") < 0);
const empty = ux.emptyHtml({ queueLabel: "Open" });
assert.ok(empty.indexOf("Widen") >= 0);
assert.ok(empty.indexOf("bar above") < 0);
const detail = ux.detailHtml(
  { id: "job-1", company: "Acme", title: "Role", skill_tags: [] },
  { catalog: [], filters: {}, query: "" },
  { signedIn: true }
);
const filesAt = detail.indexOf("Files for this role");
const notesAt = detail.indexOf("Your notes");
assert.ok(filesAt >= 0 && notesAt > filesAt);
assert.ok(detail.indexOf('data-ux="files-focus"') >= 0);
assert.ok(detail.indexOf('id="ux-files"') >= 0);

/* Nested Filters chrome: .filters-popover-actions is inside .list-filter-extra,
 * so ensureBar must insert relative to the anchor's parent — not #filters-popover. */
{
  const fs = require("fs");
  const path = require("path");
  const src = fs.readFileSync(path.join(__dirname, "static", "portal_extras.js"), "utf8");
  assert.ok(
    src.indexOf('class="ux-banner-fresh"') >= 0 &&
      src.indexOf(" since last visit") >= 0 &&
      src.indexOf('on ? "Show all" : "Show"') >= 0 &&
      src.indexOf('class="ux-banner-x"') >= 0 &&
      src.indexOf('data-ux="dismiss-banner"') >= 0 &&
      src.indexOf("Show these") < 0 &&
      src.indexOf(">Dismiss</") < 0,
    "paintBanner must be one line: green N new + since last visit + Show (+ ×), not Show these/Dismiss"
  );
  const css = fs.readFileSync(path.join(__dirname, "static", "portal_extras.css"), "utf8");
  assert.ok(
    css.indexOf("flex-wrap: nowrap") >= 0 &&
      css.indexOf(".ux-banner-fresh") >= 0 &&
      /#ux-banner[\s\S]*display:\s*flex/.test(css),
    "#ux-banner must be a nowrap flex row with green .ux-banner-fresh"
  );
  const xRules = css.match(/\.ux-banner \.ux-banner-x[^{]*\{[^}]*\}/g) || [];
  assert.ok(
    xRules.length >= 3 &&
      xRules.every((r) => r.indexOf("outline: 2px") < 0 && r.indexOf("var(--hover") < 0 && r.indexOf("var(--blue") < 0) &&
      xRules.some((r) => /:hover,\s*\.ux-banner \.ux-banner-x:focus-visible \{[^}]*color:\s*var\(--red/.test(r)),
    "pill × is a plain cross: no ring/background in any state, red on hover and :focus-visible"
  );
  assert.ok(
    /#ux-banner-slot > #ux-banner \.ux-btn:focus-visible \{[^}]*outline:\s*none;[^}]*box-shadow:\s*inset/.test(css) &&
      /#ux-banner-slot > #ux-banner \.ux-btn:active \{[^}]*outline:\s*none;\s*box-shadow:\s*none/.test(css),
    "pill Show draws nothing outside itself: no outline in any state, inset ring for keyboard focus"
  );
  {
    const pc = fs.readFileSync(path.join(__dirname, "static", "portal.css"), "utf8");
    assert.ok(
      /\.live-chip-btn:focus-visible \{[^}]*outline:\s*none;[^}]*box-shadow:\s*inset/.test(pc) &&
        /\.live-chip-btn:active \{[^}]*outline:\s*none;\s*box-shadow:\s*none/.test(pc) &&
        !/\.live-chip-btn[^{]*\{[^}]*outline:\s*2px/.test(pc),
      "live chip Show: no outline in any state, inset ring for keyboard focus"
    );
    const xr = pc.match(/\.live-chip-x[^{]*\{[^}]*\}/g) || [];
    assert.ok(
      xr.length >= 3 &&
        xr.every((r) => r.indexOf("var(--hover") < 0 && r.indexOf("var(--blue") < 0 && !/outline:\s*\d/.test(r)) &&
        xr.some((r) => /:focus-visible \{[^}]*color:\s*var\(--red/.test(r)),
      "live chip × matches the notice ×: plain, red on hover/focus, no ring or fill"
    );
    assert.ok(/\.jh-ttl-tip \{[^}]*position:\s*fixed[^}]*max-width:\s*min\(420px/.test(pc), "title tooltip is fixed, ~420px wide");
    // Show text turns the "N new" green on hover / keyboard focus; colour only.
    const liveGreen = (pc.match(/\.live-chip-btn\[data-live="show"\]:hover,\s*#portal-app \.live-chip-btn\[data-live="show"\]:focus-visible \{([^}]*)\}/) || [])[1] || "";
    assert.ok(/^\s*color:\s*var\(--green[^;]*;\s*$/.test(liveGreen), "live chip Show: hover/focus-visible sets only color: var(--green)");
    assert.ok(/\.live-chip-btn\[data-live="show"\] \{\s*transition:\s*color 120ms/.test(pc), "live chip Show colour eases in 120ms");
    const noticeGreen = (css.match(/\.ux-banner \.ux-banner-show:hover,\s*\.ux-banner \.ux-banner-show:focus-visible \{([^}]*)\}/) || [])[1] || "";
    assert.ok(/^\s*color:\s*var\(--green[^;]*;\s*$/.test(noticeGreen), "notice Show: hover/focus-visible sets only color: var(--green)");
    assert.ok(/\.ux-banner \.ux-banner-show \{\s*transition:\s*color 120ms/.test(css), "notice Show colour eases in 120ms");
  }
  const portalLoader = fs.readFileSync(path.join(__dirname, "static", "portal.js"), "utf8");
  assert.ok(
    portalLoader.indexOf("portal_extras.css?v=new-since-1") >= 0 &&
      portalLoader.indexOf("portal_extras.js?v=new-since-1") >= 0,
    "portal must cache-bust portal_extras at new-since-1"
  );
  const portalCss = fs.readFileSync(path.join(__dirname, "static", "portal.css"), "utf8");
  const slotRule = (portalCss.match(/#portal-app \.ux-banner-slot \{[^}]*\}/) || [""])[0];
  assert.ok(
    /height:\s*0;/.test(slotRule) && /border:\s*0;/.test(slotRule) && /pointer-events:\s*none;/.test(slotRule) &&
      slotRule.indexOf("border-bottom") < 0 && slotRule.indexOf("26px") < 0,
    "#ux-banner-slot takes no layout space (no reserved strip); the notice floats as a pill"
  );
  assert.ok(
    /\.ux-banner-slot > #ux-banner,\s*#portal-app \.ux-banner-slot > \.live-chip \{[^}]*border-radius:\s*999px/.test(portalCss),
    "the new-since notice and the live chip share one rounded pill style"
  );
  assert.ok(
    portalLoader.indexOf("(sameCo ? sameCo.toggle : \"\") +\n      \"</div>\"") >= 0 &&
      portalLoader.indexOf('<button type="button" class="portal-roles-toggle"') >= 0 &&
      portalLoader.indexOf('class="act portal-roles-toggle"') < 0,
    "other-roles toggle is the last item in .actions-row, without the uppercase blue .act look"
  );
  const rolesToggleRule = (portalCss.match(/#dossier \.portal-roles-toggle \{[^}]*\}/) || [""])[0];
  assert.ok(
    /border:\s*1px solid var\(--border, #333\)/.test(rolesToggleRule) &&
      /background:\s*var\(--bg, #000\)/.test(rolesToggleRule) &&
      /color:\s*var\(--text, #d2d6dc\)/.test(rolesToggleRule) &&
      /font-size:\s*12px/.test(rolesToggleRule) &&
      rolesToggleRule.indexOf("uppercase") < 0,
    "other-roles toggle keeps its neutral pill look (grey border, --text colour, 12px, normal case)"
  );
  assert.ok(
    /#dossier \.portal-roles-chevron \{[^}]*color:\s*var\(--text-mute/.test(portalCss),
    "other-roles chevron is the muted grey"
  );
  assert.ok(
    src.indexOf("anchor.parentNode.insertBefore(host, anchor)") >= 0,
    "ensureBar must insertBefore on the actions parent (nested under list-filter-extra)"
  );
  assert.ok(
    src.indexOf("anchor.parentNode.contains(anchor)") >= 0,
    "ensureBar must verify the actions node is still a child before insertBefore"
  );
  assert.ok(
    /function start\([\s\S]*addEventListener\(\"keydown\",\s*onKey[\s\S]*ensureBar\(/.test(src),
    "start must bind keydown before ensureBar so a mount race cannot skip j/k/f"
  );
  const portalSrc = fs.readFileSync(path.join(__dirname, "static", "portal.js"), "utf8");
  const idle = portalSrc.split("function scheduleExtrasIdle")[1].split("function finishBootChrome")[0];
  assert.ok(
    idle.indexOf("PortalExtras.start") >= 0 && idle.indexOf("uxBridge()") >= 0,
    "portal scheduleExtrasIdle must start PortalExtras after idle load so j/k/f bind on cold boot"
  );
  assert.ok(
    !/if\s*\(anchor\)\s*pop\.insertBefore\(host,\s*anchor\)/.test(src),
    "ensureBar must not insertBefore on #filters-popover with a nested actions node"
  );

  function el(tag, attrs) {
    const node = {
      tagName: String(tag).toUpperCase(),
      id: (attrs && attrs.id) || "",
      className: (attrs && attrs.className) || "",
      children: [],
      parentNode: null,
      innerHTML: "",
      style: {},
      appendChild(child) {
        child.parentNode = node;
        node.children.push(child);
        return child;
      },
      insertBefore(neu, ref) {
        if (ref && ref.parentNode !== node) {
          const err = new Error("NotFoundError");
          err.name = "NotFoundError";
          throw err;
        }
        neu.parentNode = node;
        const i = node.children.indexOf(ref);
        if (i < 0) node.children.push(neu);
        else node.children.splice(i, 0, neu);
        return neu;
      },
      contains(child) {
        if (!child) return false;
        if (child === node) return true;
        const stack = node.children.slice();
        while (stack.length) {
          const cur = stack.shift();
          if (cur === child) return true;
          for (let i = 0; i < cur.children.length; i++) stack.push(cur.children[i]);
        }
        return false;
      },
      removeChild(child) {
        const i = node.children.indexOf(child);
        if (i >= 0) node.children.splice(i, 1);
        child.parentNode = null;
        return child;
      },
      querySelector(sel) {
        const wantClass = sel.charAt(0) === "." ? sel.slice(1) : "";
        const stack = node.children.slice();
        while (stack.length) {
          const cur = stack.shift();
          if (wantClass && String(cur.className).split(/\s+/).indexOf(wantClass) >= 0) return cur;
          for (let i = 0; i < cur.children.length; i++) stack.push(cur.children[i]);
        }
        return null;
      },
      addEventListener() {},
    };
    return node;
  }

  const pop = el("div", { id: "filters-popover" });
  const extra = el("div", { className: "list-filter-extra" });
  const actions = el("div", { className: "filters-popover-actions" });
  extra.appendChild(actions);
  pop.appendChild(extra);
  const byId = { "filters-popover": pop };
  global.document = {
    getElementById(id) {
      return byId[id] || null;
    },
    querySelectorAll() {
      return [];
    },
    createElement(tag) {
      const node = el(tag);
      Object.defineProperty(node, "id", {
        get() {
          return this._id || "";
        },
        set(v) {
          this._id = v;
          if (v) byId[v] = node;
        },
        configurable: true,
      });
      return node;
    },
    addEventListener() {},
  };
  ux.start({
    statusOf() {
      return "open";
    },
  });
  assert.doesNotThrow(() => ux.afterRender({ list: [], shown: [], selected: null, pool: 0 }));
  const host = global.document.getElementById("ux-filter-tools");
  assert.ok(host, "ux-filter-tools mounts");
  assert.strictEqual(host.parentNode, extra, "tools tuck beside nested actions, not on pop root");
  assert.strictEqual(extra.children[0], host);
  assert.strictEqual(extra.children[1], actions);
  delete global.document;
}

/* "N new since last visit": session-only toggle, N from the same mark as the filter. */
{
  const m0 = ux.bannerModel(100, 100, false, false);
  assert.deepStrictEqual([m0.count, m0.note, m0.label, m0.pressed], ["100 new", "", "Show", false]);
  const m1 = ux.bannerModel(100, 92, true, false);
  assert.deepStrictEqual([m1.note, m1.label, m1.pressed], [" · 92 match filters", "Show all", true]);
  assert.strictEqual(ux.bannerModel(1, 1, true, true).label, "Loading…");
  assert.strictEqual(ux.bannerModel(1, 1, false, false).count, "1 new");

  const since = Date.parse("2026-12-07T12:00:00Z");
  ux._setSince(since);
  const jobs = {
    old: { id: "old", created_at: "2026-12-07T11:00:00Z" },
    fresh: { id: "fresh", created_at: "2026-12-07T13:00:00Z" },
    applied: { id: "applied", created_at: "2026-12-07T14:00:00Z" },
  };
  const statusOf = (id) => (id === "applied" ? "applied" : "open");
  assert.strictEqual(ux.freshTotal(Object.values(jobs), statusOf), 1, "N counts Open jobs created after the mark");

  let changed = 0;
  let finish = null;
  let partial = false;
  const bridge = {
    userId: () => 7,
    jobById: (id) => jobs[id],
    filtersChanged: () => { changed += 1; },
    catalogPartial: () => partial,
    loadFullCatalog: () => new Promise((resolve) => { finish = resolve; }),
  };
  ux.clearOnlyNew();
  ux.start(bridge);
  assert.strictEqual(ux.onlyNewActive(), false, "off by default");
  ux.setOnlyNew(true);
  assert.strictEqual(ux.onlyNewActive(), true);
  assert.strictEqual(changed, 1, "Show re-filters the list");
  assert.strictEqual(ux.excludesJob("old"), true, "old job left out while showing new");
  assert.strictEqual(ux.excludesJob("fresh"), false);
  const live = { id: "live", created_at: "2026-12-07T15:00:00Z" };
  assert.strictEqual(ux.excludesJob("live"), true, "unknown id without a row is not new");
  assert.strictEqual(ux.excludesJob("live", live), false, "live-delta row not yet in the catalog counts as new");
  ux.setOnlyNew(false);
  assert.strictEqual(ux.excludesJob("old"), false, "Show all restores the full list");
  assert.strictEqual(changed, 2);

  ux.setOnlyNew(true);
  ux.start(bridge);
  assert.strictEqual(ux.onlyNewActive(), true, "a second start for the same user keeps the toggle");
  ux.start(Object.assign({}, bridge, { userId: () => 8 }));
  assert.strictEqual(ux.onlyNewActive(), false, "a different user starts with the toggle off");

  partial = true;
  changed = 0;
  ux.start(bridge);
  ux.setOnlyNew(true);
  assert.ok(finish, "partial catalog asks for the full catalog");
  assert.strictEqual(changed, 1);
  finish();
  setTimeout(() => {
    assert.strictEqual(changed, 2, "list re-filters once the full catalog lands");
    assert.strictEqual(ux.clearOnlyNew(), true);
    assert.strictEqual(ux.onlyNewActive(), false);
    console.log("portal extras ok");
  }, 0);
}

{
  // Opened ("seen") jobs: the bundle feeds the portal's eye set; opens no longer write one POST each.
  assert.deepStrictEqual(
    ux.seenIdsOf({ seen: ["a", 3] }),
    ["a", "3"],
    "bundle seen ids feed the row eye"
  );
  assert.deepStrictEqual(ux.seenIdsOf({ hidden: [{ id: "a", kind: "seen" }] }), [], "the old hidden list is not read");
  assert.deepStrictEqual(ux.seenIdsOf(null), []);
  assert.strictEqual(ux.noteSeen, undefined);
  const extrasSrc = require("fs").readFileSync(require("path").join(__dirname, "static", "portal_extras.js"), "utf8");
  assert.ok(!/kind: "seen" \}\)/.test(extrasSrc), "detail paint no longer posts a seen write per open");
  assert.ok(/bridge\.mergeSeen\(seenIdsOf\(bundle\)\)/.test(extrasSrc));
}

{
  // Sign-in password reveal: run the real portal.js block against a tiny fake DOM.
  const fs = require("fs");
  const path = require("path");
  const vm = require("vm");
  const src = fs.readFileSync(path.join(__dirname, "static", "portal.js"), "utf8");
  const block = src.split("// ---- Password reveal (sign-in card) ----")[1].split("// ---- end password reveal ----")[0];
  const listeners = {};
  const doc = {
    activeElement: null,
    visibilityState: "visible",
    addEventListener: (type, fn) => { (listeners[type] = listeners[type] || []).push(fn); },
    getElementById: (id) => (id === "auth-password" ? input : null),
    querySelectorAll: (sel) => (sel === ".pw-toggle" ? [btn] : []),
  };
  const input = {
    type: "password", selectionStart: 4, selectionEnd: 6, ranges: [],
    setSelectionRange(a, b) { this.ranges.push([a, b]); this.selectionStart = a; this.selectionEnd = b; },
  };
  const btnListeners = {};
  const attrs = { "aria-controls": "auth-password", "aria-pressed": "false", "aria-label": "Show password" };
  const btn = {
    getAttribute: (k) => attrs[k],
    setAttribute: (k, v) => { attrs[k] = String(v); },
    addEventListener: (type, fn) => { btnListeners[type] = fn; },
  };
  const ctx = { document: doc };
  vm.runInNewContext(block + "\nthis.api = {setPasswordShown, hideRevealedPasswords, bindPasswordToggles};", ctx);
  ctx.api.bindPasswordToggles();
  let prevented = false;
  btnListeners.mousedown({ preventDefault: () => { prevented = true; } });
  assert.ok(prevented, "mouse down on the eye does not take focus from the field");
  doc.activeElement = input;
  btnListeners.click.call(btn);
  assert.strictEqual(input.type, "text", "click shows the password");
  assert.strictEqual(attrs["aria-pressed"], "true");
  assert.strictEqual(attrs["aria-label"], "Hide password");
  assert.deepStrictEqual(input.ranges.pop(), [4, 6], "caret / selection kept");
  btnListeners.click.call(btn);
  assert.strictEqual(input.type, "password");
  assert.strictEqual(attrs["aria-label"], "Show password");
  btnListeners.click.call(btn);
  listeners.submit.forEach((fn) => fn());
  assert.strictEqual(input.type, "password", "any submit hides it first");
  btnListeners.click.call(btn);
  doc.visibilityState = "hidden";
  listeners.visibilitychange.forEach((fn) => fn());
  assert.strictEqual(input.type, "password", "hiding the tab hides it");
  assert.strictEqual(attrs["aria-pressed"], "false");
  assert.ok(!/console\.|localStorage|sessionStorage|\.value/.test(block), "the reveal code never reads, logs or stores the password");
  assert.ok(/function showAuthView\(\) \{\s*hideRevealedPasswords\(\);/.test(src), "sign-out (auth view) hides it");
  const html = fs.readFileSync(path.join(__dirname, "static", "portal.html"), "utf8");
  assert.ok(/<button type="button" class="pw-toggle" aria-controls="auth-password" aria-label="Show password" aria-pressed="false">/.test(html));
  assert.ok(/autocomplete="current-password"/.test(html), "autocomplete kept");
  const pcss = fs.readFileSync(path.join(__dirname, "static", "portal.css"), "utf8");
  assert.ok(/\.pw-wrap > \.pw-toggle \{[^}]*color:\s*var\(--red/.test(pcss) && /\.pw-wrap > \.pw-toggle\[aria-pressed="true"\] \{\s*color:\s*var\(--green/.test(pcss),
    "hidden = red crossed eye, shown = green eye (beats the light themes' button colour)");
  assert.ok(/\.pw-wrap > \.pw-toggle:focus-visible \{[^}]*outline:\s*1px solid[^}]*outline-offset:\s*-2px/.test(pcss), "eye focus ring is drawn inside the field");
  assert.ok(/\.pw-toggle svg \{\s*width:\s*13px;\s*height:\s*13px;/.test(pcss), "eye glyph is 13px");
  assert.ok(/\.pw-wrap > \.pw-toggle \{[^}]*top:\s*0;[^}]*bottom:\s*0;[^}]*width:\s*30px;[^}]*opacity:\s*0\.75;/.test(pcss), "full-height 30px hit target, dimmed at rest");
  assert.ok(/\.pw-wrap > \.pw-toggle:hover,\s*\.pw-wrap > \.pw-toggle:focus-visible \{\s*opacity:\s*1;/.test(pcss), "full colour on hover and keyboard focus");
}
