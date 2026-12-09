/* JD skill marks share one blue. Meta tags each have their own color.
   Dummy fixture text only. Does not read profile.json or submit.
   Run: node dashboard/test_jd_highlight_colors.js */
const assert = require("node:assert");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const staticDir = path.join(__dirname, "static");
const skillsSrc = fs.readFileSync(path.join(staticDir, "skills_extract.js"), "utf8");
const formatSrc = fs.readFileSync(path.join(staticDir, "jd_format.js"), "utf8");

function load(withSkills) {
  const ctx = {};
  ctx.globalThis = ctx;
  ctx.NON_US_LOCATION_RE = /\b(india|canada|united\s+kingdom)\b/i;
  ctx.INDIA_LOCATION_RE = /\b(india|bangalore|bengaluru)\b/i;
  vm.createContext(ctx);
  if (withSkills) vm.runInContext(skillsSrc, ctx);
  vm.runInContext(formatSrc, ctx);
  return ctx;
}

const FIXTURE = [
  "Python and SQL.",
  "React and PyTorch.",
  "Docker and AWS.",
  "Snowflake and Tableau.",
  "leadership.",
  "Pay $140,000 - $160,000.",
  "4+ years.",
  "Hybrid.",
  "No visa sponsorship.",
  "will sponsor.",
  "Security clearance.",
].join("\n");

const META = {
  salary: "#e04a1a",
  yoe: "#fde047",
  region: "#7ef0c4",
  clearance: "#fb7185",
  staffing: "#8b5cf6",
  direct: "#3dbf8a",
  mode: "#a3e635",
  "visa-no": "#94a3b8",
  "visa-yes": "#e879f9",
  easy: "#fb923c",
  unresolved: "#f43f5e",
  posted: "#d4a574",
  "us-person": "#d9f99d",
  c2c: "#cbd5e1",
  incomplete: "#c4b5fd",
  closed: "#fecaca",
};

const SKILL_BLUE = "#3b9eff";

function classesIn(html) {
  const found = new Set();
  for (const match of String(html).matchAll(/jd-hl-[a-z0-9-]+/g)) found.add(match[0]);
  return found;
}

