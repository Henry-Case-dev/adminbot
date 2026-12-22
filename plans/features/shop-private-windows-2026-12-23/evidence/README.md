# SHOP-PRIVATE-WINDOWS-2026-12-23 — evidence

## Область и идентичность

- Ветка: `feature/shop-private-windows-2026-12-23`.
- База: `08a7af46d6b45f15c4cd11cda49784a2917b62df`; поверх неё
  `97ce29cb4` (`docs(law): exempt owner-approved PERMsoc plugin from Law 01
  and R06 unification`), первый кандидат `5fae7b0702c545886960aec95d2faf8491840a22`,
  второй кандидат `eaaed363eb194fbbbe95eb0353c4e1b4098e748e`. Текущие
  исправления третьего прохода находятся поверх `eaaed363e` в этой же ветке
  (SHA финального коммита — в отчёте Builder).
- Требование: `plans/owner_inputs/2026-12-23-shop-personal-windows-r06-audit.md`
  (§§1–6, включая §2.4 P0 и §2.5, §7 — граница R06).
- Работа велась в изолированном контейнере; production, реальный Telegram,
  реальные Stars, PERMsoc и другие worktree не затрагивались. Деплой и bump
  версии не выполнялись.

## Раунд 3 — устранение оставшихся блокеров round-2 review

### B1 — явный `@username`, набранный пользователем (P0 §2.4)

В `services/shop_moderation_intent.py` добавлена проверка
`_apply_typed_handle_constraint` в `_materialize_target`:

- формальный токен `@username` из текста пользователя всегда проверяется в
  каноническом справочнике исходного чата и не отключается совпавшим с
  текстом display-name модели;
- неизвестный/неразрешимый явный handle никогда не заменяется похожим
  именем, display-name или валидным ref/mention модели: возвращается
  уточнение без preview/заказа/счёта;
- валидный явный handle разрешается только в проверенного участника; при
  конфликте с другим модельным ref/mention/display-name (включая случай
  `@second_user Первого`) возвращается `clarification` с сохранением
  действия и срока, без preview/заказа/счёта;
- handle внутри reason-clause, а также модель, уже выбравшая владельца
  набранного handle, сохраняют прежний контракт; для повторного разрешения
  L1 передаётся reason этого хода (`test_incidental_username_keeps_selected_target`);
- два старых P3-ожидания, где display-name/ref должен был молча победить
  набранный `@username`, обновлены под правило конфликта идентификаторов:
  `test_unrelated_username_cannot_override_live_target_ref` и
  `test_named_target_is_not_replaced_by_username_in_the_message` теперь
  требуют clarification и отсутствие заказа/счёта.

Проверки: `test_shop_private_windows_2026_12_23.py::test_typed_explicit_handle_authoritative_and_unknown_not_substituted`
(неизвестный/другой/валидный/конфликт, оба exact edge-случая с
model-grounded display-name, наличие reason, полностью пропущенная моделью
цель и независимый произвольный набор unseen имён/username). Дополнительно
helper исправляет прежний baseline-провал
`test_unknown_typed_username_still_asks_and_creates_nothing`.

### B2 — полнота справочника и строгий username в universal tool

- `services/addressee_resolution.py::build_roster`: отсутствие метода
  `get_tg_chat_sync_state` теперь явно выставляет
  `identity_complete=False`, `identity_reason="sync_state_method_missing"`
  (раньше отсутствующий метод оставлял справочник «полным»). Partial/unknown/
  count mismatch/read error/отсутствующий sync state не доказывают уникальность имени.
  Ответ с неполным справочником содержит `reason=identity_incomplete` и
  подсказку уточнить через `@username`, ответ на сообщение или проверенный ID.
- `services/universal_capabilities.py::resolve_participants`: учитывает
  `identity_complete`; неполный/неизвестный/несогласованный справочник не
  возвращает `resolved` по одному имени (возвращает `ambiguous`/причину
  неполноты); явный `@username` ищется только как username (`strict_username=True`),
  без подмены display-name/алиасом; полный проверенный справочник и
  формальный числовой ID сохраняют обычный путь.
