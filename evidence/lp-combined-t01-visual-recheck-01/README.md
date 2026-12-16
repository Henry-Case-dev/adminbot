# LP-COMBINED-T01-VISUAL-RECHECK-01 — Telegram populated simulator/viewer

Не-авторская целевая визуальная перепроверка исправления **T-01** и
представительная регрессия зарегистрированного `visual_scope` #2 (Telegram:
населённый симулятор/viewer — объединённые UX магазина/активные услуги,
наследование промптов/чекап, нейтральный fallback и диагностические статусы)
на точном продуктовом кандидате
**`38c24c2a34261a70b55ff36ecbf2cd6e594fa805`**
(tree `86e4b843c1049aea39a68f60932c246d73b6ad32`, версия `2.58.352`,
schema global `user_version 65` / shop `56`, factory set `1ade908a92cc`).

Работа выполнена только в
`/scratch/worktrees/b09e23f3a1543f6e/LP-COMBINED-T01-VISUAL-RECHECK`
на ветке `evidence/lp-combined-t01-visual-recheck` (база
`d773e5872103d26ea50a8e57653237a86ee66b8b`, в которой уже лежит
продуктовый фикс T-01). Продуктовый код, тесты, версия, workflow,
production и `AGENTS.md` не изменялись; добавлен только пакет
`evidence/lp-combined-t01-visual-recheck-01/**`; прежние evidence-пакеты
не изменены. Это **локальная симуляция** и локальный read-only viewer, не
официальный клиент Telegram и не production; финального одобрения нет,
задача в workflow не отмечалась.

## Стенд и границы

Скрипты унаследованы из независимого пакета
`lp-combined-telegram-visual-accept-01` и адаптированы к кандидату
`38c24c2a` / новой ветке и путям; добавлены точечные T-01 сценарии.
`scripts/telegram_combined_simulator.py`, `telegram_shop_lifecycle.py`,
`checkup_telegram_simulator.py`, `fallback_telegram_simulator.py`
используют реальные `aiogram.Dispatcher`/Message/CallbackQuery/Update,
`handlers.*` (`shop_panel`, `shop_votes`, `direct_chat`, `checkup`),
`ShopPaymentService`/`ShopOrderExecuteWorker`/`ShopVoteStore`/SQLite,
реальный prompt registry/journal/`CheckupService` и существующий
`tests/support/virtual_telegram_sim.py` + `virtual_telegram_log.py`.
Симулируются только внешние границы: Telegram Bot API/участники/виртуальные
часы, Stars-результат, детерминированная модельная граница (L1/Writer/
checkup provider), внешний source-reader/log-fetcher. Рендер — существующий
локальный `tools/virtual_sim_viewer/render.py` (страницы в `raw/render/`).
Явная маркировка «СИМУЛЯЦИЯ · не реальный Telegram» проверена в обоих
драйверах.

## Итоги

| Поверхность | Драйвер | Проверки | PASS | FAIL | PNG |
|---|---|---:|---:|---:|---:|
| Populated-group сценарии магазина/Writer/чекаута | Playwright-симулятор (реальные handlers/SQLite) | 230 | 230 | 0 | 32 |
| Shop lifecycle + T-01 refresh/edge + голосование + late result | тот же стенд | 322 | 322 | 0 | 20 |
| Prompt inheritance + checkup Telegram-сообщение | тот же стенд | 36 | 36 | 0 | — |
| Neutral fallback + delivery dedup | тот же стенд (`virtual_semantic`) | 44 | 44 | 0 | — |
| Отрендеренный viewer (21 HTML) | Playwright Chromium, 1280×900 + 360×1024 | 650 | 650 | 0 | 42 |
| Отрендеренный viewer (21 HTML) | независимый MCP Browser Use `browser_exec` (свой Chromium), 1440×900 + 390×844 | 692 | 692 | 0 | 31 |
| **Всего** | | **1974** | **1974** | **0** | **125** |

`page_errors=0`, `console_errors=0` в Playwright и Browser Use viewer;
overflow/clipping не обнаружены; подписи/title/размеры клавиатур проверены.
T-01 на кандидате **подтверждён исправленным**, новых материальных дефектов
в затронутых поверхностях не найдено.

