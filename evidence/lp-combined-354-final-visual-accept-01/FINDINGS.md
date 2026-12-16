# Findings — LP-COMBINED-354-FINAL-VISUAL-ACCEPT-01

Проверялся точный финальный продуктовый кандидат
**`c14067c2da9160f0bd863d94dc60af9224dfd406`**
(tree `ef4c8a4b7ec6fc8f0b12bf403d99151430e2762d`, версия `2.58.354`,
schema global v65 / shop 56, prompt fingerprint `1ade908a92cc`) на локальных
изолированных стендах (Web/MiniApp/admin stand + populated Telegram simulator +
существующий read-only `virtual_sim_viewer`). Внешние границы PostgreSQL/
Telegram/Stars/LLM/reader симулированы; это не официальный Telegram-клиент и не
production. Продуктовый/тестовый/версионный/workflow/production/AGENTS код не
изменялся; финального одобрения нет; задача в workflow не отмечалась.

## M-01 [ранее High; на c14067c2 ПОДТВЕРЖДЕНО ИСПРАВЛЕНО]

**Где:** Telegram, moderation durable hotfix — восстановление существующего
`failed`/`cancelled` одобренного заказа (`restore_approved_moderation_order`,
ветка `restored_deferred`) и последующее применение отложенной обязанности при
возвращении участника.

**Что было:** уже отправленное сообщение публичного результата с устаревшим
текстом `Голосование прошло. Действие ожидает применения.` оставалось
неизменным после `restored_deferred` и после join-applied бана.

**Что подтверждено на `c14067c2` (сценарий
`telegram-moderation-restore-deferred`, 11/11 PASS):**
1. После `restored_deferred` (цель отсутствует, Telegram отклоняет
   `BanChatMember` USER_NOT_PARTICIPANT) сообщение id `1003` **отредактировано
   на месте ровно один раз** на честный текст:
   `Голосование прошло: 2 за, 0 против. Участник сейчас отсутствует; действие
   применится сразу после его возвращения. ...`;
   `result.public_result.state="sent"`, `message_id=1003`,
   `presented_effect_state="deferred"`, `presented_effect_ref="deferred:<md1>"`.
   Проверки `stale_pending_result_not_left_waiting` PASS и
   `stale_pending_result_edited_in_place_to_deferred` PASS.
2. Отправлено ровно одно уточнение:
   `Уточнение по голосованию: решение о бане принято. Участник сейчас
   отсутствует, поэтому бан применится сразу после его возвращения.`
   (`exactly_one_truthful_deferred_clarification` PASS).
3. Повторный `restore_approved_moderation_order`: `already_restored`,
   `changed=False`, `deferred=True`; новых сообщений, уточнений или
   редактирований нет (`repeat_idempotent_one_clarification` PASS,
   `stale_edits=1`).
4. Возврат участника через реальный `handlers.moderation_join.on_chat_member`:
   бан применён один раз (`target.status="kicked"`, `banned` содержит один
   `user_id=5005`), голосование `state=executed`, `effect_state="applied"`,
   `deferred_applied_at` задан; **то же сообщение id `1003` отредактировано
   вторым редактированием** на
   `Голосование прошло: 2 за, 0 против. Действие выполнено. ...`
   (`presented_effect_state="applied"`, без `ожидает применения` и без
   `отсутствует`). Проверки `public_result_no_stale_waiting_after_join_executed`
   PASS и `join_edits_same_result_once_to_applied` PASS.
5. Повторный join и `recover_stale` не добавляют редактирований/сообщений/
   уточнений: `stale_edits=2`, сообщения `[1003, 1004]`,
   `clarifications=1`, события `public_result_edited=2`,
   `deferred_applied=1` (`duplicate_join_recovery_no_duplicate_edit_or_message`
   PASS). Уточнение/сообщения не дублируются.
6. `moderation-restore-applied` 13/13 PASS: для уже применённого бана то же
   устаревшее сообщение id `1003` редактируется на месте на `Действие
   выполнено`, отправляется ровно одно уточнение, повтор идемпотентен, второго
   бана/нового заказа нет.
7. `moderation-deferred` 16/16 PASS: первичное одобрение отсутствующей цели
   создаёт durable obligation, публичный результат честный, `/shop` и
   `sp:active` показывают активную услугу с привязанной кнопкой
   `Остановить: Модерация — бан — Лёха`; нажатие отменяет директиву, обновляет
   поверхность на месте на `Активных услуг пока нет.` и не создаёт дублей.