- Проверка: `tests/test_shop_universal_agency_01.py::test_resolve_participants_sync_completeness_and_strict_handle`
  (полный справочник, partial/unknown/count mismatch/no sync method,
  `@ghost` не подменяется `Ghost`, валидный `@realghost` разрешается);
  `test_shop_private_windows_2026_12_23.py::test_absent_or_mismatched_sync_state_never_proves_unique_name`
  (partial/unknown/count mismatch/отсутствующий метод; сохраняются срок и
  действие, вопрос предлагает `@username`);
  фикстура полного справочника в `test_shop_universal_agency_01.py` обновлена.

### B3 — stale/expired callbacks на активных путях и хранилищах

Серверная проверка не зависит от наличия строки активной доставки; покрытие
включает main/in-memory SQLite, legacy `/shop buy moderation`, старые
публичные draft/window и migration/startup, а сохранение активной private
доставки не считается основанием пропускать закрытие старого публичного окна:

- `services/shop_panel_store.py::SessionStore` реализует
  `event_deliveries`/исторический поиск; `lookup_event_deliveries` учитывает
  исторические привязки, включая обычные group message id; добавлены
  `PanelSession.window_revoked` и `clear_session_window(..., revoked=True)`.
- `handlers/shop_panel.py::callback_delivery_rejection` проверяет владельца,
  роль, срок активной доставки и историческую доставку после cleanup;
  `shop_panel_callback` применяет эту проверку ко всем callback-путям.
- `handlers/shop_votes.py` legacy `/shop buy moderation` использует тот же
  guard до `intake.confirm`: callback после cleanup старой доставки не
  создаёт заказ/счёт.
- `close_legacy_public_windows` не пропускает старые публичные draft/window
  при наличии активной private-доставки: регистрация/карточка ретируется,
  сессия получает `window_revoked` (без `window_lost`, если активное личное
  окно живо), старый `sp:c:...` отклоняется до подтверждения/заказа/счёта,
  а активная private-доставка остаётся рабочей.
- `_session_live_for_text` и pending-input проверки не продолжают
  superseded/expired/revoked текст; исчезновение поверхности само по себе
  активный черновик не отменяет (владелец восстанавливает его проверенным
  входом).
- Проходы `sweep_shop_windows` сериализованы на event loop: стартовый
  wake по просроченному deadline и явный maintenance-проход не гоняются за
  одни и те же строки (регрессия manifested как flaky
  `test_restart_waiting_continues_and_expired_after_restart_does_not`).

Проверки: `test_stale_callback_after_cleanup_cannot_confirm_or_invoice`,
`test_expired_delivery_rejects_action_and_cleanup_reports_outcomes`,
`test_legacy_shopmod_stale_callback_after_cleanup_is_rejected`,
`test_old_public_window_closed_by_migration_rejects_old_button`,
`test_old_public_draft_with_active_private_window_is_revoked_not_skipped`
(`skipped=0`, старый `sp:c` не создаёт заказ/счёт, активная private-кнопка
работает),
`test_old_public_main_window_with_active_private_delivery_not_skipped`,
`test_in_memory_store_stale_callback_after_cleanup_rejected`,
`test_cleanup_distinguishes_retry_denied_missing_and_removed_keyboard`.

### B4 — обычное личное продолжение draft из группы через реальный Direct/Dispatcher

- `handlers/shop_panel.py`: `_private_dm_delivery`,
  `_unique_owner_private_delivery`, `_resolve_dm_context_scope` и
  `_source_chat_id` находят единственную активную private-доставку
  авторизованного покупателя (`panel:<token>` при наличии) и переносят
  исходный chat/thread/token в контекст даже для свежего DM без reply.
- `pending_input_trigger`, `_has_pending_session`, `pending_input_context`,
  `Direct`/`try_pending_session` получают исходный групповой scope и
  учитывают liveness сессии. Посторонний обычный DM и чужая переписка не
  перехватываются; два активных окна (`panel:` + `private:`) не создают
  неоднозначности.
