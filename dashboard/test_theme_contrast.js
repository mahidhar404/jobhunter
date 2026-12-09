/* Chip text must stay readable on every theme.
 * Light surfaces (light, off-white, paper, ink) need >= 4.5:1
 * against the page and against the 14% chip fill.
 * Dark surfaces need >= 4.5:1 for the same text tokens on --bg.
 * Classic meta hex stays. Dummy colors only.
 * Run: node dashboard/test_theme_contrast.js
 */
const assert = require("node:assert");
const fs = require("node:fs");
const path = require("node:path");

const css = fs.readFileSync(path.join(__dirname, "static", "theme.css"), "utf8");
const themeJs = fs.readFileSync(path.join(__dirname, "static", "theme.js"), "utf8");
const indexHtml = fs.readFileSync(path.join(__dirname, "static", "index.html"), "utf8");
const portalHtml = fs.readFileSync(path.join(__dirname, "static", "portal.html"), "utf8");

const LIGHT = ["light", "offwhite", "paper", "ink"];
const DARK = ["classic", "dim", "contrast", "midnight", "umber", "slate", "forest"];
const TEXT_KEYS = [
  "--text",
  "--blue",
  "--green",
  "--blood-orange",
  "--orange",
  "--red",
  "--meta-salary",
  "--meta-yoe",
  "--meta-region",
  "--meta-clearance",
  "--meta-staffing",
  "--meta-direct",
  "--meta-mode",
  "--meta-visa-no",
  "--meta-visa-yes",
  "--meta-easy",
  "--meta-unresolved",
  "--meta-posted",
  "--meta-us-person",
  "--meta-c2c",
  "--meta-incomplete",
  "--meta-closed",
];

function lin(c) {
  const v = c / 255;
  return v <= 0.04045 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4);
}
function parseHex(hex) {
  let h = hex.replace("#", "");
  if (h.length === 3) h = h.split("").map((ch) => ch + ch).join("");
  const n = parseInt(h.slice(0, 6), 16);
  return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
}
function lum(rgb) {
  return 0.2126 * lin(rgb[0]) + 0.7152 * lin(rgb[1]) + 0.0722 * lin(rgb[2]);
}
function contrast(a, b) {
  const L1 = lum(a);
  const L2 = lum(b);
  const hi = Math.max(L1, L2);
  const lo = Math.min(L1, L2);
  return (hi + 0.05) / (lo + 0.05);
}
function blend(fg, bg, alpha) {
  return fg.map((c, i) => Math.round(c * alpha + bg[i] * (1 - alpha)));
}

function decls(body) {
  const out = {};
  for (const part of body.split(";")) {
    const idx = part.indexOf(":");
    if (idx < 0) continue;
    const name = part.slice(0, idx).trim();
    const value = part.slice(idx + 1).trim();
    if (name.startsWith("--")) out[name] = value;
  }
  return out;
}

