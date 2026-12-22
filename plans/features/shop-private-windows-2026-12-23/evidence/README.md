# SHOP-PRIVATE-WINDOWS-2026-12-23 — evidence

## Область и идентичность

- Ветка: `feature/shop-private-windows-2026-12-23`.
- База: `08a7af46d6b45f15c4cd11cda49784a2917b62df`; поверх неё в ветке
  `97ce29cb4` (`docs(law): exempt owner-approved PERMsoc plugin from Law 01
  and R06 unification`).
- Требование: `plans/owner_inputs/2026-12-23-shop-personal-windows-r06-audit.md`
  (включая обязательное уточнение владельца §2.4 P0).
- Работа проверена в изолированном контейнере; production, реальный Telegram,
  реальные Stars и PERMsoc не затрагивались. Деплой и bump версии не выполнялись.

## Что изменено

1. **Персональные окна магазина.** Новый `services/shop_window_delivery.py`
   и аддитивные таблицы `shop_window_deliveries` / `shop_panel_links`
   (migration v66, `services/shop_panel_store.py`, `services/database.py`).
   Одна запись доставки на получателя хранит логическое окно, поколение,
   версию состояния, назначение, исходный чат/тему, владельца, получателя,
   роль, транспорт (`ephemeral`/`private`), chat/message/ephemeral id,
   срок удаления/истечения, состояние очистки, retry и lease. Правка/удаление
   ephemeral идут строго по `(chat_id, receiver_user_id, ephemeral_message_id)`;
   обычное удаление отклоняет `id <= 0`. Публичная отправка персональных
   шагов исключена; администратор группы получает копию без кнопок, ссылок и
   персонального ввода. Отмена/истечение/потеря прав отзывают доступ и копии;
   при недоступности личного транспорта остаётся только нейтральная кнопка
   входа «Открыть магазин», без имени, цели, суммы и токена. Продолжение через
   `/start shop_<token>` одноразовое для владельца, не сжигается чужим/просроченным
   ключом, не раскрывает содержимое.
2. **Очистка и жизненный цикл.** Один wake-таймер на ближайший срок, немедленное
   отклонение просроченной кнопки/доставки, sweep с различимыми исходами
   (`deleted`, `already_gone`, `keyboard_removed`, `retry`, `unavailable`,
   `superseded`), защита от удаления нового поколения при переиспользовании
   ephemeral id, перепроверка роли наблюдателя и состава администраторов.
   Черновик остаётся восстановимым из `/shop`, даже если транспортное окно
   очищено. Legacy-публичные карточки не редактируются персональным текстом:
   с них снимается клавиатура/они закрываются, а персональное окно доставляется
   отдельно.
3. **Текст интерфейса.** Убраны «Звёзды не списаны»/«Звёзды пока не списаны» и
   склейка `replace`-приписок; причины отказа — самостоятельные тексты;
   неизвестная/невалидная цена не даёт ложной бесплатной кнопки; цитаты
   пользователя (включая слова про звёзды) сохраняются дословно. Исправлены
   веб-клиент/API и Telegram-ответы (включая удаление `_no_debit` в
   `web/api/shop.py` и переформулировку статуса в `shop_vote_lifecycle.py`);
   старые ожидания Python/JS-тестов обновлены под новый контракт.
4. **Единый сборщик вопроса и сроки.** Модерация собирает один вопрос по
   недостающим полям, сохраняет цель/срок/уже указанные параметры;
   `long_term_mode` для >366 дней предлагает только доступные в каталоге
   варианты «Ровно N дней»/«Бессрочно», не запускает голосование без выбора,
   не подменяет срок округлением. 365/366 дней допустимы; редактирование/повтор
   сохраняют срок и цель.
5. **Универсальное разрешение адресата (P0 §2.4).** Общий формальный матчер
   словоформ в `services/addressee_resolution.py` (`name_form_words`,
   `name_forms_match`, `candidate_matches_mention`, `roster_matches_mention`,
   `label_named_in_text`, `ambiguous_candidates_for_label`) используется
   модерацией, планировщиком поручений и универсальным resolver. Нет списков
   имён, примеров из ТЗ или специальных regex под имена. При нескольких
   реальных кандидатах (склонение, ник, алиас, одинаковое имя, отсутствие
   `@username`) возвращается уточнение со всеми подходящими кандидатами и
   сохраняются вид действия/срок/остальные параметры; одинаковые неразличимые
   имена без логинов не показывают кнопки-догадки. Явный `@username` остаётся
   формальным ключом, неизвестный не подменяется похожим именем. Справочник и
   `full_identity=True` дают полный состав чата; при ошибке чтения справочника
   единственность не предполагается.
6. **Приватная оплата и аватар.** Счёт уходит только в личный чат покупателя;
   при ошибке доставки нет ложного «Счёт отправлен»; оплата/голосование/
   исполнение остаются в исходном коммерческом чате и идемпотентны. Предпросмотр
   аватара — персональный `send_photo` с копией наблюдателю.
