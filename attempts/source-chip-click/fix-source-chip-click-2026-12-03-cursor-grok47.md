# fix-source-chip-click-2026-12-03-cursor-grok47

- **owner** — cursor:grok47
- **status** — closed
- **parent** — measure-source-chip-2026-12-03-cursor-grok47
- **type** — change
- **files** — `dashboard/static/catalog_tags.js`, `dashboard/static/portal.js`, `dashboard/static/app.js`, `dashboard/static/portal.html`, `dashboard/static/index.html`, `dashboard/test_catalog_tags.js`
- **since** — 2026-12-03T19:13-05:00

## Intent

Every named source chip opens its own http(s) URL in a new tab.

## Hypothesis

If each source name resolves its own URL (single-source falls back to the listing URL) and a capture click on `a.source-chip` / `a.tag.source` calls `window.open` before the Brave handler, then expresskaam, greenhouse, ashby, rippling, indeed, and linkedin chips open that URL in one new tab, and a chip with no URL is a span whose title says why, without breaking never-submit or the apply-link Brave opener.

Belief this fork changes (forks only): n/a — root.

## Metric

- **name** — source URL cases and click opens
- **baseline** — expresskaam plus a second URL returns ""; detail chips use `data-open-brave`
- **target** — 6 named sources resolve; missing URL title set; one `window.open` per click; dossier source chips have no `data-open-brave`
- **guardrail** — apply anchors still use `data-open-brave`; never submit
- **repeat** — `node dashboard/test_catalog_tags.js`; browser click on a fixture chip

## Change

Named sources resolve their own http(s) URL. A single source falls back to the listing URL. Chips are anchors (`target="_blank"`) or a span titled `No listing URL for …`. A capture click stops the row and the Brave opener and does not cancel the anchor. Portal list renders every source name. Script query `source-chips-1`.

## Evidence

pass. `node dashboard/test_catalog_tags.js` OK. Click opened 1 tab. Guardrail held.

Verdict: pass. 6 source URLs resolved; click tabs 0 (window.open) → 1 (anchor). Guardrail: held.

## Results (immutable)

`node dashboard/test_catalog_tags.js` → `OK test_catalog_tags.js`.

URL cases in that test: expresskaam + Deloitte apply + LinkedIn alternate → `https://apply.deloitte.com/role`. expresskaam_in → expresskaam.com URL. indeed, linkedin, greenhouse, ashby, rippling each return their own URL. expresskaam beside greenhouse with only a Greenhouse URL → empty URL and title `No listing URL for expresskaam`. Rendered chip has `href` and `target="_blank"` and no `data-open-brave`. Apply helper `safeExternalAnchor` still contains `data-open-brave="1"`. `dossierSourceChipsHtml` does not call `safeExternalAnchor`.

Browser: first handler (`preventDefault` + `window.open`) left the tab list at 1 (0 new tabs). After switching to the anchor default, a click on the chip rendered by `https://orangepizero3w.tail393012.ts.net/catalog_tags.js?v=source-chips-1` opened one tab, `https://example.com/pi-source-chip`. The row click flag stayed unset.

Pi: backup `/home/yoges/backup-source-chips-20261203`. Rsynced `catalog_tags.js`, `portal.js`, `app.js`, `portal.html`, `index.html`. `systemctl --user restart jobhunter-prod.service` → `active`. Served portal HTML references `catalog_tags.js?v=source-chips-1` and `portal.js` `chips=source-chips-1`. Served dossier function: `renderSourceChip` true, `safeExternalAnchor` false, `data-open-brave` false. Served `app.js` still has `data-open-brave="1"` on apply anchors.

## Addendum
