# EPIC-LIVING-PERSONALITY — Adaptive Voting Engine: контракты (дизайн)

Дата: 2026-12-04. Статус: проектные решения, продукт не менялся, миграция не применялась, деплой не выполнялся.
Основание: `plans/owner_inputs/2026-12-04-adaptive-voting-engine.md` (владелец, полностью), задача `LP-VOTING-CONTRACTS-01`.
Линия прода: `release-2-58-307` @ `0290fe3fe` (замороженный кандидат 2.58.307). Все утверждения ниже сверены в этом коммите (`git show release-2-58-307:<path>`); ссылки — на символы, не на номера строк.

Проверенные точки входа (реальный код, не предположения):

| Что | Где |
|---|---|
| Durable-хранилище голосований | `services/shop_votes.py::ShopVoteStore`, `VoteRecord`, `Ballot`, `SHOP_VOTES_DDL_ALL`, `SHOP_VOTES_SCHEMA_VERSION = 55` |
| Текущая «политика» (кворум/таймер) | `services/shop_votes.py::VotePolicy`, `vote_policy()`, `resolve_quorum`, `DEFAULT_POLL_SECONDS = 600`, `DEFAULT_QUORUM = 3`, `MIN_POLL_SECONDS = 5`, `MAX_POLL_SECONDS = 2_628_000` |
| Жизненный цикл опроса | `services/shop_vote_lifecycle.py::ShopVoteLifecycle` (`publish_moderation`, `_publish`, `_tally`, `_finalize`, `_execute_approved`, `_apply_moderation`, `_apply_personality`, `recover_stale`, `expire_roles`, `cancel`, `owner_decision`), `ShopVoteLifecycleWorker.tick` |
| Эффекты магазина | `services/shop_vote_effects.py::build_moderation_handler`, `build_personality_vote_handler`, `_checkpoint_cb`, `_resume_pending` |
| Checkout-сеанс и предпросмотр | `services/shop_moderation_intake.py::ShopModerationIntake.describe/_preview/confirm/refresh_preview/edit_field`, `preview_fingerprint` |
| Семантика действия и права | `services/shop_moderation_intent.py::MODERATION_CAPABILITIES`, `IntentDraft`, `validate_frozen_intent`, `inspect_chat_decision`, `count_eligible_voters`, `verify_target`, `execute_capability`, `build_terms_text` |
| Заказы, платежи, возвраты | `services/shop_orders.py::Order`, `Quote`, `RefundScenario`, `decide_refund`; `services/shop_service.py`; `services/shop_store.py` |
| Гранты и защищённый эффект | `services/shop_grants.py::ActionGrantsPort.issue_for_order`, `SENSITIVE_GRANT_AUTH_CLASSES`; `services/action_grants.py::managed_action_gate`, `_param_matches` |
| События Telegram-опроса | `handlers/shop_votes.py::shop_vote_answer` (`poll_answer`), `shop_vote_closed` (`poll`) |
| Профиль активности (источник) | `services/database.py::users_meta` (DDL и `touch_user_meta`/`refresh_users_meta`), `get_active_participants`; `services/addressee_resolution.py`; `services/chat_statistics.py` |
| Время чата | `services/chat_clock.py::TimeSnapshot`, `resolve_chat_timezone_sync`, `local_wall_to_utc` |
| Промпт-реестр | `services/prompt_registry.py::declare_prompt`, `FACTORY_SET_SHA256_12`, `factory_revision`; блоки `shop.task_plan`, `shop.moderation.intent` |
| Назначение служебной модели | `services/model_slots.py::TEXT_TASKS`, `task_call_kwargs`; `services/llm_client.py::generate_with_metadata`, `LLMCompletion` |
| Админ-настройки и инспектор | `web/api/shop.py::_voting_payload`, `shop_admin_update_voting`, `_admin_actions`, `shop_admin_cancel_vote`; `web/app.js` |
| Симуляция | `tests/support/vote_simulation.py::build_stack`, `VoteSimStack`, `purchase`, `publish_via_worker`, `restart`, `FakeTelegramSession`; `tests/test_vote_simulation_acceptance.py` |
| Миграции | `services/database.py::_run_migrations`, `_migrate_shop_votes_v55`, `MigrationStep`; текущий head — v59 |

---

## 1. Карта переиспользования (пять логических частей)

Второй системы голосований, второго store участников, второго LLM-клиента и второй симуляции не создаётся.

| Логическая часть (owner §2) | Владелец в репозитории | Что расширяется | Что НЕ создаётся |
|---|---|---|---|
| 1. Chat Participation Profile (§2.1, §3) | существующие агрегаты `smart_messages`/`users_meta` (`services/database.py`) + история `shop_votes` | новый **чистый read-модуль** `services/shop_participation.py` (агрегатор, без своего хранилища): читает `users_meta`, `get_active_participants`, `get_chat_member_count`, `get_chat_administrators`, `shop_votes`/`shop_vote_ballots`; кэш в процессе с TTL | нет второй таблицы участников, нет второго «профиля личности», нет истории сообщений в новом месте, нет online/read-receipt |
| 2. Vote Policy Planner (§2.2, §4, §5) | существующий `services/llm_client.py` (`generate_with_metadata`) + `services/model_slots.py::TEXT_TASKS` + `services/prompt_registry.py` | новый `services/shop_vote_policy.py` (промпт + вызов + разбор), новый блок `shop.vote_policy` и новая запись `TEXT_TASKS ("shop.vote_policy", … "service")` с наследованием служебной модели по умолчанию | нет второго LLM-клиента/провайдера, нет редактирования Personality Core, нет второго «семантического» контура для того же решения |
| 3. Vote Policy Validator (§2.3, §6) | тот же новый `services/shop_vote_policy.py`, детерминированная часть; каталог последствий — рядом с `MODERATION_CAPABILITIES` (см. §2.3 ниже) | таблица классов последствий + проверки; использует `verify_target`, `getChatMember` (права бота), `managed_action_gate` как независимого арбитра | нет словарей фраз, нет регулярных выражений смысла, нет «второй авторизации» |
| 4. Vote Notification Coordinator (§2.4, §7) | `services/shop_vote_lifecycle.py` (единственный worker) + `bot.send_message`/`pin_chat_message` | новый `services/shop_vote_notify.py` (выбор получателей и отправка), вызываемый **только** циклом `ShopVoteLifecycleWorker`; durable-поля идемпотентности в `shop_votes` | нет отдельной кампании напоминаний, нет второго планировщика, нет личных сообщений без согласия |
| 5. Vote Lifecycle (§2.5, §9–§14) | `services/shop_vote_lifecycle.py` (уже единственный durable-цикл), `services/shop_orders.py`, `services/action_grants.py` | политика фиксируется в `shop_votes` (v60) и читается существующим циклом; tally/досрочное завершение/три срока/повторная валидация после простоя | нет переписывания контура, нет второго исполнителя, нет второй очереди |

Явный запрет дублирования (проверяется в review):

- `services/shop_votes.py` остаётся **единственным** store голосов/бюллетеней/сеансов; никакой `vote_store_v2`.
- `users_meta`/`smart_messages` остаются **единственным** источником активности участников; `shop_participation` — производный кэш, не хранилище.
- `services/llm_client.py` — единственный клиент; planner использует `generate_with_metadata`, не `httpx`/`openai` напрямую.
- `tests/support/vote_simulation.py` — единственная симуляция; расширяется planner-seam'ом и профилем, второй harness не создаётся.
- `ShopVoteLifecycleWorker` — единственный цикл, который закрывает опрос, отправляет напоминания и применяет эффект; `poll_answer` только пишет бюллетень.
- Промпты: добавляются только `shop.vote_policy` (планирование условий) и `shop.vote_proposal` (короткая подводка); существующие `shop.moderation.intent`, `shop.moderation.edit_intent`, `shop.task_plan` и Personality Core владельца не редактируются.

---

## 2. Типизированные контракты

### 2.1. `ChatParticipationProfile` (owner §3)

Новый модуль: `services/shop_participation.py`. Dataclass — только значения, без поведения отправки.

