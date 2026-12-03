# Release 2.58.307 тАФ assembly (FROZEN candidate for independent review)

**╨Ф╨░╤В╨░:** 2026-12-04
**╨Т╨╡╤В╨║╨░:** `release-2-58-307` (╤Б╨╛╨╖╨┤╨░╨╜╨░ ╨╛╤В `599fe77eb`, production 2.58.306)
**Worktree:** `C:\Users\main\.config\opencode\WorkspaceData\worktrees\c742e4de9e92c489\RELEASE-2-58-307-d78c383a9cd6-f67a8f44`
**╨Ы╨╕╨╜╨╕╤П:** production-frozen `release-2-58-306` @ `599fe77eb`, ╨Э╨Х master.
**╨б╤В╨░╤В╤Г╤Б:** FROZEN. ╨Ф╨╡╨┐╨╗╨╛╨╣, ╤А╨╡╤Б╤В╨░╤А╤В, live-╤Б╨╛╨╛╨▒╤Й╨╡╨╜╨╕╤П ╨Э╨Х ╨▓╤Л╨┐╨╛╨╗╨╜╤П╨╗╨╕╤Б╤М.

## 1. ╨Ъ╨╛╨╝╨╝╨╕╤В╤Л ╨╕ merge-╤А╨╛╨┤╨╕╤В╨╡╨╗╨╕

| ╨а╨╛╨╗╤М | Commit | Merge-╤А╨╛╨┤╨╕╤В╨╡╨╗╨╕ |
|---|---|---|
| ╨С╨░╨╖╨░ (production freeze 2.58.306) | `599fe77eb9c143becf054a7c2f96d616fc8a3ae7` | тАФ |
| Interval term | `75c6c69d3` (`fix(interval): cover the requested schedule in the directive term`) | `1cbe2df79` = **`599fe77eb` + `75c6c69d3`** |
| Full-sequence delivery | `a6d286637` | `4c1d33efc` = **`1cbe2df79` + `a6d286637`** |
| Policy default-deny | `5ecca8998` (╨▓╨║╨╗╤О╤З╨░╨╡╤В r1 `1f8d71fd8`) | `5804b7538` = **`4c1d33efc` + `5ecca8998`** |
| Shop credits + own-@mention | `478c9b913` | `d590938cf` = **`5804b7538` + `478c9b913`** |
| Shop duration limits | `a4f8a2dfb` (╨▓╨║╨╗╤О╤З╨░╨╡╤В `45e3a4e4a`) | `b1e9d234a` = **`d590938cf` + `a4f8a2dfb`** |
| Grant-test clock (test-only) | `7d0789e98` | `9f8ecba87` = **`b1e9d234a` + `7d0789e98`** |
| Replan recovery | `ff9988199` | `ad01116bf` = **`9f8ecba87` + `ff9988199`** |
| Addressee resolution | `9fa5d1583` (╨▓╨║╨╗╤О╤З╨░╨╡╤В `1a37f1582`) | `08702aae0` = **`ad01116bf` + `9fa5d1583`** |
| Editable pre-confirmation | `9598e5aaa` (╨▓╨║╨╗╤О╤З╨░╨╡╤В `fb8d7f49d`) | `dece05919` = **`08702aae0` + `9598e5aaa`** |
| Version bump 2.58.307 | `92ff4192f` | тАФ |
| CRLF-hygiene ╤В╨╡╤Б╤В╨╛╨▓╤Л╤Е ╨┐╨╕╨╜-╤Д╨░╨╣╨╗╨╛╨▓ | `a19ce6435` (╤В╨╛╨╗╤М╨║╨╛ `tests/test_p0_prompts_core.py`, `tests/test_expression_isolation_followup.py`, ╤Б╨╛╨┤╨╡╤А╨╢╨╕╨╝╨╛╨╡ ╨┤╨╕╤Д╤Д╨░ +5/тИТ1) | тАФ |
| **Product freeze** | **`a19ce6435c98b688fc2e0e9b20f2a3054d2133ea`** | ╨║╨░╨╜╨┤╨╕╨┤╨░╤В ╨┤╨╗╤П ╨┤╨╡╨┐╨╗╨╛╤П |
| Docs tip | ╤Н╤В╨╛╤В ╨╛╤В╤З╤С╤В (╨╜╨╡ ╨┤╨╡╨┐╨╗╨╛╨╕╤В╤Б╤П) | тАФ |

╨Я╤А╨╛╨▓╨╡╨╜╨░╨╜╤Б ╨║╨░╨╢╨┤╨╛╨│╨╛ ╨║╨░╨╜╨┤╨╕╨┤╨░╤В╨░:

| Item | Candidate | ╨Т╨╡╤В╨║╨░ | Review |
|---|---|---|---|
| 1 | `478c9b913` | `fix/shop-credits-mention-2026-12-04` | `plans/reports/review-shop-credits-mention-2026-12-04.md` тАФ APPROVED_FOR_RELEASE_PREPARATION |
| 2 | `a4f8a2dfb` | `fix/shop-duration-limits-2026-12-04` | `plans/reports/review-shop-duration-limits-2026-12-04.md` тАФ r2 APPROVED (DUR-01..05 ╨╖╨░╨║╤А╤Л╤В╤Л) |
| 3 | `5ecca8998` | `fix/policy-default-deny-2026-12-04` | `plans/reports/review-policy-default-deny-2026-12-04.md` тАФ r2 APPROVED (+ deploy drain condition) |
| 4 | `9fa5d1583` | `feat/addressee-resolution-2026-12-04` | `plans/reports/review-addressee-resolution-2026-12-04.md` тАФ r2 APPROVED (F1/F2 ╨╖╨░╨║╤А╤Л╤В╤Л) |
| 5 | `ff9988199` | `feat/shop-replan-recovery-2026-12-04` | `plans/reports/review-replan-recovery-2026-12-04.md` тАФ APPROVED + prompt-merge conditions |
| 6 | `75c6c69d3` | `fix/interval-term-2026-12-04` | `plans/reports/review-interval-term-2026-12-04.md` тАФ APPROVED |
| 7 | `a6d286637` | `feat/delivery-full-sequence-2026-12-04` | `plans/reports/review-delivery-full-sequence-2026-12-04.md` тАФ APPROVED + F-1/F-3 |
| 8 | `7d0789e98` | `fix/grant-tests-clock-2026-12-04` | `plans/reports/lp-tests-clock-review-2026-12-04.md` тАФ APPROVED (test-only) |
| 9 | `9598e5aaa` | `feat/editable-preconfirm` | `plans/reports/review-editable-preview-2026-12-04.md` тАФ r2 APPROVED (controlled deploy) |

