# EPIC-LP-RELEASE-350-VISUAL — combined-candidate visual evidence

Не-авторский executor визуальных доказательств для B1 (недостающая
combined visual acceptance). Проверялся точный release candidate
`960994a0fb644d9ddc4b6ac8933ccc6e446f7f2d` (tree
`c885277d53b03e629f66026a45f2de7ae50046b2`), лежащий поверх code candidate
`8046e01ad2fad570649790e4c6afbca259930318` (tree
`4fb3ff7243f0623f17539c45dd32cf70ed1d3d28`), версия `2.58.350`.

Работа выполнялась только в
`/scratch/worktrees/b09e23f3a1543f6e/EPIC-LP-RELEASE-350-VISUAL` на ветке
`evidence/epic-lp-release-350-visual`. Продуктовый код, тесты, другой
evidence, workflow и production не изменялись. Изменены только новые файлы
`evidence/epic-lp-release-350-visual/**` и исправлена опечатка в документах
`evidence/epic-lp-release-350-01/**` (см. ниже). Точная привязка, product/UI
хеши — в `identity.json` и `checks/identity.txt`.

## Итог

| Поверхность | Инструмент | Проверки | PNG | Вердикт |
|---|---|---:|---:|---|
| Web/Mini App stand | Playwright Chromium | 698/698 | 70 | PASS |
| Web/Mini App stand | независимый MCP Browser Use (свой Chromium, не Playwright) | 643/643 | 72 | PASS |
| Telegram populated group + local viewer | real Dispatcher/handlers/services/SQLite + `virtual_telegram_sim` + `virtual_sim_viewer` | 230/230 | 32 | PASS |
| Telegram price/moderation panels + local viewer | тот же стенд/viewer | 103/103 | 12 | PASS |
| **Всего** | | **1674/1674** | **186** | **PASS** |

Все 11 записей симулятора (`json/telegram_combined_checks.json` — 8,
`json/telegram_simulator_checks.json` — 3) имеют verdict PASS. Это
**локальная симуляция**, не официальный клиент Telegram. Новых дефектов
combined-кандидата не обнаружено; `observed_defects=[]` в обоих JSON.

## Проверенное покрытие (4 scope)

### 1. Telegram-магазин, Web и Mini App: настроенная/действующая/фактическая цена, owner-free, отключённые товары

- Локально поднятый реальный `web.app.create_app`: настоящие шаблон,
  `app.js`, `app.css`, shop-роутеры, `ShopPaymentService`,
  `ShopModerationIntake`, `OrderService`, SQLite. На границе симулированы
  только внешние Telegram/Stars/`chat_params`/L1-intent/`bot_settings`/
  moderation-restriction state; конфигурация витрины — `raw/stand-config.json`.
- Playwright и независимый Browser Use на `1280×900`, `390×844`, `320×640`,
  owner и обычный участник, `/web/#/shop` и `/web/shop`:
  - витрина: реальные цены (`task 500 ★`, личность от 200★, аватар от 150★,
    генерации 750★), сетка модерации `111/555/777/3333 ★`, условия действий
    (`Мут — Бесплатно до 1 дня...`, `Запрет медиа — Бесплатно до 3 дней...`,
    `Бан — По тарифам`, `Разбан — 321 ★`, `Кик — Бесплатно`,
    `Снятие мута — Бесплатно`), у owner ровно одна строка
    `Для вас бесплатно`, у участника её нет; disabled-позиции и
    `personality_vote` скрыты; нет overflow/обрезки кнопок/внутренних токенов;
  - personality/moderation checkout: реальный тариф и условия; owner-free
    `Для вас бесплатно · 0 ★` у владельца, payable/`Оплата звёздами Telegram`
    у участника; moderation preview 555/777 и подтверждение;
  - combined media-scope subset (`photo,video`): preview `только фото и видео`
    на 7 дней (777★) — owner `Стоимость: 777 ★. Для вас бесплатно · 0 ★`
    (без дубля метки), member payable 777★; бесплатный subset на сутки —
    `Бесплатно. Решает голосование.` без owner-label; в обоих драйверах;
  - stale смена тарифа 555→999: старый confirm отклонён без заказа/счёта,
    preview обновлён на 999★ + owner-free, повторное подтверждение создаёт
    заказ 999/0; история/активные заказы сохраняют замороженный снимок 555;
  - Telegram price panels (owner/member/grouped personality): цены, owner-free
    один раз, модерация с условиями/тарифами, disabled скрыты; combined
    moderation card/preview/confirm: `Запретить @u5005 отправлять только фото
    и видео на 7 дней?`, owner `Стоимость: 777 ⭐. Для вас бесплатно · 0 ⭐.
    Решает голосование.`/`Начать голосование` → `Запускаю голосование.`
    (заказ admin_bypass 777/0, без счёта); member `777 ⭐. При отклонении
    голосования — возврат.`/`Оплатить 777 ⭐` → `Ожидаю оплату. Счёт
    отправлен в чат.` (счёт 777); `personality_vote` и disabled-действия
    отсутствуют в карточках/кнопках; 1280×900 и 360×1024 viewer без overflow,
    обрезки кнопок и внутренних токенов.