**Доказательства:** `json/telegram_shop_lifecycle.json` →
`captured_views["moderation-restore-deferred"]` (`restored_deferred`,
`repeat_restore`, `after_join`, `duplicate_join_recovery`),
`captured_views["moderation-restore-applied"]`,
`captured_views["moderation-deferred"]`; `checks/telegram-shop-lifecycle.txt`;
сырой прогон
`raw/telegram-sim-runs/vtsim-20261216T122150Z-lp-combined-tg-shop-moderation-restore-deferred-795476/`;
рендер `raw/render/vtsim-20261216T122150Z-lp-combined-tg-shop-moderation-restore-deferred-795476.html`;
скриншоты `png/telegram-moderation-restore-deferred-*`,
`png/pw-viewer-*restore-deferred*`, `png/bu-viewer-*restore-deferred*`.

## O-01 [Low, известный остаток Web; допускается как документированный; не исправлялся]

**Где:** Web/MiniApp/admin, `web` SPA, экран истории сна на 320×640, активная
вкладка «История» внутри горизонтально прокручиваемой
`.workspace-tabs--scroll`.

**Факт:** Playwright `dream.320x640.history.no_offscreen_controls` FAIL —
`[{'selector': 'button', 'text': 'История', 'left': 274, 'right': 362}]` при
ширине 320. Независимый Browser Use `bu.o01.320x640.residual_unchanged`
подтверждает ту же геометрию (`left=274`, `right=362`, `vw=320`,
`parentScrollable=True`, `docOverflow=0`, `overflowX=auto`). Это тот же
известный LOW-остаток из предыдущего F-01 recheck; не относится к Telegram
scope #2 и не исправлялся. Единственная упавшая проверка пакета. На остальных
размерах/действиях Web/MiniApp переполнений/обрезки/page/console errors нет.

## Подтверждённые области и отсутствие регрессий systemic merge

- **Web/MiniApp/admin:** shop active/T01 closes_at/checkout/status/timezone,
  image pack без промпта, purchases/history, ошибки/пустые/loading состояния;
  prompt library inherit/save/reload/F01 reload-save/409 operation_id_conflict
  (6/6 server probe, 270/270 all-27-key HTTP, UI 409 banner/draft/inline),
  PERMsoc «Славик: ответ «пошёл нахуй»»/поиск/empty, task-scope global/chat
  inherit-override-reset/critical locks/member 403/API 422, dream
  `gate_disabled`/`budget_skip` labels + memory diagnostics panel, combined
  seam; desktop/mobile 4 widths; Browser Use 241/241.
- **Telegram combined:** 230/230 populated-group (shop/checkout/participant/
  forum/late result/moderation media subset), 36/36 checkup/prompt inheritance,
  Law 14 67/67 authorial `CHAT_ERROR_PHRASES` fallback/equal choice/dedup;
  shop/active/T01/moderation lifecycle 392/392; viewer 25 runs Playwright
  796/796 + Browser Use 846/846, 0 page/console errors, 0 overflow/clipping
  beyond documented O-01, badges truthful.
- **Law 14:** доставленные фразы получены из авторского пула
  `CHAT_ERROR_PHRASES` («внутренняя ошибка базы, иди нахуй», «мои мозги
  расплавились от твоего бреда»); neutral-pool calls=0; equal-choice —
  «мои мозги расплавились от твоего бреда» дважды; повторы не запрещаются;
  резкость/грубость фраз не считалась дефектом.
- **Systemic moderation/membership merge:** rechecked core rendered flows
  (active/moderation lifecycle, deferred/restored applied/deferred M-01,
  prompt/checkup, shop/participant isolation, Web admin/MiniApp) show no new
  regressions; M-01 fix verified on exact final candidate.

## Честные ограничения

- Только локальные изолированные стенды и read-only viewer; официальный
  Telegram-клиент/WebView, реальные Telegram/Stars, live-LLM и production не
  проверялись; live Telegram недоступен и не заявляется.
- Модель/L1/Writer/checkup provider, Telegram API и внешние эффекты —
  детерминированные/симулированные границы; качество live-LLM не проверяется.
- Rich-Markdown чекапа в локальном виртуальном транспорте не сохраняется —
  handler применяет штатный plain fallback.
- Размеры touch-target официального клиента не измеряются; измерены кнопки
  локального viewer.
- Evidence-only rendered acceptance; продуктовые pytest-наборы не перезапускались.
- В ходе работы правились только evidence-скрипты (адаптация кандидата/путей,
  усиленные M-01 проверки); продукт/тесты/версия/workflow/production/AGENTS не
  менялись.