**╨Я╤А╨╛╨▓╨╡╨╜╨░╨╜╤Б `172ef4c44` (PROD-EXEC-FOLLOWUP-01): ╨╛╤В╨┤╨╡╨╗╤М╨╜╨╛╨│╨╛ merge ╨╜╨╡ ╤В╤А╨╡╨▒╤Г╨╡╤В╤Б╤П ╨╕ ╨╛╨╜ ╨╜╨╡ ╨▓╤Л╨┐╨╛╨╗╨╜╤П╨╗╤Б╤П.**
`172ef4c44` ╨▓╨╗╨╕╤В ╨▓ 2.58.306 merge-╨║╨╛╨╝╨╝╨╕╤В╨╛╨╝ `e9f64b9cc`, ╨║╨╛╤В╨╛╤А╤Л╨╣ ╤П╨▓╨╗╤П╨╡╤В╤Б╤П ╨┐╤А╨╡╨┤╨║╨╛╨╝ ╨▒╨░╨╖╤Л `599fe77eb`;
`75c6c69d3` ╤Б╨╛╨╖╨┤╨░╨╜ ╨╜╨╡╨┐╨╛╤Б╤А╨╡╨┤╤Б╤В╨▓╨╡╨╜╨╜╨╛ ╨╛╤В `599fe77eb`, ╨┐╨╛╤Н╤В╨╛╨╝╤Г `172ef4c44` тАФ ╨╡╨│╨╛ ╨┐╤А╨╡╨┤╨╛╨║
(`git merge-base --is-ancestor 172ef4c44 75c6c69d3` = yes). ╨Ш╤В╨╛╨│╨╛╨▓╤Л╨╣ ╨╜╨░╨▒╨╛╤А 2.58.307 ╤Б╨╛╨┤╨╡╤А╨╢╨╕╤В ╨╡╨│╨╛ ╤А╨╛╨▓╨╜╨╛ ╨╛╨┤╨╕╨╜ ╤А╨░╨╖.

**`7d0789e98` ╨▓╨║╨╗╤О╤З╤С╨╜ ╨╛╤Б╨╛╨╖╨╜╨░╨╜╨╜╨╛ ╨╕ ╤Н╤В╨╛ ╨╖╨░╤П╨▓╨╗╨╡╨╜╨╛ ╤П╨▓╨╜╨╛:** foundation-╤В╨╡╤Б╤В╤Л ╤Н╤В╨╛╨│╨╛ ╤А╨╡╨╗╨╕╨╖╨░
(`tests/test_shop_union_grants.py` ├Ч3, `tests/test_shop_durable.py::test_shop_moderation_grant_union_with_real_action_grants`)
╨╜╨░ ╤З╨╕╤Б╤В╨╛╨╣ ╨▒╨░╨╖╨╡ `599fe77eb` ╨┐╨░╨┤╨░╤О╤В (`grant_unavailable`: ╨┐╨╕╨╜ `NOW=2026-12-02` + 3600 s ╤Б╤А╨╛╨║ ╨┐╤А╨╛╤В╨╕╨▓ ╤А╨╡╨░╨╗╤М╨╜╤Л╤Е ╤З╨░╤Б╨╛╨▓),
╨░ ╤Б `7d0789e98` ╨┐╤А╨╛╤Е╨╛╨┤╤П╤В. ╨Я╤А╨╛╨▓╨╡╤А╨╡╨╜╨╛: base 4 failed / candidate 4 passed ╨╜╨░ ╤В╨╡╤Е ╨╢╨╡ ╤З╨╡╤В╤Л╤А╤С╤Е node id.

**╨Э╨╡ ╨▓╤Е╨╛╨┤╤П╤В ╨▓ 2.58.307 (╨╕ ╨╜╨╡ ╨▓╨╗╨╕╨▓╨░╨╗╨╕╤Б╤М):**
`a6a14e3f`/`a79bf9f2` (plan delivery shape) тАФ ╨╛╤В╨┤╨╡╨╗╤М╨╜╤Л╨╣ ╤Б╨╗╨╡╨┤╤Г╤О╤Й╨╕╨╣ ╤А╨╡╨╗╨╕╨╖ ╨▓╨╝╨╡╤Б╤В╨╡ ╤Б lexical remainder;
`05e7290c0` (lexical removal). `a6d286637` ╨╛╤В ╨╜╨╕╤Е ╨╜╨╡ ╨╖╨░╨▓╨╕╤Б╨╕╤В ╨╕ ╨▓╨╛╨║╤А╤Г╨│ ╨╜╨╕╤Е ╨╜╨╡ ╨┐╨╡╤А╨╡╤Б╤В╨░╨▓╨╗╤П╨╗╤Б╤П.

## 2. Version bump

`APP_VERSION = "2.58.307"`. ╨а╨╛╨▓╨╜╨╛ **5 ╤Д╨░╨╣╨╗╨╛╨▓ / 9 ╨▓╤Е╨╛╨╢╨┤╨╡╨╜╨╕╨╣**:

| ╨д╨░╨╣╨╗ | ╨Т╤Е╨╛╨╢╨┤╨╡╨╜╨╕╨╣ |
|---|---|
| `config/settings.py` | 1 (`APP_VERSION`) |
| `plans/docs/param-registry-round1025.meta.md` | 1 (`**APP_VERSION:**`) |
| `tests/test_q07_field_stats.py` | 3 |
| `tools/ui_mod_acl_m4b2_status_e2e.py` | 3 |
| `tools/ui_mod_acl_m4b3_status_e2e.py` | 1 (`PROD_VERSION`) |

`2.58.306` ╨┐╨╛╤Б╨╗╨╡ bump ╨╛╤Б╤В╨░╤С╤В╤Б╤П ╤В╨╛╨╗╤М╨║╨╛ ╨║╨░╨║ ╨┐╤А╨╛╨▓╨╡╨╜╨░╨╜╤Б ╨▓ `tests/test_interval_term_2026_12_04.py`
(`"(2.58.306 live)"` тАФ ╨▓╨╡╤А╤Б╨╕╤П, ╨│╨┤╨╡ ╨╜╨░╨▒╨╗╤О╨┤╨░╨╗╤Б╤П ╨┤╨╡╤Д╨╡╨║╤В). `tests/version_contract.py` /
`tests/test_release_manifest.py` ╨┐╤А╨╛╨▓╨╡╤А╤П╤О╤В ╤Б╨╛╨│╨╗╨░╤Б╨╛╨▓╨░╨╜╨╜╨╛╤Б╤В╤М, ╨░ ╨╜╨╡ ╨║╨╛╨╜╨║╤А╨╡╤В╨╜╨╛╨╡ ╤З╨╕╤Б╨╗╨╛: **20 passed**.

## 3. Prompt seals / pins тАФ ╤З╨╡╤Б╤В╨╜╤Л╨╣ ╨╛╨┤╨╜╨╛╨║╤А╨░╤В╨╜╤Л╨╣ ╨┐╨╡╤А╨╡╤Б╤З╤С╤В

Prompt-╨║╨╛╨╜╤Д╨╗╨╕╨║╤В╤Л ╤А╨░╨╖╤А╨╡╤И╨╡╨╜╤Л ╨┐╨╛ ╤Б╨╝╤Л╤Б╨╗╤Г: `shop.task_plan` (replan тЖТ `-05`), `shop.moderation.intent`
(addressee тЖТ `-02`), ╨╜╨╛╨▓╤Л╨╣ `shop.moderation.edit_intent` (editable тЖТ `-01`). ╨Ю╨▒╤Й╨╕╨╣ roster-╨▒╨╗╨╛╨║ ╤Б╨┤╨╡╨╗╨░╨╜
data-only (╨╕╨╝╨╡╨╜╨░ ╨┐╨╛╨╗╨╡╨╣ ╨╖╨░╨┤╨░╤С╤В consumer: moderation тАФ `target_ref`/`target_username`/`needs_clarification`,
task-planner тАФ `targets.addressed_ref`/`needs`), ╨┐╨╛╤Н╤В╨╛╨╝╤Г ╨┤╨▓╨░ ╨║╨╛╨╜╤В╤А╨░╨║╤В╨░ ╨╜╨╡ ╨┐╤А╨╛╤В╨╕╨▓╨╛╤А╨╡╤З╨░╤В ╨┤╤А╤Г╨│ ╨┤╤А╤Г╨│╤Г.
╨Я╨╕╨╜ ╨╜╨░╨▒╨╛╤А╨░ ╨┐╨╡╤А╨╡╤Б╤З╨╕╤В╨░╨╜ ╨Ю╨Ф╨Ш╨Э ╤А╨░╨╖ ╨╕╨╖ ╤Д╨░╨║╤В╨╕╤З╨╡╤Б╨║╨╛╨│╨╛ ╤А╨╡╨╡╤Б╤В╤А╨░ ╨┐╨╛╤Б╨╗╨╡ ╨▓╤Б╨╡╤Е merge:

