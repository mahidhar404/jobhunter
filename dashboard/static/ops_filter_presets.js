/* OmniDex Cases list-filter presets (localStorage + optional owner mirror). */
(function (root) {
  'use strict';
  const STORAGE_KEY = 'jh.ops_filter_presets.v1';
  const API = '/api/filter-presets';
  const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

  function defaultStore() {
    return { version: 1, active_id: '', default_id: '', restore: null, presets: [] };
  }

  function readLocal() {
    try {
      const raw = localStorage.getItem(STORAGE_KEY);
      if (!raw) return defaultStore();
      const s = JSON.parse(raw);
      return s && typeof s === 'object' && !Array.isArray(s) ? s : defaultStore();
    } catch (_) { return defaultStore(); }
  }

  function writeLocal(store) {
    try { localStorage.setItem(STORAGE_KEY, JSON.stringify(store)); } catch (_) {}
  }

  function snapshot(ctx) {
    const fam = ctx.getFamily ? ctx.getFamily() : 'open';
    const filters = ctx.capture ? ctx.capture() : {};
    return { family: fam, filters: filters || {} };
  }

  function hasFilters(f) {
    f = f || {};
    return Object.keys(f).some((k) => {
      const v = f[k];
      if (v === true || v === 1) return true;
      return String(v || '').trim() !== '';
    });
  }

  function renderSelect(selectEl, store) {
    if (!selectEl) return;
    const cur = selectEl.value;
    selectEl.innerHTML = ['<option value="">— saved preset —</option>'].concat(
      (store.presets || []).map((p) =>
        '<option value="' + esc(p.id) + '"' + (p.id === store.active_id ? ' selected' : '') + '>' +
        esc(p.name) + (p.id === store.default_id ? ' · default' : '') +
        (p.builtin ? ' · built-in' : '') + '</option>'
      )
    ).join('');
    if (cur && (store.presets || []).some((p) => p.id === cur)) selectEl.value = cur;
    else if (store.active_id) selectEl.value = store.active_id;
  }

  function bind(ctx) {
    const id = (name) => (ctx.ids && ctx.ids[name]) || name;
    const sel = ctx.$(id('ops-preset-select'));
    const applyBtn = ctx.$(id('ops-preset-apply'));
    const saveBtn = ctx.$(id('ops-preset-save'));
    const delBtn = ctx.$(id('ops-preset-delete'));
    const restoreBtn = ctx.$(id('ops-preset-restore'));
    const renameBtn = ctx.$(id('ops-preset-rename'));
    const defaultBtn = ctx.$(id('ops-preset-default'));
    const noneBtn = ctx.$(id('ops-preset-none'));
    const noteEl = ctx.$(id('ops-preset-note'));
    if (!sel || !ctx.storeRef) return;

    function refreshUi() {
      const store = ctx.storeRef.current;
      renderSelect(sel, store);
      if (restoreBtn) restoreBtn.hidden = !store.restore;
      const active = (store.presets || []).find((p) => p.id === store.active_id);
      if (noteEl) {
        const def = (store.presets || []).find((p) => p.id === store.default_id);
        noteEl.textContent = def
          ? ('Default on load: ' + def.name)
          : 'Default on load: no filter. Favorites are saved on the server for this user.';
      }
    }

    async function persistOwner(store) {
      writeLocal(store);
      if (!ctx.isOwner && !ctx.forceServer) { refreshUi(); return store; }
      try {
        const endpoint = ctx.api || API;
        const r = await fetch(endpoint, {
          method: 'POST',
          credentials: 'same-origin',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(store),
        });
        if (r.status === 401 && !ctx.forceServer) { location.href = '/login'; throw new Error('auth'); }
        if (r.ok) {
          const body = await r.json();
          if (body && body.ok !== false) { ctx.storeRef.current = body; writeLocal(body); }
        }
      } catch (e) { if (e.message === 'auth') throw e; }
      refreshUi();
      return ctx.storeRef.current;
    }

    applyBtn && (applyBtn.onclick = async () => {
      const preset = (ctx.storeRef.current.presets || []).find((p) => p.id === sel.value);
      if (!preset || !ctx.apply) return;
      ctx.storeRef.current.restore = snapshot(ctx);
      ctx.storeRef.current.active_id = preset.id;
      ctx.apply(preset.filters || {}, preset.family || 'open');
      await persistOwner(ctx.storeRef.current);
    });

    saveBtn && (saveBtn.onclick = async () => {
      const snap = snapshot(ctx);
      if (!hasFilters(snap.filters)) {
        if (noteEl) noteEl.textContent = 'Set at least one list filter before saving.';
        return;
      }
      const name = window.prompt('Preset name (Cases filters):', '');
      if (name == null) return;
      const trimmed = String(name).trim().slice(0, 64);
      if (!trimmed) return;
      const id = 'p' + Date.now().toString(36);
      const preset = {
        id,
        name: trimmed,
        family: snap.family,
        filters: snap.filters,
        builtin: false,
        updated_at: new Date().toISOString(),
      };
      const store = ctx.storeRef.current;
      store.presets = (store.presets || []).concat([preset]);
      store.active_id = id;
      store.restore = snapshot(ctx);
      await persistOwner(store);
    });

    delBtn && (delBtn.onclick = async () => {
      const id = sel.value;
      if (!id) return;
      const store = ctx.storeRef.current;
      const target = (store.presets || []).find((p) => p.id === id);
      if (target && target.builtin) {
        if (noteEl) noteEl.textContent = 'Built-in presets cannot be deleted.';
        return;
      }
      store.presets = (store.presets || []).filter((p) => p.id !== id);
      if (store.active_id === id) store.active_id = store.presets[0] ? store.presets[0].id : '';
      await persistOwner(store);
    });

    renameBtn && (renameBtn.onclick = async () => {
      const id = sel.value;
      const store = ctx.storeRef.current;
      const target = (store.presets || []).find((p) => p.id === id);
      if (!target || target.builtin) return;
      const name = window.prompt('Rename favorite', target.name);
      if (name == null) return;
      const trimmed = String(name).trim().slice(0, 64);
      if (!trimmed) return;
      target.name = trimmed;
      target.updated_at = new Date().toISOString();
      await persistOwner(store);
    });

    defaultBtn && (defaultBtn.onclick = async () => {
      const id = sel.value;
      if (!id) return;
      ctx.storeRef.current.default_id = id;
      ctx.storeRef.current.active_id = id;
      await persistOwner(ctx.storeRef.current);
    });

    noneBtn && (noneBtn.onclick = async () => {
      ctx.storeRef.current.default_id = '';
      await persistOwner(ctx.storeRef.current);
      if (ctx.applyEmpty) ctx.applyEmpty();
    });

    restoreBtn && (restoreBtn.onclick = async () => {
      const snap = ctx.storeRef.current.restore;
      if (!snap || !ctx.apply) return;
      ctx.apply(snap.filters || {}, snap.family || 'open');
      ctx.storeRef.current.restore = null;
      await persistOwner(ctx.storeRef.current);
    });

    refreshUi();
  }

  async function init(ctx) {
    const storeRef = { current: readLocal() };
    ctx.storeRef = storeRef;
    let role = 'guest';
    try {
      const sess = await fetch('/api/session', { credentials: 'same-origin' });
      if (sess.ok) {
        const s = await sess.json();
        role = s.role || (s.owner ? 'owner' : 'guest');
      }
    } catch (_) {}
    ctx.isOwner = role === 'owner' || !!ctx.forceServer;
    if (ctx.isOwner || ctx.forceServer) {
      try {
        const r = await fetch(ctx.api || API, { credentials: 'same-origin' });
        if (r.ok) {
          const body = await r.json();
          if (body && body.ok !== false && Array.isArray(body.presets)) {
            storeRef.current = body;
            writeLocal(body);
          }
        }
      } catch (_) {}
    }
    bind(ctx);
    if (typeof ctx.onReady === 'function') ctx.onReady(storeRef.current);
    return storeRef.current;
  }

  root.OpsFilterPresets = {
    STORAGE_KEY,
    defaultStore,
    readLocal,
    writeLocal,
    snapshot,
    init,
  };
})(typeof window !== 'undefined' ? window : globalThis);
