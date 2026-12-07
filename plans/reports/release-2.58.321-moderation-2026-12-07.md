# Release 2.58.321 — MODERATION-INTERACTION-ACCEPT-01 final assembly

## Assembly

- **Base (production):** `fe1d6cdc28e3c241ed134f54b1e1ebc631ea5078` (2.58.320)
- **Approved merged candidate:** `c302e3a17c6cf957db66f9adb0ca96690dde75a8`
  - parent: `5a81cd0018a020c0753e2ced53b64b3b5f31664e`
  - code tree: `5e376f6ead2875245c934bb0c94263bf72abd3ae`
  - ancestry: `c302e3a1` → `5a81cd00` → `963b06b6` merge → 2.58.320 line
- **Branch:** `release/2.58.321-moderation`
- **Final commit:** this audit-pin/evidence commit, a direct child of
  `65600146a287a93cbd4f0e4e288e685b6f09dd99`; its exact SHA/tree are reported
  with the release result. The parent assembly commit `65600146` is itself a
  direct child of `c302e3a1`.
- **Version:** `2.58.321`
- **Deploy/live:** not performed (not assigned at assembly).

## Diff scope

- vs `c302e3a1`: 5 version-pin files + release evidence (parent `65600146`).
- vs `65600146`: `tests/test_evol018_prompt_audit.py` (pin 386 → 389),
  `docs/prompt-versioning-contract.md` (§5 note) and this evidence file.
  No code, prompt, schema or test-semantics change; the merged
  identity/moderation/2.58.320 code is preserved byte-for-byte.

## Version pins

`2.58.320` → `2.58.321` in exactly 5 files / 9 occurrences:

- `config/settings.py` (1) — `APP_VERSION`
- `plans/docs/param-registry-round1025.meta.md` (1) — `APP_VERSION`
- `tests/test_q07_field_stats.py` (3)
- `tools/ui_mod_acl_m4b2_status_e2e.py` (3)
- `tools/ui_mod_acl_m4b3_status_e2e.py` (1)

Only version strings changed.

## Prompt revisions (merged)

- `direct.base.l1_planner` — `l1-planner-history-span-counts-service-params`,
  seal `66251821dbdf`.
- `direct.base.l2_writer` — `l2-writer-history-counts-subject`,
  seal `654b264e5a3f`.
- `FACTORY_SET_SHA256_12 = 476234998383`; `seal_integrity()` is empty.

## Schema and migration plan

- `services/database.py`: additive v62 (`obligation_effects`, nullable/defaulted
  columns) and v63 (forward journal columns) steps; first startup moves
  `user_version` 61 → 63.
- `services/shop_votes.ensure_schema`: additive
  `shop_moderation_rules.match_media TEXT NOT NULL DEFAULT ''`; old rows read
  as `''` (any message), no row rewrite.
- Authority is code/data (`effect_authority`, `action_grants`); no additional
  DDL for it.
- Deploy procedure: stop service → backup SQLite DB with WAL/SHM → start
  service (idempotent `ensure_schema`) → verify `PRAGMA user_version = 63`,
  `shop_moderation_rules.match_media` exists, `obligation_effects` columns/tables
  exist, and existing rows preserved with `match_media = ''`.
- Rollback: code-only to `fe1d6cdc` is safe; old code ignores the new
  columns/table and no destructive migration is applied. Data backup stays
  available for restoration.

## Tests (assembled tree)

- **4-file moderation/identity core:** `test_moderation_production_fix`,
  `test_shop_moderation_intake`, `test_shop_moderation_intent`,
  `test_mtproto_identity_01` → **162 passed**.
- **`pytest tests -k moderation`** → **145 passed** (26316 deselected).
- **intake/intent/duration/lifecycle-adaptive/db:** → **233 passed**.
- **preview/panel/natural:** `test_shop_editable_preview`,
  `test_shop_preview_term`, `test_shop_prepay_clarify`, `test_shop_panel`,
  `test_shop_natural_purchase` → **156 passed** (the review set measured 155;
  the merged candidate adds `test_admin_action_plan_carries_structured_moderation_params`).
- **identity adjacent:** `test_mtproto_identity_01`,
  `test_addressee_resolution`, `test_mca03_message_identity_round1027` →
  **101 passed**.
- `py_compile` on changed Python: OK. `git diff --check`: clean.
- `node --check web/app.js`: OK.
- `node tests/js/routing_test.js`: fails with
  `TypeError: this._embedModelSwapGuard is not a function`; reproduced
  identically on `fe1d6cdc` and `c302e3a1`, so it is a pre-existing/merged
  baseline failure, not caused by this assembly.
- `tests/test_evol018_prompt_audit.py`: **11 passed** after the
  AUDIT-PIN-2.58.321-01 fix (389 audited files, 90 candidates, 2 allowlist,
  88 code_source, 0 outside).

## AUDIT-PIN-2.58.321-01

- `tests/test_evol018_prompt_audit.py::test_grep_audit_counts_are_stable`
  expected 386 audited files while the merged tree has 389.
- Cause: `0e4b3b4a9` added `handlers/participant_sync.py`,
  `services/mtproto_identity.py` and `services/participant_directory.py`; the
  moderation candidate had pinned 386 for 7 modules.
- Fix (test/doc only): pin 386 → 389; the §5 note in
  `docs/prompt-versioning-contract.md` names the three added modules (none
  declares a prompt constant). No audit check was weakened; the functional
  audit is 90 candidates / 2 allowlist / 88 code_source / 0 outside.

## Remaining after this assembly

1. Joint delta review of this exact candidate.
2. DevOps deploy to `192.255.209.205` with the backup + 61→63 migration plan
   above and `/healthz`/effective-version checks.
3. Live acceptance: 17 moderation classes, 13 MTProto identity classes and the
   affected UI, in the canonical test chat.
