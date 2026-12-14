# SHOP-PRICE-DISPLAY-349-01 B2 — follow-up визуальная проверка исправления

Не-авторский исполнитель B2 (visual evidence executor). Проверялся точный
новый продуктовый кандидат
`a48715b03cea9eceaf89a5d4393fcff6b9f81076`
(tree `899580663f390de8330dc1304f39c4986e284a99`), ветка
`fix/shop-price-display-349-2026-12-14`, parent
`071510dd852c70e4b075abf439578a48887d5f23`, база
`6c8a4bd01d944669ba9bde8f729184904909be52`.

Работа выполнена в новом worktree
`/scratch/worktrees/b09e23f3a1543f6e/SHOP-PRICE-DISPLAY-349-VISUAL-FIX`
на ветке `evidence/shop-price-display-349-visual-fix` (checkout на `a48715b`).
Продуктовый код и тесты не изменялись; изменён только пакет
`evidence/shop-price-display-349-visual/**`. Предыдущий раунд на старом
кандидате `b9e6360e...` сохранён в старом worktree/ветке только как
историческая справка.

Кандидат `a48715b` — исправление дефекта предыдущего раунда:
`fix(shop): omit resume flag on chat-scope image save` (изменены
`web/app.js`, `web/index.html`, `web/api/shop.py`, тесты
`tests/js/shop_chat_config_web_test.js`, `tests/test_shop_web.py`).
Полная привязка — в `identity.json`.

Владельческие источники:
`plans/owner_inputs/2026-12-14-living-personality-priorities-plan.md` §2 и
`plans/owner_inputs/2026-12-14-price-tariff-consistency-amendment.md`.

## Итог

| Поверхность | Инструмент | Проверки | Скриншоты | Вердикт |
|---|---|---:|---:|---|
| Web/Mini App stand | Playwright Chromium | 670/670 | 66 PNG | PASS |
| Web/Mini App stand | независимый MCP Browser Use (`browser_exec`, свой Chromium, не Playwright) | 612/612 | 68 PNG | PASS |
| Telegram-панели | `virtual_telegram_sim` + реальный Dispatcher/handlers/service/SQLite + `tools/virtual_sim_viewer` | 103/103 | 12 PNG | PASS |

Всего **1385/1385 проверок PASS**, **146 PNG**. Все три набора полностью
перезапущены на новом кандидате `a48715b` — прежние PNG/JSON/логи не
переиспользовались как текущие. Новых дефектов не обнаружено.

## Подтверждение исправления предыдущего дефекта

Ранее (кандидат `b9e6360e`) сохранение цены `image_generation` в области
чата через UI падало с HTTP 422 `Технический resume-флаг остаётся
глобальным.` из-за безусловной отправки `resume_pending`.

На кандидате `a48715b` подтверждено независимо в **Playwright** и
**Browser Use**:

- редактор `image_generation` в области чата открывается; чекбокса
  `resume_pending` нет (`data-shop-admin-image-resume` отсутствует),
  вместо него показано пояснение «Продолжение исходного запроса
  настраивается в общих настройках бота.» (`data-shop-resume-global-only`);
- сохранение цены `0`/free успешно: `POST /api/shop/admin/catalog/image_generation`
  в области чата возвращает **200**, показано «Настройки сохранены.», ошибки
  422 нет; в запросе отсутствует `resume_pending`;
- после сохранения и повторного открытия/reload: цена `0`/«Бесплатно»,
  источник «Настройка этого чата. Действует: бесплатно.», кнопка «Вернуть
  общую настройку», унаследованные `Размер пакета = 5` и
  `Бесплатно в сутки = 1` сохранены; в чатовом overview
  `image_generation.price_xtr = 0`, `price_state = configured`,
  `image_billing` pack_size=5/free_daily=1/stars_enabled=true/resume_pending=true;
- глобальный overview/настройки не изменились (глобальная цена остаётся
  `777 ★` после глобального редактирования 750→777, `image_billing`
  идентичен до/после чатового сохранения);
- глобальный редактор `image_generation` по-прежнему имеет чекбокс
  `resume_pending` и сохраняет/переоткрывает цену 777;
- чатовый override `task` (наследование 500 → явный 0/free → reload,
  глобальное 500 не изменилось) продолжает работать; disabled
  `Личность через голосование` видна в админке, различие
  inheritance/override, invalid/missing/0 и отсутствие owner-free в
  управлении сохранены; проверено на 1280×900, 390×844, 320×640.

Старые скриншоты дефекта заменены fixed-state скриншотами:
`png/web-owner-1280-admin-chat-image-inherit.png`,
`web-owner-1280-admin-chat-image-free.png`,
`web-owner-1280-admin-chat-image-free-reopen.png`,
`web-owner-1280-admin-chat-image-free-reload.png`,
`web-owner-390-admin-chat-image-free.png`,
`web-owner-320-admin-chat-image-free.png` и аналогичные
`png/browseruse-web-owner-*-admin-chat-image-*.png`. В
`raw/playwright-network.jsonl` зафиксирован чатовый POST со статусом 200 и
без `resume_pending`.

