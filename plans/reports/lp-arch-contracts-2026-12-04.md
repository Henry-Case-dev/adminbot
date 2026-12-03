# LP-ARCH: контракты исполнения вместо лексики (решение, 04.12.2026)

Статус: проектные решения. Кода не меняет.
Линия прода: `release-2-58-305` @ `f892c0358` (`2.58.305`). Все утверждения ниже
проверены в этом коммите (`git show f892c0358:<path>`), якоря — по именам
символов, не по номерам строк.

Директива владельца: смысл определяет модель, код владеет исполнением,
авторизацией, валидацией, состоянием и доставкой. Лексическое определение
намерения запрещено (AGENTS.md, «Семантика — модель, исполнение — код»).

## r2 — что изменилось после независимого review

Review: `plans/reports/lp-arch-contracts-review-2026-12-04.md` (NEEDS_FIXES).
r1-структура сохранена; исправлены контракты, а не формулировки.

| ID | Что исправлено в r2 | Раздел |
| --- | --- | --- |
| F1 | media/artifact-предикат больше не опирается на `document` (он всегда не-None); введён `delivery_hint == "media"` + существующие `rich/lore/deep_research`, `delivery_hint` прокидывается в `_send_direct_answer` | A.2, A.3.6 |
| F2 | outage L1 больше не называется байт-паритетом: явный запрос «отдельными сообщениями» получит **одно** сообщение; добавлен обязательный тест | A.4 |
| F3 | «часть» определена честно: блок по пустой строке, а при их отсутствии — непустая строка (line list), cap 20; Writer-инструкция выровнена | A.3.1 |
| F4 | `part_interval_ms` удалён целиком (R-F4): реального «бюджета хода» для сверки нет — `try_acquire` даёт permit без TTL, `route.deadline_seconds` — дедлайн L1-лега (и может быть `None`), а «длинный интервал → расписание» уводил бы в платный `task`. Части идут подряд, пейсинг остаётся в существующем пути отправки | A.1, A.3.2, D |
| F5 | напоминание больше не маппится в `managed_service`; бесплатное напоминание — продуктовый пробел, блокирующий вопрос владельцу; `request_kind=ordinary` + честный ответ | B.2 |
| F6 | moderation-эффект привязан к реальному гейту `shop_votes.KIND_MODERATION` + `action_grants.KIND_MODERATION`; `AUTH_MODERATION` в `action_policy` помечен как неиспользуемый capability-класс | B.4 |
| F7 | P6 разбит: оркестрация `try_natural_purchase` выносится в `execute_service_request` без изменения поведения; pre-L1 pending-session и post-L1 new-request разделены; DI обновляется | B.5, D |
| F8 | тесты магазина не удаляются: общие хелперы выносятся, поведенческие тесты переписываются на структурный вход | D |
| F9 | `NATURAL_PRODUCTS` переезжает в `shop_catalog` в P1, до удаления классификатора; единственный источник валидации `service_id` | B.1, D |
| F10 | `managed_service` исполняется только в адресованном Direct-ходе; initiative-план с этим полем ничего не запускает | B.5 |
| F11 | после `execute_service_request` — короткое замыкание хода (`handled` → `return`), Writer не отвечает | B.5, C.6 |
| F12 | при расхождении чисел не режем токены: ответ заменяется серверным превью (грамматика цела) | C.5 |
| F13 | `turn_types.plan_schema="l1_plan_v2"` — версия turn-policy (общая для Direct/Initiative); поля L1 её не меняют → bump не нужен | D |
| F14 | перед удалением лексики — ограниченная целевая проверка эмиссии `delivery_shape`/`request_kind` реальным L1, evidence прикладывается | D |

## Проверенные точки входа