| ╨Я╤А╨╛╨▓╨╡╤А╨║╨░ | ╨Ч╨╜╨░╤З╨╡╨╜╨╕╨╡ |
|---|---|
| `FACTORY_SET_SHA256_12` | `e7526810f638` |
| `factory_set_fingerprint()` | `e7526810f638` (╤Б╨╛╨▓╨┐╨░╨┤╨░╨╡╤В) |
| `seal_integrity()` | `{}` |
| `shop.task_plan` | `('shop-task-plan-05', '02654a5d4149')` |
| `shop.moderation.intent` | `('shop-moderation-intent-02', '183dbd4b7540')` |
| `shop.moderation.edit_intent` | `('shop-moderation-edit-intent-01', 'a6e3755a7738')` |
| ╨┤╨▓╨╛╨╣╨╜╨╛╨╣ ╨╗╨╕╤В╨╡╤А╨░╨╗ ╨▓ ╤В╨╡╤Б╤В╨░╤Е | `tests/test_expression_isolation_followup.py`, `tests/test_p0_prompts_core.py` = `e7526810f638` |
| `tests/test_evol018_prompt_audit.py` | 85 ╨║╨░╨╜╨┤╨╕╨┤╨░╤В╨╛╨▓ / 83 ╨╖╨░╨║╤А╤Л╤В╨╛ / 2 allowlist / 0 outside |
| `docs/prompt-versioning-contract.md` ┬з2/┬з5 | 371 ╤Д╨░╨╣╨╗ / 85 ╨║╨░╨╜╨┤╨╕╨┤╨░╤В╨╛╨▓ / 83 ╨╖╨░╨║╤А╤Л╤В╨╛ |

`tests/test_evol018_prompt_audit.py`, `test_p0_prompts_core.py`, `test_expression_isolation_followup.py`,
`test_prompt_field_audit.py`, `test_release_manifest.py` тЖТ **58 passed, 1 failed**; ╨╡╨┤╨╕╨╜╤Б╤В╨▓╨╡╨╜╨╜╨╛╨╡ ╨┐╨░╨┤╨╡╨╜╨╕╨╡ тАФ
`test_prompt_field_audit.py::test_every_editable_prompt_has_reachable_surface` (`direct.base.synthesizer`),
╨▓╨╛╤Б╨┐╤А╨╛╨╕╨╖╨▓╨╡╨┤╨╡╨╜╨╛ ╨╕╨┤╨╡╨╜╤В╨╕╤З╨╜╨╛ ╨╜╨░ ╤З╨╕╤Б╤В╨╛╨╣ ╨▒╨░╨╖╨╡ `599fe77eb` (**pre-existing**, ╨╜╨╡ ╤Б╨▓╤П╨╖╨░╨╜ ╤Б ╤А╨╡╨╗╨╕╨╖╨╛╨╝).

## 4. Schema тАФ ╨╝╨╕╨│╤А╨░╤Ж╨╕╨╕ ╨Э╨Х╨в (╨┤╨╛╨║╨░╨╖╨░╨╜╨╛)

- `git rev-parse 599fe77eb:services/database.py` == `git hash-object services/database.py`
  == `afd16c5dbf6e4eee6033b45f0888783196693fe2` тЖТ **╨▒╨░╨╣╤В-╨╕╨┤╨╡╨╜╤В╨╕╤З╨╡╨╜**.
- ╨Т diff `599fe77eb..HEAD` ╨┐╨╛ `services/ handlers/ web/ config/ bot.py` ╨╜╨╡╤В ╨╜╨╕ ╨╛╨┤╨╜╨╛╨╣ ╨┤╨╛╨▒╨░╨▓╨╗╨╡╨╜╨╜╨╛╨╣ ╤Б╤В╤А╨╛╨║╨╕
  `CREATE TABLE|ALTER TABLE|DROP TABLE|CREATE INDEX|DROP INDEX|SCHEMA_VERSION=|MIGRATION_STEP` (╨┐╤Г╤Б╤В╨╛).
- `DIRECTIVES_SCHEMA_VERSION = 54`, `ACTION_GRANTS_SCHEMA_VERSION = 52` (╨▒╨╡╨╖ ╨╕╨╖╨╝╨╡╨╜╨╡╨╜╨╕╨╣).
- ╨Ф╨╡╨╣╤Б╤В╨▓╤Г╤О╤Й╨░╤П ╤Б╤Е╨╡╨╝╨░ ╨╛╤Б╤В╨░╤С╤В╤Б╤П **v59**; ╨╜╨╛╨▓╤Л╤Е `pre_migration_*.db` ╨╜╨╡ ╨▒╤Г╨┤╨╡╤В.

**╨Т╨╡╤А╨┤╨╕╨║╤В: code-only release, schema v59, DDL 0, backup/restore ╨╜╨╡ ╤В╤А╨╡╨▒╤Г╨╡╤В╤Б╤П. Owner settings ╨╜╨╡ ╨┐╨╡╤А╨╡╨┐╨╕╤Б╤Л╨▓╨░╤О╤В╤Б╤П.**

`tools/release_manifest.py --dry-run` ╨▓ release-worktree (╨▒╨╡╨╖ ╨╖╨░╨┐╨╕╤Б╨╕): `deployed_sha=a19ce6435`,
`version=2.58.307`, `effect=deploy`, `dirty_tracked=false`, `release_branch=release-2-58-307`.
`previous_sha=null` ╨╛╨╢╨╕╨┤╨░╨╡╨╝╨╛: ╨▓ ╤З╨╕╤Б╤В╨╛╨╝ worktree ╨╜╨╡╤В `.deploy/release.json`; ╨╜╨░ production ╤В╨░╨╝ `599fe77eb` / `2.58.306`.

## 5. ╨Ш╨╖╨╝╨╡╨╜╤С╨╜╨╜╤Л╨╡ ╤Д╨░╨╣╨╗╤Л

`599fe77eb..HEAD`: **66 ╤Д╨░╨╣╨╗╨╛╨▓, +9149 / тИТ1390**. ╨Ъ╨╗╤О╤З╨╡╨▓╤Л╨╡: `services/managed_directives.py` (+893),
`services/shop_moderation_intake.py` (+982), `services/shop_task_plan.py` (+778),
`services/addressee_resolution.py` (new 465), `services/shop_moderation_intent.py` (+427),
`handlers/shop_panel.py` (+279), `services/shop_panel.py` (+279), action policy/runtime/registry,
`services/image_credits.py` (+91), `services/shop_catalog.py` (+93), prompt registry (+51), 9 ╨╜╨╛╨▓╤Л╤Е
test-╤Д╨░╨╣╨╗╨╛╨▓ (addressee, interval term, full sequence, policy deny, duration limits, editable preview,
shop live fixes, replan recovery, `tests/support/grant_clock.py`) ╨╕ ╤А╨░╤Б╤И╨╕╤А╨╡╨╜╨╜╤Л╨╡ ╤Б╤Г╤Й╨╡╤Б╤В╨▓╤Г╤О╤Й╨╕╨╡,
`services/database.py` тАФ ╨╜╨╡ ╨╕╨╖╨╝╨╡╨╜╤С╨╜.

