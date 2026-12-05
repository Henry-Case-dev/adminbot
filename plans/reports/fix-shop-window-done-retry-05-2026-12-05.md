# Fix: устойчивое снятие клавиатуры с завершённых окон магазина (R-312-03)

- Дата: 2026-12-05
- Ветка: `fix/shop-window-done-retry-05`
- База: `8f90f4eea` (production 2.58.312 + отчёт доставки)
- Деплой: **не выполнялся** (по поручению)

## 1. Причина (production)

Первый sweep 2.58.312 отправил ~50 edit-вызовов за ~13 с, получил 26
`TelegramRetryAfter` (35–40 с). `claim_done_session_window` /
`claim_stale_session_window` обнуляли `session_message_id` **до** вызова
Telegram, поэтому при retryable-ошибке строка выпадала из выборки и повтор был
невозможен. Итог: 28 из 30 done-карточек остались с inline-клавиатурой.
Текст/фото/чек и `stage='done'` при этом целы.

## 2. Что изменено

Схема **не менялась** (`services/database.py` не тронут, версия схемы v61).
Новая колонка не нужна: отложенная попытка хранится в существующем
`shop_panel_drafts.reply_target_json` под зарезервированными ключами.

### 2.1 Durable-состояние отложенной попытки

`services/shop_panel_store.py`:

- `PanelSession.sweep_not_before` / `sweep_lease_until` — читаются/пишутся в
  `reply_target_json` как `_sweep_not_before` / `_sweep_lease` (epoch seconds).
  Обычный `reply_target` и существующие reserved-keys (`_task_plan_state`,
  `_panel_message_from_bot`, `_window_lost`) не затрагиваются.
- `claim_done_session_window` / `claim_stale_session_window` больше **не
  обнуляют** `session_message_id`. Они атомарно берут lease
  (`SWEEP_LEASE_SECONDS = 120`, основание — crash safety, не продуктовый лимит)
  и проверяют `not_before`/lease. Повторный claim в пределах lease отклоняется.
- `defer_session_window(token, message_id, not_before)` — сохраняет id,
  очищает lease, пишет `_sweep_not_before`, поднимает `revision`.
- `finish_session_window_retirement(token, message_id)` — единственное место,
  где id обнуляется: после подтверждённого Telegram результата или permanent
  ошибки. Очищает retry-ключи.
- `stale_session_windows_due` / `done_session_windows_due` пропускают строки с
  `sweep_not_before > now`.

### 2.2 Классификация ошибок и порядок действий

`handlers/shop_panel.py`:

- `_classify_retire_error`:
  - `message is not modified` → `ok` (клавиатура уже снята; повтор после
    падения безопасен);
  - `retry_after`/`TelegramRetryAfter`, `TelegramNetworkError`,
    `TelegramServerError`, timeout → `retry` (id сохраняется, попытка
    откладывается);
  - `TelegramBadRequest`/`NotFound`/`Forbidden`/`Migrate`/`Unauthorized` →
    `permanent` (id очищается без шторма);
  - неизвестная ошибка → `retry` (id сохраняется, INFO без traceback).
- Done-проход: один `editMessageReplyMarkup(reply_markup=None)` на карточку.
  `ok`/`permanent` → `finish_session_window_retirement` + счётчик `done`;
  `retry` → `defer_session_window` + счётчик `deferred`.
- Cancelled/superseded: порядок «сначала клавиатура, потом delete» сохранён
  (`_retire_message_outcome(deactivate_first=True)`). Retryable deactivate/delete
  → id сохраняется и откладывается. Permanent delete после успешного
  deactivate → id очищается (кнопки уже сняты). Deactivate `message is not
  modified` считается успехом.
- FloodWait не блокирует worker loop: `retry_after` пишется в `not_before`, а
  проход останавливается. Остальные карточки текущей пачки откладываются с тем
  же `not_before`; id у всех сохраняются и будут обработаны следующим циклом
  (300 с — существующий параметр, искусственных лимитов нет).
- `sweep_shop_windows` возвращает новые счётчики `deferred` и `retried`;
  `bot.py` логирует cleanup при наличии `retired`/`deferred`/`retried`.
- При отправке нового окна (`_send_session_message`) retry-состояние
  сбрасывается, чтобы resume не унаследовал старый backoff.

## 3. RED → GREEN (на реальном entrypoint `sweep_shop_windows` + real SQLite)

Новый файл `tests/test_shop_window_done_retry_05.py`. Telegram — fake,
бросающий реальные типы aiogram (`TelegramRetryAfter`, `TelegramBadRequest`);
хранилище, sweep, CAS, классификация — настоящие.

| Прогон | Результат |
|---|---|
| База `8f90f4eea` (изменения кода застэшены) | **7 failed, 1 passed** |
| Кандидат | **8 passed** |