| Что | Где (символ) |
| --- | --- |
| L1-план | `services/direct_l1.py::L1Plan`, `normalize_l1_plan`, `plan_delivery_is_semantic` |
| JSON-канон L1 | `services/chat_prompts.py::DIRECT_L1_PLANNER_SYSTEM_PROMPT` (активная ревизия SC12) |
| Потребитель доставки | `services/direct_chat_service.py::_send_direct_answer`, вызов из `_handle_*` рядом с `plan_delivery_is_semantic` |
| Артефакт ответа | `services/response_document.py::document_from_answer` (всегда возвращает `ResponseDocument`) |
| Мультисообщение (директивы) | `services/managed_directives.py::_split_separate_messages`, `_execute_loop` (доставка по `step["separate"]`) |
| Узкое горло отправки | `services/smartmodule_utils.py::send_chunked_reply` (reply только первой части) |
| Магазин: оркестрация | `handlers/shop_panel.py::try_natural_purchase` (`_consume_pending_session`, `_resolve_natural_duration`, `_render_session_preview`) |
| Магазин: NL-классификатор (под удаление) | `services/shop_natural_purchase.py::detect_purchase`, `parse_detection` |
| Магазин: план поручения | `services/shop_task_plan.py::SHOP_TASK_PLAN_SYSTEM_PROMPT`, `parse_plan` |
| Полномочия инструментов | `services/action_policy.py::AUTH_CLASS_REQUIREMENT`, `services/action_runtime.authorize_action` (в `ToolRouter.dispatch`) |
| Полномочия модерации | `services/shop_votes.KIND_MODERATION`, `services/action_grants.KIND_MODERATION` |
| Отложенный follow-up бота | `services/direct_chat_service.py::_f6_create_future_intent` → `services/mca_intents` |
| Реестр промптов / сборка речи | `services/prompt_registry.declare_prompt`, `services/prompt_composer.compose_speech_system` |
| Версия turn-policy | `services/turn_types.py::TurnPolicy.plan_schema = "l1_plan_v2"` |

---

## A. Контракт формы доставки

### A.1. Поля и enum в существующей схеме плана

Новые **необязательные** поля того же L1-плана. Никакого второго плана.
Валидация — детерминированная в `normalize_l1_plan` (`_closed` /
`_optional_positive_int`).

```jsonc
"delivery_shape":  "single | multi",   // L1_DELIVERY_SHAPES, default "single"
"reply_to_part":   "first | each"      // L1_REPLY_PARTS, default "first"
```

* `delivery_shape` — единственный источник решения «одним сообщением /
  несколькими». Отсутствие/мусор → `"single"` (fail-closed).
* `reply_to_part` — к какой части привязан Telegram-reply. `"first"` (default)
  совпадает с семантикой `send_chunked_reply` (`reply_id` только для `index==0`);
  `"each"` — только по явному решению модели.
* **Интервала между частями нет (R-F4).** `part_interval_ms` удалён из контракта:
  у хода нет реального бюджета, с которым можно сверить `(частей-1)*interval`
  (`ChatConcurrencyPool.try_acquire` выдаёт permit без TTL, `route.deadline_seconds`
  — дедлайн L1-лега, может быть `None`), а «длинный интервал → планируемый путь»
  означал бы платный `task`, то есть монетизацию обычной просьбы. Части
  отправляются подряд, без `asyncio.sleep` между ними (так же вёл себя и
  лексический детектор: интервала он никогда не порождал). Пейсинг остаётся
  исключительно в существующем пути отправки (`SUMMARY_CHUNK_DELAY` для чанков,
  `TelegramRetryAfter`-повтор в `send_chunked_reply`).
* Привязка цели остаётся в существующих полях: `delivery` (`chat|reply`,
  `L1_DELIVERY_MODES`) + `target_message_id`, валидация —
  `_validate_plan_target(self.db, chat_id, l1_plan, mode="reply")`.

`delivery_shape` не дублирует `delivery_hint` (`plain|rich|media`): первое — про
число сообщений, второе — про канал/артефакт (см. A.3.6).

### A.2. Кто и где потребляет

* **Planner** — тот же вызов L1 и тот же канон: новые строки схемы (A.1, B.1) +
  два абзаца правил («просьба отдать материал по частям = `multi`; просьба одним
  сообщением = `single`»; категория/услуга — только из закрытого набора).
  Списков фраз в канон не добавляется. Обещания паузы/таймера между сообщениями
  в каноне нет: такого механизма у доставки не существует.
* **Direct** — в точке вызова вместо
  `separate=_extent.explicit_separate_messages(query)` передаётся результат
  `direct_l1.plan_delivery_shape(l1_plan)` → `("single"|"multi",
  "first"|"each")`: тонкий аксессор, читающий только
  `delivery_shape`/`reply_to_part` и требующий `source in ("llm","repair")`
  (прецедент `plan_delivery_is_semantic`).
