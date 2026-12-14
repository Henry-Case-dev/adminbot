# IDENTITY-EXEC — EPIC-LP-RELEASE-01 / 2.58.347

Независимый non-author исполнитель. Только чтение Git/БД; продуктовый код,
тесты, промпты, версия и схема не изменялись. Проверка выполнена в release
worktree `/scratch/worktrees/b09e23f3a1543f6e/EPIC-LP-RELEASE-01-d2dcad687a27-4ec44b07` и в отдельных clean worktree на точных коммитах.

Сформировано: 2026-12-14T12:33:30.932348+00:00

## 1. Identity / scope

Release worktree HEAD содержит evidence-коммит `6bc4810a`; его product tree
обязан совпадать с code candidate `7a069494` (tree `45340995…`).

### Release worktree HEAD и деревья

```
$ git rev-parse HEAD HEAD^{tree} 7a0694942b888d6afa876ab0eab13f7244017632^{tree}
6bc4810a8fa164d9918e99126fc8a754851b3302
56cd7ecb35c98f3dc3435561d2e9572242d0a715
4534099541956190bd58813ab6a6f5c97fc91a04
[exit 0]
```

### Base identity

```
$ git rev-parse 255a8d143cc13b577590b9c6b2e68048c35c23a0 255a8d143cc13b577590b9c6b2e68048c35c23a0^{tree}
255a8d143cc13b577590b9c6b2e68048c35c23a0
9cbfeee4714e0618afab65b8c645c86826d53c1a
[exit 0]
```

### Production identity (local object)

```
$ git rev-parse 70a34a62db228831c9209329a904a34441e6eb29 70a34a62db228831c9209329a904a34441e6eb29^{tree}
70a34a62db228831c9209329a904a34441e6eb29
48880cc89af303e7b97871d70cf917c112d42e60
[exit 0]
```

### Release worktree status excluding evidence (clean expected)

```
$ git status --porcelain -- :!evidence
[exit 0]
```

### Code worktree status (clean expected)

```
$ git status --porcelain
[exit 0]
```

### Candidate diff vs base — full name-status

```
$ git diff --name-status 255a8d14 7a069494
M	bot.py
M	config/settings.py
M	handlers/shop_panel.py
M	plans/docs/param-registry-round1025.meta.md
M	services/chat_prompts.py
M	services/managed_directives.py
M	services/prompt_registry.py
M	services/shop_execution.py
M	services/shop_moderation_intake.py
M	services/shop_moderation_intent.py
M	services/shop_panel_store.py
M	tests/js/shop_ui_test.js
A	tests/test_moderation_final_accept_fix_255a.py
M	tests/test_shop_task_delivery_state.py
A	tests/test_shop_ui_css_320.py
A	tests/test_shop_ui_rebuild_fix_255a.py
M	tools/ui_voting_timers_admin_e2e.py
M	web/app.js
M	web/index.html
M	web/static/app.css
[exit 0]
```

### Candidate diff vs base — statistics

```
$ git diff --stat 255a8d14 7a069494
 bot.py                                         |   6 +
 config/settings.py                             |   2 +-
 handlers/shop_panel.py                         | 239 ++++++-
 plans/docs/param-registry-round1025.meta.md    |   2 +-
 services/chat_prompts.py                       |   2 +
 services/managed_directives.py                 | 117 +++-
 services/prompt_registry.py                    |  19 +-
 services/shop_execution.py                     |  15 +-
 services/shop_moderation_intake.py             |  83 ++-
 services/shop_moderation_intent.py             |  56 +-
 services/shop_panel_store.py                   |  38 ++
 tests/js/shop_ui_test.js                       | 114 +++-
 tests/test_moderation_final_accept_fix_255a.py | 912 +++++++++++++++++++++++++
 tests/test_shop_task_delivery_state.py         | 106 +++
 tests/test_shop_ui_css_320.py                  |  44 ++
 tests/test_shop_ui_rebuild_fix_255a.py         |  69 ++
 tools/ui_voting_timers_admin_e2e.py            | 122 +++-
 web/app.js                                     |  73 +-
 web/index.html                                 |   7 +-
 web/static/app.css                             |  33 +-
 20 files changed, 1938 insertions(+), 121 deletions(-)
[exit 0]
```

