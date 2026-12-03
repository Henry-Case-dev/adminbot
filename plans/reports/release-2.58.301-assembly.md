# Release 2.58.301 — assembly (FROZEN candidate for independent review)

**Эпик:** EPIC-LIVING-PERSONALITY (P0) — real agentic execution slice.
**Дата:** 03.12.2026.
**Статус:** FROZEN для независимого review. Без deploy, без push в production,
без SSH, без реальных Stars.

## 1. Идентичность

| Роль | SHA | Tree |
|---|---|---|
| BASE (production 2.58.300, schema v59) | `717ca6e02f1ab2b856b4143e48b19095c7151e7c` | `2c6eecaf16541581813cd65c2b658f77bec012db` |
| Agentic candidate (approved) | `55e67d1221a2dc86beb1d0e64d0569d496b5671e` | `442c74af70b0f75382c4d6c2f5c8e01043559c19` |
| Merge commit (2.58.300 ⊕ agentic) | `731f690cf0c7363cc1ec99b11dd05b0ba8a31094` | `423f674674c0010ac0ad91ac4db0eb7ad33e814a` |
| Product candidate (version bump) | `40abe81a02bec0125499ca83a01c7360be715500` | `2f2070f4f339d8d01fdb29a04063ffa119f61000` |

Merge base agentic ↔ base: `4f1917d19ab6642a36e0efd78a183b4a9603ec99` (2.58.299).
Agentic history: merge `ef89e01a4` (parents `ab6653a55` R2-approved + `4f1917d19`)
+ docs `55e67d122`. Релизный кандидат — ветка `release-2-58-301` в изолированном
worktree; этот файл — docs-only ребёнок product candidate, reviewer проверяет
итоговый HEAD.

## 2. Merge-решение

`git merge --no-ff 55e67d122` на `717ca6e02` выполнен **ort-стратегией без
конфликтов** (0 conflicts). Оба sides проверены встречными diff'ами:

- `git diff --stat 717ca6e02..merge` = ровно agentic-delta, **17 файлов**
  (`bot.py`, 8 `services/*.py`, 5 test-файлов, 3 evidence-файла).
- `git diff --stat 55e67d122..merge` = ровно delta 2.58.300, **20 файлов**
  (`config/settings.py`, `handlers/shop_panel.py`, `services/shop_panel.py`,
  `shop_claims.py`, `shop_orders.py`, `shop_store.py`, tests/evidence/tools).

Пересечения файлов между сторонами нет; каждый side дословно сохранён.

## 3. Применённые ревью

- `review-agentic-r2.md` @ `ab6653a5` — APPROVED_FOR_RELEASE_PREPARATION (в ветке
  кандидата, `ab6653a55` — ancestor HEAD).
- `review-agentic-rebase.md` @ `5b035fd5` — APPROVED_FOR_RELEASE_PREPARATION
  (ревью rebase на 2.58.299). Честно: `5b035fd5` не является ancestor релизного
  HEAD (side-branch ревью rebase); в дерево релиза он не переносился. Действующий
  документ-approval в ветке — `review-agentic-r2.md`.

## 4. Гарантии agentic slice (проверены по коду, не по отчёту)

- **Declared-tool rejection до любых гейтов/диспетча:**
  `services/managed_directives.py` `_GatedLoopRouter.dispatch` (`:2741-2747`)
  сначала отвергает `name not in _declared_tools` (`REASON_LOOP_TOOL_FORBIDDEN`),
  затем `_check_live()`; DB/stop/grant не читаются до этого.
- **`assert_live()` перед финальным sender:** `_execute_loop` (`:3072-3081`)
  вызывает `proxy.assert_live()` непосредственно перед `sender`; при
  `_LoopBlocked` → `{"ok": False, "reason": REASON_LOOP_DELIVERY_BLOCKED}`, send
  не выполняется. `assert_live == _check_live` (`:2732`) проверяет expiry, `db`,
  текущие `state/generation/revision`, current expiry, `is_stopped`,
  `managed_action_gate`, `check_generation`. Cancel/emergency stop внутри
  `generate_chat` → `sender.sent == []`; clean run → ровно один send; повторный
  `run_due` ничего не шлёт; терминальные состояния `STATE_CANCELLED` /
  `STATE_FAILED` (`loop_delivery_blocked`) / `STATE_COMPLETED` без retry.