## 6. Merge-╤А╨╡╤И╨╡╨╜╨╕╤П ╨┐╨╛ ╨║╨╛╨╜╤Д╨╗╨╕╨║╤В╨░╨╝ (╨┐╨╛ ╤Б╨╝╤Л╤Б╨╗╤Г, ╨▒╨╡╨╖ ╨┐╨╛╤В╨╡╤А╨╕ approved-╨┐╨╛╨▓╨╡╨┤╨╡╨╜╨╕╤П)

1. **`managed_directives.py` (full-sequence + interval-term + policy-deny)**: ╨░╨▓╤В╨╛-merge, ╨╖╨░╤В╨╡╨╝ ╤А╨╡╨▓╤М╤О
   ╨╛╨▒╤К╨╡╨┤╨╕╨╜╤С╨╜╨╜╨╛╨│╨╛ ╨║╨╛╨┤╨░; term-floor ╨╕ per-part cursor ╤Б╨╛╤Б╤Г╤Й╨╡╤Б╤В╨▓╤Г╤О╤В, `_delivery_result` ╤В╨╡╨┐╨╡╤А╤М ╤Б╤А╨░╨▓╨╜╨╕╨▓╨░╨╡╤В
   `sent_count` ╤Б `len(units)` (F-1), FloodWait-retry ╤З╨╡╤А╨╡╨╖ `with_live_gate` тЖТ `gate.assert_live()`
   ╨┐╨╡╤А╨╡╨┐╤А╨╛╨▓╨╡╤А╤П╨╡╤В live-╤Б╨╛╤Б╤В╨╛╤П╨╜╨╕╨╡ ╨┐╨╛╤Б╨╗╨╡ ╨╛╨╢╨╕╨┤╨░╨╜╨╕╤П (F-3); ╨┤╨╛╨▒╨░╨▓╨╗╨╡╨╜╤Л ╤В╨╡╤Б╤В╤Л ╨╜╨░ ╨╛╨▒╨░.
2. **`shop_moderation_intake/intent` (addressee + limits + editable)**:
   - `_clarify` ╨┐╤А╨╕╨╜╨╕╨╝╨░╨╡╤В ╨╛╨┤╨╜╨╛╨▓╤А╨╡╨╝╨╡╨╜╨╜╨╛ typed pending intent (editable) ╨╕ `established` addressee;
     ╤Б╨╛╤Е╤А╨░╨╜╤С╨╜╨╜╤Л╨╣ addressee ╨╜╨╡ ╤В╨╡╤А╤П╨╡╤В╤Б╤П ╨┐╤А╨╕ ╤Г╤В╨╛╤З╨╜╨╡╨╜╨╕╨╕;
   - `_describe_moderation` ╨╖╨░╨▓╨╡╤А╤И╨░╨╡╤В╤Б╤П ╨╛╨▒╤Й╨╕╨╝ `_finalize_moderation` (editable) ╨╕ ╤Б╨╛╤Е╤А╨░╨╜╤П╨╡╤В
     roster/established-╤А╨╡╨╖╨╛╨╗╨▓, ╤А╨░╨╖╤А╨╡╤И╨╡╨╜╨╕╨╡ ╨╜╨╡╨╛╨┤╨╜╨╛╨╖╨╜╨░╤З╨╜╨╛╤Б╤В╨╕ ╨╕ 60 s-╨╝╨╕╨╜╨╕╨╝╤Г╨╝ (limits);
   - `confirm` ╤Б╨╛╤Е╤А╨░╨╜╤П╨╡╤В CAS `preview -> purchasing` + revision-guard (`preview_changed`) ╨╕
     ╨┐╤А╨╡╨┤╨╛╨┐╨╗╨░╤В╨╜╤Л╨╣ `verify_target` (addressee);
   - `edit_field` ╨┤╨╗╤П ╨░╨┤╤А╨╡╤Б╨░╤В╨░: identity ╨▒╨╡╤А╤С╤В╤Б╤П ╤В╨╛╨╗╤М╨║╨╛ ╨╕╨╖ reply/roster/stored addressee;
     `target_mention` ╨╕╨╖ edit-╨┐╤А╨╛╨╝╨┐╤В╨░ тАФ cross-check (exact roster match), ╨╜╨╡ identity-key;
   - fingerprint ╨┐╨╛╨║╤А╤Л╨▓╨░╨╡╤В product, params, duration, price ╨╕ live-conflict (╤В╨╡╤А╨╝╨╕╨╜ ╨▓╤Е╨╛╨┤╨╕╤В).
3. **`prompt_registry.py`**: ╤В╤А╨╕ ╨┐╨░╤А╤Л label/seal ╨╕ ╨╛╨▒╤Й╨╕╨╣ fingerprint тАФ ╨┐╨╡╤А╨╡╤Б╤З╨╕╤В╨░╨╜╤Л ╨╛╨┤╨╕╨╜ ╤А╨░╨╖ (╤Б╨╝. ┬з3).
4. **`bot.py` / `smartmodule_utils.py`**: directive sender ╤Б╤В╨░╨╗ gate-aware ╨╛╨▒╤К╨╡╨║╤В╨╛╨╝; `send_chunked_reply`
   ╨┐╨╛╨╗╤Г╤З╨╕╨╗ ╨╜╨╡╨╛╨▒╤П╨╖╨░╤В╨╡╨╗╤М╨╜╤Л╨╣ `retry_guard` (╨▒╨╡╨╖ ╨╜╨╡╨│╨╛ ╨┐╨╛╨▓╨╡╨┤╨╡╨╜╨╕╨╡ ╨▒╨░╨╣╤В-╨▓-╨▒╨░╨╣╤В ╨┐╤А╨╡╨╢╨╜╨╡╨╡).
5. **╨в╨╡╤Б╤В╤Л**: ╤Д╨╕╨║╤Б╤В╤Г╤А╤Л editable/limits, ╨║╨╛╤В╨╛╤А╤Л╨╡ ╨╛╨┐╨╕╤А╨░╨╗╨╕╤Б╤М ╨╜╨░ ╨╜╨╡╤Г╤В╨╛╤З╨╜╤С╨╜╨╜╨╛╨╡ display-name ╤Г╨┐╨╛╨╝╨╕╨╜╨░╨╜╨╕╨╡,
   ╨┐╨╡╤А╨╡╨▓╨╡╨┤╨╡╨╜╤Л ╨╜╨░ ╤Б╤В╤А╤Г╨║╤В╤Г╤А╨╜╤Л╨╣ `target_ref="reply"` (╤Б╨╡╨╝╨░╨╜╤В╨╕╨║╨░ addressee: ╨╜╨╡╤А╨░╨╖╤А╨╡╤И╤С╨╜╨╜╨╛╨╡ ╨╕╨╝╤П тЖТ ╤Г╤В╨╛╤З╨╜╨╡╨╜╨╕╨╡,
   ╨░ ╨╜╨╡ fallback ╨╜╨░ reply). ╨Р╤Б╤Б╨╡╤А╤В╤Л ╤Б╨╛╤Е╤А╨░╨╜╨╡╨╜╤Л/╤Г╤Б╨╕╨╗╨╡╨╜╤Л, ╨╜╨╕ ╨╛╨┤╨╕╨╜ ╤В╨╡╤Б╤В ╨╜╨╡ ╤Г╨┤╨░╨╗╤С╨╜ ╨╕ ╨╜╨╡ ╨╛╤Б╨╗╨░╨▒╨╗╨╡╨╜.
