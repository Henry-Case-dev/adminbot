# Закрытие находок предыдущей визуальной проверки и новые наблюдения

Проверялся точный продуктовый кандидат
`03a96c7668faac93c9f19e7712f8e3fdf9e83ad5`
(tree `69e0e0ccde165f225ffebafa24241d4a2dfa1117`), база `a763df86`.
Предыдущий пакет: `evidence/shop-checkout-ux-lifecycle-visual/` (commit
`97f2ce9c`, кандидат `9e0fd9e8`). Все результаты ниже — независимые
наблюдения на локальном изолированном стенде реального кандидата и
виртуальном Telegram-симуляторе; зелёные счётчики не являются одобрением.

## Продуктовые находки предыдущего пакета

### 1. [High] Web/Mini App: пакет генераций требовал промпт вопреки контракту — ЗАКРЫТО
- **Где:** `/web/#/shop`, `/web/shop`, модалка `image_generation` на
  1440×900, 1280×900, 390×844, 320×640 (Playwright и независимый Browser Use).
- **Фактическое поведение:** поля промпта (`[data-shop-target-prompt]`) нет,
  подписи «Что нарисовать» нет; CTA «Купить 5 генераций за 40 ★» активна
  без ввода; следующий шаг «Следующее нажатие создаст счёт… Итоговая
  стоимость: 40 ★». Реальный клик в обоих инструментах создал настоящий
  заказ `image_generation` в `awaiting_payment` и счёт; `quote_terms`
  содержит `pack_size=5`, `currency=XTR`, `effective_price_xtr=40`, без
  `target` и без `resume_prompt`.
- **Доказательства:** `json/playwright_checks.json` →
  `captured["image_pack_purchase"]` и
  `captured["web-admin.*.modal.image_generation_fixed"]`;
  `json/browseruse_checks.json` → `captured["bu.image_purchase"]` и
  `bu-*.modal.image_generation.verified`; PNG
  `png/pw-web-admin-modal-image_generation-1280x900.png`,
  `png/pw-miniapp-compact-modal-image_generation-320x640.png`,
  `png/pw-web-admin-image-pack-purchase-1280x900.png`,
  `png/bu-bu-web-admin-image-pack-purchase-1280x900.png`.

### 2. [High] Web/Mini App: в «Активных» не было кнопок отмены/остановки — ЗАКРЫТО
- **Где:** `/web/#/shop`, `/web/shop`, вкладка «Активные», все размеры, оба инструмента.
- **Фактическое поведение:** количество и привязка кнопок совпадают с
  серверным `can_cancel`/`cancel_kind`/`cancel_label` (5 stoppable строк из
  7 активных в базовом наборе; avatar/vote без кнопки). Кнопки «Остановить»
  привязаны к строке/`order_id`. Подтверждение называет обязательство
  («Остановить действие «Переписать личность — Доисторический человек»?»);
  dismiss не меняет состояние и не вызывает эффект. Ошибка транспорта 503
  показывает «Не удалось изменить заказ. Попробуйте позже.» и сохраняет
  обязательство. Loading показывает «Останавливаю…» и `disabled=true`.
  Реальный клик вызывает `POST /api/shop/orders/{id}/cancel`, меняет
  состояние только выбранного обязательства, создаёт ровно один
  `effect_cancel_calls` с `actor_source="shop_web"`, удаляет только его из
  активных, остальные 6 сохраняет; в «Покупках» строка становится
  «Отменено». Чужой заказ → 404, оплаченный avatar → 409 «Оплаченный заказ
  нельзя отменить кнопкой…».
- **Доказательства:** `captured["cancel_controls"]` в обоих JSON
  (`playwright_checks.json`, `browseruse_checks.json`); проверки
  `*.active.cancel_*`, `cancel.*`; PNG
  `png/pw-web-admin-active-after-cancel-1280x900.png`,
  `png/bu-bu-web-admin-active-after-cancel-1280x900.png`.

### 3. [Medium] Web/Mini App «Покупки» показывали активные/остановленные/перебитые как «Выполнено» — ЗАКРЫТО
- **Фактическое поведение:** в отрендеренном списке покупок активные
  обязательства показывают «Действует до …»/«Идёт голосование» и не
  содержат «Выполнено»; остановленная «Робот-учитель» — «Отменено»;
  перебитая «Старый сторож» — «Заменена новой услугой»; завершённая
  «Василиса Премудрая» — «Выполнено». Проверено сопоставлением DOM-строк с
  API/реальным состоянием на всех размерах обеих поверхностей и в
  Browser Use. Telegram «Мои покупки»/история также различают эти статусы.
- **Доказательства:** проверки `*.orders.status_label_*`,
  `*.orders.active_not_completed_*`, `*.orders.truthful_terminal_labels`,
  `*.orders.stopped_label/replaced_label/expired_completed_label`;
  `json/*/captured.orders_verified`; PNG
  `png/pw-web-admin-orders-1280x900.png`,
  `png/bu-bu-web-admin-orders-1280x900.png`.

