# Owner input — P0 EMBED-503-FAILOVER POSTDEPLOY CORRECTIVE (22.11.2026)

Provenance: verbatim owner message in the root chat, 2026-11-22. Narrow follow-up to the delivered P0; does not reopen the whole P0, does not duplicate E-TRUNC/E-LAG.

---

**P0 EMBED-503-FAILOVER — POSTDEPLOY CORRECTIVE**

После VERIFIED и деплоя 2.58.230 в production продолжаются ошибки, которые требуют повторной проверки фактической работы failover.

Новые логи за 21.11.2026, 20:34–20:48 UTC:
- массовые `embed transport error | alias=primary | provider=apinet.cloud`;
- `EmbeddingRetriesExhausted (budget=4)`;
- `graph backfill: embed failed — deferred`;
- сохранение новых фактов без векторов и деградация retrieval.

Это происходит уже после заявленного прекращения обращений к apinet в 18:41:47 UTC.

**Не открывать заново весь завершённый P0. Провести короткий адресный postdeploy-разбор:**

1. Сверить реальный deployed SHA, MainPID, время запуска и работающие процессы. Установить, каким кодом созданы новые ошибки. Не считать старые логи новыми и наоборот.

2. Для нескольких фактически отказавших embedding-операций восстановить последовательность попыток: primary → fallback_1 → fallback_2, состояние каждой ноги, quota group, cooldown и конечный результат. Без логирования ключей.

3. Проверить `_mark_transport_failure()`: ветка `if not next_available and not excluded: return False` может оставлять неисправный primary без cooldown, если другие credentials временно непригодны. Проверить на реальном сценарии и исправить, если подтверждается. Не допускать постоянного повторения 503 между логическими операциями.

4. Установить, почему Google fallback, ранее подтвердивший HTTP 200 и совпадающий MSI, не обслужил конкретные операции, завершившиеся `EmbeddingRetriesExhausted`. Проверить effective hot-config, credential health, quota state, количество процессов и фактический runtime pool.

5. Не трогать уже исправленный MSI admission, не менять `gemini-embedding-001`, не перестраивать индексы и не создавать новый retry/circuit-breaker.

6. Провести production-проверку: primary 503 → фактический Google fallback → запись вектора → semantic KNN hit. Отдельно проверить, что backfill продолжает уменьшать backlog. Представить реальные before/after, а не результаты только на временной SQLite.

7. Если ошибка объясняется недоступностью всех резервных ног, зафиксировать конкретные причины. Система должна переходить в честный деградированный режим без бесконечного повторения запросов к отказавшему endpoint.

`E-TRUNC` и `E-LAG` уже добавлены к существующим задачам Experience. Не дублировать их и не задерживать этот corrective из-за них.

**Важно:** HTTP 503 у самого apinet допустимо оставить внешним ограничением. Но неработающий fallback, повторное исчерпание retry и отсутствие восстановления векторизации — не допустимо объявлять VERIFIED.

Минимальный фикс подтверждённого дефекта, независимое адресное ревью, production-smoke. Не создавать новый многодневный эпик, не прерывать независимые задачи очереди и не перекладывать QA на владельца.
