# Audit 2.58.385 P0 — удаление до начала правила, потеря работы при сбое, D5

Ветка: `feature/audit-385-p0-deletion`
База: production 2.58.385 `4ca7ea6f07f97ca1148653d16625b1392bcc2627`
Кандидат (код/тесты/пробы): `d99712f096e75d336343ddde2c1cc844fe909ad2`
Документ владельца: `plans/owner_inputs/2026-12-23-audit-2.58.385-corrective.md` (прочитан целиком; не изменялся и не коммитился веткой).

## 1. Что исправлено (общий механизм)

1. **Граница публикации до учета и удаления.**
   - `ShopVoteStore.record_rule_message` (`services/shop_votes.py`) теперь различает время исходной публикации `event_time` и фактическую обработку `now`: до `activated_at` событие не учитывается (`before_activation`), после `expires_at` (по времени публикации или фактической обработки) правило завершается, событие не создается.
   - Фактическая попытка удаления (`prepare_rule_deletion`, `claim_message_deletion`) повторно проверяет состояние правила, `activated_at`, `expires_at` по фактическому `now`, поэтому накопленное/запоздалое событие не удаляется после конца правила. При отказе событие правила сводится в явный терминальный статус (`expired`/`cancelled`), а не остается вечным `matched`.
   - Резервный вход `handlers/shop_votes.py::shop_vote_message` (когда durable ingress выключен) передает `event_time` из `message.date`, чтобы отложенная доставка не подменялась текущим временем. `event_ingress` уже сохранял `event_time` из update и передает его в `handle_message`.

2. **Надежное намерение удаления и восстановление без слепого повтора.**
   - Совпадение правила и создание общего задания физического удаления (`shop_message_deletion_grounds` + `shop_message_deletions`) выполняются в одной транзакции `record_rule_message` (`_ensure_rule_deletion_tx`). Падение сразу после `matched` больше не теряет работу.
   - `rule_pending_deletions` восстанавливает и `matched`, и `pending` (включая старые незавершенные совпадения). `_attempt_rule_deletion` при уже подтвержденном общем результате (`applied`/`absent`) отражает его на событии правила без повторного вызова Telegram; при `in_flight`/`unknown` фиксирует честный `unknown` и никогда не повторяет внешний вызов; при отмене/истечении закрывает событие.
   - Два правила на один ID по-прежнему дают одно физическое удаление, но второе событие теперь сходится к подтвержденному результату.

3. **D5: конфликт удаления и публикации поручения.**
   - Введен единый read-only признак `source_message_deletion_required`/`_message_deletion_required` (`services/managed_directives.py`) по канонической таблице `shop_message_deletions`/`grounds` и событиям правил: сообщение уже удалено или подлежит независимому удалению (`pending/in_flight/retry_after/applied/absent/unknown`). Публикация уступает удалению (приоритет удаления из ТЗ).
   - `event_ingress::_process_record` применяет правило удаления раньше `notify_event`, чтобы намерение/факт удаления уже существовали при планировании поручения.
   - `notify_event` при совпавшем удаленном источнике не создает pending-отправку: событие фиксируется как `skipped` с audit `event_skipped`/`source_message_deleted`, счетчик `event_counter` продолжает расти.
   - `DirectiveRunner` перед запуском и перед каждым шагом проверяет удаление источника: пропуск всей occurrence (`occurrence_skipped`, шаги `skipped`, причина `source_message_deleted`), директива остается `active` и продолжает счет.
   - Гонка с уже запущенным исполнителем закрыта в общем durable gate `_GatedLoopRouter` (`assert_live`): проверка источника выполняется до отправки, после pre-effect checkpoint и в медиа-шаге; при пропуске без отправленных частей шаг/occurrence получает видимый `skipped`/`source_message_deleted`, частичная отправка остается честным `unknown`. Проверка работает и без `reply_to` (не только для ответа с привязкой).

## 2. До / после (реальные пути, SQLite, тестовые часы, stateful transport fake)

Проба `probe_p0_deletion.py`; результаты `before_probe.json` (база `4ca7` из git archive) и `after_probe.json` (кандидат).

| Сценарий | До | После |
|---|---|---|
| `handle_message(event_time=T-120)` при активации `T-30`, сроке `T+600` | удаление вызвано, `seen_count=1`, `matched_count=1`, событие `deleted` | удаления нет, `seen_count=0`, события и deletion-строки нет |
| `record_rule_message` совпал, закрытие/открытие SQLite, повтор события + `retry_rule_deletions` | `deletion_at_match=null`, `retried=0`, `delete_calls=[]`, событие осталось `matched` | intent создан атомарно (`pending`), `retried=1`, один вызов delete для 721, событие `deleted`, deletion `applied` |
| D5 через `event_ingress` (5-е сообщение: правило удаления N=5 + поручение N=5 `deliver` с `reply_to event.message_id`) | на 5-м транспорт подтвердил удаление, событие директивы осталось `pending`, раннер опубликовал ответ с `reply_to=5` | на 5-м удаление подтверждено, событие директивы `skipped`, pending-отправки нет, публикации нет, директива `active`, `event_counter=5` |

