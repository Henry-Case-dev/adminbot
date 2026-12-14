# SHOP-PRICE-DISPLAY-349-01 B2 — независимое визуальное evidence

Не-авторский исполнитель B2 (visual evidence executor). Проверялся точный
продуктовый кандидат
`b9e6360e8d07b88ba7f5a451f81018a08b91360d`
(tree `69c6993fa95dfdbdb69280ebea7c5bef77c325aa`), ветка
`fix/shop-price-display-349-2026-12-14`, база
`6c8a4bd01d944669ba9bde8f729184904909be52`.

Фактический checkout для прогонов — evidence-ветка
`evidence/shop-price-display-349-visual`, HEAD
`071510dd852c70e4b075abf439578a48887d5f23`
(tree `b1af010ff18aafffdc8ac0c6ba00cf7e26151adc`). Коммит `071510dd`
содержит только evidence/log-изменения `evidence/shop-price-display-349-01/**`;
продуктовый код и тесты идентичны кандидату `b9e6360e`
(`git diff b9e6360e 071510dd` — 11 файлов, все под
`evidence/shop-price-display-349-01/`). Полная привязка — в `identity.json`.

Владельческие источники:
`plans/owner_inputs/2026-12-14-living-personality-priorities-plan.md` §2 и
`plans/owner_inputs/2026-12-14-price-tariff-consistency-amendment.md`.

## Итог

| Поверхность | Инструмент | Проверки | Скриншоты | Вердикт |
|---|---|---:|---:|---|
| Web/Mini App stand | Playwright Chromium | 636/636 | 61 PNG | PASS |
| Web/Mini App stand | независимый MCP Browser Use (`browser_exec`, свой Chromium, не Playwright) | 579/579 | 63 PNG | PASS |
| Telegram-панели | `virtual_telegram_sim` + реальный Dispatcher/handlers/service/SQLite + `tools/virtual_sim_viewer` | 103/103 | 12 PNG | PASS |

Всего 1318/1318 проверок без провалов; 136 PNG. При этом обнаружен отдельный
реальный дефект админ-редактора (ниже), он зафиксирован и не скрывается.

## Web/Mini App (Playwright и независимый Browser Use)

Стенд — локально поднятый реальный `web.app.create_app`: настоящие шаблон,
`app.js`, `app.css`, shop-роутеры, `ShopPaymentService`,
`ShopModerationIntake`, `OrderService`, SQLite-заказы/сессии/голоса. На
границе симулированы только внешние зависимости: Telegram Bot API/членство,
успешный платёж Stars, внешнее хранилище `chat_params`, внешние
`bot_settings` (глобальный конфиг), L1-модель намерения (детерминированная
заглушка), внешний task-planner, внешнее состояние ограничений Telegram
(цель без активного ограничения), очередь/гранты эффектов. Конфигурация
витрины — синтетическая (`raw/stand-config.json`): task 500★; модерация
111/555/777/3333★; мут бесплатно до 1 дня; запрет медиа бесплатно до 3 дней;
бан по тарифам; разбан 321★; кик 0; удаление новых сообщений disabled;
удаление одного сообщения disabled/цена 0; `personality_vote` disabled.

Проверено на 1280×900, 390×844 и 320×640 для владельца и обычного участника
(отдельные свежие прогоны Playwright и Browser Use):

- витрина: task `500 ★` + одно `Для вас бесплатно` у владельца и только
  `500 ★` у участника; сетка модерации `111/555/777/3333 ★`; раскрытые
  условия действий (`Мут — Бесплатно до 1 дня, далее по тарифам`,
  `Запрет медиа — Бесплатно до 3 дней, далее по тарифам`, `Бан — По тарифам`,
  `Разбан — 321 ★`, `Кик — Бесплатно`, `Снятие мута — Бесплатно`);
  отсутствие disabled-позиций (`Удаление новых сообщений`,
  `Удаление одного сообщения`, `Снятие запрета медиа`) и
  `personality_vote`; реальные цены личности (от 200★), аватара (от 150★),
  генераций (750★); нет горизонтального overflow/обрезки кнопок/внутренних
  токенов;
