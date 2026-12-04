# Release 2.58.310 — assembly

**Дата:** 2026-12-05
**Ветка:** `release-2-58-310`
**Рабочая копия:** `C:\Users\main\.config\opencode\WorkspaceData\worktrees\c742e4de9e92c489\EPIC-LIVING-PERSONALITY-2ef6a0d1792c-543ff38f`
**База:** `533ec498e` (2.58.309)
**Статус сборки:** собрано 5 одобренных кандидатов; версия `2.58.310` (version-step `1b7f8f8b5`); **деплой, push, рестарт и live-проверки НЕ выполнялись.**

## 1. Коммиты и порядок слияний

Все кандидаты влиты real-merge (`--no-ff`), по одному merge-коммиту на единицу; содержимое кандидатов не переписывалось.

| # | Единица | Кандидат | Review | Merge-коммит | Родители merge |
|---|---|---|---|---|---|
| 1 | LP-VOTING-LIFECYCLE-01 | `f02fbda82` | `d01b68c91` | `dc150e115` | `533ec498e` + `f02fbda82` |
| 2 | IMG-ACTION-ROUTER-01 | `6824b6df6` | `da5f18d97` | `b209596dd` | `dc150e115` + `6824b6df6` |
| 3 | LP-REQUEST-KIND-01 | `a77d343d` | `601e9850` | `e13396232` | `b209596dd` + `a77d343d` |
| 4 | LP-SHOP-REACTION-01 | `88d89ad8c` | `2c40b323` | `0d93f2b33` | `e13396232` + `88d89ad8c` |
| 5 | LLM-BUDGET-BASIS-01 | `5c678cc8a` | `e61b3b59` | `06a078c74` | `0d93f2b33` + `5c678cc8a` |

`f02fbda82` уже содержит одобренный notify `a3123fe56`; notify отдельно не сливался.
Version-step: `1b7f8f8b5` — `APP_VERSION 2.58.309 -> 2.58.310` (5 файлов / 9 вхождений).
Отчётный коммит добавляется поверх; итоговый HEAD указан в §9.

## 2. Конфликты и их разрешение

1. **LP-REQUEST-KIND-01 (`e13396232`).** `direct_chat_service.py` слился автоматически: action matrix/`request_kind` и image album wait/typed unsupported сохранены оба (проверено тестами `test_direct_chat`, `test_direct_chat_concurrency`, `test_img_action_router_01`, `test_shop_natural_purchase`). Конфликты были только в пинах prompt-набора: `services/prompt_registry.py` (константа set-пина), `tests/test_evol018_prompt_audit.py` (файловый пин/счётчики), `tests/test_expression_isolation_followup.py`, `tests/test_p0_prompts_core.py` (литерал set-пина). Резолюция объединила комментарии 2.58.309 и request-kind; на этом этапе фактический merged registry дал `8f21a09026c2`. Одобренные поведения не отбрасывались.
2. **LP-SHOP-REACTION-01 (`0d93f2b33`).**
   - `handlers/shop_panel.py`: конфликт импортов. Оставлены `shop_outcome_reaction` и request-kind imports (`REQUEST_KIND_ADMIN_ACTION`, `NATURAL_PRODUCT_VALUES`); удалён импорт уже удалённого `services.shop_natural_purchase` (P6d).
   - `services/prompt_registry.py`: 4 участка — метка `shop.outcome.reaction`, пара `(label, seal)`, `declare_prompt` нового блока, set-пин. Удалён legacy-блок `shop.natural_purchase.intent`; добавлен `shop.outcome.reaction`; set-пин пересчитан один раз.
   - `docs/prompt-versioning-contract.md` §2/§5 и `tests/test_evol018_prompt_audit.py`, `tests/test_expression_isolation_followup.py`, `tests/test_p0_prompts_core.py`, `tests/test_prompt_field_audit.py` — счётчики/пины сведены к фактическому merged-набору.
   - **Интеграционный дефект, найденный тестом:** reaction-код `handlers/shop_panel._react_to_purchase` использует `_natural_llm`, а request-kind удалил этот «мёртвый» DI. Без правки был бы `NameError` при подтверждении покупки. Восстановлен `_natural_llm`/параметр `setup_shop_panel(..., llm=None)` и вызов `bot.py` `setup_shop_panel(..., llm=_llm_client)`; теперь LLM реально передаётся reaction-контуру. Это не откат request-kind (классификатор не возвращён), а сохранение обоих одобренных поведений.