* **_send_direct_answer** получает новые kwargs:
  `delivery_hint: str = "plain"` (из `response_plan.delivery_hint`) и
  `reply_to_part: str = "first"`. Параметр `separate: bool` остаётся (это уже
  результат плана).
* **Writer** — структурная инструкция: при `multi` части разделяются пустой
  строкой, допустим и «чистый список» по строке на пункт (A.3.1). Форма
  гарантируется промптом, а не разбором смысла в коде.
* **Managed directives** уже соответствуют: `step["separate"]` из
  типизированного плана (`shop_task_plan.parse_plan`), `proxy.assert_live()`
  перед каждой отправкой. Не меняются.

### A.3. Правила исполнения (`_send_direct_answer`)

1. **Что такое «часть» (единый контракт, F3).** `_separate_answer_parts`
   вызывает `managed_directives._split_separate_messages` (граница — пустая
   строка, `re.split(r"\n\s*\n")`, cap `MAX_DELIVER_MESSAGES = 20`). Если это
   дало <2 частей, а ответ — чистый список (2..20 непустых строк), частью
   становится каждая непустая строка. Это поведение **сохраняется и
   документируется** как контракт: «часть = блок по пустой строке; если блоков
   нет и ответ является списком строк — часть = строка, максимум 20». Writer-
   инструкция обязана это повторять, иначе Writer и исполнитель расходятся.
   Одно сообщение — всегда допустимый результат (когда частей <2).
2. **Последовательная отправка без интервала (R-F4).** Части уходят подряд, без
   `asyncio.sleep` между ними: интервала в контракте нет, и лексический детектор
   его никогда не порождал. Пейсинг остаётся в существующем пути
   (`send_chunked_reply`: `SUMMARY_CHUNK_DELAY` для чанков одного сообщения,
   `TelegramRetryAfter`-повтор); серия частей ничего к нему не добавляет.
3. **Durable-гейт перед каждой частью** (прецедент `managed_directives`:
   `proxy.assert_live()` до каждой отправки): отменённый/истёкший ход не
   публикует остаток серии.
4. **reply_to**: `"first"` — только первой части (исправляет текущее
   дублирование: сейчас один и тот же `reply_to` уходит в каждую рекурсивную
   отправку); `"each"` — во все.
5. **Возврат** — id первой доставленной части; `remember_bot_reply`/ledger — по
   первой части.
6. **Media/artifact-предикат (F1).** Multi отключается только при реальном
   не-текстовом артефакте:
   `delivery_hint == "media"` **или** `rich`/`lore`/`deep_research`.
   `document` предикатом быть не может: `response_document` вычисляется
   безусловно (`document_from_answer(answer)` всегда возвращает объект), и
   проверка `not document` сделала бы multi недостижимым. Для structured-HTML
   ветки `document` остаётся контейнером текста, а не признаком медиа.
   `delivery_hint` обязан быть прокинут (A.2), иначе предикат не работает.
7. **Предел числа частей** — существующий `MAX_DELIVER_MESSAGES=20`
   (анти-флуд), не новая квота; превышение логируется и серия режется по
   существующему правилу.

Проверки: plain `document` + `multi` → N отправок; `delivery_hint="media"` +
`multi` → одна; line-list + `multi` → по строке; `multi` без пустых строк и без
списка → одно сообщение; части уходят без паузы между отправками.

### A.4. Planner недоступен (F2 — изменение поведения, не паритет)

`l1_plan is None` / `source="fallback"` → `plan_delivery_shape(...)` →
`("single", "first")` → **одно сообщение**.

Это **осознанное изменение** относительно r1-формулировки «байт-паритет»:
сегодня лексический детектор работает независимо от L1, поэтому явная просьба
«отправь отдельными сообщениями» при L1-outage всё равно делила ответ. После
P4 такого пути нет, и пользователь получит одно сообщение. Паритет сохраняется
только для reply-привязки (`l1_plan=None` → `_reply_target = message.message_id`).

Обязательный тест: L1 `None`/`fallback` + явная просьба о частях → ровно одна
отправка (`test_planner_outage_delivers_explicit_separate_request_as_single_message`).
Это fail-closed и приемлемо: без модели форма не угадывается.

### A.5. Удаляемый/заменяемый список

Удалить в `services/response_extent.py` весь блок OBS-2:

```
_SEPARATE_MESSAGES_RE, _SEPARATE_TERM_RE, _NEGATION_ADVERBS, _DIRECT_NEGATION_RE,
_NEGATED_PREDICATE_RE, _IMPERATIVE_SEND_RE, _SUBORDINATOR_RE, _ADVERSATIVE_RE,
_SENTENCE_BREAK_RE, _CONTRAST_RE,
_term_directly_negated, _term_in_contrast, _predicate_link_ok,
_term_negated_by_predicate, _term_negated_after, _FINAL_ONE_IMPERATIVE_RE,
_ONE_WORD_RE, _final_one_message_request, _term_has_positive_request,
_term_requests_separate, explicit_separate_messages
```

Точки вызова (полный список на `f892c0358`):

| Файл | Символ | Действие |
| --- | --- | --- |
| `services/direct_chat_service.py` | вызов `_extent.explicit_separate_messages(query)` | заменить на `plan_delivery_shape(l1_plan)` |
| `services/direct_chat_service.py` | `_send_direct_answer(..., separate=...)` | параметр остаётся; источник значения — план |
| `services/direct_chat_service.py` | `_separate_answer_parts` | остаётся исполнительным примитивом (A.3.1) |
| `tests/test_prod_exec_followup_2026_12_04.py` | тесты распознавателя | удалить (см. D) |

Соседний лексический механизм (честно, вне этого контракта):
`response_extent.explicit_form_override` (`_EXPLICIT_SHORT_RE`/`_EXPLICIT_LONG_RE`)
и `response_extent.build_tool_plan` (`_MULTI_READ_RE`/`_TOOL_HINT_RE`) — всё ещё
лексика; их заменяют существующие структурные `extent`/`form_override`/
`capabilities_needed`/`execution_mode` отдельной задачей. `classify_request`
уже структурный (ветвлений по словам нет) — его не причислять к дефекту.

---

## B. Контракт категории продукта

### B.1. Enum и поля

```jsonc
"request_kind": "ordinary | deferred_self | managed_service | admin_action | disallowed"
```

Закрытый набор `L1_REQUEST_KINDS`; отсутствие/мусор → `"ordinary"`
(обратная совместимость и fail-closed: без явного решения модели ничего
управляемого не запускается).

Служебные поля только для `managed_service`:

```jsonc
"service_id": "personality | task | moderation | image_generation",
"service_params": {"description": "<до 4000 символов>", "duration_seconds": 3600}
```

**Источник истины для `service_id` (F9):** `services/shop_catalog.NATURAL_PRODUCTS`
— новое подмножество `ProductKey`, переносится туда в P1, **до** удаления
классификатора. `shop_natural_purchase.NATURAL_PRODUCTS` на время перехода —
тонкий алиас; после P6d ссылок на него нет. Неизвестный id отбрасывается,
`request_kind` деградирует до `ordinary` с честным ответом. В `service_params`
нет цены, суммы, валюты, order id, grant, chat/user id — только свободный текст
и срок.

### B.2. Серверное отображение

| `request_kind` | Серверный путь | Деньги/права |
| --- | --- | --- |
| `ordinary` | обычный ответ Direct (Writer); инструменты — по существующим гейтам | нет платежа |
| `deferred_self` | `_f6_create_future_intent` → `mca_intents` (`origin=explicit_request`, `activation_condition=time_due`); план может прислать только `follow_up\|open_dispute` (`direct_l1.FUTURE_INTENT_KINDS`), остальные kinds `mca_intents` плану недоступны | бесплатно; лимит `mca_gates.intent_candidates_max()` |
| `managed_service` | `handlers/shop_panel.execute_service_request(plan, message)` → панель/каталог/оплата/подписанный исполнитель | цена/тариф — только `shop_catalog`; оплата — `ShopPaymentService` |
| `admin_action` | модерация — жизненный цикл голосования `shop_votes`/`action_grants`; будущие инструменты — только с явным `auth_class`-тегом | grant проверяется в своём runtime (см. B.4) |
| `disallowed` | ничего не исполняется | отказ в характере |

**Напоминания (F5).** Бесплатного пользовательского «напомни в 15:00» в продукте
нет — это факт, а не выбор контракта. Решение:

* обычная личная просьба о напоминании → `request_kind="ordinary"` и **честный
  ответ**, что бесплатного напоминания нет;