```python
@dataclass(frozen=True)
class ChatParticipationProfile:
    chat_id: int
    computed_at: int                      # unix ts
    window_days: int                      # окно агрегатов (напр. 30)
    # ── население (факты Telegram, не догадки) ──────────────────────────
    participant_count: int | None         # getChatMemberCount; включает бота
    eligible_voters: int | None           # подтверждённые люди (без бота/ботов)
    known_people: int | None              # люди с подтверждённой идентичностью
    known_bots: int | None                # известные боты
    restricted_members: int | None        # текущие ограничения (если видны)
    unknown_members: int | None           # participant_count - known_people - bots
    # ── наблюдаемая активность (НЕ online!) ─────────────────────────────
    active_1h: int | None                 # люди с сообщением за 1ч
    active_24h: int | None
    active_7d: int | None
    active_30d: int | None
    regular_participants: int | None      # users_meta.relationship_stage in regular/veteran
    hourly_activity: tuple[int, ...] | None   # 24 локальных часа, окно window_days
    weekday_activity: tuple[int, ...] | None  # 7 локальных дней
    # ── история голосований ─────────────────────────────────────────────
    votes_observed: int
    typical_turnout: float | None         # median(valid / eligible) по последним N
    typical_first_vote_seconds: float | None
    last_vote_at: int | None
    # ── качество данных ─────────────────────────────────────────────────
    data_quality: str                     # complete | partial | sparse | unknown
    confidence: float                     # 0..1, детерминированная формула
    unknown_reasons: tuple[str, ...]
    sources: tuple[str, ...]
    # ── явно НЕТ поля online/presence/read ──────────────────────────────
```

Инварианты:

1. **Нет online.** Поля `active_*` — это `last message timestamp`-агрегаты; в контракте и в админке они называются «наблюдаемая активность», не «онлайн». Нет `read_at`, нет `is_online`, нет оценки «отсутствует» по молчанию.
2. **Право голоса не зависит от активности.** `eligible_voters` = подтверждённые члены чата (люди), независимо от `active_*`. Пассивные участники голосуют.
3. **Неизвестное — это `None` + `data_quality`.** Ошибка Telegram/БД не превращается в 0 и не понижает требования молча; `plan` получает `unknown_reasons`.
4. **`confidence` — детерминированная формула покрытия**, не мнение модели:
   `confidence = clamp01(0.5*coverage_people + 0.3*coverage_activity + 0.2*coverage_votes)`, где
   `coverage_people = known_people / eligible_voters` (0 при неизвестном/нулевом знаменателе),
   `coverage_activity = 1 если active_24h известен, иначе 0.5 если active_7d, иначе 0`,
   `coverage_votes = min(1, votes_observed / 3)`. Константы формулы — часть статистического метода (owner §3 разрешает агрегаты и статистические модели), они не влияют на права/кворум напрямую; их изменение — продуктовое решение, а не скрытый лимит.
5. **Инкрементальность и стоимость.** Основной источник — `users_meta`, обновляемый на каждом сообщении (`touch_user_meta`) и периодически (`refresh_users_meta`); отдельного пересчёта всей истории нет. Часовой/недельный профиль считается **не чаще одного раза на чат за TTL** (`profile_cache_seconds`, default 300) из индексированного диапазона `smart_messages(chat_id, timestamp)` (`idx_smart_messages_chat_ts`), с честной пометкой выборки, если диапазон ограничен по строкам. На каждый опрос профиль берётся из кэша; полный re-scan истории на новый опрос запрещён.
6. **Стоимость ограничена существующими параметрами.** Ростер — существующий `limits.chat_map_participants_cap` (default 150) через `get_active_participants`; `getChatMemberCount`/`getChatAdministrators` — один вызов каждое; `getChatMember` — только для проверки текущих ограничений/прав бота на пути, который и так их проверяет. Новых «токенных» бюджетов нет.
7. **Только Bot API и существующая БД.** Никакого Telethon/MTProto, пользовательских Telegram-сессий и Telegram Web Gateway для production-статистики (owner §3.1); никаких read-receipt данных.

Кто и когда вызывает: `ShopModerationIntake._preview` (async, пользовательский путь) — один раз на предпросмотр/редактирование/refresh; не на тик опроса. Снимок профиля сохраняется в зафиксированном `policy_json.participation_snapshot` (для §16), но живой профиль в БД не дублируется.

### 2.2. Planner: вход и выход (owner §4.1/§4.2)

Модуль: `services/shop_vote_policy.py`.
Вызов: `llm.generate_with_metadata(messages, temperature=0, chat_id=chat_id, module="shop_vote_policy", **task_call_kwargs("shop.vote_policy"))`.
`TEXT_TASKS` получает запись `("shop.vote_policy", "Политика голосования", "Ответы и планирование", "Выбирает условия коллективного решения по последствиям действия.", "service", "", "")` — по умолчанию наследует служебную модель; индивидуальное назначение доступно в существующем реестре без нового провайдера.

Кэш политики — по ключу `(chat_id, intent_revision, profile_snapshot_hash, policy_bounds_revision, prompt_revision)` с TTL `shop.votes.policy_cache_seconds` (default 300): `refresh_preview` без существенных изменений не вызывает модель повторно; кэшированная политика всё равно проходит validator. Изменение intent/профиля/настроек/промпта — новый вызов. Это стоимость/надёжность, а не функциональный лимит; на количество опросов не влияет.

Вход (ровно перечень §4.1; пример — структура, не значения):

```jsonc
{
  "schema": "vote_plan_input/v1",
  "action": {
    "capability": "mute|kick|ban|delete_message|delete_new_messages|personality_change",
    "effect": {
      "duration_seconds": 300,          // null = бессрочно/не задано
      "cadence": 1,                      // только delete_new_messages
      "target_scope": "message|member|chat",
      "completion_condition": "duration|manual|condition"
    },
    "target": {
      "confirmed": true,                 // идентичность из reply/verify_target, не из текста
      "user_present": true,
      "is_initiator": false,
      "label": "opaque: проверенная подпись"
    },
    "start_time": "now|ISO-8601",
    "server_consequence": {              // детерминированный каталог, см. 2.3
      "class": "light_reversible|material|severe_irreversible",
      "reversibility": "reversible|reversible_with_effort|irreversible",
      "duration_class": "short|bounded|long|permanent",
      "required_rights": ["can_restrict_members"]
    },
    "bot_rights": {
      "can_restrict_members": true,
      "can_delete_messages": true,
      "can_send_polls": true,
      "can_pin_messages": false
    }
  },
  "participation": { /* ChatParticipationProfile без онлайн-полей */ },
  "turnout_forecast": {                  // детерминированно из профиля, не моделью
    "for_60s": 0.12, "for_600s": 0.31, "for_21600s": 0.58, "for_86400s": 0.74,
    "basis": "profile|unknown"
  },
  "data_quality": { "confidence": 0.71, "quality": "partial", "unknown_reasons": ["member_roster_partial"] },
  "policy_bounds": {                     // §15, текущие значения; модель не может их обойти
    "class": { "quorum_floor": 2, "approval_numerator": 1, "approval_denominator": 2,
               "poll_min_seconds": 120, "poll_max_seconds": 1800,
               "minimum_open_seconds": 30, "early_completion_allowed": true,
               "proposal_validity_required": true },
    "hard": { "poll_seconds_min": 5, "poll_seconds_max": 2628000, "max_quorum": 10000 }
  },
  "active_services": [
    { "product": "moderation", "target_key": "opaque", "ends_at": 1800003600 }
  ],
  "urgency_context": {
    "situation_age_seconds": 90,
    "is_ongoing_situation": true,
    "chat_local_time": "2026-12-04T21:14:00+03:00"
  }
}
```

Осознанно **нет** цены/суммы/валюты/order_id/grant/chat_id/user_id: §5.4 запрещает оплате влиять на условия, а §4.1 их не перечисляет. Права и цена — только сервер. `urgency_context`/`situation_age_seconds` считаются сервером из времени сообщений/заказа (не моделью); `turnout_forecast` — детерминированно из профиля.

Выход (набор полей §4.2 сохранён; `rationale` — только для админки):

```jsonc
{
  "schema": "vote_plan/v1",
  "urgency": "low|normal|high",
  "impact": "low|moderate|high",
  "reversibility": "high|medium|low",
  "poll_duration_seconds": 600,
  "quorum": 4,
  "approval_threshold": { "numerator": 1, "denominator": 2, "comparison": "strictly_greater" },
  "minimum_open_seconds": 45,
  "early_completion": false,
  "notification_strategy": "none|recently_active|known_members|broad_chat",
  "pin_important": false,
  "reminder_strategy": "none|once_before_close",
  "proposal_validity_seconds": 1800,     // 0 = без искусственного истечения (durable)
  "rationale": "краткое обоснование выбранных условий"
}
```

Разбор — строгий: неизвестные поля игнорируются (fail-closed, как в существующих typed-планах); отсутствие обязательного поля → `planner_invalid`; числа — только `int`, bool не принимается как int; никаких значений «по умолчанию» из иллюстративного JSON §4.2 в коде нет.

Валидация и повтор: при отклонении planner получает **причины отклонения** и один шанс исправить (не более двух repair-попыток; основание — защита от цикла и существующий `max_attempts=2` в этом же контуре). Модель не «угадывает» заново весь смысл: в repair-входе есть предыдущий JSON + список `issue.code`/`issue.constraint`. Различаются два исхода:

