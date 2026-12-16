# Findings — LP-COMBINED-354-VISUAL-ACCEPT-01

Проверялся точный продуктовый кандидат
`fc7e8a0dc0d3cd88e33092bc01a28fb0c8255ad2`
(tree `d2823f0f9575b642a9328a985ec8ecabbf85b587`, версия `2.58.354`,
schema global v65 / shop 56, prompt fingerprint `1ade908a92cc`) на локальных
изолированных стендах (Web/MiniApp/admin stand + populated Telegram
simulator + существующий read-only `virtual_sim_viewer`). Внешние границы
PostgreSQL/Telegram/Stars/LLM/reader симулированы; это не официальный
Telegram-клиент и не production. Продуктовый/тестовый/версионный/workflow/
production/AGENTS код не изменялся; финального одобрения нет; задача в
workflow не отмечалась.

## M-01 [High, открыто; не исправлялось исполнителем]

**Где:** Telegram, новый moderation durable hotfix — восстановление
существующего ошибочно завершённого (`failed`/`cancelled`) одобренного
заказа модерации через `services.moderation_restoration.restore_approved_moderation_order`
в ветке `restored_deferred`, а затем фактическое исполнение отложенной
обязанности при возвращении участника.

**Краткая суть:** если у старого `failed`/`cancelled` заказа уже отправлено
публичное сообщение результата с устаревшим текстом
`Голосование прошло. Действие ожидает применения.` (маркер
`result.public_result.state=sent`), то ветка `restored_deferred` **не
обновляет это сообщение**: после восстановления оно остаётся
`Голосование прошло. Действие ожидает применения.` При этом публичное
уточнение «Участник сейчас отсутствует, поэтому бан применится сразу после
его возвращения.» отправляется одним сообщением. После возвращения участника
join-handler применяет бан, голосование получает `effect_state=applied`, но
старое публичное сообщение всё равно остаётся с текстом
`Голосование прошло. Действие ожидает применения.` Канонические факты и
публичный результат расходятся; пользователь видит устаревшее «ожидание
исполнения» вместо фактического или отложенного состояния.

**Точный воспроизводимый сценарий (локальный стенд, не live Telegram):**
`telegram_shop_lifecycle.py` → `telegram-moderation-restore-deferred`
(`raw/telegram-sim-runs/vtsim-20261216T105639Z-lp-combined-tg-shop-moderation-restore-deferred-be7871/`):
1. Бессрочный бан `Лёха` (`DEFAULT_TARGET=5005`), чат `-1005778012842`,
   голосование `approved` (2 за, 0 против), затем заказ переведён в
   `failed`/`cancelled` сценарием прежнего дефекта; в чате уже есть сообщение
   бота id `1003` `Голосование прошло. Действие ожидает применения.`
   (указано в `result.public_result`).
2. Участник отсутствует (`left`), Telegram-граница отклоняет `BanChatMember`
   (`USER_NOT_PARTICIPANT`); вызывается реальный
   `restore_approved_moderation_order(...)`.
3. Результат: `ok=True`, `reason="restored_deferred"`, `changed=True`,
   `deferred=True`, `applied=False`; vote `executed`, `effect_state="deferred"`,
   active `moderation_deferred` directive создан; приходит ровно одно
   уточнение id `1004`
   `Уточнение по голосованию: решение о бане принято. Участник сейчас
   отсутствует, поэтому бан применится сразу после его возвращения.`
4. Повторный вызов: `already_restored`, `deferred=True`, новых сообщений и
   уточнений нет (идемпотентность/дедупликация PASS).
5. Возврат участника: реальный `handlers.moderation_join.on_chat_member`
   применяет бан один раз (`target.status="kicked"`, `banned` содержит один
   `user_id=5005`, vote `effect_state="applied"`, `deferred_applied_at` задан);
   новых сообщений/дублей уточнения нет.
6. **Фактическое нарушение:** после шага 3 и после шага 5 сообщение id `1003`
   по-прежнему содержит `Голосование прошло. Действие ожидает применения.`
   В `restored_deferred.messages` и `after_join.messages`:
   `1003: "Голосование прошло. Действие ожидает применения."`,
   `1004: "Уточнение по голосованию: решение о бане принято. Участник сейчас
   отсутствует, поэтому бан применится сразу после его возвращения."`

**Проверки-оракулы (обе FAIL, сохранены честно):**
- `moderation-restore-deferred.stale_pending_result_not_left_waiting` —
  FAIL: `stale_message_after` всё ещё `"Голосование прошло. Действие ожидает
  применения."`;
- `moderation-restore-deferred.public_result_no_stale_waiting_after_join_executed`
  — FAIL: после join/applied сообщение id `1003` всё ещё содержит
  `"Действие ожидает применения."`.

**Что при этом работает (важно для локализации):**
- `moderation-restore-applied` PASS: для уже применённого бана (цель
  `kicked`) тот же `restore_approved_moderation_order` через
  `_finish_moderation`/`_announce_terminal` редактирует существующее
  устаревшее сообщение id `1003` **на месте** на
  `Голосование прошло: 2 за, 0 против. Действие выполнено. ...` и отправляет
  ровно одно уточнение id `1006`; повторный вызов `already_restored` не
  добавляет сообщений/редактирований/банов; нового заказа/списания нет.