- Проверки: реальный Dispatcher-тест
  `tests/test_shop_pending_input_plain_2026_12_12.py::test_group_draft_plain_dm_with_two_private_windows_continues_via_direct`
  (групповой draft + две private-доставки, обычный DM продолжает draft с
  групповым контекстом; `test_plain_dm_unrelated_l1_leaves_draft_unchanged`
  проверяет посторонний L1 и изоляцию другого покупателя) и
  `test_shop_private_windows_2026_12_23.py::test_plain_dm_continuation_with_two_private_windows_reaches_draft`.

### Web/Mini App: fixed-price moderation checkout (B7-adjacent)

- `web/api/shop.py`: `_moderation_storefront_block` и admin overview отдают
  `has_shared_tier_grid` (`false` для fixed/free без тарифной сетки) и
  `shared_tiers` только при реальной сетке; fixed-price `price_xtr=75`
  остаётся обычной ценой.
- `web/app.js`: `shopModerationSharedTiers` возвращает `null` для fixed/free
  с пустым `shared_tiers` и `has_shared_tier_grid=false`; реальная tier-grid
  по-прежнему выбирается как тарифы и не блокирует checkout.
- Проверки: `tests/test_shop_web.py::test_fixed_price_moderation_catalog_has_no_tier_grid_flag`,
  `test_tiered_moderation_catalog_exposes_real_shared_grid_flag`;
  `tests/js/shop_intake_safety_test.js` (fixed без блокировки и реальная
  tiered-сетка). Рендер локальным Chromium (1280×900 и 390×844, реальный
  FastAPI shop backend): fixed moderation открывает карточку с `75 ★`,
  `[data-shop-checkout-blocked]` пуст, тарифов нет, после заполнения описания
  кнопка «Продолжить» активна; tiered-режим показывает две реальные кнопки
  тарифов `75 ★` / `120 ★`; ошибок JS нет, горизонтального overflow нет,
  заказ/счёт без подтверждения не создаётся. Результат сохранён в
  `ui-fixed-price-check.json`.

### B8 — admin invoice-link contract (уточнение)

Payable `invoice_link`/`invoice_reopenable` теперь отдаются только
покупателю или подтверждённому плательщику (`viewer_is_buyer`/`viewer_is_payer`),
а не только по факту `viewer_is_admin`. Global-admin журнал и деталь заказа
по-прежнему видят суммы/историю, но получают `invoice_link=None`,
`invoice_reopenable=False`. Это фиксирует ранее отмеченную неоднозначность:
администратор не получает оплачиваемый URL счёта покупателя. Проверка
добавлена в `tests/test_shop_web.py::test_paid_checkout_retry_reopens_same_order_invoice_and_orders_link`.

### B13 — восстановленная/адаптированная stateful-проверка и честность evidence

Прежние stateful-тесты из `08a7af46d` не «сохранялись без изменений»: старый
публичный floating-контракт заменён личным ephemeral/private-контрактом,
поэтому старые тесты были переписаны, а часть значимых сценариев возвращена в
адаптированном виде под новый транспорт:

- `tests/test_shop_window_float_acceptance_01.py`:
  `test_g_concurrent_opens_and_parallel_checkouts_keep_independent_drafts`
  (конкурентные `/shop`, две независимые покупки),
  `test_h_delete_error_keeps_delivery_registration_then_retries` (ошибка
  удаления сохраняет регистрацию/retry и затем удаляет),
  `test_i_replacement_send_failure_keeps_old_surface_and_resumes` (сбой
  замены не удаляет старую поверхность и не создаёт публичный fallback),
  `test_j_restart_restores_delivery_binding_and_resumable_draft` (рестарт
  SQLite-хранилища восстанавливает delivery и черновик).
- `tests/test_shop_window_lifecycle_02.py`:
  `test_edit_fail_and_send_fail_keeps_preview_resumable_personal`
  (edit+send failure оставляет старую surface без кнопок, draft возобновляем),
  `test_edit_fail_and_send_fail_keeps_done_card_personal` (done-card не
  удаляется, клавиатура снимается),
  `test_done_card_survives_concurrent_start_during_edit_personal`
  (done-card переживает параллельный старт новой покупки).