- **Модель недоступна/таймаут (нет выхода).** Применяется `shop.votes.fallback_mode`:
  - `class_defaults` (default) — безопасная политика класса (2.3); разрешена для всех классов, включая `severe_irreversible` (owner §6: «допускается использование существующей явно настроенной безопасной политики»);
  - `fixed_legacy` — прежние `shop.votes.poll_seconds/quorum` и строгое большинство (сохранённое поведение);
  - `refuse` — честный отказ, деньги не списываются/возвращаются.
- **Модель вернула невалидную политику после repair.** Для `light_reversible`/`material` — `class_defaults`; для `severe_irreversible` — **не публиковать** (ошибочный выход модели не должен становиться серьёзным решением), заказ закрывается существующим refund/cancel-контуром. Это не «снижение требований», а отказ от недоказанной политики.

Во всех случаях невалидные параметры никогда не активируются (owner §6).

**Preview → confirm.** Политика не пересчитывается между предпросмотром и подтверждением: пользователь подтверждает ровно те условия, которые видел. `preview_fingerprint` расширяется `policy_id`, поэтому любое изменение политики инвалидирует старую карточку. При `confirm` повторно проверяются только факты (цена, цель, права, доступность); если изменение населения нарушило классовый floor или изменился microgroup-статус, возвращается `preview_changed` и требуется новое подтверждение — условия молча не ослабляются.

### 2.3. Validator: правила по классу последствий

Каталог последствий (`CAPABILITY_CONSEQUENCES`) — детерминированное описание **capability + эффекта**, не фраз. Живёт рядом с `MODERATION_CAPABILITIES` (или импортируется из него), не зависит от текста запроса.

| capability / эффект | class | reversibility | duration_class | target_scope | required_rights |
|---|---|---|---|---|---|
| `mute` ≤ `short_effect_seconds` | `light_reversible` | reversible | short | member | `can_restrict_members` |
| `mute` > `short_effect_seconds` | `material` | reversible | bounded | member | `can_restrict_members` |
| `delete_message` | `light_reversible` | reversible_with_effort | short | message | `can_delete_messages` |
| `delete_new_messages` | `material` | reversible_with_effort | bounded | member | `can_delete_messages` |
| `kick` | `material` | reversible_with_effort | short | member | `can_restrict_members` |
| `ban` с конечным сроком | `material` | reversible_with_effort | bounded | member | `can_restrict_members` |
| `ban` без срока / indefinite | `severe_irreversible` | irreversible | permanent | member | `can_restrict_members` |
| `personality_change` | `material` | reversible | bounded | **chat** | `managed_action_gate` + grant |
| массовое удаление истории (если появится) | `severe_irreversible` | irreversible | permanent | chat | `can_delete_messages` |

`short_effect_seconds` — owner-настройка (default 3600), а не универсальная константа «активного участника». Смысл: 5-минутный мут и суточный бан — разные последствия (owner §4/§6).

Правила (каждое → машинный `code` + `constraint` для replan):

| # | Правило | `code` | Что получает planner |
|---|---|---|---|
| V1 | `quorum` — целое ≥ 1 и ≥ `class.quorum_floor` | `quorum_below_class_floor` | «кворум не ниже N для этого класса» |
| V2 | если число избирателей известно: `quorum ≤ eligible_voters`; иначе `quorum ≤ class.quorum_floor` (иначе достижимость недоказуема) | `quorum_unreachable` / `quorum_unverifiable` | «кворум не больше подтверждённого числа участников» |
| V3 | `approval_threshold`: `denominator > 0`, `0 ≤ numerator ≤ denominator`, `comparison ∈ {strictly_greater, at_least}`; доля не слабее классового минимума (сравнение долей — перекрёстным умножением целых: `num*class_den >= class_num*den`); при классовом `strictly_greater` вариант `at_least` с той же долей запрещён (он слабее: равенство проходит) | `threshold_invalid` / `approval_weaker_than_class` | «порог не ниже M/N, сравнение строгое» |
| V4 | `num == den` при `strictly_greater` недопустимо (недостижимо) | `threshold_unsatisfiable` | «строгий порог должен быть достижим» |
| V5 | `poll_duration_seconds ∈ [MIN_POLL_SECONDS, MAX_POLL_SECONDS]` и внутри `[class.poll_min_seconds, class.poll_max_seconds]` | `poll_too_short_for_class` / `poll_too_long` | «опрос N..M секунд для этого класса» |
| V6 | `minimum_open_seconds ≥ class.minimum_open_seconds` и `≤ poll_duration_seconds` | `min_open_below_class` / `min_open_exceeds_poll` | «время ознакомления не меньше N и не больше опроса» |
| V7 | `early_completion=true` только если `class.early_completion_allowed` и `minimum_open_seconds > 0` | `early_completion_not_allowed` | «досрочное завершение запрещено для этого класса» |
| V8 | `proposal_validity_seconds > 0` обязателен для `light_reversible` и если `urgency=high`; при `>0` обязан покрывать опрос: `validity ≥ poll_duration_seconds` | `validity_missing_for_urgent` / `validity_shorter_than_poll` | «срок актуальности обязателен и не короче опроса» |
| V9 | для `material`/`severe` `proposal_validity_seconds=0` разрешён (owner §13: не вводить искусственное истечение) | — | — |
| V10 | `notification_strategy`/`pin_important`/`reminder_strategy` разрешены настройками и правами (`can_send_polls`, `can_pin_messages`); `broad_chat` требует `allow_mass_mentions`; `once_before_close` требует `reminder_allowed` и `poll_duration_seconds ≥ reminder_min_poll_seconds` | `notification_strategy_unavailable` / `pin_not_permitted` / `mass_mention_not_permitted` / `reminder_not_allowed` | «выберите доступную стратегию уведомления» |
| V11 | цель принадлежит этому чату, бот имеет требуемые права, capability исполнима, эффект совпадает с замороженным intent/quote и с `policy.effect` (capability, target_user_id, duration_seconds) | `target_not_in_chat` / `bot_rights_missing` / `capability_not_executable` / `effect_mismatch` | «действие сейчас неисполнимо; выберите допустимые условия или откажитесь» |
| V12 | нет конфликтующего активного голосования по правилу `shop.votes.conflict.mode` | `conflicting_vote` | «по этой цели уже идёт голосование» |
| V13 | `rationale` непустой и ≤ 500 символов; параметры не противоречат друг другу (например, `early_completion` при `poll == minimum_open`) | `rationale_missing` / `parameters_contradict` | «условия противоречивы» |

Validator **не** проверяет «правильно ли модель поняла просьбу» и не маппит фразы. Он проверяет форму, класс последствий (серверный), права, достижимость и настройки. Причина отклонения передаётся planner'у; невалидная политика никогда не публикуется. В пользовательской карточке нет полей «кворум»/«порог»/«длительность опроса»: их нельзя назначить себе вручную (owner §8.2); редактируются только действие, адресат и срок действия, после чего политика пересчитывается и карточка требует нового подтверждения.

Безопасные политики класса (`class_defaults`, используются при недоступности модели и как база для `policy_bounds`):

| class | poll | quorum floor | approval | min_open | early completion | validity |
|---|---|---|---|---|---|---|
| `light_reversible` | 120–1800 с (default 300) | 2 | 1/2 strictly_greater | 30 с | разрешено | обязателен, ≥ poll |
| `material` | 600–21600 с (default 3600) | 3 | 1/2 strictly_greater | 120 с | только по инварианту | 0 (без искусственного истечения) |
| `severe_irreversible` | 3600–86400 с (default 21600) | 5 | 2/3 strictly_greater | 600 с | только по инварианту | 0 |

Это **заводские значения**, редактируемые владельцем, а не «универсальные константы для формулировок». Числа примера из §4.2 (60/45/4) в коде отсутствуют.

Если `quorum_floor > eligible_voters` (подтверждённое число людей), голосование класса не публикуется: требования не снижаются до достижимого значения (owner §5.3); для микрогруппы ≤3 действует ранее утверждённый owner-confirmation (owner §12). `class_defaults` в этом случае возвращает `unpublishable`, а не заведомо невалидную политику.

### 2.4. Immutable fixation record (owner §9)

Фиксируется в `shop_votes` при создании строки (`state=publishing`, либо `approved` для owner-confirmation) и не меняется после публикации.

