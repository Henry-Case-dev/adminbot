# RESULT — MODERATION-RELEASE-INTEGRATION-01 (349), кандидат `574df719d`

Не-авторский исполнитель визуальных доказательств, 2026-12-14. Только чтение
продуктового кода, тестов, очереди и production; запись только в
`evidence/moderation-release-integration-349/**`. Деплой, реальный Telegram,
Stars и браузер владельца не использовались; задача workflow не менялась.

## Точная привязка

- Кандидат (integration, продукт): `574df719dcb18626f828e258c708552105e5e026`
- Дерево кандидата: `43074a2a32bef6640a337727af7642261c121f6e`
- Версия продукта: `2.58.348` (без бампа; `config/settings.py APP_VERSION`)
- Ветка/worktree: `evidence/moderation-release-integration-349` /
  `/scratch/worktrees/b09e23f3a1543f6e/MODERATION-RELEASE-INTEGRATION-349-EXEC`
- В кандидат включены: media-scope (`9b25333a9`, `ae9d681db`), numeric-target
  continuation (`47c75fefd`), tiered avatar first-confirm (`19aa819fb`),
  retention fix (`40553fdcc`)
- Идентичность и хеши: `IDENTITY.json`, `identity.txt`, `SHA256SUMS`,
  `source_equivalence.json`, `checks/product_identity.txt`

## Закрытие замечаний Reviewer (старый кандидат 1fa059a40)

### B1 — первое подтверждение тарифного аватара (исправлено в `19aa819fb`)

Проверено на реальных `handlers/shop_panel.py`, `services/shop_panel.py`,
`ShopPaymentService`, SQLite-хранилище заказов и виртуальном Telegram-транспорте
(`tests/test_shop_panel.py`); тарифы 1 час = 5 ★, 24 часа = 15 ★; клик по
реальной кнопке из отрендеренного превью в формате
`sp:c:<token>:<price>:<fingerprint>`:

- Участник: первый клик — без предупреждения «Условия изменились…»; ровно один
  счёт 15 ★; ровно один заказ `awaiting_payment` с `actual_price_xtr=15` и
  сохранённым resolved `tier_id`; результат «Ожидаю оплату.».
- Владелец: первый клик — без предупреждения; 0 счетов; один заказ
  `authorized_unpaid` / `admin_bypass`; постановка в очередь; результат
  «Запущено».
- Негативные устаревшие клики:
  - цена 15→16: `show_alert=true`, «Условия изменились. Проверьте новую
    карточку и подтвердите ещё раз. Звёзды не списаны.», 0 заказов/счетов,
    обновлённая карточка с ценой 16 и новым callback;
  - изменён `tier_id`: `show_alert=true`, «Услуга временно недоступна: этот
    тариф больше недоступен.», 0 заказов/счетов;
  - изменён срок тарифа 24ч→2ч: `show_alert=true`, «Условия изменились…»,
    0 заказов/счетов.
- Отмена тарифного аватара (участник и владелец): 0 заказов, 0 счетов,
  терминальный текст «Оформление отменено.».
- Поручение (как ранее): участник 50 ★ — один счёт и `awaiting_payment`;
  владелец — 0 счетов, `authorized_unpaid`/`admin_bypass`, 1 задача в очереди;
  отмена участника/владельца — 0 заказов/счетов.
- Итог рендера: 13 карточек × 2 ширины (360×1024, 1024×1024) = 26 PNG;
  Playwright 26/26 PASS; проверки состояния 35/35 PASS (`panel/checks.json`,
  `panel/cards.json`).

### B2 — независимый Browser Use для web/Mini App отказа

- Playwright-прогон на реальном стенде: main 320/390/1280 и compact 390 —
  4/4 PASS; 12 PNG (`web/png/`), включая модалку аватара.
- **Независимый Browser Use** (MCP `browser_exec`/`browser_screenshot`,
  собственный Chromium на временном профиле, не Playwright) на отдельном
  свежем стенде: main 1280×900, main 390×844, compact 390×844 — **3/3 PASS,
  по 25/25 проверок**; 6 сырых PNG, `web/browser_use/results.json`,
  `web/browser_use/raw_exec_log.json`, сценарий
  `scripts/browser_use_web_scenario.py`.