* отказ обязан опираться на реальный сигнал, а не на формулировку: в реестре
  инструментов/возможностей нет никакой reminder-capability, поэтому бот **не
  обещает** «я напомню» и не изображает таймер. Это утверждение о фактическом
  отсутствии механизма (тот же класс, что `REASON_NO_TOOL` в
  `direct_capabilities`), а не список запрещённых фраз;
* контракт **не** превращает напоминание в `managed_service` и не предлагает
  платный `task` как замену: это продуктовое решение владельца, а не агентское.
  Возможный бесплатный reminder-scope — отдельное решение владельца и отдельный
  `request_kind`; до него такого члена enum нет;
* `deferred_self` — только собственный follow-up бота, не пользовательский
  таймер. Прежнее поведение `detect_purchase` («продолжительное/отложенное
  поручение = покупка») не является прецедентом, который надо сохранять.

Открытый продуктовый вопрос (блокирует только эту функцию, не остальной контракт):
нужен ли бесплатный личный reminder и в каком объёме. Пока ответа нет —
`ordinary` + честный отказ.

### B.3. Цена, доступность, права — не от модели

Инвариант: модель не возвращает цену, сумму, валюту, order id, grant, chat_id,
user_id; этих полей нет в схеме, попытка игнорируется нормализатором.
Цена/тарифы/доступность читаются сервером (`shop_catalog.get_spec`/`effective`,
`ShopPanelService`), списание — по `ctx`, не по аргументам модели.
`service_params.duration_seconds` — пожелание пользователя; сервер сводит его к
реальному тарифу (`_resolve_natural_duration`) или задаёт один вопрос.

### B.4. Защищённый эффект внутри составной задачи (реальные гейты, F6)

`request_kind=ordinary` не является разрешением. Реально существующие пути:

1. **Инструменты через `ToolRouter.dispatch`** → `action_runtime.authorize_action`
   → `action_policy.AUTH_CLASS_REQUIREMENT`. Сегодня **ни один model-callable
   инструмент не требует grant**: классы в `capability_registry.CAPABILITY_METADATA`
   — `memory_read`/`external_read` (`REQUIRE_NONE`), `paid_media`
   (`REQUIRE_USER_TURN`), `admin` у `deep_diagnostics`
   (`REQUIRE_EXISTING_GATE` — существующий гейт диагностики, не grant).
2. **`managed_directive` — не model-callable.** Его нет в
   `direct_capabilities.CAPABILITY_TOOLS`, `capability_of("managed_directive")`
   возвращает `""` → `authorize_action` даёт default-allow, и это не дыра:
   `capability_registry` прямо документирует «no canonical tool maps to it;
   `ToolRouter` never receives it from model arguments». Реальная authority —
   серверная: grant проверяется в runtime директив
   (`managed_directives._grant_problem`, `action_grants.managed_action_gate`)
   перед каждым шагом. План не может вызвать директиву как инструмент.
3. **Модерация — vote + grant, а не ToolRouter.** `action_policy.AUTH_MODERATION`
   объявлен в таблице классов, но **ни одна capability в
   `capability_registry.CAPABILITY_METADATA` не имеет `auth_class="moderation"`**.
   Эффект исполняется жизненным циклом голосования: `shop_votes.KIND_MODERATION`
   → `shop_vote_lifecycle` → `action_grants.KIND_MODERATION`
   (`SENSITIVE_SCOPE_KINDS`). План не может «добавить» голос или grant: их
   создаёт сервис голосования по своим правилам.
   Если в будущем появится model-callable инструмент модерации, он обязан нести
   `auth_class="moderation"`; тогда `AUTH_CLASS_REQUIREMENT[AUTH_MODERATION] =
   REQUIRE_GRANT` заработает автоматически. Это условие на будущее, а не
   описание текущего пути.
4. **`admin_action`** поэтому определён только над существующими эффектами:
   модерация через голосование и будущие инструменты с явным `auth_class`-тегом.
   «Забань Z» как прямой инструмент сегодня не существует — нечего обходить.

Инвариант сохраняется: ошибочная метка `ordinary` не открывает защищённый
эффект, потому что решение принимает сервер per-call в своём runtime
(grant/голос/существующий гейт), а не план и не текст запроса. Составной план не
может обойти гейт: он вызывает тот же сервис/runtime-проверку, что и одиночный.

### B.5. Где принимается решение, перенос хука и границы (F7, F10, F11)