### 2. Админка магазина: отключённые товары и управление ценами/чат-переопределениями

Проверено в обоих драйверах на 1280×900, 390×844, 320×640:

- чатовая область `image_generation`: чекбокса `resume_pending` нет,
  показано пояснение «Продолжение исходного запроса настраивается в общих
  настройках бота.»; сохранение цены `0`/free отправляет POST **200** без
  `resume_pending`, показывает «Настройки сохранены.», без 422; после
  reopen/reload цена `0`/«Бесплатно», источник «Настройка этого чата»,
  унаследованные `Размер пакета = 5` и `Бесплатно в сутки = 1` сохранены;
  глобальный overview/настройки не изменились (глобальная цена остаётся
  `777 ★`);
- глобальный редактор `image_generation` по-прежнему имеет чекбокс
  `resume_pending` и сохраняет/reopen 750→777;
- disabled `Личность через голосование` видна в админке как `Выключен` и
  открывается в редакторе; наследование vs чатовый override, явный 0/free vs
  invalid/missing vs ошибка ввода, отсутствие owner-free в управлении
  сохранены; нет overflow/обрезки кнопок/токенов.

### 3. Telegram: оформление услуги в населённом групповом чате

Сценарии combined populated-group симулятора (raw events/PNG в
`raw/telegram-sim-runs/*` и `png/telegram-combined-*.png`):

- **owner plain**: `/shop@adminbot` → «Личность» → prompt с каноническим
  вопросом; посторонний участник пишет в группе — черновик не тронут;
  обычное non-reply описание owner продолжает тот же draft через L1 один раз
  (duplicate delivery не создаёт второй обработки; L1 prompt содержит
  канонический вопрос, `service_id="personality"`, `relation="continue"`, без
  `Срок: 0 с`); Writer не отвечает; карточка подтверждения
  «Меняем личность на эту? … Всё верно?» с кнопками `Да`/`Изменить`/`Отмена`;
  `Да` → выбор тарифа; выбор суток → preview: `Стоимость: 500 ⭐`,
  `Для вас бесплатно · 0 ⭐` ровно один раз, `После подтверждения личность
  изменится.`; подтверждение → заказ `AUTHORIZED_UNPAID`/`admin_bypass`,
  500 list / 0 actual, без счёта, карточка результата «Запущено».
- **member reply-chain**: участник отвечает на живой prompt (Telegram
  non-forum `message_thread_id` root) описанием — продолжение pre-L1 без
  нового L1-вызова, тот же draft, duplicate delivery обработан один раз;
  посторонний участник, ответивший на prompt, получает обычный Writer-ответ,
  его сообщение не попадает в draft; карточка подтверждения и `Да`; preview
  `Стоимость: 500 ⭐`, без `Для вас бесплатно`, `Оплата звёздами Telegram.`,
  CTA `Подтвердить и оплатить`; подтверждение → заказ `awaiting_payment`,
  счёт 500, «Ожидаю оплату.».
- **посторонняя реплика того же покупателя** (`group-unrelated-writer`):
  обычный Writer-ответ «Норм, сам как?» при открытом черновике; черновик
  остаётся `awaiting_description`, без подтверждения/заказа/счёта;
- **отмена** (`group-cancel`): preview → `Отмена` → «Оформление отменено.»,
  кнопок нет, заказа/счёта нет;
- **expiry** (`group-expiry`): после `Да` истёк 30-секундный deadline выбора
  тарифа (controlled clock + `sweep_shop_windows`): результат `expired>=1`,
  draft возвращён в `awaiting_content_confirm` с сохранённым описанием,
  старый confirm отклонён без заказа/счёта; `/shop` показывает «Продолжить
  оформление», нажатие восстанавливает карточку подтверждения с тем же
  описанием;
- **forum isolation** (`group-forum-isolation`): черновик открыт в теме A;
  сообщение с описанием в теме B не перехватывается и не меняет draft;
  сообщение в теме A продолжает черновик темы A до подтверждения.

### 4. Различимые карточки магазина и обычного Writer в группе

