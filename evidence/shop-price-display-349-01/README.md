# SHOP-PRICE-DISPLAY-349-01 — единый коммерческий показ цен магазина

Продуктовый кандидат: `b9e6360e8d07b88ba7f5a451f81018a08b91360d`
(tree `69c6993fa95dfdbdb69280ebea7c5bef77c325aa`); предыдущий кандидат
этой ветки: `35c847d4a72ee55dec479b60f364588fbdb2e4a5`; база:
`6c8a4bd01d944669ba9bde8f729184904909be52`; ветка
`fix/shop-price-display-349-2026-12-14`.

Источники требований владельца:
`plans/owner_inputs/2026-12-14-living-personality-priorities-plan.md` §2 и
`plans/owner_inputs/2026-12-14-price-tariff-consistency-amendment.md`
(файл дополнения отсутствовал в базовом integration-коммите, взят дословно из
`master` commit `c8b6b1887` и добавлен в docs-коммит этой ветки).

## Причина и канонический контракт

Дисплейные слои схлопывали фактическую сумму к оплате (`price_xtr`,
owner-free = 0) в публичную цену и показывали владельцу «Бесплатно» вместо
реального тарифа; витрина модерации показывала только справочную общую сетку
без фактических условий действий; Web-каталог не скрывал отключённые товары.

Добавлен один проекционный слой `services/shop_commercial_display.py`, который
не считает цены заново, а проецирует уже каноническую цепочку `Offer`:
`base_price_xtr` (настроенный) → `effective_price_xtr` (условия действия /
аукцион) → `price_xtr` (фактическая сумма после проверенной персональной
привилегии). Для истории/заказов используется замороженный `Quote`
(`list_price_xtr` / `actual_price_xtr` / `authorization_source`), без
пересчёта по текущему каталогу. `services/shop_avatar.py::price_label` также
делегирует в канонический `order_price_display` для снимка quote.

Правила показа:
- платная услуга владельцу: реальная цена + одно компактное
  «Для вас бесплатно» на карточку/окно и фактическая сумма 0;
- обычный покупатель: та же реальная цена без персональной метки;
- действительно бесплатное для всех (явный 0/бесплатный режим/бесплатный
  период): «Бесплатно» без метки owner-free;
- отсутствующая/некорректная обязательная цена не становится бесплатной
  (для владельца остаётся персональный бесплатный запуск);
- owner-free не меняет публичный тариф, сохранённые настройки чата и цены
  других покупателей; технические проверки/голосования/ACL сохранены;
- отключённые товары скрыты на пользовательской витрине Telegram/Web/Mini App,
  но остаются в административном обзоре владельца;
- витрина модерации получает динамический список только доступных для покупки
  действий и их условий (бесплатно/бесплатно до…/по тарифам/индивидуальная
  цена/обратные действия/бессрочные тарифы) из того же серверного каталога;
  отключённые и неоценённые варианты не показываются.

Дополнительно по итогам ревью:
- **B3:** свободное длительное действие (`pricing_mode=free`) при общей сетке,
  в которой все тарифы отключены/недоступны, больше не рекламируется как
  бесплатное: derivation доступности совпадает с `ShopCatalog.evaluate()`
  (`TIER_DISABLED` → действие исключается); обычные «Бесплатно до N дней» и
  независимые разовые действия сохранены.
- **§4 (публичная цена при привилегии):** `effective_price_xtr` и
  `base_price_xtr` включены в material/fingerprint/confirm intake даже при
  owner-free payable 0; изменение публичного тарифа 555→999 после preview
  владельца отклоняет старую карточку (`price_changed`), не создаёт заказ/счёт
  и требует свежий preview; owner-free payable остаётся 0. Обычный платный
  путь и прежние причины `preview_changed` для free-reason/conflict сохранены.

## Затронутые поверхности и услуги

- Telegram: главная/карточки товаров, выбор тарифа, preview, intake
  preview/options, «Мои покупки»/история, уведомления голосования.
- Web/Mini App: `/api/shop/catalog` (общие `price_label`/`privilege_label`/
  `payable_price_xtr`, `display_actions` модерации), витрина/карточки,
  checkout-модалка (итоговая цена и условия модерации), заказы/история.
