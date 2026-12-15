# Deployment gate — 2.58.351 / P0 (production)

**Источник:** owner P0 directive
`plans/owner_inputs/2026-12-16-p0-production-recovery-durable-moderation.md`
§3.4, §8 F01, §9–10. **Этот Builder-задачей production не изменялся** —
чек-лист обязателен для авторизованного DevOps/Reviewer/Orchestrator деплоя.

**Контекст:** production 2.58.350 (`960994a0fb644d9ddc4b6ac8933ccc6e446f7f2d`
по P0E/P0A recon; сверить фактический deployed SHA перед началом). В production
может идти голосование за бессрочный бан — его нельзя сбрасывать, отменять,
пересоздавать, продлевать, сокращать, менять правила задним числом или
подменять результат; не изменять реальные голоса, заказчика, адресата, срок,
оплату/привилегию владельца и message ID.

## 1. Preflight и backup (до рестарта/изменений схемы)

- [ ] Подтвердить deployed SHA/version/branch/checkout clean и схему:
  глобальный `PRAGMA user_version == 64`, shop schema `55` до деплоя.
- [ ] Снять read-only preflight активного голосования и всех активных/ожидающих
  заказов/поручений/ограничений: order/vote/job IDs, chat/requester/target ID,
  тип действия и бессрочность, authorization/payment state, цена/привилегия,
  reservation/idempotency keys, фактический состав/подсчёт голосов, eligibility
  snapshot, абсолютный deadline, lifecycle/result/effect state, message ID,
  pinned state, attempts/lease/next retry, доступность worker/last tick, время
  БД/сервера. Сохранить защищённый снимок без токенов/секретов/лишних ПД.
  Ориентир/утверждённый снимок: `evidence/p0a-vote-preflight-2026-12-16/`
  (`production-snapshot.json/.md`, `backup.md`, `restore-verification.md`);
  перед фактическим деплоем обновить снимок на текущий момент.
- [ ] Проверить свободное место; сделать свежий консистентный backup SQLite
  штатным механизмом (online backup API / `VACUUM INTO`, с учётом WAL — не
  копировать открытый файл без WAL) в канонический backup-каталог; сохранить
  хеш/размер; проверить `PRAGMA integrity_check`/`quick_check` и восстановление
  в отдельном окружении. Не удалять действующие backups/данные. Backup — только
  страховка, **не повод откатывать пользовательские голоса**.
- [ ] Проверить, что backup-файл P0A (`backup-checksum.txt`) актуален/читается на
  production-хосте; в контейнере он недоступен (см. `GAPS.md`).
- [ ] Если активное голосование уже завершилось к моменту работ — не
  воскрешать его; сохранить снимок сохранённого исхода/эффекта/уведомлений и
  проверять фактическое завершение.

## 2. Остановка/квайес и деплой точного reviewed ref

- [ ] **CLEAN STOP / quiesce:** остановить старые worker/polling/outbox/
  планировщики так, чтобы **старый и новый worker не исполняли эффекты
  конкурентно**. Убедиться, что старый процесс завершён (`systemctl stop`,
  MainPID/дочерние процессы), writers не активны; WAL/SHM сохранены.
- [ ] Развернуть точный reviewed product commit
  `ca37352bbc0eaa524cf2e2b84a08b21f285a47c7` (tree
  `997dc3c0f8d785e1af6c99c42b93a512d384822c`) либо финальный release-ref,
  отличающийся только `evidence/**` (продуктовый tree тот же). Проверить
  `APP_VERSION == "2.58.351"`, checkout clean, `.deploy/release.json`
  соответствует deployed SHA/tree и previous version `2.58.350`.
- [ ] Запустить штатный `systemctl restart admin_bot` в существующем release
  workflow; не использовать старый VPS и не менять deployment hosts/config.

## 3. Ожидаемая схема/миграция

- [ ] Глобальный `PRAGMA user_version` **остаётся 64** — нового глобального
  migration step нет.
- [ ] Аддитивная shop schema **55 → 56** создаётся идемпотентным
  `ensure_schema` при открытии store: таблица `shop_runtime_cursors` и индекс
  `idx_shop_orders_status_order` (`CREATE TABLE/INDEX IF NOT EXISTS`), без
  изменения/удаления существующих строк. Повторный initialize безопасен.
- [ ] После старта проверить фактическую shop schema `56`, наличие таблицы/
  индекса, `PRAGMA quick_check(1) == ok`, сохранность строк заказов/голосов/
  обязательств/резервов/платежей.
- [ ] Новых DDL сверх этой аддитивной пары нет; `services/database.py` не
  менялся.

## 4. Post-deploy проверка активного голосования и продукта

