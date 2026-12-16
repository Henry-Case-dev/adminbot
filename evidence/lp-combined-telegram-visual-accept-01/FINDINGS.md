# Findings — LP-COMBINED-TELEGRAM-VISUAL-ACCEPT-01

Проверялся точный продуктовый кандидат
`d04d56a435767df12dfc498ef97bf93f7f748251`
(tree `b199fae45ac18f1dfc5a1cadf2341784647e5932`, версия `2.58.352`,
schema v65/shop56, factory set `1ade908a92cc`) на локальном изолированном
стенде Telegram-симулятора с существующим read-only viewer. Внешние границы
Telegram/Stars/LLM/reader/log-fetcher симулированы; это не официальный
Telegram и не production. Продуктовый/тестовый/версионный/workflow/production/
AGENTS код не изменялся; финального одобрения нет.

## T-01 [Medium, открыто; не исправлялось исполнителем]

**Где:** Telegram, приватная поверхность «Мои активные услуги» (`sp:active`),
открытое голосование в заказе модерации.

**Краткая суть:** для открытого голосования в «Моих активных услугах»
показывается срок из quote/роли (`7 дн`), а не фактический `closes_at`
голосования (`1 ч`). Главный экран магазина (`/shop`, блок «В процессе»)
показывает правильный `closes_at`; Web API/UI также используют `closes_at`.

**Точный repro (детерминированный стенд, не live Telegram):**
сценарий `telegram-vote-active` (`scripts/telegram_shop_lifecycle.py`),
участник `DEFAULT_BUYER=7001`, чат `-1005778012842`, часовой пояс
`Asia/Yekaterinburg`, бесплатное голосование `media_restrict` на 7 дней
(`effect=604800s`). Реальная строка `shop_votes` после публикации:
`state=open`, `created_at=2026-12-15T09:00:00+00:00`,
`closes_at=2026-12-15T10:00:00+00:00` (адаптивный таймер 3600s, не роль
7 дней). В том же прогоне:
- `/shop` (главный экран, `home_with_vote`): PASS —
  `⏳ В процессе … идёт голосование … до 15.12 15:00 · осталось 1 ч`
  (локальное время Yekaterinburg); проверки
  `telegram-vote-active.home_shows_open_vote_closes_at` PASS и
  `home_vote_countdown_not_role_ttl` PASS;
- `sp:active` (`active_services`): FAIL —
  `⏳ Мои активные услуги • Модерация — запрет медиа — Лёха — Идёт голосование · до 22.12 14:00 · осталось 7 дн · чат: Тестовая`
  вместо `до 15.12 15:00 · осталось 1 ч` (проверка
  `telegram-vote-active.active_vote_deadline_uses_closes_at` FAIL);
- «Мои покупки»: статус правдив `Идёт голосование`, срок не показан
  (наблюдение); карточка статуса `sp:st:<order_id>` возвращает
  `Идёт голосование` без деталей/срока (наблюдение).

В коде кандидата: `web/api/shop.py` (`_vote_closes_at`) и
`services/shop_panel.live_state` (home `ProcessEntry.until`) берут
`closes_at`; приватный `services.shop_panel.active_view` для не-DELIVERED
заказа использует `_active_until(order)` из `quote` (7 дней). Это
несогласованность одной метки срока между поверхностями Telegram/Web.

**Доказательства:** `json/telegram_shop_lifecycle.json` →
`captured_views["telegram-vote-active"]` (`expected_vote_deadline`,
`home_with_vote`, `active_services`, `active_vote_deadline_observation`,
`vote_record`, `purchases_*`, `status_card_*`);
`checks/telegram-shop-lifecycle.txt`; сырой прогон
`raw/telegram-sim-runs/vtsim-20261216T030004Z-lp-combined-tg-shop-telegram-vote-active-31d279/`;
рендер `raw/render/vtsim-...-vote-active-31d279.html`; скриншоты
`png/pw-viewer-...vote-active...`, `png/bu-viewer-...vote-active...`,
`png/telegram-telegram-vote-active-*`. Тест-оракул проверял именно
`closes_at` и локальный пояс, поэтому единственное падение пакета — T-01;
продукт не исправлялся.

## O-01 — вне области этой проверки

Известный LOW-остаток Web `workspace-tabs` (активная вкладка истории сна на
320px частично за краем прокручиваемой полосы) относится к Web workspace, а
не к Telegram scope 2; по условию задачи не перепроверялся и не исправлялся.

## Подтверждённые области (без новых дефектов)