- Для этого `_edit_session_message` не удаляет старую personal delivery до
  успешной отправки замены: при ошибке отправки она сохраняется как
  `keyboard_removed`/`unavailable` (без физического удаления), при успешной
  замене старая доставка удаляется после доставки новой.

## Сохранённая базовая архитектура

- Персональные окна магазина: `services/shop_window_delivery.py` и
  аддитивные таблицы `shop_panel_deliveries` / `shop_panel_links`
  (migration v66, `services/shop_panel_store.py`, `services/database.py`);
  одна запись доставки на получателя, поколение/версия состояния, срок,
  retry/lease, точные transport-привязки; публичная отправка персональных
  шагов исключена.
- Наблюдатели получают только безопасную сводку без личного текста,
  вложений, оплаты и кнопок; персональные покупки и ответы отмены не уходят
  в публичный чат.
- Единый семантический сборщик вопроса/срока, приватная оплата и аватар,
  совместимость с aiogram 3.34.0 (реальная сериализация ephemeral-запросов и
  входящего reply), симулятор/наблюдаемость на границе Telegram.

## Проверки и результаты (раунд 3)

Команды запускались из корня worktree с `/scratch/r05-venv312/bin/python`
(aiogram 3.34.0), без реального Telegram/сети.

| Проверка | Результат |
|---|---|
| `pytest -q tests/test_shop*.py` (весь магазинный набор) | **2436 passed, 2 failed**; оба падения исторические и воспроизводятся на базе — `test_shop_live_corrective_01::test_moderation_tier_plan_writes_shared_grid_and_rejects_indefinite_only` и `test_shop_pending_input_plain_2026_12_12::test_edit_stage_plain_correction_keeps_the_same_checkout` |
| `pytest -q tests/test_shop_private_windows_2026_12_23.py` | **53 passed** (M01–M22, P0 §2.4/§2.5, round-2/3/4 B1–B4/B13, aiogram/ephemeral, cleanup/retry, старый публичный draft/window с активной private-доставкой) |
| `pytest -q tests/test_shop_window_float_acceptance_01.py` | **10 passed** (личные окна + адаптированные stateful-кейсы) |
| `pytest -q tests/test_shop_window_lifecycle_02.py` | **21 passed** (SQLite lifecycle + адаптированные personal failure/done кейсы) |
| `pytest -q tests/test_shop_universal_agency_01.py tests/test_shop_universal_agency_01_followup.py` | **passed** (B2: sync completeness, strict `@username`, параметры/универсальные контракты) |
| `pytest -q tests/test_shop_pending_input_plain_2026_12_12.py` (без известного исторического падения) | **passed**, включая новый реальный Dispatcher-тест B4 |
| `pytest -q tests/test_shop_acceptance_virtual_e2e.py tests/test_shop_web.py tests/test_shop_moderation_intake.py tests/test_shop_cancel_intent.py tests/test_shop_task_scheduler_cancel_r11.py tests/test_shop_checkout_lifecycle_ux_2026_12_15.py tests/test_shop_duration_limits.py tests/test_shop_interface_lifecycle_rev8.py tests/test_shop_live_tier_rev31.py` | **passed** (включая Web fixed-price/tier-grid/admin invoice-link тесты) |
| `pytest -q tests/test_moderation_natural_target_resolution.py tests/test_moderation_tier_wait_consent_01.py tests/test_shop_outcome_reaction.py tests/test_commercial_confirm_law13_01.py tests/test_moderation_cancel_history_01.py tests/test_virtual_semantic_harness.py -k "not test_target_editor_prompt_allows_naming_without_reply"` | **225 passed** |
| `pytest -q tests/test_moderation_final_accept_fix_255a.py -k s2_` | **9 passed** |
| `pytest -q tests/test_self_capability_truth_natural_01.py -k "nonmember_global or present_alias"` | **2 passed** |
| `pytest -q tests/test_moderation_reverse_independent_01.py -k reply_to_live_card` | **2 passed** |
| `pytest -q tests/test_virtual_semantic_p3_target_fallback.py` | **53 passed, 7 failed** — оставшиеся 7 входят в исторический набор базы; один прежний baseline-провал (`unknown_typed_username`) теперь проходит благодаря B1 |
| `for f in tests/js/shop_*.js; do node "$f"; done`; `node tests/js/moderation_preview_selector_test.js` | **12/12 JS-наборов OK** |
| `node --check web/app.js`; `py_compile` изменённых Python-модулей; `git diff --check` | **OK** |
| Рендер локальным Chromium (1280×900 и 390×844, реальный FastAPI shop backend) | **PASS**, см. `ui-fixed-price-check.json`: fixed-price модалка без «Выберите тариф», CTA активна; tier-grid с реальными тарифами; JS-ошибок и overflow нет |

