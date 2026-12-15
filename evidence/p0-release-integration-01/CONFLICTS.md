# Конфликты и разрешения интеграции 2.58.351

Интеграция выполнена последовательными `git merge --no-ff --no-commit` от
базы `4e3eee74f12f699126854d752602b107262f3a1d` (production 2.58.350 +
owner directives):

| # | Ветка / head | Merge commit | Результат |
|---|---|---|---|
| 1 | `fix/p0ab-durable-moderation-2026-12-16` @ `8f6cbc4b` | `4caedb2ce` | clean |
| 2 | `fix/p0c-provider-routing-2026-12-16` @ `cb0d6f3c` | `3de21eb93` | clean |
| 3 | `evidence/p0d-reply-duplication-quality-visual` @ `db2d2f50` | `a566166d3` | clean |
| 4 | `fix/p0e-experience-vision-2026-12-16` @ `f9fec154` | `ff0c2dca6` | конфликт `services/mca_experience_jobs.py` (3 участка), разрешён вручную |
| 5 | `evidence/p0a-vote-preflight-2026-12-16` @ `d800b063` | `788438fc0` | clean, только evidence |
| 6 | version bump / prompt-audit contract | `ca37352bb` | product candidate |

Единственное пересечение файлов между ветками — `services/mca_experience_jobs.py`
(P0C и P0E). Остальные ветки меняли непересекающиеся файлы; P0AB/P0D не имели
конфликтов с 2.58.350/349.

## `services/mca_experience_jobs.py` — объединение контрактов P0C + P0E

1. **Fresh-first цикл (P0E) + provider_unavailable стоп (P0C).**
   Fresh-полоса выполняется циклом `while fresh lanes ready and batches < max_batches`
   до исчерпания готовых fresh-строк/бюджета/батчей перед историей (P0E).
   При `provider_unavailable` из fresh-батча проход останавливается и не
   вызывает провайдера снова ни во fresh, ни в tail в том же проходе; tail-чатам
   пишется durable причина категории `llm:<category>` и Retry-After (P0C).
   Одиночный вызов провайдера при отказе сохранён (`test_semantic_fresh_and_tail_provider_outage_single_call_no_storm`).
2. **Отказ fresh-батча.** Используется P0C-классификация
   `error_category`/`retry_after_seconds` и durable backoff на каждый fresh-lane
   `llm:<category>` (вместо P0E-строки `llm_unavailable`), поэтому сохранены оба
   контракта: P0E durable retry без потери курсора/строк и P0C категория/Retry-After.
3. **Tail-часть.** Сохранены P0E раздельные `fresh`/`history` метрики, fresh-first
   порядок, history-бюджет `semantic_history_rows_per_run()` (существующий
   `archive_per_run_max`), обрезка/счётчики и catch-up только для fresh; при этом
   P0C `provider_unavailable` останавливает tail-цикл, а `_defer_semantic_chat`
   сохраняет `row_limit` (P0C follow-up F3).
4. **Совместимость recovery.** P0C при fresh-отказе durable откладывает tail-чаты
   (`semantic_retry["-100"].reason = llm:...`), а P0E-тест восстановления ожидает,
   что после реального успеха fresh-полосы история продолжает следующий батч без
   ручного сброса tail-backoff. Добавлен узкий helper
   `_recover_semantic_provider_retries(payload)`, вызываемый в
   `_consume_semantic_batch`: он снимает только `llm:`-записи provider-outage
   retry (сохраняя `row_limit`) после фактического успешного ответа провайдера.
   Это не ослабляет P0C no-storm (пока провайдер не ответил, backoff и стоп
   действуют; P0C-тесты проходят) и не стирает truncation state (`truncated`
   reason и `row_limit` сохраняются; B01/N01 проходят).
   Одновременно `tests/test_p0c_provider_routing_recovery.py` (26 passed) и
   `tests/test_p0e_experience_vision_01.py` (9 passed) зелёные.

## Другие интеграционные изменения

- **Версия:** `2.58.350 → 2.58.351` в `config/settings.py` (с Prior-заметкой),
  `plans/docs/param-registry-round1025.meta.md`, `README.md`, `CHANGELOG.md`.
  Старые 2.58.350/349 записи и тесты сохранены; AGENTS.md не менялся.
- **Prompt audit:** новый файл P0C `services/provider_routing.py` (нет
  prompt-констант) увеличил только файловый счёт аудита `392 → 393`; кандидаты
  `95/93/2/0` не изменились. Обновлены пин в
  `tests/test_evol018_prompt_audit.py` и §5 `docs/prompt-versioning-contract.md`.
  `services/prompt_registry.py` байт-идентичен базе; печати
  `shop-moderation-intent-10`, `shop-moderation-edit-intent-06`,
  `FACTORY_SET_SHA256_12=487057e586e7` сохранены.
- **Схема:** глобальный `PRAGMA user_version=64` без изменений; аддитивная
  `SHOP_SCHEMA_VERSION=56` (P0AB: `shop_runtime_cursors` + индекс
  `idx_shop_orders_status_order`), `ensure_schema` идемпотентен; повторный
  `initialize` и upgrade-тест F01 проходят, старые данные/активный голос
  сохраняются. Новых глобальных миграций/DDL сверх P0AB нет.
- **Тесты:** усиления/обновления из утверждённых веток сохранены как есть
  (`test_shop_durable.py`, `test_direct_chat.py`, `test_rlr_no_second_author.py`,
  `test_exp_e_trunc_lag_amendment.py`); ослаблений нет. Новые регресс-файлы
  P0AB/P0C/P0D/P0E включены целиком.
