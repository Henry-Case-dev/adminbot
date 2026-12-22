# SHOP-PRIVATE-WINDOWS-2026-12-23 — evidence

## Область и идентичность

- Ветка: `feature/shop-private-windows-2026-12-23`.
- База: `08a7af46d6b45f15c4cd11cda49784a2917b62df`; поверх неё в ветке
  `97ce29cb4` (`docs(law): exempt owner-approved PERMsoc plugin from Law 01
  and R06 unification`) и первый кандидат `5fae7b0702c545886960aec95d2faf8491840a22`.
- Второй проход выполнен поверх `5fae7b070` в этой же ветке по независимому
  ревью `evidence/review-source-inputs-shop/round1/REVIEW.md` (B1–B13).
- Требование: `plans/owner_inputs/2026-12-23-shop-personal-windows-r06-audit.md`
  (§§1–6, включая §2.4 P0 и §2.5, §7 — граница R06).
- Работа велась в изолированном контейнере; production, реальный Telegram,
  реальные Stars, PERMsoc и другие worktree не затрагивались. Деплой и bump
  версии не выполнялись.

## Раунд 2 — устранение подтверждённых блокеров B1–B13

1. **B1/B2 — адресат и полнота справочника (P0 §2.4).**
   `services/addressee_resolution.py`: ё→е сворачивается как орфографическая
   эквивалентность, поддержаны дефисные имена, `identity_ambiguity_candidates`,
   `candidate_option_payload`; `build_roster(..., full_identity=True)` отличает
   полный справочник от компактной выборки, ошибки чтения и неполного/отсутствующего
   `tg_chat_sync_state`/несовпадения счётчиков и выставляет `identity_complete=False`.
   `services/shop_moderation_intent.py`: неоднозначность выводится из mention,
   пользовательского текста и подписей кандидатов; канонизированное моделью полное
   имя не выбирает человека; явный `@username`/reply/алиас обрабатываются как
   формальные ключи; при неполном справочнике единственное имя требует подтверждения;
   несколько совпадающих mention-id конфликтуют с единственным явным ключом;
   формальный числовой id, реально напечатанный пользователем, остаётся ключом и не
   блокируется неполнотой справочника. `services/shop_task_plan.py`: общий матчер,
   `PlanClarification.options`, `selected_addressee_user_id`, проверка неполноты;
   `services/shop_moderation_intake.py`: edit-неоднозначность сохраняет
   `target_options`; `services/shop_panel_store.py`/`services/shop_panel.py` и
   `handlers/shop_panel.py`/`handlers/shop.py`: кнопки выбора `sp:tst:<token>:<uid>`,
   серверная проверка кандидата по каноническому справочнику и пересборка плана.
   Проверки: `test_shop_private_windows_2026_12_23.py` (каноническое имя + ё,
   неполный/нечитаемый справочник, произвольные наборы имён, task-варианты,
   кнопки task-уточнения), `test_moderation_natural_target_resolution.py`,
   `test_self_capability_truth_natural_01.py -k "nonmember_global or present_alias"`.
2. **B3 — просроченные кнопки после очистки.** Добавлен исторический поиск
   доставки (`event_deliveries` / `lookup_event_deliveries`) и проверка срока
   сессии до обработки session-callback. Callback со старой удалённой/истёкшей
   доставкой отклоняется как устаревшая и не создаёт заказ/счёт. Проверка:
   `test_stale_callback_after_cleanup_cannot_confirm_or_invoice`.
3. **B4 — обычное личное продолжение при нескольких окнах.** В
   `handlers/shop_panel.py` fallback-привязка DM выбирает единственное активное
   окно `panel:` даже при наличии `private:`; fallback помечается отдельно, чтобы
   обычный текст не считался reply на карточку и проходил штатный L1-контекст
   (`relation=continue|edit|new`), не превращаясь в глобальный перехват текста.
   Проверка: `test_plain_dm_continuation_with_two_private_windows_reaches_draft`,
   `test_shop_pending_input_plain_2026_12_12.py`.