- checkout/preview: task у владельца (`500 ★`, `Для вас бесплатно`,
  admin_bypass, payable 0, без счёта) и участника (`500 ★`, счёт 500★);
  модерация бан 1 день: владелец — `Стоимость: 555 ★.` + `Для вас бесплатно · 0 ★`,
  CTA `Начать голосование`, заказ `555 ★` list / 0 actual / admin_bypass / без
  счёта; участник — `555 ★`, payable 555, CTA `Оплатить 555 ★`, счёт 555★;
  мут 1 день — `Бесплатно. Решает голосование.` без owner-label у обоих;
  личность/аватар/генерации у владельца — реальный тариф + одна метка
  `Для вас бесплатно`; смена публичного тарифа 555→999 после preview
  владельца: старая карточка отклонена без заказа/счёта, preview обновлён на
  `999 ★` + `Для вас бесплатно · 0 ★`, повторное подтверждение создаёт заказ
  999/0; история/активные заказы сохраняют замороженный снимок 555 после
  изменения каталога (UI «Покупки»/«Активные» + API `price_display_label`);
- админ-область: disabled `Личность через голосование` видна в таблице как
  `Выключен` и открывается в редакторе (чекбокс снят); глобальный и чатовый
  редакторы: наследование (`Общая настройка (наследуется)…`) визуально
  отличается от локального override (`Настройка этого чата…`, кнопка
  «Вернуть общую настройку»), явный 0/бесплатно отличается от invalid/missing
  (`Ошибка конфигурации`, `Цена не прочитана…`, Save заблокирован) и от
  ошибки ввода; сохранение/повторное открытие/reload сохраняют значение
  (глобально image_generation 750→777; чатовый task 500→0/free, глобальное
  500 не изменилось; для участника и владельца 0/free — действительно
  бесплатно без owner-label); в управлении нет `Для вас бесплатно`;
  проверены desktop/390/320, отсутствие overflow/обрезки.

Скриншоты: `png/web-*.png`, `png/miniapp-*.png` (Playwright, full-page) и
`png/browseruse-*.png` (Browser Use, viewport). Результаты:
`json/playwright_checks.json`, `json/browseruse_checks.json`. Сырые логи:
`raw/playwright-network.jsonl`, `raw/playwright-console.json`,
`raw/browseruse-log.txt`, `raw/browseruse-events.json`.

## Telegram-панели (существующий симулятор + локальный renderer)

Три прогона через `tests/support/virtual_telegram_sim.py` (реальный
`aiogram.Dispatcher`, `handlers/shop_panel`, `ShopPaymentService`,
`ShopCatalog`, SQLite/virtual transport, `virtual_telegram_log`) и
`tools/virtual_sim_viewer/render.py` (локальный read-only просмотрщик; это
**симуляция, не официальный клиент Telegram**):

- `telegram-owner-main`: владелец — home, карточка task (`500 ⭐`, одна
  строка `Для вас бесплатно`), preview task (`Стоимость: 500 ⭐`,
  `Для вас бесплатно · 0 ⭐`, без оплаты Stars), карточка модерации с
  динамическими условиями и тарифными кнопками;
- `telegram-member-main`: участник — те же карточки без owner-label
  (`500 ⭐`, `Оформить — 500 ⭐`, `Подтвердить и оплатить`);
- `telegram-grouped-personality`: дополнительный сценарий с включённой
  `personality_vote` для проверки утверждённой группировки: home → `Личность`
  → `Изменить сразу` + `Через голосование` (основная конфигурация с
  выключенной `personality_vote` отдельно проверяет отсутствие продукта в
  home).

Во всех прогонах проверены: отсутствие disabled-продукта в home (основная
конфигурация), точные тексты/подписи кнопок/callback-лейблы, отсутствие
дублирования `Для вас бесплатно` на карточку/preview, отсутствие внутренних
токенов, отсутствие horizontal overflow в локальном renderer на 1280×900 и
360×1024. Скриншоты: `png/telegram-*.png` (full page и transcript-кроп,
desktop + mobile 360). Сырые run-файлы (`run.json`, `summary.json`,
`events.jsonl`, `final_state.json`, `timeline.md`) — в
`raw/telegram-sim-runs/<run_id>/`.