### git diff --check base..candidate

```
$ git diff --check 255a8d14 7a069494
tests/test_moderation_final_accept_fix_255a.py:912: new blank line at EOF.
[exit 2]
```

### Evidence commit 6bc4810a — exact paths

```
$ git diff-tree --no-commit-id --name-status -r 6bc4810a
A	evidence/epic-lp-release-347/BATCHES.md
A	evidence/epic-lp-release-347/CONFLICT-MAP.md
A	evidence/epic-lp-release-347/HISTORY.md
A	evidence/epic-lp-release-347/IDENTITY.md
A	evidence/epic-lp-release-347/README.md
A	evidence/epic-lp-release-347/SHA256SUMS
A	evidence/epic-lp-release-347/VERSION-SCHEMA.txt
A	evidence/epic-lp-release-347/changed-files-vs-base.txt
A	evidence/epic-lp-release-347/git-identity.txt
[exit 0]
```

### Evidence commit product paths (must be empty)

```
$ git diff --name-only 7a069494 6bc4810a -- :!evidence
[exit 0]
```

## 2. Merge/content resolution — per-fix blob equality

Для каждого fix-среза сравнивались blob ID всех затронутых им product/test
путей с теми же путями в `7a069494`. Все значения совпали; merge не менял байты.

| Slice | Path | Blob at fix | Blob at 7a069494 | Status |
|---|---|---|---|---|
| Fix 1 / moderation r3 `74fcbadc` | `bot.py` | `ca9b6b13797b56a124861caab1c1e1351fa0d3ce` | `ca9b6b13797b56a124861caab1c1e1351fa0d3ce` | SAME |
| Fix 1 / moderation r3 `74fcbadc` | `handlers/shop_panel.py` | `aa4e0ee6df070503ab58f4a11628dcfb697cbf1d` | `aa4e0ee6df070503ab58f4a11628dcfb697cbf1d` | SAME |
| Fix 1 / moderation r3 `74fcbadc` | `services/chat_prompts.py` | `334b0c3ede0f0b0fff28881d37904277742891e2` | `334b0c3ede0f0b0fff28881d37904277742891e2` | SAME |
| Fix 1 / moderation r3 `74fcbadc` | `services/prompt_registry.py` | `1f1ecc832a9824834ba1d7fe9a0950ec93d07ee1` | `1f1ecc832a9824834ba1d7fe9a0950ec93d07ee1` | SAME |
| Fix 1 / moderation r3 `74fcbadc` | `services/shop_moderation_intake.py` | `e64bbc4a7240e5fa5356c63cb6b4177c27d4d3d4` | `e64bbc4a7240e5fa5356c63cb6b4177c27d4d3d4` | SAME |
| Fix 1 / moderation r3 `74fcbadc` | `services/shop_moderation_intent.py` | `5ec18f6724a8248d43a1f4c0fc93593f8a7e55e4` | `5ec18f6724a8248d43a1f4c0fc93593f8a7e55e4` | SAME |
| Fix 1 / moderation r3 `74fcbadc` | `services/shop_panel_store.py` | `9f95536e7dae4638bb041324b0c6f003611dc768` | `9f95536e7dae4638bb041324b0c6f003611dc768` | SAME |
| Fix 1 / moderation r3 `74fcbadc` | `tests/test_moderation_final_accept_fix_255a.py` | `b9234a69a5a06ed20775494357b1e5165ad64348` | `b9234a69a5a06ed20775494357b1e5165ad64348` | SAME |
| Fix 2 / shortfall R11-F1 `95f95842` | `services/managed_directives.py` | `acfdaaf4e01e608b8573b8e085f378085a43d995` | `acfdaaf4e01e608b8573b8e085f378085a43d995` | SAME |
| Fix 2 / shortfall R11-F1 `95f95842` | `services/shop_execution.py` | `e01e4935da41604ce13f68031b39e47489f54873` | `e01e4935da41604ce13f68031b39e47489f54873` | SAME |
| Fix 2 / shortfall R11-F1 `95f95842` | `tests/test_shop_task_delivery_state.py` | `3f673b335f8d34e281ddacab1585b9b606050d54` | `3f673b335f8d34e281ddacab1585b9b606050d54` | SAME |
| Fix 3 / shop UI M1–M4 + CSS `8b55a0d1` | `tests/js/shop_ui_test.js` | `96982d9fd5add4d45643a5a55601bea115f743d8` | `96982d9fd5add4d45643a5a55601bea115f743d8` | SAME |
| Fix 3 / shop UI M1–M4 + CSS `8b55a0d1` | `tests/test_shop_ui_css_320.py` | `565d7d0a94b6cf164ada6333564facee63e4bb72` | `565d7d0a94b6cf164ada6333564facee63e4bb72` | SAME |
| Fix 3 / shop UI M1–M4 + CSS `8b55a0d1` | `tests/test_shop_ui_rebuild_fix_255a.py` | `7408354a111e99069c7cf02e11df563945ca9315` | `7408354a111e99069c7cf02e11df563945ca9315` | SAME |
| Fix 3 / shop UI M1–M4 + CSS `8b55a0d1` | `tools/ui_voting_timers_admin_e2e.py` | `04a0ff9a0fa9e66be9f88308adaeb210fc04bc27` | `04a0ff9a0fa9e66be9f88308adaeb210fc04bc27` | SAME |
| Fix 3 / shop UI M1–M4 + CSS `8b55a0d1` | `web/app.js` | `9444e656b8fff8d208693846a0bd17db8d4f7834` | `9444e656b8fff8d208693846a0bd17db8d4f7834` | SAME |
| Fix 3 / shop UI M1–M4 + CSS `8b55a0d1` | `web/index.html` | `870378aab823090f21f596c373ed7b9b69ca2e08` | `870378aab823090f21f596c373ed7b9b69ca2e08` | SAME |
| Fix 3 / shop UI M1–M4 + CSS `8b55a0d1` | `web/static/app.css` | `9cba1e9ace2ef7f7dc6e5e025c030b30cc0b3cad` | `9cba1e9ace2ef7f7dc6e5e025c030b30cc0b3cad` | SAME |

