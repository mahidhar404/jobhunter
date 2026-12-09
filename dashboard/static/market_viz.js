/* Market Explorer - "Market mix" view + extra filter chips (LLM-free).
 * Pure DOM/SVG over the /api/market/explore payload. No network, no deps.
 * Theme comes from /satellite.css variables (pitch black, blue/green/orange/red).
 * Every fetched string goes through esc() before it touches innerHTML.
 */
(function (global) {
  'use strict';
  const esc = (s) => String(s == null ? '' : s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const fmt = (n) => (n == null ? '-' : Number(n).toLocaleString());
  const pc = (n) => (n == null ? '-' : n + '%');
  const money = (n) => (n == null ? '-' : '$' + Math.round(n / 1000) + 'k');
  const PAL = ['#3b9eff', '#3dbf8a', '#e8913a', '#e05555', '#bc8cff', '#56d4dd', '#e3b341', '#f778ba', '#8b949e'];
  const MODE_COL = { remote: '#3dbf8a', hybrid: '#3b9eff', onsite: '#e8913a', unknown: '#525860' };
  const STAGE_COL = { open: '#3b9eff', progress: '#e8913a', stuck: '#e05555', ready: '#3dbf8a', applied: '#bc8cff' };

  function wireActivate(el, run) {
    el.addEventListener('click', run);
    el.addEventListener('keydown', (e) => {
      if (e.key === 'Enter' || e.key === ' ') {
        e.preventDefault();
        run();
      }
    });
  }

  function bars(rows, label, value, pctf, color, attrs) {
    const mx = Math.max(1, ...rows.map(value));
    return rows.map((r, i) => `<div class="bar mv-bar" ${attrs ? attrs(r, i) : ''}><span title="${esc(label(r))}">${esc(label(r))}</span><div class="track"><div class="fill" style="width:${(100 * value(r) / mx).toFixed(1)}%;${color ? 'background:' + color(r, i) : ''}"></div></div><span class="mute">${fmt(value(r))}${pctf ? ' ' + pctf(r) : ''}</span></div>`).join('');
  }

  /** SVG donut. rows: [{name,count}], colorOf(name,i). */
  function donut(rows, colorOf, opts) {
    const total = rows.reduce((a, r) => a + r.count, 0);
    const size = 120, r = 46, c = size / 2, sw = 18;
    if (!total) return '<div class="mute">no data</div>';
    let acc = 0;
    const circ = 2 * Math.PI * r;
    const arcs = rows.filter((x) => x.count > 0).map((x, i) => {
      const len = circ * x.count / total;
      const el = `<circle r="${r}" cx="${c}" cy="${c}" fill="none" stroke="${colorOf(x.name, i)}" stroke-width="${sw}" stroke-dasharray="${len.toFixed(2)} ${(circ - len).toFixed(2)}" stroke-dashoffset="${(-acc).toFixed(2)}" transform="rotate(-90 ${c} ${c})"${opts && opts.attr ? ' ' + opts.attr(x) : ''}><title>${esc(x.name)}: ${fmt(x.count)}</title></circle>`;
      acc += len;
      return el;
    }).join('');
    const legend = rows.filter((x) => x.count > 0).map((x, i) =>
      `<div class="mv-leg" ${opts && opts.attr ? opts.attr(x) : ''}><i style="background:${colorOf(x.name, i)}"></i>${esc(x.name)} <b>${fmt(x.count)}</b> <span class="mute">${pc(Math.round(1000 * x.count / total) / 10)}</span></div>`).join('');
    return `<div class="mv-donut"><svg viewBox="0 0 ${size} ${size}" width="${size}" height="${size}" role="img" aria-label="${esc((opts && opts.label) || 'share')}">${arcs}<text x="${c}" y="${c + 4}" text-anchor="middle" style="fill:var(--text);font-size:13px;font-weight:600">${fmt(total)}</text></svg><div class="mv-legs">${legend}</div></div>`;
  }

  /** Clickable salary histogram. */
  function salaryHist(sal, selected) {
    const rows = sal.hist;
    const mx = Math.max(1, ...rows.map((x) => x.count));
    const w = 400, h = 110, bw = w / rows.length;
    const rects = rows.map((x, i) => {
      const bh = 80 * x.count / mx;
      const on = selected.includes(x.band);
      return `<g class="mv-hbar" data-dim="sal" data-val="${esc(x.band)}" style="cursor:pointer"><rect x="${(i * bw + 2).toFixed(1)}" y="${(88 - bh).toFixed(1)}" width="${(bw - 4).toFixed(1)}" height="${bh.toFixed(1)}" fill="${on ? '#3dbf8a' : '#e8913a'}" opacity="${on || !selected.length ? 1 : 0.35}"><title>${esc(x.band)}: ${fmt(x.count)}</title></rect>` +
        `<text x="${(i * bw + bw / 2).toFixed(1)}" y="${(84 - bh).toFixed(1)}" text-anchor="middle" style="fill:var(--text);font-size:9px">${x.count || ''}</text>` +
        `<text x="${(i * bw + bw / 2).toFixed(1)}" y="102" text-anchor="middle" style="font-size:8.5px">${esc(x.band)}</text></g>`;
    }).join('');
    return `<svg viewBox="0 0 ${w} ${h}" width="100%" role="img" aria-label="Salary band histogram">${rects}</svg>`;
  }

  function spark(series, color) {
    if (!series || !series.length) return '';
    const mx = Math.max(1, ...series.map((x) => x.count)), w = 400 / series.length;
    return `<svg viewBox="0 0 400 70" width="100%">${series.map((x, i) => `<rect x="${(i * w + 1).toFixed(1)}" y="${(60 - 55 * x.count / mx).toFixed(1)}" width="${(w - 2).toFixed(1)}" height="${(55 * x.count / mx).toFixed(1)}" fill="${color || '#3b9eff'}"><title>${esc(x.date)}: ${x.count}</title></rect>`).join('')}<text x="0" y="69">${esc(series[0].date.slice(5))}</text><text x="368" y="69">${esc(series[series.length - 1].date.slice(5))}</text></svg>`;
  }

  function movers(t, nameKey, emptyMsg) {
    if (!t || !t.sufficient) {
      return `<div class="mute">${esc(emptyMsg || 'Not enough data yet.')}${t ? ` (have ${fmt(t.recent_docs)} / ${fmt(t.baseline_docs)} jobs in recent / baseline windows; need ${fmt(t.min_recent_docs || t.min_docs)} each)` : ''}</div>`;
    }
    const one = (m, up) => `<div class="item"><b class="${up ? 'up' : 'down'}">${esc(m[nameKey])}</b> ${up ? '+' : ''}${m.delta_pp}pp <span class="mute">(${m.baseline_pct}% &rarr; ${m.recent_pct}%, n=${m.recent_count}/${m.baseline_count})</span></div>`;
    return (t.rising || []).slice(0, 8).map((m) => one(m, true)).join('') +
      ((t.falling || []).length ? '<div class="mute" style="margin-top:6px">Falling</div>' + t.falling.slice(0, 5).map((m) => one(m, false)).join('') : '');
  }

  function stacked(row) {
    const parts = ['open', 'progress', 'stuck', 'ready', 'applied'];
    return `<div class="mv-stack" title="${parts.map((p) => p + ' ' + row[p]).join(' | ')}">` +
      parts.filter((p) => row[p] > 0).map((p) => `<i style="width:${(100 * row[p] / row.total).toFixed(2)}%;background:${STAGE_COL[p]};min-width:2px"></i>`).join('') + '</div>';
  }

  /** Extra filter-chip rows (role family / freshness / seniority / salary / skill / q). */
  function renderFilters(d, el, FILT, toggle) {
    const F = d.facets || {};
    const chip = (dim, r, label) => {
      const on = Array.isArray(FILT[dim]) ? FILT[dim].includes(r.value) : FILT[dim] === r.value;
      return `<button type="button" class="chip btn ${on ? 'on' : ''} ${!r.count && !on ? 'zero' : ''}" data-mvdim="${esc(dim)}" data-val="${esc(r.value)}" aria-pressed="${on}">${esc(label || r.value)}<b>${fmt(r.count)}</b></button>`;
    };
    const row = (title, dim, rows, lab, limit) => `<div class="filter-row"><span class="filter-label">${esc(title)}</span><div class="chips">${(rows || []).slice(0, limit || 99).map((r) => chip(dim, r, lab && lab(r))).join('') || '<span class="mute">none</span>'}</div></div>`;
    el.innerHTML =
      row('Role', 'family', F.family, null, 8) +
      row('Posted', 'fresh', F.fresh, (r) => ({ '24h': '\u2264 24h', '7d': '\u2264 7d', '30d': '\u2264 30d' }[r.value] || r.value)) +
      row('Level', 'seniority', (F.seniority || []).filter((r) => r.value !== 'Unspecified' || r.count), null, 8) +
      row('Pay', 'sal', (F.sal || []).filter((r) => r.count || FILT.sal.includes(r.value)), (r) => (r.value === 'undisclosed' ? 'no pay listed' : r.value)) +
      row('Skill', 'skill', F.skill, null, 16) +
      `<div class="filter-row"><span class="filter-label">Search</span><div class="chips"><input id="mv-q" type="search" maxlength="80" placeholder="title / company / location" value="${esc(FILT.q || '')}" style="background:var(--bg);color:var(--text);border:1px solid var(--border);border-radius:4px;padding:3px 8px;font:inherit;min-width:220px">` +
      `<label class="mute" title="Skill filter semantics"><input type="checkbox" id="mv-any" ${FILT.skill_mode === 'any' ? 'checked' : ''}> any skill</label></div></div>`;
    el.querySelectorAll('[data-mvdim]').forEach((b) => {
      wireActivate(b, () => toggle(b.dataset.mvdim, b.dataset.val));
    });
    const q = el.querySelector('#mv-q');
    if (q) {
      let t = null;
      q.oninput = () => { clearTimeout(t); t = setTimeout(() => toggle('q', q.value.trim().toLowerCase(), true), 350); };
    }
    const any = el.querySelector('#mv-any');
    if (any) any.onchange = () => toggle('skill_mode', any.checked ? 'any' : 'all', true);
  }

  /** The whole "Market mix" tab. */
  function render(d, el, FILT, toggle) {
    const wm = d.work_mode, fr = d.freshness, sal = d.salary, co = d.companies, fu = d.funnel, tm = d.terms, ats = d.ats;
    const blocks = [];
    const B = (title, html, note, cls) => blocks.push(`<section class="${cls || ''}"><h2>${esc(title)}</h2>${html}${note ? `<div class="note">${esc(note)}</div>` : ''}</section>`);

    B('Remote vs hybrid vs onsite', donut(wm.rows.map((r) => ({ name: r.name, count: r.count })), (n) => MODE_COL[n] || '#8b949e', { label: 'work mode', attr: (x) => `data-mvdim="mode" data-val="${esc(x.name)}" style="cursor:pointer"` }) +
      `<div class="note">Known mode on ${pc(wm.known_pct)} of jobs (field ${fmt(wm.inferred.field)} | location/title regex ${fmt(wm.inferred.location_title)} | JD-preview regex ${fmt(wm.inferred.jd_preview)}). Remote = ${pc(wm.remote_share_of_known_pct)} of known.</div>`, wm.note);

    const top = ats.rows.slice(0, 8), rest = ats.rows.slice(8).reduce((a, r) => a + r.count, 0);
    B('ATS / platform mix', donut(top.concat(rest ? [{ name: 'Everything else', count: rest }] : []).map((r) => ({ name: r.name, count: r.count })), (n, i) => PAL[i % PAL.length], { label: 'ATS mix', attr: (x) => (x.name === 'Everything else' ? '' : `data-mvdim="ats" data-val="${esc(x.name)}" style="cursor:pointer"`) }), ats.note);

    B('Freshness', '<div class="mute">Posted (date-level, ET)</div>' +
      bars(fr.posted, (r) => r.window === 'older' ? '> 30d' : '\u2264 ' + r.window, (r) => r.count, (r) => pc(r.pct), (r) => (r.window === 'older' ? '#525860' : '#3dbf8a'), (r) => `data-mvdim="fresh" data-val="${esc(r.window)}" style="cursor:${r.window === 'older' ? 'default' : 'pointer'}"`) +
      '<div class="mute" style="margin-top:8px">Ingested (created_at timestamps)</div>' +
      bars(fr.ingested, (r) => '\u2264 ' + r.window, (r) => r.count, (r) => pc(r.pct), () => '#3b9eff') +
      `<div class="note">posted date known on ${pc(fr.posted_coverage_pct)}; median age ${fr.median_posted_age_days == null ? '-' : fr.median_posted_age_days + 'd'}.</div>`, fr.note);

    B('Salary bands (click a bar to filter)', salaryHist(sal, FILT.sal || []) +
      `<div>p25 ${money(sal.p25)} | median <b>${money(sal.median)}</b> | p75 ${money(sal.p75)}</div><div class="note">n=${fmt(sal.n_with_salary)} (${pc(sal.coverage_pct)} disclose); excluded implausible ${fmt(sal.excluded_implausible)}.</div>` +
      (sal.by_role.length ? '<table><tr><th>Role</th><th class="n">n</th><th class="n">p25</th><th class="n">median</th><th class="n">p75</th></tr>' + sal.by_role.map((r) => `<tr><td>${esc(r.role)}</td><td class="n">${fmt(r.n)}</td><td class="n">${money(r.p25)}</td><td class="n">${money(r.median)}</td><td class="n">${money(r.p75)}</td></tr>`).join('') + '</table>' : ''), sal.note);

    B('Role-family funnel', '<div class="mv-legend">' + Object.keys(STAGE_COL).map((k) => `<span><i style="background:${STAGE_COL[k]}"></i>${k}</span>`).join('') + '</div>' +
      '<table><tr><th>Family</th><th class="n">Jobs</th><th style="width:38%">Queue stages</th><th class="n">Touched</th><th class="n">Ready+</th></tr>' +
      fu.rows.map((r) => `<tr class="click" data-mvdim="family" data-val="${esc(r.family)}"><td>${esc(r.family)}</td><td class="n">${fmt(r.total)}</td><td>${stacked(r)}</td><td class="n">${pc(r.touched_pct)}</td><td class="n">${pc(r.ready_or_applied_pct)}</td></tr>`).join('') + '</table>' +
      '<div style="margin-top:8px">' + fu.stages.map((s) => `<span class="chip">${esc(s.stage)} <b>${fmt(s.count)}</b></span>`).join('') + '</div>', fu.note, 'mv-wide');

    const coAlert = co.label === 'concentrated' && (co.n || 0) >= 25;
    const coHead = (coAlert ? '<div class="banner" style="margin-bottom:8px"><strong>Concentrated</strong> — top-10 share ≥50% or HHI high for this filtered set.</div>' : '')
      + `<div>top-1 <b>${pc(co.top1_pct)}</b> | top-5 <b>${pc(co.top5_pct)}</b> | top-10 <b>${pc(co.top10_pct)}</b> | HHI <b>${fmt(co.hhi)}</b> <span class="chip" style="margin-left:6px">${esc(co.label || 'n/a')}</span></div>`;
    B('Employer concentration', coHead +
      bars(co.top.slice(0, 12), (r) => r.name, (r) => r.count, (r) => pc(r.pct) + ' (cum ' + pc(r.cum_pct) + ')', null, (r) => `data-mvdim="company" data-val="${esc(r.name)}" style="cursor:pointer"`) +
      `<div class="note">${fmt(co.distinct)} distinct employers; ${fmt(co.single_job_companies)} have exactly one job; staffing-agency flag on ${pc(co.staffing_agency_pct)}.</div>`, co.note);

    B('Rising skills - week over week', movers(d.skills_wow, 'skill', 'Not enough recent ingest for a week-over-week skill trend.') +
      `<div class="note">${esc(d.skills_wow.label || 'last 7d vs previous 7d')}; directional (ingest mix, not the labor market).</div>`);
    B('Rising skills - 7d vs prior 28d', movers(d.skills.trend, 'skill', 'Not enough data for the 28-day baseline trend.'), d.skills.trend && d.skills.trend.note);

    B('Title terms (regex tokens)', '<div class="mute">Words</div>' + tm.unigrams.slice(0, 20).map((t) => `<span class="chip btn" data-mvq="${esc(t.term)}">${esc(t.term)} <b>${fmt(t.count)}</b></span>`).join('') +
      '<div class="mute" style="margin-top:6px">Adjacent pairs</div>' + (tm.bigrams.slice(0, 14).map((t) => `<span class="chip btn" data-mvq="${esc(t.term)}">${esc(t.term)} <b>${fmt(t.count)}</b></span>`).join('') || '<span class="mute">none above threshold</span>') +
      '<div class="mute" style="margin-top:6px">Rising title words (7d vs 28d)</div>' + (tm.trend.sufficient ? tm.rising.slice(0, 8).map((m) => `<span class="chip"><span class="up">${esc(m.term)}</span> +${m.delta_pp}pp</span>`).join('') || '<span class="mute">none</span>' : '<span class="mute">not enough newly-ingested titles</span>'), tm.note);

    const ing = d.stats && d.stats.ingest;
    B('Ingested per day (30d, ET)', ing ? spark(ing.series) + `<div class="note">avg ${ing.avg_per_day_7d}/day (7d) | last 7d ${fmt(ing.last_7d)} vs prev ${fmt(ing.prev_7d)}</div>` : '<div class="mute">n/a</div>');

    el.innerHTML = blocks.join('');
    el.querySelectorAll('[data-mvdim]').forEach((n) => {
      wireActivate(n, () => toggle(n.dataset.mvdim, n.dataset.val));
    });
    el.querySelectorAll('[data-mvq]').forEach((n) => {
      wireActivate(n, () => toggle('q', n.dataset.mvq, true));
    });
  }

  global.MarketViz = { render, renderFilters, donut, salaryHist, esc };
}(window));