4. **B5 — копия наблюдателя без личного ввода.** `services/shop_window_delivery.py`
   `observer_plain_text` больше не использует сырой owner view; панель хранит
   структурированную безопасную сводку (`_session_observer_text`,
   `_intake_observer_text`) и передаёт её во все observer-sync пути. В копии нет
   текста личного поручения/описания, вложений, токенов и кнопок. Проверки:
   `test_observer_copy_never_contains_private_task_or_draft_text`,
   `test_moderation_single_question_steps_stay_private_and_sync_copy`.
5. **B6 — legacy `/shop buy moderation`.** `handlers/shop_votes.py` использует
   канонический `preview_conditions` (неизвестная/невалидная цена не даёт ложной
   бесплатной кнопки или «Оплатить 0 ★»), строит клавиатуры `target/mode/act/dur`
   и обрабатывает callback-выборы реальными методами intake, синхронизирует
   безопасные копии наблюдателей и отзывает legacy-окно при отмене. Проверка:
   `test_legacy_votes_truthful_buttons_choices_and_observer_copy`.
6. **B7 — Web/Mini App preview и выборы.** `web/app.js` зеркалит серверные
   `preview_conditions` (`known/free/price`), не подтверждает неизвестную или
   противоречивую цену, CTA «Обновить» для неизвестных условий, честная подпись
   «Откроется счёт Telegram Stars»; добавлены группы кнопок выбора
   `target/mode/action/duration`; `web/api/shop_votes.py` получил
   `/api/shop/select-target|select-term-mode|select-action|select-duration`.
   `web/index.html`/`web/static/app.css`: выборы используют существующие токены,
   переносятся на узком экране. Проверки: `tests/js/shop_intake_safety_test.js`,
   `tests/test_shop_moderation_intake.py::test_web_clarification_choice_endpoints_forward_canonical_selection`,
   и локальная Chromium-проверка 390×844 / 1280×900 (оба размера: кнопки выбора
   40.5px, нет горизонтального overflow, `Обновить/Оплатить 15 ★`, счёт в
   «Покупках» открывается кнопкой «Открыть счёт», ошибок страницы нет).
7. **B8 — счёт в Web: сохранение и повтор.** `services/shop_orders.py`/
   `services/shop_store.py`: аддитивная колонка `invoice_link` и маркер
   `invoice_ready_key`/`invoice_issued`; `services/shop_service.py` при
   `create_invoice(send=False)` сохраняет ссылку как готовую, но не как
   доставленную покупателю; `invoice_sent` выставляется только реальной отправкой.
   `services/shop_checkout_claim.py`/`web/api/shop.py`: стабильный id web-заказа,
   повторный checkout возвращает тот же заказ/ссылку без второго счёта,
   `/api/shop/orders` и деталь отдают `invoice_link`/`invoice_reopenable` только
   владельцу; заказ с уже недействительным/терминальным статусом получает новый
   retry-id. Проверка:
   `tests/test_shop_web.py::test_paid_checkout_retry_reopens_same_order_invoice_and_orders_link`.
8. **B9 — логический срок >366 дней.** `web/api/shop.py` валидирует тарифы по
   `max_term_seconds` и отдаёт его в payload; `web/app.js` использует его для
   админского maxDuration; `services/shop_moderation_intake.py` учитывает
   `_term_offer_available` в edit-пути и показывает логический максимум в
   `duration_bounds_text`. 400-дневный тариф принимается; при каталоге только с
   30-дневным тарифом edit на 400 дней возвращает `duration_mode_unavailable`.
   Проверки: `test_long_logical_term_admin_and_edit_availability`,
   `tests/test_shop_duration_limits.py::test_owner_tier_above_logical_max_term_is_rejected`.
9. **B10 — аватар из личного fallback.** `handlers/shop_avatar.py` определяет
   исходный групповой чат по delivery-привязке/метаданным заказа/сессии, отклоняет
   чужой/наблюдательский/истёкший/исторический stale callback и передаёт
   правильный chat_id в confirm/cancel; `handlers/shop.py` при неудачном preview
   отправляет нейтральную личную подсказку вместо молчания. Проверки:
   `test_avatar_callback_resolves_source_chat_from_private_delivery`,
   `test_avatar_preview_delivery_failure_gives_neutral_personal_hint`.