- **Multi-step план/`$ref`/self-continuation:** `_prior_step_results` (`:1754`,
  durable, переживает restart), `_resolve_ref_source` (`:2569`), `REF_KEY="$ref"`
  (`:626`), grammar `_validate_step_refs`, behavior/loop executor.
- **Triggers at/interval/event:** `_validate_trigger` (`:926`) — `TRIGGER_EVENT`,
  `at/every/until`, event-факты; поведение/loop разрешены.
- **Participant L2 overlay:** `get_for_user/apply_for_user/clear_for_user`
  (`services/shop_personality_effect.py:66-174`), адресат = plan-адресат или
  автор события (`managed_directives.py:2897-2900`); overlay применяется только
  к своему speaker (`services/prompt_composer.py`, `speaker_user_id` в
  `resolve_core_ref`/`turn_snapshot`).
- **Terminated-sweep cleanup:** `shop_personality_effect.py:680-704`
  (`terminated = list_directives(...)` → `clear_for_user`), best-effort.
- **Delivery confirmation/grant gate:** `_DELIVERY_CONFIRMED_KEY` /
  `_OUTCOME_UNKNOWN_KEY` (`:1035,1040`), `delivery_confirmed()`/`outcome_unknown()`
  (`:1082,1087`), `list_by_order` (`:1699`); `complete_step` пишет
  `_delivery_confirmed` только когда все шаги occurrence `done`, иначе
  `_outcome_unknown`. Грант/идемпотентность — существующие
  `managed_action_gate`/`check_generation`, новых authority нет.
- **Frozen terms для claim-bearing планов:** `services/shop_task_effect.py`
  `_target` (`:71`), `_plan_from_target` (`:93`), `_resolve_plan` (`:246`)
  используют `terms["plan"]`, compiler вызывается только при его отсутствии;
  `terms["plan"]` не перезаписывается.
- **2.58.299/2.58.300 order fencing:** `_fresh_order` (`:232`) перед handler
  (`:269`), после компилятора (`:313`), после create (`:350`), после checkpoint
  (`:379`); `order_not_executing`/`checkpoint_unwritable` компенсации сохранены.
- **Overrides wiring:** `bot.py:817` `_directive_overrides`, `:834-836`
  `build_tool_executor(..., db=db, llm=_llm_client, overrides=...)`, `:1231-1236`
  `_build_task_effect(..., overrides=..., order_reader=_shop_orders.store.get)`.
- **v59 claims в существующем execute worker:** `services/shop_execution.py`
  и `services/database.py` **byte-identical к base** (пустой diff); live
  held-claim check `_claim_held` (`shop_execution.py:1395`) вызывается перед
  эффектом (`:811`, `claim_lost`). Re-implementation claiming нет; миграции нет;
  `_SCHEMA_VERSION_SHOP_CLAIMS = 59` (`database.py:1940`).
- **Нет новых instruction-квот:** в agentic-delta единственное `limit=` —
  существующий bounded-maintenance read `limit=budget` для prior step results;
  новых token/message/instruction/truncation-квот нет.

## 5. Сохранение 2.58.300 (panel/claim/header/copy)

Встречный diff `55e67d122..merge` = ровно 2.58.300-delta, т.е. 2.58.300-код
дословно присутствует. Поведение подтверждено тестами:

- `tests/test_shop_dynamic_panel.py` — **14 passed** (replaced/refund labels,
  free/paid preview copy, character header, `test_canonical_close_releases_claim_exactly_once`).
- `tests/test_shop_panel.py` — **45 passed** (dynamic panel live state, header).
- claim/replacement/panel subset (`test_shop_claims_conflict`, `test_shop_auction`,
  `test_shop_panel`, `test_shop_panel_lifecycle_58`) — **96 passed** (0 failed).
- Claim release exactly once: `shop_orders.cancel_active_session` → state
  `released`, revision `+1`, повторный close не дублирует (RED/GREEN в 2.58.300
  evidence сохранён; тест проходит на merged tree).