6. **CRLF-╤И╤Г╨╝**: ╨┤╨▓╨░ prompt-╨┐╨╕╨╜-╤В╨╡╤Б╤В╨░ ╨▒╤Л╨╗╨╕ ╤Б╨╗╤Г╤З╨░╨╣╨╜╨╛ ╨╜╨╛╤А╨╝╨░╨╗╨╕╨╖╨╛╨▓╨░╨╜╤Л ╨▓ LF; ╨▓╨╛╤Б╤Б╤В╨░╨╜╨╛╨▓╨╗╨╡╨╜╤Л CRLF
   (`a19ce6435`), ╨┤╨╕╤Д╤Д ╨║ ╨▒╨░╨╖╨╡ ╤Б╨╜╨╛╨▓╨░ +5/тИТ1.

## 7. ╨в╨╡╤Б╤В╤Л (release worktree, venv ╨┐╤А╨╛╨╡╨║╤В╨░)

### Targeted (candidate `a19ce6435`)

| ╨Э╨░╨▒╨╛╤А | ╨а╨╡╨╖╤Г╨╗╤М╤В╨░╤В |
|---|---|
| credits, duration, vote lifecycle, personality/task, addressee, moderation intent/intake, vote store, editable preview, votes handlers, panel, web (12 ╤Д╨░╨╣╨╗╨╛╨▓) | **310 passed** |
| replan, interval term, exec interval grant, full sequence, policy default-deny, union grants, durable, vote simulation, managed directives, schedule calendar, prod agentic delivery, task delivery state, shop agentic execution, action runtime ├Ч2, action grants, diagnostic policy, smartmodule utils, prod exec followup (19 ╤Д╨░╨╣╨╗╨╛╨▓) | **581 passed** |
| prompt audit / pins / field audit / release manifest | **58 passed, 1 failed** (pre-existing `direct.base.synthesizer`, ╨╕╨┤╨╡╨╜╤В╨╕╤З╨╜╨╛ ╨╜╨░ ╨▒╨░╨╖╨╡) |
| `compileall` (services, handlers, web, config, bot.py, tools) | exit 0 |
| `git diff --check 599fe77eb..HEAD` | exit 0 |

### Broad `-k "shop or vote or grant or managed_directive or schedule_calendar or delivery"`

| Tree | ╨а╨╡╨╖╤Г╨╗╤М╤В╨░╤В |
|---|---|
| Candidate `a19ce6435` | **1288 passed, 4 failed**, 24202 deselected (293.69 s) |
| Clean baseline `599fe77eb` (detached worktree) | **1173 passed, 8 failed**, 24158 deselected (217.85 s) |

╨Я╨░╨┤╨╡╨╜╨╕╤П candidate (╨▓╤Б╨╡ 4 тАФ base-identical, ╨▓╨╛╤Б╨┐╤А╨╛╨╕╨╖╨▓╨╡╨┤╨╡╨╜╤Л ╨┐╨╛╤И╤В╤Г╤З╨╜╨╛ ╨╜╨░ `599fe77eb`):

1. `tests/test_initiative_delivery_telemetry.py::test_send_records_actual_reply_form_and_ledger_parent`
2. `tests/test_initiative_delivery_telemetry.py::test_mismatch_chosen_reply_sent_chat_keeps_reason`
3. `tests/test_ur_f_inspector_step1.py::test_evicted_quoted_thread_line_reports_no_delivery`
4. `tests/test_ur_f_inspector_step1.py::test_quote_on_cut_header_line_still_reports_delivery`

╨Ф╨╛╨┐╨╛╨╗╨╜╨╕╤В╨╡╨╗╤М╨╜╨╛ baseline ╨┐╨░╨┤╨░╨╡╤В ╨╜╨░ 4 grant-╤В╨╡╤Б╤В╨░╤Е (`test_shop_durable` ├Ч1, `test_shop_union_grants` ├Ч3,
`grant_unavailable`), ╨║╨╛╤В╨╛╤А╤Л╨╡ candidate ╨┐╤А╨╛╤Е╨╛╨┤╨╕╤В: ╤Н╤В╨╛ ╤А╨╛╨▓╨╜╨╛ ╤В╨╛, ╤З╤В╨╛ ╨╕╤Б╨┐╤А╨░╨▓╨╗╤П╨╡╤В `7d0789e98`
(╤Б╨╝. ┬з1). ╨Э╨╛╨▓╤Л╤Е ╨┐╨░╨┤╨╡╨╜╨╕╨╣ ╨╛╤В╨╜╨╛╤Б╨╕╤В╨╡╨╗╤М╨╜╨╛ ╨▒╨░╨╖╤Л ╨╜╨╡╤В; +115 passed = ╨╜╨╛╨▓╤Л╨╡ ╤В╨╡╤Б╤В╤Л ╤А╨╡╨╗╨╕╨╖╨░.

## 8. Registry / pins / settings

- `FACTORY_SET_SHA256_12 == factory_set_fingerprint() == e7526810f638`, `seal_integrity() == {}` (┬з3).
- `owner settings`/per-chat overrides ╨╜╨╡ ╨┐╨╡╤А╨╡╨┐╨╕╤Б╤Л╨▓╨░╤О╤В╤Б╤П: ╤А╨╡╨╗╨╕╨╖ ╨╜╨╡ ╨┤╨╛╨▒╨░╨▓╨╗╤П╨╡╤В ╨║╨╗╤О╤З╨╡╨╣ ╨╕ ╨╜╨╡ ╨╝╨╡╨╜╤П╨╡╤В ╤А╨╡╨╡╤Б╤В╤А ╨┐╨░╤А╨░╨╝╨╡╤В╤А╨╛╨▓
  (╨╡╨┤╨╕╨╜╤Б╤В╨▓╨╡╨╜╨╜╨╛╨╡ ╤Г╨┐╨╛╨╝╨╕╨╜╨░╨╜╨╕╨╡ ╨▓╨╡╤А╤Б╨╕╨╕ ╨▓ `param-registry` meta ╨╛╨▒╨╜╨╛╨▓╨╗╨╡╨╜╨╛).
- Prompt-╨░╤Г╨┤╨╕╤В: 85/83/2/0 (┬з3).

## 9. Deployment steps (╨▓ ╤Н╤В╨╛╨╣ ╨╖╨░╨┤╨░╤З╨╡ ╨Э╨Х ╨▓╤Л╨┐╨╛╨╗╨╜╤П╨╗╨╕╤Б╤М)

