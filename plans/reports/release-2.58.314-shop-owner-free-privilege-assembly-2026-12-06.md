# Release 2.58.314 — SHOP-OWNER-FREE-PRIVILEGE-01 assembly

**Date:** 2026-12-06
**Base production:** `fb901819e31e309dbcc91f9f11c9af5a5b330a63` (2.58.313 delivery head)
**Commercial extraction line:** `release/2.58.314-shop-commercial-extract` (`011caf055` candidate, `cc5c88259` integration tip)
**Reviewed code before version step:** `44e71fed0567d9bbcf635e7f38ca5a9d001aeedc`
**Version-step release identity:** `bd243c788a57acf1bcec55d81e0634b288d37b21` (`APP_VERSION 2.58.313 -> 2.58.314`)
**Final candidate tip:** this evidence commit (direct child of `bd243c788`; code is exactly `44e71fed0` plus version strings only)
**Deployed:** NO — no push, SSH, `systemctl`, Gateway, live Telegram or production DB action.

## Included approved components

| Component | Approved candidate / evidence |
|---|---|
| SHOP-CHAT-CONFIG-ARCH-01 | `f82d4c56d`, review r2 `eb8880b56` (design decisions implemented by CORE/WEB) |
| SHOP-CHAT-CONFIG-CORE-01 | `ad56cda2`, review r4 `2af732b4d` |
| SHOP-DYNAMIC-CATALOG-CORE-01 | `6291e8cc`, review r5 `26e428c5b` |
| SHOP-CHAT-CONFIG-WEB-01 | `b79d2da78`, review r9 `0fb040d5c` |
| SHOP-TESTS-BASELINE-TRIAGE-01 | `58a9bac`, review r2 `bc67e3c95` (test-clock infrastructure only) |
| SHOP-OWNER-FREE-PRIVILEGE-01 | main contract independently approved; display/execution follow-ups fixed in `87a9a14b8`, `d8b9e9102`, `46a08e62e`, `44e71fed0`; stale-preview, `/shop buy`, avatar and web boundaries covered by real regressions |
| UI-FALSE-403-TOAST-01 | live finding, fixed in `586fcb62b`; background admin 403 is silent, explicit action 403 still visible |

The commercial extraction report is `plans/reports/shop-commercial-extract-2026-12-06.md`. It records the
approved extraction candidates, the test-only prerequisite and the conflict resolution. The owner-free
privilege and false-403 fixes are the subsequent approved follow-ups on this branch.

## Version step

`APP_VERSION` changed `2.58.313 -> 2.58.314` in exactly **5 files / 9 occurrences**:
`config/settings.py` (1), `plans/docs/param-registry-round1025.meta.md` (1),
`tests/test_q07_field_stats.py` (3), `tools/ui_mod_acl_m4b2_status_e2e.py` (3),
`tools/ui_mod_acl_m4b3_status_e2e.py` (1). No other occurrences in these pin files remain.
No logic, schema, flag, endpoint, prompt or media change in the version commit.

## Migration / fingerprint

The commercial extraction includes one idempotent **data** migration for per-chat shop overrides.
`SHOP_PRICING_MIGRATION_FINGERPRINT` must be computed read-only from production immediately before
the migration. Empty or mismatched fingerprint → `blocked_source_mismatch`: marker is not set and
nothing is written. Existing orders/grants/balances/votes/ledger are not recalculated or deleted.
This candidate adds **no schema/DDL and does not bump `user_version`**; the production schema line
remains unchanged (shop panel v61).

## Rollback

Previous production release: `fb901819e` (2.58.313). This candidate is code-only for schema purposes:
revert to `fb901819e` / the release branch tip if the candidate must be withdrawn. If the one-time
shop pricing migration was applied, restore the legacy shop keys from its existing source snapshot
per `shop-commercial-extract-2026-12-06.md`; do not delete `chat_params`. A missing fingerprint keeps
the migration blocked, so no silent partial state is introduced.

## Test summary

- Owner-free / web / panel subset after the version bump: **132 passed, 1 skipped**.
- Full shop suite before the version step: **1286 passed, 1 skipped**.
- Version-pin subset (`tests/version_contract.py`, `tests/test_release_manifest.py`,
  `tests/test_q07_field_stats.py`): **30 passed**.
- RED on the pre-fix base `46a08e62e`: the three new execution regressions fail
  (`/shop buy` invalid price, avatar invalid prepare, avatar stale invalid confirm); all pass on this
  candidate.
- `py_compile` for the changed version-pin files: OK. `git diff --check`: clean.
- Shop JS (`test_js_unit_shop_ui`, `test_js_unit_shop_chat_config_web`): **2 passed**.