- В каждом прогоне: HTTP 200 `status=offer_unavailable`,
  `reason=schedule_unreachable`; видимое уведомление `[data-shop-checkout-notice]`
  (`role=status`) совпадает с `message` ответа: «Срок расписания уже не
  совпадает с планом: успевает 1 из 3 запусков. Подтвердите обновлённое
  расписание — звёзды не списаны.», модалка остаётся открытой, кнопка
  подтверждения активна; нет overflow страницы/body/узлов, нет обрезанных
  кнопок, нет внутренних токенов/hex ID; заказ остаётся `quoted`,
  `payment=null`, 0 счетов, пустой ledger, баланс 0; planner вызван с
  естественным текстом задачи «Напоминай каждые 2 минуты, 3 раза».

## Scope 1 — `Telegram: оформление модерации, цель бана и ограничения медиа`

- `moderation/`: 9 карточек (whole-media, photo-only, photo-video ×
  preview/confirm/result) × 2 ширины = 18 PNG, 18/18 PASS.
  - Whole-media preview/confirm/result: real-L1 S5 p2 факты (@u6003/Сергей,
    2 дня, 75 ★, голоса 3/0, эффект применён, до 16.12.2026 11:38 UTC),
    отрендерены текущим кодом 574; нормализованное содержимое совпадает со
    старыми карточками 348 (`all_whole_media_content_equal=true`). Превью
    дополнительно сверено точным совпадением с текущим `intake_view`.
  - Photo-only и photo-video превью: свежий проход реального panel handler +
    durable `ShopModerationIntake` preview (75 ★, 2 дня): «Запретить @u6003
    отправлять только фото на 2 дня?», «…только фото и видео…»; общий случай —
    «…отправлять медиа…».
  - Confirm: текущий `ShopVoteLifecycle._send_control` +
    `moderation.build_intent`/`build_question`; вопрос опроса называет только
    выбранные виды; условия 75 ★; кнопка «Отменить предложение».
  - Result: текущий `_result_facts`/`_render_factual_fallback` + `telegram_markup`:
    «Действие: Запрет только фото.», «Запрет только фото и видео.» (общий —
    «Запрет медиа»), цель/срок/окончание/голоса.
- `moderation/ban_unban/`: 4 карточки × 2 ширины = 8 PNG, 8/8 PASS.
  - Finite ban (1 час) и indefinite ban: свежий проход реального panel handler +
    durable intake preview для цели @u6003 (owner-free, «Начать голосование»,
    «Изменить», «Отмена»).
  - Unban preview: существующая захваченная карточка продукта
    (`moderation-owner-ban-347-r2`) сверена текущим `intake_view` (текст/кнопки
    совпадают); unban result: существующий захваченный результат с фиксацией
    хешей рендереров (изменения media scope путь разбана не затрагивают).

## Что переиспользовано и что отрендерено заново

- Заново на 574: вся панель (аватар/поручение), все карточки модерации,
  свежие превью конечного/бессрочного бана, все Playwright-рендеры web и
  модалки аватара, все независимые Browser Use рендеры web.
- Переиспользовано: real-L1 факты S5 p2 (`source_facts/moderation_s5_p2.json`,
  хеши записаны), сырьё unban (`evidence/moderation-owner-ban-347-r2`),
  закоммиченный web-стенд (`evidence/epic-lp-final-release/rendered/_exec/server_stack.py`).
- Старые скриншоты 1fa/348 не используются как доказательство кандидата.

## Честные ограничения

1. Все Telegram-карточки — локальные Chromium-реконструкции фактических текста
   и кнопок продукта с явной пометкой; это не официальный клиент Telegram;
   реальные доставка Telegram/Stars/деплой не выполнялись. В локальном HTML
   `⭐` отображается как `★` из-за отсутствия emoji-шрифта; в JSON продукта
   сохранён `⭐`.
2. Панель: виртуальный Telegram-транспорт (`FakeBot/FakeCallback/FakeMessage`)
   + реальные обработчики/сервис/SQLite. Фактическое `setMyProfilePhoto` и
   исполнение директивы поручения не запускались; для владельца подтверждена
   реальная постановка в очередь и статус `authorized_unpaid`.
3. Web-стенд: реальные приложение/роутеры/сервис/хранилище/каталог/ACL;
   внешние Telegram/Stars/настройки и planner (LLM) симулированы; Browser Use
   использует собственный локальный headless Chromium, не WebView Telegram;
   реальная оплата не проводилась.
4. Модерация: фото-only/фото+видео confirm/result получены реальными
   рендерерами кандидата на контролируемых фикстурах голосования (75 ★,
   2 дня, 3/0, применено) и реальном `build_intent`; новых live-LLM или live
   голосований на 574 не было. Whole-media — существующие real-L1 факты S5 p2.
5. Исполнитель не менял workflow-задачу и не выполнял деплой.
