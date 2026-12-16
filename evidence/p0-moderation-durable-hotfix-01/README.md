# P0-MODERATION-DURABLE-HOTFIX-01

## Назначение

Срочный hotfix на production-базе `2.58.352` (`a061aacd43d5726a987227deaac1dbf884663ced`) для двух классов дефектов:

1. уже одобренная модерация отсутствующего участника больше не превращается в терминальный `failed`/отмену заказа/refund;
2. существующий ошибочно завершённый (failed/cancelled) заказ можно штатно, аудируемо и идемпотентно восстановить без нового заказа, голосования, списания или поддельных бюллетеней.

В тот же hotfix перенесены self-close/outcome исправления combined-кандидата `2.58.353` (`2da21ea8e4c5c1171c3223e174e96340d8fbce1a`), чтобы публичный результат и терминальное состояние не расходились.

## Границы

- Product/evidence-only работа; production deploy, workflow DB и очередь не изменялись.
- Конкретные production chat/user/order IDs в код, промпты и миграции не добавлены. Восстановление вызывается CLI с идентификатором существующего заказа на момент исполнения.
- Схема не меняется: глобальный `PRAGMA user_version` 64, shop schema 56.
- Prompt seals `intent-10/edit-06` и `FACTORY_SET_SHA256_12 487057e586e7` не менялись.
- Law 14 / авторские реплики не затронуты.

## Основные решения

- Подтверждение требует фактического Telegram `getChatMember`, а не HTTP 200 или локального флага. Это общая граница исполнения для present/absent, бессрочных и временных банов, мутов, медиаограничений и обратных действий (`unban`/`unmute`/`media_allow`/`kick`). Бессрочный бан принимается только при `ChatMemberBanned`/`kicked` с `until_date` 0/отсутствующим; временное ограничение сверяется по фактическому `until_date`; неподтверждённое/временное состояние сохраняет durable obligation/повтор, а не applied.
- Для отсутствующего участника после подтверждённого эффекта сохраняется активный join guard: если Telegram фактически сделал только kick, при возвращении guard повторно применит и проверит постоянный бан; авторизованный unban/отмена/истечение срока инвалидируют обязанность. Guard не вызывает LLM.
- Durable deferred obligation использует существующие `action_directives` + `obligation_effects` + `DirectiveRunner`; второй планировщик отсутствует.
- Restoration API: `services.moderation_restoration.restore_approved_moderation_order(...)`; CLI: `python scripts/restore_moderation_order.py --order-id <existing_order_id>`.
- `--dry-run` использует реальный read-only `getChatMember` (нужен токен) и строго read-only SQLite (`mode=ro&immutable=1`): без DDL, WAL/сайдкаров, seed INSERT, commit, сообщений и изменений заказа/голосования/событий/эффектов. Store-конструкторы для dry-run не вызывают `ensure_schema`.
- Восстановление допускает active-грант с уже израсходованным usage (production-факт), но истинный `consumed`-грант отклоняется **до** любой мутации, чтобы не оставить заказ/голосование в `EXECUTING`. Новый заказ/голосование/списание не создаются.
- Kick подтверждается фактическим отсутствием участника (`not banned and not member/restricted`), а не HTTP 200; no-op kick не помечает голосование исполненным. Moderation join router зарегистрирован раньше presence/greeting и всегда возвращает `UNHANDLED`, поэтому presence-user join не проглатывается.
- Deferred-подтверждение хранится в `contextvars.ContextVar`. Длинный finite-срок строится от исходного `logical_start`; guard не выполняет окно, которым уже владеет активная renewal-директива, renewal идемпотентно завершает уже покрытое окно без второго native-вызова, а каждое окно даёт одно событие `deferred_applied` (проверено интеграционно, включая `first_end+epsilon` до и после renewal).
- Присутствие Slava больше не перехватывает join раньше moderation guard: moderation join router зарегистрирован первым и всегда возвращает `UNHANDLED`; dispatcher-level тест подтверждает немедленный guard trigger для настроенного presence-user.
- Finite restoration использует исходный approved end (`effect_until`/`baseline`/исходное время), а не `moment + duration`; уже применённое ограничение распознаётся без продления срока. Guard сохраняет исходный `logical_start` и создаёт renewal для оставшихся sub-interval.
- Метаданные каталога приведены к `2.58.353`. Объединённый Living Personality кандидат сохраняет собственную нумерацию `2.58.353`; при интеграции требуется отдельный bump до `2.58.354` и переэмиссия каталога. 9 известных расхождений `test_round1025_f8_registry.py` воспроизводятся уже на базе `a061aacd` и не относятся к этому хотфиксу.

## Проверки после повторного ревью

- `458 passed` — объединённый targeted-набор: durable hotfix, self-close/outcome, P0AB recovery, production fix, effects, adaptive lifecycle, vote simulation, intent, unban, media scope, managed directives.
- `tests/version_contract.py` — PASS (`VERSION_CONTRACT_OK`).
- `test_round1025_f8_registry.py` — 9 pre-existing failures воспроизводятся на базе `a061aacd` (каталог/маршрутный контракт combined-кандидата); к изменённым контрактам хотфикса не относятся.
- `scripts/restore_moderation_order.py --help` — exit 0.
- `compileall` изменённых модулей — exit 0.
- Известный несвязанный UI-тест `test_moderation_interaction_live_01.py::test_bot_mention_with_reply_target_uses_named_participant` остаётся вне затронутого контура.

Дополнительно после второго ре-ревью:
- `tests/test_p0_moderation_durable_hotfix_01.py` — 31 focused tests, включая CLI dry-run без изменений файлов/сайдкаров (deferred/applied/present need-apply), no-op kick, true consumed grant rejection, original finite end, bounded long finite, integrated long-finite deferred with real `DirectiveRunner` renewal execution, production-shaped long finite restoration + guard/join, task-local context.
- Полный targeted-набор — `458 passed`.
