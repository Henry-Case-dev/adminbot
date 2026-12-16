# MODERATION-AUTHORITY-PRIORITY-01 — приоритет авторизованных обязательств над ручными изменениями администраторов

Источник: `plans/owner_inputs/2026-12-16-moderation-authority-priority.md` (16.12.2026), поверх production 2.58.359.

## Что реализовано

- Настройка `shop.moderation.authority_priority` — «Приоритет над администраторами» с описанием «Восстанавливать действующие ограничения, если администратор изменил или снял их вручную.»; default **ON**; глобальное значение через штатный hot settings (`bot_settings`), переопределение чата через `chat_params.overrides`; отдельная owner-only ACL-матрица, как у `allow_admin_moderation`, без смешивания двух настроек.
- Веб-админка, раздел «Полномочия» рядом с «Разрешить модерацию администраторов»: чекбокс, пояснение, различение общей/чатовой настройки и наследования, «Вернуть общую настройку» для удаления чатового override. Сохранение только этого переключателя отправляет минимальное тело запроса и не фиксирует цены/доступность.
- ON: ручное изменение/снятие бана, мута, запрета медиа или смена срока администратором Telegram не отменяет активное авторизованное обязательство. Через существующие `ChatMemberUpdated` → `observe_external_admin_change` → `trigger_deferred_for_target`/`DirectiveRunner` восстанавливается точный эффект и исходный срок (без продления сверх авторизованного); новые заказы, голосования, оплата, LLM, guards и планировщик не создаются. Дополнительные ограничения администраторов сохраняются (более сильный мут/бан не перезаписывается). Собственные события бота игнорируются. `target_not_member`/отсутствие цели сохраняют обязательство, `Retry-After` уважается записью `next_due_at` и пропуском ранних reconciliation/trigger, потеря прав бота не уничтожает обязательство.
- OFF: ручное изменение принимается; при фактическом изменении ограничения соответствующее обязательство штатно отменяется (`external_admin_lift`/`external_admin_change`) с реальным инициатором в аудите, активные услуги/история согласуются; последующие reconciliation/возврат не восстанавливают снятое.
- Reconciliation: при старте (существующий tick) и после включения настройки в веб-админке; при выключении не запускает восстановление поверх принятого администратором состояния. Для ранее применённого бесконечного/конечного бана при отсутствии цели выполняется одна попытка через обычный runner на ревизию директивы (без повторного спама), возврат участника восстанавливает ограничение.
- Схема БД, промпты, Personality Core, авторские реплики Law 14 не менялись; версия `2.58.360`.

## Исправления после независимого ревью (f02c90f25)

- OFF-приоритет теперь соблюдается и в `reconcile_deferred_obligations`: для присутствующей цели уже применённое обязательство при несоответствии live-состоянию принимается и штатно закрывается (`external_admin_change`) без восстановления, в том числе при глобальной сверке с чатовым override OFF; никогда не применённое отложенное обязательство при возврате цели по-прежнему исполняется.
- Ранее созданные legacy-обязательства (`moderation_indefinite`/`moderation_renewal`) с отсутствующей целью-баном при включённом приоритете мигрируют в канонический guard и восстанавливаются через существующий runner; набор applied-guard причин дополнен `legacy_join_guard`/`periodic_occurrence_guard`.
- OFF-ветка live-события сверяет фактическое состояние Telegram: устаревшее/переставленное событие при живом соответствии обязательству не отменяет его; при недоступности чтения состояния обязательство сохраняется.
- `authority_priority_reset` обрабатывается до reset-ветки цен и отклоняет совмещённые `mode=inherit`/`reset=true`, исключая случайное удаление цен модерации.
- Тесты дополнены проверками OFF+reconciliation/startup, OFF+global reconcile с chat override, stale live event, legacy absent ban migration/restore и reset ambiguity. Отрисованный отчёт привязан к коду кандидата `f02c90f254bdc6f428f617db33fbf4217c6ff3a9`.

## Проверки

- Python focused suite: **301 passed**
  `tests/test_moderation_authority_priority_01.py`, `test_p0_moderation_reentry_join_01.py`, `test_systemic_moderation_membership_01.py`, `test_moderation_admin_rights_01.py`, `test_moderation_342_regressions.py`, `test_moderation_pricing_arch_01.py`, `test_shop_web.py`, `test_shop_admin_inheritance_reset.py`, `test_p0_moderation_durable_hotfix_01.py`, `test_shop_universal_scope_01.py`.
- JS: `node --check web/app.js`; `node tests/js/shop_chat_config_web_test.js` → `SHOP-CHAT-CONFIG-WEB-OK`.
- Отрисованная веб-админка: `evidence/moderation-authority-priority-01/visual_verify.py` — реальные `web/index.html`/`web/app.js`, 5 вьюпортов (desktop 1440, narrow 1024, mobile 390, mobile 320, landscape 844), сценарии: chat inherited ON → toggle OFF → save (минимальное тело) → reopen OFF → reset → reopen inherited ON → global OFF → reopen global OFF → chat inherits global OFF → disabled state для неуполномоченного администратора; **0 failures**, 0 ошибок консоли; скриншоты в `shots/`, отчёт `visual_report.json`.
- Серверная персистентность/ACL/API проверены реальным FastAPI app тестом `test_admin_web_priority_setting_global_chat_payload_save_reset` и unit-тестами write-plan/ACL: default ON, global OFF, chat override ON/OFF, reset chat only, global reset 422, независимость от `allow_admin_moderation`.
- Симулятор/виртуальный Telegram (настоящие Dispatcher, handler, obligation runner, SQLite-хранилища): бан/мут/медиа/сокращение и продление срока, дополнительное ограничение администратора, потеря прав бота, Retry-After, рестарт/reconcile пропущенного разбана и снятия мута, штатный разбан голосованием, отмена через управление услугами, отсутствие новых заказов/голосований/оплаты и циклов собственных событий.

## Границы

- Реальный Telegram-чат «Тестовая» с несколькими авторизованными аккаунтами остаётся ограничен доступными тестовыми идентичностями (как зафиксировано ранее); дополнительных live-действий в production-ограничениях не проводилось.
- Проверка фактического production-состояния существующих обязательств (@ghostsofm3) выполняется read-only после controlled deploy; механизм не содержит захардкоженных username/user_id/chat_id/order_id.
- `tools/gen_param_registry_round1025.py --check` сообщает о ранее существовавшем расхождении TSV/screen-map (59 старых параметров без места); новые файлы каталога параметров не менялись.