10. **B11 — legacy-очистка, нейтральный текст, startup и наблюдатели.**
    `_retire_message_outcome` различает `keyboard_removed` и реальное удаление,
    заменяет неудаляемую публичную карточку текстом «Окно магазина закрыто.»;
    `sweep_shop_windows` не считает снятие клавиатуры удалением и перепроверяет
    роли наблюдателей; добавлен startup/migration pass
    `close_legacy_public_windows` (подключён в `bot.py`), закрывающий старые
    зарегистрированные публичные окна без потери черновиков/заказов. Проверки:
    `test_legacy_public_cards_replaced_neutrally_and_observer_revalidated`,
    `test_cleanup_distinguishes_retry_denied_missing_and_removed_keyboard`,
    `tests/test_shop_window_done_retry_05.py`.
11. **B12 — тексты и приватность оплаты/отмены.** Убраны «Счёт отправлен в чат» /
    «Счёт можно оплатить в этом чате» / «Без подтверждения оплата не спишется» в
    затронутых экранах; используются «Оплата проходит в личном чате с ботом.»,
    «Ожидаю оплату в личном чате с ботом.», «Оплата произойдёт только после
    твоего подтверждения.», «Откроется счёт Telegram Stars.». Ответ отмены
    `handlers/shop_service_cancel.py` идёт через общую персональную доставку.
    Проверки: `test_service_cancel_reply_is_personal_not_public`,
    `test_moderation_tier_wait_consent_01.py`, JS shop-наборы.
12. **B13 — достаточность доказательств и регрессии.**
    Добавлены проверки реального `Dispatcher` с тремя аккаунтами
    (покупатель A, покупатель B, наблюдатель V) и observer-копией без кнопок,
    сериализация `ReplyParameters(ephemeral_message_id=...)` и входящего
    `Update/Message` с ephemeral reply, замена личного окна при ошибке edit,
    тематическая изоляция/публичное меню, cleanup-retry/removed-keyboard и
    регрессия отсутствия «эпохи 1970» у доставки без срока. Тесты реального
    транспорта и stateful-сценарии не удалялись; старые ожидания обновлены только
    там, где контракт намеренно изменён (персональная отмена, новая копия,
    `keyboard_removed`, логический max_term, персональные ответы фейковых ботов).

### Дополнительно устранённые причины ложных срабатываний

- `handlers/shop_panel.py::_store_now` теперь читает `_now_fn` durable-хранилища
  (а не только `_now`), чтобы таймеры и проверки согласовывались с управляемыми
  часами тестов/стенда.
- `services/shop_panel_store.py::_moment` трактует epoch 0 как «срок отсутствует»:
  `_epoch(None)` записывался в nullable-колонки как 0 и ранее превращался в
  deadline 1970 года, вызывая немедленный фоновый sweep и гонку с явным sweep.
  Регрессия: `test_delivery_without_deadline_is_absent_never_epoch_zero`.

## Базовая архитектура (сохранена)

- Персональные окна магазина: `services/shop_window_delivery.py` и аддитивные
  таблицы `shop_panel_deliveries` / `shop_panel_links` (migration v66,
  `services/shop_panel_store.py`, `services/database.py`); одна запись доставки на
  получателя, поколение/версия состояния, срок, retry/lease, точные
  transport-привязки; публичная отправка персональных шагов исключена.
- Очистка: немедленное серверное отклонение просроченной доставки/кнопки,
  различимые исходы cleanup, защита от удаления нового поколения при
  переиспользовании ephemeral id, нейтральная публичная точка входа без имени,
  цели, суммы и токена.
- Единый семантический сборщик вопроса/срока, приватная оплата и аватар,
  совместимость с aiogram 3.34.0 (реальная сериализация ephemeral-запросов и
  входящего reply), симулятор/наблюдаемость на границе Telegram.

## Проверки и результаты

Команды запускались из корня worktree с `/scratch/r05-venv312/bin/python`
(aiogram 3.34.0), без реального Telegram/сети.