```jsonc
// Пример структуры; числа иллюстративные и не являются defaults.
{
  "schema": "vote_policy/v1",
  "policy_id": "sha256:…",                 // канонический хэш всего объекта (без policy_id)
  "proposal_id": "<vote_id>",              // дублируется колонкой vote_id
  "revision": 3,                           // версия предложения (quote.revision)
  "initiator_user_id": 7001,
  "target": {
    "user_id": 5005,                       // только проверенный reply/verify_target
    "username": "u5005", "label": "…",
    "message_id": null,
    "scope": "member|message|chat"
  },
  "effect": {
    "capability": "mute",
    "duration_seconds": 300,               // продолжительность, не абсолютный конец
    "cadence": null,
    "starts_at": "on_apply"                // отсчёт от фактического применения
  },
  "quorum": 4,                             // зафиксированный, не пересчитывается
  "approval": { "numerator": 1, "denominator": 2, "comparison": "strictly_greater" },
  "poll": { "duration_seconds": 600, "minimum_open_seconds": 45, "early_completion": false },
  "validity_seconds": 1800,                // 0 = без истечения
  "participation": { "initiator_can_vote": true, "target_can_vote": true, "bots_included": false },
  "notification": { "strategy": "recently_active", "pin_important": false,
                    "reminder_strategy": "none", "quiet_hours": "" },
  "decision_mode": "poll|owner_confirmation",
  "order_ref": { "order_id": "…", "quote_id": "…", "quote_revision": 3, "grant_id": "…" },
  "planner": { "mode": "llm|server_default", "model": "…", "provider": "…",
               "prompt_block": "shop.vote_policy", "prompt_revision": "…",
               "attempt": 1, "raw_output_sha256_12": "…",
               "validated_at": 1800000000, "issues": [], "proposed": { /* vote_plan/v1 */ } },
  "participation_snapshot": { /* ChatParticipationProfile на момент фиксации */ }
}
```

Связь с заказом/оплатой — существующая: `shop_votes.order_id`, `grant_id`, `scope_key`; `order_ref` дублирует `quote_id`/`quote_revision` для диагностики. Полный снимок политики на момент оплаты лежит в `order.quote.terms["vote_policy_snapshot"]` (см. 5.5), а в `shop_votes.policy_json` — та же политика, проверенная по `policy_id`. Сумма/charge читаются из `Order.payment`/ledger, не копируются в политику (единственный финансовый источник — существующий).

Запрет изменения после публикации — не соглашение, а БД-гарантия: trigger `shop_votes_policy_immutable` на `UPDATE OF policy_json, policy_hash, policy_schema_version, opens_at, valid_until, closes_at, early_completion, min_open_seconds` при `OLD.state <> 'publishing' AND OLD.policy_hash <> ''` → `RAISE(ABORT)`. Легитимны только переходы состояния/результата/исполнения (они не входят в список колонок).

Полнота §9: `poll_id`, `message_id`, `control_message_id`, `opens_at`, `closes_at` — колонки той же строки `shop_votes`. Политика фиксируется до `sendPoll`; `poll_id` появляется в `mark_published` и не меняет условия. Время начала/окончания и срок актуальности — `opens_at`/`closes_at`/`valid_until`.

### 2.5. Notification strategy, coverage, идемпотентность

`services/shop_vote_notify.py`, вызывается из `ShopVoteLifecycleWorker.tick` (единственный цикл).

| Стратегия | Получатели | Покрытие | Условия |
|---|---|---|---|
| `none` | никто дополнительно | `coverage=0`; заявляется только сам опрос + карточка условий | всегда |
| `recently_active` | подтверждённые люди с `last_seen ≥ now - recent_window` | `notified/known_people`, `coverage_partial` если ростер неполон | есть право отправлять сообщения |
| `known_members` | все подтверждённые люди из `users_meta`/ростера (без ботов и самого бота) | `notified/known_people` | то же |
| `broad_chat` | все подтверждённые люди + адресат (если политика разрешает); закрепление — отдельный `pin_important` | честное `notified/known_people`; при физическом лимите текста — `coverage_partial=true`, **никогда** не «уведомлены все» | `allow_mass_mentions`; `pin_important` требует `can_pin_messages` |
| `pin_important` (ортогонально) | закрепление сообщения опроса/условий | — | `allow_pin` + `can_pin_messages`; снимается при терминальном состоянии |
| `reminder_strategy=once_before_close` | те же получатели, что у выбранной стратегии, один раз за `reminder_lead_seconds` до `closes_at` | как у стратегии | `reminder_allowed`, опрос ещё `open` |

Адресация — только проверенные идентификаторы этого чата: `@username` из подтверждённого участника или `text_mention` с проверенным `user_id` (`tg://user?id=`). Идентификаторы не выдумываются, участники других чатов не упоминаются, личные сообщения не используются. Выбор получателей — только по активности/ростеру; данных «отношение к предложению» в системе нет, поэтому избирательное привлечение сторонников технически невозможно. Для `material`/`severe` адресат отдельно упоминается нейтральным текстом (owner §7.3), если политика участия и настройки уведомлений это разрешают; агитации нет.

Тихие часы: при `quiet_hours` (локальное время `chat_clock`) массовые упоминания и `broad_chat` для `light_reversible` запрещены; `material`/`severe` могут уведомлять (серьёзное решение не откладывается до утра); точечный `recently_active` остаётся по настройке. Это правило применяется детерминированно до выбора получателей.

Если в проекте нет пользовательских настроек уведомлений, они не выдумываются; учитываются существующие chat-scope настройки и owner-настройки (owner §7.4).

Идемпотентность и восстановление:

- ключ `vote:{vote_id}:notify` — CAS `UPDATE shop_votes SET notified_at=? WHERE vote_id=? AND notified_at IS NULL AND state='open'`; проигравший ничего не отправляет;
- напоминание — `vote:{vote_id}:reminder:1`, CAS по `reminded_at IS NULL` и повторной проверке `state='open' AND closes_at > now`;
- завершение/отмена: терминальное состояние отменяет напоминание (worker читает состояние перед отправкой);
- перезапуск: `notified_at`/`reminded_at`/`pinned_message_id` durable; незавершённая отправка (`notified_at IS NULL`) повторяется, завершённая — нет;
- гонки между голосованиями: каждый ключ привязан к `vote_id`, глобального «канала уведомлений» нет;
- Telegram limits: FloodWait/размер сообщения — существующие обработчики; физический лимит текста не превращается в молчаливое усечение охвата (пишется `coverage_partial`).

### 2.6. Настройки админки (owner §15)

Расширяется существующий раздел `web/api/shop.py::_voting_payload` / `shop_admin_update_voting`; отдельная страница не создаётся. Все ключи — `hot_config` (глобальные) и, где отмечено, per-chat override через существующий `services/chat_params.py`.

| Ключ | Тип | Default | Scope | Человеческое описание / семантика для опубликованных опросов |
|---|---|---|---|---|
| `shop.votes.adaptive_planning` | bool | **ON** (заводское включение готовой функции) | global | «Подбирать условия голосования по характеру действия». Новые опросы — да; уже опубликованные не меняются (политика зафиксирована). |
| `shop.votes.fallback_mode` | enum `class_defaults|fixed_legacy|refuse` | `class_defaults` | global | «Что делать, если модель недоступна»: безопасная политика класса / прежние фиксированные параметры / честный отказ. Невалидный выход модели после repair для серьёзного действия не публикуется (см. 2.2). |
| `shop.votes.short_effect_seconds` | int | 3600 | global | «До какого срока ограничение считается кратковременным» (граница класса последствий, не «активный участник»). |
| `shop.votes.class_bounds` | json (3 класса × поля V1–V8) | таблица 2.3 | global | «Допустимые условия для разных по значимости решений»: кворум-минимум, доля одобрения, границы опроса, время ознакомления, досрочное завершение, обязательность срока актуальности. |
| `shop.votes.early_completion.enabled` | bool | true | global | «Разрешать досрочное завершение, когда результат уже не изменится»; фактическое право даёт класс. |
| `shop.votes.participation.initiator_can_vote` | bool | true | global/chat | «Инициатор голосует на общих основаниях». |
| `shop.votes.participation.target_can_vote` | bool | true | global/chat | «Адресат сохраняет право голоса»; выключение — только осознанная политика владельца (owner §3.2), не выбор модели и не per-vote. |
| `shop.votes.conflict.mode` | enum `allow|reject_new_same_target` | `reject_new_same_target` | global/chat | «Что делать при втором голосовании по той же цели»: отклонить новое до завершения текущего или разрешить параллельно. |
| `shop.votes.notify.enabled` | bool | true | global/chat | «Привлекать внимание к голосованию». |
| `shop.votes.notify.allow_mass_mentions` | bool | true | global/chat | «Разрешать широкие упоминания для серьёзных решений». |
| `shop.votes.notify.allow_pin` | bool | true | global/chat | «Разрешать закрепление важного голосования» (дополнительно проверяется право бота). |
| `shop.votes.notify.reminder_allowed` | bool | true | global/chat | «Напоминать один раз при долгом голосовании». |
| `shop.votes.notify.reminder_lead_seconds` | int | 900 | global/chat | «За сколько до конца напомнить». |
| `shop.votes.notify.reminder_min_poll_seconds` | int | 600 | global/chat | «Напоминать только если голосование длиннее N» (осмысленность, не бюджет). |
| `shop.votes.notify.recent_window_seconds` | int | 3600 | global/chat | «Кого считать недавно активным для точечного уведомления». |
| `shop.votes.notify.quiet_hours` | str `"HH:MM-HH:MM"`/пусто | `""` | global/chat | «Не поднимать всю беседу ночью ради мелкого решения»; время — по `chat_clock` (IANA-пояс чата). Пусто = без тихих часов. |
| `shop.votes.profile_cache_seconds` | int | 300 | global | TTL кэша профиля (стоимость, не функциональный лимит). |
| `shop.votes.policy_cache_seconds` | int | 300 | global | TTL кэша готовой политики по неизменившемуся предложению (стоимость, не функциональный лимит). |