**╨Я╤А╨╡╨┤╤Г╤Б╨╗╨╛╨▓╨╕╨╡ (╨╕╨╖ review-policy-default-deny ┬з6, ╨╛╨▒╤П╨╖╨░╤В╨╡╨╗╤М╨╜╨╛):**
╨┤╤А╨╡╨╜╨╕╤А╨╛╨▓╨░╤В╤М shop-worker ╨╕ ╨┤╨╛ ╤А╨╡╤Б╤В╨░╤А╤В╨░ ╨╖╨░╨▓╨╡╤А╤И╨╕╤В╤М ╨╕╨╗╨╕ ╨╛╤В╨╝╨╡╨╜╨╕╤В╤М
(╨░) ╨╛╨┐╨╗╨░╤З╨╡╨╜╨╜╤Л╨╡/╨░╨▓╤В╨╛╤А╨╕╨╖╨╛╨▓╨░╨╜╨╜╤Л╨╡ ╨╖╨░╨║╨░╨╖╤Л ╨▒╨╡╨╖ `execution_ref`, ╨╕
(╨▒) ╨╖╨░╨║╨░╨╖╤Л ╨▓ `EXECUTING`, ╤З╨╡╨╣ ╨┐╨╗╨░╨╜ ╤Б╨╛╨┤╨╡╤А╨╢╨╕╤В `behavior`-╤И╨░╨│.
╨У╤А╨░╨╜╤В, ╨▓╤Л╨┤╨░╨╜╨╜╤Л╨╣ ╨┤╨╛ ╨┤╨╡╨┐╨╗╨╛╤П, ╨┐╨╛╤Б╨╗╨╡ ╨┤╨╡╨┐╨╗╨╛╤П ╨╜╨╡ ╨╝╨░╤В╤З╨╕╤В╤Б╤П (fail-closed, ╨▒╨╡╨╖ ╨┤╨▓╨╛╨╣╨╜╨╛╨│╨╛ ╤Б╨┐╨╕╤Б╨░╨╜╨╕╤П:
`grant_unavailable`), ╨┐╨╛╤Н╤В╨╛╨╝╤Г ╤В╨░╨║╨╕╨╡ ╨╖╨░╨║╨░╨╖╤Л ╨╜╨╡╨╗╤М╨╖╤П ╨╛╤Б╤В╨░╨▓╨╗╤П╤В╤М ┬л╨▓ ╨┐╨╛╨╗╤С╤В╨╡┬╗ ╤З╨╡╤А╨╡╨╖ ╤А╨╡╤Б╤В╨░╤А╤В.
╨Э╨╡ ╨╛╤Б╨╗╨░╨▒╨╗╤П╤В╤М capability-╨┐╤А╨╛╨▓╨╡╤А╨║╤Г, ╨╜╨╡ ╨┤╨╛╨▒╨░╨▓╨╗╤П╤В╤М `managed_behavior` ╨▓ ╤Б╤В╨░╤А╤Л╨╣ ╨│╤А╨░╨╜╤В, ╨╜╨╡ ╤Б╨╛╨╖╨┤╨░╨▓╨░╤В╤М ╨▓╤В╨╛╤А╨╛╨╣ ╨│╤А╨░╨╜╤В.

1. ╨Ю╨┐╤Г╨▒╨╗╨╕╨║╨╛╨▓╨░╤В╤М ╨▓╨╡╤В╨║╤Г non-force: `git push origin release-2-58-307` (tip тАФ freeze `a19ce6435`; docs-tip ╨╜╨░ ╨┐╤А╨╛╨┤╤Г╨║╤В ╨╜╨╡ ╨▓╨╗╨╕╤П╨╡╤В).
2. ╨Э╨░ production-╤Е╨╛╤Б╤В╨╡ (`/var/www/admin_bot`, SSH `root@192.255.209.205`):
   `git fetch origin --prune` тЖТ `git checkout -B release/2.58.307 a19ce6435`.
3. ╨Я╤А╨╛╨▓╨╡╤А╨╕╤В╤М exact identity ╨┤╨╛ ╤Б╤В╨░╤А╤В╨░: `git rev-parse HEAD` == `a19ce6435c98b688fc2e0e9b20f2a3054d2133ea`.
4. ╨Ч╨░╨┐╨╕╤Б╨░╤В╤М deploy-manifest **╨┤╨╛ ╤А╨╡╤Б╤В╨░╤А╤В╨░**: `venv/bin/python tools/release_manifest.py`
   (`effect=deploy`; tracked-╨┤╨╡╤А╨╡╨▓╨╛ ╤З╨╕╤Б╤В╨╛╨╡). ╨Я╤А╨╛╨▓╨╡╤А╨╕╤В╤М: `deployed_sha == a19ce6435`,
   `version == "2.58.307"`, `effect == "deploy"`, `previous_sha == 599fe77eb`,
   `previous_version == "2.58.306"`, `dirty_tracked == false`.
   ╨Х╤Б╨╗╨╕ `previous_sha` ╨╜╨╡ `599fe77eb` тАФ ╨╛╤Б╤В╨░╨╜╨╛╨▓╨╕╤В╤М╤Б╤П ╨╕ ╤А╨░╨╖╨╛╨▒╤А╨░╤В╤М, ╤А╨╡╤Б╤В╨░╤А╤В ╨╜╨╡ ╨▓╤Л╨┐╨╛╨╗╨╜╤П╤В╤М.
5. `systemctl restart admin_bot` (╨╡╨┤╨╕╨╜╤Б╤В╨▓╨╡╨╜╨╜╤Л╨╣ ╤И╤В╨░╤В╨╜╤Л╨╣ ╤А╨╡╤Б╤В╨░╤А╤В).
6. ╨Ф╨╛╨╢╨┤╨░╤В╤М╤Б╤П `active`, ╨▓╤Л╨┐╨╛╨╗╨╜╨╕╤В╤М post-deploy checks (┬з10).

## 10. Post-deploy checks (╨╛╨▒╤П╨╖╨░╤В╨╡╨╗╤М╨╜╤Л, ╨░╨│╨╡╨╜╤В╤Б╨║╨╕╨╡)

- **Identity:** `.deploy/release.json` / `ADMINBOT_DEPLOYED_SHA`: `verified_deployed`,
  `deployed_sha == checkout_sha == a19ce6435`, `version_provenance={runtime 2.58.307, manifest 2.58.307, consistent=true}`,
  `dirty=false`; `git rev-parse HEAD` == `a19ce6435`.
- **Version/health:** `APP_VERSION == "2.58.307"`; `/healthz` HTTP 200 `{"status":"ok","version":"2.58.307"}`;
  `/api/status` (signed initData) `bot.version=2.58.307`, `state=polling`; unit active, `NRestarts=0`.
- **Schema:** `PRAGMA user_version=59`; ╨▓ ╨╗╨╛╨│╨╡ ╨╜╨╡╤В `migration v60+`; ╨╜╨╛╨▓╤Л╤Е `pre_migration_*.db` тАФ 0.
- **Loaded code:** `services.addressee_resolution` ╨╕╨╝╨┐╨╛╤А╤В╨╕╤А╤Г╨╡╤В╤Б╤П; `managed_directives._send_unit` ╨╕
  `_delivery_result(..., unit_total)` ╨┐╤А╨╕╤Б╤Г╤В╤Б╤В╨▓╤Г╤О╤В; `shop_grants._capabilities_for` ╤Б╨╛╨┤╨╡╤А╨╢╨╕╤В `managed_behavior`.
- **Pins/registry:** `factory_set_fingerprint() == e7526810f638`; `shop.task_plan`/`shop.moderation.intent`/
  `shop.moderation.edit_intent` ╨┐╨╡╤З╨░╤В╨╕ ╨╕╨╖ ┬з3; settings/overrides ╤З╨╕╤В╨░╤О╤В╤Б╤П ╨▒╨╡╨╖ ╤Б╨▒╤А╨╛╤Б╨░.