Все строки — `SAME`; расхождений нет.

### Union трёх fix-срезов + version bump = candidate diff

```
union slices: 18 paths
candidate:    20 paths
version bump: ['config/settings.py', 'plans/docs/param-registry-round1025.meta.md']
union == candidate - bump: True
extra candidate paths: []
missing union paths: []
```

## 3. Merge history / ancestry

### Merge parents

```
$ git rev-list --parents -n1 bc7b4582
bc7b458294d04be773f0ebbb3fc0ca9c938f5b85 255a8d143cc13b577590b9c6b2e68048c35c23a0 74fcbadcfcdce7e44f12365b5391d519288b764e
[exit 0]
```

### Merge 2 parents

```
$ git rev-list --parents -n1 cc986e87
cc986e870da9a96061272719e8ba015f6b83a8e0 bc7b458294d04be773f0ebbb3fc0ca9c938f5b85 95f95842e5173b2e4ea58767e6c14b481a744361
[exit 0]
```

### Merge 3 parents

```
$ git rev-list --parents -n1 776e634e
776e634e8ce96e1ea091941c769b78b66e72da46 cc986e870da9a96061272719e8ba015f6b83a8e0 8b55a0d18367d730f13b9151cc6e78a6ce99c33f
[exit 0]
```

### Ancestry 70a34a62 -> 255a8d14

```
$ git merge-base --is-ancestor 70a34a62 255a8d14
[exit 0]
```

### Ancestry 255a8d14 -> 7a069494

```
$ git merge-base --is-ancestor 255a8d14 7a069494
[exit 0]
```

### Ancestry 70a34a62 -> 7a069494

```
$ git merge-base --is-ancestor 70a34a62 7a069494
[exit 0]
```

Ancestry-команды с exit 0 означают «является предком». `70a34a62` —
фактический HEAD production (проверено read-only SSH, см. `LEGACY-SHORTFALL.md`).

## 4. Production lineage diff — product vs evidence

`git diff --name-only 70a34a62 7a069494 -- ':!evidence'` -> 72 product paths

`git diff --name-only 70a34a62 7a069494 -- 'evidence'` -> 208 evidence paths

Product paths (полный список):