## 6. Version bump 2.58.300 → 2.58.301

Тот же паттерн `fd0e8465a`: **5 файлов / 9 вхождений**.

| File | Occurrences |
|---|---|
| `config/settings.py` (`APP_VERSION`) | 1 |
| `plans/docs/param-registry-round1025.meta.md` | 1 |
| `tests/test_q07_field_stats.py` | 3 |
| `tools/ui_mod_acl_m4b2_status_e2e.py` | 3 |
| `tools/ui_mod_acl_m4b3_status_e2e.py` | 1 |

Исторические 2.58.300 в `plans/reports/release-2.58.300-*.md` не тронуты
(provenance). `tests/version_contract.py` (runtime literal == release metadata)
проходит: `APP_VERSION == "2.58.301"` == meta `2.58.301`.

## 7. FACTORY_SET_SHA256_12 и seal (recomputed на merged tree)

- `FACTORY_SET_SHA256_12 = "85b74669f5ab"`; `factory_set_fingerprint()` на
  merged tree = **85b74669f5ab** (совпадает; литерал в
  `test_expression_isolation_followup.py` и `test_p0_prompts_core.py` тот же,
  оба теста проходят с неизменной второй проверкой `== fingerprint()`).
  2.58.300 prompt canon не менял, поэтому значение = rebase-review.
- Seal `shop.task_plan = ("shop-task-plan-02", "759580ba1a86")`; label
  `shop-task-plan-02`. `shop.natural_purchase.intent` seal `73485d58f344`
  не изменён. Seals не ослаблены.

## 8. Registry и миграции

- **Parameter registry: 703 / 302 без изменений.** `services/param_catalog.py`
  byte-identical к base; `len(REGISTRY)=703`, `len(GROUPS)=123`; meta
  `Добавлено 411 → 703 = 302` не изменено (только APP_VERSION-строка).
  `test_round1025_f8_registry` / `test_mca19_block_f_round1043` проходят.
- **Prompt blocks:** `len(all_blocks())=117`, with_text 116, seals 116,
  labels 107 — без изменений (agentic расширил только текст `shop.task_plan`,
  не добавив блок).
- **Migraций ноль.** `services/database.py` byte-identical к base;
  `_SCHEMA_VERSION_SHOP_CLAIMS = 59`; новый `shop_*` DDL/ALTER нет.
- Media/prompt-constants/keys не затронуты (в delta нет `media/**`).

## 9. Тесты и counts (реальные прогоны в candidate worktree)

| Set | Candidate | Base `717ca6e02` |
|---|---|---|
| `tests/test_shop_agentic_execution.py` | **30 passed** | — (новый файл) |
| `tests/test_shop_personality_task_effects.py` | **49 passed** | — |
| `tests/test_soul1_core_composer_integration.py` | **9 passed** | — |
| focused (agentic + personality_task + task_delivery_state + managed_directives + soul1_composer) | **148 passed** | — |
| shop set (27 `test_shop_*.py` + `test_managed_directives.py`) | **695 passed, 4 failed** | **664 passed, 4 failed** |
| claim/replacement/panel (claims_conflict + auction + panel + panel_lifecycle_58) | **96 passed** | — (0 fail) |
| 2.58.300 panel (`dynamic_panel` + `panel`) | **59 passed** (14+45) | — |
| prompt set (12 файлов) | **189 passed, 4 failed** | **188 passed, 4 failed** |
| version/pin/registry/contract set (22 файла) | **348 passed, 13 failed** | **348 passed, 13 failed** |

`compileall` rc 0; `node --check web/app.js` rc 0 (`v24.16.0`);
`py -3 -m tests.routes_contract --check` → `CHECK OK` ×2 rc 0;
`git diff --check 717ca6e02 HEAD` rc 0; `git diff --check` (worktree) rc 0.

### Полный список остаточных падений и base-identity

Все падения воспроизведены с теми же node ID на temporary detached
`717ca6e02` worktree (`git worktree add --detach`, `HEAD` проверен,
`git status` чист, затем `git worktree remove`; base worktree удалён).
Ни один тест, проходящий на base, не падает на candidate.

