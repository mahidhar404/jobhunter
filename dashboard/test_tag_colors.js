"use strict";

// Portal tag palette: every theme defines every tag type, text contrast >= 4.5:1 on each
// pane surface (row, selected row, hovered row, detail pane), list rows and the detail
// pane (tags, SOURCES chips, skills) read the same variables, and no two tag types that
// can sit together look alike (pinned CIEDE2000 and CIELCh hue-gap floors).

const assert = require("assert");
const fs = require("fs");
const path = require("path");

const THEMES = ["classic", "dim", "slate", "midnight", "forest", "umber", "contrast", "light", "offwhite", "paper", "ink"];
const CATS = ["loc", "region", "yoe", "remote", "hybrid", "onsite", "pay", "source", "direct", "easy", "warn", "alert", "other", "skill"];
// Pairs that never share a pane: a job shows a city or a region, one work mode, and one apply state.
const EXCLUSIVE = ["loc|region", "remote|hybrid", "remote|onsite", "hybrid|onsite", "direct|warn", "direct|easy", "skill|source"];
// Skill chips deliberately share the source blue (Yogesh: skills blue; no distinct blue fits next to source and remote).
// 13 hue families cannot all be 30 degrees apart (360 / 13 = 27.7), so the floors pin the
// best palette found; raise them when the palette improves, never lower them silently.
const MIN_DE = 13.0;
const MIN_HUE_GAP = 16.0;
const CHROMATIC = 15;

const theme = fs.readFileSync(path.join(__dirname, "static", "theme.css"), "utf8");
const portal = fs.readFileSync(path.join(__dirname, "static", "portal.css"), "utf8");
const html = fs.readFileSync(path.join(__dirname, "static", "portal.html"), "utf8");

function hexRgba(h) {
  h = h.replace("#", "");
  return [0, 2, 4].map((i) => parseInt(h.slice(i, i + 2), 16)).concat([h.length === 8 ? parseInt(h.slice(6, 8), 16) / 255 : 1]);
}
function over(top, under) {
  return [0, 1, 2].map((i) => top[i] * top[3] + under[i] * (1 - top[3]));
}
function lin(v) {
  v /= 255;
  return v <= 0.04045 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4);
}
function lum(c) {
  return 0.2126 * lin(c[0]) + 0.7152 * lin(c[1]) + 0.0722 * lin(c[2]);
}
function ratio(a, b) {
  const x = lum(a), y = lum(b);
  return (Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05);
}
function lab(c) {
  const r = lin(c[0]), g = lin(c[1]), b = lin(c[2]);
  const xyz = [
    (0.4124564 * r + 0.3575761 * g + 0.1804375 * b) / 0.95047,
    0.2126729 * r + 0.7151522 * g + 0.072175 * b,
    (0.0193339 * r + 0.119192 * g + 0.9503041 * b) / 1.08883,
  ].map((t) => (t > 216 / 24389 ? Math.cbrt(t) : (24389 / 27 * t + 16) / 116));
  return [116 * xyz[1] - 16, 500 * (xyz[0] - xyz[1]), 200 * (xyz[1] - xyz[2])];
}
function lch(c) {
  const [L, a, b] = lab(c);
  const h = (Math.atan2(b, a) * 180) / Math.PI;
  return [L, Math.hypot(a, b), h < 0 ? h + 360 : h];
}
function de2000(c1, c2) {
  const [L1, a1, b1] = lab(c1), [L2, a2, b2] = lab(c2);
  const rad = Math.PI / 180;
  const Cb = (Math.hypot(a1, b1) + Math.hypot(a2, b2)) / 2;
  const G = 0.5 * (1 - Math.sqrt(Math.pow(Cb, 7) / (Math.pow(Cb, 7) + Math.pow(25, 7))));
  const ap1 = (1 + G) * a1, ap2 = (1 + G) * a2;
  const Cp1 = Math.hypot(ap1, b1), Cp2 = Math.hypot(ap2, b2);
  const hp = (b, a) => { if (!a && !b) return 0; const h = Math.atan2(b, a) / rad; return h < 0 ? h + 360 : h; };
  const hp1 = hp(b1, ap1), hp2 = hp(b2, ap2);
  const dL = L2 - L1, dC = Cp2 - Cp1;
  let dh = 0;
  if (Cp1 * Cp2) { dh = hp2 - hp1; if (dh > 180) dh -= 360; else if (dh < -180) dh += 360; }
  const dH = 2 * Math.sqrt(Cp1 * Cp2) * Math.sin((dh / 2) * rad);
  const Lb = (L1 + L2) / 2, Cpb = (Cp1 + Cp2) / 2;
  let hb = hp1 + hp2;
  if (Cp1 * Cp2) {
    if (Math.abs(hp1 - hp2) <= 180) hb /= 2;
    else hb = hb < 360 ? (hb + 360) / 2 : (hb - 360) / 2;
  }
  const T = 1 - 0.17 * Math.cos((hb - 30) * rad) + 0.24 * Math.cos(2 * hb * rad) +
    0.32 * Math.cos((3 * hb + 6) * rad) - 0.2 * Math.cos((4 * hb - 63) * rad);
  const dTh = 30 * Math.exp(-Math.pow((hb - 275) / 25, 2));
  const Rc = 2 * Math.sqrt(Math.pow(Cpb, 7) / (Math.pow(Cpb, 7) + Math.pow(25, 7)));
  const Sl = 1 + (0.015 * Math.pow(Lb - 50, 2)) / Math.sqrt(20 + Math.pow(Lb - 50, 2));
  const Sc = 1 + 0.045 * Cpb, Sh = 1 + 0.015 * Cpb * T;
  const Rt = -Math.sin(2 * dTh * rad) * Rc;
  return Math.sqrt(Math.pow(dL / Sl, 2) + Math.pow(dC / Sc, 2) + Math.pow(dH / Sh, 2) + Rt * (dC / Sc) * (dH / Sh));
}
function hslHue(c) {
  const r = c[0] / 255, g = c[1] / 255, b = c[2] / 255, mx = Math.max(r, g, b), mn = Math.min(r, g, b), d = mx - mn;
  if (!d) return -1;
  let h = mx === r ? ((g - b) / d) % 6 : mx === g ? (b - r) / d + 2 : (r - g) / d + 4;
  h *= 60;
  return h < 0 ? h + 360 : h;
}