В group-сценариях и transcript-рендере зафиксировано: shop-карточки/сообщения
магазина имеют inline-keyboard с `sp:` callback-кнопками и собственные
message_id; Writer-сообщения (ответ постороннему участнику и ответ
посторонней реплике покупателя) не имеют клавиатуры, имеют другой текст и
другой message_id; transcript рендерит оба типа сообщений раздельно, без
подмены/склейки.

## Наблюдения и дефекты

- Подтверждённых дефектов combined-кандидата `960994a0f` не обнаружено.
- Неблокирующее наблюдение существующей (не новой) копии: в preview
  `media_restrict` с тарифом 7 дней при `free_upto_seconds=3 дня` и
  `active_restriction_seconds=0` (свежая цель) в features-строке
  показывается «Ограничение продлится ещё на 7 сут. Общий оставшийся срок
  превысит бесплатные 3 сут.». Текст присутствует и в базовом дереве
  2.58.349 (`services/shop_moderation_intake.py`), не введён срезом
  2.58.350; цена/owner-free/payable/подтверждение корректны. Текст сохранён
  в `captured_views` и raw events, продукт не изменялся.
- В `raw/playwright-console.json` есть 83 error-записи `Failed to load
  resource: 503` от несвязанных boot-эндпоинтов изолированной админки;
  `page_errors=[]`, shop-потоки — ожидаемые 200/422 (исправленный чатовый
  image-save — 200).

## Честные границы

- Web/Mini App stand — локальный изолированный `create_app` с реальными
  шаблоном/JS/CSS/роутерами/сервисами/SQLite; внешние Telegram/Stars/
  `chat_params`/L1-модель/`bot_settings` симулированы только на границе.
- Telegram — локальный детерминированный симулятор населённого группового
  чата на реальном `aiogram.Dispatcher`/handlers/services/SQLite и
  существующем `virtual_telegram_sim`; модель L1/intake — фиксированная
  заглушка; рендер — существующий локальный read-only `virtual_sim_viewer`
  (в PNG есть бейдж «не реальный Telegram»; шрифт headless Chromium
  показывает ⭐ как ★, точный исходный текст сохранён в JSON/events).
- Реальный Telegram-клиент, реальные Telegram Stars, live-LLM и production
  не проверялись и не затрагивались. Счёт member создан, реальная оплата
  Stars не исполнялась. Официальный клиент и реальные модели остаются для
  Reviewer/DevOps/live-проверки.
- Реальные секреты/private данные не сохранялись: синтетические initData
  замаскированы в `raw/stand-config.json`, network/console/event логах.

## Исправленная опечатка в `evidence/epic-lp-release-350-01/**`

В `DEPLOY.md`, `TESTS.md`, `IDENTITY.md`, `README.md` исправлен 38-символьный
фрагмент `8046e01ad2f570649790e4c6afbca259930318` на фактический 40-символьный
code candidate `8046e01ad2fad570649790e4c6afbca259930318`
(`git rev-parse` → tree `4fb3ff7243f0623f17539c45dd32cf70ed1d3d28`).
Пересчитаны только 4 строки в `evidence/epic-lp-release-350-01/SHA256SUMS`;
результаты/логи не менялись. Детали — `checks/typo-fix.txt`;
`sha256sum -c SHA256SUMS` в пакете проходит.

## Воспроизведение

```bash
# Web/Mini App stand (реальные app/роутеры/сервисы/SQLite; внешние границы симулированы)
/home/node/.venvs/adminbot/bin/python evidence/epic-lp-release-350-visual/scripts/launch_stand.py \
  --worktree /scratch/worktrees/b09e23f3a1543f6e/EPIC-LP-RELEASE-350-VISUAL \
  --root /tmp/opencode/epic-lp-release-350-visual/stand-pw --port 47961
/home/node/.venvs/adminbot/bin/python evidence/epic-lp-release-350-visual/scripts/playwright_checks.py \
  --meta /tmp/opencode/epic-lp-release-350-visual/stand-pw/meta.json \
  --out evidence/epic-lp-release-350-visual
# Browser Use: отдельный свежий стенд 47962 + MCP browser_exec:
#   exec(scripts/browseruse_checks.py) с BU_META/BU_OUT на этот пакет
# Telegram combined group + price panels
/home/node/.venvs/adminbot/bin/python evidence/epic-lp-release-350-visual/scripts/telegram_combined_simulator.py
/home/node/.venvs/adminbot/bin/python evidence/epic-lp-release-350-visual/scripts/telegram_simulator.py
```

Краткие итоги — `checks/*.txt`; сырые данные — `raw/`; JSON проверок —
`json/`; PNG — `png/`; контрольные суммы пакета — `SHA256SUMS`.