Ограничение шрифта локального headless Chromium: в PNG символ Telegram-звезды
`⭐` показан как `★`, современные emoji-пиктограммы могут отображаться
квадратами; точный исходный текст сервера (включая `⭐` и emoji) сохранён в
`json/telegram_simulator_checks.json` (`captured_views`) и событиях прогона.
Это ограничение локального шрифта, а не изменение продукта.

## Обнаруженный реальный дефект (не исправлялся)

**Сохранение редактора цены `image_generation` в области чата через реальный
UI падает с HTTP 422 `Технический resume-флаг остаётся глобальным.`**
(`web/app.js` `shopAdminBuildSaveBody` всегда отправляет
`resume_pending: true`, а backend `web/api/shop.py` отклоняет
`resume_pending` при `chat_id != null`). Воспроизведено независимо в
Playwright и Browser Use; в глобальной области сохранение/переоткрытие/reload
`image_generation` работает; для требуемой проверки inheritance/override
сохранение/reload в области чата проверено на товаре `task` (работает).
Дефект относится к затронутой поверхности админ-редактора магазина и
передан как находка; non-authoring executor его не исправлял.
Evidence: `png/web-owner-1280-admin-image-chat-save-error.png`,
`png/browseruse-web-owner-1280-admin-image-chat-save-error.png`,
`raw/playwright-network.jsonl` (строка 422 с телом запроса).

## Границы и честные пробелы

- Официальный клиент Telegram, реальные Telegram/Stars и production не
  проверялись; live-проверка, независимое ревью и доставка остаются за
  Reviewer/Orchestrator/DevOps. Production не затрагивался.
- Telegram-панели — локальная детерминированная симуляция (frozen task
  planner/effect registry, внешние границы), отрендеренная существующим
  локальным просмотрщиком; это не скриншот официального клиента.
- Browser Use — локальный Chromium MCP-сервера (не Playwright), независимая
  реализация сценариев; размеры 1280×900, 390×844, 320×640. Playwright
  дополнительно даёт full-page снимки тех же размеров.
- В `raw/playwright-console.json` 73 `error`-записи от несвязанных
  boot-эндпоинтов изолированной админки (`/api/memory/*`, `/api/chat_lore/*`
  503); shop-запросы проходят с 200/ожидаемым 422, `page_errors` пуст.
- В сырых данных Browser Use синтетические `initData`/hash отредактированы
  (`<redacted>`); в Playwright сети/консоли `initData`/hash также
  замаскированы. Реальных секретов и production-данных в пакете нет.
- Продуктовый код, тесты и существующий пакет
  `evidence/shop-price-display-349-01/**` не изменялись; workflow-задача не
  отмечалась.

## Воспроизведение

```bash
# 1) стенд (реальные app/роутеры/сервисы/SQLite; внешние границы симулированы)
/home/node/.venvs/adminbot/bin/python evidence/shop-price-display-349-visual/scripts/launch_stand.py \
  --worktree /scratch/worktrees/b09e23f3a1543f6e/SHOP-PRICE-DISPLAY-349-VISUAL \
  --root /tmp/opencode/shop-price-display-349-visual/stand-pw --port 47961

# 2) Playwright проверки
/home/node/.venvs/adminbot/bin/python evidence/shop-price-display-349-visual/scripts/playwright_checks.py \
  --meta /tmp/opencode/shop-price-display-349-visual/stand-pw/meta.json \
  --out evidence/shop-price-display-349-visual

# 3) Browser Use: отдельный свежий стенд на 47962 + MCP browser_exec:
#    exec(scripts/browseruse_checks.py) с BU_META/BU_OUT на этот пакет

# 4) Telegram simulator + существующий local renderer
/home/node/.venvs/adminbot/bin/python evidence/shop-price-display-349-visual/scripts/telegram_simulator.py
```

Скрипты: `scripts/launch_stand.py`, `scripts/playwright_checks.py`,
`scripts/browseruse_checks.py`, `scripts/telegram_simulator.py`. Краткие
итоги — в `checks/`. Контрольные суммы всех файлов пакета — в
`SHA256SUMS`.