- **Journal:** ╨╜╨╡╤В ╨╜╨╛╨▓╤Л╤Е ERROR-╨║╨╗╨░╤Б╤Б╨╛╨▓; shop/directive/vote ╤Ж╨╕╨║╨╗╤Л ╨╢╨╕╨▓╤Л.
- **Disk:** `python manage.py disk audit` ╨╕ `disk cleanup --apply` (deploy-╨┐╤Г╨╗ keep=2).
- **Controlled live rendered check (╤Г╤Б╨╗╨╛╨▓╨╕╨╡ editable-preview R2-6, ╤Б╤А╨░╨╖╤Г ╨┐╨╛╤Б╨╗╨╡ ╨┤╨╡╨┐╨╗╨╛╤П, rollback ╨│╨╛╤В╨╛╨▓):**
  ╨▓ ╨║╨░╨╜╨╛╨╜╨╕╤З╨╡╤Б╨║╨╛╨╝ ╤В╨╡╤Б╤В╨╛╨▓╨╛╨╝ ╤З╨░╤В╨╡ ┬л╨в╨╡╤Б╤В╨╛╨▓╨░╤П┬╗ (`config/test_environment.py::TEST_CHAT_ID`, `-1005778012842`)
  ╤З╨╡╤А╨╡╨╖ `tools.telegram_e2e` ╨┐╤А╨╛╨│╨╜╨░╤В╤М: preview-╨║╨░╤А╤В╨╛╤З╨║╤Г, ╨║╨░╨╢╨┤╤Г╤О field-╨║╨╜╨╛╨┐╨║╤Г (target/duration/action/proposal),
  ╨╡╤Б╤В╨╡╤Б╤В╨▓╨╡╨╜╨╜╤Г╤О ╨┐╤А╨░╨▓╨║╤Г, confirm ╤Б╨╛ ╤Б╤В╨░╤А╨╛╨╣ ╨║╨░╤А╤В╨╛╤З╨║╨╕ (╨┤╨╛╨╗╨╢╨╡╨╜ ╨▒╤Л╤В╤М ╨╛╤В╨║╨╗╨╛╨╜╤С╨╜ `preview_changed`/alert),
  ╨╛╤В╨║╨░╨╖ ╨┐╤А╨░╨▓╨║╨╕ ╨╛╨┐╤Г╨▒╨╗╨╕╨║╨╛╨▓╨░╨╜╨╜╨╛╨│╨╛ ╨┐╤А╨╡╨┤╨╗╨╛╨╢╨╡╨╜╨╕╤П; ╨╖╨░╤Д╨╕╨║╤Б╨╕╤А╨╛╨▓╨░╤В╤М ╤Б╤Л╤А╤Л╨╡ message id. UI ╨╜╨╡ ╤Б╤З╨╕╤В╨░╨╡╤В╤Б╤П ╨┐╤А╨╛╨▓╨╡╤А╨╡╨╜╨╜╤Л╨╝
  ╨┤╨╛ ╤Н╤В╨╛╨╣ ╨╖╨░╨┐╨╕╤Б╨╕. Cleanup тАФ ╤В╨╛╨╗╤М╨║╨╛ ╤Б╨▓╨╛╨╕ ╤В╨╡╤Б╤В╨╛╨▓╤Л╨╡ ╤Б╨╛╨╛╨▒╤Й╨╡╨╜╨╕╤П/╤Б╨╡╨░╨╜╤Б╤Л.

## 11. Code-only rollback

- **Rollback target:** `599fe77eb` / **2.58.306** (╨┐╤А╨╡╨┤╤Л╨┤╤Г╤Й╨╕╨╣ ╨┤╨╛╤Б╤В╨░╨▓╨╗╨╡╨╜╨╜╤Л╨╣ freeze).
- ╨Я╨╛╤Б╨╗╨╡╨┤╨╛╨▓╨░╤В╨╡╨╗╤М╨╜╨╛╤Б╤В╤М: `git checkout 599fe77eb` тЖТ `venv/bin/python tools/release_manifest.py --effect rollback`
  (╨╝╨░╨╜╨╕╤Д╨╡╤Б╤В ╨╖╨░╨┐╨╕╤И╨╡╤В `previous_sha=a19ce6435` ╨╕╨╖ ╤В╨╡╨║╤Г╤Й╨╡╨│╨╛ `.deploy/release.json`) тЖТ ╨┐╤А╨╛╨▓╨╡╤А╨╕╤В╤М
  (`deployed_sha == 599fe77eb`, `version == "2.58.306"`, `effect == "rollback"`) тЖТ `systemctl restart admin_bot`.
  ╨С╨╡╨╖ ╨┐╨╡╤А╨╡╨╖╨░╨┐╨╕╤Б╨╕ ╨╝╨░╨╜╨╕╤Д╨╡╤Б╤В╨░ identity ╨┤╨░╤Б╤В `sha_conflict`.
- ╨б╤Е╨╡╨╝╨░ ╤В╨░ ╨╢╨╡ (v59), ╨╝╨╕╨│╤А╨░╤Ж╨╕╨╣ ╨╜╨╡╤В, restore ╨С╨Ф ╨╜╨╡ ╤В╤А╨╡╨▒╤Г╨╡╤В╤Б╤П.
- ╨Я╨╡╤А╨╡╨┤ rollback ╨▒╨╡╨╖╨╛╨┐╨░╤Б╨╜╨╛ ╨╛╤В╨╝╨╡╨╜╨╕╤В╤М/╨┤╨╛╨╢╨┤╨░╤В╤М╤Б╤П ╨░╨║╤В╨╕╨▓╨╜╤Л╤Е ╨┤╨╕╤А╨╡╨║╤В╨╕╨▓ ╨╕ ╨╖╨░╨║╨░╨╖╨╛╨▓, ╤Б╨╛╨╖╨┤╨░╨╜╨╜╤Л╤Е ╨┐╨╛╨┤ 2.58.307
  (grant `expires_at` тАФ ╨╛╨▒╤Л╤З╨╜╨░╤П ╨║╨╛╨╗╨╛╨╜╨║╨░, DDL 0; ╨╜╨╛╨▓╤Л╨╣ ╨║╨╛╨┤ ╤А╨░╤Б╤И╨╕╤А╤П╨╗ ╤Б╤А╨╛╨║ ╨▓ ╨┐╤А╨╡╨┤╨╡╨╗╨░╤Е ╨╗╨╕╨╝╨╕╤В╨╛╨▓).
- Branch-level revert ╨╜╨╡ ╨╜╤Г╨╢╨╡╨╜: ╨┤╨╡╨┐╨╗╨╛╨╣ `599fe77eb` ╤Н╨║╨▓╨╕╨▓╨░╨╗╨╡╨╜╤В╨╡╨╜ ╨╕ ╨┐╤А╨╛╤Й╨╡.

## 12. ╨Ю╤Б╤В╨░╤В╨╛╤З╨╜╤Л╨╡ (╨╜╨╡ ╨▒╨╗╨╛╨║╨╕╤А╤Г╤О╤Й╨╕╨╡) ╨╜╨░╨▒╨╗╤О╨┤╨╡╨╜╨╕╤П

