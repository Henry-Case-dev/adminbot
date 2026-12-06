# Release 2.58.316 — SHOP-UX-CORRECTIVE-01 assembly

- **Date:** 2026-12-07
- **Branch:** `release/2.58.316-shop-ux`
- **Version:** `2.58.316`
- **Production base (rollback ref):** `9bbdebaf3a2f20e22b630d5f114745cbbd5c3fe7` (2.58.315)
- **Docs commit:** `24d91c7989e70c7c0741e2c5ac6053eb1687e47e` (canonical AGENTS.md + owner amendments)
- **Shop candidate:** `f14a0387cfec764a083aead7fdb62421b004af99` (independently APPROVED)
- **Merge commits:** `5191ab37e` (docs), `44b6bc0f2` (shop)
- **Assembly / version-step commit:** `0628e44dd7b047051fa0e516cc3b795761bc3dd3`
- **Assembly tree:** `b4f293da09f6be93538719faf0325249396084ca`
- **Final evidence commit:** branch HEAD (this file); final SHA/tree are returned in the release handoff.

## Composition

Production `9bbdebaf` plus exactly two siblings:

- `24d91c798` — canonical `AGENTS.md` and owner amendments under
  `plans/owner_inputs/` (docs only);
- `f14a0387` — SHOP-UX-CORRECTIVE-01 shop editor/storefront/checkout,
  grants and tests/evidence.

The diff from `9bbdebaf` contains only shop/web/tests/evidence, the owner
docs (`AGENTS.md`, `plans/owner_inputs/`) and the five convention version-pin
files. No speech/memory, moderation-core, cleanup or delivery files are
included. `AGENTS.md` is byte-identical to the canonical docs commit
(`git diff 24d91c798 -- AGENTS.md` is empty).

## Version pins

`APP_VERSION = "2.58.316"` in exactly 5 files / 9 occurrences:

- `config/settings.py` (1)
- `plans/docs/param-registry-round1025.meta.md` (1)
- `tests/test_q07_field_stats.py` (3)
- `tools/ui_mod_acl_m4b2_status_e2e.py` (3)
- `tools/ui_mod_acl_m4b3_status_e2e.py` (1)

Only version strings changed; byte comparison against the merged parent
matches after replacing `2.58.315` with `2.58.316`.

## Tests (assembled tree)

- `pytest tests -q -k "shop or duration"` → **1342 passed, 1 skipped**
  (24953 deselected), exit 0.
- Version-pin subset (`tests/test_release_manifest.py`,
  `tests/test_q07_field_stats.py`) → **30 passed**.
- `pytest tests -q -k "app_version"` → **21 passed** (26275 deselected).
- Speech subset (`tests/test_direct_chat_speech_01.py`,
  `tests/test_direct_chat_semantic_p0.py`) → **55 passed**.
- JS: `node tests/js/shop_ui_test.js` → `SHOP-UI-OK`;
  `node tests/js/shop_chat_config_web_test.js` → `SHOP-CHAT-CONFIG-WEB-OK`.
- `py_compile` on every changed Python file → OK.
- `git diff --check` → clean.

No failures in these selections. The known base failures recorded at
`9bbdebaf` remain unchanged and outside these selections; no release-specific
regression was observed.

## Schema / delivery

No schema, DDL, migration, flag, endpoint or prompt change. No version bump
outside the pins above. No deploy, SSH, Gateway, live Telegram/Mini App,
Stars or production DB action was performed.

## Rollback

Code-only rollback to `9bbdebaf3a2f20e22b630d5f114745cbbd5c3fe7`
(2.58.315). No data or schema change to revert.
