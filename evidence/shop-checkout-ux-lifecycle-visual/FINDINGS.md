# Найденные дефекты и остаточные замечания — SHOP-CHECKOUT-UX-LIFECYCLE-01

Проверялся точный продуктовый кандидат `9e0fd9e82cefc6e3d744b0394c688c74d185c334`
(tree `2bb67f35f4f7b8ab5f48b98412f7d61ab3af4e60`), база `a763df86`.
Все проверки ниже — независимые фактические наблюдения на локальном
изолированном стенде / виртуальном Telegram-симуляторе; зелёные счётчики
проверок не являются одобрением.

## Продуктовые находки

### 1. [High] Web/Mini App: оформление пакета генераций противоречит пояснению и контракту пакета
- **Где:** `/web/shop` и `/web/#/shop`, модальное окно товара `image_generation` на 1280×900, 390×844, 320×640 (Playwright и независимый Browser Use).
- **Факт:** Пояснение и инструкция берутся из серверных метаданных:
  «Промпт здесь не нужен: выбери пакет, и генерации добавятся к балансу. Баланс и бесплатный лимит показаны по фактическим данным сервера.»
  Но в том же модальном окне рендерится поле «Что нарисовать» (`[data-shop-target-prompt]`, подсказка «Опишите запрос для генерации изображения.»), а кнопка «Купить 5 генераций за 40 ★» заблокирована, пока промпт не заполнен (`cta_disabled_empty=true`). Серверный контракт `/api/shop/checkout` для `image_generation` — покупка пакета без промпта; отправленный UI промпт дополнительно превращается в `resume_prompt` в цитате заказа. Это противоречие в затронутом UX, а не просто оформление.
- **Доказательства:** `json/playwright_checks.json` → `captured.observations.image_generation_checkout_contradiction`, `captured.web-admin.1280x900.modal.image_generation`; `json/browseruse_checks.json` → `captured.observations.bu-web-admin_1280x900_image_generation_checkout`, `bu-miniapp_320x640_image_generation_checkout`; PNG `png/pw-web-admin-modal-image_generation-1280x900.png`, `png/pw-miniapp-compact-modal-image_generation-320x640.png`, `png/bu-bu-web-admin-modal-image_generation-1280x900.png`, `png/bu-bu-miniapp-modal-image_generation-320x640.png`.

### 2. [High] Web/Mini App: в «Активных» вообще нет кнопок отмены/остановки обязательства
- **Где:** `/web/#/shop` и `/web/shop`, вкладка «Активные», все три размера, оба инструмента.
- **Факт:** Единственная кнопка во вкладке — «Обновить»; у активных строк нет кнопок «Остановить/Отменить», привязанных к обязательству (`has_obligation_cancel=false`). В Telegram-поверхности такие кнопки есть и привязаны к `order_id` (проверено точное действие). Требование §6/задания о различимых кнопках отмены для Web/Mini App не реализовано (кнопок нет вообще, дублей тоже нет).
- **Доказательства:** `json/playwright_checks.json` → `captured.observations.web-admin_active_cancel_controls`, `miniapp-compact_active_cancel_controls`; `json/browseruse_checks.json` → `captured.observations.bu-*_active_buttons` (6 записей); PNG `png/pw-*-active-*.png`, `png/bu-bu-*-active-*.png`.
- **Примечание:** в Telegram активная строка «Аватар» также не имеет кнопки остановки (останавливаемый набор — личность/поручение/модерация); зафиксировано как наблюдение.

### 3. [Medium] Web/Mini App: «Покупки» показывают активные, остановленные и перебитые услуги как «Выполнено»
- **Где:** `/web/#/shop` и `/web/shop`, вкладка «Покупки».
- **Факт:** Для всех `delivered`-заказов сервер отдаёт `status_label="Выполнено"`; UI выводит его и в списке покупок. В результате активные «Доисторический человек», «Космонавт-экскурсовод», задача, модерация, аватар показаны как «Выполнено» (при этом в «Активных» — «Действует»); остановленная «Робот-учитель» — «Выполнено» вместо «Отменено»; перебитая «Старый сторож» — «Выполнено» вместо «Заменена новой услугой». Telegram-история/покупки различают «Действует до…», «Отменено», «Заменена новой услугой», «Выполнено».
- **Доказательства:** `json/playwright_checks.json` → `captured.observations.web-admin_orders_status_labels`, `miniapp-compact_orders_status_labels`, `captured.*.orders`; `json/browseruse_checks.json` → `captured.observations.bu-*_orders_status_labels`; PNG `png/pw-web-admin-orders-1280x900.png`, `png/bu-bu-web-admin-orders-1280x900.png`.

### 4. [Medium] Web/Mini App: у открытого голосования неверный обратный отсчёт (срок роли вместо срока голосования)
- **Где:** `/web/#/shop`, `/web/shop`, вкладка «Активные», строка `vote_open`.
- **Факт:** В реальной `shop_votes` записи `closes_at - created_at = 600 с` (настройка `shop.votes.poll_seconds=600`), а API отдаёт `active_until = created_at + 86400 с` (срок покупаемой роли из цитаты). UI показывает «Осталось 23 ч 58 мин · Чат: Тестовая» при статусе «Идёт голосование» — отсчёт не соответствует фактическому закрытию голосования (10 мин). `shopOrderEndLabel` скрывает дату для `vote_open`, но `shopOrderRemainingLabel` продолжает считать по `active_until`.
- **Доказательства:** `json/finding-vote-countdown.json` (`closes_at`, `created_at`, `active_until`, `duration_seconds=86400`); `json/playwright_checks.json` → `captured.web-admin.1280x900.active.rows`, `browseruse_checks.json` → `captured.bu-web-admin.1280x900.active.rows`; PNG `png/pw-web-admin-active-1280x900.png`, `png/bu-bu-web-admin-active-1280x900.png`.

