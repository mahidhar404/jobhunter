/* Filter-following job map. Leaflet + OpenStreetMap tiles. No API key.
   Clustering is on so a country centroid of thousands of jobs stays one bubble.
   Click a bubble or pin for the jobs under it. The list is whatever the caller
   passes — portal and OmniDex pass the already-filtered queue. */
(function (root) {
  "use strict";

  var opened = false;
  var bound = null;
  var onSelect = null;
  var map = null;
  var tiles = null;
  var tileKind = "";
  var cluster = null;
  var panel = null;
  var lastFitKey = "";
  var lastPaintKey = "";
  var pendingFit = null;
  var openT0 = 0;
  var lastOpenMs = null;
  var painting = false;
  var paintTimer = null;
  var latestJobs = [];
  var themeObs = null;
  var hoverPopup = null;
  var hoverAnchor = null;
  var hoverCloseTimer = null;
  var hoverMarkers = [];
  var hoverShown = 8;
  var PAGE = 8;

  var LIGHT = { light: 1, offwhite: 1 };
  /* No API key. Tile URL is the one the OSMF tile policy requires:
     https://operations.osmfoundation.org/policies/tiles/
     Same URL the Leaflet.markercluster realworld example uses.
     CARTO's raster basemaps paint "API KEY REQUIRED" unless a key is on
     the tile URL (required since 25 Sep 2026). Dark themes
     invert only the tile pane so we do not switch to a keyed dark basemap. */
  var OSM_TILES = "https://tile.openstreetmap.org/{z}/{x}/{y}.png";
  var ATTR = '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors';

  function $(id) { return document.getElementById(id); }

  function paperTheme() {
    var t = document.documentElement.getAttribute("data-theme") || "";
    return !!LIGHT[t];
  }

  function viewOn() {
    // /portal and /portal?view=list are the Open list. Only view=map is the map.
    return /(?:^|[?&])view=map(?:&|$)/.test(root.location.search || "");
  }

  function setView(on, mode) {
    if (mode === "none" || !root.history || !root.URL) return;
    var url;
    try { url = new URL(root.location.href); } catch (err) { return; }
    if (on) url.searchParams.set("view", "map");
    else url.searchParams.delete("view");
    var next = url.pathname + url.search + url.hash;
    var cur = root.location.pathname + root.location.search + root.location.hash;
    if (next === cur) return;
    var state = { jobsMap: !!on };
    if (mode === "replace") root.history.replaceState(state, "", next);
    else root.history.pushState(state, "", next);
  }

  function setPressed(on) {
    var btn = $("map-toggle");
    if (!btn) return;
    btn.setAttribute("aria-pressed", on ? "true" : "false");
  }

  function ensurePanel() {
    if (panel) return panel;
    var host = $("queue-pane") || document.body;
    panel = document.createElement("section");
    panel.className = "jobs-map-panel";
    panel.id = "jobs-map-panel";
    panel.setAttribute("role", "region");
    panel.setAttribute("aria-label", "Job map");
    panel.hidden = true;
    panel.innerHTML =
      '<div class="jobs-map-frame">' +
        '<div class="jobs-map-stage">' +
          '<div class="jobs-map-canvas" id="jobs-map-canvas"></div>' +
          '<p class="jobs-map-empty" id="jobs-map-empty" hidden></p>' +
        "</div>" +
        '<aside class="jobs-map-drawer" id="jobs-map-drawer" hidden aria-label="Jobs at this pin">' +
          '<div class="jobs-map-drawer-bar">' +
            '<strong id="jobs-map-drawer-title">Jobs</strong>' +
            '<button type="button" class="jobs-map-drawer-close" id="jobs-map-drawer-close">Close list</button>' +
          "</div>" +
          '<div class="jobs-map-drawer-list" id="jobs-map-drawer-list"></div>' +
        "</aside>" +
      "</div>";
    host.appendChild(panel);
    $("jobs-map-drawer-close").addEventListener("click", function () { hideDrawer(); });
    return panel;
  }

  function hideDrawer() {
    var drawer = $("jobs-map-drawer");
    if (drawer) drawer.hidden = true;
  }

  function showDrawer(items) {
    var drawer = $("jobs-map-drawer");
    var title = $("jobs-map-drawer-title");
    var list = $("jobs-map-drawer-list");
    if (!drawer || !list || !title) return;
    var n = items.length;
    title.textContent = n === 1 ? "1 job" : (n + " jobs");
    list.textContent = "";
    var cap = 80;
    var shown = Math.min(cap, n);
    for (var i = 0; i < shown; i++) {
      var item = items[i] || {};
      var job = item.job || {};
      var geo = item.geo || {};
      var btn = document.createElement("button");
      btn.type = "button";
      btn.className = "jobs-map-job";
      var heading = document.createElement("span");
      heading.className = "jobs-map-job-title";
      heading.textContent = job.title || "Untitled";
      var meta = document.createElement("span");
      meta.className = "jobs-map-job-meta";
      var bits = [];
      if (job.company) bits.push(String(job.company));
      if (job.location) bits.push(String(job.location));
      if (geo.precision) bits.push(geo.precision);
      meta.textContent = bits.join(" · ");
      if (meta.textContent) meta.title = meta.textContent;
      btn.appendChild(heading);
      btn.appendChild(meta);
      (function (id) {
        btn.addEventListener("click", function () {
          if (typeof onSelect === "function") onSelect(id);
        });
      })(job.id);
      list.appendChild(btn);
    }
    if (n > cap) {
      var more = document.createElement("p");
      more.className = "jobs-map-more";
      more.textContent = "Showing " + cap + " of " + n + ".";
      list.appendChild(more);
    }
    drawer.hidden = false;
  }

  function esc(s) {
    return String(s == null ? "" : s)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;");
  }

  function jobHref(id) {
    return "/portal?job=" + encodeURIComponent(id || "");
  }

  function payLabel(job) {
    var lo = Number(job && job.salary_min);
    var hi = Number(job && job.salary_max);
    var loOk = isFinite(lo) && lo > 0;
    var hiOk = isFinite(hi) && hi > 0;
    if (!loOk && !hiOk) return "";
    function k(n) {
      var v = n / 1000;
      var nearest = Math.round(v);
      return "$" + (Math.abs(v - nearest) < 0.05 ? nearest : Math.round(v * 10) / 10) + "K";
    }
    if (loOk && hiOk && lo !== hi) return k(lo) + "–" + k(hi);
    return k(loOk ? lo : hi);
  }

  function modeLabel(job) {
    var m = String((job && (job.work_mode || job.work_mode_fallback)) || "").toLowerCase();
    if (m === "remote") return "Remote";
    if (m === "hybrid") return "Hybrid";
    if (m === "onsite") return "In-person";
    var loc = String((job && job.location) || "");
    if (/\bremote\b/i.test(loc)) return "Remote";
    if (/\bhybrid\b/i.test(loc)) return "Hybrid";
    return "";
  }

  function sourceLabel(job) {
    if (job && job.source_names && job.source_names.length) return String(job.source_names[0] || "");
    return job && job.source ? String(job.source) : "";
  }

  function jobChips(job) {
    var chips = [];
    function add(cls, label) {
      if (!label) return;
      chips.push('<span class="tag ' + cls + '">' + esc(label) + "</span>");
    }
    add("work-mode mode-tag", modeLabel(job));
    if (job.min_yoe != null && job.min_yoe !== "" && !isNaN(Number(job.min_yoe))) {
      add("yoe", String(Number(job.min_yoe)) + "+");
    }
    add("salary", payLabel(job));
    var kind = String((job && job.apply_kind) || "").toLowerCase().replace(/-/g, "_");
    if (job.easy_apply || kind === "easy_apply") add("easy-apply", "Easy Apply");
    else if (kind === "direct" || job.apply_resolved) add("apply-direct", "Direct apply");
    if (job.jd_incomplete || job.has_description === false) add("incomplete-jd", "Incomplete JD");
    add("source", sourceLabel(job));
    if (!chips.length) return "";
    return '<span class="jobs-map-card-chips">' + chips.join("") + "</span>";
  }

  function rowHtml(job) {
    var company = job.company ? String(job.company) : "";
    var where = job.location ? String(job.location) : "";
    var plain = company;
    if (where) plain += (plain ? " · " : "") + where;
    var html = '<a class="jobs-map-card-job" href="' + jobHref(job.id) + '" target="_blank" rel="noopener noreferrer">';
    html += '<span class="jobs-map-card-title">' + esc(job.title || "Untitled") + "</span>";
    if (plain) {
      html += '<span class="jobs-map-card-meta" title="' + esc(plain).replace(/"/g, "&quot;") + '">' + esc(plain) + "</span>";
    }
    html += jobChips(job);
    html += "</a>";
    return html;
  }

  function footHtml(total, shown) {
    if (total <= shown) {
      return total > PAGE ? '<p class="jobs-map-card-done">That\u2019s all</p>' : "";
    }
    return '<button type="button" class="jobs-map-load-more">Load more</button>';
  }

  function cardHtml(markers, shown) {
    var total = markers.length;
    var n = Math.min(shown || PAGE, total);
    var html = '<div class="jobs-map-card" role="dialog" aria-label="' + total + (total === 1 ? " job" : " jobs") + '">';
    html += '<div class="jobs-map-card-head"><span>' + total + (total === 1 ? " job" : " jobs") + "</span></div>";
    html += '<div class="jobs-map-card-list">';
    for (var i = 0; i < n; i++) {
      var job = (markers[i].options && markers[i].options.job) || markers[i].job || {};
      html += rowHtml(job);
    }
    html += "</div>";
    html += '<div class="jobs-map-card-foot">' + footHtml(total, n) + "</div>";
    html += "</div>";
    return html;
  }

  function bindLoadMore(el) {
    if (!el) return;
    var btn = el.querySelector(".jobs-map-load-more");
    if (!btn || btn._jobsMore) return;
    btn._jobsMore = true;
    btn.addEventListener("click", function (e) {
      e.preventDefault();
      e.stopPropagation();
      hoverShown += PAGE;
      var list = el.querySelector(".jobs-map-card-list");
      var foot = el.querySelector(".jobs-map-card-foot");
      if (!list || !foot) return;
      var prev = list.scrollTop;
      var n = Math.min(hoverShown, hoverMarkers.length);
      var html = "";
      for (var i = 0; i < n; i++) {
        var job = (hoverMarkers[i].options && hoverMarkers[i].options.job) || {};
        html += rowHtml(job);
      }
      list.innerHTML = html;
      list.scrollTop = prev;
      foot.innerHTML = footHtml(hoverMarkers.length, n);
      bindLoadMore(el);
      releasePopupClip();
      if (hoverAnchor && hoverAnchor.getLatLng) placePopup(hoverAnchor.getLatLng());
      else if (hoverPopup) placePopup(hoverPopup.getLatLng());
    });
  }

  function releasePopupClip() {
    if (!hoverPopup || !hoverPopup._contentNode) return;
    var node = hoverPopup._contentNode;
    node.style.height = "auto";
    node.style.maxHeight = "none";
    node.style.overflow = "visible";
  }

  function scheduleHoverClose() {
    if (hoverCloseTimer) clearTimeout(hoverCloseTimer);
    hoverCloseTimer = setTimeout(function () {
      hoverCloseTimer = null;
      if (hoverPopup && map) map.closePopup(hoverPopup);
      hoverAnchor = null;
    }, 420);
  }

  function bindHoverPopup(el) {
    if (!el || el._jobsHover) return;
    el._jobsHover = true;
    el.addEventListener("mouseenter", function () {
      if (hoverCloseTimer) clearTimeout(hoverCloseTimer);
      hoverCloseTimer = null;
    });
    el.addEventListener("mouseleave", scheduleHoverClose);
    if (root.L && L.DomEvent) {
      L.DomEvent.disableClickPropagation(el);
      L.DomEvent.disableScrollPropagation(el);
    }
  }

  function placePopup(latlng) {
    if (!map || !hoverPopup || !latlng) return;
    var el = hoverPopup.getElement();
    if (!el) return;
    var card = el.querySelector(".jobs-map-card");
    var list = el.querySelector(".jobs-map-card-list");
    if (card) card.style.maxHeight = "";
    if (list) list.style.maxHeight = "";
    var size = map.getSize();
    var pt = map.latLngToContainerPoint(latlng);
    var margin = 12;
    var w = el.offsetWidth || 320;
    var h = el.offsetHeight || 240;
    var above = pt.y - margin;
    var below = size.y - pt.y - margin;
    var leftRoom = pt.x - margin;
    var rightRoom = size.x - pt.x - margin;
    var mode = above >= h || above >= below ? "above" : "below";
    if (above < 160 && below < 160) mode = rightRoom >= leftRoom ? "right" : "left";
    var room = mode === "below" ? below : mode === "above" ? above : Math.max(above, below);
    room = Math.max(140, Math.min(room - 8, size.y - 16));
    if (card) card.style.maxHeight = room + "px";
    if (list) list.style.maxHeight = Math.max(72, room - 92) + "px";
    w = el.offsetWidth || w;
    h = el.offsetHeight || Math.min(room, h);
    var dx = 0;
    var dy = -16;
    function shiftX() {
      var overflowLeft = margin - (pt.x + dx - w / 2);
      var overflowRight = (pt.x + dx + w / 2) - (size.x - margin);
      if (overflowLeft > 0) dx += overflowLeft;
      else if (overflowRight > 0) dx -= overflowRight;
    }
    if (mode === "below") dy = h + 20;
    else if (mode === "right") {
      dx = Math.round(w / 2) + 22;
      dy = Math.round(h / 2);
    } else if (mode === "left") {
      dx = -Math.round(w / 2) - 22;
      dy = Math.round(h / 2);
    }
    if (mode === "above" || mode === "below") shiftX();
    hoverPopup.options.offset = L.point(dx, dy);
    el.classList.toggle("jobs-map-pop-below", mode === "below");
    el.classList.toggle("jobs-map-pop-side", mode === "left" || mode === "right");
    hoverPopup.setLatLng(latlng);
  }

  function armPopup(anchor, latlng, markers) {
    if (!map || !root.L) return;
    if (hoverCloseTimer) clearTimeout(hoverCloseTimer);
    hoverCloseTimer = null;
    var same = hoverAnchor === anchor && hoverPopup && hoverPopup.isOpen && hoverPopup.isOpen();
    hoverAnchor = anchor;
    if (!same) {
      hoverMarkers = markers || [];
      hoverShown = PAGE;
    }
    if (!hoverPopup) {
      hoverPopup = L.popup({
        closeButton: false,
        autoPan: false,
        autoClose: false,
        closeOnClick: false,
        className: "jobs-map-card-popup",
        maxWidth: 360,
        minWidth: 260,
        offset: [0, -14]
      });
    }
    if (!same) hoverPopup.setLatLng(latlng).setContent(cardHtml(hoverMarkers, hoverShown));
    else hoverPopup.setLatLng(latlng);
    if (!map.hasLayer(hoverPopup)) hoverPopup.openOn(map);
    var el = hoverPopup.getElement();
    bindHoverPopup(el);
    bindLoadMore(el);
    releasePopupClip();
    placePopup(latlng);
  }

  function zoomCluster(layer) {
    if (!map || !layer) return;
    var count = layer.getChildCount ? layer.getChildCount() : 0;
    var bounds = layer.getBounds ? layer.getBounds() : null;
    var tiny = false;
    if (bounds && bounds.getNorthEast && bounds.getSouthWest) {
      tiny = bounds.getNorthEast().distanceTo(bounds.getSouthWest()) < 1200;
    }
    if (tiny && count > 0 && count <= 30 && layer.spiderfy) {
      layer.spiderfy();
      return;
    }
    if (bounds) {
      map.fitBounds(bounds.pad(0.35), {
        padding: [36, 36],
        maxZoom: Math.min(map.getMaxZoom(), Math.max(map.getZoom() + 2, 8)),
        animate: true
      });
    }
  }

  function pinIcon(precision) {
    return L.divIcon({
      className: "jobs-map-pin jobs-map-pin-" + (precision || "country"),
      iconSize: [14, 14],
      iconAnchor: [7, 7]
    });
  }

  function clusterIcon(layer) {
    var count = layer.getChildCount();
    var size = count < 10 ? "small" : (count < 100 ? "medium" : "large");
    return L.divIcon({
      html: "<div><span>" + count + "</span></div>",
      className: "marker-cluster marker-cluster-" + size,
      iconSize: [40, 40]
    });
  }

  function applyTiles() {
    if (!map || !root.L) return;
    var dark = !paperTheme();
    if (!tiles) {
      tileKind = "osm";
      tiles = L.tileLayer(OSM_TILES, {
        attribution: ATTR,
        maxZoom: 19,
        noWrap: true
      });
      tiles.addTo(map);
    }
    var canvas = $("jobs-map-canvas");
    if (canvas) canvas.classList.toggle("jobs-map-dark", dark);
  }

  function ensureMap() {
    if (map || !root.L) return map;
    ensurePanel();
    map = L.map("jobs-map-canvas", {
      worldCopyJump: false,
      zoomSnap: 0.1,
      zoomDelta: 1,
      wheelPxPerZoomLevel: 32,
      touchZoom: true,
      scrollWheelZoom: true,
      minZoom: 1,
      maxZoom: 18,
      zoomControl: true
    });
    sharpenPinch(map);
    map.setView([20, 0], 2);
    applyTiles();
    cluster = L.markerClusterGroup({
      chunkedLoading: true,
      chunkInterval: 32,
      chunkDelay: 0,
      maxClusterRadius: 50,
      spiderfyOnMaxZoom: false,
      showCoverageOnHover: false,
      zoomToBoundsOnClick: false,
      animate: false,
      removeOutsideVisibleBounds: true,
      chunkProgress: function (done, total) {
        if (done !== total) return;
        if (pendingFit) fitToMarkers(pendingFit, true);
        painting = false;
        noteOpen();
      },
      iconCreateFunction: clusterIcon
    });
    cluster.on("clustermouseover", function (ev) {
      var layer = ev.layer;
      armPopup(layer, layer.getLatLng(), layer.getAllChildMarkers());
    });
    cluster.on("clustermouseout", scheduleHoverClose);
    cluster.on("clusterclick", function (ev) {
      var layer = ev.layer;
      var open = hoverPopup && hoverPopup.isOpen && hoverPopup.isOpen() && hoverAnchor === layer;
      if (!open) {
        armPopup(layer, layer.getLatLng(), layer.getAllChildMarkers());
        return;
      }
      zoomCluster(layer);
    });
    cluster.on("mouseover", function (ev) {
      var layer = ev.layer;
      if (!layer || !layer.getLatLng || layer.getAllChildMarkers) return;
      armPopup(layer, layer.getLatLng(), [layer]);
    });
    cluster.on("mouseout", function (ev) {
      if (ev.layer && ev.layer.getAllChildMarkers) return;
      scheduleHoverClose();
    });
    cluster.on("click", function (ev) {
      var layer = ev.layer;
      if (!layer || !layer.getLatLng || layer.getAllChildMarkers) return;
      var open = hoverPopup && hoverPopup.isOpen && hoverPopup.isOpen() && hoverAnchor === layer;
      if (!open) armPopup(layer, layer.getLatLng(), [layer]);
    });
    map.addLayer(cluster);
    map.on("click", function () {
      if (hoverPopup && map) map.closePopup(hoverPopup);
      hoverAnchor = null;
    });
    if (!themeObs && root.MutationObserver) {
      themeObs = new MutationObserver(function () { applyTiles(); });
      themeObs.observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
    }
    return map;
  }

  function fitToMarkers(latlngs, force) {
    if (!map || !latlngs || !latlngs.length) return;
    pendingFit = latlngs;
    var b = L.latLngBounds(latlngs);
    if (!b.isValid()) return;
    var key = [
      latlngs.length,
      b.getSouth().toFixed(2),
      b.getWest().toFixed(2),
      b.getNorth().toFixed(2),
      b.getEast().toFixed(2)
    ].join(":");
    function go() {
      if (!map) return false;
      var size = map.getSize();
      if (!size || size.x < 80 || size.y < 80) return false;
      map.invalidateSize({ animate: false });
      map.fitBounds(b, { padding: [48, 48], maxZoom: 10, animate: false });
      return true;
    }
    if (!force && key === lastFitKey && map.getSize().y >= 80) return;
    if (go()) lastFitKey = key;
    requestAnimationFrame(function () { if (go()) lastFitKey = key; });
    setTimeout(function () { if (go()) lastFitKey = key; }, 80);
    setTimeout(function () { if (go()) lastFitKey = key; }, 320);
  }

  function nowMs() {
    return root.performance && root.performance.now ? root.performance.now() : Date.now();
  }

  function noteOpen() {
    if (!openT0) return;
    lastOpenMs = Math.round(nowMs() - openT0);
    openT0 = 0;
  }

  function paintKey(jobs) {
    var h = 2166136261;
    var n = jobs ? jobs.length : 0;
    for (var i = 0; i < n; i++) {
      var job = jobs[i] || {};
      var s = String(job.id || "") + "\n" + String(job.location || "");
      for (var c = 0; c < s.length; c++) {
        h ^= s.charCodeAt(c);
        h = Math.imul(h, 16777619);
      }
    }
    return n + ":" + (h >>> 0);
  }

  function sharpenPinch(m) {
    var tz = m && m.touchZoom;
    if (!tz || tz._jhSharp) return;
    tz._jhSharp = true;
    var gain = 2;
    var orig = tz._onTouchMove;
    tz._onTouchMove = function (ev) {
      orig.call(this, ev);
      if (!this._zooming || this._startZoom == null || this._zoom == null || !this._map) return;
      var boosted = this._map._limitZoom(this._startZoom + (this._zoom - this._startZoom) * gain);
      if (Math.abs(boosted - this._zoom) < 0.001) return;
      this._zoom = boosted;
      if (this._center) this._map._move(this._center, boosted);
    };
  }

  function layersLatLngs() {
    if (!cluster || !cluster.getLayers) return [];
    var layers = cluster.getLayers() || [];
    var out = [];
    for (var i = 0; i < layers.length; i++) {
      var ll = layers[i] && layers[i].getLatLng && layers[i].getLatLng();
      if (ll) out.push([ll.lat, ll.lng]);
    }
    return out;
  }

  function refreshVisible() {
    if (!map) return;
    map.invalidateSize({ animate: false });
    var latlngs = pendingFit && pendingFit.length ? pendingFit : layersLatLngs();
    if (latlngs.length) fitToMarkers(latlngs, true);
    if (cluster && typeof cluster.refreshClusters === "function") {
      try { cluster.refreshClusters(); } catch (err) {}
    }
  }

  function paint(jobs) {
    ensurePanel();
    var empty = $("jobs-map-empty");
    var geoApi = root.JobsGeo;
    if (!root.L || !geoApi) {
      if (empty) {
        empty.hidden = false;
        empty.textContent = "Map library failed to load.";
      }
      return;
    }
    var list = jobs || [];
    var key = paintKey(list);
    // Same job set: still invalidate + fit. Closing the panel sets display:none;
    // markercluster removeOutsideVisibleBounds can drop icons until the map
    // has a real size again. Skipping that left an empty pane after toggle.
    if (key === lastPaintKey && !painting && cluster && cluster.getLayers && cluster.getLayers().length) {
      refreshVisible();
      noteOpen();
      return;
    }
    var plotted = geoApi.plotJobs(list);
    if (empty) {
      if (!plotted.located.length) {
        empty.hidden = false;
        empty.textContent = !plotted.total
          ? "No jobs match the current filters."
          : (plotted.total + " match the filters, and none have a plottable location.");
      } else {
        empty.hidden = true;
        empty.textContent = "";
      }
    }
    ensureMap();
    if (!cluster) return;
    lastPaintKey = key;
    painting = true;
    if (hoverPopup && map) map.closePopup(hoverPopup);
    hoverAnchor = null;
    hideDrawer();
    cluster.clearLayers();
    var markers = [];
    var bounds = [];
    for (var i = 0; i < plotted.located.length; i++) {
      var item = plotted.located[i];
      var geo = item.geo;
      var job = item.job || {};
      var marker = L.marker([geo.lat, geo.lon], {
        icon: pinIcon(geo.precision),
        title: job.title || "Job",
        job: job,
        geo: geo
      });
      markers.push(marker);
      bounds.push([geo.lat, geo.lon]);
    }
    cluster.addLayers(markers);
    fitToMarkers(bounds);
    if (!markers.length) {
      painting = false;
      noteOpen();
    }
  }

  function setJobs(jobs, opts) {
    latestJobs = jobs || [];
    if (opts && typeof opts.onSelect === "function") onSelect = opts.onSelect;
    if (!opened) return;
    if (opts && opts.immediate) {
      if (paintTimer) clearTimeout(paintTimer);
      paintTimer = null;
      paint(latestJobs);
      return;
    }
    if (paintTimer) clearTimeout(paintTimer);
    paintTimer = setTimeout(function () {
      paintTimer = null;
      if (opened) paint(latestJobs);
    }, 60);
  }

  function jobsFromBound() {
    if (bound && typeof bound.getJobs === "function") return bound.getJobs() || [];
    return latestJobs || [];
  }

  function openMap(opts) {
    opts = opts || {};
    if (opts.onSelect) onSelect = opts.onSelect;
    else if (bound && bound.onSelect) onSelect = bound.onSelect;
    opened = true;
    openT0 = nowMs();
    document.body.classList.add("jobs-map-open");
    ensurePanel();
    panel.hidden = false;
    setPressed(true);
    setView(true, opts.history || "push");
    ensureMap();
    requestAnimationFrame(function () {
      if (!opened) return;
      refreshVisible();
      setJobs(jobsFromBound(), { immediate: true, onSelect: onSelect });
    });
  }

  function closeMap(opts) {
    opts = opts || {};
    opened = false;
    lastFitKey = "";
    if (hoverPopup && map) map.closePopup(hoverPopup);
    hoverAnchor = null;
    document.body.classList.remove("jobs-map-open");
    if (panel) panel.hidden = true;
    hideDrawer();
    setPressed(false);
    setView(false, opts.history || "push");
  }

  function toggle() {
    if (opened) closeMap();
    else openMap();
  }

  function onKey(e) {
    if (!opened || e.key !== "Escape") return;
    if (hoverPopup && hoverPopup.isOpen && hoverPopup.isOpen()) {
      if (map) map.closePopup(hoverPopup);
      hoverAnchor = null;
      return;
    }
    var filters = $("list-filters");
    if (filters && filters.classList.contains("open")) return;
    var drawer = $("jobs-map-drawer");
    if (drawer && !drawer.hidden) {
      hideDrawer();
      return;
    }
    closeMap();
  }

  function onPop() {
    var want = viewOn();
    if (want && !opened) openMap({ history: "none" });
    else if (!want && opened) closeMap({ history: "none" });
  }

  function bind(opts) {
    bound = opts || {};
    if (typeof bound.onSelect === "function") onSelect = bound.onSelect;
    var btn = bound.button || $("map-toggle");
    if (btn && !btn._jobsMapBound) {
      btn._jobsMapBound = true;
      btn.addEventListener("click", function (e) {
        e.preventDefault();
        e.stopPropagation();
        toggle();
      });
    }
    if (!bind._listening) {
      bind._listening = true;
      document.addEventListener("keydown", onKey);
      root.addEventListener("popstate", onPop);
      document.addEventListener("click", function (e) {
        if (!opened) return;
        var el = e.target;
        var tab = el && el.closest ? el.closest(".queue-tab") : null;
        if (!tab) return;
        if ((tab.getAttribute("data-queue") || "") !== "open") return;
        closeMap();
      }, true);
    }
    if (viewOn() && !opened) openMap({ history: "none" });
  }

  root.JobsMap = {
    isOpen: function () { return opened; },
    open: openMap,
    close: closeMap,
    toggle: toggle,
    setJobs: setJobs,
    bind: bind,
    lastOpenMs: function () { return lastOpenMs; }
  };
})(window);
