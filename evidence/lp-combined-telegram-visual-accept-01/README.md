# LP-COMBINED-TELEGRAM-VISUAL-ACCEPT-01 — Telegram populated simulator/viewer

Не-авторская независимая визуальная проверка зарегистрированного
`visual_scope` #2 (Telegram: населённый симулятор/viewer — объединённые UX
магазина/активные услуги, наследование промптов/чекап, нейтральный fallback и
диагностические статусы) на точном продуктовом кандидате
**`d04d56a435767df12dfc498ef97bf93f7f748251`**
(tree `b199fae45ac18f1dfc5a1cadf2341784647e5932`, версия `2.58.352`,
schema global `user_version 65` / shop `56`, factory set `1ade908a92cc`).

Работа выполнена только в
`/scratch/worktrees/b09e23f3a1543f6e/LP-COMBINED-TELEGRAM-VISUAL-ACCEPT-01`
на ветке `evidence/lp-combined-telegram-visual-accept-01` (база
`07235661b729fe23d00f59b62b5f6c1907ed57d8`). Продуктовый код, тесты,
версия, workflow, production и `AGENTS.md` не изменялись; добавлен только
пакет `evidence/lp-combined-telegram-visual-accept-01/**`. Это **локальная
симуляция** и локальный read-only viewer, не официальный клиент Telegram и
не production; финального одобрения нет.

## Стенд и границы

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
| Shop UX lifecycle + пакет генераций + голосование + late result | тот же стенд | 269 | 268 | 1 | 16 |
| Prompt inheritance + checkup Telegram-сообщение | тот же стенд | 36 | 36 | 0 | — |
| Neutral fallback + delivery dedup | тот же стенд (`virtual_semantic`) | 44 | 44 | 0 | — |
| Отрендеренный viewer (19 HTML) | Playwright Chromium, 1280×900 + 360×1024 | 562 | 562 | 0 | 38 |
| Отрендеренный viewer (19 HTML) | независимый MCP Browser Use `browser_exec` (свой Chromium), 1440×900 + 390×844 | 600 | 600 | 0 | 27 |
| **Всего** | | **1741** | **1740** | **1** | **113** |

`page_errors=0`, `console_errors=0` в Playwright и Browser Use viewer;
единственное падение — описанный ниже дефект кандидата T-01 (не
исправлялся исполнителем).

## Покрытие scope 2 (что именно проверено)

### 1. Shop UX / checkout lifecycle в населённом групповом чате

- **Главное меню и вложенные пояснения** (`telegram-main-nested`):
  интро/кнопки, группировка «Личность» (сразу/через голосование), карточки
  всех товаров с `explainer/how_to/examples`, ценами/тарифами/условиями из
  серверной конфигурации, скрытие disabled (`telegram-disabled-hidden`).
- **Checkout lifecycle** (combined group + shop lifecycle): prompt →
  content confirm «Да» ещё не запускает → срок → preview с итоговой
  стоимостью; отмена; истечение 30s tariff deadline; 180s (3 минуты) ожидание
  → терминальная карточка «Оформление отменено… не было ответа», без
  клавиатуры, stale callbacks объясняют отмену/не возобновляют заказ;
  fresh start создаёт новое оформление. Owner-free и member payable
  различаются (`500 ⭐`/`777 ⭐`, `Для вас бесплатно · 0 ⭐` один раз).
- **Late result / participant isolation:** `telegram-late-result` — отмена
  во время реального in-flight L1 model call: поздний результат игнорируется,
  нет карточки/заказа/счёта/дубля Writer, состояние остаётся `cancelled`.
  Combined group: посторонний участник не трогает чужой черновик, ответ
  постороннему на карточку даёт обычный Writer без клавиатуры, duplicate
  delivery не создаёт второй обработки; форумные темы изолированы.
- **Активные услуги:** `telegram-active-history` — строки всех категорий,
  один срок/отсчёт из chat timezone (`Asia/Yekaterinburg`, `14:00`),
  привязанные к `order_id` кнопки `Отменить/Остановить`, отмена только
  выбранного «Пирата» при втором «Пирате» в другом чате (`чат: Тестовая` /
  `чат: Семейный чат`), компактные различные подписи ≤64, удаление
  остановленного из активных, `мут — Лёха`, global-скоуп «во всех чатах»,
  явный `UTC` fallback при отсутствии чатового пояса; «Мои покупки»/история
  с правдивыми `Действует…/Отменено/Заменена новой услугой/Выполнено` и
  деталями.