## Web/Mini App (полный перезапуск на новом кандидате)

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
в обоих драйверах:

- витрина: task `500 ★` + одно `Для вас бесплатно` у владельца и только
  `500 ★` у участника; сетка модерации `111/555/777/3333 ★`; раскрытые
  условия действий (`Мут — Бесплатно до 1 дня, далее по тарифам`,
  `Запрет медиа — Бесплатно до 3 дней, далее по тарифам`, `Бан — По тарифам`,
  `Разбан — 321 ★`, `Кик — Бесплатно`, `Снятие мута — Бесплатно`);
  отсутствие disabled-позиций и `personality_vote`; реальные цены личности
  (от 200★), аватара (от 150★), генераций (750★); нет горизонтального
  overflow/обрезки кнопок/внутренних токенов; Web `/web/#/shop` и Mini App
  `/web/shop`;
- checkout/preview: task у владельца (`500 ★`, `Для вас бесплатно`,
  admin_bypass, payable 0, без счёта) и участника (`500 ★`, счёт 500★);
  модерация бан 1 день: владелец — `Стоимость: 555 ★.` +
  `Для вас бесплатно · 0 ★`, CTA `Начать голосование`, заказ 555 list / 0
  actual / admin_bypass / без счёта; участник — `555 ★`, payable 555, CTA
  `Оплатить 555 ★`, счёт 555★; мут 1 день — `Бесплатно. Решает голосование.`
  без owner-label; личность/аватар/генерации у владельца — реальный тариф +
  одна метка `Для вас бесплатно`; stale-смена публичного тарифа 555→999
  после preview владельца: старая карточка отклонена без заказа/счёта,
  preview обновлён на `999 ★` + `Для вас бесплатно · 0 ★`, повторное
  подтверждение создаёт заказ 999/0; история/активные заказы сохраняют
  замороженный снимок 555 после изменения каталога (UI + API
  `price_display_label`);
- админ-область: исправленное сохранение `image_generation` в области чата
  (см. выше), глобальный редактор с `resume_pending` (750→777,
  save/reopen/reload), disabled `Личность через голосование` видна как
  `Выключен` и открывается в редакторе, наследование vs локальный override,
  явный 0/free vs invalid/missing vs ошибка ввода, отсутствие owner-free в
  управлении, сохранение/переоткрытие/reload на 1280/390/320 без overflow и
  обрезки.

Скриншоты: `png/web-*.png`, `png/miniapp-*.png` (Playwright, full-page) и
`png/browseruse-*.png` (Browser Use, viewport). Результаты:
`json/playwright_checks.json`, `json/browseruse_checks.json`. Сырые логи:
`raw/playwright-network.jsonl`, `raw/playwright-console.json`,
`raw/browseruse-log.txt`, `raw/browseruse-events.json`.

## Telegram-панели (полный перезапуск на новом кандидате)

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

Проверены точные тексты/подписи кнопок/callback-лейблы, отсутствие
дублирования `Для вас бесплатно`, отсутствие внутренних токенов и
horizontal overflow в локальном renderer на 1280×900 и 360×1024.
Скриншоты: `png/telegram-*.png` (full page и transcript-кроп, desktop +
mobile 360). Сырые run-файлы — в `raw/telegram-sim-runs/<run_id>/`.

Ограничение шрифта локального headless Chromium: в PNG символ Telegram-звезды
`⭐` показан как `★`, современные emoji-пиктограммы могут отображаться
квадратами; точный исходный текст сервера сохранён в
`json/telegram_simulator_checks.json` (`captured_views`) и событиях прогона.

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
- В `raw/playwright-console.json` есть error-записи от несвязанных
  boot-эндпоинтов изолированной админки (503); shop-запросы проходят с
  ожидаемыми 200/422 (исправленный чатовый image-save — 200), `page_errors`
  пуст.
- В сырых данных Browser Use синтетические `initData`/hash отредактированы
  (`<redacted>`); в Playwright сети/консоли `initData`/hash также
  замаскированы. Реальных секретов и production-данных в пакете нет.
- Продуктовый код, тесты и старый пакет в старом worktree не изменялись;
  workflow-задача не отмечалась.

## Воспроизведение

```bash
# 1) стенд (реальные app/роутеры/сервисы/SQLite; внешние границы симулированы)
/home/node/.venvs/adminbot/bin/python evidence/shop-price-display-349-visual/scripts/launch_stand.py \
  --worktree /scratch/worktrees/b09e23f3a1543f6e/SHOP-PRICE-DISPLAY-349-VISUAL-FIX \
  --root /tmp/opencode/shop-price-display-349-visual-fix/stand-pw --port 47961

# 2) Playwright проверки
/home/node/.venvs/adminbot/bin/python evidence/shop-price-display-349-visual/scripts/playwright_checks.py \
  --meta /tmp/opencode/shop-price-display-349-visual-fix/stand-pw/meta.json \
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
