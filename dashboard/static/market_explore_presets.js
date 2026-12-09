/* Market Explorer - saved Remote / ATS / Metro chip presets (LLM-free). */
(function (root) {
  'use strict';
  const STORAGE_KEY = 'jh.market_explore_presets.v1';
  const API = '/api/market/explore/presets';
  const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  function defaultStore() {
    return { version: 1, active_id: '', restore: null, presets: [], alerts: { enabled: false, outbound: false, stub: true, note: 'Saved-search alerts are not wired; presets are storage-only.' } };
  }
  function readLocal() {
    try {
      const raw = localStorage.getItem(STORAGE_KEY);
      if (!raw) return defaultStore();
      const s = JSON.parse(raw);
      return s && typeof s === 'object' && !Array.isArray(s) ? s : defaultStore();
    } catch (_) { return defaultStore(); }
  }
  function writeLocal(store) { try { localStorage.setItem(STORAGE_KEY, JSON.stringify(store)); } catch (_) {} }
  function chipSnapshot(FILT, scopeEl) {
    return { scope: scopeEl && scopeEl.value ? scopeEl.value : 'active', filters: { mode: (FILT.mode || []).slice(), ats: (FILT.ats || []).slice(), city: FILT.city || '' } };
  }
  function hasChipFilters(f) { f = f || {}; return (f.mode && f.mode.length) || (f.ats && f.ats.length) || !!f.city; }
  function applyChipSnapshot(FILT, snap) {
    const f = (snap && snap.filters) || {};
    FILT.mode.length = 0; (f.mode || []).forEach((v) => FILT.mode.push(v));
    FILT.ats.length = 0; (f.ats || []).forEach((v) => FILT.ats.push(v));
    FILT.city = f.city || '';
  }
  function renderSelect(selectEl, store) {
    if (!selectEl) return;
    const cur = selectEl.value;
    selectEl.innerHTML = ['<option value="">- saved preset -</option>'].concat((store.presets || []).map((p) => '<option value="' + esc(p.id) + '"' + (p.id === store.active_id ? ' selected' : '') + '>' + esc(p.name) + '</option>')).join('');
    if (cur && (store.presets || []).some((p) => p.id === cur)) selectEl.value = cur;
    else if (store.active_id) selectEl.value = store.active_id;
  }
  function bind(ctx) {
    const { $, FILT, load, storeRef, onStoreChange } = ctx;
    const sel = $('preset-select'), applyBtn = $('preset-apply'), saveBtn = $('preset-save'), delBtn = $('preset-delete'), restoreBtn = $('preset-restore'), scopeEl = $('scope'), noteEl = $('preset-note');
    if (!sel) return;
    function refreshUi() {
      const store = storeRef.current;
      renderSelect(sel, store);
      if (restoreBtn) restoreBtn.hidden = !store.restore;
      const active = (store.presets || []).find((p) => p.id === store.active_id);
      if (noteEl) noteEl.textContent = active ? ('Active: ' + active.name + ' (alerts stub only)') : 'Save Remote / ATS / Metro chip combos; alerts stay stub-only.';
    }
    async function persistOwner(store) {
      writeLocal(store);
      if (!ctx.isOwner) { refreshUi(); return store; }
      try {
        const r = await fetch(API, { method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(store) });
        if (r.status === 401) { location.href = '/login'; throw new Error('auth'); }
        if (r.ok) { const body = await r.json(); if (body && body.ok !== false) { storeRef.current = body; writeLocal(body); } }
      } catch (e) { if (e.message === 'auth') throw e; }
      refreshUi();
      return storeRef.current;
    }
    applyBtn.onclick = async () => {
      const preset = (storeRef.current.presets || []).find((p) => p.id === sel.value);
      if (!preset) return;
      storeRef.current.restore = chipSnapshot(FILT, scopeEl);
      storeRef.current.active_id = preset.id;
      if (preset.scope && scopeEl) scopeEl.value = preset.scope;
      applyChipSnapshot(FILT, preset);
      await persistOwner(storeRef.current);
      load(false);
    };
    saveBtn.onclick = async () => {
      const snap = chipSnapshot(FILT, scopeEl);
      if (!hasChipFilters(snap.filters)) { if (noteEl) noteEl.textContent = 'Pick at least one Remote, ATS, or Metro chip before saving.'; return; }
      const name = window.prompt('Preset name (Remote / ATS / Metro chips):', '');
      if (name == null) return;
      const trimmed = String(name).trim().slice(0, 64);
      if (!trimmed) return;
      const id = 'p' + Date.now().toString(36);
      const preset = { id, name: trimmed, scope: snap.scope, filters: snap.filters, alerts: defaultStore().alerts, updated_at: new Date().toISOString() };
      const store = storeRef.current;
      store.presets = (store.presets || []).concat([preset]);
      store.active_id = id;
      store.restore = chipSnapshot(FILT, scopeEl);
      await persistOwner(store);
      if (onStoreChange) onStoreChange(store);
      load(false);
    };
    delBtn.onclick = async () => {
      const id = sel.value; if (!id) return;
      const store = storeRef.current;
      store.presets = (store.presets || []).filter((p) => p.id !== id);
      if (store.active_id === id) store.active_id = store.presets[0] ? store.presets[0].id : '';
      await persistOwner(store);
      if (onStoreChange) onStoreChange(store);
    };
    restoreBtn.onclick = async () => {
      const snap = storeRef.current.restore; if (!snap) return;
      if (snap.scope && scopeEl) scopeEl.value = snap.scope;
      applyChipSnapshot(FILT, snap);
      storeRef.current.restore = null;
      await persistOwner(storeRef.current);
      load(false);
    };
    refreshUi();
  }
  async function init(ctx) {
    const storeRef = { current: readLocal() };
    ctx.storeRef = storeRef;
    let role = 'guest';
    try {
      const sess = await fetch('/api/session', { credentials: 'same-origin' });
      if (sess.ok) { const s = await sess.json(); role = s.role || (s.owner ? 'owner' : 'guest'); }
    } catch (_) {}
    ctx.isOwner = role === 'owner';
    if (ctx.isOwner) {
      try {
        const r = await fetch(API, { credentials: 'same-origin' });
        if (r.ok) { const body = await r.json(); if (body && body.ok !== false && Array.isArray(body.presets)) { storeRef.current = body; writeLocal(body); } }
      } catch (_) {}
    }
    bind(ctx);
    return storeRef.current;
  }
  root.MarketExplorePresets = { STORAGE_KEY, defaultStore, readLocal, writeLocal, chipSnapshot, applyChipSnapshot, hasChipFilters, init };
})(typeof window !== 'undefined' ? window : globalThis);
