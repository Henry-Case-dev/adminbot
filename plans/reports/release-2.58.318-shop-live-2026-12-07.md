# Release 2.58.318 — SHOP-LIVE-01/02/03 assembly

- **Date:** 2026-12-07
- **Branch:** `release/2.58.318-shop-live`
- **Version:** `2.58.318`
- **Production base (rollback ref):** `f2cf6c72c017e393161d5258a929cdc94028dcbe` (2.58.317)
- **Approved shop candidate:** `1266d8922f50bf91dca55f51903c3e0c7220ad07`
  (parent `60c78ec0ce237c0afae356607d4b79b33e957c6f`, independently APPROVED)
- **Merge commit:** `f18b62ed3` (base + approved shop candidate; no conflicts)
- **Version-step commit:** `5a0587721fd2a58b4d20ad73a9e10fd52e2a14a5`
- **Version-step tree:** `8bf2d8de9533e8dabf2665841a2b74d05e5c918d`
- **Final evidence commit:** branch HEAD (final SHA/tree returned in the release handoff)

## Composition

Production `f2cf6c72` (2.58.317 speech) plus the approved shop sibling
`1266d892` only. The diff from `f2cf6c72` contains exactly:

- shop execution/save files: `services/chat_params.py`,
  `services/shop_catalog.py`, `web/api/shop.py`, `web/app.js`;
- shop tests/evidence: `tests/js/shop_chat_config_web_test.js`,
  `tests/test_shop_live_corrective_01.py`,
  `tests/test_shop_ux_corrective_01.py`, the 5 files under
  `plans/reports/shop-live-corrective-01/`;
- the five convention version-pin files;
- this evidence file.

`AGENTS.md` is untouched (`git diff f2cf6c72 -- AGENTS.md` is empty). No
speech, docs, moderation-core, cleanup or delivery code is added; production
2.58.317 speech files remain byte-identical to `f2cf6c72`. Shop files are
byte-identical to the approved `1266d892`.

## Version pins

`APP_VERSION = "2.58.318"` in exactly 5 files / 9 occurrences:

- `config/settings.py` (1)
- `plans/docs/param-registry-round1025.meta.md` (1)
- `tests/test_q07_field_stats.py` (3)
- `tools/ui_mod_acl_m4b2_status_e2e.py` (3)
- `tools/ui_mod_acl_m4b3_status_e2e.py` (1)

Only version strings changed; byte comparison against the merge parent
matches after replacing `2.58.317` with `2.58.318`.

## Tests (assembled tree)

- `pytest tests -q -k "shop or duration"` → **1348 passed, 1 skipped**
  (24961 deselected), exit 0.
- Targeted shop/chat_params set (shop UX/web/core/config/duration/
  moderation/panel/owner-free/grants/durable/union/agentic/managed/
  duration/chat_params) → **486 passed, 1 skipped**.
- `tests/test_shop_live_corrective_01.py` → **6 passed** (included in the
  targeted set).
- Version pins (`tests/test_release_manifest.py`,
  `tests/test_q07_field_stats.py`) → **30 passed**;
  `pytest -k "app_version"` → **21 passed** (26289 deselected).
- Quick speech subset (`test_direct_chat_speech_01.py`,
  `test_direct_chat_semantic_p0.py`) → **58 passed**.
- JS: `SHOP-UI-OK`, `SHOP-CHAT-CONFIG-WEB-OK`.
- `py_compile` on every changed Python file → OK.
- `git diff --check` → clean.

No failures in these selections. Known base failures recorded for the
2.58.315/2.58.317 lines remain outside these selections and were not
re-run; no release-specific regression was observed.

## Schema / delivery

No schema, DDL, migration, flag, endpoint or prompt change. No deploy, SSH,
Gateway, live Telegram/Mini App, Stars or production DB action was performed.

## Rollback

Code-only rollback to `f2cf6c72c017e393161d5258a929cdc94028dcbe`
(2.58.317). No data or schema change to revert.