7. **Совместимость с aiogram 3.34.0 (проверено в `/scratch/r05-venv312`).**
   Фактически доступны и сериализуются: `EphemeralMessageParameters`,
   `Message.ephemeral_message_id`, `EditEphemeralMessageText`,
   `EditEphemeralMessageReplyMarkup`, `DeleteEphemeralMessage`,
   `SendMessage.ephemeral_message_parameters`,
   `SendPhoto.ephemeral_message_parameters`,
   `ReplyParameters.ephemeral_message_id`, `BotCommand.is_ephemeral`.
   Тест `test_aiogram_ephemeral_requests_serialize_supported_fields` проверяет
   реальную сериализацию запросов, а симулятор `FakeTelegramSession` моделирует
   ответы/ошибки/повторное использование id на границе транспорта.

## Проверки и результаты

Команды запускались из корня worktree с `/scratch/r05-venv312/bin/python`
(aiogram 3.34.0), без реального Telegram/сети.

| Проверка | Результат |
|---|---|
| `pytest -q tests/test_shop*.py` (весь магазинный набор) | **2399 passed, 2 failed** — оба падения (`test_shop_live_corrective_01::test_moderation_tier_plan_writes_shared_grid_and_rejects_indefinite_only`, `test_shop_pending_input_plain_2026_12_12::test_edit_stage_plain_correction_keeps_the_same_checkout`) есть и на базе |
| `pytest -q tests/test_shop_private_windows_2026_12_23.py` | **31 passed** (новый сквозной набор M01–M22/P0/aiogram/cleanup) |
| `pytest -q tests/test_shop_window_lifecycle_02.py` | **18 passed** |
| `pytest -q tests/test_shop_window_float_acceptance_01.py` | **6 passed** |
| `pytest -q tests/test_shop_panel_lifecycle_58.py` | **14 passed** |
| `pytest -q tests/test_shop_release_258298.py` | **7 passed** |
| `pytest -q tests/test_shop_interface_lifecycle_rev8.py tests/test_shop_interface_lifecycle_rev14.py` | **20 passed** |
| `pytest -q tests/test_shop_checkout_lifecycle_ux_2026_12_15.py` | **23 passed** (в комбинированном прогоне один раз наблюдался плавающий сбой sqlite-write-gate; отдельный и файловый прогон зелёные) |
| `pytest -q tests/test_commercial_confirm_law13_01.py tests/test_lp_combined_integration_01.py::test_v64_shop56_database_upgrades_to_v65_preserving_shop_data tests/test_virtual_semantic_harness.py tests/test_moderation_cancel_history_01.py` | **25 passed** |
| `pytest -q tests/test_moderation_final_accept_fix_255a.py -k s2_ tests/test_moderation_reverse_independent_01.py -k reply_to_live_card` (два отдельных запуска) | **9 passed**, **2 passed** |
| `pytest -q tests/test_self_capability_truth_natural_01.py -k "nonmember_global or present_alias"` | **2 passed** |
| `pytest -q tests/test_shop_web.py tests/test_shop_moderation_intake.py tests/test_shop_outcome_reaction.py tests/test_moderation_natural_target_resolution.py tests/test_moderation_target_edit_stage_panel.py tests/test_shop_private_windows_2026_12_23.py` | **423 passed, 1 failed** — единственное падение `test_target_editor_prompt_allows_naming_without_reply` есть и на базе (`08a7af46…`) |
| `pytest -q tests/test_virtual_semantic_p3_target_fallback.py` (после исправлений) | **51 passed, 8 failed** — оставшиеся 8 входят в исходный набор падений базы (`08a7af46…`) и не являются регрессией ветки |
| `pytest -q tests/test_p0_prompts_core.py::test_factory_fingerprint_and_labels_after_p0_changes tests/test_expression_isolation_followup.py::test_fingerprint_constant_matches_recomputed_registry` | **2 passed** (обновлён factory set pin `0926fa66c65f`) |
| `for f in tests/js/shop_*.js; do node "$f"; done` | **10/10 JS-наборов OK** (обновлены старые ожидания no-debit) |
| `py_compile` всех изменённых Python-модулей; `node --check web/app.js` | **OK** |
| Сравнение затронутого набора вне `test_shop*.py` с деревом базы `/tmp/opencode/basewt` | см. раздел «Ограничения и остаточные долги» |

### Сопоставление с M01–M22

- **M01–M04, M07–M11, M14, M16–M18** — покрыты изолированными сценариями
  `test_shop_private_windows_2026_12_23.py`, `test_shop_window_lifecycle_02.py`,
  `test_shop_window_float_acceptance_01.py`, `test_shop_natural_purchase.py`,
  `test_shop_acceptance_virtual_e2e.py`, `test_shop_dynamic_panel.py`,
  `test_moderation_natural_target_resolution.py`,
  `test_shop_target_provenance_2026_12_12.py` (реальный диспетчер/обработчики/
  хранилище/сериализация; симулирована только граница Telegram).
- **M05–M06** — `test_shop_panel.py`, `test_shop_moderation_intake.py`,
  `test_shop_prepay_clarify_2026_12_04.py`, `test_owner_free_stale_offer_01.py`,
  `test_commercial_path_parity_01.py`, `test_commercial_path_law13_e2e.py`,
  `test_shop_web.py`, новые тесты неизвестной цены и приватного счёта.
