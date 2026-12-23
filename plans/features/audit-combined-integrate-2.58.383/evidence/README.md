# Интеграция combined-аудита 23.12 в production 2.58.382

## Кандидат и база
- База: production 2.58.382 `3e84475432b4112badcddef9ee52347bc3fad49c` (tree `32c589ebd413f5a99714e6386bd1c808bb542a0c`).
- Влитая ветка: `feature/audit-shop-addressee-unmute-2026-12-23` на `3994063089304c4ef3c3d8f107cc984c8ff83e34` (tree `5b8033d2c3e8105850e17bb839b1f70f7c0eb9be`), ранее получившая независимый PASS.
- Интеграционная ветка: `release/2.58.383-audit`; merge выполнен `git merge --no-commit --no-ff 399406308...`.
- Версия осталась `2.58.382`; схема БД не менялась (SQLite/PG-миграции 66/56/55); `config/settings.py`, `manage.py`, `services/database.py` merge не менял.
- Деплой, production-записи, реальный Telegram/Stars, платные генерации и реальные продуктовые LLM-вызовы не выполнялись.

## Пересечения и семантические разрешения
Текстовых конфликтов git не возникло; проверены пересечения `handlers/search.py`, `services/direct_chat_service.py`, `services/managed_directives.py`, `plans/owner_inputs/2026-12-23-addressee-unmute-shop-r06-full.md` и скрытые пересечения поведения.

- **Ранний поиск vs полная цель Direct (R06 S10 vs combined §5.2).** Авто-merge сохранил `ProtectedText`-обёртку R06 в `_speak_template`, но безусловный `_delegate_full_goal_to_direct` combined-ветки отправлял простой «Бот, найди …» в полный Direct L1/L2, из-за чего R06 matrix S10 терял `search_service` и ролевую выгрузку. Разрешено без словарных эвристик: ранний search-маршрут и `run_fast_search` сохранены; после существующего семантического L1-плана Direct (`_is_simple_explicit_search_plan`) простой явный поиск без дополнительных capabilities (`caps <= {"web_search"}`), `free_task`, уточнения, сервисной ветки или future/diagnostic intent исполняется прежним быстрым SearchService-путём с cooldown, пулом, контекстом, ProtectedText-фразами и ролевой выжимкой. Составная цель (`render_chart`, иные capabilities/free_task/сервис/уточнение) остаётся в Direct. Добавлен регрессионный тест `test_simple_search_plan_keeps_fast_path_while_composite_stays_direct`; `ProtectedText`-контракт не изменён.
- **Ephemeral private-window validation vs R06 simulator.** Combined `shop_window_delivery._ephemeral_response_check` строго проверяет `receiver_user`/thread у ephemeral `Message`; симулятор `tests/support/vote_simulation.py` возвращал `Message` без `receiver_user`, что давало `kind=wrong_receiver` и ломало R06 matrix. Исправлена граница симулятора (как в реальном Telegram): ephemeral-ответ содержит `receiver_user=User(id=receiver)` и `message_thread_id`; production-проверка не ослаблена.
- **Callback-регистрация магазина.** В combined-ветке декоратор `shop_panel_router.callback_query(PANEL_CALLBACK_PREFIX + ":")` оказался на вспомогательной `_handle_pick_session(callback, user_id, token)` вместо `shop_panel_callback`; реальный callback падал с `TypeError` до обработчика. Декоратор возвращён на `shop_panel_callback` (единая реальная точка входа), `_handle_pick_session` вызывается штатной веткой `action.kind == "pick"`.
- **Остальные пересечения** (`managed_directives.py`, owner-input R06, `direct_chat_service.py`) проверены: обе стороны сохранены (R06 `task_id`/proactive-контракт и combined event/thread/indefinite/ref-контракт; авторитарные фразы/отказы R06 и combined thread/continuation; prompt seals проверены тестами).

