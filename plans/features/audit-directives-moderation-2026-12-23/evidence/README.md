# Аудит 2026-12-23: адресаты, поручения и совместная модерация (+ Action Router addendum)

## Кандидат
- База: `ef156bd5c`; ветка `feature/audit-shop-addressee-unmute-2026-12-23`.
- Addendum владельца: `plans/ADMINBOT-ACTION-ROUTER-ADDENDUM.md` (`296d4b65d`).
- Checkpoint: `a97383255`, CRLF fix `72013ac24`; combined round-1 fixes — `ec98b0a1c`; round-2 B2 — `14809fa67`; round-3 current-member gate — следующий коммит ветки.
- Деплой/версия/прод-записи не выполнялись.

## Реализовано по второму ТЗ и addendum
- §3 роли: автор события проверяется по дословному фрагменту/прямому `@username`/reply, а не по `ref`/порядку/`all`; получатель не наследует автора; компилятор получает текст, reply, тему, алиасы и полный справочник.
- §4 события: durable ingress-регистрация минимального факта до продвижения polling offset (`services/event_ingress.py`, middleware, gate), последующий упорядоченный разбор; адресный запрос всех активных event-директив без первой страницы; граница активации/срока по времени события; сохранение темы/времени/media_group; порядок pending по rowid, а не строковому ключу; альбомная дедупликация ответа; бессрочный `event` через схему/валидацию/создание/исполнение.
- §4.3 медиа: `deliver`/`send_media` сохраняют thread id, reply без запрещённого fallback, исходный файл/квитанции переживают ожидание; `render_chart` — новый типизированный свободный инструмент (PNG из числовых рядов, без художественной генерации), доступный через общий каталог.
- §5/§6 цены и сборка: ранний поиск уступает полной цели штатному Direct-планировщику при наличии runtime; закрытые действия идут через штатный checkout/голос; `shop_service_request` сохраняет продолжение составной цели (`services/action_continuations.py`) и возобновляет оставшиеся шаги после подтверждённого результата.
- §6.1/6.2 удаление: разные причины Telegram (`message_not_found`, `message_undeletable`, `message_invalid`, `message_too_old`, права/неизвестность), проверка возраста/темы до продажи и перед вызовом, общий координатор физического удаления `(chat_id,message_id)` для правил и разовых заявок, атомарный уникальный учёт `(rule_id,message_id)`, порядковый номер после атомарного увеличения, Retry-After без завершения серии, отмена до захвата, единый физический вызов при нескольких правилах.
- §7 модерация: `delete_new` сохраняет `indefinite`; правило переживает рестарт по `vote_id`; вход фиксирует один presence-факт на обязательство (без дублей в цикле); `restricted` без `is_member` и неизвестный статус не считаются подтверждённым отсутствием; кик пишет этап ban/unban и сверяет чужой бан; приоритет/ручное вмешательство сохранены.
- §8 учёт: правила удаления видны в существующем реестре обязательств (`obligations_admin`), с паузой/возобновлением/остановкой.
- Addendum: `TypedOutputs` адресует конкретный результат/набор/индекс/ref_id (перестановка не меняет результат); результаты `tool`/`moderation` доступны по `$ref`; общий каталог возможностей расширен `render_chart`; `linked_chat` добавлен в тот же канонический каталог/`ToolRouter`.
- **Round-1 B1/B2/B3 closure**: adjacent links now have runtime callers (`linked_chat`, foreign target fields on `send_message`/`send_media`/`shop_service_request`), central `ToolRouter` authorization, continuation revocation/resume checks and restart persistence; management API `/api/access/chat_links` + rendered access-hub UI show direction/scope/dependent tasks/revocation consequences and require both-side Telegram admins, with no auto-link. B2 active-obligation unban exception and B3 durable membership ingress effects are restored (details and test evidence in `plans/features/audit-shop-addressee-unmute-2026-12-23/evidence/README.md`). Universal real-path search→fetch→chart→delivery test and B1 real Direct/revoke test are in `tests/test_audit_combined_round1_fixes_2026_12_23.py`.