RED node ids (падают на базе):

- `test_done_flood_then_success_keeps_id_and_retries`
- `test_done_permanent_error_detaches_without_storm`
- `test_crash_between_deactivate_and_clear_is_repeatable`
- `test_cancelled_retryable_delete_keeps_id_and_retries`
- `test_mass_flood_defers_without_losing_other_cards`
- `test_deferred_state_survives_restart`
- `test_claim_is_message_scoped_and_leased`

Покрытый контракт:

1. flood-then-success: id сохраняется, до `retry_after` попыток нет, после —
   клавиатура снимается, id очищается;
2. permanent: id очищается, повтора нет;
3. crash между deactivate и очисткой id: повторный edit с `message is not
   modified` — успех; lease истекает, повтор безопасен;
4. cancelled retryable delete: id сохраняется, повтор удаляет сообщение;
5. permanent delete после снятых кнопок: id очищается, повторов нет;
6. массовый FloodWait: ровно одна попытка за проход, остальные отложены и не
   потеряны;
7. отложенное состояние переживает переоткрытие store;
8. claim привязан к `message_id` и удерживается lease.

## 4. Регрессии

| Набор | Результат |
|---|---|
| `test_shop_window_lifecycle_02` + `test_shop_window_cleanup_03` + `test_shop_window_done_retry_05` | **48 passed** |
| `test_shop_panel` + `test_shop_panel_lifecycle_58` + `test_shop_claims_conflict` + `test_shop_durable` + `test_shop_union_grants` + окна | **178 passed** |
| Все `tests/test_shop*.py` (43 файла) | **31 failed / 1146 passed** |
| База `8f90f4eea`, те же два файла grant-fixture | **31 failed / 39 passed** |
| Сравнение FAILED node ids кандидат vs база | **identical** (diff пуст) |
| Директивы/гранты (`managed_directives*`, `free_task_execution`, `action_grants`, `exec_interval_grant`, `shop_union_grants`) | **3 failed / 119 passed**; те же 3 на базе |
| `test_database.py` + окна/cleanup/retry | **146 passed** |

Известные base-identical падения (не введены этим изменением):

- 31 grant-fixture: `test_shop_personality_task_effects.py` (23) +
  `test_shop_task_delivery_state.py` (8);
- 2 grant-fixture: `test_managed_directives_full_sequence_2026_12_04.py`;
- 1 grant-fixture: `test_exec_interval_grant_2026_12_04.py`.

Итого измерено **34** pre-existing grant-fixture-падения (в поручении указано
35; фактический список на `8f90f4eea` — 34, все base-identical, новых нет).

## 5. Проверки

- `py -m py_compile services/shop_panel_store.py handlers/shop_panel.py bot.py` — OK.
- `git diff --check` — чисто.

## 6. Изменённые файлы

- `services/shop_panel_store.py` — durable retry/lease в существующем blob,
  claim без потери id, `defer_session_window`,
  `finish_session_window_retirement`, фильтр `not_before`.
- `handlers/shop_panel.py` — классификация Telegram-ошибок, outcome-хелперы,
  durable done/stale sweep, счётчики `deferred`/`retried`, сброс retry при
  новом окне.
- `bot.py` — лог cleanup при deferred/retried.
- `tests/test_shop_window_cleanup_03.py` — fake бросает реальный
  `TelegramBadRequest` (production-тип) вместо `RuntimeError`.
- `tests/test_shop_window_done_retry_05.py` — новый RED/GREEN набор.

Схема/DDL/миграции/новые сервисы/таблицы/планировщики: **нет**.

## 7. Остаточные риски

- `stale_main_panels_due` (legacy offer-панели), `draft_windows_due` и
  `expired_windows` по-прежнему снимают id до Telegram. Это вне данного
  дефекта (не done/terminal-карточки), но при массовом FloodWait в этих
  категориях id может потеряться; draft остаётся возобновляемым из `/shop`.
- Остановка пасса реализована для stale и done. Более ранние категории
  используют существующий `_retire_message`, который глотает retryable-ошибку,
  поэтому теоретически могут сделать по одному вызову на карточку до
  достижения stale/done. После остановки stale/done следующие циклы снова
  начинаются с panels/drafts — голодания этих категорий нет.
- Retryable-ошибка без типа (`unknown non-aiogram`) тоже останавливает пасс.
  Если такая ошибка окажется постоянной, она будет ретраиться раз в 300 с и
  удерживать stale/done до своего разрешения; типизированные production-ошибки
  классифицируются корректно (permanent → id очищается). Это принятый
  компромисс по B-01 («unknown → retry без шторма»).
- `not_before` хранится в epoch-секундах (точность до секунды); Telegram
  `retry_after` — целые секунды, этого достаточно.