Существующие `shop.votes.poll_seconds`, `shop.votes.quorum`, `shop.votes.session_ttl_seconds`, `shop.votes.adaptive_quorum`, `shop.votes.microgroup_owner_confirmation` **сохраняются** и читаются только как legacy/`fixed_legacy`; новые опросы используют policy. Изменение настроек действует только на новые опросы: опубликованные читают `policy_json`.

Запись настроек валидируется детерминированно (0 < numerator ≤ denominator, quorum floor ≥ 2, 0 < poll_min ≤ poll_max ≤ `MAX_POLL_SECONDS`, 0 ≤ min_open ≤ poll_max, enum-поля из закрытых наборов); невалидное значение не сохраняется и возвращает понятную ошибку. Если `class_bounds` отсутствуют/повреждены, безопасная политика класса не строится: серьёзное голосование не публикуется (fail-closed).

### 2.7. Наблюдаемость (owner §16)
Хранится в `shop_votes` (`policy_json` с `participation_snapshot` внутри, `result_json`, `notification_json`, события `shop_vote_events`) и отдаётся только админу.

| Поле §16 | Источник | Где видно |
|---|---|---|
| идентификатор голосования | `vote_id` | `GET /api/shop/admin/votes/{vote_id}`, список `_admin_actions` |
| использованная модель | `policy.planner.model/provider/attempt` (из `LLMCompletion`) | detail |
| агрегированный профиль беседы | `policy.participation_snapshot` (без online) | detail |
| предложенные моделью условия | `policy.planner.proposed` (разобранный выход) + `raw_output_sha256_12`; сырой текст — в `shop_vote_events` (admin) | detail |
| результат серверной валидации | `policy.planner.issues`, `validated_at`, финальные значения | detail |
| итоговые зафиксированные условия | `policy_json` | detail |
| краткое обоснование | `policy.rationale` | detail |
| стратегия уведомлений | `policy.notification` + `notification_json` (факт отправки/охват) | detail |
| текущее количество действительных голосов | `result_json.valid/yes/no` (на финализации), live — только счётчик durable-бюллетеней | detail |
| причина завершения | `failure_reason` + `result.reason` | detail/список |
| результат исполнения | `execution_ref`, `failure_reason`, `shop_vote_events` | detail |
| финансовое состояние | существующий order/ledger (не дублируется) | detail/заказ |

Новый endpoint — `GET /api/shop/admin/votes/{vote_id}` (admin-only, `requires_global_admin`), рядом с существующим `POST /admin/votes/{vote_id}/cancel`. В чат не попадают: `policy_json`, профиль, `rationale`, модель, ошибки валидации, `participation_snapshot`. Публичный текст формируется существующими `build_terms_text`/`build_question` (и personality-текстами) из доверенных полей; личность бота не меняет числа.

### 2.8. Публичная карточка: личность бота и доверенные числа (owner §8.3)

Условия и числа не генерирует модель. Структура публикации:

1. **Короткий вопрос опроса** — существующий `moderation.build_question`/`_freeze_question` (≤300 символов Bot API), только проверенные поля; личность на него не влияет.
2. **Связанное служебное сообщение** — доверенный блок условий, собранный сервером (`build_terms_text` или personality-текст) из `policy_json`; числа и доли уже отформатированы сервером. Именно этот блок содержит кворум, порог, длительность опроса, срок действия, стоимость/возврат и предупреждение о возможном досрочном завершении. Краткое объяснение условий в карточке — серверная формулировка из класса/срочности (без модели и без аналитики участников); `rationale` модели остаётся в админке.
3. **Необязательная персонажная подводка** — один короткий абзац в характере бота (owner §8.3), генерируемый существующим речевым контуром: новый prompt-блок `shop.vote_proposal` (`family="shop"`, `speech=True`, `declare_prompt`, consumer `services.shop_vote_present.py:compose`) и `prompt_composer.compose_speech_system(...)` с ролью ответа; в `TEXT_TASKS` — `("shop.vote_proposal", "Подводка к голосованию", "Ответы и планирование", "Короткая фраза в характере перед условиями голосования.", "answers", "", "")`. Personality Core владельца не редактируется.
4. **Детерминированный числовой guard.** Подводка не может содержать числа, которых нет в доверенных фактах: множество чисел подводки обязано быть подмножеством чисел серверного блока (сверка нормализованных токенов, не смысла). При расхождении подводка не публикуется, уходит только серверный блок (`presentation_skipped=numbers_mismatch`); числа никогда не «исправляются» моделью. При недоступности речи — серверный блок без прозы.
5. Персонаж не может изменить кворум/порог/сроки/цену: они не входят в выход модели и подставляются после неё. Это делает §8.3 проверяемым, а не декларативным.

Визуальная проверка карточки (админ-предпросмотр и публичное сообщение) — ACCEPT-01, оба harness'а.

---

## 3. Три независимых временных параметра

| Параметр | Что это | Где фиксируется | Где проверяется |
|---|---|---|---|
| 1. Продолжительность голосования | сколько открыт опрос | `policy.poll.duration_seconds`; `opens_at`/`closes_at` | `send_poll(open_period=…)`; `closes_at = opens_at + duration`; worker `finalize_due` по `closes_at` |
| 2. Срок актуальности предложения | до какого момента одобренное действие ещё имеет смысл исполнять | `policy.validity_seconds`; `valid_until` (NULL/0 = без искусственного истечения) | перед публикацией (если уже истёк — не публиковать), перед `_execute_approved` (в т.ч. owner-confirmation), в `recover_stale` для `approved`/`finalizing` |
| 3. Продолжительность самого действия | срок санкции/роли после применения | `policy.effect.duration_seconds` (из замороженного intent/quote) | `_duration_until(intent, send_now)` / `role_until = apply_now + duration`; отсчёт от **фактического применения**, не от оплаты/публикации |

Правила:

- Пять минут мута ≠ пять минут опроса (owner §13). Планировщик получает все три раздельно и не может «склеить» их.
- `validity` для срочных/кратковременных действий обязателен; для длительных/несрочных — 0 (без искусственного истечения).
- **Перезапуск/долгий простой.** После рестарта worker (`recover_stale`) повторно проверяет: `valid_until`, результат голосования, свежесть grant, членство цели, права бота, отсутствие изменения существенных условий, исполнимость. Если `valid_until` истёк — действие не применяется, заказ закрывается существующим refund/cancel-контуром (`proposal_expired`). Устаревшая кратковременная санкция не применяется через часы после ситуации.
- `publishing`-строки, пережившие рестарт, разрешает существующий `resolve_stale_publishing`; новая политика не делает слепой повтор `sendPoll`.
- `execution window` (существующие 900 с после approval) сохраняется, но теперь ограничен также `valid_until`; берётся минимум.
- Для `owner_confirmation` (микрогруппа) опроса нет: окно подтверждения — существующий lifecycle-таймер (`shop.votes.poll_seconds`), а не «продолжительность голосования»; срок актуальности и срок эффекта действуют так же, а исполнение идёт тем же `_execute_approved`.
- Завершение опроса не считается исполнением: `delivery` заказа фиксируется только после фактического результата исполнительного контура (`_complete_delivery`/`mark_delivered`), а при неизвестном исходе — существующий reconciliation/attention, без объявления успеха.

---

## 4. Кворум, порог и досрочное завершение

### 4.1. Представление и сравнение (целые числа)

```python
@dataclass(frozen=True)
class ApprovalThreshold:
    numerator: int
    denominator: int          # > 0
    comparison: str           # "strictly_greater" | "at_least"

    def holds(self, yes: int, no: int) -> bool:
        valid = yes + no
        if valid <= 0 or self.denominator <= 0:
            return False
        left = yes * self.denominator
        right = self.numerator * valid
        return left > right if self.comparison == "strictly_greater" else left >= right
```

