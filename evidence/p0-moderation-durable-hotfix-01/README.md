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

- Подтверждение бана требует фактического Telegram `ChatMemberBanned`/`kicked` с бессрочным ограничением (`until_date` 0/отсутствует), а не HTTP 200 или локального флага. Если состояние не доказано, сохраняется durable authorized obligation, а не заявляется исполненный бан.
- Для отсутствующего участника после подтверждённого эффекта сохраняется активный join guard: если Telegram фактически сделал только kick, при возвращении guard повторно применит и проверит постоянный бан; авторизованный unban/отмена/истечение срока инвалидируют обязанность. Guard не вызывает LLM.
- Durable deferred obligation использует существующие `action_directives` + `obligation_effects` + `DirectiveRunner`; второй планировщик отсутствует.
- Restoration API: `services.moderation_restoration.restore_approved_moderation_order(...)`; CLI: `python scripts/restore_moderation_order.py --order-id <existing_order_id>`.