- [ ] Health/identity: `systemctl is-active admin_bot`, MainPID/NRestarts,
  `https://.../healthz` → 200 и `version == "2.58.351"`; `/api/health` → ok;
  Web/Mini App и shop API доступны; журнал без startup-ошибок.
- [ ] **F01 active vote preservation:** сверить с preflight snapshot —
  order_id, vote/job ID, chat_id, requester/target, абсолютный deadline,
  тип/бессрочность, состав и подсчёт голосов (учитывая только естественные
  новые голоса), result/effect ledger, message_id, pinned state, доступность
  callback/кнопок. Ни один принятый голос не потерян, deadline не сдвинут,
  голосование не пересоздано/не переоткрыто, дублей нет.
  Изолированные F01-тесты: `test_f01_redeploy_with_active_vote_preserves_accepted_state`,
  `test_f01_additive_schema_upgrade_preserves_active_vote_and_ids` (2 passed,
  `checks/p0ab-f01-schema.txt`). Missing ballots до фикса не восстанавливать
  из кода; не менять реальные голоса.
- [ ] Если голосование завершилось во время/после работ: проверить фактический
  сохранённый итог (`За > Против`, без скрытого кворума), применение эффекта
  в Telegram, отсутствие ложного success, независимо восстановленные
  unpin/edit/уведомление, отсутствие повторного платежа/списания.
- [ ] Проверить активные/ожидающие бессрочные и срочные поручения/ограничения,
  заказы, возвраты/attention, очередь задач — перенесены без потерь/сброса.
- [ ] Проверить `/api/status`/health: состояние провайдеров и маршрутов, circuit/
  probe, отсутствие unhealthy из-за embedding-only fallback.

## 5. Zero APINet chat + provider recovery

- [ ] После деплоя и после открытия/опроса `/api/status` проверить логи:
  **ноль** обращений к APINet `/v1/chat/completions` (включая semantic batch,
  summary, status/health chat probes и legacy/fallback paths); APINet
  используется только для embeddings. Искать по журналу за период после
  рестарта (без вывода секретов/содержимого переписок).
- [ ] Проверить классификацию ошибок в логах: 402/`insufficient_balance`,
  403/`insufficient_user_quota` (quota, не auth), реальный auth failure,
  429 с Retry-After, временная сеть/5xx; наличие role/provider/model/error
  category/circuit/retry state/fallback selection/correlation без спама.
- [ ] Проверить отсутствие retry storm и автоматическое контролируемое
  восстановление NanoGPT/фоновых ролей/embeddings; модерация/голосование не
  зависят от LLM/embeddings. APINet пополнение не требуется для chat/moderation.
- [ ] Проверить, что fresh/history метрики опыта раздельны (fresh lag не
  показывает исторический backlog), vision 429 не помечает модель incapable
  и не подменяет анализ изображения текстом.

## 6. Rollback / forward-fix (без отката БД поверх голосов)

- [ ] **Никогда не восстанавливать старый backup поверх уже принятых голосов/
  заказов/платежей.** При сбое — forward-fix или согласованное безопасное
  восстановление с сохранением пользовательских данных.
- [ ] Code-only rollback кандидат: deployed 2.58.350
  `960994a0fb644d9ddc4b6ac8933ccc6e446f7f2d` **после CLEAN STOP/quiesce**.
  Он schema-safe: старый код не читает аддитивные `shop_runtime_cursors` и
  индекс, данные/голоса/заказы сохраняются. Не смешивать старый и новый
  workers; down-migration не нужна.
- [ ] При откате/forward-fix сохранить DB/WAL/SHM, активные обязательства,
  голоса, ledger; не удалять/не пересоздавать БД; после стабилизации
  повторить post-deploy проверки и зафиксировать фактические SHA/результаты.

## 7. Live vote outcome follow-up и эксплуатационная гигиена

- [ ] Если deadline текущего голосования ещё не наступил — **не выставлять
  PASS по исходу заранее**. Оставить durable follow-up/наблюдение в штатном
  harness/очереди; после наступления deadline проверить ledger (tally,
  terminal result, effect applied/reconciled, refund/attention при отказе),
  Telegram-состояние целевого участника, unpin/cleanup и доставку уведомления;
  оформить отдельный outcome-evidence. Не назначать `WAITING_EXTERNAL` всему
  P0 и не останавливать независимую работу.
- [ ] Выполнить `python manage.py disk audit` и `python manage.py disk cleanup --apply`;
  проверить свободное место, backup pool keep=2, отсутствие лишних полных копий
  БД, WAL/SHM; не удалять пользовательскую историю/уникальное evidence.
- [ ] Зафиксировать фактические deployed SHA до/после, время, схему, ID голоса
  (без лишних ПД), результат проверок, ошибки/ограничения; обновить evidence и
  отчёт владельцу по §10 директивы.