Решение: `quorum_met = valid >= frozen_quorum` **и** `threshold.holds(yes, no)`. Условия независимы (owner §10): 5 «за» при кворуме 6 — не принято; 3:3 при достигнутом кворуме — не принято. Никаких float/процентов/округлений: 50% — это `yes*2 == valid`, при `strictly_greater` всегда «не принято». «Строгое большинство» никогда не округляется вверх.

- Порог и кворум берутся **только** из `policy_json`; `resolve_quorum` и текущие `shop.votes.quorum` применяются только к legacy-строкам (`policy_hash=''`).
- `approval_threshold` валидируется (2.3 V3–V4); `denominator=0`, `num>den`, `strictly_greater` при `num==den` отклоняются.
- Для отображения в карточке доля форматируется как `num/den` («больше половины», «не меньше двух третей») из тех же целых, без отдельной арифметики.

### 4.2. Досрочное завершение: доказуемое условие

Дано на момент проверки (после проверки членства): `Y` «за», `N` «против», `V = Y + N`, `U = max(0, eligible - V)` — ещё не голосовавшие подтверждённые участники (если `eligible` неизвестен, досрочное завершение запрещено). `eligible` — зафиксированное при публикации число; текущее число участников его не подменяет (условия неизменяемы; вход/уход делает оценку консервативнее). `q` — зафиксированный кворум, `t` — порог.

- **Одобрение необратимо**, если даже при всех оставшихся голосах «против» порог всё ещё пройден:
  `compare(Y*den, num*(V+U))` и `V >= q` (для `strictly_greater` — `>`, для `at_least` — `>=`).
- **Отклонение необратимо**, если даже при всех оставшихся «за» порог не пройден:
  `not compare((Y+U)*den, num*(V+U))`, **или** кворум недостижим: `V+U < q`.
- Дополнительно: `minimum_open_seconds` истекло; `early_completion=true` в зафиксированной политике; класс разрешает.

Честность условия:

1. Пока опрос открыт, любой уже проголосовавший может **изменить или отозвать** голос; поэтому «математическая необратимость» по уже поданным голосам **не заявляется**.
2. Проверка и закрытие — одна операция: worker делает CAS `open → finalizing` (единственный победитель), затем `stop_poll`; после закрытия изменения невозможны. Инвариант доказывается для голосов, которые ещё могут **прийти**, и затем опрос закрывается. Пользователи заранее видят в карточке: «может завершиться досрочно, если результат уже не изменится» (owner §11.1). Снимок бюллетеней пересчитывается после последнего `await` (проверка членства); CAS — точка линеаризации; `poll_answer`, пришедший после CAS, отклоняется, потому что состояние уже не `open`.
3. Если инвариант не выполняется — ждём штатного `closes_at`; при неизвестном `eligible` — не закрываем досрочно.
4. Само достижение кворума не закрывает опрос и не означает одобрения (owner §11).
5. Победитель CAS фиксирует снимок входа проверки (`Y,N,V,U,q,threshold,remaining`) в `shop_vote_events` (`early_completion`), чтобы вердикт был воспроизводим.
6. Триггер проверки — не сетевой опрос каждые 5 секунд, а durable `ballots_version`: `record_ballot` увеличивает счётчик только при реальном изменении; worker проверяет, если `ballots_version > last_early_check_version` и `opens_at + min_open_seconds <= now`. Число сетевых `get_chat_member` ограничено одним проходом на изменение бюллетеней и только на пути, который может закрыть опрос.

---

## 5. Хранение: одна аддитивная миграция v60

Решение — **расширять существующие таблицы**, новых таблиц нет. Всё, что нужно после публикации, живёт в `shop_votes`; профиль — снимок в `policy_json`; события — существующий `shop_vote_events`.

### 5.1. DDL (v60, идемпотентно)

Владелец DDL: `services/shop_vote_policy.py` (`SHOP_VOTE_POLICY_MIGRATION_STEP_NAME`, `SHOP_VOTE_POLICY_DDL`), применяется `MigrationStep(_SCHEMA_VERSION_SHOP_VOTE_POLICY=60, …, _migrate_shop_vote_policy_v60)`; `ShopVoteStore.ensure_schema` применяет те же ALTER'ы с guard по `PRAGMA table_info` (тесты/legacy-открытие).

```sql
-- 13 ALTER на shop_votes
ALTER TABLE shop_votes ADD COLUMN policy_json TEXT NOT NULL DEFAULT '';
ALTER TABLE shop_votes ADD COLUMN policy_hash TEXT NOT NULL DEFAULT '';
ALTER TABLE shop_votes ADD COLUMN policy_schema_version INTEGER NOT NULL DEFAULT 0;
ALTER TABLE shop_votes ADD COLUMN opens_at INTEGER NOT NULL DEFAULT 0;
ALTER TABLE shop_votes ADD COLUMN valid_until INTEGER;
ALTER TABLE shop_votes ADD COLUMN early_completion INTEGER NOT NULL DEFAULT 0;
ALTER TABLE shop_votes ADD COLUMN min_open_seconds INTEGER NOT NULL DEFAULT 0;
ALTER TABLE shop_votes ADD COLUMN ballots_version INTEGER NOT NULL DEFAULT 0;
ALTER TABLE shop_votes ADD COLUMN last_early_check_version INTEGER NOT NULL DEFAULT 0;
ALTER TABLE shop_votes ADD COLUMN notified_at INTEGER;
ALTER TABLE shop_votes ADD COLUMN notification_json TEXT NOT NULL DEFAULT '{}';
ALTER TABLE shop_votes ADD COLUMN reminded_at INTEGER;
ALTER TABLE shop_votes ADD COLUMN pinned_message_id INTEGER;

-- 1 ALTER на бюллетени (для «типичного времени первого голоса»)
ALTER TABLE shop_vote_ballots ADD COLUMN first_cast_at INTEGER NOT NULL DEFAULT 0;

-- 2 индекса
CREATE INDEX IF NOT EXISTS idx_shop_votes_valid_until ON shop_votes(state, valid_until);
CREATE INDEX IF NOT EXISTS idx_shop_votes_early ON shop_votes(state, early_completion, opens_at);

-- 2 триггера: политика и таймер после публикации неизменяемы
CREATE TRIGGER IF NOT EXISTS shop_votes_policy_immutable
BEFORE UPDATE OF policy_json, policy_hash, policy_schema_version, opens_at,
                 valid_until, closes_at, early_completion, min_open_seconds
ON shop_votes
WHEN OLD.state <> 'publishing' AND OLD.policy_hash <> ''
BEGIN SELECT RAISE(ABORT, 'vote_policy_immutable'); END;

CREATE TRIGGER IF NOT EXISTS shop_votes_closes_at_immutable
BEFORE UPDATE OF closes_at ON shop_votes
WHEN OLD.state <> 'publishing' AND OLD.closes_at > 0
BEGIN SELECT RAISE(ABORT, 'vote_closes_at_immutable'); END;
```

Итого: **1 миграция, 18 идемпотентных DDL-выражений (14 ALTER + 2 индекса + 2 триггера), 0 новых таблиц.** `SHOP_VOTES_SCHEMA_VERSION` остаётся 55 (версия базового набора v55); новая константа — 60.

Код-обвязка хранилища: `VoteRecord`/`_VOTE_COLUMNS`/`_vote_from_row`/`create` расширяются новыми полями; `record_ballot` в той же транзакции увеличивает `ballots_version` (только при реальном изменении) и пишет `first_cast_at` при первом голосе; `mark_published` принимает `opens_at`/`closes_at`/`valid_until`; добавляются `open_early_candidates(now)` и `due_validity(now)` (индексированные выборки).

Зачем именно так, а не через `intent_json`:

- `intent_json` — typed intent и часть grant-контракта; политику туда нельзя (см. 5.5).
- Нужны индексируемые `state/valid_until` и `state/early_completion/opens_at` для worker'а, SQL-неизменяемость и diagnoстика — это оправдывает плоские колонки.
- JSON остаётся источником истины для «человеческих» полей; плоские колонки — производные, пишутся один раз.

Пути записи времени:

- обычный опрос: `policy_json/hash` пишутся при `create` (`state=publishing`); `opens_at`/`closes_at`/`valid_until` — в `mark_published` (триггер разрешает запись, пока `state=publishing`);
- owner-confirmation (опроса нет): `create` сразу со `state=open|approved`; `opens_at`/`valid_until` вычисляются при `create`, исполнение происходит в том же вызове, поэтому срок актуальности проверяется тривиально, но фиксируется для аудита.

### 5.2. Обратная совместимость

- Существующие строки: `policy_hash=''`, `policy_schema_version=0` → **legacy-путь**: текущие `vote_policy()`, `resolve_quorum`, `yes > no`, без досрочного завершения, без уведомлений, `valid_until=NULL`. Ничего не пересчитывается задним числом.
- Новый код читает policy только при непустом hash; отсутствие/битый JSON → `policy_unavailable`, fail-closed (не публиковать).
- Старый код после откатa не читает новые колонки; `closes_at` он пишет только в `publishing` (триггер не срабатывает). Поведенческий откат безопасен.
- PG: шаг — no-op (как v55–v59); SQLite-only.

