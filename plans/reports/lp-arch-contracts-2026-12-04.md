# LP-ARCH: контракты исполнения вместо лексики (решение, 04.12.2026)

Статус: проектные решения. Кода не меняет.
Линия прода: `release-2-58-305` @ `f892c0358` (`2.58.305`). Все ссылки ниже проверены в этом коммите (`git show f892c0358:<path>`).

Директива владельца: смысл определяет модель, код владеет исполнением, авторизацией,
валидацией, состоянием и доставкой. Лексическое определение намерения запрещено
(AGENTS.md, «Семантика — модель, исполнение — код»).

Проверенные точки входа:

| Что | Где |
| --- | --- |
| L1-план (структурное решение модели) | `services/direct_l1.py::L1Plan`, `normalize_l1_plan()` |
| JSON-канон L1 | `services/chat_prompts.py::DIRECT_L1_PLANNER_SYSTEM_PROMPT` (схема ~стр. 689/759, активная ревизия SC12, стр. 1709-1746) |
| Потребитель плана доставки | `services/direct_chat_service.py:8279-8297`, `_send_direct_answer()` :11894 |
| Мультисообщение (директивы) | `services/managed_directives.py::_split_separate_messages` :3030, loop-deliver :3430-3458 |
| Узкое горло отправки | `services/smartmodule_utils.py::send_chunked_reply` (reply только 1-й части) |
| Запрет (лексика, под замену) | `services/response_extent.py:384-590` |
| Магазин: NL-интент | `services/shop_natural_purchase.py::detect_purchase` :193, `parse_detection` :142 |
| Магазин: типизированный план поручения | `services/shop_task_plan.py::SHOP_TASK_PLAN_SYSTEM_PROMPT` :49, `parse_plan` :276 |
| Полномочия | `services/action_policy.py` (`AUTH_CLASS_REQUIREMENT`, `REQUIRE_GRANT`), `services/action_runtime.authorize_action` внутри `ToolRouter.dispatch` |
| Бесплатное отложенное (future intent) | `services/direct_chat_service.py::_f6_create_future_intent` :21098 → `services/mca_intents` |
| Реестр промптов | `services/prompt_registry.declare_prompt(...)`, `services/prompt_composer.compose_speech_system(...)` |

---

## A. Контракт формы доставки

### A.1. Поля и enum в существующей схеме плана

Новые **необязательные** поля того же L1-плана (никакого второго плана, никакой
второй схемы). Значения валидируются детерминированно в
`direct_l1.normalize_l1_plan` через `_closed()`/`_optional_positive_int()`.

```jsonc
"delivery_shape":  "single | multi",     // L1_DELIVERY_SHAPES, default "single"
"part_interval_ms": 0,                   // int 0..5000, default 0
"reply_to_part":   "first | each"        // L1_REPLY_PARTS, default "first"
```

* `delivery_shape` — единственный источник решения «одним сообщением / несколькими».
  Отсутствие поля или невалидное значение → `"single"` (fail-closed).
* `part_interval_ms` — пауза между частями. Границы: `0..5000` мс, clamp в
  нормализаторе. Основание: физический лимит Telegram (flood/rate на чат) плюс
  явная граница пользователя; это не квота на задачу, а пейсинг на физический
  вызов. Значение `0` = последовательные отправки подряд, как сейчас.
* `reply_to_part` — к какой части привязывается Telegram-reply. `"first"`
  (default) совпадает с существующей семантикой `send_chunked_reply`
  (`reply_id = reply_to_message_id if index == 0 else None`).
* Привязка цели остаётся в **существующих** полях: `delivery` (`chat|reply`,
  `L1_DELIVERY_MODES`) + `target_message_id`; валидация цели — существующая
  `_validate_plan_target(self.db, chat_id, l1_plan, mode="reply")`. Модель по-прежнему
  не выбирает id «напрямую»: id проверяется на принадлежность чату.

`delivery_shape` не дублирует `delivery_hint` (`plain|rich|media`): первое — про
число сообщений, второе — про канал/артефакт.

### A.2. Кто и где потребляет

