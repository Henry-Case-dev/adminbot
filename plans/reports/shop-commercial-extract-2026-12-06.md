# SHOP-COMMERCIAL-EXTRACT-01 — per-chat commercial isolation, standalone branch

**Date:** 2026-12-06
**Task:** SHOP-COMMERCIAL-EXTRACT-01 (claim a43765fa-cc7e-4cb4-9cea-ced68f3b4c6d)
**Base (exact production):** `fb901819e31e309dbcc91f9f11c9af5a5b330a63` (2.58.313)
**Integration branch:** `release/2.58.314-shop-commercial-extract`
**Worktree:** `WorkspaceData/worktrees/c742e4de9e92c489/SHOP-COMMERCIAL-EXTRACT-01-83e8ac9f8951-d475e389`
**Candidate tree:** `011caf0` (this report commit adds documentation only; `git diff 011caf0 HEAD` is this file)
**Version:** not bumped (`APP_VERSION` remains 2.58.313; release task owns the bump)
**Deployed:** NO — no push, SSH, `systemctl`, production DB, Telegram or live check.

## Included approved deliverables

| Deliverable | Approved candidate | Included as |
|---|---|---|
| SHOP-CHAT-CONFIG-ARCH-01 | `f82d4c56d` (review r2 `eb8880b56`) | design-only; no runtime code. Its decisions are implemented by CORE/WEB below. Not cherry-picked as a doc. |
| SHOP-CHAT-CONFIG-CORE-01 | `ad56cda2` (review r4 `2af732b4d`) | cherry-picked chain `f82d4c56d..ad56cda2` (5 commits: resolver/catalog/migration, corrective B1-B7/W1-W4, r2, r3 B7) |
| SHOP-DYNAMIC-CATALOG-CORE-01 | `6291e8cc` (review r5 `26e428c5b`) | cherry-picked chain `ad56cda2..6291e8cc` (5 commits: dynamic tiers/checkout CAS, SDC-01..07, indefinite execution, slot cancel, finite personality) |
| SHOP-CHAT-CONFIG-WEB-01 | `b79d2da78` (review r9 `0fb040d5c`) | cherry-picked chain `f82d4c56d..b79d2da78` (18 commits: scope editor, explicit modes, tier rows, 409/abort/leave guards) |

The web range and core range are sibling branches from `f82d4c56d`; both were applied because
they touch disjoint files (`web/app.js`, `web/index.html`, `web/static/app.css`, `tests/js/*`,
`tests/test_webapp_js_unit.py` vs the Python/API files). `git diff b79d2da78 HEAD` over the web
paths is empty, so the web candidate is byte-identical.

### Test-only prerequisite

`SHOP-TESTS-BASELINE-TRIAGE-01` (`58a9bac`, review r2 `bc67e3c95`) was cherry-picked as
test-clock infrastructure only. Without it the dynamic-catalog personality tests pin
`NOW = 2026-12-04` while `action_grants` reads the real clock, so paid grants are already expired
and 23 tests fail with `assert grant_id` (reproduced at the approved candidate `6291e8cc` itself).
The candidate only replaces fixed instants with `datetime.now(...)` + `grant_clock(NOW)`; it has no
product code.

## Conflict resolution

Only `services/shop_panel_store.py` conflicted (`82d354b19`). The resolution is a union of the two
independent additions: 2.58.313 sweep retry fields (`sweep_not_before`, `sweep_lease_until`) and
the commercial `tier_id`. Serialize/deserialize/constructor paths keep both. No 2.58.313 behavior
was removed.

## Scope (base -> candidate)

54 paths, grouped:

- **Resolver/catalog/migration:** `services/shop_config.py` (new), `services/shop_config_migrations.py`
  (new), `services/shop_catalog.py`, `services/shop_context.py`, `services/shop_orders.py`,
  `services/shop_service.py`, `services/shop_execution.py`, `services/shop_store.py`,
  `services/shop_claims.py`, `services/shop_grants.py`, `services/shop_panel.py`,
  `services/shop_panel_store.py`, `services/shop_auction.py`, `services/shop_avatar_effect.py`,
  `services/shop_personality_effect.py`, `services/shop_personality_session.py`,
  `services/shop_votes.py`, `services/shop_vote_policy.py`, `services/shop_vote_notify.py`,
  `services/shop_moderation_intake.py`, `services/stars_payments.py`.
- **Config/cache and product pricing:** `services/chat_params.py`, `services/config_cache.py`,
  `services/param_catalog.py`, `services/image_credits.py`, `services/image_generation.py`,
  `bot.py` (resolver DI + one-time migration startup), `handlers/shop_panel.py` (actual target chat).
- **Mini App API:** `web/api/shop.py` (`_catalog_for(chat_id)`, `_write_scope_items`, scoped
  read/write for catalog/tiers/voting/auction).