Сегодня `try_natural_purchase` вызывается **до** L1 и внутри делает второй
семантический вызов (`detect_purchase`), а также содержит всю оркестрацию:
pending-session, `_natural_product`, `INTAKE_PRODUCTS`, `_resolve_natural_duration`,
создание сессии, `_render_session_preview`/выбор срока. Второй смысловой контур —
только `detect_purchase`; оркестрация — нет.

Целевая схема:

1. **Extract, без изменения поведения:** тело `try_natural_purchase` делится на
   `try_pending_session(bot, message, text)` (только `_consume_pending_session`)
   и `execute_service_request(plan, message)` (всё остальное, принимает
   структурные `service_id`/`service_params` вместо `DetectedPurchase`).
   Обе функции живут в `handlers/shop_panel.py`; дублирования нет.
2. **Pre-L1** остаётся только `try_pending_session` — это продолжение состояния,
   а не классификация.
3. **Post-L1** (в адресованном Direct-ходе, после плана): при
   `request_kind == "managed_service"` вызывается `execute_service_request`.
   Возврат `handled=True` → `_mark_turn_text_replied(chat_id)` + `return`
   (F11): Writer не отвечает, двойного ответа нет.
4. **Только Direct (F10).** Ветка исполнения находится в адресованном
   Direct-ходе. `plan_initiative_decision` использует тот же `L1Plan`, но
   исполнитель магазина там не вызывается: `managed_service` в
   автономном/инициативном плане игнорируется и логируется
   `service_request_ignored_autonomous`. Тест: initiative-план с
   `managed_service` не создаёт сессию/заказ.
5. `detect_purchase` и промпт-блок `shop.natural_purchase.intent` удаляются
   только на P6d, после перевода тестов (D). `NATURAL_PRODUCTS` к этому моменту
   уже живёт в `shop_catalog` (B.1).
6. DI: `bot.py` передаёт в `DirectChatService` оба хука; имена/сигнатуры
   обновляются вместе с прямыми тестами хука.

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
приходят `prompt_composer.compose_speech_system(chat_id=…, writer="shop_offer",
base_prompt=<block text>, profile=PROFILE_SPEECH_PLAIN, include_speech_base=True,
…)` — тот же путь, что у инициативы/мемов. Второго композера и ручной вклейки
Core нет.

### C.2. Входная схема (факты только из сервисов)

```jsonc
{
  "request_text": "<исходная просьба пользователя>",
  "context": "<окно диалога: имена/реплики/медиа-маркеры, без промптов>",
  "service": {"id": "personality|task|moderation|image_generation",
               "title": "<из каталога>",
               "available": true,
               "duration_options": [{"seconds": 3600, "price_label": "<строка из каталога>"}],
               "entry": {"kind": "panel", "label": "<подпись кнопки из каталога>"}}
}
```

`price_label` — готовая серверная строка; модель не считает и не форматирует
цены. При `available=false` блока `duration_options` нет, а задание требует
честно сказать о недоступности.

### C.3. Выходной контракт

```jsonc
{"reply": "<одна естественная реплика>"}
```

Один текстовый ответ, без markdown-разметки, без списков шаблонов, без
служебных меток; объём — по `extent` плана (обычно `compact`). Платёжный вход
(`entry`: кнопки/`callback_data`/сессия панели) **не** приходит от модели: его
собирает `handlers/shop_panel` из каталога и `PanelSession`. Объект ответа =
`{reply, entry|None}`, `entry` заполняет код.

### C.4. Нет каталога фраз

Одна задача + факты + характер. Новая формулировка пользователя не требует
правки кода. Никаких шаблонных заготовок «на случай».

### C.5. Числа (F12)

Проверка — детерминированная сверка данных, не смысла: каждое число в `reply`
обязано присутствовать в доверенных `price_label`/`duration_options`. При
расхождении **не вырезаем токены** (это ломает речь): ответ модели не
публикуется, вместо него уходит серверное превью панели (существующий
`_render_session_preview`) и пишется `service_offer_numbers_mismatch`. Цена
никогда не «исправляется» подписью модели.

### C.6. Генерация недоступна

Показывается существующее превью панели (`_render_session_preview`) без прозы;
в наблюдаемость — `service_offer_prose_skipped` с причиной.
Короткое замыкание (F11): и при наличии прозы, и при её отсутствии после
обработки запроса ход завершается (`handled` → `return`), Writer не вызывается.