* **Planner** — единственный источник: тот же вызов L1, тот же
  `DIRECT_L1_PLANNER_SYSTEM_PROMPT`; в схему добавляется 3 строки, в правила —
  один абзац («просьба отдать материал по частям / отдельными сообщениями =
  `delivery_shape=multi`; просьба одним сообщением = `single`; не превращай
  форматирование ответа в форму доставки»). Никаких списков фраз в канон не
  добавляется.
* **Direct** — `direct_chat_service:8297` вместо
  `separate=_extent.explicit_separate_messages(query)` передаёт
  `separate=plan_delivery_is_multi(l1_plan)` (новая тонкая функция в
  `direct_l1`, читает только `delivery_shape` + `source in ("llm","repair")`,
  по прецеденту `plan_delivery_is_semantic` :854).
* **Writer** должен получить структурную инструкцию: при `delivery_shape=multi`
  части разделяются пустой строкой (это уже контракт директив: `shop_task_plan`
  правило 2 «`deliver` с массивом text … либо `loop` с `separate: true`»).
  Форма ответа гарантируется промптом, а не разбором смысла в коде.
* **Managed directives** — уже соответствуют: `step["separate"]` из
  типизированного плана (`shop_task_plan.parse_plan`), `managed_directives:3434`.
  Менять не нужно; только выровнять `part_interval_ms` в будущем, если появится
  запрос владельца (сейчас пейсинг директив не задаётся пользователем).

### A.3. Правила исполнения (`_send_direct_answer`)

1. `parts = _separate_answer_parts(text)` вызывается **только** при
   `separate=True` (это уже так). `_separate_answer_parts` остаётся
   исполнительным примитивом (пустая строка — граница, cap
   `managed_directives.MAX_DELIVER_MESSAGES = 20`), не детектором.
2. Отправка — последовательные `await`; между частями `await asyncio.sleep(part_interval_ms/1000)`
   (значение из плана, уже clamped). Отмена/таймаут хода прерывает серию — как
   сейчас (`return` при `None`, тест `test_separate_batch_stops_on_cancellation`
   остаётся валидным).
3. Перед каждой частью — повторная проверка durable-гейтов хода (прецедент
   `managed_directives:3444 proxy.assert_live()` до каждой отправки): отменённый/
   истёкший ход не публикует остаток серии.
4. `reply_to` передаётся только первой части при `reply_to_part="first"`
   (исправление текущего поведения: сейчас один и тот же `reply_to` уходит в
   каждую часть — `direct_chat_service:11948-11950`); при `"each"` — во все.
5. Возврат — id первой доставленной части (сохраняется текущая семантика
   `return first_id`), в ledger/`remember_bot_reply` пишется первая часть.
6. Медиа/документ/rich/lore/deep-research: `delivery_shape` игнорируется,
   доставка одна (текущий guard `not rich and not lore and not deep_research`,
   `direct_chat_service:11943`; добавить `document`/`delivery_hint == "media"`).
   Медиа — самостоятельный артефакт, текстовые части вокруг него не разделяются.
7. Предел числа частей — не «квота», а физическая защита от флуда: cap
   `MAX_DELIVER_MESSAGES=20` (существующая константа) + clamp интервала; при
   превышении — предупреждение в лог и отправка первых N, как сейчас.

### A.4. Planner недоступен

`l1_plan is None` (L1 выключен/ошибка/`fallback`) →
`plan_delivery_is_multi(None) == False` → `separate=False` → **одно сообщение**;
`_reply_target` остаётся `message.message_id` (байт-паритет, существующая ветка
`direct_chat_service:8279-8288`). `response_extent`-fallback
(`direct_l1.fallback_plan` :3500 → `classify_request` :344) новых полей не
заполняет. Никакого фразового распознавания в fallback нет и не появляется.

### A.5. Удаляемый/заменяемый список

Удалить в `services/response_extent.py` (строки 384-590, весь блок целиком):

```
_SEPARATE_MESSAGES_RE, _SEPARATE_TERM_RE, _NEGATION_ADVERBS, _DIRECT_NEGATION_RE,
_NEGATED_PREDICATE_RE, _IMPERATIVE_SEND_RE, _SUBORDINATOR_RE, _ADVERSATIVE_RE,
_SENTENCE_BREAK_RE, _CONTRAST_RE,
_term_directly_negated, _term_in_contrast, _predicate_link_ok,
_term_negated_by_predicate, _term_negated_after, _FINAL_ONE_IMPERATIVE_RE,
_ONE_WORD_RE, _final_one_message_request, _term_has_positive_request,
_term_requests_separate, explicit_separate_messages
```

