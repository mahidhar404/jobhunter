/* Market Explorer - offline SVG bubble map (no tiles, no network, no deps).
 * Albers equal-area conic over a coarse lower-48 outline; AK/HI drawn in insets.
 * Bubbles come from /api/market/explore geo.bubbles; clicking one calls onPick(label).
 * Wheel / drag to zoom + pan; buttons for +, -, reset. All text is escaped.
 */
(function (global) {
  'use strict';
  const esc = (s) => String(s == null ? '' : s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const fmt = (n) => (n == null ? '-' : Number(n).toLocaleString());
  const W = 960, H = 560;
  // Coarse lower-48 outline (lat, lng) - stylised backdrop, not a survey.
  const OUTLINE = [[48.99,-123.0],[48.4,-124.7],[46.2,-124.0],[42.0,-124.4],[40.4,-124.4],[37.8,-122.5],[36.6,-121.9],[34.5,-120.5],
    [34.0,-118.5],[32.5,-117.1],[32.7,-114.7],[31.3,-111.1],[31.8,-108.2],[31.8,-106.5],[29.8,-104.4],[29.4,-100.9],[26.0,-97.2],
    [27.8,-97.4],[29.3,-94.8],[29.5,-92.0],[29.0,-89.4],[30.2,-88.0],[30.0,-85.0],[29.0,-83.0],[27.0,-82.2],[25.2,-81.1],[25.8,-80.1],
    [28.4,-80.6],[30.3,-81.4],[32.0,-80.9],[33.9,-77.9],[35.2,-75.5],[36.9,-76.0],[38.0,-75.2],[39.4,-74.4],[40.5,-74.0],[41.07,-71.86],
    [41.5,-70.0],[42.0,-70.6],[43.0,-70.7],[44.4,-68.2],[44.8,-66.95],[47.4,-69.0],[45.0,-71.5],[45.0,-74.7],[43.6,-79.0],[42.8,-79.0],
    [41.7,-83.5],[42.3,-82.9],[43.6,-82.5],[45.8,-84.7],[46.5,-84.4],[46.8,-90.0],[47.9,-89.6],[48.6,-93.0],[49.4,-95.15],[49.0,-123.0]];
  const FAM_COL = { 'Data Engineering': '#3b9eff', 'Data Science': '#3dbf8a', 'ML / AI Engineering': '#e8913a', 'MLOps / ML Platform': '#bc8cff',
    'Analytics / BI': '#56d4dd', 'Software / Platform': '#e3b341', Research: '#f778ba', Other: '#7a828c' };
  const INSETS = {
    AK: { box: [18, 452, 170, 100], lat: [51, 72], lon: [-170, -129] },
    HI: { box: [190, 492, 96, 60], lat: [18.8, 22.4], lon: [-160.6, -154.6] },
  };

  function albers(lat, lng) {
    const r = Math.PI / 180, p1 = 29.5 * r, p2 = 45.5 * r, p0 = 37.5 * r, l0 = -96 * r;
    const n = (Math.sin(p1) + Math.sin(p2)) / 2, C = Math.cos(p1) ** 2 + 2 * n * Math.sin(p1);
    const rho = (p) => Math.sqrt(C - 2 * n * Math.sin(p)) / n, th = n * (lng * r - l0);
    return [480 + rho(lat * r) * Math.sin(th) * 1150, 290 - (rho(p0) - rho(lat * r) * Math.cos(th)) * 1150];
  }
  /** -> [x, y] or null when the point is outside the drawable US area. */
  function project(lat, lng) {
    for (const k of Object.keys(INSETS)) {
      const s = INSETS[k];
      if (lat >= s.lat[0] && lat <= s.lat[1] && lng >= s.lon[0] && lng <= s.lon[1]) {
        const [x, y, w, h] = s.box;
        return [x + (lng - s.lon[0]) / (s.lon[1] - s.lon[0]) * w, y + h - (lat - s.lat[0]) / (s.lat[1] - s.lat[0]) * h];
      }
    }
    if (lat > 50 || lat < 24 || lng < -126 || lng > -66) return null;
    return albers(lat, lng);
  }

  function create(host, opts) {
    opts = opts || {};
    let tf = { k: 1, x: 0, y: 0 };
    let data = { bubbles: [], states: [] };
    let colorBy = 'density';
    let selected = '';
    host.innerHTML = '<div class="mm-bar"><span class="mm-ctl"><button type="button" data-z="+" title="Zoom in">+</button><button type="button" data-z="-" title="Zoom out">&minus;</button><button type="button" data-z="0" title="Reset view">reset</button></span>' +
      '<label class="mute">color <select class="mm-color"><option value="density">job density</option><option value="family">top role family</option><option value="approx">placement quality</option></select></label>' +
      '<span class="mm-legend"></span></div><svg class="mm-svg" viewBox="0 0 ' + W + ' ' + H + '" width="100%" role="img" aria-label="US job density map"></svg><div class="mm-tip" hidden></div>';
    const svg = host.querySelector('.mm-svg'), tip = host.querySelector('.mm-tip'), legend = host.querySelector('.mm-legend');
    const sel = host.querySelector('.mm-color');

    function colorOf(b, max) {
      if (colorBy === 'family') { const top = Object.entries(b.roles || {})[0]; return FAM_COL[top ? top[0] : 'Other'] || '#7a828c'; }
      if (colorBy === 'approx') return b.approx_count > b.count / 2 ? '#e8913a' : '#3dbf8a';
      const t = Math.sqrt(b.count / max);
      return t > 0.66 ? '#3b9eff' : t > 0.33 ? '#3b9eff99' : '#3b9eff66';
    }
    function setLegend() {
      if (colorBy === 'family') legend.innerHTML = Object.entries(FAM_COL).map(([k, c]) => `<span><i style="background:${c}"></i>${esc(k)}</span>`).join('');
      else if (colorBy === 'approx') legend.innerHTML = '<span><i style="background:#3dbf8a"></i>exact</span><span><i style="background:#e8913a"></i>approximate (ambiguous / county-only)</span>';
      else legend.innerHTML = '<span><i style="background:#3b9eff"></i>bubble area ~ jobs</span><span><i style="background:transparent;border:1px dashed #7a828c"></i>state-level only (centroid)</span>';
    }
    function applyTf() {
      const g = svg.querySelector('g.mm-vp');
      if (!g) return;
      g.setAttribute('transform', `translate(${tf.x.toFixed(1)} ${tf.y.toFixed(1)}) scale(${tf.k.toFixed(3)})`);
      const sc = 1 / Math.sqrt(tf.k);
      g.querySelectorAll('circle[data-r]').forEach((c) => c.setAttribute('r', (+c.getAttribute('data-r') * sc).toFixed(2)));
    }
    function draw() {
      const bubbles = (data.bubbles || []).map((b) => ({ b, p: project(b.lat, b.lon) })).filter((x) => x.p);
      const off = (data.bubbles || []).length - bubbles.length;
      const max = Math.max(1, ...bubbles.map((x) => x.b.count));
      let h = '<rect width="960" height="560" fill="#000"/>';
      for (let lon = -120; lon <= -70; lon += 10) { const a = albers(25, lon), c = albers(49, lon); h += `<line x1="${a[0].toFixed(0)}" y1="${a[1].toFixed(0)}" x2="${c[0].toFixed(0)}" y2="${c[1].toFixed(0)}" stroke="#0e0e0e"/>`; }
      h += '<g class="mm-vp"><polygon fill="#0a0a0a" stroke="#333" stroke-width="1" vector-effect="non-scaling-stroke" points="' + OUTLINE.map((q) => albers(q[0], q[1]).map((v) => v.toFixed(1)).join(',')).join(' ') + '"/>';
      for (const k of Object.keys(INSETS)) { const [x, y, w, hh] = INSETS[k].box; h += `<rect x="${x}" y="${y}" width="${w}" height="${hh}" fill="#0a0a0a" stroke="#222" vector-effect="non-scaling-stroke"/><text x="${x + 4}" y="${y + 11}" style="fill:#525860;font-size:9px">${k}</text>`; }
      const smax = Math.max(1, ...(data.states || []).map((s) => s.state_level_only));
      (data.states || []).filter((s) => s.state_level_only > 0).forEach((s) => {
        const p = project(s.lat, s.lon); if (!p) return;
        const r = 4 + 22 * Math.sqrt(s.state_level_only / Math.max(max, smax));
        h += `<circle data-r="${r.toFixed(1)}" cx="${p[0].toFixed(1)}" cy="${p[1].toFixed(1)}" r="${r.toFixed(1)}" fill="#7a828c10" stroke="#7a828c" stroke-dasharray="3 3" vector-effect="non-scaling-stroke" data-tip="${esc(s.name)} (state-level only): ${fmt(s.state_level_only)} jobs"/>`;
      });
      bubbles.slice().sort((a, b) => b.b.count - a.b.count).forEach((x, i) => {
        const { b, p } = x, r = 3.5 + 26 * Math.sqrt(b.count / max), col = colorOf(b, max), on = selected === b.label;
        h += `<circle class="mm-b" data-i="${i}" data-label="${esc(b.label)}" data-r="${r.toFixed(1)}" cx="${p[0].toFixed(1)}" cy="${p[1].toFixed(1)}" r="${r.toFixed(1)}" fill="${col}" fill-opacity="${on ? 0.7 : 0.42}" stroke="${on ? '#fff' : col}" stroke-width="${on ? 2 : 1.2}" vector-effect="non-scaling-stroke" style="cursor:pointer"/>`;
      });
      h += '</g>';
      svg.innerHTML = h;
      svg._sorted = bubbles.slice().sort((a, b) => b.b.count - a.b.count).map((x) => x.b);
      applyTf();
      if (opts.onDraw) opts.onDraw({ drawn: bubbles.length, offMap: off });
    }
    function showTip(e, t) {
      tip.hidden = false; const r = host.getBoundingClientRect();
      tip.style.left = Math.min(e.clientX - r.left + 12, r.width - 250) + 'px'; tip.style.top = (e.clientY - r.top + 12) + 'px'; tip.innerHTML = t;
    }
    svg.addEventListener('mousemove', (e) => {
      const el = e.target.closest && e.target.closest('circle');
      if (!el) { tip.hidden = true; return; }
      if (el.classList.contains('mm-b')) {
        const b = svg._sorted[+el.getAttribute('data-i')]; if (!b) return;
        const roles = Object.entries(b.roles || {}).map(([k, v]) => k + ' ' + v).join(', ');
        showTip(e, `<b>${esc(b.label)}</b><br>${fmt(b.count)} jobs (${fmt(b.open)} open)${b.approx_count ? `<br><i>${fmt(b.approx_count)} approximate</i>` : ''}<br>${esc(roles)}<br><span class="mute">${esc((b.companies || []).join(', '))}</span><br><span class="mute">click to filter</span>`);
      } else showTip(e, esc(el.getAttribute('data-tip') || ''));
    });
    svg.addEventListener('mouseleave', () => { tip.hidden = true; });
    svg.addEventListener('click', (e) => {
      if (moved) return;
      const el = e.target.closest && e.target.closest('circle.mm-b');
      if (el && opts.onPick) opts.onPick(el.getAttribute('data-label'));
    });
    function zoomAt(f, cx, cy) {
      const k = Math.max(1, Math.min(12, tf.k * f)), r = k / tf.k;
      tf = { k, x: cx - (cx - tf.x) * r, y: cy - (cy - tf.y) * r };
      if (k === 1) tf = { k: 1, x: 0, y: 0 };
      applyTf();
    }
    const toSvg = (e) => { const r = svg.getBoundingClientRect(); return [(e.clientX - r.left) / r.width * W, (e.clientY - r.top) / r.height * H]; };
    svg.addEventListener('wheel', (e) => { e.preventDefault(); const [x, y] = toSvg(e); zoomAt(e.deltaY < 0 ? 1.25 : 0.8, x, y); }, { passive: false });
    let drag = null, moved = false;
    svg.addEventListener('mousedown', (e) => { drag = { x: e.clientX, y: e.clientY, tx: tf.x, ty: tf.y }; moved = false; });
    window.addEventListener('mouseup', () => { drag = null; setTimeout(() => { moved = false; }, 0); });
    window.addEventListener('mousemove', (e) => {
      if (!drag || tf.k === 1) return;
      const r = svg.getBoundingClientRect(), dx = e.clientX - drag.x, dy = e.clientY - drag.y;
      if (Math.abs(dx) + Math.abs(dy) > 3) moved = true;
      tf.x = drag.tx + dx / r.width * W; tf.y = drag.ty + dy / r.height * H; applyTf();
    });
    host.querySelectorAll('.mm-ctl button').forEach((b) => b.addEventListener('click', () => {
      const z = b.getAttribute('data-z'); if (z === '0') { tf = { k: 1, x: 0, y: 0 }; applyTf(); } else zoomAt(z === '+' ? 1.5 : 1 / 1.5, W / 2, H / 2);
    }));
    sel.addEventListener('change', () => { colorBy = sel.value; setLegend(); draw(); });
    setLegend();
    return {
      update(geo, selectedCity) { data = geo || { bubbles: [], states: [] }; selected = selectedCity || ''; draw(); },
      focus(label) {
        const b = (data.bubbles || []).find((x) => x.label === label), p = b && project(b.lat, b.lon);
        if (!p) return; const k = 4; tf = { k, x: W / 2 - p[0] * k, y: H / 2 - p[1] * k }; applyTf();
      },
    };
  }

  global.MarketMap = { create, project, esc };
}(window));