3. **LLM-BUDGET-BASIS-01 (`06a078c74`)** слился автоматически; пересечения с lifecycle/309 в `shop_moderation_intent.py`, `shop_task_plan.py`, `shop_vote_effects.py`, `config/settings.py` разрешены git без потери изменений. Проверено: `interactive_deadline_seconds()` читает `SHOP_MODERATION_INTENT_DEADLINE_SECONDS`, `parse_intent`/`parse_edit_intent` передают deadline и `max_attempts=None`; `SHOP_PLAN_MAX_REPAIRS=2`; lifecycle-изменения moderation/effects на месте (тесты lifecycle/moderation/budget зелёные).
4. **LP-VOTING-LIFECYCLE-01 (`dc150e115`)** и **IMG-ACTION-ROUTER-01 (`b209596dd`)** слились без конфликтов.

## 3. Prompt seal / counts — один честный пересчёт

Печати сняты с фактического merged registry (`services/prompt_registry.py`), не переписаны руками.

| Проверка | Значение |
|---|---|
| `FACTORY_SET_SHA256_12` | `bd9e3f3cd932` |
| `factory_set_fingerprint()` | `bd9e3f3cd932` (совпадает) |
| `seal_integrity()` | `{}` |
| blocks | **122** |
| with factory text | **121** |
| `FACTORY_REVISION_SEALS` | **121** |
| `FACTORY_REVISION_LABELS` | **109** |
| blocks with `pg_key` | **43** (42 уникальных ключа; `character.core` — документ из двух блоков-полей) |
| code-only blocks | **79** |

Изменения состава merged-набора относительно 2.58.309: удалён legacy-блок `shop.natural_purchase.intent` (LP-REQUEST-KIND-01, P6d) и добавлен code-only блок `shop.outcome.reaction` (LP-SHOP-REACTION-01), поэтому итоговые счётчики совпадают с 309. `direct.base.l1_planner` получил request-category схему/правила; его метка/печать — из одобренного кандидата.

**Как получен пин (доказательство, что не подогнан):**

- Кандидаты приходили со своими промежуточными пинами: request-kind — `12e68f3cd6d4`/`00370d995847`, reaction — `cd3e8a680f01`. Ни один не использован как финальный.
- После вливания всех prompt-меняющих единиц `factory_set_fingerprint()` вычислен из merged registry: `bd9e3f3cd932`; это значение записано в константу **один раз**.
- Счётчики `tests/test_prompt_field_audit.py` и файловые/кандидатные пины `tests/test_evol018_prompt_audit.py` приведены к фактически измеренным значениям; `seal_integrity() == {}`.
- EVOL-018 grep-аудит merged-дерева: **375 файлов / 88 кандидатов / 2 allowlist / 86 закрыто / 0 вне реестра**.

## 4. Версия

`APP_VERSION` бампнут `2.58.309 -> 2.58.310` отдельным коммитом `1b7f8f8b5`, ровно **5 файлов / 9 вхождений**:

- `config/settings.py` (1);
- `plans/docs/param-registry-round1025.meta.md` (1);
- `tests/test_q07_field_stats.py` (3);
- `tools/ui_mod_acl_m4b2_status_e2e.py` (3);
- `tools/ui_mod_acl_m4b3_status_e2e.py` (1).

`2.58.309` в этих файлах не осталось. `web/index.html` использует runtime-подстановку `__APP_VERSION__` (литерала версии нет). Identity smoke: runtime `APP_VERSION=2.58.310`, `declared_version()=2.58.310`, meta `APP_VERSION=2.58.310`, `assert_version_contract()` — OK.