Точки вызова (полный список по репозиторию на `f892c0358`):

| Файл | Строка | Действие |
| --- | --- | --- |
| `services/direct_chat_service.py` | 8297 | заменить на `plan_delivery_is_multi(l1_plan)` |
| `services/direct_chat_service.py` | 11903/11943 | параметр `separate` **остаётся** (это уже результат плана), меняется источник значения |
| `services/direct_chat_service.py` | 2492 `_separate_answer_parts` | остаётся, но вызывается только по плану |
| `tests/test_prod_exec_followup_2026_12_04.py` | 334-385 | удалить (тесты лексического распознавателя) |

`explicit_form_override`/`_EXPLICIT_SHORT_RE`/`_EXPLICIT_LONG_RE`/`classify_request`/
`build_tool_plan` — тот же класс дефекта, но **вне этого контракта**: у L1 уже есть
структурный эквивалент (`extent`, `form_override`, `capabilities_needed`,
`execution_mode`). Их замена — отдельная задача на один коммит (после A), не
расширение текущей.

---

## B. Контракт категории продукта

### B.1. Enum и поле

Одно поле в том же L1-плане:

```jsonc
"request_kind": "ordinary | deferred_self | managed_service | admin_action | disallowed"
```

Закрытый набор `L1_REQUEST_KINDS`; отсутствие/невалидное значение → `"ordinary"`
(обратная совместимость и fail-closed: без явного решения модели ничего
управляемого не запускается).

Служебные поля только для `managed_service` (аддитивные, валидируются
детерминированно):

```jsonc
"service_id": "personality | task | moderation | image_generation",  // = shop_natural_purchase.NATURAL_PRODUCTS
"service_params": {"description": "<до 4000 символов>", "duration_seconds": 3600}
```

`service_id` — статический id из серверного реестра (`shop_catalog.ProductKey`,
подмножество `shop_natural_purchase.NATURAL_PRODUCTS`); неизвестный id
отбрасывается (`""`), и `request_kind` деградирует до `"ordinary"` с honest-ответом.
`service_params` не содержит ни цены, ни order id, ни chat/user id — только
свободный текст запроса и срок.

### B.2. Серверное отображение (кто чем владеет)

| `request_kind` | Серверный путь | Авторизация/деньги |
| --- | --- | --- |
| `ordinary` | обычный ответ Direct (Writer), гейты инструментов как сейчас | нет платежа; эффекты — через `action_policy` |
| `deferred_self` | `_f6_create_future_intent` → `mca_intents` (`origin=explicit_request`, `activation_condition=time_due`), kinds `follow_up|open_dispute` | бесплатно; лимит `mca_gates.intent_candidates_max()` (существующий) |
| `managed_service` | `handlers/shop_panel.py::try_natural_purchase` → сессия панели → `shop_catalog`/`shop_orders` → подписанный executor | цена и доступность — только `shop_catalog`/панель; оплата — существующий `ShopPaymentService` |
| `admin_action` | инструмент класса `AUTH_MODERATION`/`AUTH_IDENTITY_CHANGE`/`AUTH_EXTERNAL_SEND`/`AUTH_PAID_DIRECTIVE` | `action_policy.AUTH_CLASS_REQUIREMENT[...] = REQUIRE_GRANT`; без реального grant — honest-отказ, эффекта нет |
| `disallowed` | ничего не исполняется | отказ в характере, без инструментов |

Важное уточнение по честности: **бесплатного пользовательского «напомни в 15:00»
сегодня нет**. `deferred_self` — это существующее бесплатное «бот сам вернётся к
теме» (`mca_intents`). Просьба о пользовательском таймере/поручении — это
`managed_service` (платный продукт `task`), и модель обязана выбрать
`managed_service`, а не `deferred_self`. Придумывать новый бесплатный планировщик
в рамках этого контракта запрещено.

`admin_action` не создаёт новую авторизацию: классы и требование `grant` уже
существуют (`action_policy.py`), решение принимается в
`action_runtime.authorize_action` внутри `ToolRouter.dispatch`, права берутся
только из доверенного `ToolContext`.

### B.3. Цена, доступность, права — не от модели