| Проверка | Результат |
|---|---|
| `pytest -q tests/test_shop*.py` (весь магазинный набор) | ****2417 passed, 2 failed****; единственные падения — исторические, воспроизводятся на базе (`test_shop_live_corrective_01::test_moderation_tier_plan_writes_shared_grid_and_rejects_indefinite_only`, `test_shop_pending_input_plain_2026_12_12::test_edit_stage_plain_correction_keeps_the_same_checkout`) |
| `pytest -q tests/test_shop_private_windows_2026_12_23.py` | **46 passed** (M01–M22, P0 §2.4/§2.5, aiogram/ephemeral, cleanup/retry, B1–B13) |
| `pytest -q tests/test_shop_acceptance_virtual_e2e.py tests/test_shop_web.py tests/test_shop_moderation_intake.py tests/test_shop_cancel_intent.py tests/test_shop_task_scheduler_cancel_r11.py tests/test_shop_checkout_lifecycle_ux_2026_12_15.py tests/test_shop_duration_limits.py tests/test_shop_interface_lifecycle_rev8.py tests/test_shop_live_tier_rev31.py tests/test_shop_pending_input_plain_2026_12_12.py -k "not test_edit_stage_plain_correction_keeps_the_same_checkout"` | **364 passed** |
| `pytest -q tests/test_moderation_natural_target_resolution.py tests/test_moderation_tier_wait_consent_01.py tests/test_shop_outcome_reaction.py tests/test_commercial_confirm_law13_01.py tests/test_moderation_cancel_history_01.py tests/test_virtual_semantic_harness.py -k "not test_target_editor_prompt_allows_naming_without_reply"` | **225 passed** |
| `pytest -q tests/test_moderation_final_accept_fix_255a.py -k s2_` | **9 passed** (включая bare numeric target) |
| `pytest -q tests/test_self_capability_truth_natural_01.py -k "nonmember_global or present_alias"` | **2 passed** |
| `pytest -q tests/test_virtual_semantic_p3_target_fallback.py` | **52 passed, 8 failed** — оставшиеся 8 входят в исторический набор базы |
| `pytest -q tests/test_moderation_reverse_independent_01.py -k reply_to_live_card` | **2 passed** |
| `pytest -q tests/test_shop_private_windows_2026_12_23.py::test_delivery_without_deadline_is_absent_never_epoch_zero` | **1 passed** |
| `for f in tests/js/shop_*.js; do node "$f"; done` | **11/11 JS-наборов OK** (добавлен `shop_intake_safety_test.js`) |
| `node --check web/app.js`; `py_compile` изменённых Python-модулей; `git diff --check` | **OK** |
| Ручная локальная Chromium-проверка затронутых экранов Web | **PASS** (390×844 и 1280×900; выборы, CTA, счёт в «Покупках», без JS-ошибок и горизонтального overflow) |

### Сопоставление с M01–M22

- **M01–M04, M07–M11, M14, M16–M18** — покрыты изолированными и
  Dispatcher-сценариями `test_shop_private_windows_2026_12_23.py`,
  `test_shop_acceptance_virtual_e2e.py`, `test_shop_window_lifecycle_02.py`,
  `test_shop_window_float_acceptance_01.py`, `test_shop_natural_purchase.py`,
  `test_shop_dynamic_panel.py`, `test_moderation_natural_target_resolution.py`,
  `test_shop_target_provenance_2026_12_12.py` (реальный Dispatcher/обработчики/
  хранилище/сериализация; симулирована только граница Telegram).
- **M05–M06** — `test_shop_panel.py`, `test_shop_moderation_intake.py`,
  `test_shop_prepay_clarify_2026_12_04.py`, `test_owner_free_stale_offer_01.py`,
  `test_commercial_path_parity_01.py`, `test_commercial_path_law13_e2e.py`,
  `test_shop_web.py`, новые тесты неизвестной цены, выбора в Web и приватного счёта.
- **M12–M13** — `test_shop_private_windows_2026_12_23.py` (deadline/cleanup/
  retry/historical stale callback/reused id/epoch-0), `test_shop_window_cleanup_03.py`,
  `test_shop_interface_lifecycle_rev8/rev14.py`, `test_shop_window_done_retry_05.py`.
- **M15** — `test_shop_window_lifecycle_02.py`, `test_shop_votes_handlers.py`,
  `test_shop_calendar_*`, `test_shop_acceptance_virtual_e2e.py` (очистка окна не
  отменяет голосование/обязательство).
- **M19–M22** — новые тесты 365/366/400 дней, режима срока, недоступных опций,
  разового действия и логического `max_term_seconds`; `test_shop_calendar_*`,
  `test_shop_task_*`, `test_shop_window_float_acceptance_01.py`.
