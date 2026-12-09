/* Theme controller for the user portal and personal OmniDex.
 * Runs synchronously in <head> so the first paint uses the saved theme.
 * Portal persists jh_portal_theme. Personal OmniDex persists jh_omnidex_theme.
 * The OS media query prefers-color-scheme: light is not applied.
 */
(function () {
  "use strict";

  var STORAGE_KEY = "jh_theme";
  var PORTAL_KEY = "jh_portal_theme";
  var OMNIDEX_KEY = "jh_omnidex_theme";
  /* id, label, swatch bg / accent / accent2 — previews only; palettes live in theme.css */
  var THEME_ORDER = [
    ["classic", "Classic", "#000000", "#3b9eff", "#e8913a"],
    ["dim", "Dim", "#12161c", "#5eb0ff", "#e8913a"],
    ["slate", "Slate", "#1a1d21", "#9ec0ee", "#e0a15c"],
    ["midnight", "Midnight", "#070b14", "#6cb6ff", "#e8913a"],
    ["forest", "Forest", "#101612", "#b6e7b0", "#e2b15a"],
    ["umber", "Umber", "#1a130c", "#e8913a", "#3dbf8a"],
    ["contrast", "Contrast", "#000000", "#8ecfff", "#f0c674"],
    ["light", "Light", "#f8fafc", "#0b63ce", "#c2410c"],
    ["offwhite", "Off-white", "#f2f1ed", "#0b63ce", "#9a3412"],
    ["paper", "Paper", "#f4efe4", "#1e3a8a", "#9a3412"],
    ["ink", "Ink", "#f7f7f5", "#0a3d91", "#7c2d12"],
    ["sample-navy", "Steel Navy", "#0a1628", "#5b8def", "#94a3b8"],
    ["sample-editorial", "Warm Editorial", "#f6f0e6", "#9a3412", "#78716c"],
    ["sample-focus", "Focus Contrast", "#000000", "#00e5ff", "#ffcc00"],
    ["sample-canopy", "Calm Canopy", "#0f1612", "#7dba6f", "#c4a574"],
    ["sample-saas", "Crisp SaaS", "#ffffff", "#2563eb", "#0f172a"],
    ["sample-forge", "Forge Charcoal", "#141414", "#f59e0b", "#a1a1aa"],
    ["sample-ocean", "Ocean Depth", "#061820", "#2dd4bf", "#38bdf8"],
    ["sample-sand", "Sandstone", "#f5f0e8", "#57534e", "#0d9488"],
    ["sample-signal", "Signal Accent", "#121212", "#ff6b00", "#e5e5e5"],
    ["sample-masculine", "Forge Saturated", "#0c0c0e", "#ef4444", "#14b8a6"],
    ["web-dropbox", "Dropbox-like", "#F7F5F2", "#0061FE", "#FF8C19"],
    ["web-lando", "Lando-like", "#111112", "#D2FF00", "#282C20"],
    ["web-carbon", "Carbon-like", "#161616", "#0f62fe", "#6f6f6f"],
    ["web-antd", "Ant-like", "#f5f5f5", "#1677ff", "#52c41a"],
    ["web-polaris", "Polaris-like", "#F6F6F7", "#008060", "#1A1A1A"],
    ["web-fluent", "Fluent-like", "#f3f2f1", "#0078D4", "#605e5c"],
    ["web-govuk", "GOV.UK-like", "#ffffff", "#1D70B8", "#0F7A52"],
    ["web-headspace", "Headspace-like", "#F9F4F2", "#FF7300", "#0061EF"],
    ["web-duolingo", "Duolingo-like", "#FFFFFF", "#58CC02", "#1CB0F6"],
    ["web-figma", "Figma-like", "#1E1E1E", "#A259FF", "#0ACF83"],
    ["v2-night", "Night Shift", "#08090A", "#5E6AD2", "#F7F8F8"],
    ["v2-ledger", "Ledger", "#F6F9FC", "#635BFF", "#0A2540"],
    ["v2-workspace", "Workspace", "#F7F6F3", "#37352F", "#2383E2"],
    ["v2-index", "Index", "#FFFFFF", "#BB1919", "#121212"],
    ["v2-encore", "Encore", "#121212", "#1ED760", "#FFFFFF"],
    ["v2-wire", "Wire", "#000000", "#FF9F1A", "#FFB000"],
    ["v2-host", "Host", "#F7F7F7", "#FF385C", "#222222"],
    ["v2-salmon", "Salmon", "#FFF1E5", "#990F3D", "#0D7680"],
    ["v2-tonal", "Tonal", "#0B57D0", "#D3E3FD", "#FFFFFF"],
    ["v2-signal", "Signal", "#FFE01B", "#241C15", "#007C89"]
  ];
  var THEMES = {
    classic: { bg: "#000000", scheme: "dark" },
    dim: { bg: "#12161c", scheme: "dark" },
    light: { bg: "#f8fafc", scheme: "light" },
    contrast: { bg: "#000000", scheme: "dark" },
    midnight: { bg: "#070b14", scheme: "dark" },
    offwhite: { bg: "#f2f1ed", scheme: "light" },
    umber: { bg: "#1a130c", scheme: "dark" },
    paper: { bg: "#f4efe4", scheme: "light" },
    slate: { bg: "#1a1d21", scheme: "dark" },
    forest: { bg: "#101612", scheme: "dark" },
    ink: { bg: "#f7f7f5", scheme: "light" },
    "sample-navy": { bg: "#0a1628", scheme: "dark" },
    "sample-editorial": { bg: "#f6f0e6", scheme: "light" },
    "sample-focus": { bg: "#000000", scheme: "dark" },
    "sample-canopy": { bg: "#0f1612", scheme: "dark" },
    "sample-saas": { bg: "#ffffff", scheme: "light" },
    "sample-forge": { bg: "#141414", scheme: "dark" },
    "sample-ocean": { bg: "#061820", scheme: "dark" },
    "sample-sand": { bg: "#f5f0e8", scheme: "light" },
    "sample-signal": { bg: "#121212", scheme: "dark" },
    "sample-masculine": { bg: "#0c0c0e", scheme: "dark" },
    "web-dropbox": { bg: "#F7F5F2", scheme: "light" },
    "web-lando": { bg: "#111112", scheme: "dark" },
    "web-carbon": { bg: "#161616", scheme: "dark" },
    "web-antd": { bg: "#f5f5f5", scheme: "light" },
    "web-polaris": { bg: "#F6F6F7", scheme: "light" },
    "web-fluent": { bg: "#f3f2f1", scheme: "light" },
    "web-govuk": { bg: "#ffffff", scheme: "light" },
    "web-headspace": { bg: "#FFFFFF", scheme: "light" },
    "web-duolingo": { bg: "#FFFFFF", scheme: "light" },
    "web-figma": { bg: "#1E1E1E", scheme: "dark" },
    "v2-night": { bg: "#08090A", scheme: "dark" },
    "v2-ledger": { bg: "#F6F9FC", scheme: "light" },
    "v2-workspace": { bg: "#FFFFFF", scheme: "light" },
    "v2-index": { bg: "#FFFFFF", scheme: "light" },
    "v2-encore": { bg: "#121212", scheme: "dark" },
    "v2-wire": { bg: "#000000", scheme: "dark" },
    "v2-host": { bg: "#F7F7F7", scheme: "light" },
    "v2-salmon": { bg: "#FFF1E5", scheme: "light" },
    "v2-tonal": { bg: "#F8FAFF", scheme: "light" },
    "v2-signal": { bg: "#FFFFFF", scheme: "light" }
  };

  function readKey(key) {
    try {
      return window.localStorage.getItem(key);
    } catch (_err) {
      return null;
    }
  }

  function isPortalPage() {
    var path = String(window.location && window.location.pathname || "/");
    return /\/portal(?:\.html)?\/?$/.test(path);
  }

  function storageKey() {
    return isPortalPage() ? PORTAL_KEY : OMNIDEX_KEY;
  }

  function normalize(theme) {
    if (theme === "dark") return "classic";
    if (theme && Object.prototype.hasOwnProperty.call(THEMES, theme)) return theme;
    return "classic";
  }

  function resolveTheme() {
    // Classic OmniDex black is the default on both shells.
    // Legacy jh_theme "light" still opens Light on the portal when no portal id is stored.
    var saved = readKey(storageKey());
    if (saved && (saved === "dark" || Object.prototype.hasOwnProperty.call(THEMES, saved))) {
      return normalize(saved);
    }
    if (isPortalPage() && readKey(STORAGE_KEY) === "light") return "light";
    return "classic";
  }

  function applySwatchVars(el, entry) {
    el.style.setProperty("--jh-sw0", entry[2]);
    el.style.setProperty("--jh-sw1", entry[3]);
    el.style.setProperty("--jh-sw2", entry[4]);
  }

  function makeSwatch() {
    var sw = document.createElement("span");
    sw.className = "jh-theme-swatch";
    sw.setAttribute("aria-hidden", "true");
    return sw;
  }

  function fillSelect(node) {
    var keep = node.value;
    var frag = document.createDocumentFragment();
    var i;
    for (i = 0; i < THEME_ORDER.length; i++) {
      var entry = THEME_ORDER[i];
      var opt = document.createElement("option");
      opt.value = entry[0];
      opt.textContent = entry[1];
      frag.appendChild(opt);
    }
    node.innerHTML = "";
    node.appendChild(frag);
    if (keep && node.querySelector('option[value="' + keep + '"]')) {
      node.value = keep;
    }
    applySwatchVars(node, THEME_ORDER[0]);
    for (i = 0; i < THEME_ORDER.length; i++) {
      if (THEME_ORDER[i][0] === (node.value || keep)) {
        applySwatchVars(node, THEME_ORDER[i]);
        break;
      }
    }
    node.classList.add("jh-theme-select");
  }

  function fillRadios(picker) {
    var keep = null;
    var pressed = picker.querySelector('[data-theme-choice][aria-pressed="true"]');
    if (pressed) keep = pressed.getAttribute("data-theme-choice");
    var frag = document.createDocumentFragment();
    var i;
    for (i = 0; i < THEME_ORDER.length; i++) {
      var entry = THEME_ORDER[i];
      var btn = document.createElement("button");
      btn.type = "button";
      btn.className = "jh-theme-choice";
      btn.setAttribute("data-theme-choice", entry[0]);
      btn.setAttribute("aria-pressed", "false");
      applySwatchVars(btn, entry);
      btn.appendChild(makeSwatch());
      var label = document.createElement("span");
      label.className = "jh-theme-choice-label";
      label.textContent = entry[1];
      btn.appendChild(label);
      frag.appendChild(btn);
    }
    picker.innerHTML = "";
    picker.appendChild(frag);
    picker.classList.add("jh-theme-picker");
    if (keep) {
      var on = picker.querySelector('[data-theme-choice="' + keep + '"]');
      if (on) on.setAttribute("aria-pressed", "true");
    }
  }

  function mountOmnidexPicker() {
    if (isPortalPage()) return;
    if (document.querySelector("[data-jh-theme-toggle]")) return;
    var host = document.getElementById("header-actions-cluster") || document.getElementById("header-actions");
    if (!host) return;
    var label = document.createElement("label");
    label.className = "omnidex-theme-label";
    var sw = makeSwatch();
    sw.className = "jh-theme-swatch jh-theme-swatch--select";
    label.appendChild(sw);
    var select = document.createElement("select");
    select.id = "omnidex-theme-toggle";
    select.setAttribute("data-jh-theme-toggle", "");
    select.setAttribute("aria-label", "Theme");
    label.appendChild(select);
    host.insertBefore(label, host.firstChild);
  }

  function ensureChoices() {
    mountOmnidexPicker();
    var selects = document.querySelectorAll("select[data-jh-theme-toggle]");
    var i;
    for (i = 0; i < selects.length; i++) fillSelect(selects[i]);
    var picker = document.getElementById("portal-settings-themes");
    if (picker) fillRadios(picker);
  }

  function syncSelectSwatch(node, theme) {
    var i;
    for (i = 0; i < THEME_ORDER.length; i++) {
      if (THEME_ORDER[i][0] === theme) {
        applySwatchVars(node, THEME_ORDER[i]);
        var host = node.closest("label");
        var sw = host && host.querySelector(".jh-theme-swatch");
        if (sw) applySwatchVars(sw, THEME_ORDER[i]);
        break;
      }
    }
  }

  function updatePickers(theme) {
    var nodes = document.querySelectorAll("[data-jh-theme-toggle]");
    for (var i = 0; i < nodes.length; i++) {
      var node = nodes[i];
      if (node.tagName === "SELECT") {
        if (node.querySelector('option[value="' + theme + '"]')) node.value = theme;
        syncSelectSwatch(node, theme);
        continue;
      }
      var nextLabel = theme === "light" ? "Switch to classic" : "Switch to light";
      node.setAttribute("aria-label", nextLabel);
      node.setAttribute("title", nextLabel);
      node.setAttribute("aria-pressed", theme === "light" ? "true" : "false");
      var textEl = node.querySelector("[data-jh-theme-label]");
      if (textEl) textEl.textContent = theme === "classic" || theme === "dark" ? "Light" : "Dark";
    }
  }

  function applyTheme(theme) {
    var clean = normalize(theme);
    var spec = THEMES[clean];
    var root = document.documentElement;
    root.setAttribute("data-theme", clean);
    root.style.colorScheme = spec.scheme;
    root.style.background = spec.bg;

    var metaScheme = document.querySelector('meta[name="color-scheme"]');
    if (metaScheme) metaScheme.setAttribute("content", spec.scheme);
    var metaColor = document.querySelector('meta[name="theme-color"]');
    if (metaColor) metaColor.setAttribute("content", spec.bg);

    updatePickers(clean);
    try {
      window.dispatchEvent(
        new CustomEvent("jh-theme-change", { detail: { theme: clean } })
      );
    } catch (_err) {
      // ignore
    }
    return clean;
  }

  function setTheme(theme) {
    var clean = normalize(theme);
    try {
      window.localStorage.setItem(storageKey(), clean);
      if (isPortalPage()) {
        window.localStorage.setItem(STORAGE_KEY, THEMES[clean].scheme === "light" ? "light" : "dark");
      }
    } catch (_err) {
      // ignore
    }
    return applyTheme(clean);
  }

  function toggleTheme() {
    var cur = document.documentElement.getAttribute("data-theme") || resolveTheme();
    return setTheme(cur === "light" ? "classic" : "light");
  }

  function bindPickers() {
    ensureChoices();
    var nodes = document.querySelectorAll("[data-jh-theme-toggle]");
    for (var i = 0; i < nodes.length; i++) {
      var node = nodes[i];
      if (node.dataset.jhThemeBound === "1") continue;
      node.dataset.jhThemeBound = "1";
      if (node.tagName === "SELECT") {
        node.addEventListener("change", function (e) {
          setTheme(e.target.value);
        });
      } else {
        node.addEventListener("click", function (e) {
          e.preventDefault();
          toggleTheme();
        });
      }
    }
    updatePickers(document.documentElement.getAttribute("data-theme") || resolveTheme());
  }

  applyTheme(resolveTheme());

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", bindPickers);
  } else {
    bindPickers();
  }

  window.addEventListener("storage", function (e) {
    if (!e) return;
    if (e.key === storageKey() || (isPortalPage() && e.key === STORAGE_KEY)) {
      applyTheme(resolveTheme());
    }
  });

  window.JHTheme = {
    STORAGE_KEY: STORAGE_KEY,
    PORTAL_KEY: PORTAL_KEY,
    OMNIDEX_KEY: OMNIDEX_KEY,
    THEMES: THEMES,
    ORDER: THEME_ORDER,
    get: function () {
      return document.documentElement.getAttribute("data-theme") || resolveTheme();
    },
    set: setTheme,
    toggle: toggleTheme,
    apply: applyTheme,
    bind: bindPickers,
    isPortalPage: isPortalPage
  };
})();