Инвариант: **модель не возвращает цену, сумму, валюту, order id, grant, chat_id
или user_id.** Их нет в схеме L1 вовсе (попытка — игнорируется нормализатором).
Цена/тарифы/доступность читаются сервером (`shop_catalog.get_spec`/`effective`,
`ShopPanelService`), списание — по `ctx`, а не по аргументам модели (как уже
зафиксировано в `action_policy`). `service_params.duration_seconds` — только
пожелание пользователя; сервер сводит его к реальному тарифу
(`_resolve_natural_duration`) или задаёт один уточняющий вопрос.

### B.4. Защищённый эффект внутри составной обычной задачи

`request_kind=ordinary` не является разрешением. Каждый вызов инструмента
проходит `ToolRouter.dispatch` → `action_runtime.authorize_action` →
`action_policy`. Поэтому составная задача «найди X, сравни Y и забань Z»:

* шаги чтения (поиск/память/файлы) выполняются по классам `REQUIRE_NONE`;
* шаг модерации — класс `AUTH_MODERATION`, требование `REQUIRE_GRANT`; без
  grant-записи вызов отклоняется, Writer получает honest-ограничение
  (`REASON_*`, `CAPABILITY_LABELS`), весь ход не отменяется.

То есть гейт эффекта не зависит ни от плана, ни от классификации хода — даже
ошибочная метка `ordinary` не открывает защищённый эффект. Это и есть требуемая
fail-closed-свойство: решение о правах принимает сервер per-call, а не модель и
не текст запроса.

### B.5. Где принимается решение и куда переезжает хук магазина

Сейчас `try_natural_purchase` вызывается **до** L1
(`direct_chat_service:5990`, план строится позже ~:6779/:9255) и сам делает
второй семантический вызов (`shop_natural_purchase.detect_purchase`). Это и есть
дублирующий смысловой контур.

Целевая схема:

1. `_consume_pending_session` (продолжение уже открытой checkout-сессии)
   остаётся на прежнем месте — это не классификация, а продолжение состояния.
2. Новый запрос: L1 выдаёт `request_kind`/`service_id`; **после** плана (рядом с
   существующей веткой разбора плана) при `request_kind == "managed_service"`
   вызывается `shop_panel.execute_service_request(plan, message)`.
3. `detect_purchase` и его промпт-блок `shop.natural_purchase.intent`
   (`prompt_registry.py:2094-2102`) удаляются: семантическое решение уже принято
   L1. `parse_detection`/`DetectedPurchase` тоже уходят (их роль занимает
   нормализация плана).
4. Исполнитель магазина (`panel`-сессия, тарифы, оплата, grant, эффект) не
   меняется — меняется только источник намерения.

---

## C. Контракт промпта реакции магазина

### C.1. Запись в реестре

```python
declare_prompt(
    block_id="shop.service_offer",
    purpose="Естественная реплика бота при запросе управляемой услуги в обычном "
            "чате: одна живая фраза в текущем характере + предложение входа в магазин.",
    family="shop", scope="code",
    code_source="services.shop_service_reaction.SYSTEM_PROMPT",
    consumers=("shop_service_reaction.py:compose_offer",),
    composition_point="shop/service_offer",
    migration="factory", owner_lane="W-SHOP-01", speech=True,
)
```

Новый модуль `services/shop_service_reaction.py`. Промпт-блок — только «задание»
(слой `channel_contract`); характер, Expression, Style Policy и базовая речь
приходят существующим композером: `prompt_composer.compose_speech_system(
chat_id=…, writer="shop_offer", base_prompt=<block text>, profile=PROFILE_SPEECH_PLAIN,
include_speech_base=True, …)` — тот же путь, что у инициативы/мемов. Второго
композера и ручной вклейки Core нет.

### C.2. Входная схема (user-слой, факты только из сервисов)

```jsonc
{
  "request_text": "<исходная просьба пользователя>",
  "context": "<окно диалога: имена/реплики/медиа-маркеры, без промптов>",
  "service": {"id": "personality|task|moderation|image_generation",
               "title": "<название из каталога>",
               "available": true,
               "duration_options": [{"seconds": 3600, "price_label": "<строка из каталога>"}],
               "entry": {"kind": "panel", "label": "<подпись кнопки из каталога>"}}
}
```