---

## D. Порядок миграции и совместимость

| Фаза | Что | Тип | Совместимость |
| --- | --- | --- | --- |
| P1 | `L1Plan` + `normalize_l1_plan`: `delivery_shape`, `reply_to_part`, `request_kind`, `service_id`, `service_params`; enum-константы; **перенос `NATURAL_PRODUCTS` в `shop_catalog`** | аддитивная схема (новая ревизия канона + `PREV_*`) | старые планы валидны: нет полей → `single`/`ordinary` |
| P2 | канон L1: строки схемы для delivery-полей (`delivery_shape`/`reply_to_part`) и для `request_kind`/`service_id`/`service_params` + 2 абзаца правил (доставка, категория) | prompt-миграция (ADR-1013-3 ladder) | откат на `PREV_*` |
| P3 | `_send_direct_answer`: `delivery_hint`-предикат, `reply_to_part`, `plan_delivery_shape`, отправка частей подряд | рефакторинг поведения (дефолты прежние) | без плана — одно сообщение |
| P3.5 | **целевая проверка перед удалением (F14/N2/N3):** прогон **на каноне P2** (до релиза P2/P3/P4) 6-10 представительных запросов через реальный L1 (позитив multi, негатив/отрицание, «одним сообщением», список строк, media, outage); фиксируются **сырые** `delivery_shape`/`request_kind` как evidence; любой неверный негатив (multi вместо single) блокирует P4 | smoke-evidence | без неё P2/P3/P4 не релизить |
| P4 | **удаление** лексического блока `response_extent` + вызов | чистый рефакторинг | fallback = одно сообщение (A.4) |
| P5 | Writer-инструкция «multi ⇒ части через пустую строку / список по строке» | prompt-миграция | без неё multi деградирует в `single` |
| P6a | extract: `try_pending_session` + `execute_service_request` из `try_natural_purchase`, **без изменения поведения**; DI (`bot.py`) | рефакторинг | поведение то же, тесты зелёные |
| P6b | post-L1 ветка `managed_service` + short-circuit + Direct-only guard | read-path | `request_kind` из P1 |
| P6c | тесты магазина: вынести `RoutedLLM`/`_effects`/`detection_json` в `tests/shop_helpers.py`, поведенческие тесты переписать на `execute_service_request`/структурный план | тесты | покрытие сохраняется |
| P6d | удалить `detect_purchase`/`parse_detection`/`DetectedPurchase`/`_SYSTEM_PROMPT` + блок `shop.natural_purchase.intent` | удаление второго контура | `service_id` уже из `shop_catalog` |
| P7 | `shop_service_reaction` + `shop.service_offer` + подключение к панели | новый контракт | без LLM — превью без прозы |

Почему без flag-day: «выключатель» — дефолты полей. P4 нельзя раньше P2+P3
(иначе форма пропадёт), но и держать лексику после P3 бессмысленно: P2/P3/P4 —
один релиз. Перед ним P3.5 прогоняется **на каноне P2** (N2), поэтому
P2/P3/P4 не релизятся, пока smoke не подтвердил эмиссию полей. P6 идёт
отдельными шагами, каждый со зелёными тестами; P6a не меняет поведение.

Схемы БД не меняются. Версионирование — ревизия `prompt_registry` +
`prompt_migrations`.

**`plan_schema` (F13).** `turn_types.TurnPolicy.plan_schema = "l1_plan_v2"` —
версия turn-policy, общая для Direct и Initiative (`test_ur_turn_engine`
проверяет их равенство), а не версия набора полей L1. Аддитивные необязательные
поля политику хода не меняют → bump не нужен, тест не трогаем. Если позже
изменится сама политика хода — bump с обновлением теста.

Тесты:

* **Удалить:** только тесты лексического распознавателя в
  `tests/test_prod_exec_followup_2026_12_04.py`.
* **Переписать на план:** end-to-end «отдельные сообщения» (сейчас на тексте
  запроса) → `plan.delivery_shape="multi"`; добавить outage-тест (A.4),
  media-тест (A.3.6), line-list-тест (A.3.1), «части без паузы» (A.3.2).