## T-01: что именно доказано

Точный сценарий `telegram-vote-active`:
- реальное открытое бесплатное голосование `media_restrict` на 7 дней
  (`quote.duration_seconds=604800`), реальная строка `shop_votes` `state=open`,
  `created_at=2026-12-15T09:00:00Z`, `closes_at=2026-12-15T10:00:00Z`
  (адаптивный таймер 3600 c, не 7 дней), пояс `Asia/Yekaterinburg`;
- главный экран `/shop` показывает `до 15.12 15:00 · осталось 1 ч`;
- приватная «Мои активные услуги» (`sp:active`) на кандидате показывает
  ровно `Идёт голосование · до 15.12 15:00 · осталось 1 ч` (вместо прежнего
  `до 22.12 14:00 · осталось 7 дн`); проверка
  `telegram-vote-active.active_vote_deadline_uses_closes_at` PASS и
  `active_vote_exact_t01_copy` PASS;
- «Мои покупки» показывает правдивый `Идёт голосование` без quote TTL,
  карточка статуса — `Идёт голосование`; кнопка отмены привязана к
  `sp:oc:<order_id>`.

Сценарий `telegram-t01-active-refresh` (тот же `sp:active`, реальные заказы):
- начальный `sp:active` с чатовым override пояса `Europe/Moscow`: голосование
  показывает `до 15.12 13:00 · осталось 1 ч` — используется каноническая
  цепочка `chat_clock`, а не хардкод; одновременно присутствуют доставленная
  личность (`действует до 22.12 12:00 · осталось 7 дн`), доставленное timed
  поручение (`действует до 16.12 12:00 · осталось 1 дн`), доставленная
  бессрочная директива (`действует бессрочно`) и исполняемое поручение
  (`Выполняю поручение · до 16.12 12:00 · осталось 1 дн`);
- после смены наследования пояса (override снят → global
  `Asia/Yekaterinburg`) и остановки личности `sp:oc:<order_id>` поверхность
  обновляется **in-place** (одно редактирование, без нового приватного
  сообщения): голосование остаётся `Идёт голосование · до 15.12 15:00 ·
  осталось 1 ч`, строки timed/indefinite и привязанные `sp:oc:*` для
  оставшихся обязательств сохраняются, остановленная личность исчезает;
- после отмены исполняемого поручения in-place refresh сохраняет
  `closes_at` голосования и остальные строки/кнопки; после остановки
  бессрочной директивы — тоже;
- у каждого заказа ровно один вызов живого эффекта при остановке; состояние
  заказа-голосования не меняется (`EXECUTING`).

Сценарий `telegram-t01-edge-votes` (реальные handler/представление):
- отсутствующая строка голосования, неизвестное состояние, открытое
  голосование с `closes_at=0`: честный `Идёт голосование` без выдуманного
  срока/отсчёта и без ложного `Выполнено`;
- отклонённое (`Голосование отклонено`) и отменённое (`Отменено`)
  голосования: терминальный статус без даты/отсчёта;
- открытое голосование в режиме подтверждения владельца (`decision_mode=
  owner_confirmation`): `Ожидает подтверждения владельца · до 15.12 15:00 ·
  осталось 1 ч` из `closes_at`;
- все шесть строк имеют корректные `sp:oc:<order_id>` кнопки.

## Покрытие scope 2 (регрессия)

- **Shop UX / checkout lifecycle:** главное меню и вложенные пояснения,
  группировка «Личность», карточки товаров, цены/условия из серверной
  конфигурации, скрытие disabled; content confirm → срок → preview → отмена;
  истечение 30s tariff deadline; 180s ожидание → терминальная карточка,
  stale callbacks; owner-free/member payable; late result во время in-flight
  L1 (поздний результат игнорируется, состояние `cancelled`); participant/
  forum isolation; дубли доставки; активные услуги с `sp:oc:<order_id>`,
  двумя «Пиратами» в разных чатах, `мут — Лёха`, global scope, `UTC` fallback;
  «Мои покупки»/история с правдивыми статусами; пакет генераций без запроса
  промпта (`Пакет: 5 генераций`, `750 ⭐`, реальный заказ `image_generation`);
  timezone `Asia/Yekaterinburg`.