`price_label` — **готовая серверная строка**; модель не считает и не форматирует
цены. Если `available=false`, во входе нет `duration_options`, а в задании —
прямое требование честно сказать о недоступности.

### C.3. Выходной контракт

JSON-ответ модели ровно один объект:

```jsonc
{"reply": "<одна естественная реплика>"}
```

* Один текстовый ответ, без markdown-разметки, без списка шаблонов, без
  служебных меток; объём — по `extent` плана (обычно `compact`).
* Платёжный вход (`entry`: кнопки/`callback_data`/сессия панели) **не** приходит
  от модели: его собирает `handlers/shop_panel` из каталога и `PanelSession`.
  Объект ответа = `{reply, entry|None}`, где `entry` заполняет код.
* Детерминированная проверка (не семантика): каждое число в `reply` обязано
  присутствовать в доверенном `price_label`/`duration_options`; иначе число
  вырезается/ответ уходит без чисел, факт фиксируется в наблюдаемости. Ссылки,
  id и суммы моделью не порождаются.
* Никакого «каталога фраз» и шаблонных заготовок в промпте: одна задача + факты
  + характер. Новая формулировка пользователя не требует правки кода.

### C.4. Генерация недоступна

Деградация без выдуманного текста: показывается существующее превью панели
(`_render_session_preview`) без прозы; в наблюдаемость пишется
`service_offer_prose_skipped` с причиной. Никаких «фраз на случай ошибки» и
никакой подмены шаблоном.

---

## D. Порядок миграции и совместимость

Классификация изменений:

| Фаза | Что | Тип | Совместимость |
| --- | --- | --- | --- |
| P1 | `L1Plan` + `normalize_l1_plan`: `delivery_shape`, `part_interval_ms`, `reply_to_part`, `request_kind`, `service_id`, `service_params`; enum-константы | аддитивная схема плана (JSON-канон L1, новая ревизия + `PREV_*`-снапшот) | старые планы валидны: отсутствие полей → `single`/`ordinary` |
| P2 | канон L1: 3 строки в JSON + 1 абзац правил (доставка), 1 абзац (категория/услуга) | prompt-миграция (ADR-1013-3 ladder) | `prompt_migrations` + откат на `PREV_*` |
| P3 | `_send_direct_answer`: интервал, `reply_to_part`, guard media/document; `separate` ← план | чистый рефакторинг поведения (новые поля дефолтны) | при пустом плане — прежний байт-паритет |
| P4 | **удаление** лексического блока `response_extent:384-590` + строки 8297 | чистый рефакторинг (единственная точка вызова) | нет флага; fallback = одно сообщение |
| P5 | Writer-инструкция «multi ⇒ части через пустую строку» (если её нет в текущем каноне Writer) | prompt-миграция | без неё multi деградирует в `single` (cap/`len(parts)>1`) |
| P6 | `request_kind`/`service_id`: перенос хука магазина после плана, `execute_service_request`, удаление `detect_purchase` + реестровой записи `shop.natural_purchase.intent` | изменение read-path + удаление второго семантического контура | `/shop` и панель не меняются |
| P7 | `services/shop_service_reaction.py` + `shop.service_offer` + подключение к панели | новый контракт | при недоступности LLM — превью без прозы |

Почему без flag-day: единственный «выключатель» — наличие полей плана и
дефолты (`single`/`ordinary`). P4 нельзя делать раньше P2+P3 (иначе пропадёт
разделение сообщений вообще), но и держать лексику после P3 бессмысленно —
поэтому P2/P3/P4 идут одним релизом. P6 зависит от P1 (нужен `request_kind`) и
P2 (модель должна его заполнять); P5/P7 — независимы.

Схемы БД/`plan_version` не нужны: поля аддитивны, состояние в БД не меняется.
`prompt_registry`-ревизия и `prompt_migrations` — единственные «версии».

Тесты:

* **Удалить/переписать**: `tests/test_prod_exec_followup_2026_12_04.py:334-385`
  (распознаватель) — удалить; `:405-434` (примитив `separate=True`) — оставить
  как тесты исполнителя; `:476` end-to-end — переписать на
  `plan.delivery_shape="multi"` вместо текста запроса; `tests/test_shop_natural_purchase.py`
  — удалить вместе с модулем; `tests/test_shop_release_258298.py` (импортирует
  хелперы оттуда) — перевести на структурный запрос, сохранив проверки checkout/
  grant/эффекта.