### Исторические падения вне изменённой области

Полный магазинный прогон должен содержать только два исторических падения,
воспроизводящихся на базе (`test_shop_live_corrective_01::test_moderation_tier_plan_writes_shared_grid_and_rejects_indefinite_only`,
`test_shop_pending_input_plain_2026_12_12::test_edit_stage_plain_correction_keeps_the_same_checkout`).
В `tests/test_virtual_semantic_p3_target_fallback.py` остаются 7 исторических
падений базы (unresolved named target; participant question ×3; journey14
intake; invented ref; panel description payload) — не приписываются новым
изменениям. Также историческим остаётся
`test_self_capability_truth_natural_01.py::test_single_turn_projection_reused_by_self_model`
(устаревшая тестовая заглушка `resolve_character_context` без `speaker_user_id`).
Вне ветки остаются другие исторические падения проекта, не входившие в
целевую проверку.

## Base-vs-candidate и остаточные ограничения

- **Живой Telegram (3 реальных аккаунта A/B/V, реальные клиентские
  уведомления, фактическое исчезновение ephemeral у офлайн-клиента, реальные
  Stars) не запускался** — по условию задачи. Симулятор и Dispatcher
  доказывают серверные вызовы, адресатов, права, идемпотентность, тексты и
  сериализацию, но не отображение/доставку официальным клиентом и не реальное
  списание Stars.
- `ui-fixed-price-check.json` фиксирует реальный рендер карточки и
  модалки без запуска реального LLM-intake: заполнение описания и активация
  CTA проверены в браузере, а серверный/JS-контракт preview и выбора тарифов
  — тестами. Полный семантический предпросмотр с настроенной моделью в этом
  локальном UI-прогоне не выполнялся.
- Старые публичные floating-тесты заменены личным контрактом; их stateful-
  покрытие восстановлено адаптированными тестами, перечисленными выше, а не
  утверждением о сохранении исходных файлов без изменений.

## Как воспроизвести

```bash
cd /scratch/worktrees/b09e23f3a1543f6e/SHOP-PRIVATE-WINDOWS-2026-12-2-624743795748-e7342101
PY=/scratch/r05-venv312/bin/python
$PY -m pytest -q tests/test_shop_private_windows_2026_12_23.py --timeout=120
$PY -m pytest -q tests/test_shop_window_float_acceptance_01.py tests/test_shop_window_lifecycle_02.py --timeout=120
$PY -m pytest -q tests/test_shop_universal_agency_01.py tests/test_shop_universal_agency_01_followup.py --timeout=120
$PY -m pytest -q tests/test_shop_pending_input_plain_2026_12_12.py -k "not test_edit_stage_plain_correction_keeps_the_same_checkout" --timeout=120
$PY -m pytest -q tests/test_shop_web.py --timeout=120
for f in tests/js/shop_*.js; do node "$f"; done
node tests/js/moderation_preview_selector_test.js
node --check web/app.js
# rendered check (needs /usr/bin/chromium and /scratch/r05-venv312):
$PY plans/features/shop-private-windows-2026-12-23/evidence/render_ui_fixed_check.py
```

Все внешние зависимости (Telegram Bot API, LLM, время) на границе подменены
существующими тестовыми двойниками/локальными маршрутами; обработчики,
Dispatcher, ACL, магазин, SQLite-хранилища и сериализация aiogram — настоящие.