### 5. [Medium] Telegram «Мои активные услуги»: не показана область чата; одинаковые личности из разных чатов неразличимы
- **Где:** Telegram, `sp:active` (личное сообщение), `sp:home`.
- **Факт:** Для чатовых обязательств строка не содержит названия/метки чата (только глобальный аватар имеет «во всех чатах»). Две активные личности с одинаковым описанием «Пират» в разных чатах отображаются двумя одинаковыми строками:
  `• Личность — Пират — действует до 16.12 14:00 · осталось 1 дн` (дважды).
  Кнопки: «Остановить: Личность — Пират» и «Остановить: Личность — Пират · 16.12 14:00» — у них разные callback/order id (привязка к заказу работает: нажатие остановило только выбранный заказ, второй остался), но ни одна подпись не называет чат, поэтому пользователь не может понять, какое именно обязательство в каком чате он отменяет; у первой кнопки нет даже различающего суффикса. Дублирования даты в одном тексте нет.
- **Доказательства:** `json/telegram_simulator_checks.json` → `captured_views.telegram-active-history.active_scope_observation`, `active_services`, `active_duplicate_labels`, `cancel_answer`, `active_after_cancel`; PNG `png/telegram-telegram-active-history-desktop.png`, `png/telegram-telegram-active-history-mobile360.png`; raw run `raw/telegram-sim-runs/vtsim-20261215T184229Z-scl-telegram-telegram-active-history-7c5afd/`.
- **Мелкая копирайтинг-находка:** в активных/истории/покупках модерация отрисована как «мут для Лёха» (несогласованное склонение имени); пример из ТЗ — «запрет медиа для Славика». Это не блокирующий дефект, но стоит поправить формулировку/склонение, если продукт хочет естественный русский текст.

### 6. [Medium] Telegram: часовой пояс чата применён в «Активных», но не в «Моих покупках» и карточке статуса (UTC без пометки)
- **Где:** Telegram, `sp:active` vs `sp:mine` / `sp:st:<order_id>` при `limits.chat_timezone=Asia/Yekaterinburg`.
- **Факт:** Один и тот же срок `2026-12-16 09:00 UTC` показан:
  - в «Мои активные услуги»: `действует до 16.12 14:00` (локальное время чата, верно);
  - в «Мои покупки»: `Действует до 16.12 09:00` (UTC, без пометки `UTC`);
  - в alert карточки статуса: `Действует до 16.12 09:00` (UTC, без пометки).
  Причина: `status_text()` вызывает `_format_moment(active)` без `chat_id`, а `_format_moment(chat_id=None)` форматирует UTC и не добавляет суффикс `UTC`. Нарушены §6 «часовой пояс/явно обозначенный UTC» и согласованность срока/отсчёта между поверхностями.
- **Доказательства:** `json/telegram_simulator_checks.json` → `captured_views.telegram-active-history.timezone_comparison`, `purchases`, `order_status_answer`; raw run того же прогона.

### 7. [Low/Medium] Telegram «Мои покупки» не показывает содержательное опознание обязательства
- **Где:** Telegram, `sp:mine`.
- **Факт:** «Мои покупки» выводит только категорию/статус/цену/дату, без `order_detail`: два активных «Личность» и остановленная/перебитая/истёкшая личности идут одинаковыми строками «Личность — … — Бесплатно — 15.12»; отличить их по содержанию нельзя (в «Активных» и «Истории услуг» детали есть).
- **Доказательства:** `json/telegram_simulator_checks.json` → `captured_views.telegram-active-history.purchases_detail_observation`.

## Замечания к упаковке evidence Builder (не дефекты продукта)
- `evidence/shop-checkout-ux-lifecycle-01/SHA256SUMS` проверен: все 25 файлов OK (`raw/builder-sha256.txt`).
- `real-model/real-model-checkout-lifecycle.json` **не является валидным JSON** из-за неэкранированной подстановки `owner-redacted` без кавычек (строки 119 и ниже; `attempts/attempt1..3.json` также невалидны; 4–5 валидны). Файл привязан к кандидату `9e0fd9e8`, verdict PASS, 42/42 checks, но хранит только checks/events участника и нажатий кнопок, **без текста карточек/сообщений бота и клавиатур**. Наши независимые карточки/клавиатуры сняты на точном кандидате реальным Dispatcher/панелью в `json/telegram_simulator_checks.json`.
- `evidence/shop-checkout-ux-lifecycle-01/README.md` в строке «Product candidate:» указывает `d5628f6b…`, тогда как `identity.json` и `candidate_commit` в реальном прогоне — `9e0fd9e8…`; в тексте далее также есть упоминание «Final exact candidate run on 9e0fd9e8». Это внутреннее расхождение ведомости.
- `evidence/shop-checkout-ux-lifecycle-01/render_shop_web.py` использует синтетические payload (`CATALOG`/`ORDERS`), в т.ч. невозможную для текущего `ProductSpec` личность со scope `global` («Во всех чатах»). Наш стенд поднимает настоящие FastAPI/каталог/заказы/SQLite и меняет серверную конфигурацию через контроль стенда, поэтому перечисленные выше находки получены на реальных данных/коде, а не на fixture-макете.
