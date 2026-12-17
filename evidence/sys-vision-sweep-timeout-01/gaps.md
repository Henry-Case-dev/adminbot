# Gaps / non-claims

- Production deploy/restart и live-проверка на VPS не выполнялись (Builder
  candidate; deploy/version/workflow/AGENTS вне поручения).
- Production-таймауты вызваны также внешней блокировкой SQLite (смежная §1,
  `shop_votes` отдельное соединение / долгие writer'ы): этот кандидат не
  устраняет чужую блокировку и не меняет §1. Под сохраняющейся внешней
  блокировкой стадии `expire_deferred`/`resume_intents`/`expire_intents`/
  `media_reconcile` всё ещё могут упираться во внешний 30s `wait_for`, а
  `recover_stale` теперь корректно завершается partial и продолжает прогресс.
- Single-flight sweep — in-process; для нескольких процессов/экземпляров
  защита от дублей обеспечивается CAS по `fencing_token`/статусу на строках,
  но конкурентное сканирование разными процессами не сериализуется
  (production — один процесс `bot.py`; отдельную durable lease-таблицу не
  вводили, чтобы не создавать новую очередь/lease-систему).
- Populated-тест проверяет populated очередь Vision + фоновую запись в ту же
  БД; полный одновременный прогон всех подсистем (магазин/память/поручения/
  реальный Telegram) не запускался; существующий
  `test_virtual_telegram_sim_populated.py` прогнан без изменений.
- Реальный timeout не увеличивался (`VISION_SWEEP_STAGE_TIMEOUT_SECONDS`
  остался 30.0); внутренний бюджет — производная меньше него.
- Обнаруженные при расширенном прогоне pre-existing падения в
  `test_mca01...` (BOM в `services/image_credits.py`), `test_mca19_block_e`
  (routes fixture baseline) и `test_mca19_block_f` (EXPECTED_REGISTRY_SIZE)
  относятся к незатронутым файлам и не исправлялись в рамках этой задачи.