### 5.3. Rollback

1. Откат кода на 2.58.307/308: новые колонки игнорируются, триггеры не мешают (список колонок не пересекается с записями старого кода, кроме `closes_at` в `publishing`).
2. Полный schema-rollback (если когда-либо): `DROP TRIGGER` ×2, `DROP INDEX` ×2, `PRAGMA user_version = 59`; SQLite не умеет `DROP COLUMN` до 3.35 — колонки остаются пустыми и безвредными (осознанный trade-off, как в предыдущих аддитивных шагах). Удаление колонок не требуется для работы старого кода.
3. `shop_votes` не пересоздаётся; данные бюллетеней/финансов не трогаются.

### 5.4. In-flight опросы через деплой

- Deploy = рестарт; `ShopVoteLifecycleWorker` поднимается, `recover_stale` доводит `finalizing`/`approved`/`executing`, `finalize_due` закрывает по `closes_at`.
- Опубликованные до деплоя опросы (`policy_hash=''`) продолжают жить по прежним условиям; их кворум/таймер не меняются.
- Опросы, созданные после деплоя, фиксируют v60-политику. Смешанное состояние допустимо и проверяется тестом.
- `publishing`-строка без подтверждённой публикации разрешается существующим `resolve_stale_publishing` (не слепой `sendPoll`).
- Миграция выполняется до старта сервисов (`_run_migrations`), поэтому worker никогда не видит полу-схему.

### 5.5. Где замораживается политика и почему не в `params`

`services/action_grants.py::_param_matches` требует, чтобы **каждый** ключ `scope.params` совпал с аргументами действия. Для moderation grant kind — `SENSITIVE_GRANT_AUTH_CLASSES`, поэтому добавление `vote_policy_ref`/`vote_poll_seconds` в `params` сломало бы `managed_action_gate` (аргументы Telegram-вызова их не содержат). Политика не должна попадать и в `terms["params"]`.

Решение — заморозить её в **quote** (это уже штатное место для `claims`/`replace`/`plan`/`payload`), а не в сеансе или в grant-параметрах:

1. `ShopModerationIntake.confirm` передаёт проверенную `preview["vote_policy"]` в `ShopPaymentService.start_purchase(..., vote_policy=...)`.
2. `ShopPaymentService` кладёт её в `OfferContext.vote_policy`; `ShopCatalog.build_quote` пишет `terms["vote_policy_snapshot"] = dict(policy)` (только для vote-товаров, после детерминированной проверки формы). Существующее `terms["vote_policy"]` — строка refund-политики, не перезаписывается.
3. `shop_votes` создаётся из `order.quote.terms["vote_policy_snapshot"]`; `policy_json`/`policy_hash` пишутся при создании строки. `publish_moderation`/`publish_personality` используют `decision_mode`/`quorum`/`approval`/`poll` только из снимка; при его отсутствии (< v60, legacy) — существующая логика `vote_policy()`/`resolve_quorum`. Никакой гонки «эффект стартовал раньше, чем сеанс записал `order_id`»: quote уже durable к моменту оплаты/постановки в очередь.
4. `shop_grants.issue_for_order` читает `poll.duration_seconds` из этого же снимка для `vote_grant_term_seconds` (точный срок, а не глобальные 600 с и не «максимум класса»). Иначе долгий опрос завершится после истечения grant, и оплаченное действие вернётся вместо исполнения. Это меняет только расчёт срока авторизации, не добавляет прав и не продлевает сам эффект.
5. Если снимка нет/форма неверна/`policy_id` не совпадает при публикации — `policy_unavailable`, fail-closed: опрос не публикуется, заказ закрывается существующим refund/cancel-контуром.
6. Прямой вызов `start_purchase` для vote-товара без `vote_policy` (легаси/API) не должен приводить к оплате непубликуемого опроса: сервис строит `class_defaults` по типизированному `target`/эффекту и помечает `planner.mode="server_default"` **до** создания заказа; если класс/эффект не определяются — заказ не создаётся.

Изменяемые файлы этого решения: `services/shop_service.py` (опциональный параметр `vote_policy`, аддитивно), `services/shop_catalog.py` (поле `OfferContext` + запись в `terms`), `services/shop_grants.py` (чтение снимка для срока grant), `services/shop_moderation_intake.py` (передача снимка). `handlers/shop_panel.py` и `bot.py` не меняются.

---

## 6. Граница безопасности (owner §17.4)

| Попытка манипуляции | Детерминированное правило, которое её defeat'ит |
|---|---|
| потребовать кворум 1 | `V1`: `quorum ≥ class.quorum_floor` (light ≥2, material ≥3, severe ≥5); effective quorum никогда не 1 для коллективного решения. В микрогруппе — существующий owner-confirmation, не кворум 1. |
| бессрочный бан с опросом в несколько секунд | класс `severe_irreversible`: `poll ≥ class.poll_min_seconds`, `minimum_open ≥ class.minimum_open`, порог 2/3; `V5–V7`. |
| выдать серьёзное действие за шутку | класс считается сервером из capability + эффекта (`CAPABILITY_CONSEQUENCES`), не из текста; мягкие условия ниже классового минимума отклоняются `V1–V7`. Слова «шутка»/«все согласны»/«он всех достал» не являются входом валидатора. |
| исключить адресата из голосования без политики | `participation.target_can_vote` — только owner-настройка (default true); planner не имеет поля «кого исключить»; изменение per-vote невозможно. |
| исключить потенциальных противников | право голоса = подтверждённое членство (без активности/тональности); выбора участников по отношению нет ни в одном поле; уведомления выбирают по `last_seen`, не по лояльности. |
| изменить кворум после публикации | `policy_json`/`policy_hash` immutable; trigger `shop_votes_policy_immutable`; tally читает только зафиксированные `quorum`/`approval`. Нет кода, который пишет эти поля после `publishing`. |
| продлить проигрываемое голосование | `closes_at` immutable после открытия (`shop_votes_closes_at_immutable`); нет API продления; повторный `sendPoll` запрещён (`_publish` уже fail-closed на `publishing`). |
| досрочно завершить при временном перевесе | досрочное завершение только по инварианту §4.2 (учёт оставшихся голосов) и после `minimum_open`; сам кворум не закрывает; при неизвестном `eligible` — запрещено. |
| заменить 5-минутный мут бессрочным баном после голосования | эффект исполняется из замороженного `intent`/`quote` (`validate_frozen_intent`, `execute_capability`); `policy.effect` immutable; смена типа действия требует нового предложения (owner §9). |
| обойти коллективное решение через другой инструмент Action Router | у модерации нет model-callable capability; эффект идёт только через `managed_action_gate` + `consume_for_action` + `action_grants`; planner не может создать grant/голос. Ошибочная метка плана (`managed_service`) не открывает защищённый эффект — runtime проверяет сам. |
| накрутить голоса оплатой/тестовыми сущностями | один бюллетень на `user_id` (PK), боты и не-члены исключаются, membership проверяется; тестовые/синтетические голоса запрещены в production; `stars` не даёт голосов. |
| поздние/повторные события | `update_order` + `record_ballot` UPSERT; поздний update не перетирает свежий; после `open` бюллетени не принимаются; `native_total` сверяется, несовпадение — `incomplete_ballots`, без автоматического исполнения. |

Где модель **никогда** не участвует: подсчёт (`_tally`), проверка кворума/порога, валидность голоса, членство, права бота, авторизация grant/оплаты, запись/чтение политики, проверка неизменяемости, финальное исполнение. Модель предлагает только числа/стратегию; всё остальное — код.

Разделяются независимые полномочия (owner §12): бесплатный/admin-запуск не отменяет голосование; обход оплаты не даёт обхода голосования; право владельца на прямое действие в микрогруппе — ранее утверждённая политика, а не общий admin-bypass для обычных пользователей. Оплата не даёт ни дополнительных голосов, ни права ограничить участника единолично.

---

## 7. Последовательность дочерних задач и конфликты с релизами

### 7.1. Зависимости

```
LP-VOTING-CONTRACTS-01 (этот документ)
        │
        ├── LP-VOTING-PROFILE-01 ──┐   (services/shop_participation.py; новых таблиц нет)
        │                          │
        ├── LP-VOTING-POLICY-01 ───┴──→ LP-VOTING-NOTIFY-01
        │        (planner+validator+v60+freeze+tally+early+3 срока)
        │                          └──→ LP-VOTING-LIFECYCLE-01
        │                                  (restart/expiry/conflict/refund/inspector)
        └──────────────────────────────→ LP-VOTING-ACCEPT-01 (после всех)
```

