# P0-MODERATION-DURABLE-ENFORCEMENT-01 — Systemic moderation/membership audit

## Назначение

Системный аудит и фактические исправления всех применимых путей модерации,
ограничений, управляемых директив и обязательств по директиве владельца
`plans/owner_inputs/2026-12-16-systemic-moderation-membership-independence.md`.

Кандидат: ветка `fix/20261216-systemic-moderation-membership`, база
`b7af15f4d` (combined product `05ddaf5ea` + полный LP/P0 moderation hotfix).
Production/deploy/workflow DB не изменялись. Схема, версия и промпты
сохранены: `APP_VERSION 2.58.354`, global `user_version 65`, shop schema 56,
shop votes schema 55, prompt seals и Law 14 не затронуты.

## Что изменилось

- Выход/возврат цели больше не трактуется как `observed_external_replacement`
  и не отменяет действующее обязательство/журнал эффекта.
- Все ограничения `ban`/`mute`/`media_restrict` получают единый durable join
  guard (`action_directives` kind `moderation_deferred`), включая применённые к
  присутствующему участнику; legacy `moderation_indefinite`/`moderation_renewal`
  переводятся на него при возврате.
- Разбан/размут/media_allow отсутствующей цели с активным обязательством
  проходят авторизацию, подтверждение отсутствия native-ограничения,
  отменяют обязательство и не восстанавливают старое ограничение.
- Опубликование одобренного заказа не отменяется уходом цели между оплатой и
  публикацией; kick отсутствующей цели остаётся одноразовым и не становится
  отложенным баном.
- Long-finite renewal при отсутствии цели пропускает окно без потери
  оставшегося срока; guard восстанавливает исходное окно при возвращении.
- Periodic moderation: authority привязан к окну одного occurrence (устранён
  ошибочный `effect_authority_duration_exceeded`), отсутствие цели не валит
  recurring-обязательство, каждый успешный occurrence получает guard на своё
  окно.
- Восстановление guard больше не отменяет сам guard; более новое отложенное
  обязательство отменяет устаревшие same-target/same-capability обязанности и
  mute при доминировании ban.
- Зафиксированное право голосования приведено к frozen policy: durable join
  events после `opens_at` исключают бюллетень (возврат после выхода тоже),
  оставшееся в чате голосование и нативное количество не смешиваются.
- Канонические факты состояния (`obligations_admin`, `current_state`) показывают
  отложенное обязательство, его срок/бессрочность и цель без технического
  `moderation_deferred` вместо участника.
- Временная потеря прав бота не уничтожает guard; постоянные запреты
  (protected/self/bot/chat) завершаются честным отказом.

## Совместимость с параллельной веткой combined

В combined-ветке `release/2.58.354-lp` отдельно исправляется M-01
(`restored_deferred` stale public result edit). В этой ветке путь
редактирования старого публичного результата не менялся, чтобы не создавать
конфликт при последующем merge; системные изменения не затрагивают M-01 и
совместимы с ним.

## Проверки

См. `TESTS.md`, `MATRIX.md`, `checks/`. Итог: focused 22 passed; focused+hotfix
90 passed; moderation suite 684 passed; vote suite 340 passed; contracts 146
passed; current_state 33 passed; handlers 9 passed; два известных UI-теста
(`test_moderation_interaction_live_01::test_bot_mention...` и
`test_moderation_interaction_live_220::test_real_dispatcher...`) падают так же
на базе `b7af15f4d` (см. `checks/pre_existing_*_base.txt`).

## Ограничения / незакрытые пункты

- M-01 stale public-result edit намеренно оставлен parallel combined branch.
- Если и уход, и возврат цели произошли целиком во время простоя бота и событие
  членства нигде не сохранилось, Telegram не предоставляет историю вступлений;
  для применённого mute/media_restrict guard не перезаписывает возможный
  внешний разбан без доказательства возврата (ban guard проверяется
  консервативно). Для отложенных (ещё не применённых) обязательств и при
  сохранённом событии ухода восстановление выполняется.
- Intake по-прежнему не продаёт новую forward-модерацию уже отсутствующего
  участника (существующий контракт); уход после оплаты/голосования и все
  действующие обязательства полностью поддерживаются.