- **Mini App UI:** `web/app.js`, `web/index.html`, `web/static/app.css` (global/chat editor,
  inherited/overridden/effective/source, add/edit/delete/disable/reorder tiers, checkout uses
  scoped price).
- **Tests/evidence:** `tests/test_shop_chat_config_core.py`, `tests/test_shop_chat_config_no_unscoped_catalog.py`,
  `tests/support/shop_catalog_factory.py`, `tests/test_shop_web.py`, `tests/test_shop_panel.py`,
  `tests/test_shop_personality_task_effects.py`, `tests/test_shop_natural_purchase.py`,
  `tests/test_shop_vote_policy.py`, `tests/test_shop_enablement.py`, `tests/test_shop_avatar_effect.py`,
  `tests/test_shop_release_258298.py`, `tests/test_param_catalog.py`, `tests/js/shop_chat_config_web_test.js`,
  `tests/js/shop_ui_test.js`, `tests/test_webapp_js_unit.py`, plus the test-clock files from the
  prerequisite; the two approved candidate reports.

## Deliberately excluded

Moderation interaction candidate/UI, obligations/F2 chain and obligations admin UI, Direct Chat
reliability/speech/delivery, shop cleanup retry, JS-R1/scanner tests-evidence repair, voting
product changes. None of their files or commits are present in `fb901819..HEAD`.

## Migrations / schema

- Per-chat overrides are stored in the existing `chat_profiles.chat_params.overrides` (JSON); no
  second catalog and no second storage.
- `services/shop_config_migrations.py` is a one-time, idempotent **data** migration: it reads actual
  `bot_settings`, writes the target chat's overrides + global free/marker in one PG transaction
  (`pg_advisory_xact_lock`, `chat_lore_history`, `pg_notify('chat_params_updated')`), preserves
  unrelated namespaces, and is started from the existing startup migration block in `bot.py`.
- No global schema version is claimed or bumped; no `CREATE/ALTER/DROP` or `user_version` change in
  this diff. v63 remains free for its owner.
- Fail-closed: a missing/mismatched `SHOP_PRICING_MIGRATION_FINGERPRINT` produces
  `blocked_source_mismatch` and writes nothing. DevOps must compute the fingerprint read-only from
  production immediately before the migration; without it the migration stays blocked and unmarked
  legacy paid moderation is not silently sold as free.

## Verification (this worktree)

Python venv `C:/Code/Python/adminbot/.venv`, `-p no:cacheprovider`:

| Run | Result |
|---|---|
| `pytest tests/test_shop_chat_config_core.py` | 45 passed |
| `pytest tests/test_shop_web.py` | 53 passed |
| `pytest tests/test_shop_chat_config_no_unscoped_catalog.py tests/test_shop_panel.py tests/test_shop_enablement.py tests/test_param_catalog.py` | 101 passed |
| `pytest tests/test_shop_personality_task_effects.py` | 54 passed |
| `pytest tests/test_shop_natural_purchase.py tests/test_shop_release_258298.py` | 72 passed |
| `pytest tests/test_shop_vote_policy.py tests/test_shop_avatar_effect.py` | 91 passed |
| `pytest tests/test_shop_vote_effects.py tests/test_shop_task_delivery_state.py tests/test_exec_interval_grant_2026_12_04.py tests/test_interval_term_2026_12_04.py` | 37 passed |
| `pytest tests/test_webapp_js_unit.py::test_js_unit_shop_chat_config_web tests/test_webapp_js_unit.py::test_js_unit_shop_ui` | 2 passed |
| `node --test tests/js/shop_chat_config_web_test.js tests/js/shop_ui_test.js` | 2 files, `SHOP-CHAT-CONFIG-WEB-OK`, `SHOP-UI-OK`, 0 failures |
| `node --check web/app.js` | exit 0 |

New regression test `test_persisted_chat_override_survives_resolver_restart_and_stays_isolated`
runs the real migration on the strict PG fake, reconstructs the committed `bot_settings` and
`chat_profiles` row, then builds a fresh resolver (restart) and asserts the target chat keeps its
tiers (250 XTR/3600 s) while another chat inherits the post-migration global free (0) — proving both
restart persistence and chat isolation.

`tests/test_webapp_js_unit.py` as a whole has 13 failures on this branch **and on the exact base
`fb901819`** (`13 failed, 38 passed` on base; `13 failed, 39 passed` here). They are stale
`APP_VERSION` pin tests (e.g. `round1025_hotfix10` expects `2.58.255`); not a regression of this
extraction.

## Not done / handoff

- No version bump, no production deploy, no live Telegram/Playwright/Browser Use (forbidden here).
- Leave the worktree/branch intact for Reviewer and for the owner-free privilege candidate to layer
  on top; do not delete.