Shop (4, base-identical):

1. `test_shop_durable.py::test_shop_moderation_grant_union_with_real_action_grants`
2. `test_shop_union_grants.py::test_union_real_grants_issue_consume_and_execute`
3. `test_shop_union_grants.py::test_union_emergency_stop_blocks_effect_and_refunds`
4. `test_shop_union_grants.py::test_union_revoked_grant_blocks_effect_and_refunds`

Prompt-parity (2, base-identical, дополнительно к «17» baseline):

5. `test_soul1_composer_parity_off.py::test_p1_l2_writer_detailed_matches_recorded_dump`
6. `test_soul1_composer_parity_off.py::test_off_path_is_default_and_does_not_consult_composer`

Pin/registry (13, base-identical):

7. `test_mca19_block_f_round1043.py::test_js_mirrors_mod_vision`
8. `test_prompt_field_audit.py::test_every_editable_prompt_has_reachable_surface`
9. `test_soul1_registry_completeness.py::test_registry_consumer_pointers_point_at_real_lines`
10. `test_model_routing_registry_coverage.py::test_every_text_call_site_is_mapped_or_explicitly_transport`
11. `test_model_routing_registry_coverage.py::test_call_site_registry_points_at_real_functions_and_task_literals`
12. `test_cfg03_param_audit.py::TestConsumerCoverage::test_visible_dead_knobs_are_exactly_documented`
13. `test_cfg03_param_audit.py::TestConsumerCoverage::test_dynamic_consumer_paths_intact`
14. `test_ia_inventory_round1025.py::TestIaMapCoverage::test_no_orphan_tabs`
15. `test_frontend_tab_mapping.py::TestJsMirror::test_matrix_nav_grouping_markers`
16. `test_frontend_tab_mapping.py::TestJsMirror::test_access_windows`
17. `test_frontend_tab_mapping.py::TestJsMirror::test_no_old_section_labels_in_web`
18. `test_epic33_router_isolation.py::TestRouterIsolation::test_factcheck_reply_targets_target_message`
19. `test_epic33_router_isolation.py::TestRouterIsolation::test_album_reply_uses_buffered_caption_full_pipeline`

Baseline 17 из 2.58.300-assembly (shop 4 + pin 13) совпадает; #5/#6 —
base-identical prompt-parity drift, не регрессия.

## 10. Честные ограничения (не скрывать)

- **Plan freezing только для claim-bearing планов.** `shop_catalog.build_quote`
  замораживает `terms["plan"]` только при непустых claims; текущий compiler
  (`shop_task_plan.parse_plan`) claims не эмитит, поэтому обычные agentic-задачи
  claim-less и компилируются в `TaskEffect` после оплаты. Это pre-existing
  2.58.299/design-поведение, не потеря merge. Claim-bearing external plan
  (если передан в `target`) может быть заморожен через
  `shop_claims.claims_from_plan`, но этим compiler'ом не покрыт.
- **Overlay clear exception-safe, но не timeout-bounded** (`TaskEffect.cancel`
  awaits `clear`/`clear_for_user`); медленный PG может задержать возврат.
  Pre-existing, не merge-регрессия.
- **Live-проверки не входят в assembly:** нет live Telegram E2E, нет deploy /
  effective-state, нет реального двух-акторного auction/claim takeover, нет
  compiler-эмитированного claim-плана. Assembly не выдаёт их за доказанные.
- 2 pre-existing whitespace-предупреждения в `plans/features/shop-auction-01/evidence/review-r1.md`
  и `plans/reports/release-2.58.298-review-r2.md` — вне `717ca6e02..HEAD`
  (проверено `git diff --check` rc 0), не defect слайса.

## 11. Что остаётся

Независимый review кандидата. Далее (вне этой задачи): deploy authorized target
с v59 schema, effective auction/claim/panel flags, live Telegram «Тестовая»
E2E, двух-акторный auction/claim takeover и/или claim-bearing plan — по
release-процедуре. В этой задаче: без deploy/push/SSH/Stars.