- **Vote countdown `closes_at`:** `telegram-vote-active` — реальное открытое
  голосование `media_restrict` на 7 дней; `shop_votes` строка `open`,
  `closes_at=10:00 UTC` (1 ч адаптивный таймер, не 7 дней). Главный экран
  `/shop` показывает `до 15.12 15:00 · осталось 1 ч` (Yekaterinburg) —
  PASS. Приватная «Мои активные услуги» показывает `до 22.12 14:00 ·
  осталось 7 дн` (quote TTL) — **T-01, FAIL**, см. `FINDINGS.md`.
  «Мои покупки» — правдивый статус `Идёт голосование` (без срока); карточка
  статуса — `Идёт голосование`.
- **Пакет генераций:** `telegram-image-pack` — карточка/CTA/preview не
  запрашивают промпт (`Промпт здесь не нужен`, `Пакет: 5 генераций`,
  `750 ⭐`), реальное подтверждение создаёт заказ `image_generation` в
  `awaiting_payment`, счёт 750 ⭐, `quote.terms.pack_size=5`, без
  `target`/`prompt`/`resume_prompt`, `Ожидаю оплату.`.
- **Chat/obligation identity и общие кнопки:** подписи/скоуп/идентификатор
  обязательства в активных/покупках/истории; реальные callback_data
  `sp:*`, `sp:oc:<order_id>`, `sp:ic:*`, `sp:c:*` проходят через реальный
  Dispatcher; рендер кнопок/сообщений без overflow/clipping, с доступными
  подписями/title; в viewer минимальная высота кнопки 32.3px, шрифт 13px
  (официальный клиент не эмулируется).

### 2. Наследование промптов и чекап в Telegram

`telegram_checkup_simulator.py` (36/36 PASS): реальный prompt
registry/journal + `CheckupService` + реальный `handlers.checkup` через
Dispatcher + virtual Telegram transport. Последовательно проверены:

1. **Своя версия чата:** сохранение через реальный `write_prompt_values`
   (chat scope), фактические system-байты provider начинаются с сохранённого
   чатового промпта; сообщение доставлено в Telegram.
2. **Наследование global:** реальный `remove_prompt_override` → эффективный
   слой `global`; system начинается с глобального (owner) промпта, без
   чатового текста; сообщение доставлено.
3. **Глобальная правка после наследования:** реальный `write_prompt_values`
   (global) сразу доходит до чата без рестарта/старого кэша; сообщение
   доставлено.
4. **Восстановление чатовой версии:** реальный `activate_revision`
   (chat-only); глобальный слой остаётся новым; system снова начинается с
   чатовых байт; сообщение доставлено.

В каждом состоянии реальный `ToolRouter.dispatch("inspect_runtime",
probe="memory.health")` возвращает tool-результат с диагностикой памяти;
финальное Telegram-сообщение — ровно текст provider (детерминированная
граница) без `STRUCTURED_TOOL_RAW_MARKER`, `raw_field`, JSON-дампа,
`gate_disabled`/`budget_skip` и внутренних enum. Фабричные байты промпта
(3462, sha256 `3140bb36404467973eb4d34afccb5409add55262d251d6d7a60b8df333980052`)
не изменены; `prompt_readback` совпадает с восстановленным локальным
текстом. History/restore/409 conflict как Telegram UI в `handlers/` не
найдены (это Web/Mini App); восстановление проверено через реальный сервис
и Telegram-поведение.

### 3. Нейтральный fallback и дедупликация доставки

`fallback_telegram_simulator.py` (44/44 PASS): реальный DirectChatService/
Dispatcher на populated virtual chat. При сбое провайдера (LLM auth 403 на
внешней границе) два участника получили по одной нейтральной in-character
фразе из `CHAT_LLM_DOWN_PHRASES` (не `CHAT_ERROR_PHRASES`), reply на своё
сообщение, без клавиатуры; повторная доставка update не добавила второе
сообщение/fallback-событие; активное голосование не изменилось; `direct_fallback_delivery`
содержит `tg_message_id`, digest/длину фразы, `fallback_kind`, `trace_id`,
но не сырой текст; `direct_turn_writer`/`direct_turn_delivery` не отмечены
успехом; после восстановления — обычный Writer-ответ с текущим вопросом.
Технический сценарий: конкурентный дубль update → один ответ/один Writer +
`DIRECT_UPDATE_DEDUP_HIT`; сбой после фактической отправки (RuntimeError и
LLMError) не создаёт второе аварийное сообщение. Copy audit: без URL/
внутренних ID/технического жаргона/второго абзаца.