## Round-3 recheck
- B2 current-member incomplete-roster bypass fixed: active-obligation resolution is limited to historical/absent candidates; current members require a complete roster and never use the active-obligation exception. New regression test covers current member incomplete/complete with active ban/unmute, wrong/expired/no obligation. Re-run with UI and all old/combined suites: **357 passed**.

## Round-2 recheck
- B1/B3/chat-links UI/universal flows remained PASS in independent recheck; only B2 complete-roster bypass was fixed. `_materialize_target` now gates left/banned/absent candidates on the exact active obligation regardless of `identity_complete`; new parametrized tests cover complete/incomplete rosters, inactive/expired/wrong-capability/different-chat/no-obligation cases, active unban positive, and present member. Combined re-run: **352 passed**.

## Трассы (изолированно, без реальных чатов)
- «Фото на каждое 5-е сообщение Лехи»: после уточнения выбран один ID; в плане `event/every_n=5/indefinite=true`, `deliver.media` с `asset_id`; события 5 и 10 дают два pending-запуска; чужие/повторы/правки не увеличивают счётчик; рестарт сохраняет счётчик/файл.
- «Статьи → график»: ранний search-маршрут при активном Direct передаёт всю цель; числовые ряды → `render_chart` PNG-артефакт → `send_media`/`deliver.media` в тот же чат/тему; повторная доставка того же файла не вызывает генерацию; без цены `task`.
- Удаление: reply/ссылка/явный ID дают объект только при подтверждённом chat/message; до продажи отклоняются старые/чужие/неверные объекты; правило N=2 на 10,11,10,12 считает 3 уникальных и удаляет 11; два правила на 31 дают один вызов Telegram; 429 сохраняет серию и уважает `retry_after`; отмена до захвата даёт 0 вызовов.

## Проверки
- `tests/test_audit_directives_addendum_2026_12_23.py` — 18 passed (роли автора, бессрочный event, >200 директив, порядок, ingress, удаление/повтор/429/два правила/ошибки, presence once, TypedOutputs, chart, continuation, links).
- `tests/test_audit_addressee_unmute_shop_2026_12_23.py` — 32 passed.
- `tests/test_audit_combined_round1_fixes_2026_12_23.py` — 16 passed (B1/B2/B3/universal real-path closure; details above).
- `tests/test_chat_links_ui_e2e.py` — 4 passed; screenshots `evidence/shots/chat_links_ui_1280.png`, `chat_links_ui_390.png`.
- `test_systemic_moderation_membership_01.py::test_natural_unban_preview_for_absent_target_with_active_obligation` — passed.
- Целевой прогон: `test_moderation_production_fix.py`, `test_managed_directives.py`, `test_action_runtime_contract.py`, `test_action_runtime_e2e.py`, `test_shop_agentic_execution.py`, `test_shop_universal_media_events_01.py`, `test_shop_universal_params_01.py`, `test_shop_vote_lifecycle.py`, `test_shop_votes_handlers.py`, `test_shop_web.py`, `test_p0_prompts_core.py` — 484 passed (census tool count updated for declared `linked_chat`).
- Старые red-тесты синхронизированы там, где контракт изменён намеренно: 260 passed в `test_addressee_resolution.py`, `test_moderation_natural_target_resolution.py`, `test_shop_moderation_intent.py`, `test_shop_moderation_intake.py`, `test_shop_private_windows_2026_12_23.py`.

## Остаточные ограничения
- Живая проверка реального Telegram/Stars/платных генераций и реальной production-модели не выполнялась по условию; Universal-комбинация проверена интегрированно на реальном коде продукта с контролируемыми ответами модели и симулятором внешних search/fetch/Telegram границ.
- UI связей чатов проверен в реальном `web/index.html`/`web/app.js` через Playwright с route-стабами API (desktop 1280, mobile 390/320); живой TMA-клиент остаётся остаточным.
- Независимые старые baseline-сбои вне затронутых контрактов (например VMQ historical quota, JS providerGrouped template assertion) не заявляются исправленными.