## 5. Тесты (фактические прогоны merged-дерева)

Питон: `.venv` основного checkout; запуск из release-worktree с `PYTHONPATH` на него.

| Набор | Результат |
|---|---|
| Lifecycle/vote/DB: `test_shop_vote_lifecycle_adaptive`, `test_shop_vote_notify`, `test_shop_vote_lifecycle`, `test_shop_vote_effects`, `test_shop_votes_handlers`, `test_shop_vote_store`, `test_shop_vote_policy`, `test_shop_participation`, `test_shop_adaptive_votes`, `test_shop_claims_conflict`, `test_database`, `test_graphrag_database` | **383 passed** |
| Image/action runtime: `test_img_action_router_01`, `test_action_runtime_media`, `test_ar_c3_image_edit_capability`, `test_direct_execution_image_edit_derivation`, `test_image_provider_sim`, `test_img_error_class_01` | **168 passed** |
| Direct/album/media: `test_direct_chat`, `test_direct_chat_concurrency`, `test_media_execution_asap32`, `test_evol_evidence_routing` | **301 passed** |
| Request-kind/panel/shop web: `test_shop_natural_purchase`, `test_shop_release_258298`, `test_shop_panel`, `test_shop_panel_lifecycle_58`, `test_direct_l1_l1d_contract`, `test_shop_web`, `test_shop_web_prepay_clarify_2026_12_04` | **194 passed** (known aiosqlite leak warning) |
| Reaction/shop integration: `test_shop_outcome_reaction`, `test_shop_image_effect`, `test_shop_agentic_execution`, `test_shop_ui_backend`, `test_shop_durable` | **248 passed** |
| Budget: `test_llm_client`, `test_shop_moderation_intent`, `test_shop_replan_recovery_2026_12_04`, `test_param_catalog` | **196 passed, 2 failed** (pre-existing `test_param_catalog`, см. ниже) |
| Prompt registry/audit/migrations: `test_evol018_prompt_audit`, `test_prompt_field_audit`, `test_expression_isolation_followup`, `test_p0_prompts_core`, `test_prompt_versioning_enforcement`, `test_soul1_registry_completeness`, `test_soul1_core_registry_api`, `test_model_routing_registry_coverage`, `test_prompt_migrations`, `test_prompt_baseline`, `test_asap_prompt_history_integrity`, `test_evol016_prompt_activation` | **188 passed, 4 failed, 2 skipped** (все 4 — pre-existing, см. ниже) |
| Version/release manifest: `test_release_manifest`, `test_q07_field_stats` + `version_contract` | **30 passed** |

**Итого targeted: 1708 passed, 6 known failures, 2 skipped.**

6 targeted-падений воспроизведены на чистой базе `533ec498e` по тем же node id:

1. `test_prompt_field_audit.py::test_every_editable_prompt_has_reachable_surface` — `direct.base.synthesizer` без admin-surface (давний дрейф).
2. `test_soul1_registry_completeness.py::test_registry_consumer_pointers_point_at_real_lines` — устаревший line-pointer `internal.lore.init`.
3–4. `test_model_routing_registry_coverage.py::{test_every_text_call_site_is_mapped_or_explicitly_transport,test_call_site_registry_points_at_real_functions_and_task_literals}` — BOM в `services/image_credits.py` (`ast.parse`).
5–6. `test_param_catalog.py::{test_pg_keys_dotted_and_unique,test_group_counts_match_design}` — `limits 304 != 296`, dotted-key baseline; base-identical.

### 31 pre-existing

`test_shop_personality_task_effects.py` + `test_shop_task_delivery_state.py`:

| Дерево | Результат |
|---|---|
| Merged `1b7f8f8b5` | **31 failed / 39 passed** |
| Clean base `533ec498e` | **31 failed / 39 passed** |

Сравнение полных списков FAILED: **candidate-only = 0, base-only = 0**.

### Broad shop/vote/plan/preview sweep

49 файлов, чьи имена покрывают `shop|vote|participation|plan|preview`, тремя наборами:

