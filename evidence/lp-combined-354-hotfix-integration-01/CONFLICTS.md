# CONFLICTS — merging hotfix product 3962dfa1b into combined 2.58.354

Base merge parent: `b298047d296e0b82c4c42266c4f85e1f3895f298`
(`release/2.58.354-lp`, combined candidate с LP и self-close/outcome
`2da21ea8e`). Second parent: `3962dfa1ba30b7f75a9b93f2bcf5f8c18c6123e3`
(product production hotfix; ветка tip `f2d4de00c` — evidence/REVIEW).
Автоматически слиты без конфликтов: `bot.py` (join router модерации раньше
presence + `chat_join_request` в allowed_updates при сохранённом combined
`DurableUpdateDispatcher`), `services/database.py` (`mode=ro&immutable=1` и
combined v65), `services/managed_directives.py` (deferred step,
`finalize_directive`, refresh order authority в renewal, существующий
renewal), новые файлы `handlers/moderation_join.py`,
`scripts/restore_moderation_order.py`, `services/moderation_deferred.py`,
`services/moderation_restoration.py`, а также
`services/moderation_interaction.py`, `services/shop_moderation_intent.py`,
`services/shop_orders.py`, `tests/support/vote_simulation.py` и
moderation-тесты.

## Конфликты и разрешения

1. `config/settings.py` — обе ветки меняли `APP_VERSION`/комментарий.
   Установлено **2.58.354**; новый комментарий описывает combined LP +
   интегрированный moderation hotfix и сохраняет исторический Prior 2.58.353
   deployed hotfix, 2.58.352 и 2.58.351. BOM/CRLF сохранены (одинарный BOM).
2. `plans/docs/param-registry-round1025.meta.md` — конфликт APP_VERSION/HEAD.
   `APP_VERSION 2.58.354`; сохранён combined provenance HEAD short
   `fb6b47c0c` (переэмиссия каталога не менялась; счётчики 703/411/302).
3. `README.md` — совмещены hotfix-описание отложенной модерации и combined
   описание checkout/активных услуг; текущая версия в двух местах — 2.58.354.
4. `CHANGELOG.md` — обе ветки добавляли запись 2.58.353. Создана запись
   **2.58.354** из combined LP-содержания с интегрированным moderation hotfix
   (включая truthful deferred-сообщения, read-only restoration, universal
   confirmation, self-close без дублирования); deployed 2.58.353 hotfix
   сохранён отдельной записью; 2.58.352/2.58.351 сохранены из combined
   истории с корректной fail-closed формулировкой.
5. `handlers/shop_votes.py` — hotfix-сторона содержала vote update gate, но
   не имела combined off-loop изменений. Оставлена combined версия
   (`event_update` + `update_gate.confirm`, извлечение `native_options`,
   off-loop `run_async`/`asyncio.to_thread`); семантика update gate
   эквивалентна hotfix, потерь нет.
6. `services/shop_store.py` — объединены hotfix `read_only: bool = False`
   (URI `mode=ro&immutable=1`, `query_only=ON`, без `ensure_schema`/WAL) и
   combined `_path`, `_write_gate.sync_write_guard`, off-loop `run_async`/
   `reconcile_refunds_async`.
7. `services/shop_votes.py` — объединены hotfix read-only ветка/пропуск
   `ensure_schema` и dedicated read connection с combined sqlite write gate
   и off-loop/durable spool/update gate изменениями; `read_only` не создаёт
   WAL/сайдкары и не открывает второй read connection.
8. `services/shop_vote_lifecycle.py` — четыре конфликта в `await
   self._store_write(...)` vs прямой sync-вызов hotfix-стороны: сохранены
   combined off-loop вызовы и уже принятые self-close/outcome (`2da21ea8e`)
   изменения. Уникальные hotfix-изменения модерации (allow_absent,
   confirm_applied, deferred/guard, reconcile_deferred_obligations,
   `_finish_moderation_deferred`, активный просмотр deferred directive,
   каноническая `vote:<id>` authority) применены; записи в новом
   `_finish_moderation_deferred` переведены на combined `_store_write`.
   Двойной self-close port не дублирован: hotfix переносил тот же источник
   `2da21ea8e`, принятый в combined.
9. `tests/test_shop_vote_lifecycle_adaptive.py` — сохранены combined
   проверки; тест `test_v60_target_left_before_execution_refunds` заменён на
   `..._defers_without_refund` по новому контракту отсутствующей цели
   (`VOTE_EXECUTED`, `effect_state=deferred`, deferred directive, delivered
   заказ, без outbox/refund).
10. `tests/test_p0_vote_selfclose_outcome_fix_01.py` — принято hotfix-
    уточнение: постоянный отказ исполнения моделируется
    `bot_can_restrict=False` (`target:bot_cannot_restrict`); `left` теперь
    покрыт deferred-контрактом модерации, а не terminal failure.
11. `tests/test_p0_vote_integrity_audit_01.py` — оставлен combined звуковой
    fail-closed docstring (код и проверки совпадают с hotfix-эквивалентом).
12. `tests/test_evol018_prompt_audit.py`, `docs/prompt-versioning-contract.md`
    — пин числа файлов 402→405 из-за 3 новых non-prompt модулей hotfix;
    кандидаты/закрытые/allowlist/fingerprint не менялись.