### 4. Dream/diagnostics статусы

В SQLite стенда созданы реальные строки `memory_dream_log` `gate_disabled`
и `budget_skip` (cluster_id задан для настоящего budget skip). Реальная
`memory_diagnostics.memory_health_diagnostics` вернула
`dream_gate_disabled_skips=1`, `dream_budget_skipped=1`,
`dream_legacy_gate_skips=0`, `dream_skipped_by_status:
{"skipped:budget_skip":1,"skipped:gate_disabled":1}` (проверка пройдена).
Реальный tool-loop чекапа (`inspect_runtime`, probe `memory.health`)
передаёт эти counts в tool-результат модели; финальное Telegram-сообщение
(детерминированная граница provider) содержит человеческую сводку без
внутренних enum и JSON; отрендерено viewer'ом. Веб-подписи статусов сна
(админка) относятся к другому визуальному скоупу и здесь не перепроверялись.

## Находки

См. `FINDINGS.md`: **T-01 [Medium]** — приватная «Мои активные услуги»
показывает для открытого голосования срок quote/роли (`7 дн`) вместо
фактического `closes_at` (`1 ч`), тогда как главный экран Telegram и Web
показывают `closes_at`; исправление не выполнялось. **O-01** — web
`workspace-tabs` 320px вне Telegram scope, не перепроверялся. Других
продуктовых дефектов и материальных регрессий не найдено.

## Честные пробелы

- Локальная симуляция/локальный viewer, не официальный Telegram-клиент и не
  production; реальные Telegram/Stars, live-LLM, WebView и production не
  проверялись.
- Детерминированные границы модели/reader/log-fetcher; качество live-LLM и
  точные формулировки реальной модели не доказываются.
- Rich-Markdown чекапа в локальном виртуальном транспорте не сохраняется;
  для отрисовки реального финального текста транспорт без `sendRichMessage`
  заставил реальный handler применить штатный plain-fallback; разметка
  официального клиента не проверялась.
- Размеры touch-target официального клиента не измеряются; измерены размеры
  кнопок локального read-only viewer.
- В ходе работы исправлялись только evidence-скрипты/оракулы (устаревшие
  ожидания копий 2.58.350, новые сценарии, установка захвата ошибок Browser
  Use после открытия вкладки, очистка промежуточных дублей raw); продукт/
  тесты не менялись. Все финальные артефакты — в этом пакете.

## Карта доказательств

- `identity.json`, `checks/identity.txt`, `raw/head-refs.txt` — привязка к
  `d04d56a4`/`b199fae4`, версии/schema/prompt bytes; продуктовый diff vs
  `d04d56a4` пуст (только evidence).
- `checks/SUMMARY.txt`, `checks/commands.txt`, `json/summary.json` — сводка и
  команды воспроизведения.
- `checks/telegram-combined.txt`, `json/telegram_combined_checks.json` —
  230/230, 8 populated-group прогонов.
- `checks/telegram-shop-lifecycle.txt`, `json/telegram_shop_lifecycle.json` —
  268/269 (T-01), 8 прогонов, включая image pack, vote active, late result.
- `checks/telegram-checkup.txt`, `json/telegram_checkup_checks.json` — 36/36.
- `json/telegram_fallback_*.json` — 34/34 + 10/10, copy audit, events,
  manifest.
- `checks/playwright-viewer.txt`, `json/playwright_viewer_checks.json` —
  562/562, 0 page/console errors.
- `checks/browseruse-viewer.txt`, `checks/browseruse-viewer.json` — 600/600,
  0 page/console errors, независимый Chromium Browser Use.
- `json/rendered_runs.json`, `raw/render/*.html`, `raw/telegram-sim-runs/` —
  19 run-каталогов и 19 отрендеренных HTML (реальные записи прогонов).
- `raw/run-*.log` — логи финальных прогонов/рендера/viewer.
- `png/` — 113 скриншотов (32 combined, 16 shop simulator, 38 Playwright
  viewer, 27 Browser Use viewer) на desktop + mobile.
- `scripts/` — воспроизводимые evidence-скрипты (не продуктовый код);
  `SHA256SUMS` — контрольные суммы пакета.