- `moderation-deferred` (первичное одобрение отсутствующей цели) PASS:
  публичный результат сразу честный (`Участник сейчас отсутствует; действие
  применится сразу после его возвращения`), ровно одно сообщение результата;
  `/shop` и `sp:active` показывают активную обязанность
  `Модерация — бан — Лёха — действует бессрочно` с привязанной кнопкой
  `Остановить: Модерация — бан — Лёха` (`sp:oc:<order_id>`); нажатие
  показывает один toast `Действие остановлено.`, отменяет директиву и
  обновляет поверхность на месте на `Активных услуг пока нет.` без новых
  сообщений/дублей.
- До восстановления в `failed`/`cancelled` состоянии `/shop`,
  `sp:active`, `sp:mine` и карточка статуса показывают `Отменено` и не
  показывают `ожидает применения`; ничего из этого не является M-01.

**Вероятная причина (наблюдение, не исправление):** `restore_approved_moderation_order`
в applied-ветке завершает исполнение через `_finish_moderation` →
`_announce_terminal` → `_edit_public_result_if_sent`, а в deferred-ветке
`_finish_moderation_deferred` вызывает `_announce` и при уже существующем
`public_result.state=sent` оставляет сообщение без редактирования;
`moderation_deferred._mark_vote_deferred_applied` обновляет только строку
`shop_votes.result_json`, но не публичное сообщение. Это объясняет, почему
applied-ветка PASS, а deferred-ветка и последующий join оставляют stale
`waiting execution`.

**Доказательства:** `json/telegram_shop_lifecycle.json` →
`captured_views["moderation-restore-deferred"]` (`before_restore`,
`restored_deferred`, `repeat_restore`, `after_join`),
`checks/telegram-shop-lifecycle.txt`; сырой прогон
`raw/telegram-sim-runs/vtsim-20261216T105639Z-lp-combined-tg-shop-moderation-restore-deferred-be7871/`;
рендер `raw/render/vtsim-20261216T105639Z-lp-combined-tg-shop-moderation-restore-deferred-be7871.html`;
скриншоты `png/telegram-moderation-restore-deferred-*`, `png/pw-viewer-*restore-deferred*`,
`png/bu-viewer-*restore-deferred*`. Парные подтверждения исправных веток:
`captured_views["moderation-deferred"]`,
`captured_views["moderation-restore-applied"]`.

## O-01 [Low, известный остаток Web; не исправлялся]

**Где:** Web/MiniApp/admin, `web` SPA, экран истории сна на узком viewport
320×640, активная вкладка «История» внутри горизонтально прокручиваемой
полосы `.workspace-tabs--scroll`.

**Факт:** Playwright Chromium 320×640: проверка
`dream.320x640.history.no_offscreen_controls` FAIL —
`[{'selector': 'button', 'text': 'История', 'left': 274, 'right': 362}]` при
ширине 320. Независимый MCP Browser Use `bu.o01.320x640.residual_unchanged`
подтверждает ту же геометрию (`left=274`, `right=362`, `vw=320`,
`parentScrollable=True`, `docOverflow=0`, `overflowX=auto`). Это тот же
известный LOW-остаток, зафиксированный в предыдущем F-01 recheck; он не
относится к Telegram scope #2 и в этом evidence-only прогоне не исправлялся.
На остальных размерах и проверенных действиях Web/MiniApp переполнений/
обрезки/page/console errors нет.

## Подтверждённые области без новых дефектов

- **Web/MiniApp/admin:** shop active services/checkout/status/timezone/T-01
  closes_at, image pack без промпта, purchases/history, ошибки/пустые/loading
  состояния; prompt library inherit/save/reload/F01 reload-save/409
  operation_id_conflict (6/6 server probe, 270/270 all-27-key HTTP, UI 409
  banner/draft/inline), PERMsoc «Славик: ответ «пошёл нахуй»»/поиск/empty,
  task-scope global/chat inherit-override-reset/critical locks/member 403/API
  422, dream `gate_disabled`/`budget_skip` labels + memory diagnostics panel,
  combined seam; desktop/mobile 4 widths; Browser Use 241/241.
- **Telegram combined:** 230/230 populated-group (shop/checkout/participant/
  forum/late result/moderation media subset), 36/36 checkup/prompt inheritance,
  Law 14 67/67 authorial `CHAT_ERROR_PHRASES` fallback/equal choice/dedup;
  T-01 active closes_at/refresh/edge states 387/389 (2 failures only M-01);
  viewer 25 runs Playwright 796/796 + Browser Use 846/846, 0 page/console
  errors, no overflow/clipping, badges truthful.
- **Law 14:** доставленные фразы получены из авторского пула
  `CHAT_ERROR_PHRASES` (в этом прогоне «внутренняя ошибка базы, иди нахуй»;
  equal-choice — «мои мозги расплавились от твоего бреда» дважды), вызовов
  нейтрального пула `0`, повторы не запрещаются; резкость/грубость фраз не
  считалась дефектом.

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
- В ходе работы правились только evidence-скрипты (адаптация кандидата/путей,
  новые moderation-сценарии/пробы, исправление runtime-входа join);
  продукт, тесты, версия, workflow, production, AGENTS не менялись.
