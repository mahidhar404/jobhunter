/**
 * OmniDex beta flags. localStorage key `omnidex-beta`:
 * { enabled, liveFlowDemo, autofill, widgets }.
 * Master off hides Experimental and every beta surface.
 * The badge text is exactly "beta".
 * Groups map onto existing data-beta-feature ids:
 *   liveFlowDemo → live-flow, pipeline-demo
 *   autofill     → autofill-play
 *   widgets      → hive, market-explorer, market-intel, applicant-lab
 */
(function () {
  "use strict";

  var LS_KEY = "omnidex-beta";
  var LS_MASTER_OLD = "omnidex.beta.master";
  var LS_FEATURES_OLD = "omnidex.beta.features";

  var GROUPS = {
    liveFlowDemo: ["live-flow", "pipeline-demo"],
    autofill: ["autofill-play"],
    widgets: ["hive", "market-explorer", "market-intel", "applicant-lab"],
  };

  var buildDefaultMaster = false;
  var masterOn = false;
  var groups = { liveFlowDemo: true, autofill: true, widgets: true };
  var listeners = [];
  var uiWired = false;

  function groupForFeature(featureId) {
    var name;
    for (name in GROUPS) {
      if (Object.prototype.hasOwnProperty.call(GROUPS, name) && GROUPS[name].indexOf(featureId) !== -1) {
        return name;
      }
    }
    if (Object.prototype.hasOwnProperty.call(GROUPS, featureId)) return featureId;
    return null;
  }

  function groupOn(name) {
    if (!Object.prototype.hasOwnProperty.call(groups, name)) return true;
    return !!groups[name];
  }

  function featureEnabled(featureId) {
    if (!masterOn) return false;
    var name = groupForFeature(featureId);
    if (!name) return false;
    return groupOn(name);
  }

  function readJson(key) {
    try {
      var raw = localStorage.getItem(key);
      if (!raw) return null;
      var parsed = JSON.parse(raw);
      if (parsed && typeof parsed === "object") return parsed;
    } catch (_) {
      /* ignore */
    }
    return null;
  }

  function groupFromOld(features, ids) {
    var seen = false;
    var anyOn = false;
    var i;
    for (i = 0; i < ids.length; i += 1) {
      if (Object.prototype.hasOwnProperty.call(features, ids[i])) {
        seen = true;
        if (features[ids[i]]) anyOn = true;
      }
    }
    if (!seen) return true;
    return anyOn;
  }

  function loadState() {
    var current = readJson(LS_KEY);
    if (current && (current.enabled === true || current.enabled === false)) {
      return {
        explicit: true,
        enabled: !!current.enabled,
        liveFlowDemo: current.liveFlowDemo !== false,
        autofill: current.autofill !== false,
        widgets: current.widgets !== false,
      };
    }
    var explicit = false;
    var enabled = false;
    try {
      var oldMaster = localStorage.getItem(LS_MASTER_OLD);
      if (oldMaster === "1" || oldMaster === "0") {
        explicit = true;
        enabled = oldMaster === "1";
      }
    } catch (_) {
      /* ignore */
    }
    var oldFeatures = readJson(LS_FEATURES_OLD) || {};
    return {
      explicit: explicit,
      enabled: enabled,
      liveFlowDemo: groupFromOld(oldFeatures, GROUPS.liveFlowDemo),
      autofill: groupFromOld(oldFeatures, GROUPS.autofill),
      widgets: groupFromOld(oldFeatures, GROUPS.widgets),
    };
  }

  function persist() {
    try {
      localStorage.setItem(
        LS_KEY,
        JSON.stringify({
          enabled: !!masterOn,
          liveFlowDemo: groupOn("liveFlowDemo"),
          autofill: groupOn("autofill"),
          widgets: groupOn("widgets"),
        })
      );
    } catch (_) {
      /* ignore */
    }
  }

  function notify() {
    listeners.forEach(function (fn) {
      try {
        fn();
      } catch (_) {
        /* ignore */
      }
    });
  }

  function applyBetaBadge() {
    document.querySelectorAll("[data-jh-beta]").forEach(function (el) {
      el.textContent = "beta";
      if (masterOn) {
        el.classList.add("is-on");
        el.removeAttribute("hidden");
      } else {
        el.classList.remove("is-on");
        el.setAttribute("hidden", "");
      }
    });
    document.querySelectorAll("[data-jh-instance], .instance-cue").forEach(function (el) {
      el.setAttribute("hidden", "");
      el.textContent = "";
    });
  }

  function applyBetaNodes() {
    document.querySelectorAll("[data-beta-feature]").forEach(function (el) {
      var id = el.getAttribute("data-beta-feature");
      var on = featureEnabled(id);
      if (on) {
        el.removeAttribute("hidden");
        el.style.removeProperty("display");
      } else {
        el.setAttribute("hidden", "");
        el.style.display = "none";
      }
    });
  }

  function syncToggleControls() {
    var masterEl = document.getElementById("beta-master-toggle");
    if (masterEl) masterEl.checked = !!masterOn;
    var section = document.getElementById("beta-experimental");
    if (section) {
      if (masterOn) section.removeAttribute("hidden");
      else section.setAttribute("hidden", "");
    }
    document.querySelectorAll("[data-beta-group]").forEach(function (row) {
      var name = row.getAttribute("data-beta-group");
      var inp = row.querySelector('input[type="checkbox"]');
      if (!inp || !name) return;
      inp.checked = groupOn(name);
      inp.disabled = !masterOn;
      row.classList.toggle("brand-beta-disabled", !masterOn);
    });
  }

  function apply() {
    applyBetaBadge();
    applyBetaNodes();
    syncToggleControls();
    if (!featureEnabled("live-flow") && typeof window.setMainView === "function") {
      try {
        window.setMainView("cases");
      } catch (_) {
        /* app not ready */
      }
    }
    notify();
  }

  function setMaster(on) {
    masterOn = !!on;
    persist();
    apply();
  }

  function setGroup(name, on) {
    if (!masterOn || !Object.prototype.hasOwnProperty.call(GROUPS, name)) return;
    groups[name] = !!on;
    persist();
    apply();
  }

  function wireMenuControls() {
    if (uiWired) return;
    var masterEl = document.getElementById("beta-master-toggle");
    if (!masterEl) return;
    uiWired = true;

    masterEl.addEventListener("change", function () {
      setMaster(masterEl.checked);
    });
    masterEl.addEventListener("click", function (e) {
      e.stopPropagation();
    });

    document.querySelectorAll("[data-beta-group]").forEach(function (row) {
      var inp = row.querySelector('input[type="checkbox"]');
      var name = row.getAttribute("data-beta-group");
      if (!inp || !name) return;
      inp.addEventListener("change", function () {
        setGroup(name, inp.checked);
      });
      inp.addEventListener("click", function (e) {
        e.stopPropagation();
      });
      row.addEventListener("click", function (e) {
        e.stopPropagation();
      });
    });
  }

  function initFromBuild(data) {
    buildDefaultMaster = !!(data && data.beta === true);
    var state = loadState();
    masterOn = state.explicit ? state.enabled : !!buildDefaultMaster;
    groups = {
      liveFlowDemo: state.liveFlowDemo !== false,
      autofill: state.autofill !== false,
      widgets: state.widgets !== false,
    };
    wireMenuControls();
    persist();
    apply();
  }

  function subscribe(fn) {
    if (typeof fn !== "function") return function () {};
    listeners.push(fn);
    return function () {
      listeners = listeners.filter(function (f) {
        return f !== fn;
      });
    };
  }

  window.OmniDexBeta = {
    isOn: featureEnabled,
    apply: apply,
    subscribe: subscribe,
    masterOn: function () {
      return !!masterOn;
    },
    initFromBuild: initFromBuild,
  };

  try {
    fetch("/api/build", { credentials: "same-origin", cache: "no-store" })
      .then(function (r) {
        return r.ok ? r.json() : null;
      })
      .then(function (data) {
        initFromBuild(data || {});
      })
      .catch(function () {
        initFromBuild({});
      });
  } catch (_) {
    initFromBuild({});
  }
})();
