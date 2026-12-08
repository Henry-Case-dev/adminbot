# Release 2.58.336 — combined native pin + moderation identity

Date: 2026-12-09
Branch: `release/2.58.336-combined`

## Inputs (independently approved)

- Base: `79d2f960f5c1b41c214f25f1890d6d88abe89bb9` (2.58.335 shop
  interface lifecycle).
- `43745c480362fdca60f8f33a8aa5b959b1d31847` — `fix(voting): remove mass
  mentions, keep only the loud native pin` (branch
  `feat/voting-notify-native-pin`).
- `3505ecccfcf08585052083f3f5bbb13732664804` — `fix(moderation): never
  classify aiogram humans as bots in tg_identity` (branch
  `fix/moderation-identity-botflag`).
- Merge base of both inputs: `79d2f960f5c1b41c214f25f1890d6d88abe89bb9`.

No rebase or squash was used. Both inputs are real merge commits.

## Merge commits

- `5652d0198d65d8050e7114f47a50182181596caf` — merge of `43745c480` into the
  release branch.
  - parents: `79d2f960f5c1b41c214f25f1890d6d88abe89bb9` +
    `43745c480362fdca60f8f33a8aa5b959b1d31847`
  - tree: `619468385d5b2117234bb5b11c6a47e677b2ee23`
- `dcae88f5c8294e10942d44cc53df0474b7e4497d` — merge of `3505ecccf` into the
  release branch (current code tip before the version/pin commit).
  - parents: `5652d0198d65d8050e7114f47a50182181596caf` +
    `3505ecccfcf08585052083f3f5bbb13732664804`
  - tree: `8002d72037a4f83838d9a56941e50c7619cbfadc`

Conflict resolution: none. Both merges applied cleanly with the `ort`
strategy; the two inputs touch disjoint files (`bot.py`, `services/shop_vote_*`,
`services/param_catalog.py`, `tests/*`, `web/*`, `tools/ui_voting_timers_admin_e2e.py`
vs `services/database.py`, `services/participant_directory.py`,
`tests/test_mtproto_identity_01.py`).

## Post-merge semantic checks

- No import or dead reference to the deleted
  `services/shop_vote_notification.py`: `rg` over `services/`, `handlers/`,
  `bot.py`, `web/` finds only the retirement comments and tests that assert its
  absence (`importlib.util.find_spec(...) is None`).
- No mass-mention producer remains in the vote path: no Rich message /
  blockquote / `tg://user` mention list / `notification_mode` handling in
  `bot.py`, `services/shop_vote_lifecycle.py`, `services/shop_votes.py`,
  `web/api/shop.py`, `web/app.js`, `web/index.html`. The native pin
  (`pinChatMessage(disable_notification=False)`) is the only vote
  notification; publish still records `poll_pinned`, and `_unpin_poll` calls
  `unpinChatMessage` with exactly the finished/cancelled poll's own
  `message_id`, so unrelated/active pins are untouched.
- `services/param_catalog.py` no longer registers
  `shop.votes.notification_mode`; the retired `shop_vote_notifications` table is
  no longer created on a fresh DB and is not read or written anywhere (legacy
  databases keep the table untouched; no DDL/migration drops it).
- Registry fix: `services/participant_directory.py` reads only a real
  `is_bot`/SQLite 0-1 flag (never the aiogram bound `Bot` controller), and
  `services/database.py` applies `is_bot`/`source` by source authority
  (lower authority cannot flip a human into a bot; equal/higher authority
  reconciles a wrong value).
- `tests/test_shop_release_258297.py` structural pin updated:
  `shop_vote_notifications` (table + index) is retired from the fresh schema,
  so a fresh DB has **5** vote tables and **10** vote indexes instead of the
  historical 6/11. The candidate removed the table but the old 2.58.297 pin
  still expected it; the test now asserts the true assembled schema.

## Version and audit pins (2.58.336)

- `config/settings.py` — `APP_VERSION = "2.58.336"` with a release note; 2.58.335
  demoted to `Prior:`.
- `tests/test_moderation_interaction_live_220.py` — live rev header bumped to
  2.58.336.
- `tests/test_q07_field_stats.py` — two synthetic `config_version` fixtures.
- `tools/ui_mod_acl_m4b2_status_e2e.py` — three version/status fields.
- `tools/ui_mod_acl_m4b3_status_e2e.py` — `PROD_VERSION`.

Historical `2.58.334`/`2.58.335` references in release notes, cancel
live-finding docstrings and the q07 production-base docstring were left
unchanged. `plans/docs/param-registry-round1025.meta.md` is a historical F8
round snapshot (last bumped at 2.58.328) and is not a 2.58.336 release pin; it
is untouched, exactly as in 2.58.329–2.58.335.

Prompt-audit count: `services/shop_vote_notification.py` is deleted, so the
assembled tree is **390 audited files** (93 candidates / 91 closed code_source
/ 2 allowlist / 0 outside). The approved candidate already updated
`tests/test_evol018_prompt_audit.py` and `docs/prompt-versioning-contract.md`
§5 from the stale 391 to 390; the test passes and no stale 391 remains.

No new DDL, no schema-version bump (`PRAGMA user_version` stays 63), no
settings reset, no result/state/pin-mutation work (that is 2.58.337).

## Checks and results

- `pytest -q tests/test_shop*.py` — **1466 passed**.
- Focused combined group (`test_mtproto_identity_01`, cancel history/race,
  `test_moderation_interaction_live_220`, electorate removal,
  `test_param_catalog`, `test_release_manifest`, `test_q07_field_stats`,
  `test_soul1_core_version_propagation`, `test_evol018_prompt_audit`,
  `test_shop_vote_native_notification`, `test_shop_vote_pin_gate`,
  `test_shop_vote_lifecycle_adaptive`) — **304 passed**.
- `pytest -q tests/test_evol018_prompt_audit.py` — **12 passed** (390-file pin).
- `python -m tests.routes_contract --check` — OK (routes.py + shop.py fixtures).
- `py_compile` of all 24 changed Python modules — OK.
- `node --check web/app.js` — OK.
- `git diff --check` — OK.

### Base-identical wider failures (not introduced by this merge)

- `tests/test_webapp_evol_w15_composition.py::test_role_classes_have_no_literal_geometry`
  — 1 failed / 14 passed, the same known CSS literal-geometry baseline as
  `79d2f960`.
- `tests/test_cfg03_param_audit.py` — the same 5 stale pinned-count failures
  as `79d2f960` (`756` actual vs the abandoned 703 pin and the stale
  documented knob/consumer sets); the approved native-pin input removes one
  `ParamSpec`, which changes the raw count by 1 but not the failing test set.

## Deployment / live acceptance

Not part of this task. No production, SSH, Telegram, Stars, deploy or push
occurred. Live native pin/unpin and shop UI acceptance remain pending, as does
2.58.337 result/state/pin-new work. Next stage: independent combined review,
then deploy and live acceptance.

## Rollback

Code-only rollback to `79d2f960` (2.58.335) after quiescing writers; earlier
rollback base `8d723b5c` (2.58.334). No DDL/schema change and no data reset, so
existing data is preserved.