- **Shop UX/lifecycle (Telegram):** главное меню/вложенные пояснения/примеры
  всех товаров, цены/условия из конфигурации; disabled-товары скрыты;
  content confirm → срок → preview; отмена; истечение 30s tariff deadline;
  терминальное истёкшее оформление за 180s с пустой клавиатурой и
  отклонением stale callbacks; fresh start; participant/forum isolation;
  duplicate delivery идемпотентна; фактическая доставка/покупка/счёт;
  активные услуги с привязанными кнопками `sp:oc:<order_id>` и отменой
  только выбранного обязательства; покупки/история с правдивыми статусами;
  два «Пирата» в разных чатах различимы; `мут — Лёха`; время Yekaterinburg
  `14:00` и явный `UTC` fallback; пакет генераций без поля/запроса промпта
  (реальный заказ `image_generation`, `pack_size=5`, 750 ⭐, без prompt в
  заказе); late result после отмены во время model call игнорируется
  (нет карточки/заказа/счёта/дубля Writer).
- **Prompt inheritance/checkup (Telegram):** чатовая версия → наследование
  true global → глобальная правка → восстановление чатовой версии через
  реальный prompt registry/journal; фактические system-байты на входе
  provider начинаются с нужной версии; реальный handler `handlers.checkup`
  через Dispatcher/virtual_telegram_sim доставляет финальные Telegram
  сообщения для всех 4 состояний; сырой tool dump/JSON/enum не попадают в
  пользовательское сообщение; `prompt_readback` совпадает с восстановленной
  версией; фабричные байты промпта (3462, sha256 `3140bb36…0052`) не
  изменены. History/restore/409 conflict как Telegram UI не найдены в
  `handlers/` (правка/история/конфликт — Web/Mini App); восстановление
  выполнено реальным сервисом, эффект подтверждён Telegram-сообщением.
- **Neutral fallback/delivery:** реальный DirectChatService/Dispatcher на
  populated virtual chat: при сбое провайдера два участника получили по
  одной нейтральной in-character фразе `CHAT_LLM_DOWN_PHRASES` (не
  агрессивный пул), reply на своё сообщение, без клавиатуры; дубль update
  не добавил сообщение; голосование не изменено; ложного успеха и сырого
  текста в событиях нет; восстановление — обычный Writer-ответ. Технический
  сценарий: конкурентный дубль update → один ответ/один Writer + dedup;
  сбой после фактической отправки (RuntimeError и LLMError) не добавляет
  вторую аварийную реплику.
- **Dream/diagnostics статусы:** реальные `memory_dream_log` строки
  `gate_disabled` и `budget_skip`; `memory_health_diagnostics` вернула
  точные счётчики `dream_gate_disabled_skips=1`, `dream_budget_skipped=1`,
  `dream_legacy_gate_skips=0`; реальный `ToolRouter.dispatch("inspect_runtime",
  probe="memory.health")` в tool-loop вернул эти же counts в tool-результат;
  финальное Telegram-сообщение checkup (детерминированная граница модели)
  содержит человеческий текст без `gate_disabled`/`budget_skip`/JSON/raw
  tool dump; отрендерено во viewer без переполнений.
- **Seams:** реальные Dispatcher/Message/CallbackQuery/Update, handlers,
  ShopPaymentService/ShopOrderExecuteWorker/ShopVoteStore/SQLite, virtual
  Telegram transport; в сценариях нет дублированных ответов/эффектов;
  Playwright и независимый Browser Use: 0 page/console errors, нет overflow/
  clipping, клавиатуры с метками/title, читаемые размеры.

## Честные ограничения и поправки harness (не продуктовые)

- Только локальная симуляция/локальный read-only viewer; официальный
  Telegram-клиент/WebView, реальные Telegram/Stars, live-LLM и production
  не проверялись. Touch targets официального клиента не измеряются; в
  локальном viewer минимальная высота `.kbd-btn` 32.3px, шрифт 13px.
- Модель/reader/log-fetcher — детерминированные границы; финальный текст
  checkup и сообщения fallback-сценариев не являются проверкой качества
  live-LLM.
- Локальный virtual-транспорт не сохраняет markdown `sendRichMessage`;
  для отрисовки реального текста финального сообщения транспорт без rich
  поддержки заставил handler применить штатный документированный plain
  fallback (`[checkup] rich markdown unavailable — plain fallback`); rich-
  разметка официального клиента не проверялась.
- В ходе работы исправлялись только evidence-скрипты/оракулы: устаревшие
  ожидания копий из 2.58.350 заменены на фактическую копию combined-
  кандидата; добавлены новые сценарии и проверки; в Browser Use захват
  ошибок подключается после открытия своей вкладки; из финального raw
  удалены промежуточные дубли прогонов. Продукт/тесты не менялись.