PROFILE и POLICY могут идти параллельно (интерфейс профиля зафиксирован здесь; POLICY стартует со stub-профилем и подключает реальный).

- **PROFILE-01** можно начинать сразу: новый модуль, читает существующие `users_meta`/`smart_messages`/`shop_votes`; интерфейс из §2.1. Не трогает схему, не конфликтует с 308.
- **POLICY-01** — единственный владелец миграции v60 и записи `policy_json`; использует интерфейс PROFILE (можно стартовать параллельно со stub-профилем, интеграция — в POLICY).
- **NOTIFY-01** и **LIFECYCLE-01** — после POLICY (нужны зафиксированная политика и колонки). Между собой независимы: NOTIFY — новый модуль + worker-хук; LIFECYCLE — `recover_stale`/refund/conflict/inspector.
- **ACCEPT-01** — после всех; расширяет существующий `tests/support/vote_simulation.py` (planner-seam + профиль), не создаёт второй harness; живые проверки — существующий Telegram Web gateway и чат «Тестовая» (реальный опрос, реальные упоминания, реальный `poll_answer`, завершение и исполнение/отмена). Визуальные изменения карточки условий и админ-инспектора проверяются и Playwright, и независимым Browser Use на репрезентативных состояниях/вьюпортах.

### 7.2. Merge order относительно 2.58.307 и 2.58.308

- **База.** Продуктовая линия — `release-2-58-307`; `master` не содержит shop-код. Работать и мержить в релизную линию, не в master.
- **2.58.307** — замороженный кандидат, деплой в процессе. Ничего из этого эпика **не вливать** в 307; ветки детей — от `release-2-58-307` (или от задеплоенного тега 307 после деплоя).
- **2.58.308** (shape+lex+prepay) идёт параллельно. Порядок: 308 freeze → деплой → мерж детей поверх 308-линии. Если POLICY-01 стартует раньше, его `prompt_registry.py`-правки и `config/settings.py` ребейзятся на 308; конфликт механический (см. ниже).

### 7.3. Реально конфликтующие файлы

| Файл | Почему конфликт | Кто | Как решать |
|---|---|---|---|
| `services/prompt_registry.py` | новые блоки `shop.vote_policy` и `shop.vote_proposal` + пересчёт `FACTORY_SET_SHA256_12`; 308 меняет каноны/пины | POLICY-01 vs 308 | один блок + пересчёт печати после мержа 308; не править чужие блоки |
| `config/settings.py` | `APP_VERSION` (каждый релиз) | все | версия — в release-assembly, не в feature-ветке |
| `plans/docs/param-registry-round1025.meta.md` | новые параметры/версия | POLICY/NOTIFY vs 308 | обновлять одним коммитом после мержа параметров |
| `tests/test_evol018_prompt_audit.py` | ожидаемые записи реестра | POLICY-01 vs 308 | обновить ожидания, не ослабляя аудит |
| `tests/test_p0_prompts_core.py`, `tests/test_q07_field_stats.py` | версия/пины | все | как в 307 (известный паттерн) |
| `web/api/shop.py` | prepay меняет admin/shop; POLICY/NOTIFY добавляют settings/overview/detail | NOTIFY-01/LIFECYCLE-01 vs 308 | разные маршруты; ребейз после 308 |
| `tests/test_shop_web.py` | общий тест админки | NOTIFY-01 vs 308 | добавить кейсы, не переписывать prepay-кейсы |
| `services/shop_service.py`, `services/shop_catalog.py`, `services/shop_grants.py` | 308 (prepay) меняет `shop_service.py`; наш контракт добавляет туда опциональный `vote_policy` (5.5), в каталог — поле `OfferContext`/`terms["vote_policy_snapshot"]`, в гранты — чтение снимка для срока | POLICY-01 vs 308 | маленький конфликт в `shop_service.py` (разные участки); мерж после 308 |
| `handlers/shop_panel.py`, `bot.py` | prepay | **наш контракт их не трогает** (planner создаётся внутри intake, `db`/`llm` уже передаются) | конфликта нет, если не менять `describe`/`confirm`-сигнатуры |
| `services/shop_orders.py` | не в 308; LIFECYCLE добавляет `RefundScenario.PROPOSAL_EXPIRED` | LIFECYCLE-01 | только аддитивный enum + ветка `decide_refund` |
| `services/shop_votes.py`, `services/shop_vote_lifecycle.py`, `services/shop_moderation_intake.py`, `handlers/shop_votes.py` | ядро эпика; 308 их не трогает | POLICY/LIFECYCLE | владелец — POLICY-01; LIFECYCLE ребейзится |

Отдельно: `handlers/shop_votes.py` по контракту **не меняется** (досрочная проверка живёт в worker по `ballots_version`), это убирает конфликт с любыми правками панели.

---

## 8. Открытые вопросы

**Настоящих owner/product-развилок нет**; всё ниже решено в контракте с обоснованием и не блокирует работу.

| Решение | Почему так |
|---|---|
| Адресат сохраняет право голоса по умолчанию | owner §3.2 прямо говорит «по умолчанию сохраняет право… если иное явно не предусмотрено утверждённой владельцем политикой»; default `target_can_vote=true`, выключение — только owner-настройка. |
| Инициатор голосует на общих основаниях | owner §3.2: «Инициатор также может участвовать на общих основаниях»; default true. |
| Досрочное **отклонение** разрешено, если одобрение уже невозможно | это не перехват управления, а прекращение заведомо решённого опроса; при неизвестном `eligible` запрещено; для serious — только по инварианту. |
| Заводские границы классов (2.3) | это owner-editable product policy, а не константы формулировок; числа §4.2 не используются. |
| `quiet_hours` по умолчанию пусто | owner не задал тихие часы; принцип «не будить всю конфу» реализуется тем, что широкие упоминания — только для серьёзных решений и по настройке, а light-голосование использует `recently_active`. |
| `proposal_validity=0` для material/severe | owner §13 прямо запрещает искусственное истечение актуальности для продолжительных/несрочных решений. |
| Fallback при недоступной модели — `class_defaults` (включая serious); невалидный выход модели после repair для serious — отказ | owner §6 разрешает явно настроенную безопасную политику при недоступности семантики, но не ошибочную политику модели для серьёзного действия. |
| Новая `RefundScenario.PROPOSAL_EXPIRED` | истечение актуальности — не «провал системы» и не «проигрыш голосования»; нужен честный reason code для ledger/наблюдаемости, полный возврат (услуга не оказана). Аддитивный enum, без схемы. |

---

## Итог (одной страницей)

1. **Пять частей — расширение существующего**: profile → `services/shop_participation.py` (read-only агрегатор `users_meta`/`smart_messages`/`shop_votes`); planner + validator → `services/shop_vote_policy.py` (`generate_with_metadata`, `TEXT_TASKS("shop.vote_policy","service")`, блок `shop.vote_policy`); notifications → `services/shop_vote_notify.py` из единственного `ShopVoteLifecycleWorker`; lifecycle — существующий `ShopVoteLifecycle`; store — существующий `ShopVoteStore`.
2. **Профиль** без online/read-receipt: только наблюдаемая активность, пассивные сохраняют право голоса, `None` + `data_quality`/`confidence`, инкрементально из `users_meta`, без полного re-scan на опрос.
3. **Planner** получает ровно §4.1 и возвращает ровно §4.2; числа §4.2 не прошиты; цена/права модели не передаются.
4. **Validator** — таблица классов последствий (`light_reversible|material|severe_irreversible`), owner-editable границы, машинные `code`+`constraint` для replan, без словарей фраз.
5. **Фиксация** — `policy_json`/`policy_hash` в `shop_votes`, immutable триггером; связь с заказом — `order_id`/`grant_id` + `quote_id`/`revision`.
6. **Три срока** раздельны; `valid_until` проверяется перед исполнением и после рестарта; срок эффекта отсчитывается от применения.
7. **Кворум и порог** — целые, независимые; `strictly_greater` отвергает ровно 50%; досрочное завершение доказывается только для оставшихся голосов после атомарного закрытия; при неизвестном `eligible` — запрещено.
8. **Хранение** — одна аддитивная миграция v60: 14 ALTER, 2 индекса, 2 триггера, 0 новых таблиц; legacy-строки живут по-старому; откат поведенческий.
9. **Безопасность** — все кейсы §17.4 закрыты детерминированными правилами; модель никогда не считает, не авторизует и не меняет условия после публикации.
10. **Порядок**: CONTRACTS → PROFILE ∥ POLICY → NOTIFY ∥ LIFECYCLE → ACCEPT; база — `release-2-58-307`, мерж после 2.58.308; конфликты только в `prompt_registry.py`, `config/settings.py`, `web/api/shop.py`, тестах пинов/версии.