- 120-секундный lease: перекрывающийся sweep в пределах 120 с пропустит
  залоченную строку; повторная deactivate/delete идемпотентна.
- `defer_session_window` (N-04) сверяет terminal/due-состояние, поэтому
  resume-гонка не оставляет stale backoff на новом окне; новый id всё равно
  дополнительно сбрасывает retry-состояние в `_send_session_message`.

## 8. Что проверить живым sweep после деплоя

1. После рестарта дождаться следующего 300-секундного цикла
   `_shop_worker_loop`.
2. **Legacy 28 карточек 2.58.312**: их `session_message_id` уже NULL (старый
   claim потерял id до Telegram), поэтому sweep их не видит. Ожидание:
   `done=0` для этих строк; отдельная точечная очистка по backup/логам
   (уже запущена параллельно) снимает клавиатуры через
   `editMessageReplyMarkup`, не удаляя done-сообщения.
3. `[shop] window cleanup | {...}` для новых карточек:
   - успешный done-only проход теперь виден: `done > 0` (лог включает `done`);
   - при `TelegramRetryAfter`/сети: `deferred > 0`, пасс остановлен, затем на
     следующем цикле `retried > 0` и рост `done`; ERROR-шторма нет.
4. Read-only SQL по production `shop_panel_drafts`: у новых done-строк id
   переходит non-NULL → NULL только после успеха; `stage`, `description`,
   `order_id`, `preview_text` не изменились. Legacy 28 остаются NULL.
5. В тестовом чате «Тестовая»: у старых done-карточек клавиатуры сняты
   точечной очисткой; у новой done-карточки клавиатура снимается sweep'ом;
   текст/фото/чек на месте; done-сообщения не удаляются.
6. Повторный sweep не трогает уже очищенные карточки (`done`/`deferred` = 0
   при отсутствии новых).
7. Не должно быть новых ERROR/exception traceback от `[shop-panel] window
   deactivate` — только INFO-строки `retry`/`permanent`.

## 9. Итерация 2 — исправления по ревью `14c983f57d`

Ревью: **NEEDS_FIXES**, блокер B-01 + N-01…N-04.

### B-01 — остановка пасса на любом retryable

- `_classify_retire_error` по-прежнему возвращает `(retry, retry_after|None)`.
- `_defer_window_attempt` теперь ставит **реальную** задержку:
  `retry_after` при наличии, иначе `SWEEP_RETRY_FALLBACK_SECONDS = 300`
  (существующий maintenance-цикл; это не продуктовый лимит, а время
  следующей попытки).
- stale-пасс на **любом** `_RETIRE_RETRY` откладывает текущую и все оставшиеся
  карточки (`_defer_remaining_windows`) и делает `return result`.
- done-пасс на **любом** `_RETIRE_RETRY` откладывает текущую и все оставшиеся
  карточки и делает `break` (функция возвращает результат).
- Никакого `continue` после retry больше нет: один проход = максимум одна
  попытка, без fan-out по всем due-карточкам и без блокировки 300-секундного
  loop серией transport timeout'ов.
- Логи: одна INFO-строка `... sweep stopped | retry_after=... | delay=... |
  remaining=...`; без traceback/ERROR-шторма.

RED/GREEN для B-01 (fake Telegram бросает реальные типы, реальные
`sweep_shop_windows` + SQLite):

| Прогон | Результат |
|---|---|
| `3670b7b4` (старый код, новые тесты) | **4 failed, 1 passed** |
| Кандидат | **13 passed** (весь файл) |

RED на старом коде: `test_done_network_or_timeout_stops_pass_and_retries`
(оба варианта), `test_stale_network_error_stops_pass_and_preserves_done_cards`,
`test_defer_refuses_live_or_fresh_row`. `test_new_window_resets_retry_state`
проходит и на старом коде — это регрессионный guard N-03.

### N-01 — отчёт

§8 исправлен: legacy 28 → `done=0` и отдельная точечная очистка, не `done≈28`.

### N-02 — наблюдаемость done-only прохода

`bot.py` логирует cleanup при `retired`/`deferred`/`retried`/**`done`**.

### N-03 — сброс retry при новом окне

Добавлен `test_new_window_resets_retry_state`: после прикрепления нового окна
`_send_session_message` очищает `sweep_not_before`/`sweep_lease_until`.

### N-04 — защита defer от resume-гонки

`defer_session_window` (SQLite и in-memory) дополнительно проверяет
`updated_at <= now - window_ttl` и terminal-состояние
(`stage='done'` / `stage='cancelled'` / `superseded=1`). SQL UPDATE содержит те
же условия, поэтому гонка не оставит `not_before` на ожившей строке. CAS
claim/finish не менялся; тест `test_defer_refuses_live_or_fresh_row` покрывает
live-, due- и fresh-случаи.