### 4. [Medium] Web/Mini App: отсчёт голосования брался из срока роли, а не `closes_at` — ЗАКРЫТО
- **Фактическое поведение:** в реальной `shop_votes` записи
  `closes_at - created_at = 600 с`, при этом `duration_seconds` роли =
  86400 с. API `active_until` совпадает с `closes_at` (расхождение <1.5 с);
  отрендеренная строка показывает «Идёт голосование», «Осталось N мин»
  (1..15 мин) без часов/дней. Проверено Playwright и Browser Use на всех
  размерах обеих поверхностей.
- **Доказательства:** `captured["vote_countdown"]` в
  `playwright_checks.json`; `captured["bu.vote_countdown"]` в
  `browseruse_checks.json`; проверки `*.vote_active_until_*`,
  `*.vote_countdown_*`.

### 5. [Medium] Telegram «Мои активные услуги»/главное меню: нет области чата; одинаковые «Пират» неразличимы — ЗАКРЫТО
- **Фактическое поведение:** главное меню показывает «чат: Тестовая» и «во
  всех чатах» у активных строк. Приватный список активных показывает две
  строки «Личность — Пират» с разными областями «чат: Тестовая» / «чат:
  Семейный чат» и двумя различными компактными кнопками (≤64 символа):
  «Остановить: Личность — Пират · чат: Тестовая» и «Остановить: Личность —
  Пират · чат: Семейный чат»; callback привязан к конкретному `order_id`.
  Нажатие остановило только выбранный заказ, второй «Пират» и остальные
  обязательства остались. Дублирования дат в строках нет.
- **Доказательства:** `json/telegram_simulator_checks.json` →
  `captured_views["telegram-active-history"]` (`home_with_active`,
  `active_services`, `active_duplicate_labels`, `cancel_answer`,
  `active_after_cancel`); raw run
  `raw/telegram-sim-runs/vtsim-20261215T202145Z-scl-telegram-telegram-active-history-7d4173/`;
  PNG `png/telegram-telegram-active-history-desktop.png`,
  `png/telegram-telegram-active-history-mobile360.png`.

### 6. [Medium] Telegram: UTC без пометки в покупках/карточке статуса при чатовом поясе — ЗАКРЫТО
- **Фактическое поведение:** при `limits.chat_timezone=Asia/Yekaterinburg`
  срок `2026-12-16 09:00 UTC` отображается как `16.12 14:00` в активных,
  «Моих покупках» и alert-карточке статуса; немаркированного `09:00` нет.
  При отсутствии чата/часового пояса формат явно маркирован:
  `_format_moment(..., chat_id=None)` → `16.12 09:00 UTC`, а
  status/purchases для заказа без chat/origin chat показывают `09:00 UTC`.
- **Доказательства:** `captured_views["telegram-active-history"]
  ["timezone_comparison"]` и проверки `*.timezone_*`,
  `*.explicit_utc_fallback_labelled` в
  `json/telegram_simulator_checks.json`.

### 7. [Low/Medium] Telegram «Мои покупки» без деталей; «мут для Лёха» — ЗАКРЫТО
- **Фактическое поведение:** «Мои покупки» показывают содержательное
  опознание для каждой категории: «Пират», «Отвечать Лёхе на латинском»,
  «мут — Лёха», «Ночной город» с областью чата/«во всех чатах»; Web
  «Покупки» также содержат detail. История сохраняет детали. Формулировка
  модерации — «мут — Лёха», строка «мут для Лёха» отсутствует в активных,
  покупках, истории и Web-списках.
- **Доказательства:** `captured_views["telegram-active-history"]
  ["purchases"]`, `["history"]`; проверки
  `*.purchases_has_obligation_details`, `*.purchases_two_pirates_distinct_chats`,
  `*.active_moderation_grammar`; Web — `*.orders.detail_*`,
  `captured.*.active` и `*.orders`.

## Замечания к упаковке Builder evidence

- `SHA256SUMS` пакета `evidence/shop-checkout-ux-lifecycle-01/`: **40/40 OK**
  (`raw/builder-sha256.txt`, `json/builder_evidence_binding.json`).
- Все JSON-файлы `real-model/attempts/*.json` и основной отчёт валидны
  (включая попытки 1–3); `attempt6` — PASS 42/42 на `9e0fd9e8`,
  `attempt9` — FAIL на `03a96c76` с `captured_surface` (карточки/клавиатуры
  fallback), `README.md` и `identity.json` согласованы на `03a96c76`.
- Точный real-model прогон на финальном кандидате остаётся честным внешним
  пробелом (провайдер 402/403, см.
  `checks/real-model-provider-outage.txt`); он не представлен как PASS.
  Ядро lifecycle байт-идентично `9e0fd9e8`, что подтверждено
  `checks/candidate-vs-prior-real-model.txt`.

## Новые находки

Продуктовых дефектов в затронутой области не обнаружено. Наблюдения без
статуса дефекта:
- avatar и открытое голосование в «Активных» не имеют кнопки отмены/остановки
  (`can_cancel=false`), как и отмечено в предыдущем пакете; контракт
  `can_cancel` соблюдается.
- В компактном мобильном виде панель вкладок закреплена у нижнего края
  (`position: sticky`, существующий стиль); overflow/offscreen/clipped и
  page errors отсутствуют.