Дополнительные регрессии в `tests/test_audit_385_deletion_p0_2026_12_23.py`:
- публикация в окне после активации продолжает удаляться; после конца правила попытка не удаляет и закрывает правило;
- `in_flight` после возможного вызова Telegram не повторяется, статус `unknown`;
- D5: пропуск виден в `action_directive_events`/`action_directive_steps`, счетчик и серия директивы продолжаются, 10-е сообщение доставляется после снятия удаляющего правила;
- D5 без `reply_to` также не публикует удаленный источник;
- гонка с исполнителем: удаление во время выполнения шага (в `_mark_step_attempt`) блокирует отправку, шаг `skipped`/`source_message_deleted`, директива `active`.

## 3. Проверки

- `focused_new_and_audit.log`: новые 7 тестов + audit addendum/combined round1 (кроме известного baseline-падения) — **41 passed, 1 deselected**.
- `focused_store_directives_handlers.log`: `test_managed_directives.py`, `test_shop_votes_handlers.py`, `test_shop_vote_store.py`, `test_shop_vote_periodic_obligation.py`, `test_moderation_durable_slice_corrective.py` — **72 passed**.
- `focused_moderation_delete.log`: `test_moderation_production_fix.py -k "delete or rule or moderation"` — **40 passed**.
- `py_compile` изменённых файлов и `git diff --check` — `compile_diff.log` (`COMPILE_DIFF_OK`).
- Сохранены подтвержденные ранее сценарии: N=2 (10,11,10,12 → удаление 11), два правила на ID → одно удаление, 429/Retry-After не завершает серию, отмена до захвата — существующие тесты зелёные.
- Отдельно: `tests/test_audit_directives_addendum_2026_12_23.py::test_task_author_requires_grounded_identity_not_model_ref_order_or_all` падает и на базе `4ca7` (не изменяемые этой задачей `shop_task_plan.py`/`addressee_resolution.py`), в прогон новых доказательств не включался.

## 4. Почему приемка 2.58.383 (round1–4) пропустила дефекты

- Проверки удаления вызывали `handle_message` напрямую без `event_time` (или с `now` вместо исходной даты) и не проходили реальный ingress-путь `register_update`/`drain_pending`; поэтому нижняя граница публикации не проверялась. В `record_rule_message` параметр `event_time` фактически игнорировался — это не было видно из тестов, проверявших только счетчик/вызовы на текущем времени.
- Сбой между `record_rule_message` и подготовкой удаления не воспроизводился: тесты не закрывали/не открывали SQLite между `matched` и `retry_rule_deletions`; recovery-выборка проверялась только для `pending` (429), а не для `matched`. Успешный локальный сценарий и 429 принимались за доказательство восстановления всех совпадений.
- D5 проверялся на уровне хранилища/счетчика или констатировал pending-строку в БД без сквозного прогона `event_ingress → directive runner → транспорт`: отсутствовал тест, который доводит удаление и публикацию до фактического исхода и проверяет отсутствие публикации без reply, гонку с исполнителем и видимый статус пропуска. В отчетах round1–4 прямых доказательств D5 и crash-recovery не было; заявлялись только изолированные проверки правил/директив.

## 5. Смежные пути и остаток

- Исправлены смежные активные пути того же класса: fallback `handlers/shop_votes.py` теперь передает исходное время; мульти-правило сходится ко второму событию без вечного `matched`; `in_flight`/`unknown` не повторяет возможный внешний эффект; общий координатор удаления используется и для D5-проверки публикаций.
- Не изменялись: `_resume_goal_continuations` в `services/shop_vote_lifecycle.py` (закреплено за параллельным Builder), авторские промпты/личность/Style/настройки/PERMsoc/цены/права, схемы БД, версия релиза, production, другие worktree. Одноразовый путь удаления (`shop_moderation_intent.py`) уже использует общий координатор; отдельно его D5-гонка не переписывалась, кроме чтения общего состояния.
- Остаток: проверки выполнены на SQLite с тестовыми часами и stateful fake транспорта, без реального Telegram/production/LLM; медиа-ветка `deliver` использует тот же gate `assert_live` (два pre-send check), но отдельный регрессионный тест добавлен для текстового `deliver`; между последней проверкой gate и сетевым вызовом остается неизбежное окно, после которого возможен только честный `unknown`/сверка, а не слепой повтор. Реальный сетевой/Telegram-эффект не заявляется как проверенный.