const start = theme.indexOf("/* Portal tag palette");
assert.ok(start > 0, "theme.css has the portal tag palette");
const palette = theme.slice(start);
assert.ok(/:root,\s*html\[data-theme="classic"\] \{/.test(palette), "no data-theme falls back to the classic palette");

let minRatio = Infinity, minAt = "";
const summary = [];
for (const th of THEMES) {
  const sel = 'html[data-theme="' + th + '"] {';
  const i = palette.indexOf(sel);
  assert.ok(i >= 0, "palette block for " + th);
  const block = palette.slice(i, palette.indexOf("}", i));
  const vars = {};
  block.replace(/--(tag-[a-z]+(?:-[a-z]+)?):\s*([^;]+);/g, (_m, k, v) => { vars[k] = v.trim(); return ""; });
  const surfaces = (vars["tag-surfaces"] || "").split(/\s+/).filter(Boolean);
  assert.strictEqual(surfaces.length, 3, th + " lists row, selected and hover surfaces");
  assert.ok(/^#[0-9a-f]{6}$/.test(vars["tag-detail-surface"] || ""), th + " lists the detail pane surface");
  surfaces.push(vars["tag-detail-surface"]);

  const fgs = {};
  for (const cat of CATS) {
    for (const part of ["fg", "bd", "bg"]) {
      assert.ok(vars["tag-" + cat + "-" + part], th + " defines --tag-" + cat + "-" + part);
    }
    const fg = hexRgba(vars["tag-" + cat + "-fg"]);
    assert.strictEqual(fg[3], 1, th + " " + cat + " text colour is opaque");
    assert.ok(lch(fg)[1] >= 24, th + " " + cat + " is not a grey tag (C*ab " + lch(fg)[1].toFixed(1) + ")");
    fgs[cat] = fg;
    const bgRaw = vars["tag-" + cat + "-bg"];
    const bg = bgRaw === "transparent" ? [0, 0, 0, 0] : hexRgba(bgRaw);
    for (const s of surfaces) {
      const r = ratio(fg, over(bg, hexRgba(s)));
      if (r < minRatio) { minRatio = r; minAt = th + " " + cat + " on " + s; }
      assert.ok(r >= 4.5, th + " " + cat + " contrast " + r.toFixed(2) + " on " + s + " is below 4.5");
    }
  }

  // Experience is yellow (HSL hue 40-60 on text and rim).
  const h1 = hslHue(fgs.yoe), h2 = hslHue(hexRgba(vars["tag-yoe-bd"]));
  assert.ok(h1 >= 40 && h1 <= 60 && h2 >= 40 && h2 <= 60, th + " experience is yellow");

  // Direct apply is the only green (CIELCh hue 134-158).
  for (const cat of CATS) {
    if (cat === "direct") continue;
    const [, C, h] = lch(fgs[cat]);
    assert.ok(C < CHROMATIC || h < 134 || h > 158, th + " " + cat + " sits in the direct-apply green (h " + h.toFixed(0) + ")");
  }

  // Pairwise separation between different tag types that can share a pane.
  let worstDe = [Infinity, ""], worstGap = [Infinity, ""];
  for (let a = 0; a < CATS.length; a++) {
    for (let b = a + 1; b < CATS.length; b++) {
      const x = CATS[a], y = CATS[b];
      if (EXCLUSIVE.includes(x + "|" + y) || EXCLUSIVE.includes(y + "|" + x)) continue;
      const d = de2000(fgs[x], fgs[y]);
      if (d < worstDe[0]) worstDe = [d, x + "~" + y];
      const p = lch(fgs[x]), q = lch(fgs[y]);
      if (p[1] >= CHROMATIC && q[1] >= CHROMATIC) {
        const g = Math.min(Math.abs(p[2] - q[2]), 360 - Math.abs(p[2] - q[2]));
        if (g < worstGap[0]) worstGap = [g, x + "~" + y];
      }
    }
  }
  assert.ok(worstDe[0] >= MIN_DE, th + " " + worstDe[1] + " ΔE2000 " + worstDe[0].toFixed(1) + " < " + MIN_DE);
  assert.ok(worstGap[0] >= MIN_HUE_GAP, th + " " + worstGap[1] + " hue gap " + worstGap[0].toFixed(1) + " < " + MIN_HUE_GAP);
  summary.push(th + " ΔE " + worstDe[0].toFixed(1) + " gap " + worstGap[0].toFixed(0));
}

// portal.css: list rows and the detail pane share one rule per tag type.
const esc = (s) => s.replace(/[.()[\]:,*+?^$|\\]/g, "\\$&");
const SHARED = "#portal-app :is(.job-row .meta-line, #dossier .detail-tags) ";
const decl = (cat) => "\\{ color: var\\(--tag-" + cat + "-fg\\); border-color: var\\(--tag-" + cat + "-bd\\); background: var\\(--tag-" + cat + "-bg\\);";
[
  [".tag:not(.meta-more)", "other"], [".tag.loc-tag", "loc"], [".tag.region", "region"], [".tag.yoe", "yoe"],
  [".tag.work-mode", "onsite"], [".tag.work-mode.remote", "remote"], [".tag.work-mode.hybrid", "hybrid"],
  [".tag.salary", "pay"], [".tag.source", "source"], [".tag.apply-direct", "direct"], [".tag.easy-apply", "easy"],
  [".tag.unresolved-url", "warn"], [".tag.closed-posting", "alert"],
].forEach(([sel, cat]) => {
  assert.ok(new RegExp(esc(SHARED + sel) + " " + decl(cat)).test(portal), "list + detail share " + sel + " from --tag-" + cat);
});
assert.ok(new RegExp(esc(SHARED + ".tag.incomplete-jd") + ",\\s*\\n" + esc(SHARED + ".tag.closed-posting") + " " + decl("alert")).test(portal),
  "incomplete JD uses the alert colours");
assert.ok(new RegExp(esc("#portal-app #dossier .source-chips .source-chip.dead") + " " + decl("source") + " opacity: 1; \\}").test(portal),
  "SOURCES chips (linked, hovered, dead) use the source colours at full opacity");
assert.ok(/#portal-app #dossier \.source-chips \.source-chip,\n#portal-app #dossier \.source-chips \.source-chip:hover,\n/.test(portal),
  "linked and hovered SOURCES chips share the source rule");
assert.ok(new RegExp(esc("#portal-app #dossier #job-skills .tag") + " " + decl("skill")).test(portal), "skills chips use the skill colours");
assert.ok(!/#portal-app \.job-row \.meta-line \.tag\.[a-z-]+ \{ color/.test(portal), "no list-only tag colour rule is left");
assert.ok(portal.indexOf(".tag:not(.meta-more) { color: var(--tag-other-fg)") < portal.indexOf(".tag.yoe { color: var(--tag-yoe-fg)"),
  "unknown tags fall back to other before the type rules");
assert.ok(/theme\.css\?v=[^"]*sk=tag-masculine-1/.test(html) && /portal\.css\?v=[^"]*sk=tag-masculine-1/.test(html), "stamps bumped");
for (const th of THEMES) {
  const b = palette.slice(palette.indexOf('html[data-theme="' + th + '"] {'));
  const g = (k) => (b.match(new RegExp("--tag-" + k + "-fg: (#[0-9a-f]{6})")) || [])[1];
  const h = lch(hexRgba(g("skill")))[2];
  assert.ok(h >= 245 && h <= 295, th + " skill chips are blue (CIELCh hue " + h.toFixed(0) + ")");
}

console.log("tag colors ok (min contrast " + minRatio.toFixed(2) + ", " + minAt + "; " + summary.join(", ") + ")");