function colorOf(value) {
  if (!value) return null;
  const hex = value.match(/#[0-9a-fA-F]{3,8}/);
  if (hex) return parseHex(hex[0]);
  const rgb = value.match(/rgba?\(\s*([\d.]+)\s*,\s*([\d.]+)\s*,\s*([\d.]+)/);
  if (rgb) return [Number(rgb[1]), Number(rgb[2]), Number(rgb[3])];
  return null;
}
function alphaOf(value) {
  if (!value) return null;
  const hex = value.match(/#([0-9a-fA-F]{8})/);
  if (hex) return parseInt(hex[1].slice(6), 16) / 255;
  const rgba = value.match(/rgba\(\s*[\d.]+\s*,\s*[\d.]+\s*,\s*[\d.]+\s*,\s*([\d.]+)\s*\)/);
  if (rgba) return Number(rgba[1]);
  return null;
}

const stripped = css.replace(/\/\*[\s\S]*?\*\//g, "");
const base = {};
const themeDecls = {};
const bodyDecls = {};
for (const match of stripped.matchAll(/([^{}]+)\{([^{}]*)\}/g)) {
  const body = decls(match[2]);
  if (!Object.keys(body).length) continue;
  for (const sel of match[1].split(",")) {
    const id = sel.match(/data-theme="([^"]+)"/);
    const onBody = /\bbody\b/.test(sel);
    if (id) {
      const bucket = onBody ? bodyDecls : themeDecls;
      bucket[id[1]] = Object.assign(bucket[id[1]] || {}, body);
    } else if (/:root/.test(sel)) {
      Object.assign(base, body);
    }
  }
}

function tokensFor(id) {
  return Object.assign({}, base, themeDecls.classic || {}, themeDecls[id] || {}, bodyDecls[id] || {});
}

const failures = [];
let checked = 0;
let minLight = 99;
for (const id of LIGHT.concat(DARK)) {
  const tokens = tokensFor(id);
  const bg = colorOf(tokens["--bg"]);
  assert.ok(bg, id + " missing --bg");
  for (const key of TEXT_KEYS) {
    const raw = tokens[key];
    const fg = colorOf(raw);
    assert.ok(fg, id + " missing " + key);
    const flat = contrast(fg, bg);
    const dimRaw = tokens[key + "-dim"];
    const alpha = alphaOf(dimRaw);
    const fill = alpha == null ? flat : contrast(fg, blend(fg, bg, alpha));
    const score = LIGHT.includes(id) ? Math.min(flat, fill) : flat;
    checked++;
    if (LIGHT.includes(id)) minLight = Math.min(minLight, score);
    if (score < 4.5 || (LIGHT.includes(id) && fill < 4.5)) {
      failures.push(
        id + " " + key + " flat " + flat.toFixed(2) + " fill " + fill.toFixed(2) + " (" + raw + ")"
      );
    }
  }
}

assert.equal(failures.length, 0, "unreadable chip text:\n" + failures.join("\n"));
assert.ok(minLight >= 4.5, "light minimum " + minLight);
assert.ok(themeDecls.paper && themeDecls.paper["--bg"] === "#f4efe4", "paper background");
assert.ok(css.includes("--meta-yoe: #fde047"), "classic YOE hex changed");
assert.ok(css.includes("--bg: #000000"), "classic black changed");
for (const id of ["paper", "slate", "forest", "ink", "classic", "light", "offwhite"]) {
  assert.ok(themeJs.includes(id + ":"), "theme.js missing " + id);
}
assert.ok(themeJs.includes('OMNIDEX_KEY = "jh_omnidex_theme"'));
assert.ok(themeJs.includes('PORTAL_KEY = "jh_portal_theme"'));
assert.ok(indexHtml.includes("/theme.js"));
assert.ok(indexHtml.includes("/theme.css"));
assert.ok(/src="\/theme\.js(\?[^"]*)?"/.test(portalHtml));
assert.equal(checked, TEXT_KEYS.length * (LIGHT.length + DARK.length));

function chroma(rgb) {
  return Math.max(...rgb) - Math.min(...rgb);
}
const CHROME_KEYS = [
  "--blue",
  "--meta-salary",
  "--meta-region",
  "--meta-staffing",
  "--meta-clearance",
  "--meta-yoe",
  "--meta-direct",
];
const accentCounts = {};
for (const id of LIGHT) {
  const tokens = tokensFor(id);
  const hues = new Set();
  for (const key of CHROME_KEYS) {
    const rgb = colorOf(tokens[key]);
    assert.ok(rgb, id + " missing " + key);
    if (chroma(rgb) > 20) hues.add(rgb.join(","));
    const edge = colorOf(tokens[key + "-edge"]);
    if (edge) {
      assert.notDeepEqual(
        edge,
        rgb,
        id + " " + key + " edge collapsed onto text (charcoal flat)"
      );
    }
  }
  accentCounts[id] = hues.size;
  assert.ok(
    hues.size >= 3,
    id + " needs ≥3 chromatic accents, got " + hues.size
  );
}

console.log("OK test_theme_contrast");
console.log(
  "checked",
  checked,
  "light-min",
  minLight.toFixed(2),
  "accents",
  JSON.stringify(accentCounts)
);
