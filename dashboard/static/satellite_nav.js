/* Shared a11y + loading helpers for OmniDex satellite pages (no network). */
(function (g) {
  'use strict';

  const MAIN_ID = 'satellite-main';

  function escText(s) {
    return String(s ?? '')
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;');
  }

  function mainEl() {
    return document.getElementById(MAIN_ID);
  }

  function setBusy(busy) {
    const main = mainEl();
    if (main) main.setAttribute('aria-busy', busy ? 'true' : 'false');
  }

  function focusMain() {
    const main = mainEl();
    if (main && typeof main.focus === 'function') main.focus({ preventScroll: false });
  }

  function wirePressables(root, selector, onActivate) {
    const scope = root
      ? (typeof root === 'string' ? document.querySelector(root) : root)
      : document;
    if (!scope || typeof onActivate !== 'function') return;
    scope.querySelectorAll(selector).forEach((el) => {
      if (el.dataset.satellitePressable === '1') return;
      el.dataset.satellitePressable = '1';
      const run = () => onActivate(el);
      el.addEventListener('click', run);
      el.addEventListener('keydown', (e) => {
        if (e.key === 'Enter' || e.key === ' ') {
          e.preventDefault();
          run();
        }
      });
    });
  }

  function cardsSkeletonHTML(n) {
    const count = Math.max(1, Math.min(Number(n) || 6, 12));
    let html = '';
    for (let i = 0; i < count; i += 1) {
      html +=
        '<div class="card satellite-skeleton-card" aria-hidden="true">' +
        '<span class="satellite-skeleton w60"></span>' +
        '<span class="satellite-skeleton lg w30"></span>' +
        '<span class="satellite-skeleton sm w80"></span></div>';
    }
    return html;
  }

  function cardsSkeletonBlockHTML(n) {
    return (
      '<div class="cards satellite-skeleton-cards" aria-hidden="true">' +
      cardsSkeletonHTML(n) +
      '</div>'
    );
  }

  function listSkeletonHTML(n) {
    const count = Math.max(1, Math.min(Number(n) || 4, 10));
    let html = '<div class="satellite-skeleton-list" aria-hidden="true">';
    for (let i = 0; i < count; i += 1) {
      html +=
        '<div class="satellite-skeleton-card satellite-skeleton-row">' +
        '<span class="satellite-skeleton w80"></span>' +
        '<span class="satellite-skeleton sm w60"></span></div>';
    }
    return html + '</div>';
  }

  function tableSkeletonHTML(rows, cols) {
    const rCount = Math.max(1, Math.min(Number(rows) || 5, 12));
    const cCount = Math.max(1, Math.min(Number(cols) || 4, 8));
    let html =
      '<div class="satellite-table-skeleton" aria-hidden="true"><table><tbody>';
    for (let r = 0; r < rCount; r += 1) {
      html += '<tr>';
      for (let c = 0; c < cCount; c += 1) {
        html +=
          '<td><span class="satellite-skeleton sm ' +
          (c === 0 ? 'w80' : 'w60') +
          '"></span></td>';
      }
      html += '</tr>';
    }
    return html + '</tbody></table></div>';
  }

  function emptyStateHTML(message, detail) {
    const msg = escText(message ?? 'Nothing here yet.');
    const extra = detail ? `<p class="mute">${escText(detail)}</p>` : '';
    return `<div class="satellite-empty" role="status"><p>${msg}</p>${extra}</div>`;
  }

  function wireSkipLink() {
    const link = document.querySelector('.satellite-skip-link[href="#satellite-main"]');
    if (!link || link.dataset.satelliteSkipWired === '1') return;
    link.dataset.satelliteSkipWired = '1';
    link.addEventListener('click', (e) => {
      const main = mainEl();
      if (main) {
        e.preventDefault();
        focusMain();
      }
    });
  }

  function wireTabs(tablist) {
    const root =
      typeof tablist === 'string' ? document.querySelector(tablist) : tablist;
    if (!root || root.dataset.satelliteTabsWired === '1') return;
    const tabs = Array.from(root.querySelectorAll('[role="tab"]'));
    if (!tabs.length) return;
    root.dataset.satelliteTabsWired = '1';

    const activate = (tab) => {
      if (!tab || typeof tab.click !== 'function') return;
      tab.click();
      tab.focus();
    };

    root.addEventListener('keydown', (e) => {
      const current = document.activeElement;
      const idx = tabs.indexOf(current);
      if (idx < 0) return;
      let next = idx;
      if (e.key === 'ArrowRight' || e.key === 'ArrowDown') {
        e.preventDefault();
        next = (idx + 1) % tabs.length;
      } else if (e.key === 'ArrowLeft' || e.key === 'ArrowUp') {
        e.preventDefault();
        next = (idx - 1 + tabs.length) % tabs.length;
      } else if (e.key === 'Home') {
        e.preventDefault();
        next = 0;
      } else if (e.key === 'End') {
        e.preventDefault();
        next = tabs.length - 1;
      } else {
        return;
      }
      activate(tabs[next]);
    });
  }

  function initShell() {
    wireSkipLink();
    wireTabs(document.querySelector('.tabs[role="tablist"]'));
  }

  g.SatelliteNav = {
    mainEl,
    setBusy,
    focusMain,
    wirePressables,
    wireSkipLink,
    wireTabs,
    cardsSkeletonHTML,
    cardsSkeletonBlockHTML,
    listSkeletonHTML,
    tableSkeletonHTML,
    emptyStateHTML,
    initShell,
  };

  if (typeof document !== 'undefined') {
    if (document.readyState === 'loading') {
      document.addEventListener('DOMContentLoaded', initShell);
    } else {
      initShell();
    }
  }
})(typeof window !== 'undefined' ? window : globalThis);