* **Не удалять, а переписать/переиспользовать (F8):**
  `tests/test_shop_natural_purchase.py` покрывает order-on-confirm, free task,
  admin bypass, image-pack invoice, moderation intake, pending session,
  short-circuit/fall-through. Хелперы (`RoutedLLM`, `_effects`, `detection_json`)
  нужны `test_shop_release_258298.py` — вынести в общий модуль, тесты перевести
  на структурный вход. Удаление файла целиком запрещено.
* **Обязаны остаться как есть:** `managed_directives` separate/interval-grant;
  `test_prod_agentic_delivery_258302.py::_split_separate_messages`;
  `_separate_answer_parts` executor-тесты; `test_action_runtime_authorization`;
  `test_shop_moderation_intent`; `test_shop_personality_task_effects`;
  `test_schedule_calendar`; канон/регистр-аудиты (`test_asap2_clar_contract`,
  `test_evol018_prompt_audit` — обновить ожидаемые записи, не ослабляя).

---

## E. Риски и fail-closed

1. **Неоднозначный запрос.** Дефолт `ordinary` + одно сообщение: ничего
   управляемого и ничего платного не стартует; при сомнении модель использует
   существующий `needs_clarification`. Код фразы не матчит.
2. **Ошибочная метка `managed_service`.** Показывается превью checkout; оплаты
   нет до подтверждения; цена — из каталога. Плюс условие исполнения
   `source in ("llm","repair")` — fallback-план коммерцию не запускает.
3. **Детерминированная валидация плана.** Только форма: enum, положительные
   `int` без искусственных потолков (длина текста ограничена физическим лимитом
   Telegram), длина `description`, membership `service_id`, отсутствие
   запрещённых полей, `target_message_id` — существующий id чата. Никаких
   проверок «правильно ли модель поняла».
4. **L1 outage.** Нет полей → `single`/`ordinary`; покупка не начинается,
   панель доступна `/shop`. Явный запрос частей получает одно сообщение (A.4) —
   это зафиксированное изменение, покрытое тестом.
5. **Второй смысловой контур.** После P6d в обычном чате одно семантическое
   решение — L1. `shop_task_plan`/`shop_moderation_intent` — планы уже начатого
   заказа (другой вход), не трогаются.
6. **Тихое усечение.** Cap 20 логируется; ответ без частей уходит одним
   сообщением; паузы между частями нет, поэтому нечего «сокращать».
7. **Числа.** Единственная защита — сверка с доверенным `price_label`; при
   расхождении публикуется серверное превью (C.5), без вырезания токенов.
8. **reply-привязка.** `reply_to_part="first"` меняет текущее поведение
   (сейчас reply у каждой части): проверить `_validate_plan_target`,
   `remember_bot_reply` и «gone target»-fallback `_send_once`.
9. **Незакрытый продуктовый пробел.** Бесплатное напоминание отсутствует;
   контракт это не «решает» в пользу магазина (B.2). Вопрос владельцу
   формулируется один раз; он не блокирует A/C/D.

---

## Итог

* **A.** `delivery_shape: single|multi` + `reply_to_part` в `L1Plan` (интервала
  между частями нет — R-F4); предикат media — `delivery_hint`, не `document`;
  части = блок по пустой строке или строка списка (cap 20), отправка подряд;
  лексический блок `response_extent` удаляется целиком; outage → одно сообщение
  (изменение задокументировано и покрыто тестом).
* **B.** `request_kind: ordinary|deferred_self|managed_service|admin_action|disallowed`
  (+ `service_id` из `shop_catalog.NATURAL_PRODUCTS`, `service_params`); цена и
  права только серверные; среди model-callable инструментов grant не требует
  никто, `managed_directive` — серверная authority директив, модерация — через
  `shop_votes`/`action_grants`; `managed_service` — только в Direct; напоминания
  не монетизируются и не обещаются (B.2).
* **C.** `shop.service_offer` через `compose_speech_system`; вход — запрос,
  контекст, характер, реальная услуга, реальная цена; выход `{"reply"}` +
  серверный `entry`; числа сверяются, при расхождении — серверное превью;
  `handled` завершает ход (Writer молчит).
* **D.** P1 → P3 → **P3.5 evidence** → P4 → P5 → P6a…P6d → P7; без флагов и
  флаг-дня; тесты магазина переписываются, не удаляются; `plan_schema` не
  бампается (это turn policy).
* **E.** Fail-closed = дефолты плана + `source`-условие + реальные серверные
  grant/голос-гейты + детерминированная проверка формы; никаких словарей и
  регулярок смысла.