- **M12–M13** — `test_shop_private_windows_2026_12_23.py`
  (`deadline`/cleanup outcomes/reused id), `test_shop_window_cleanup_03.py`,
  `test_shop_interface_lifecycle_rev8/rev14.py`, `test_shop_window_done_retry_05.py`.
- **M15** — `test_shop_window_lifecycle_02.py`, `test_shop_votes_handlers.py`,
  `test_shop_calendar_*`, `test_shop_acceptance_virtual_e2e.py` (очистка окна не
  отменяет голосование/обязательство).
- **M19–M22** — новые тесты 365/366/400 дней, выбора режима, недоступных
  опций/разового действия; `test_shop_calendar_*`, `test_shop_task_*`,
  `test_shop_window_float_acceptance_01.py`.
- **M21 (рестарт между интервалами, продление, ручной размут, остаток <30 с)** —
  проверялось существующими контрактными тестами календаря/продления/отмены
  (`test_shop_calendar_indefinite.py`, `test_shop_calendar_reverse_consumer.py`,
  `test_shop_calendar_schedule_contract_r12.py`) и новыми проверками сохранения
  цели/срока; полный живой multy-day сценарий не запускался.

## Base-vs-candidate и остаточные ограничения

- Для различения регрессий и исторических падений создано чистое дерево базы
  `/tmp/opencode/basewt` (`git archive HEAD`), прогоны выполнены одним
  `/scratch/r05-venv312/bin/python`. На базе в затронутом наборе вне
  `test_shop*.py` уже падало 48 тестов (в т.ч. `test_moderation_open_checkout_context_01`
  15 шт., `test_moderation_interaction_live_01` 8, `test_voting_engine_electorate_removal`
  4, `test_moderation_final_accept_fix_255a` 3, `test_virtual_semantic_p3_target_fallback`
  и др.); эти падения сохранены как исторический долг и не выдаются за новые.
  Ветка устранила часть прежних падений P3/self-capability; добавленные
  изменения цели проверки и фикстуры `LightWorkerDb` (полный справочник)
  устранили и два временных расхождения unread-directory — оба теста теперь
  проходят. Новых подтверждённых регрессий относительно базы в затронутом
  наборе не осталось; исторические падения воспроизводятся на чистом дереве
  базы и перечислены выше по категориям.
- **Живой Telegram (3 реальных аккаунта A/B/V, реальные клиентские уведомления,
  фактическое исчезновение ephemeral у офлайн-клиента, реальные Stars) не
  запускался** — по условию задания. Это важный остаточный gap: симулятор
  доказывает серверные вызовы, адресатов, права, идемпотентность и тексты, но не
  отображение/доставку официальным клиентом и не реальное списание Stars.
- Оставшиеся падения вне ветки (исторические) не исправлялись, чтобы не
  расширять область: `test_moderation_open_checkout_context_01`,
  `test_moderation_interaction_live_01` (8), `test_moderation_media_allow_filter_01`,
  `test_moderation_media_scope_01`, `test_moderation_final_accept_fix_255a`
  (`s3_changed_term`/`s5_*`), `test_voting_engine_electorate_removal` (4),
  `test_evol018_prompt_audit` grep-count и часть P3 target-fallback.
- Обновлены устаревшие ожидания старых тестов под новый контракт приватных
  окон/текста: `test_moderation_cancel_history_01.py`,
  `test_moderation_interaction_live_220/230`, `test_moderation_interaction_rev191`,
  `test_commercial_confirm_law13_01.py`, `test_owner_free_stale_offer_01.py`,
  `test_virtual_semantic_harness.py`, `test_self_capability_truth_natural_01.py`,
  `test_lp_combined_integration_01.py`, `test_moderation_natural_target_resolution.py`
  (фикстура directory-error теперь охватывает и полный список справочника),
  `test_shop_*` (окна/тексты/симулятор), `tests/support/*` и viewer.

## Как воспроизвести

```bash
cd /scratch/worktrees/b09e23f3a1543f6e/SHOP-PRIVATE-WINDOWS-2026-12-2-624743795748-e7342101
PY=/scratch/r05-venv312/bin/python
$PY -m pytest -q tests/test_shop_private_windows_2026_12_23.py --timeout=120
$PY -m pytest -q tests/test_shop_window_lifecycle_02.py tests/test_shop_window_float_acceptance_01.py tests/test_shop_panel_lifecycle_58.py tests/test_shop_release_258298.py --timeout=90
$PY -m pytest -q tests/test_moderation_final_accept_fix_255a.py -k s2_ --timeout=90
$PY -m pytest -q tests/test_moderation_reverse_independent_01.py -k reply_to_live_card --timeout=90
```

Все внешние зависимости (Telegram Bot API, LLM, время) на границе подменены
существующими тестовыми двойниками; обработчики, Dispatcher, ACL, магазин,
SQLite-хранилища и сериализация aiogram — настоящие.