| Набор | Результат |
|---|---|
| Группа 1 (17 файлов: plan/preview/auction/agentic/core/durable/claims/…) | **492 passed** |
| Группа 2 (14 файлов: panel/moderation/natural/reaction/participation/personality/…) | **448 passed, 23 failed** |
| Группа 3 (18 файлов: prepay/release/replan/task-delivery/vote/web/simulation/…) | **350 passed, 8 failed** |

**Итого: 1290 passed, 31 failed.** Все 31 — те же pre-existing (`test_shop_personality_task_effects`, `test_shop_task_delivery_state`); **candidate-only регрессий 0**.

## 6. Схема / DDL

- `services/database.py` добавлен шаг `v60` (`_SCHEMA_VERSION_SHOP_VOTE_POLICY = 60`, `_migrate_shop_vote_policy_v60`): аддитивные колонки через `PRAGMA table_info` guard, `SHOP_VOTES_DDL_ALL`, `CREATE INDEX IF NOT EXISTS`, триггеры из `SHOP_VOTE_POLICY_TRIGGERS`, `user_version = 60`. Данные не переписываются.
- `services/shop_votes.py` владеет DDL v60 и outbox `shop_vote_notifications` (одобренный notify); `ShopVoteStore.ensure_schema` идемпотентен.
- Миграция v55→v60 и повторный старт покрыты `tests/test_shop_vote_lifecycle_adaptive.py`; `tests/test_shop_claims_conflict.py` проверяет `PRAGMA user_version == 60` — оба зелёные.
- Новый DDL встречается только в `services/database.py`, `services/shop_votes.py`, `services/shop_vote_notify.py`; в остальных изменённых файлах `CREATE/ALTER/DROP` нет.

## 7. Изменённые файлы / диапазон

До отчётного коммита: `533ec498e..1b7f8f8b5` — **69 файлов, +10115 / −882**.
Ключевое: `services/shop_vote_lifecycle.py`, `services/shop_vote_notify.py`, `services/shop_vote_conditions.py`, `services/shop_votes.py`, `services/database.py`, `services/direct_chat_service.py`, `services/direct_execution.py`, `services/direct_l1.py`, `services/tool_router.py`, `services/media_readiness.py`, `services/shop_outcome_reaction.py`, `services/shop_execution.py`, `services/shop_moderation_intent.py`, `services/shop_task_plan.py`, `services/llm_client.py`, `services/prompt_registry.py`, `handlers/shop_panel.py`, `bot.py`, `config/settings.py`, тесты и evidence.

## 8. Конфликты/ограничения, о которых честно

- Сборка не деплоилась, не пушилась и не проходила независимый review этой сборки; product acceptance/live Telegram E2E не выполнялись.
- Broad sweep выполнен выбором 49 файлов по именам (`shop|vote|participation|plan|preview`), а не полным `-k` по всему `tests/`; цель — те же shop/vote/plan/preview контуры, но полный deselected-агрегат 309 не воспроизводился.
- Известные pre-existing падения (4 prompt/routing, 31 shop/personality/task, 2 param_catalog) сохранены как долг; релизом не введено ни одного нового.
- `test_param_catalog` 2 падения подтверждены на чистой базе `533ec498e` (33 failed включая 31 shop-падение).
- `shop_natural_purchase.py` удалён по P6d; `tests/test_shop_release_258298.py` по-прежнему импортирует тестовый файл `tests.test_shop_natural_purchase` (это тест, не сервис) — импорт корректен.
- Merge-разрешение добавило `llm` DI в `setup_shop_panel`/`bot.py`, потому что reaction-контур реально использует модель; это не возврат удалённого классификатора и не новый смысловой контур.

## 9. Итоговый HEAD

- Merge tip до version-step: `06a078c74`.
- Version-step: `1b7f8f8b5`.
- Отчётный коммит: следующий docs-коммит поверх `1b7f8f8b5` (см. `git log -1` ветки `release-2-58-310`).
- Деплой / push / DONE не выполнялись.