* **Обязаны остаться**: `managed_directives`-тесты раздельной доставки и
  interval-grant; `test_prod_agentic_delivery_258302.py::_split_separate_messages`;
  `normalize_l1_plan`-тесты и канон/регистр-аудиты (`test_asap2_clar_contract`,
  `test_evol018_prompt_audit` — обновить ожидаемые записи реестра, не ослабляя
  проверку), `test_action_runtime_authorization`, `test_shop_moderation_intent`,
  `test_shop_personality_task_effects`, `test_schedule_calendar`.

---

## E. Риски и как держится fail-closed

1. **Амбiguous-запрос без лексики.** Дефолт `ordinary` + одно сообщение — ничего
   управляемого и ничего платного не стартует. Если модель сомневается — у неё уже
   есть `needs_clarification`/`clarification_target` (один вопрос, existing
   consumer). Код вопрос не угадывает и фразы не матчит.
2. **Ошибочная метка `managed_service`.** Показывается превью checkout; оплаты нет
   до явного подтверждения (существующий panel-flow), цена — из каталога. Плюс
   условие исполнения: `request_kind` учитывается только при `source in
   ("llm","repair")` (прецедент `plan_delivery_is_semantic`) — fallback-план
   никогда не запускает коммерцию.
3. **Детерминированная валидация плана (не семантика).** Проверяется только
   форма: `_closed()` по enum, `int`-диапазоны, длина `description`, membership
   `service_id` в серверном реестре, отсутствие запрещённых полей (цена/order/
   grant/chat id), `target_message_id` — только существующий id чата. Никаких
   проверок «правильно ли модель поняла».
4. **L1 outage.** Все поля отсутствуют → `single`/`ordinary`; покупка не
   начинается, панель доступна командой `/shop`. Честная деградация, не подмена
   эвристикой.
5. **Риск «второго смыслового контура».** После P6 в обычном чате остаётся ровно
   одно семантическое решение — L1; `shop_task_plan` и
   `shop_moderation_intent` — это планы уже оплаченного/начатого заказа (другой
   вход), их не трогаем. Reviewer должен проверить, что `detect_purchase`
   нигде не вызывается и что новые ветки не содержат списков фраз.
6. **Риск «тихого усечения».** Cap 20 частей и clamp интервала логируются; ответ
   без частей (Writer не разбил) уходит одним сообщением — это наблюдаемый факт,
   а не молчаливая потеря содержимого.
7. **Риск «модель называет цену».** Единственная защита — детерминированная
   сверка чисел с доверенным `price_label`; при расхождении текст уходит без
   чисел, в наблюдаемость — код. Это проверка данных, не смысла.
8. **Риск регрессии reply-привязки.** `reply_to_part="first"` меняет текущее
   поведение multi-частей (сейчас reply у каждой); проверить, что
   `_validate_plan_target` и `remember_bot_reply` работают на первой части, и
   что «gone target»-fallback `_send_once` не ломает серию.

---

## Итог (одной строкой каждому)

* **A.** `delivery_shape: single|multi` (+ `part_interval_ms`, `reply_to_part`) в
  `L1Plan`/`normalize_l1_plan`; потребитель — `direct_chat_service:8297`;
  `response_extent:384-590` удаляется целиком; L1 недоступен → одно сообщение.
* **B.** `request_kind: ordinary|deferred_self|managed_service|admin_action|disallowed`
  (+ `service_id`, `service_params`) в том же плане; цена/права/доступность — только
  серверные; защищённый эффект ловится `action_policy` per-call.
* **C.** `shop.service_offer` через `compose_speech_system`, вход — запрос+контекст+
  характер+реальная услуга+реальная цена, выход — `{"reply"}` и серверный `entry`;
  генерации нет → превью без прозы.
* **D.** P1…P7: аддитивная схема → канон → исполнитель → удаление лексики →
  Writer-инструкция → перенос хука магазина → промпт реакции; без флагов и
  флаг-дня.
* **E.** Fail-closed = дефолты плана + `action_policy` + детерминированная
  проверка формы; никаких словарей, регулярок смысла и «фраз под тест».