function test_fixture_skills_are_one_blue_class() {
  const ctx = load(true);
  const html = ctx.decorateJdHighlightHtml(ctx.highlightJdPlain(FIXTURE, { keywords: true }));
  const classes = classesIn(html);
  for (const name of [
    "jd-hl-skill",
    "jd-hl-salary",
    "jd-hl-yoe",
    "jd-hl-mode",
    "jd-hl-visa-no",
    "jd-hl-visa-yes",
    "jd-hl-clearance",
  ]) {
    assert.ok(classes.has(name), name + " missing in " + [...classes].sort().join(","));
  }
  for (const old of ["jd-hl-skill-lang", "jd-hl-skill-fw", "jd-hl-skill-tool", "jd-hl-skill-cloud", "jd-hl-skill-data", "jd-hl-skill-other"]) {
    assert.equal(classes.has(old), false, old + " still on a mark");
  }
  assert.match(html, /<mark class="jd-hl jd-hl-skill">Python<\/mark>/);
  assert.match(html, /<mark class="jd-hl jd-hl-skill">React<\/mark>/);
  assert.match(html, /<mark class="jd-hl jd-hl-skill">Docker<\/mark>/);
  assert.match(html, /<mark class="jd-hl jd-hl-skill">Snowflake<\/mark>/);
  assert.match(html, /<mark class="jd-hl jd-hl-skill">Tableau<\/mark>/);
  assert.doesNotMatch(html, /<mark class="jd-hl jd-hl-skill">leadership<\/mark>/i);
  assert.match(html, /jd-hl-salary">\$140,000/);
  assert.doesNotMatch(html, /<mark class="jd-hl[^"]*">Director/);
  const skillMarks = html.match(/<mark class="jd-hl jd-hl-skill">/g) || [];
  assert.ok(skillMarks.length >= 6, "expected at least 6 skill marks, got " + skillMarks.length);
}

function test_kinds_match_chips() {
  const ctx = load(true);
  for (const label of ["Python", "React", "Tableau", "Docker", "Snowflake"]) {
    assert.equal(ctx.classifyJdHighlightKind(label), "jd-hl-skill", label);
  }
  assert.equal(ctx.classifyJdHighlightKind("$140,000 - $160,000"), "jd-hl-salary");
  assert.equal(ctx.classifyJdHighlightKind("4+ years"), "jd-hl-yoe");
  assert.equal(ctx.classifyJdHighlightKind("Hybrid"), "jd-hl-mode");
  assert.equal(ctx.classifyJdHighlightKind("No visa sponsorship"), "jd-hl-visa-no");
  assert.equal(ctx.classifyJdHighlightKind("will sponsor"), "jd-hl-visa-yes");
  assert.equal(ctx.classifyJdHighlightKind("Security clearance"), "jd-hl-clearance");
  assert.equal(ctx.classifyJdHighlightKind("US citizen"), "jd-hl-us-person");
  assert.equal(ctx.classifyJdHighlightKind("India"), "jd-hl-region");
  assert.equal(ctx.classifyJdHighlightKind("Director of Engineering"), "jd-hl-neutral");
}

function test_css_skills_blue_meta_unique() {
  const css = load(true).jdHighlightColorCss;
  const skillRule = css.split("\n").find((line) => line.includes(".jd-hl-skill,"));
  assert.ok(skillRule, "missing shared skill rule");
  assert.match(skillRule, /\{color:var\(--blue\);background:var\(--blue-dim\);box-shadow:inset 0 0 0 1px var\(--blue-edge\)\}$/);
  for (const cls of ["jd-hl-skill-lang", "jd-hl-skill-fw", "jd-hl-skill-tool", "jd-hl-skill-cloud", "jd-hl-skill-data", "jd-hl-skill-other"]) {
    assert.ok(skillRule.includes("." + cls + ","), cls + " not on the blue rule");
  }
  assert.doesNotMatch(skillRule, /var\(--green\)|var\(--orange\)|var\(--blood-orange\)/);
  const root = css.match(/:root\{([^}]+)\}/);
  assert.ok(root, "missing :root meta tokens");
  const seen = new Set();
  const marked = new Set(["salary", "yoe", "mode", "visa-no", "visa-yes", "clearance", "us-person", "region"]);
  for (const [key, hex] of Object.entries(META)) {
    assert.notEqual(hex.toLowerCase(), SKILL_BLUE);
    assert.equal(seen.has(hex), false, hex + " reused");
    seen.add(hex);
    assert.ok(root[1].includes("--meta-" + key + ":" + hex), key + " missing from :root");
    if (marked.has(key)) {
      assert.ok(
        css.includes(".jd-hl-" + key + ",.jd-body mark.jd-prune-hit.jd-hl-" + key + "{color:var(--meta-" + key + ")"),
        "mark rule missing " + key
      );
    }
  }
  assert.equal(seen.size, 16);
  assert.match(css, /\.tag\.clearance\{color:var\(--meta-clearance\)/);
  assert.match(css, /\.tag\.staffing-agency\{color:var\(--meta-staffing\)/);
  assert.match(css, /\.tag\.visa-sponsorship\.visa-no\{color:var\(--meta-visa-no\)/);
  assert.match(css, /\.tag\.region\{color:var\(--meta-region\)/);
  assert.doesNotMatch(css, /\.tag\.[^{]*\{[^}]*var\(--blue\)/);
  assert.match(css, /\.jd-hl-neutral\{color:var\(--text\);background:color-mix/);
  assert.doesNotMatch(css, /\.jd-hl-neutral\{[^}]*var\(--orange\)/);
}

function test_shell_chips_match_tokens() {
  const shell = fs.readFileSync(path.join(staticDir, "omnidex-shell.css"), "utf8");
  const theme = fs.readFileSync(path.join(staticDir, "theme.css"), "utf8");
  assert.match(shell, /\.tag\.skill-lang \{ color: var\(--blue\)/);
  assert.match(shell, /\.tag\.skill-fw \{ color: var\(--green\)/);
  assert.match(shell, /\.tag\.skill-tool \{ color: var\(--blood-orange\)/);
  assert.match(shell, /\.tag\.skill-cloud \{ color: var\(--orange\)/);
  assert.match(shell, /\.tag\.clearance \{\s*color: var\(--meta-clearance\)/);
  assert.match(shell, /\.tag\.staffing-agency \{\s*color: var\(--meta-staffing\)/);
  assert.match(shell, /\.tag\.region \{ color: var\(--meta-region\)/);
  assert.match(shell, /\.tag\.apply-direct \{ color: var\(--meta-direct\)/);
  assert.doesNotMatch(shell, /\.tag\.clearance,\s*\.tag\.us-person,\s*\.tag\.staffing-agency/);
  for (const [key, hex] of Object.entries(META)) {
    assert.ok(theme.includes("--meta-" + key + ": " + hex), "theme.css missing " + key);
  }
}

function test_keyword_marks_unchanged_without_extractor() {
  const ctx = load(false);
  const html = ctx.highlightJdPlain("We need 5 years of Python. Remote role. Pay is $180k.", {
    needles: ["python"],
    keywords: true,
  });
  assert.ok(html.includes('<mark class="search-hit">Python</mark>'));
  assert.ok(html.includes('<mark class="jd-prune-hit">Remote</mark>'));
  assert.ok(html.includes('<mark class="jd-prune-hit">5 years</mark>'));
  assert.equal((html.match(/jd-hl-/g) || []).length, 0);
}

function test_mysql_does_not_mark_inner_sql() {
  const ctx = load(true);
  const html = ctx.highlightJdPlain("MySQL and SQL.", { keywords: false });
  assert.match(html, /<mark class="jd-hl jd-hl-skill">MySQL<\/mark>/);
  assert.match(html, /<mark class="jd-hl jd-hl-skill">SQL<\/mark>/);
  assert.doesNotMatch(html, /My<mark/);
}

function test_lexicon_source_untouched() {
  const src = fs.readFileSync(path.join(staticDir, "skills_extract.js"), "utf8");
  assert.ok(src.includes('{ key: "languages", label: "Languages", cls: "skill-lang" }'));
  assert.equal(src.includes("jd-hl-skill"), false);
}

const tests = [
  test_fixture_skills_are_one_blue_class,
  test_kinds_match_chips,
  test_css_skills_blue_meta_unique,
  test_shell_chips_match_tokens,
  test_keyword_marks_unchanged_without_extractor,
  test_mysql_does_not_mark_inner_sql,
  test_lexicon_source_untouched,
];
for (const fn of tests) {
  fn();
  console.log("ok " + fn.name);
}
console.log("OK test_jd_highlight_colors");