- **Наследование промптов и чекап:** реальный prompt registry/journal +
  `CheckupService` + `handlers.checkup` через Dispatcher: чатовая версия →
  наследование global → глобальная правка → восстановление чатовой версии;
  фактические system-байты provider начинаются с нужной версии; во всех
  четырёх состояниях финальное Telegram-сообщение доставлено без raw
  tool dump/JSON/внутренних enum; `prompt_readback` совпадает с
  восстановленным текстом; фабричные байты промпта (3462, sha256
  `3140bb36…0052`) не изменены.
- **Нейтральный fallback/дедупликация:** при сбое провайдера два участника
  получили по одной нейтральной in-character фразе из
  `CHAT_LLM_DOWN_PHRASES` (не `CHAT_ERROR_PHRASES`), reply на своё
  сообщение, без клавиатуры; дубль update не создал второе сообщение;
  голосование не изменилось; события fallback не содержат сырого текста;
  после восстановления — обычный Writer-ответ. Конкурентный дубль update и
  сбой после фактической отправки не добавляют вторую реплику.
- **Dream/diagnostics статусы:** реальные строки `memory_dream_log`
  `gate_disabled` и `budget_skip`; `memory_health_diagnostics` вернула
  `dream_gate_disabled_skips=1`, `dream_budget_skipped=1`,
  `dream_legacy_gate_skips=0`; реальный tool-loop чекапа передаёт counts
  в tool-результат, финальное Telegram-сообщение содержит человеческую
  сводку без внутренних enum/JSON.

## Находки и ограничения

См. `FINDINGS.md`: открытых материальных дефектов в перепроверенной
области нет; T-01 подтверждён исправленным на `38c24c2a`. Прежний O-01
(web `workspace-tabs` 320px) относится к другому visual scope и не
перепроверялся. Честные ограничения — локальная симуляция/read-only viewer,
не официальный Telegram-клиент; real Telegram/Stars, live-LLM и production
не проверялись; rich-markdown чекапа в локальном транспорте не сохраняется
(handler применяет штатный plain-fallback); размеры touch-target
официального клиента не измеряются, измерены кнопки локального viewer.

## Карта доказательств

- `identity.json`, `checks/identity.txt`, `raw/head-refs.txt` — привязка к
  `38c24c2a`/`86e4b843`, базе `d773e587`, версии/schema/factory fingerprint;
  продуктовый diff vs `38c24c2a` пуст (только evidence).
- `checks/SUMMARY.txt`, `checks/commands.txt`, `json/summary.json` — сводка и
  команды воспроизведения.
- `checks/telegram-combined.txt`, `json/telegram_combined_checks.json` —
  230/230, 8 populated-group прогонов.
- `checks/telegram-shop-lifecycle.txt`, `json/telegram_shop_lifecycle.json` —
  322/322, 10 прогонов (включая `telegram-vote-active`,
  `telegram-t01-active-refresh`, `telegram-t01-edge-votes`).
- `checks/telegram-checkup.txt`, `json/telegram_checkup_checks.json` — 36/36.
- `json/telegram_fallback_*.json` — 34/34 + 10/10, copy audit, events,
  manifest.
- `checks/playwright-viewer.txt`, `json/playwright_viewer_checks.json` —
  650/650, 21 run × 2 viewport, 0 page/console errors.
- `checks/browseruse-viewer.txt`, `checks/browseruse-viewer.json` — 692/692,
  21 run × 2 viewport, 0 page/console errors, независимый Chromium Browser Use.
- `json/rendered_runs.json`, `raw/render/*.html`, `raw/telegram-sim-runs/` —
  21 run-каталог и 21 отрендеренный HTML (реальные записи прогонов).
- Логи прогонов/viewer не коммитились (`.gitignore` игнорирует `*.log`); их итоговые строки и проверки — в `checks/` и `json/`.
- `png/` — 125 скриншотов (32 combined, 20 shop simulator, 42 Playwright
  viewer, 31 Browser Use viewer) на desktop + mobile.
- `scripts/` — воспроизводимые evidence-скрипты (не продуктовый код);
  `SHA256SUMS` — контрольные суммы пакета.