- Replan: ╤В╨╕╨┐╨╕╨╖╨╕╤А╨╛╨▓╨░╨╜╨╜╨╛╨╡ `task_parameters_required` ╨┐╨╛╨║╨░ ╨╜╨╡ ╨╕╨╝╨╡╨╡╤В buyer-facing consumer (╨▓╨╛╨┐╤А╨╛╤Б+╨┐╨╛╨▓╤В╨╛╤А
  ╨┐╨╛╤Б╨╗╨╡ ╨╛╨┐╨╗╨░╤В╤Л) тАФ planner-side slice ╨▒╨╡╨╖╨╛╨┐╨░╤Б╨╡╨╜ (fail-closed refund), ╨╜╨╛ ┬лclause 12┬╗ end-to-end
  ╨╖╨░╨║╤А╤Л╨▓╨░╨╡╤В╤Б╤П ╨╛╤В╨┤╨╡╨╗╤М╨╜╤Л╨╝ seam-╨╛╨╝; ╨▓ ╨╛╤В╤З╤С╤В╨╡ ╨╜╨╡ ╨▓╤Л╨┤╨░╤С╤В╤Б╤П ╨╖╨░ ╨┤╨╛╤Б╤В╨░╨▓╨╗╨╡╨╜╨╜╤Л╨╣ UI.
- Interval term: ╨║╨╛╨╝╨╝╨╡╤А╤З╨╡╤Б╨║╨╕╨╣ label `duration_seconds` ╨▓ quote ╨▓╤Б╤С ╨╡╤Й╤С ╤Б╤З╨╕╤В╨░╨╡╤В╤Б╤П ╨╛╤В ╨░╨║╤В╨╕╨▓╨░╤Ж╨╕╨╕ (╨║╨╛╤А╨╛╤З╨╡
  ╤Д╨░╨║╤В╨╕╤З╨╡╤Б╨║╨╛╨│╨╛ ╨╕╤Б╨┐╨╛╨╗╨╜╨╡╨╜╨╕╤П ╨▓ ╨┐╨╛╨╗╤М╨╖╤Г ╨┐╨╛╨╗╤М╨╖╨╛╨▓╨░╤В╨╡╨╗╤П) тАФ follow-up ╨▓ quote/preview pipeline.
- Editable: `price_changed` (╨▒╨╡╨╖ ╤Б╨╝╨╡╨╜╤Л revision) ╨┐╨╛╨║╨░╨╖╤Л╨▓╨░╨╡╤В unavailable, ╨╜╨╡ fresh-card; legacy `/shop buy`
  ╨╛╤Б╤В╨░╤С╤В╤Б╤П whole-description edit (hidden compatibility path, fingerprint ╨╜╨░ confirm ╨╡╤Б╤В╤М).
- `test_prompt_field_audit::test_every_editable_prompt_has_reachable_surface` тАФ pre-existing (`direct.base.synthesizer`).
- Broad: 4 base-identical ╨┐╨░╨┤╨╡╨╜╨╕╤П (┬з7) ╨╜╨╡ ╤Б╨▓╤П╨╖╨░╨╜╤Л ╤Б ╨╕╨╖╨╝╨╡╨╜╤С╨╜╨╜╤Л╨╝╨╕ ╨╝╨╛╨┤╤Г╨╗╤П╨╝╨╕.

## 13. ╨а╨░╨▒╨╛╤З╨╕╨╡ ╨║╨░╤В╨░╨╗╨╛╨│╨╕ (retention)

- Release worktree `...\RELEASE-2-58-307-d78c383a9cd6-f67a8f44` тАФ ╤Б╨╛╤Е╤А╨░╨╜╤П╨╡╤В╤Б╤П ╨┤╨╛ ╤А╨╡╨▓╤М╤О/╨┤╨╡╨┐╨╗╨╛╤П.
- Baseline worktree `...\RELEASE-2-58-307-BASE-96b7090e2b45-952f3ba9` (detached @ `599fe77eb`) тАФ
  ╤Б╨╛╤Е╤А╨░╨╜╤П╨╡╤В╤Б╤П ╨┤╨╛ ╨▓╨╡╤А╨┤╨╕╨║╤В╨░ Reviewer, ╨╖╨░╤В╨╡╨╝ `unit-close`/`worktree remove` (╨▒╨╡╨╖ `--force`).
- ╨Ъ╨░╨╜╨┤╨╕╨┤╨░╤В╨╜╤Л╨╡ worktree-╤Л ╨╜╨╡ ╨╖╨░╨║╤А╤Л╨▓╨░╨╗╨╕╤Б╤М ╨╕ ╨╜╨╡ ╨╕╨╖╨╝╨╡╨╜╤П╨╗╨╕╤Б╤М.

## 14. ╨Ш╤В╨╛╨│

Release 2.58.307 ╤Б╨╛╨▒╤А╨░╨╜ ╨╜╨░ production-╨╗╨╕╨╜╨╕╨╕ `599fe77eb`: ╨┤╨╡╨▓╤П╤В╤М ╨╛╨┤╨╛╨▒╤А╨╡╨╜╨╜╤Л╤Е ╨╡╨┤╨╕╨╜╨╕╤Ж ╨▓╨╗╨╕╤В╤Л real-merge
(╨▓╤Б╨╡ merge-╤А╨╛╨┤╨╕╤В╨╡╨╗╨╕ ╨▓ ┬з1), ╨▓╨╡╤А╤Б╨╕╤П `2.58.307` (5/9), ╨┐╨╕╨╜ `e7526810f638` ╨╕ ╤В╤А╨╕ ╨┐╨╡╤З╨░╤В╨╕ ╨┐╨╡╤А╨╡╤Б╤З╨╕╤В╨░╨╜╤Л ╨╛╨┤╨╕╨╜ ╤А╨░╨╖
╨╕╨╖ ╤Д╨░╨║╤В╨╕╤З╨╡╤Б╨║╨╛╨│╨╛ ╤А╨╡╨╡╤Б╤В╤А╨░, `seal_integrity()` ╨┐╤Г╤Б╤В, schema v59 ╨▒╨╡╨╖ DDL, `services/database.py` ╨▒╨░╨╣╤В-╨╕╨┤╨╡╨╜╤В╨╕╤З╨╡╨╜.
Targeted: 310 + 581 + 58/1 (pre-existing). Broad: candidate 1288/4 vs base 1173/8; ╨▓╤Б╨╡ 4 ╨┐╨░╨┤╨╡╨╜╨╕╤П candidate
base-identical, 4 base-╨┐╨░╨┤╨╡╨╜╨╕╤П grant-╤В╨╡╤Б╤В╨╛╨▓ ╨╕╤Б╨┐╤А╨░╨▓╨╗╨╡╨╜╤Л test-only `7d0789e98` (╨▓╨║╨╗╤О╤З╤С╨╜ ╨╛╤Б╨╛╨╖╨╜╨░╨╜╨╜╨╛, ╤Б╨╝. ┬з1).
**Product freeze `a19ce6435`; ╨┤╨╡╨┐╨╗╨╛╨╣ ╨╜╨╡ ╨▓╤Л╨┐╨╛╨╗╨╜╤П╨╗╤Б╤П. ╨Ц╨┤╤С╤В ╨╜╨╡╨╖╨░╨▓╨╕╤Б╨╕╨╝╨╛╨│╨╛ ╤А╨╡╨▓╤М╤О ╨╕ ╨░╨▓╤В╨╛╤А╨╕╨╖╨╛╨▓╨░╨╜╨╜╨╛╨│╨╛ ╨┤╨╡╨┐╨╗╨╛╤П.**