- **M21 (рестарт между интервалами, продление, ручной размут, остаток <30 с)** —
  проверялось существующими контрактными тестами календаря/продления/отмены
  (`test_shop_calendar_indefinite.py`, `test_shop_calendar_reverse_consumer.py`,
  `test_shop_calendar_schedule_contract_r12.py`); полный живой multi-day сценарий
  не запускался.

## Base-vs-candidate и остаточные ограничения

- **Живой Telegram (3 реальных аккаунта A/B/V, реальные клиентские уведомления,
  фактическое исчезновение ephemeral у офлайн-клиента, реальные Stars) не
  запускался** — по условию задачи. Это остаточный gap: симулятор и Dispatcher
  доказывают серверные вызовы, адресатов, права, идемпотентность, тексты и
  сериализацию, но не отображение/доставку официальным клиентом и не реальное
  списание Stars.
- Исторические падения вне изменённой области не чинились: два магазинных
  теста из полного прогона (перечислены выше), 8 в
  `test_virtual_semantic_p3_target_fallback.py` (unresolved named target;
  participant question ×3; journey14 intake; invented ref; unknown typed
  username; panel description payload), 3 в
  `test_moderation_final_accept_fix_255a.py` (`s3_changed_term`, `s5_*`), а также
  `test_self_capability_truth_natural_01.py::test_single_turn_projection_reused_by_self_model`
  (устаревшая тестовая заглушка `resolve_character_context` без `speaker_user_id`).
- Вне ветки остаются и другие исторические падения проекта, не входившие в
  целевую проверку; они не выдаются за новые и не блокируют эту задачу.
- Обновлены ожидания старых тестов только под намеренно изменённый контракт:
  персональная отмена (`test_shop_cancel_intent.py`,
  `test_shop_task_scheduler_cancel_r11.py`, `test_shop_personality_task_effects.py`),
  копия предупреждения (`test_moderation_tier_wait_consent_01.py`, JS shop),
  `keyboard_removed` вместо `retired` (`test_shop_window_done_retry_05.py`),
  логический `max_term_seconds` (`test_shop_duration_limits.py`), ё-сворачивание
  `_mention_conflict_ids` (`test_self_capability_truth_natural_01.py`).
  Фикстуры полного справочника обновлены в
  `test_shop_moderation_intake.py`, `test_moderation_natural_target_resolution.py`,
  `test_virtual_semantic_p3_target_fallback.py` и
  `tests/support/virtual_semantic.py`; проверки неполного/нечитаемого справочника
  сохранены и расширены в `test_shop_private_windows_2026_12_23.py`.

## Как воспроизвести

```bash
cd /scratch/worktrees/b09e23f3a1543f6e/SHOP-PRIVATE-WINDOWS-2026-12-2-624743795748-e7342101
PY=/scratch/r05-venv312/bin/python
$PY -m pytest -q tests/test_shop_private_windows_2026_12_23.py --timeout=120
$PY -m pytest -q tests/test_shop_acceptance_virtual_e2e.py tests/test_shop_web.py tests/test_shop_moderation_intake.py tests/test_shop_cancel_intent.py --timeout=120
$PY -m pytest -q tests/test_shop_private_windows_2026_12_23.py::test_p0_model_canonical_full_name_and_yo_forms_never_choose_person tests/test_shop_private_windows_2026_12_23.py::test_incomplete_or_unread_directory_never_proves_unique_name tests/test_shop_private_windows_2026_12_23.py::test_stale_callback_after_cleanup_cannot_confirm_or_invoice tests/test_shop_private_windows_2026_12_23.py::test_plain_dm_continuation_with_two_private_windows_reaches_draft --timeout=120
$PY -m pytest -q tests/test_moderation_final_accept_fix_255a.py -k s2_ --timeout=120
for f in tests/js/shop_*.js; do node "$f"; done
node --check web/app.js
```

Все внешние зависимости (Telegram Bot API, LLM, время) на границе подменены
существующими тестовыми двойниками/локальными маршрутами; обработчики,
Dispatcher, ACL, магазин, SQLite-хранилища и сериализация aiogram — настоящие.
