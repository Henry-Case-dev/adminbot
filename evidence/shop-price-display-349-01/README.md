# SHOP-PRICE-DISPLAY-349-01 — единый коммерческий показ цен магазина

Кандидат продукта: `35c847d4a72ee55dec479b60f364588fbdb2e4a5`
(tree `6d90cb5e3c51715625699ccdce87d7dfefadb155`), база:
`6c8a4bd01d944669ba9bde8f729184904909be52`, ветка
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
пересчёта по текущему каталогу.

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

Новые RED/GREEN-регрессии: `tests/test_shop_price_display_349_01.py`
(5 тестов; RED на чистой копии базы: 5 failed, 0 passed — `logs/red-base-new-tests.log`;
GREEN на кандидате: 5 passed — `logs/green-new-tests.log`).

Целевые прогоны кандидата:
- `logs/green-affected-tests.log`: 240 passed (новые тесты + затронутые
  shop/owner/avatar/panel/visual/moderation tests).
- `logs/targeted-shop-moderation-commercial.log`: **2600 passed, 5 failed** —
  все 5 падают одинаково на чистой базе (`logs/base-identical-failures.log`):
  `test_moderation_durable_slice_corrective.py::test_executor_never_sends_a_telegram_term_above_the_window`,
  `test_moderation_interaction_live_01.py::test_bot_mention_with_reply_target_uses_named_participant`,
  `test_moderation_interaction_live_220.py::test_real_dispatcher_ordinary_reply_to_panel_gets_direct_answer`,
  `test_moderation_interaction_live_230.py::test_param_drift_with_same_panel_falls_to_direct`,
  `test_moderation_interaction_live_230.py::test_no_progress_restores_durable_params_for_next_preview`.
- `logs/targeted-avatar-generation-web.log`: **423 passed, 15 failed** — все 15
  падают одинаково на чистой базе (тот же `logs/base-identical-failures.log`):
  1 docs-тест Brotli, 13 устаревших JS-unit проверок не-магазинных модулей,
  1 устаревший пин размера REGISTRY в parity-smoke.
- `logs/js-shop-tests.log`: 8 JS-файлов магазина/модерации — OK.
- Проверена парность REST/Telegram проверок: расхождений отображаемой и
  фактической суммы нет; владелец платит 0, обычный участник — настроенную
  цену (виртуальный Stars-платёж через реальную границу `handle_successful_payment`).

## Визуальные evidence

- `png/telegram-*.png` (5 шт.) — **локальная HTML-реконструкция точного
  серверного текста/кнопок** `panel.product_view`/`preview_view` (не официальный
  клиент Telegram; для локального шрифта `⭐` показан как `★`, точный текст —
  в `json/telegram_views.json`). Показаны: поручение 500★ владельцу/участнику,
  preview владельца, витрина модерации владельца/участника с реальной сеткой и
  условиями действий.
- `png/web-*-{1280,390}-*.png`, `png/miniapp-*-*.png` — сквозные скриншоты
  Playwright Chromium локального поднятого стенда (реальный FastAPI/шаблон/
  `web/app.js`, внешние Telegram/Stars/chat_params симулированы; не официальный
  клиент Telegram): витрина владельца и обычного участника, отключённый
  «Личность через голосование» отсутствует, итоговая цена поручения 500★ +
  «Для вас бесплатно» у владельца и только 500★ у участника, раскрытые условия
  модерации и реальные цены тарифов. Все проверки `web_visual_checks.json`: PASS
  (desktop 1280×900 и mobile 390×844, Web и Mini App `/web/shop`).
- Исходники `app.js/index.html/app.css` в evidence не копировались; их
  контрольные суммы и метаданные — в `identity.json`, `json/stand-meta.json`.

## Честные границы

- Официальный Telegram-клиент, реальные Telegram/Stars и production не
  проверялись; live-проверка и независимое ревью остаются за Reviewer/Orchestrator.
- Browser Use в этом контейнере не запускался; Playwright-скриншоты и
  JSON-проверки совместимы с последующей независимой проверкой.
- Версия не поднималась, деплой не выполнялся, AGENTS.md/workflow DB/очередь
  не изменялись.
- Все 20 падающих тестов целевых прогонов — базовые (подтверждено на чистой
  архивной копии базы); новых падений в затронутой области нет.
