/* Hive analytics charts — pure DOM/SVG over /api/hive/stats (no deps, no network).
 * Theme: /satellite.css (--blue, --ok, --warn, --bad, --text, --mute).
 */
(function (global) {
  'use strict';
  const esc = (s) => String(s == null ? '' : s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const fmt = (n) => (n == null ? '—' : Number(n).toLocaleString());
  const pc = (n) => (n == null ? '—' : n + '%');
  const PAL = ['#3b9eff', '#3dbf8a', '#e8913a', '#e05555', '#bc8cff', '#56d4dd', '#e3b341', '#f778ba', '#8b949e'];
  const OUTCOME_COL = {
    PASS_STRICT: '#3dbf8a',
    SUBSTANTIAL_NOT_READY: '#e8913a',
    FAIL: '#e05555',
    OTHER: '#525860',
  };

  function donut(rows, colorOf, opts) {
    const total = rows.reduce((a, r) => a + r.count, 0);
    const size = 120;
    const r = 46;
    const c = size / 2;
    const sw = 18;
    if (!total) return '<div class="mute">no data</div>';
    let acc = 0;
    const circ = 2 * Math.PI * r;
    const arcs = rows.filter((x) => x.count > 0).map((x, i) => {
      const len = (circ * x.count) / total;
      const el = `<circle r="${r}" cx="${c}" cy="${c}" fill="none" stroke="${colorOf(x, i)}" stroke-width="${sw}" stroke-dasharray="${len.toFixed(2)} ${(circ - len).toFixed(2)}" stroke-dashoffset="${(-acc).toFixed(2)}" transform="rotate(-90 ${c} ${c})"><title>${esc(x.name)}: ${fmt(x.count)}</title></circle>`;
      acc += len;
      return el;
    }).join('');
    const legend = rows.filter((x) => x.count > 0).map((x, i) =>
      `<div class="hv-leg"><i style="background:${colorOf(x, i)}"></i>${esc(x.name)} <b>${fmt(x.count)}</b> <span class="mute">${pc(Math.round(1000 * x.count / total) / 10)}</span></div>`).join('');
    return `<div class="hv-donut"><svg viewBox="0 0 ${size} ${size}" width="${size}" height="${size}" role="img" aria-label="${esc((opts && opts.label) || 'share')}">${arcs}<text x="${c}" y="${c + 4}" text-anchor="middle" style="fill:var(--text);font-size:13px;font-weight:600">${fmt(total)}</text></svg><div class="hv-legs">${legend}</div></div>`;
  }

  function paretoBars(rows, valueKey, cumKey, color, shareKey) {
    if (!rows.length) return '<div class="mute">No FAIL tags in this view.</div>';
    const mx = Math.max(1, ...rows.map((r) => r[valueKey] || 0));
    return rows.map((r) => {
      const share = shareKey && r[shareKey] != null ? ` · ${pc(r[shareKey])} share` : '';
      return `<div class="hv-bar" title="${esc(r.label)}"><span class="hv-tag">${esc(r.tag)}</span>` +
      `<div class="track"><div class="fill" style="width:${(100 * (r[valueKey] || 0) / mx).toFixed(1)}%;background:${color}"></div>` +
      `<div class="cum" style="width:${Math.min(100, r[cumKey] || 0).toFixed(1)}%"></div></div>` +
      `<span class="mute">${fmt(r[valueKey])}${share} · cum ${pc(r[cumKey])}</span></div>`;
    }).join('');
  }

  /** Horizontal Pareto: open URLs per FAIL tag + cumulative % (line + bar). */
  function failPareto(pareto) {
    const rows = (pareto && pareto.rows) || [];
    if (!rows.length) return '<div class="mute">No open FAIL tags — nothing to Pareto.</div>';
    const barRows = paretoBars(rows, 'open_urls', 'cumulative_open_pct', 'var(--blue)', 'open_share_pct');
    const extra = rows.map((r) =>
      `<div class="mute" style="font-size:10px;margin:-2px 0 4px 116px">${fmt(r.fail_attempts)} fail attempts · ${fmt(r.open_urls)} open URLs</div>`,
    ).join('');
    return barRows + extra + (pareto.note ? `<div class="note">${esc(pareto.note)}</div>` : '');
  }

  function attemptPareto(block) {
    const rows = (block && block.rows) || [];
    const body = paretoBars(rows, 'fail_attempts', 'cumulative_attempt_pct', 'var(--warn)', 'attempt_share_pct');
    const foot = block && block.fail_attempts_total != null
      ? `${fmt(block.fail_attempts_total)} FAIL attempts across tags`
      : '';
    return body + (block && block.note ? `<div class="note">${esc(block.note)}</div>` : '') + (foot ? `<div class="note">${esc(foot)}</div>` : '');
  }

  function paretoDetailTable(detail) {
    const rows = (detail && detail.rows) || [];
    if (!rows.length) return '<div class="mute">No taxonomy rows.</div>';
    const head = '<tr><th>Tag</th><th class="n">Open</th><th class="n">Attempts</th><th class="n">Primary</th><th>Top platforms</th></tr>';
    const body = rows.map((r) => {
      const plats = (r.top_platforms || []).map((p) => `${esc(p.platform)} (${fmt(p.n)})`).join(', ') || '—';
      return `<tr><td><code>${esc(r.tag)}</code><div class="mute">${esc(r.label)}</div></td>` +
        `<td class="n">${fmt(r.open_urls_now)}</td><td class="n">${fmt(r.fail_attempts)}</td>` +
        `<td class="n">${fmt(r.primary_attempts)}</td><td>${plats}</td></tr>`;
    }).join('');
    return `<table>${head}${body}</table>` + (detail.note ? `<div class="note">${esc(detail.note)}</div>` : '');
  }

  function crashCounts(block) {
    const rows = (block && block.rows) || [];
    if (!rows.length && !(block && block.examples && block.examples.length)) {
      return '<div class="mute">No crash/kill signals in this hub scan.</div>';
    }
    const chips = rows.map((r) =>
      `<span class="hv-crash-chip"><i style="background:${r.key === 'browser_closed' ? 'var(--warn)' : 'var(--bad)'}"></i>${esc(r.name)} <b>${fmt(r.count)}</b></span>`,
    ).join('');
    const sub = [];
    if (block.no_report_with_flight) sub.push(`${fmt(block.no_report_with_flight)} with flight.jsonl`);
    if (block.no_report_log_only) sub.push(`${fmt(block.no_report_log_only)} log-only`);
    const ex = (block.examples || []).slice(0, 6).map((run) => `<code>${esc(run)}</code>`).join('<br>');
    return (chips ? `<div class="hv-crash-chips">${chips}</div>` : '') +
      (sub.length ? `<div class="note">${esc(sub.join(' · '))}</div>` : '') +
      (ex ? `<div class="hv-crash-ex">${ex}</div>` : '') +
      (block.note ? `<div class="note">${esc(block.note)}</div>` : '');
  }

  function dailyTimeline(block) {
    const rows = (block && block.rows) || [];
    if (!rows.length) return '<div class="mute">No dated attempts yet.</div>';
    const mx = Math.max(1, ...rows.map((r) => r.attempts || 0));
    const w = Math.max(280, rows.length * 28);
    const h = 72;
    const bw = w / rows.length;
    const bars = rows.map((r, i) => {
      const bh = (h - 18) * (r.attempts || 0) / mx;
      const y = h - 14 - bh;
      const strict = r.strict > 0;
      const crash = r.crashes > 0;
      const fill = strict ? 'var(--ok)' : 'var(--blue)';
      const tip = `${r.day}: ${r.attempts} attempts, ${r.strict || 0} strict, ${r.fail || 0} fail` +
        (crash ? `, ${r.crashes} crash dirs` : '');
      return `<g><title>${esc(tip)}</title>` +
        `<rect x="${(i * bw + 2).toFixed(1)}" y="${y.toFixed(1)}" width="${(bw - 4).toFixed(1)}" height="${bh.toFixed(1)}" fill="${fill}" opacity="0.9"/>` +
        (crash ? `<rect x="${(i * bw + 2).toFixed(1)}" y="${(h - 12).toFixed(1)}" width="${(bw - 4).toFixed(1)}" height="4" fill="var(--bad)"/>` : '') +
        `<text x="${(i * bw + bw / 2).toFixed(1)}" y="${(h - 2).toFixed(1)}" text-anchor="middle" style="fill:var(--mute);font-size:8px">${esc(r.day.slice(5))}</text></g>`;
    }).join('');
    return `<svg class="hv-timeline" viewBox="0 0 ${w} ${h}" width="100%" role="img" aria-label="Daily attempts timeline">` +
      bars + '</svg>' + (block.note ? `<div class="note">${esc(block.note)}</div>` : '');
  }

  function section(title, body, note) {
    return `<section class="hv-panel"><h2>${esc(title)}</h2>${body}${note ? `<div class="note">${esc(note)}</div>` : ''}</section>`;
  }

  function render(d, el) {
    if (!el) return;
    const ch = d.charts || {};
    const plat = ch.platform_mix || {};
    const out = ch.outcome_mix || {};
    const html =
      section(
        'Crash / kill counts',
        crashCounts(ch.crash_counts),
        ch.crash_counts && ch.crash_counts.total != null ? `${fmt(ch.crash_counts.total)} signals` : '',
      ) +
      section(
        'Continuous timeline (ET)',
        dailyTimeline(ch.daily_timeline),
        '',
      ) +
      section(
        'FAIL Pareto (open URLs)',
        failPareto(ch.fail_pareto),
        ch.fail_pareto && ch.fail_pareto.open_urls_total != null
          ? `${fmt(ch.fail_pareto.open_urls_total)} open URL–tag rows tracked`
          : '',
      ) +
      section(
        'FAIL Pareto (attempts)',
        attemptPareto(ch.attempt_pareto),
        ch.attempt_pareto && ch.attempt_pareto.fail_attempts_total != null
          ? `${fmt(ch.attempt_pareto.fail_attempts_total)} weighted by run count`
          : '',
      ) +
      section(
        'FAIL taxonomy detail',
        paretoDetailTable(ch.pareto_detail),
        '',
      ) +
      section(
        'Platform mix (URLs)',
        donut(
          (plat.rows || []).map((r) => ({ name: r.name, count: r.count, key: r.name })),
          (x, i) => (x.name === 'Everything else' ? '#525860' : PAL[i % PAL.length]),
          { label: 'platform mix' },
        ),
        plat.note,
      ) +
      section(
        'Outcome mix (best per URL)',
        donut(
          (out.rows || []).map((r) => ({ name: r.name, count: r.count, key: r.key })),
          (x) => OUTCOME_COL[x.key] || PAL[0],
          { label: 'outcome mix' },
        ),
        out.note,
      );
    el.innerHTML = html;
  }

  global.HiveViz = { render, esc, donut, failPareto, attemptPareto, paretoDetailTable, crashCounts, dailyTimeline };
}(window));