- Услуги: личность, личность через голосование, поручения, модерация,
  аватары, генерации изображений, аукционное перебивание; история/активные
  заказы/возвраты сохраняют снимок покупки.
- Админ-обзор/настройки используют те же серверные effective-данные; дизайн
  и навигация не переделывались.

## Проверки

Все проверочные логи теперь лежат в отслеживаемом каталоге `checks/`
(подробные команды — в `checks/README.md`; каталог `logs/` был
gitignored и удалён):

- `checks/red-base-new-tests.txt` — чистая база `6c8a4bd01...` + новые
  регрессии: **7 failed, 0 passed** (RED).
- `checks/green-new-tests.txt` — кандидат `b9e6360e...`:
  **7 passed** (GREEN).
- `checks/green-affected-tests.txt` — затронутые тесты кандидата:
  **402 passed**.
- `checks/targeted-shop-moderation-commercial.txt` — **2602 passed, 5 failed**,
  все 5 падают одинаково на чистой базе:
  `test_moderation_durable_slice_corrective.py::test_executor_never_sends_a_telegram_term_above_the_window`,
  `test_moderation_interaction_live_01.py::test_bot_mention_with_reply_target_uses_named_participant`,
  `test_moderation_interaction_live_220.py::test_real_dispatcher_ordinary_reply_to_panel_gets_direct_answer`,
  `test_moderation_interaction_live_230.py::test_param_drift_with_same_panel_falls_to_direct`,
  `test_moderation_interaction_live_230.py::test_no_progress_restores_durable_params_for_next_preview`.
- `checks/targeted-avatar-generation-web.txt` — **423 passed, 15 failed**;
  все 15 падают одинаково на чистой базе (1 docs Brotli, 13 устаревших
  JS-unit не-магазинных модулей, 1 устаревший пин REGISTRY).
- `checks/base-identical-failures.txt` — те же 20 падений на чистой базе:
  **20 failed, 54 passed**.
- `checks/js-shop-tests.txt` — 8 JS-файлов магазина/модерации OK.

## Визуальные evidence (предыдущий кандидат)

`png/*`, `json/telegram_views.json`, `json/web_visual_checks.json`,
`json/stand-meta.json` относятся к предыдущему продуктовому коммиту
`35c847d4a72ee55dec479b60f364588fbdb2e4a5` (Web/Mini App — локальный
поднятый стенд с реальным FastAPI/шаблоном/app.js и симуляцией внешних
Telegram/Stars/chat_params; Telegram — локальная HTML-реконструкция точного
серверного текста/кнопок, не официальный клиент; `⭐` в локальном превью
заменён на `★`, точный текст — в JSON).

Для нового кандидата `b9e6360e...` Builder **не заявляет визуальный PASS** и
не добавлял Browser Use: независимая визуальная приёмка (Browser Use, admin,
Telegram simulator) выполняется отдельным не-авторским исполнителем B2.
Пакет `scripts/launch_stand.py`, `scripts/render_web_visuals.py`,
`scripts/render_telegram_cards.py` переиспользуем для нового кандидата;
исполнитель может дописать свои результаты в `json/` и `png/`.

## Честные границы

- Официальный Telegram-клиент, реальные Telegram/Stars и production не
  проверялись; live-проверка и независимое ревью/визуальная приёмка остаются
  за Reviewer/Orchestrator/non-authoring executor.
- Для нового кандидата визуальные артефакты не обновлялись и визуальный PASS
  не заявляется (B2).
- Остаточные non-blocking fallback-ветки Web-истории (`shopOrderAmountLabel`)
  сохранены для старых payload без новых полей и не переделывались; avatar
  quote display переведён на канонический `order_price_display`.
- Версия не поднималась, деплой не выполнялся, AGENTS.md/workflow DB/очередь
  не изменялись, задача в workflow не отмечалась.
- Все 20 падающих тестов целевых прогонов — базовые (подтверждено на чистой
  архивной копии базы); новых падений в затронутой области нет.