```
bot.py
config/settings.py
handlers/shop_panel.py
handlers/shop_service_cancel.py
plans/docs/param-registry-round1025.meta.md
services/chat_prompts.py
services/direct_chat_service.py
services/direct_l1.py
services/managed_directives.py
services/prompt_registry.py
services/schedule_calendar.py
services/shop_auction.py
services/shop_avatar_effect.py
services/shop_checkout_claim.py
services/shop_execution.py
services/shop_moderation_intake.py
services/shop_moderation_intent.py
services/shop_panel.py
services/shop_panel_store.py
services/shop_personality_effect.py
services/shop_service.py
services/shop_task_effect.py
services/shop_task_plan.py
tests/js/shop_chat_config_web_test.js
tests/js/shop_checkout_offer_summary_test.js
tests/js/shop_duration_selection_test.js
tests/js/shop_offer_presentation_ux_test.js
tests/js/shop_ui_test.js
tests/support/virtual_semantic_scenario.py
tests/test_interval_term_2026_12_04.py
tests/test_moderation_final_accept_fix_255a.py
tests/test_moderation_media_allow_filter_01.py
tests/test_moderation_reverse_edit_bypass_01.py
tests/test_moderation_reverse_independent_01.py
tests/test_shop_acceptance_virtual_e2e.py
tests/test_shop_auction.py
tests/test_shop_auction_refund_copy.py
tests/test_shop_avatar_effect.py
tests/test_shop_calendar_schedule_contract_r12.py
tests/test_shop_cancel_intent.py
tests/test_shop_financial_status_r9_2026_12_13.py
tests/test_shop_moderation_intake.py
tests/test_shop_panel.py
tests/test_shop_pending_input_plain_2026_12_12.py
tests/test_shop_personality_admin_cancel.py
tests/test_shop_personality_task_effects.py
tests/test_shop_preview_term_2026_12_05.py
tests/test_shop_settlement_fix_2026_12_12.py
tests/test_shop_settlement_fix_r2_2026_12_12.py
tests/test_shop_settlement_fix_r4_2026_12_13.py
tests/test_shop_task_delivery_state.py
tests/test_shop_task_plan_contract_2026_12_12.py
tests/test_shop_task_preview_truth_60235.py
tests/test_shop_task_root_fix_r6.py
tests/test_shop_task_run_shortfall_r11.py
tests/test_shop_task_schedule_base_red_r13.py
tests/test_shop_task_schedule_differential_r13.py
tests/test_shop_task_schedule_provenance_r7.py
tests/test_shop_task_scheduler_cancel_r11.py
tests/test_shop_task_semantic_delay_r8.py
tests/test_shop_ui_css_320.py
tests/test_shop_ui_rebuild_fix_255a.py
tests/test_shop_web.py
tests/test_virtual_semantic_p3_target_fallback.py
tests/test_webapp_avatars_ui.py
tools/ui_voting_timers_admin_e2e.py
web/api/shop.py
web/app.js
web/app.py
web/index.html
web/shop.html
web/static/app.css
```

Evidence-пути сгруппированы по каталогам и не являются продуктом; их
полный список воспроизводится командой выше. Покрытие product-файлов
prior approvals — `PRODUCTION-LINEAGE.md`.

## 5. Version / schema

```
APP_VERSION = 2.58.347
assert_version_contract = OK
SHOP_SCHEMA_VERSION = 55
_SCHEMA_VERSION_OBLIGATION_EFFECTS = 63
```

Схемный diff `255a8d14..7a069494` по `services/database.py` и
`services/shop_store.py` пуст; новых DDL в изменённых product `.py` нет.
Временная БД, созданная `DatabaseService.initialize()`, дала
`PRAGMA user_version = 63`; shop schema revision = 55. Rollback на
`255a8d14` (2.58.346) — code-only, схема/данные те же.

## 6. Вывод

- tree code candidate `7a069494` = `4534099541956190bd58813ab6a6f5c97fc91a04`;
- evidence commit `6bc4810a` меняет только `evidence/`; product tree не изменён;
- diff базы к candidate — ровно 20 путей: три одобренных fix-среза + version bump;
- все blob ID затронутых fix-путями файлов совпадают с candidate;
- ancestry production `70a34a62` -> base `255a8d14` -> candidate `7a069494` подтверждён;
- `git diff --check` даёт одно pre-existing предупреждение (blank line at EOF),
  оно уже присутствует в одобренном `74fcbadc` и не внесено сборкой.