## Проверки
- Combined-аудит: `tests/test_audit_addressee_unmute_shop_2026_12_23.py`, `test_audit_directives_addendum_2026_12_23.py`, `test_audit_combined_round1_fixes_2026_12_23.py`, `test_chat_links_ui_e2e.py`, `test_systemic_moderation_membership_01.py`, `test_addressee_resolution.py`, `test_moderation_natural_target_resolution.py`, `test_shop_moderation_intent.py`, `test_shop_moderation_intake.py`, `test_shop_private_windows_2026_12_23.py` — **358 passed** (`/tmp/integ_combined_final.log`).
- R06 closure focused suite (15 файлов, включая `test_r06_personality_all_replies.py` и `test_audit_r06_closure_2026_12_23.py`) — **614 passed** (`/tmp/integ_r06_focused.log`).
- R06 matrix: `run_r06_sim.py --out-dir /tmp/integration-r06-sim` — **73 ID, 231 variant run, 231 passed, 0 failed**; `baseline_compare.py` — **7/7 baseline probes fixed, 0 candidate failures**; `tests/test_audit_r06_closure_2026_12_23.py` (E1/E2/E3 + closures) — **5 passed**.
- Focused P0/R04/R05B/selfdiag/VMQ smoke (25 файлов): **477 passed**, 4 failed + 12 errors — все вне изменённого контракта:
  - 3 `test_selfdiag_corrective_research.py`: тестовые `_Stub._l1_reply_block` без `preserve` (базовый вызов с `preserve=True` уже в 2.58.382);
  - 1 `test_vmq_mem_slice_b.py::TestHistoricalMeaningSelection::test_quota_is_bounded_by_slots_and_never_adds_current_year` — известный базовый VMQ historical-quota дефект, ранее отмеченный в candidate evidence;
  - 12 ошибок Playwright в `test_r04_01_scroll_regression.py`, `test_r04_06_shop_scroll_regression.py`, `test_r05b_scroll_addendum.py` — отсутствует `chromium_headless_shell-1260` в `/scratch/cache/xdg/ms-playwright`; не падение кода. Рендеринг затронутого UI проверен `test_chat_links_ui_e2e.py` (4 passed, системный `/usr/bin/chromium`, desktop/mobile, create/revoke/empty).
- Focused shop/action/param smoke (18 файлов): **651 passed**, 4 failed — базовые `test_cfg03_param_audit.py` (устаревшие списки мёртвых/hidden/env-ручек и ожидаемый шаблон `llm_client.py`; затронутые тестом файлы merge не менял: `config/settings.py`, `services/param_catalog.py`, `services/llm_client.py`, `tests/test_cfg03_param_audit.py`; проверено на base).
- JS/UI: `node --check web/app.js` — OK; `admin_ui_r2_corrective_04_cogmap_test.js` (COGMAP OK), `admin_ui_r2_full_migration_test.js` (FULL-MIGRATION OK), `r04_04_random_ui_test.js` (R04-04-UI-OK), `r05_perf_entry_test.js` (R05-PERF-ENTRY-OK).
- `py_compile` всех изменённых Python-файлов (56) — 0 ошибок; `git diff --check` и `git diff --cached --check` — чисто; prompt seals/README-версия и `test_p0_prompts_core.py` / `test_prompt_versioning_enforcement.py` в smoke прошли.

## Остаточные ограничения
- Нет production-деплоя, бампа версии, реального Telegram/Stars/платных вызовов и реальной live-модели; это интегрированная локальная проверка с контролируемыми внешними границами.
- Для R04/R05B браузерных scroll-тестов в контейнере отсутствует Playwright headless binary; они не выдаются за PASS, но затронутый combined-UI отрендерен и проверен через системный Chromium.
- Базовые падения `test_selfdiag_corrective_research.py` (3), `test_vmq_mem_slice_b.py` (1), `test_cfg03_param_audit.py` (4) не относятся к merge-дефектам и не заявляются исправленными.
- Живой TMA-клиент и независимая live-приёмка Reviewer остаются вне этого инженерного пакета.
