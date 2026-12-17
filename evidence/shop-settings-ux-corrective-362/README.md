# SHOP-SETTINGS-UX-CORRECTIVE-01 (2.58.362)

Evidence for the corrective shop admin/editor slice, including reviewer
findings 1–12. The isolated browser stand runs the real candidate FastAPI app
and Chromium; PostgreSQL, Telegram, Stars and LLM boundaries are stand shims
inside `scripts/stand.py`.

## Checks

- Python real-dependency suites: `checks/real-dependency-tests.txt` (407 passed).
- JS contract suites: `tests/js/shop_settings_ux_corrective_362_test.js` and the
  existing shop/moderation JS suites.
- Browser acceptance: `scripts/acceptance.py`; results in `checks/acceptance.txt`
  and `json/acceptance.json`, screenshots in `png/`.
- Baseline comparison: `checks/base-vs-candidate-31.txt` binds the exact
  candidate implementation commit and the unchanged 31 pre-existing failed
  moderation nodeids present on base and candidate.

## Browser scenarios

- A: moderation geometry, permissions/copy and paid/free persistence.
- B: free-mode saved tariffs/price editing, same-root restart, return to paid,
  all five services.
- C: chat/global permissions and authority priority, mobile/desktop.
- D: Generations/editor layout, mobile header, moderation responsiveness.
- E: personality vote local pricing source/reset and single-control tab
  behavior (finding 9/10).
- F: dormant legacy free/zero local keys under explicit inherit — paid layer,
  whole-shop free and service-level free preserve/recover the global paid
  editor values (500/25/55), without false reset; returning to paid applies
  the same saved values. Tiered Personality/Avatar (100/120) restore their
  saved paid grid into the payload/editor while effective price stays
  Бесплатно; the saved block opens collapsed, remains editable and has no
  false reset under whole-shop and service-level free. Raw local diagnostics
  remain visible to the API.
