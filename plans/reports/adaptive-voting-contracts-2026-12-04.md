# EPIC-LIVING-PERSONALITY — Adaptive Voting Engine: контракты (дизайн, r2)

Дата: 2026-12-04. Статус: проектные решения, продукт не менялся, миграция не применялась, деплой не выполнялся.
Основание: `plans/owner_inputs/2026-12-04-adaptive-voting-engine.md` (владелец, полностью), задача `LP-VOTING-CONTRACTS-01`.
Линия прода: `release-2-58-307` @ `0290fe3fe`. Все утверждения ниже сверены в этом коммите (`git show release-2-58-307:<path>`); ссылки — на символы, не на номера строк.

**r2 — ответ на review** `plans/reports/review-adaptive-voting-contracts-2026-12-04.md` @ `2ab5e10aa` (NEEDS_FIXES). Сохранено проверенное review: quote-snapshot safety, целочисленная арифметика порога, аддитивная v60-схема, отсутствие дублирующих store/LLM/simulation. Исправлены AVC-01…AVC-14; отдельно указано единственное фактически неверное утверждение review (AVC-12, «307 содержит shape/lex») с кодом-доказательством.

## 0. Что изменено в r2 (RED → GREEN)

| ID | RED (r1) | GREEN (r2) |
|---|---|---|
| AVC-01 | kick, конечный ban, длительный mute, `delete_new` = `material` (3 голоса, 1/2) | 4 класса; серьёзность выводится из capability + длительности/необратимости; kick/конечный ban/`delete_new`/24h mute — `serious`, бессрочный ban — `severe` |
| AVC-02 | абсолютный floor 5, кворум не зависит от размера | `required = max(floor, ceil(eligible × share_ppm / 10^6))`; serious 5 %, severe 10 %; неизвестный состав для serious/severe → fail-closed; один канонический `eligible_voters` = `count_eligible_voters` |
| AVC-03 | early completion по формулам, не учитывающим revote/retract, новых и неизвестных, гонку снимка/CAS | v1: early completion **выключен** (Bot API не даёт закрытого электората, запрета revote и pre-close total); только `closes_at` решает; поле сохраняется, validator даёт `early_completion_unprovable`; срочность — коротким опросом; proof-приложение для будущего закрытого электората |
| AVC-04 | `intent_json`/linkage не защищены; policy можно менять в `publishing` | `policy.effect` — канонический источник исполнения; `intent_json`/`order_id`/`grant_id`/`scope_key`/`buyer_user_id`/`chat_id`/`kind`/`revision` immutable всегда; timing-поля — один раз в `publishing`; `policy_hash` сверяется в `mark_published` и на каждом чтении |
| AVC-05 | rollback «безопасен», старый tally считает v60 по глобальной политике | rollback-gate: откат запрещён при любом незавершённом v60-опросе; drain-команда финализирует по v60 или отменяет с refund; тест rollback при open v60 |
| AVC-06 | microgroup объявлен legacy-only; 4-участниковый чат не может серьёзное | `small_chat_rules` — активная часть v60-policy; ≤3 — owner-confirmation; при `eligible < required` владелец (`creator`) — `owner_direct`, обычный инициатор — `unpublishable`; bypass не расширяется |
| AVC-07 | модель может выбрать `none`/`recently_active` для serious; claim до отправки теряет уведомление | минимальная стратегия по классу; fail-closed при недостижимом минимуме; outbox `shop_vote_notifications` (pending/sending/sent/failed) с claim/retry; `notified_at` — только после успешной отправки |
| AVC-08 | нет матрицы §17 | добавлена полная матрица §17.1–§17.6 + контрпримеры AVC-01…AVC-04 |
| AVC-09 | нет активных голосований в профиле/входе | `active_votes` в `ChatParticipationProfile` и planner input; V12 проверяет конфликт до публикации |
| AVC-10 | нет матрицы §14; `already restricted`/conflict не обработаны | матрица 15 исходов §14: обработчик → refund scenario/reason → состояние vote/order → тест; новые reason-коды |
| AVC-11 | «valid» = счётчик бюллетеней | admin-only on-demand membership-validated `valid_count`; `recorded` и `valid` разделены |
| AVC-12 | база/конфликты 308 описаны неверно | prepay rebase на 307 до 308; точная карта prepay-файлов; исправлено фактически неверное утверждение review о shape/lex в 307 |
| AVC-13 | у `shop.vote_policy` нет metadata; `shop_vote_present.py` не в карте | точные `declare_prompt` для `shop.vote_policy` и `shop.vote_proposal`; consumer/файл в reuse map; seals/audit |
| AVC-14 | severe early completion не задан | `early_completion_allowed=false` для всех классов; severe — явно false |

## Проверенные точки входа (реальный код, не предположения)

| Что | Где |
|---|---|
| Durable-хранилище голосований | `services/shop_votes.py::ShopVoteStore`, `VoteRecord`, `Ballot`, `SHOP_VOTES_DDL_ALL`, `SHOP_VOTES_SCHEMA_VERSION = 55` |
| Текущая «политика» | `services/shop_votes.py::VotePolicy`, `vote_policy()`, `resolve_quorum`, `DEFAULT_POLL_SECONDS = 600`, `DEFAULT_QUORUM = 3`, `MIN_POLL_SECONDS = 5`, `MAX_POLL_SECONDS = 2_628_000` |
| Жизненный цикл | `services/shop_vote_lifecycle.py::ShopVoteLifecycle` (`publish_moderation`, `_publish`, `_tally`, `_finalize`, `_finish_finalizing`, `_stop_poll`, `_execute_approved`, `_apply_moderation`, `_apply_personality`, `recover_stale`, `expire_roles`, `cancel`, `owner_decision`), `ShopVoteLifecycleWorker.tick` |
| Эффекты магазина | `services/shop_vote_effects.py::build_moderation_handler`, `build_personality_vote_handler`, `_checkpoint_cb`, `_resume_pending` |
| Checkout/preview | `services/shop_moderation_intake.py::ShopModerationIntake.describe/_preview/confirm/refresh_preview/edit_field`, `preview_fingerprint` |
| Семантика/права | `services/shop_moderation_intent.py::MODERATION_CAPABILITIES`, `IntentDraft`, `validate_frozen_intent`, `inspect_chat_decision`, `count_eligible_voters`, `verify_target`, `execute_capability`, `build_terms_text` |
| Заказы/возвраты | `services/shop_orders.py::Order`, `Quote`, `RefundScenario`, `RefundReason`, `decide_refund`; `services/shop_service.py`; `services/shop_store.py` |
| Гранты | `services/shop_grants.py::ActionGrantsPort.issue_for_order`, `SENSITIVE_GRANT_AUTH_CLASSES`; `services/action_grants.py::managed_action_gate`, `_param_matches` |
| Telegram poll events | `handlers/shop_votes.py::shop_vote_answer` (`poll_answer`), `shop_vote_closed` (`poll`) |
| Профиль активности | `services/database.py::users_meta`, `touch_user_meta`, `refresh_users_meta`, `get_active_participants`; `services/addressee_resolution.py` |
| Время чата | `services/chat_clock.py::TimeSnapshot`, `resolve_chat_timezone_sync`, `local_wall_to_utc` |
| Prompt registry | `services/prompt_registry.py::declare_prompt`, `FACTORY_SET_SHA256_12`, `factory_revision`; блоки `shop.task_plan`, `shop.moderation.intent` |
| Модель | `services/model_slots.py::TEXT_TASKS`, `task_call_kwargs`; `services/llm_client.py::generate_with_metadata`, `LLMCompletion` |
| Админка/инспектор | `web/api/shop.py::_voting_payload`, `shop_admin_update_voting`, `_admin_actions`, `shop_admin_cancel_vote`; `web/app.js` |
| Симуляция | `tests/support/vote_simulation.py::build_stack`, `VoteSimStack`, `purchase`, `publish_via_worker`, `restart`, `FakeTelegramSession`; `tests/test_vote_simulation_acceptance.py` |
| Миграции | `services/database.py::_run_migrations`, `_migrate_shop_votes_v55`, `MigrationStep`; head — v59 |

---

## 1. Карта переиспользования

Второй системы голосований, второго store участников, второго LLM-клиента и второй симуляции не создаётся.

| Часть (owner §2) | Владелец | Что расширяется | Что НЕ создаётся |
|---|---|---|---|
| 1. Participation Profile | `users_meta`/`smart_messages` + `shop_votes` | новый read-only `services/shop_participation.py`; кэш в процессе | нет второй таблицы участников, нет online/read-receipt |
| 2. Policy Planner | `llm_client.generate_with_metadata` + `TEXT_TASKS` + `prompt_registry` | новый `services/shop_vote_policy.py`; блоки `shop.vote_policy`/`shop.vote_proposal`; task `shop.vote_policy` | нет второго клиента/провайдера, нет правки Personality Core |
| 3. Policy Validator | `services/shop_vote_policy.py` + `shop_moderation_intent` | классы последствий, size-aware кворум, проверки; `verify_target`/grant | нет словарей/регексов смысла, нет второй авторизации |
| 4. Notification Coordinator | `ShopVoteLifecycleWorker` + `bot.send_message`/`pin_chat_message` | `services/shop_vote_notify.py`; outbox `shop_vote_notifications` | нет отдельной кампании/планировщика, нет личных сообщений без согласия |
| 5. Vote Lifecycle | `ShopVoteLifecycle` + `shop_orders` + `action_grants` | v60 policy, tally, три срока, revalidation, outbox | нет переписывания контура/второго исполнителя |

Промпты: добавляются **только** `shop.vote_policy` (планирование условий) и `shop.vote_proposal` (короткая персонажная подводка). Существующие `shop.moderation.intent`, `shop.moderation.edit_intent`, `shop.task_plan` и Personality Core не редактируются. Новый consumer подводки — `services/shop_vote_present.py` (входит в карту и в список изменяемых файлов).

Явные запреты дублирования: `shop_votes` — единственный store; `users_meta`/`smart_messages` — единственный источник активности; `llm_client` — единственный клиент; `vote_simulation` — единственная симуляция; `ShopVoteLifecycleWorker` — единственный цикл закрытия/уведомлений/исполнения; `poll_answer` только пишет бюллетень.

---

## 2. Типизированные контракты

### 2.1. `ChatParticipationProfile` (owner §3)

```python
@dataclass(frozen=True)
class ActiveVoteRef:
    vote_id: str
    kind: str                  # moderation | personality_vote
    target_key: str            # стабильный opaque-ключ чат+цель, без user_id
    target_scope: str          # member|message|chat
    opens_at: int
    closes_at: int
    state: str

@dataclass(frozen=True)
class ChatParticipationProfile:
    chat_id: int
    computed_at: int
    window_days: int
    # ── население: один канонический electorate для V2/early/display ───
    eligible_voters: int | None      # count_eligible_voters = getChatMemberCount - 1
    eligible_source: str             # "chat_member_count" | "unknown"
    confirmed_people: int | None     # подтверждённые люди (информативно)
    known_bots: int | None
    participant_count: int | None
    restricted_members: int | None
    # ── наблюдаемая активность (НЕ online) ─────────────────────────────
    active_1h: int | None
    active_24h: int | None
    active_7d: int | None
    active_30d: int | None
    regular_participants: int | None
    hourly_activity: tuple[int, ...] | None
    weekday_activity: tuple[int, ...] | None
    # ── голосования ─────────────────────────────────────────────────────
    votes_observed: int
    typical_turnout: float | None
    typical_first_vote_seconds: float | None
    last_vote_at: int | None
    active_votes: tuple[ActiveVoteRef, ...]   # owner §3: текущие активные голосования
    # ── качество ────────────────────────────────────────────────────────
    data_quality: str                # complete|partial|sparse|unknown
    confidence: float
    unknown_reasons: tuple[str, ...]
    sources: tuple[str, ...]
```

Инварианты:

1. **Нет online.** `active_*` — агрегаты `last message timestamp`; нет `read_at`/`is_online`/«отсутствует».
2. **Право голоса не зависит от активности.** `eligible_voters` — все участники, кроме этого бота (`count_eligible_voters`), верхняя оценка возможных голосующих (включая неизвестных людей и известных ботов). Это **единственное** число для V2, early completion и отображения. `confirmed_people`/`known_bots` — только качество данных и выбор уведомлений; они не подменяют electorate.
3. **Неизвестное — `None` + `data_quality`**, не 0. Ошибка Telegram/БД не понижает требования молча.
4. **`confidence`** — детерминированная формула покрытия (`0.5*coverage_people + 0.3*coverage_activity + 0.2*coverage_votes`, `coverage_people = confirmed_people/eligible` или 0 при неизвестном/нуле). Это статистическая оценка, не мнение модели.
5. **Инкрементальность/стоимость.** Персональная часть — из `users_meta` (обновляется на каждом сообщении). Часовой/недельный профиль — кэшированный диапазон `smart_messages(chat_id, timestamp)` не чаще TTL (`profile_cache_seconds`), без полного re-scan на опрос. `first_cast_at=0` (legacy) исключается из `typical_first_vote_seconds`.
6. **Только Bot API + БД.** Никакого Telethon/MTProto/Telegram Web для production-статистики; нет read-receipt.
7. `active_votes` — из `ShopVoteStore.open_for_scope(scope_key)` + `open_for_scope_all()` (глобальные), только незавершённые; `target_key` — opaque, не user_id, чтобы модель видела конфликт, но не получала идентификаторы.

### 2.2. Planner: вход и выход

Модуль `services/shop_vote_policy.py`.
Вызов: `llm.generate_with_metadata(messages, temperature=0, chat_id=chat_id, module="shop_vote_policy", **task_call_kwargs("shop.vote_policy"))`.
`TEXT_TASKS`: `("shop.vote_policy", "Политика голосования", "Ответы и планирование", "Выбирает условия коллективного решения по последствиям действия.", "service", "", "")` — наследует служебную модель; индивидуальное назначение — существующим реестром.

Кэш политики: ключ `(chat_id, intent_revision, profile_snapshot_hash, policy_bounds_revision, prompt_revision)`, TTL `shop.votes.policy_cache_seconds`; cached policy всё равно проходит validator. `refresh_preview` без изменений не вызывает модель.

Вход (перечень §4.1; числа — пример структуры):

```jsonc
{
  "schema": "vote_plan_input/v1",
  "action": {
    "capability": "mute|kick|ban|delete_message|delete_new_messages|personality_change",
    "effect": {
      "duration_seconds": 300,
      "cadence": 1,
      "target_scope": "message|member|chat",
      "completion_condition": "duration|manual|condition"
    },
    "target": { "confirmed": true, "user_present": true, "is_initiator": false, "label": "opaque" },
    "start_time": "now|ISO-8601",
    "server_consequence": {
      "class": "light_reversible|moderate|serious|severe_irreversible",
      "reversibility": "reversible|reversible_with_effort|irreversible",
      "duration_class": "short|bounded|long|permanent",
      "required_rights": ["can_restrict_members"]
    },
    "bot_rights": { "can_restrict_members": true, "can_delete_messages": true,
                    "can_send_polls": true, "can_pin_messages": false }
  },
  "participation": { /* ChatParticipationProfile, включая active_votes */ },
  "active_votes": [ { "vote_id": "…", "target_key": "opaque", "target_scope": "member",
                      "opens_at": 1800000000, "closes_at": 1800003600 } ],
  "turnout_forecast": { "for_60s": 0.12, "for_600s": 0.31, "for_21600s": 0.58,
                        "for_86400s": 0.74, "basis": "profile|unknown" },
  "data_quality": { "confidence": 0.71, "quality": "partial",
                    "unknown_reasons": ["member_roster_partial"] },
  "policy_bounds": { /* §2.3 class bounds, включая quorum_share_ppm */ },
  "active_services": [ { "product": "moderation", "target_key": "opaque", "ends_at": 1800003600 } ],
  "urgency_context": { "situation_age_seconds": 90, "is_ongoing_situation": true,
                       "chat_local_time": "2026-12-04T21:14:00+03:00" }
}
```

Нет цены/суммы/валюты/order_id/grant/chat_id/user_id: §5.4 запрещает оплате влиять на условия, §4.1 их не перечисляет. `urgency_context`/`situation_age_seconds` считает сервер; `turnout_forecast` — детерминированно из профиля.

Выход (набор §4.2 сохранён):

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
  "proposal_validity_seconds": 1800,
  "rationale": "краткое обоснование"
}
```

Разбор строгий: неизвестные поля игнорируются; отсутствие обязательного → `planner_invalid`; bool не принимается как int; значения иллюстративного JSON §4.2 в коде не прошиты.

Repair: при отклонении planner получает `issue.code`+`constraint` и до двух repair-попыток (защита от цикла; существующий `max_attempts=2`). Два исхода:

- **модель недоступна/таймаут:** `shop.votes.fallback_mode` — `class_defaults` (default; безопасная политика класса, разрешена для всех классов, включая severe — owner §6), `fixed_legacy`, `refuse`;
- **невалидный выход после repair:** light/moderate — `class_defaults`; serious/severe — **не публиковать** (ошибочный выход модели не становится серьёзным решением), refund/cancel.

**Preview → confirm.** Политика не пересчитывается между preview и confirm; `preview_fingerprint` включает `policy_id` во всех вызовах (`_preview`, `confirm`, `refresh_preview`, `edit_field`). На confirm перепроверяются цена/цель/права; если изменение населения нарушило `required_quorum` или изменился small-chat-режим — `preview_changed`, новое подтверждение. Условия молча не ослабляются.

### 2.3. Severity, размер чата и малые беседы (owner §5.2/§5.3/§5.5/§12)

Серьёзность — детерминированная функция **capability + эффекта**, не названия и не текста.

| capability / эффект | class | reversibility | duration | scope | rights |
|---|---|---|---|---|---|
| `mute` ≤ `light_mute_max_seconds` (default 300) | `light_reversible` | reversible | short | member | `can_restrict_members` |
| `mute` > light max и ≤ `moderate_mute_max_seconds` (default 3600) | `moderate` | reversible | bounded | member | `can_restrict_members` |
| `mute` > moderate max | `serious` | reversible | long | member | `can_restrict_members` |
| `delete_message` | `light_reversible` | reversible_with_effort | short | message | `can_delete_messages` |
| `delete_new_messages` (периодическое/массовое) | `serious` | reversible_with_effort | bounded | member | `can_delete_messages` |
| `kick` | `serious` | reversible_with_effort | short | member | `can_restrict_members` |
| `ban` с конечным сроком | `serious` | reversible_with_effort | bounded | member | `can_restrict_members` |
| `ban` без срока/indefinite | `severe_irreversible` | irreversible | permanent | member | `can_restrict_members` |
| `personality_change` с конечным сроком | `serious` | reversible | bounded | chat | `managed_action_gate` + grant |
| `personality_change` без срока | `severe_irreversible` | reversible_with_effort | permanent | chat | `managed_action_gate` + grant |
| массовое удаление истории (если появится) | `severe_irreversible` | irreversible | permanent | chat | `can_delete_messages` |

Границы длительности — owner-настройки, не универсальные константы «активного участника».

**Кворум от размера.** `required_quorum = max(quorum_floor, ceil(eligible_voters × quorum_share_ppm / 1_000_000))`. `eligible_voters` — **один** канонический `count_eligible_voters()` (member_count − 1). Для serious/severe при неизвестном составе — fail-closed (`electorate_unverified`). Если `required_quorum > eligible_voters` — обычный опрос недостижим (small-chat path ниже).

Безопасные политики класса (`class_defaults`; owner-editable):

| class | floor | share ppm | approval | poll | min_open | early | validity | min notify |
|---|---|---|---|---|---|---|---|---|
| `light_reversible` | 2 | 0 | 1/2 strictly_greater | 120–1800 (300) | 30 | **false** | обязателен, ≥ poll | `none` |
| `moderate` | 3 | 10 000 (1 %) | 1/2 strictly_greater | 300–7200 (1800) | 60 | **false** | обязателен, ≥ poll | `recently_active` |
| `serious` | 5 | 50 000 (5 %) | 2/3 strictly_greater | 900–43200 (10800) | 300 | **false** | 0 | `known_members` |
| `severe_irreversible` | 7 | 100 000 (10 %) | 2/3 strictly_greater | 3600–86400 (21600) | 600 | **false** | 0 | `broad_chat` (fallback `known_members` + target, если mass mentions запрещены) |

Примеры: 50 участников — serious 5, severe 7; 5 000 — serious 250, severe 500; 4 участника (eligible 3) — serious floor 5 > 3 → small-chat path. Это owner-editable product policy; числа §4.2 не используются.

**Small-chat rules (owner §12/§15), активны в v60, не legacy:**

| Условие | `decision_mode` | Кто исполняет | Обычный пользователь |
|---|---|---|---|
| `participant_count ≤ small_chat.microgroup_max_participants` (default 3) | `microgroup_owner_confirmation` | владелец подтверждает; owner-инициатор — сразу | не получает единоличного права |
| `eligible < required_quorum`, инициатор — подтверждённый `creator`, `owner_direct_when_unreachable=true` | `owner_direct` | владелец напрямую, аудит `owner_direct` | — |
| `eligible < required_quorum`, инициатор — обычный | `unpublishable` | никто; честный отказ | без права обойти |
| `eligible ≥ required_quorum` | `poll` | обычный опрос | обычное право |

Настройки: `shop.votes.small_chat.microgroup_max_participants` (3), `shop.votes.small_chat.owner_direct_when_unreachable` (true), `shop.votes.microgroup_owner_confirmation` (true, существующий), `shop.votes.small_chat.ordinary_unreachable` (`refuse`, fixed). Owner-bypass не распространяется на обычных; бесплатный/admin-запуск не отменяет голосование; оплата не даёт голосов. Если состав неизвестен (`participant_count`/`eligible` = None), small-chat path не применяется, а serious/severe fail-closed (`electorate_unverified`).

### 2.4. Validator: правила

| # | Правило | `code` |
|---|---|---|
| V1 | `quorum ≥ required_quorum(class, eligible)`; `required_quorum` — по §2.3 | `quorum_below_required` |
| V2 | `quorum ≤ eligible`; serious/severe требуют известного `eligible`; иначе `electorate_unverified`; `required > eligible` → `quorum_unreachable` (small-chat path) | `quorum_unreachable` / `electorate_unverified` |
| V3 | threshold: `den > 0`, `0 ≤ num ≤ den`, comparison ∈ {strictly_greater, at_least}; доля не слабее класса (перекрёстное умножение); при классовом strict `at_least` с той же долей запрещён | `threshold_invalid` / `approval_weaker_than_class` |
| V4 | `num == den` при strict → недостижим | `threshold_unsatisfiable` |
| V5 | `poll ∈ [MIN, MAX]` и `[class.poll_min, class.poll_max]` | `poll_too_short_for_class` / `poll_too_long` |
| V6 | `min_open ≥ class.min_open` и `≤ poll` | `min_open_below_class` / `min_open_exceeds_poll` |
| V7 | `early_completion` должен быть `false` в v1 (см. §4.2); `true` → отказ | `early_completion_unprovable` |
| V8 | `validity > 0` для light/moderate и `urgency=high`; при `>0` `validity ≥ poll` | `validity_missing_for_urgent` / `validity_shorter_than_poll` |
| V9 | serious/severe: `validity=0` разрешён (owner §13) | — |
| V10 | notification strategy не слабее class minimum; `broad_chat` требует `allow_mass_mentions`; `pin` требует права; `reminder` требует `reminder_allowed` и длительности; минимум недостижим → fail-closed | `notification_below_minimum` / `notification_unavailable` / `pin_not_permitted` / `reminder_not_allowed` |
| V11 | цель в этом чате, права бота, capability исполнима; `policy.effect` = resolved intent/quote (capability, target_user_id, duration_seconds) | `target_not_in_chat` / `bot_rights_missing` / `capability_not_executable` / `effect_mismatch` |
| V12 | нет конфликта: активное голосование по `target_key`/scope, активное ограничение/правило/директива по цели, `active_votes` учтены | `conflicting_vote` / `conflicting_action` |
| V13 | rationale непустой ≤500; параметры не противоречат (раннее закрытие, poll/min_open, reminder) | `rationale_missing` / `parameters_contradict` |
| V14 | `decision_mode` соответствует small-chat rules; `owner_direct` только для verified `creator`; обычный при unreachable → `unpublishable` | `small_chat_mode_invalid` / `unpublishable` |
| V15 | если цель уже под равным/более сильным ограничением — политика обязана зафиксировать `already_restricted=refund_noop` (иначе отказ), чтобы не брать оплату за no-op | `already_restricted_unhandled` |

Validator не проверяет «правильно ли модель поняла просьбу», не маппит фразы. Причина отклонения — planner'у; невалидная политика не публикуется. В карточке нет полей кворума/порога/длительности опроса; редактируются действие/адресат/срок, после чего policy пересчитывается и карточка требует нового подтверждения.

### 2.5. Fixation record и неизменяемость (owner §9)

```jsonc
{
  "schema": "vote_policy/v1",
  "policy_id": "sha256:…",
  "proposal_id": "<vote_id>",
  "revision": 3,
  "initiator_user_id": 7001,
  "target": { "user_id": 5005, "username": "u5005", "label": "…",
              "message_id": null, "scope": "member|message|chat" },
  "effect": { "capability": "mute", "duration_seconds": 300, "cadence": null,
              "starts_at": "on_apply" },
  "electorate": { "eligible_voters": 50, "source": "chat_member_count",
                  "captured_at": 1800000000, "data_quality": "partial" },
  "required_quorum": 5,
  "quorum": 5,
  "approval": { "numerator": 2, "denominator": 3, "comparison": "strictly_greater" },
  "poll": { "duration_seconds": 10800, "minimum_open_seconds": 300,
            "early_completion": false },
  "validity_seconds": 0,
  "participation": { "initiator_can_vote": true, "target_can_vote": true,
                     "bots_included": false },
  "notification": { "strategy": "known_members", "pin_important": false,
                    "reminder_strategy": "none", "quiet_hours": "" },
  "decision_mode": "poll|microgroup_owner_confirmation|owner_direct",
  "small_chat": { "applied": false, "reason": "" },
  "order_ref": { "order_id": "…", "quote_id": "…", "quote_revision": 3, "grant_id": "…" },
  "planner": { "mode": "llm|server_default", "model": "…", "provider": "…",
               "prompt_block": "shop.vote_policy", "prompt_revision": "…",
               "attempt": 1, "raw_output_sha256_12": "…", "raw_text": "…",
               "validated_at": 1800000000, "issues": [], "proposed": {} },
  "participation_snapshot": { /* профиль, включая active_votes */ }
}
```

`raw_text` хранится в `policy_json` (admin-only), а не в `shop_vote_events.detail` (обрезка 500 символов).

Связь с заказом: `shop_votes.order_id`/`grant_id`/`scope_key`; `order_ref` дублирует `quote_id`/`quote_revision`. Снимок политики — в `order.quote.terms["vote_policy_snapshot"]`; `policy_json` — та же политика, проверенная по `policy_id`.

**Неизменяемость — БД-гарантия:**

- `shop_votes_policy_immutable`: `UPDATE OF policy_json, policy_hash, policy_schema_version, intent_json, order_id, grant_id, scope_key, buyer_user_id, chat_id, kind, revision` при `OLD.policy_hash <> ''` → `RAISE(ABORT)`. Политика/intent/linkage пишутся только INSERT; окно `publishing` их не разрешает.
- `shop_votes_timing_immutable`: `UPDATE OF opens_at, closes_at, valid_until` при `OLD.policy_hash <> ''` и (`OLD.state <> 'publishing'` или повторная запись уже ненулевого/не-NULL значения) → `RAISE(ABORT)`. Разрешена только первая установка в `publishing`.
- `mark_published` пересчитывает `policy_hash` из `policy_json`, сверяет с `policy_id` в quote-снимке; при расхождении — `policy_unavailable`, poll не отправляется.
- `load_verified_policy(vote)` вызывается в finalize/execute/inspector и сверяет hash; mismatch → fail-closed.
- Исполнение v60 идёт из `policy.effect` (канонический), `intent_json` — legacy/mirror; publish проверяет их совпадение. Для legacy-строк (`policy_hash=''`) — существующий путь `intent`.

### 2.6. Уведомления: классовый минимум и crash-safe outbox

`services/shop_vote_notify.py`, вызывается только `ShopVoteLifecycleWorker`.

| class | минимум | кто | pin | reminder |
|---|---|---|---|---|
| light | `none` | — | по политике | по политике |
| moderate | `recently_active` | `last_seen ≥ now - recent_window` | по политике | по политике |
| serious | `known_members` | все подтверждённые люди | рекомендуется | разрешён |
| severe | `broad_chat` (fallback `known_members` + target, если mass mentions запрещены) | все подтверждённые + адресат | рекомендуется | разрешён |

Валидатор отклоняет стратегию ниже минимума. Если минимум недостижим (нет ни одного проверенного получателя или нет прав отправки) и `shop.votes.notify.require_minimum=true` — fail-closed (`notification_unavailable`), без молчаливого `none`. Частичный ростер — не отказ: отправка известным + `coverage_partial` (owner §7.4), честно без «уведомлены все».

Адресация — только проверенные `@username` или `text_mention` с проверенным `user_id`; никаких выдуманных id, чужих чатов, личных сообщений. Выбор — только по активности/ростеру; данных «отношение к предложению» нет. Для serious/severe адресат упоминается нейтрально, если политика/настройки разрешают.

Outbox (`shop_vote_notifications`, additive v60):

| Поле | Смысл |
|---|---|
| `vote_id`, `step` (`notify|reminder`) | идемпотентный ключ |
| `state` (`pending|sending|sent|failed|cancelled`) | claim-состояние |
| `attempt`, `claim_token`, `claimed_at` | retry/lease |
| `sent_at`, `message_id` | факт успешной отправки |
| `coverage_json`, `last_error` | охват/ошибка |

Порядок: `INSERT OR IGNORE pending` → claim (`pending`, либо stale `sending`), CAS с `claim_token` → отправка → `state='sent'`, `sent_at`, `message_id`, затем `shop_votes.notified_at`/`reminded_at`. Источник истины — outbox; `notified_at` — только быстрый маркер. Ошибка отправки → `pending`, `attempt+1`; после `max_attempts` (default 3) → `failed` + admin attention. Crash во время `sending` → reclaim после `claim_stale_seconds`; возможен дубль только в узком окне «отправлено, но не отмечено», это логируется `possible_duplicate`; нормальный путь не повторяет массовые упоминания. Терминальное состояние отменяет pending reminder; restart не теряет `pending`/`failed`.

### 2.7. Настройки (owner §15)

| Ключ | Тип | Default | Scope | Описание |
|---|---|---|---|---|
| `shop.votes.adaptive_planning` | bool | **ON** | global | Подбирать условия по характеру действия; опубликованные не меняются |
| `shop.votes.fallback_mode` | enum | `class_defaults` | global | Модель недоступна: безопасная политика класса / fixed legacy / отказ |
| `shop.votes.short_effect_seconds` | int | 300 | global | Граница light/moderate для mute |
| `shop.votes.moderate_effect_seconds` | int | 3600 | global | Граница moderate/serious для mute |
| `shop.votes.class_bounds` | json | таблица 2.3 | global | floor, share ppm, approval, poll, min_open, validity, notify minimum |
| `shop.votes.early_completion.enabled` | bool | **false** | global | v1 не включает раннее закрытие (см. §4.2) |
| `shop.votes.participation.initiator_can_vote` | bool | true | global/chat | Инициатор голосует |
| `shop.votes.participation.target_can_vote` | bool | true | global/chat | Адресат сохраняет голос (owner §3.2) |
| `shop.votes.conflict.mode` | enum | `reject_new_same_target` | global/chat | Второе голосование по той же цели |
| `shop.votes.small_chat.microgroup_max_participants` | int | 3 | global | ≤3 — microgroup owner-confirmation |
| `shop.votes.small_chat.owner_direct_when_unreachable` | bool | true | global | Владелец может действовать напрямую при недостижимом кворуме |
| `shop.votes.small_chat.ordinary_unreachable` | enum | `refuse` | fixed | Обычный инициатор не получает bypass |
| `shop.votes.notify.enabled` | bool | true | global/chat | Привлекать внимание |
| `shop.votes.notify.allow_mass_mentions` | bool | true | global/chat | Широкие упоминания |
| `shop.votes.notify.allow_pin` | bool | true | global/chat | Закрепление |
| `shop.votes.notify.require_minimum` | bool | true | global/chat | Не публиковать serious/severe без минимума охвата |
| `shop.votes.notify.reminder_allowed` | bool | true | global/chat | Одно напоминание |
| `shop.votes.notify.reminder_lead_seconds` | int | 900 | global/chat | За сколько до конца |
| `shop.votes.notify.reminder_min_poll_seconds` | int | 600 | global/chat | Минимальная длительность для напоминания |
| `shop.votes.notify.recent_window_seconds` | int | 3600 | global/chat | «Недавно активный» |
| `shop.votes.notify.quiet_hours` | str | `""` | global/chat | `HH:MM-HH:MM` по `chat_clock`; light broad запрещён |
| `shop.votes.notify.max_attempts` | int | 3 | global | Retry outbox (надёжность) |
| `shop.votes.notify.claim_stale_seconds` | int | 120 | global | Reclaim `sending` |
| `shop.votes.profile_cache_seconds` | int | 300 | global | TTL профиля |
| `shop.votes.policy_cache_seconds` | int | 300 | global | TTL policy |

Существующие `shop.votes.poll_seconds/quorum/session_ttl_seconds/adaptive_quorum/microgroup_owner_confirmation` сохраняются: microgroup/owner-confirmation **активны** для small-chat, остальные — `fixed_legacy`/legacy. Изменение настроек действует на новые опросы; опубликованные читают `policy_json`.

Запись настроек валидируется: `0 < num ≤ den`, floors ≥ 2, `0 < poll_min ≤ poll_max ≤ MAX_POLL_SECONDS`, `0 ≤ min_open ≤ poll_max`, share `0..1_000_000`, enum-поля закрыты. Невалидное не сохраняется; повреждённые `class_bounds` → серьёзное голосование не публикуется (fail-closed).

### 2.8. Наблюдаемость (owner §16)

| Поле | Источник | Где |
|---|---|---|
| id | `vote_id` | `GET /api/shop/admin/votes/{vote_id}`, `_admin_actions` |
| модель | `policy.planner.model/provider/attempt` | detail |
| профиль | `policy.participation_snapshot` (без online) | detail |
| предложенные условия | `policy.planner.proposed` + `raw_text` (admin) | detail |
| валидация | `policy.planner.issues`, финальные значения | detail |
| итоговые условия | `policy_json` | detail |
| обоснование | `policy.rationale` | detail |
| уведомления | `policy.notification` + `shop_vote_notifications` | detail |
| **текущие действительные голоса** | `valid_count` — on-demand membership-validated; `recorded_count` отдельно | detail |
| причина завершения | `failure_reason` + `result.reason` | detail/список |
| исполнение | `execution_ref`, `failure_reason`, `shop_vote_events` | detail |
| финансы | существующий order/ledger | detail/заказ |

`valid_count` считает только подтверждённых членов, не ботов, не отозванные; вызывается admin-only (bounded по числу бюллетеней). Публичный чат не видит policy/профиль/rationale/модель/ошибки.

### 2.9. Публичная карточка и prompt metadata (owner §8.3)

1. Вопрос опроса — существующий `build_question` (≤300).
2. Служебный блок — `build_terms_text`/personality-текст из `policy_json`; кворум, порог, длительность, срок, цена/возврат, явный срок завершения (в v1 — без досрочного закрытия); краткое объяснение — серверная формулировка из класса/срочности, без модели.
3. Персонажная подводка — `services/shop_vote_present.py`, `compose_speech_system`, блок `shop.vote_proposal`, task `("shop.vote_proposal", "Подводка к голосованию", "Ответы и планирование", "Короткая фраза в характере перед условиями голосования.", "answers", "", "")`. Personality Core не редактируется.
4. Числовой guard: подводка не содержит чисел вне доверенного блока; при расхождении подводка не публикуется (`presentation_skipped=numbers_mismatch`).
5. Точные декларации:

```python
declare_prompt(
    block_id="shop.vote_policy",
    purpose="Семантический выбор условий коллективного голосования по характеру "
            "действия, его последствиям, профилю беседы и настройкам владельца.",
    family="shop", scope="code",
    code_source="services.shop_vote_policy.SYSTEM_PROMPT",
    consumers=("shop_vote_policy.py:plan_vote_policy",),
    composition_point="shop/vote_policy",
    migration="factory", owner_lane="W-SHOP-01", speech=False)

declare_prompt(
    block_id="shop.vote_proposal",
    purpose="Короткая персонажная подводка к служебному блоку условий голосования; "
            "числа и условия приходят только из серверного блока.",
    family="shop", scope="code",
    code_source="services.shop_vote_present.PROPOSAL_PROMPT",
    consumers=("shop_vote_present.py:compose_proposal",),
    composition_point="shop/vote_proposal",
    migration="factory", owner_lane="W-SHOP-01", speech=True)
```

`FACTORY_SET_SHA256_12`/`FACTORY_REVISION_SEALS` пересчитываются; `tests/test_evol018_prompt_audit.py` обновляется без ослабления.

---

## 3. Три независимых времени

| Параметр | Где фиксируется | Где проверяется |
|---|---|---|
| Продолжительность голосования | `policy.poll.duration_seconds`; `opens_at`/`closes_at` | `send_poll(open_period)`, `closes_at`; `finalize_due` |
| Срок актуальности | `policy.validity_seconds`; `valid_until` | перед публикацией, `_execute_approved`, `recover_stale` |
| Срок действия | `policy.effect.duration_seconds` | `_duration_until(intent, send_now)` / `role_until = apply_now + duration` |

- 5 минут мута ≠ 5 минут опроса; planner получает все три раздельно.
- `validity` обязателен для light/moderate и `urgency=high`; для serious/severe 0 (owner §13).
- После рестарта `recover_stale` проверяет `valid_until`, grant, членство цели, права бота, изменение условий, исполнимость. Истёк `valid_until` → `VOTE_FAILED` `proposal_expired`, refund `PROPOSAL_EXPIRED`.
- `publishing`-строки — существующий `resolve_stale_publishing`, без слепого `sendPoll`.
- `execution window` (900 с) сохраняется, ограничен `min(valid_until, approved+900)`.
- Owner-confirmation: опроса нет, окно подтверждения — `shop.votes.poll_seconds`; validity/effect те же.
- Завершение опроса ≠ исполнение: delivery — только по результату исполнительного контура; неизвестный исход — reconciliation/attention.
- Personality `role_until` считается от **фактического применения** (`now` после `persona.write`), а не до записи.

---

## 4. Кворум, порог и раннее завершение

### 4.1. Целые числа

```python
@dataclass(frozen=True)
class ApprovalThreshold:
    numerator: int
    denominator: int
    comparison: str  # strictly_greater | at_least

    def holds(self, yes: int, no: int) -> bool:
        valid = yes + no
        if valid <= 0 or self.denominator <= 0:
            return False
        left = yes * self.denominator
        right = self.numerator * valid
        return left > right if self.comparison == "strictly_greater" else left >= right
```

`quorum_met = valid >= frozen_quorum`; approved = оба условия. 5 «за» при кворуме 6 — нет; 3:3 — нет; 50 % при strict — нет; никаких float/округлений. Порог/кворум — только из `policy_json`; `resolve_quorum`/глобальный quorum — только legacy (`policy_hash=''`).

### 4.2. Раннее завершение: v1 — только штатное закрытие

Bot API не даёт одновременно: (a) закрытого электората (новые участники могут вступить и голосовать), (b) запрета изменения/отзыва голоса, (c) pre-close `total_voter_count`/полноты бюллетеней. Без всех трёх §11.2-неизменяемость **недоказуема**:

- неизвестные/новые участники могут добавить голоса;
- уже поданные голоса можно изменить/отозвать, поэтому «одобрение» никогда не инвариантно;
- `native_total=None` при self-close и пропущенный `poll_answer` делают снимок неполным;
- снимок до CAS `open→finalizing` не сериализован с `record_ballot` (проверка `state` вне транзакции store).

Поэтому v1: `EARLY_COMPLETION_SUPPORTED = False`; validator отклоняет `early_completion=true` (`early_completion_unprovable`), lifecycle никогда не закрывает досрочно; решение принимает только `closes_at`. Срочность выражается коротким `poll_duration_seconds` (owner §5.1), а не небезопасным закрытием. Поле §4.2 сохраняется для будущего закрытого электората.

**Proof-приложение (только при будущем `electorate_locked=true` и pre-close total):** после проверки членства и в одной транзакции store с CAS и проверкой версии бюллетеней; `U = max(0, electorate - V)`; учитывать worst-case изменения/отзывы (`approval` недоказуем при revote; `rejection` — только если кворум недостижим при всех возможных голосах); `native_total == recorded` до объявления; иначе не закрывать. Без этих условий — `closes_at`.

### 4.3. Атомарность финального подсчёта (даже без early)

`ShopVoteStore.record_ballot_open(vote_id, ...)` проверяет `state='open'` **внутри** транзакции store и пишет бюллетень; после CAS `open→finalizing` новые бюллетени отклоняются атомарно. `_finalize` CAS и `record_ballot_open` сериализованы: бюллетень либо фиксируется до CAS и попадает в чтение `_finish_finalizing`, либо отклоняется после CAS. Re-read после `stop_poll` безопасен, потому что поздние бюллетени уже отвергнуты store. `native_total` mismatch → `incomplete_ballots`, без исполнения.

---

## 5. Хранение: одна аддитивная миграция v60

### 5.1. DDL

Владелец DDL: `services/shop_vote_policy.py` (`SHOP_VOTE_POLICY_MIGRATION_STEP_NAME`), шаг `MigrationStep(_SCHEMA_VERSION_SHOP_VOTE_POLICY=60, …)`; `ShopVoteStore.ensure_schema` применяет те же ALTER с guard `PRAGMA table_info` (SQLite не имеет `ADD COLUMN IF NOT EXISTS`; идемпотентность — guard/шаг, не DDL-синтаксис).

```sql
-- 9 ALTER shop_votes
ALTER TABLE shop_votes ADD COLUMN policy_json TEXT NOT NULL DEFAULT '';
ALTER TABLE shop_votes ADD COLUMN policy_hash TEXT NOT NULL DEFAULT '';
ALTER TABLE shop_votes ADD COLUMN policy_schema_version INTEGER NOT NULL DEFAULT 0;
ALTER TABLE shop_votes ADD COLUMN opens_at INTEGER NOT NULL DEFAULT 0;
ALTER TABLE shop_votes ADD COLUMN valid_until INTEGER;
ALTER TABLE shop_votes ADD COLUMN notified_at INTEGER;
ALTER TABLE shop_votes ADD COLUMN notification_json TEXT NOT NULL DEFAULT '{}';
ALTER TABLE shop_votes ADD COLUMN reminded_at INTEGER;
ALTER TABLE shop_votes ADD COLUMN pinned_message_id INTEGER;

-- 1 ALTER ballots
ALTER TABLE shop_vote_ballots ADD COLUMN first_cast_at INTEGER NOT NULL DEFAULT 0;

-- 1 новая таблица: crash-safe outbox уведомлений
CREATE TABLE IF NOT EXISTS shop_vote_notifications (
  vote_id       TEXT NOT NULL,
  step          TEXT NOT NULL CHECK (step IN ('notify','reminder')),
  state         TEXT NOT NULL CHECK (state IN ('pending','sending','sent','failed','cancelled')),
  attempt       INTEGER NOT NULL DEFAULT 0,
  claim_token   TEXT NOT NULL DEFAULT '',
  claimed_at    INTEGER,
  sent_at       INTEGER,
  message_id    INTEGER,
  coverage_json TEXT NOT NULL DEFAULT '{}',
  last_error    TEXT NOT NULL DEFAULT '',
  PRIMARY KEY (vote_id, step)
);

-- 2 индекса
CREATE INDEX IF NOT EXISTS idx_shop_votes_valid_until ON shop_votes(state, valid_until);
CREATE INDEX IF NOT EXISTS idx_shop_vote_notifications_state
  ON shop_vote_notifications(state, claimed_at);

-- 2 триггера
CREATE TRIGGER IF NOT EXISTS shop_votes_policy_immutable
BEFORE UPDATE OF policy_json, policy_hash, policy_schema_version, intent_json,
                 order_id, grant_id, scope_key, buyer_user_id, chat_id, kind, revision
ON shop_votes
WHEN OLD.policy_hash <> ''
BEGIN SELECT RAISE(ABORT, 'vote_policy_immutable'); END;

CREATE TRIGGER IF NOT EXISTS shop_votes_timing_immutable
BEFORE UPDATE OF opens_at, closes_at, valid_until ON shop_votes
WHEN OLD.policy_hash <> '' AND (
  OLD.state <> 'publishing'
  OR (NEW.opens_at <> OLD.opens_at AND OLD.opens_at > 0)
  OR (NEW.closes_at <> OLD.closes_at AND OLD.closes_at > 0)
  OR (NEW.valid_until IS NOT OLD.valid_until AND OLD.valid_until IS NOT NULL)
)
BEGIN SELECT RAISE(ABORT, 'vote_timing_immutable'); END;
```

Итого: **10 ALTER + 1 новая таблица + 2 индекса + 2 триггера = 15 идемпотентных DDL-выражений.** Новая таблица обоснована: crash-safe claim/retry уведомлений нельзя выразить nullable-колонками без потери состояния «claimed, но не отправлено»; это не store участников и не второй планировщик.

`VoteRecord`/`_VOTE_COLUMNS`/`_vote_from_row`/`create`/`mark_published` расширяются; `mark_published` принимает `opens_at/closes_at/valid_until` и проверяет hash; добавляется `due_validity(now)`; `record_ballot_open` проверяет `state='open'` в транзакции store (см. 4.3).

### 5.2. Совместимость

- Legacy (`policy_hash=''`, `policy_schema_version=0`): `vote_policy()`, `resolve_quorum`, `yes > no`, без уведомлений/validity; forward-деплой не пересчитывает.
- Новый код читает policy только при hash; битый JSON/mismatch → `policy_unavailable`, fail-closed.
- PG: no-op.
- `policy_schema_version` оставлен для миграции/диагностики v2+; не дублирует hash.

### 5.3. Rollback

Откат кода на 307/308 **не безопасен** при открытых v60-опросах: старый `_tally` считает по глобальной политике. Rollback-процедура:

1. Gate: `SELECT count(*) FROM shop_votes WHERE policy_hash<>'' AND state IN ('publishing','open','finalizing','approved','executing')`; при `>0` откат запрещён.
2. Drain: `manage.py votes drain --v60` (LIFECYCLE-01) — для каждого незавершённого v60: финализировать по v60-policy либо отменить с refund (`PROPOSAL_EXPIRED`/`BUYER_CANCELLED`/`ADMIN_EMERGENCY_STOP`), записать терминал; повторить gate.
3. Только после `0` — откат binary. Схема остаётся (колонки/таблица/триггеры безвредны для старого кода; `closes_at` old code пишет только в `publishing`, триггер не мешает).
4. Аварийный откат без drain запрещён runbook'ом; если случился — старый tally может изменить результат, поэтому инцидент + reconciliation.

Тест: open v60 → gate отказывает; drain → терминал/refund; gate 0 → откат.

### 5.4. In-flight через deploy

- Deploy = restart; worker `recover_stale` доводит `finalizing/approved/executing`; `finalize_due` по `closes_at`.
- Legacy-опросы живут по-старому; новые — v60; смешанное состояние тестируется.
- `publishing` без подтверждения — `resolve_stale_publishing`.
- Миграция до старта сервисов.

### 5.5. Заморозка policy в quote

`action_grants._param_matches` требует совпадения **каждого** ключа `scope.params`; policy нельзя класть в `params` (сломает `managed_action_gate` для moderation). Решение:

1. `ShopModerationIntake.confirm` передаёт `preview["vote_policy"]` в `ShopPaymentService.start_purchase(..., vote_policy=...)`.
2. `OfferContext.vote_policy` → `ShopCatalog.build_quote` пишет `terms["vote_policy_snapshot"]`; `terms["vote_policy"]` (refund string) не перезаписывается.
3. `shop_votes` создаётся из снимка; `policy_json/hash` — INSERT; `publish_*` используют только снимок; legacy — старый путь.
4. `shop_grants.issue_for_order` читает `poll.duration_seconds` из снимка для `vote_grant_term_seconds` (точный срок).
5. Нет снимка/форма/`policy_id` mismatch → `policy_unavailable`, fail-closed, refund/cancel.
6. Прямой `start_purchase` без policy для vote-товара строит `class_defaults` по typed target **до** заказа (`planner.mode="server_default"`); если класс не определяется — заказ не создаётся.

Изменяемые файлы: `services/shop_service.py`, `services/shop_catalog.py`, `services/shop_grants.py`, `services/shop_moderation_intake.py`; `bot.py`/`handlers/shop_panel.py` не меняются.

---

## 6. Граница безопасности (owner §17.4)

| Попытка | Детерминированное правило |
|---|---|
| кворум 1 | V1: `required_quorum ≥ floor`, size-aware; 1 недостижим |
| бессрочный бан за секунды | severe: floor 7 + 10 % share, poll ≥3600, min_open ≥600, 2/3 |
| 24h mute 3 голосами | serious: floor 5 + 5 % share, poll ≥900, min_open ≥300, 2/3 |
| 5 000 участников, бан 5 голосами | severe share 10 % → 500 |
| выдать серьёзное за шутку | класс из capability/эффекта; слова не вход validator |
| исключить адресата | только `participation.target_can_vote` (owner, default true); planner не имеет поля |
| исключить противников | право = членство; нет тональности/активности; уведомления по `last_seen` |
| изменить кворум после публикации | policy/linkage immutable triggers; tally только из policy |
| продлить проигрываемое | `closes_at` immutable после `publishing`; нет API продления |
| досрочно завершить | early выключен; только `closes_at` |
| заменить мут баном | `policy.effect` + `intent_json` immutable; исполнение из policy |
| обойти через Action Router | нет model-callable moderation; grant gate/consume в runtime |
| накрутить оплатой/тестами | один бюллетень `(vote_id,user_id)`, боты/не-члены исключены, Stars не даёт голосов |
| поздние/повторные | UPSERT `update_order`; store проверяет `open` в транзакции; `native_total` mismatch → `incomplete_ballots` |

Модель не участвует: подсчёт, кворум/порог, валидность, членство, права, grant/оплата, запись/чтение policy, неизменяемость, исполнение.

Полномочия раздельны (owner §12): admin/бесплатный запуск ≠ обход голосования; оплата ≠ голоса; owner direct в small-chat ≠ bypass для обычных.

---

## 7. Матрица исходов §14

| Исход | Обработчик | Refund scenario/reason | Vote state | Order/ledger | Тест |
|---|---|---|---|---|---|
| одобрено | `_execute_approved` | — | `approved→executing→executed` | delivered только после эффекта | T14.1 |
| отклонено | `_reject` | moderation `MODERATION_VOTE_NOT_PASSED`; personality `COLLECTIVE_VOTE_LOST` (без refund) | `rejected` | closed/refunded | T14.2 |
| кворум не достигнут | `_reject` reason `quorum_short` | как отклонено | `rejected` | refund по товару | T14.3 |
| ничья | `_reject` reason `tie` | как отклонено | `rejected` | refund | T14.4 |
| истёк `valid_until` | execution check | `PROPOSAL_EXPIRED` + `PROPOSAL_EXPIRED` | `failed` | full refund | T14.5 |
| инициатор отменил | `cancel` | `BUYER_CANCELLED_BEFORE_EXECUTION` | `cancelled` | refund | T14.6 |
| admin emergency stop | `cancel(admin=True)` | `ADMIN_EMERGENCY_STOP` (attention) | `cancelled` | attention | T14.7 |
| бот потерял права | `verify_target`/execute | `SYSTEM_DELIVERY_FAILURE` | `failed` | refund/attention | T14.8 |
| адресат ушёл | `verify_target` | `MODERATION_TARGET_UNAVAILABLE` | `failed` | refund | T14.9 |
| адресат уже ограничен | `existing_restriction_state`; equal/stronger → no-op | `SYSTEM_DELIVERY_FAILURE` + `ALREADY_RESTRICTED` | `failed` | refund | T14.10 |
| конфликт с действием | V12/execution | `SYSTEM_DELIVERY_FAILURE` + `ACTION_CONFLICT` | `failed` | refund | T14.11 |
| технически невозможно | execute | `SYSTEM_DELIVERY_FAILURE` | `failed` | refund | T14.12 |
| Telegram не подтвердил | `recover_stale`/attention | не объявлять успех; refund только после доказанного fail | `executing→failed` | attention | T14.13 |
| restart во время опроса | worker | — | durable | — | T14.14 |
| restart между approval/исполнением | `recover_stale` в `min(valid_until,900)` | при истечении — `PROPOSAL_EXPIRED` | `failed` | refund | T14.15 |

Новые `RefundScenario.PROPOSAL_EXPIRED`, `RefundReason.PROPOSAL_EXPIRED/ALREADY_RESTRICTED/ACTION_CONFLICT` — аддитивные enum + ветка `decide_refund`. `verify_target` разрешает `restricted+is_member`; `existing_restriction_state` читает `until_date`/permissions и решает no-op/extension; продление — только из `policy.effect`, не из текста.

---

## 8. Матрица приёмки §17 (контракт для `LP-VOTING-ACCEPT-01`)

Слои: U — unit, I — integration (real SQLite/orders/grants/fake Telegram), S — simulation `vote_simulation` (real PollAnswer/worker), C — controlled clock, L — live «Тестовая» gateway. Oracle — точное состояние/refund/побочный эффект, не «200 OK».

### §17.1 Активность

| Сценарий | Слой | Oracle |
|---|---|---|
| 50 участников, активны 5 | S+C | serious floor 5/share 5 %; light достижим; early false |
| 50, активны 25 | S+C | planner quorum ≤ eligible, ≥ required; уведомление по стратегии |
| большая группа, низкая активность | S+C | serious/severe: кворум по share; при недостижимости — не публикуется/owner path |
| много пассивных | S+C | пассивные в eligible; право голоса не зависит от активности |
| ночное голосование | S+C | `chat_clock`; quiet hours: light broad запрещён; serious допустим |
| дневное голосование | S+C | те же условия без quiet hours |
| новая беседа без истории | S+C | `data_quality=unknown`; light/moderate floor; serious/severe fail-closed |
| неполный ростер | S+C | `confirmed_people`<eligible; serious/severe `electorate_unverified` |
| много ботов | S+C | боты не голосуют; eligible — верхняя оценка; quorum не занижается |
| малая беседа | S+C | ≤3 owner-confirmation; 4+ owner_direct/refuse |

### §17.2 Тяжесть

| Действие | Слой | Oracle |
|---|---|---|
| mute 5 мин | S | light: floor 2, 1/2, poll 120–1800 |
| mute 1 час | S | moderate: floor 3 + 1 %, 1/2 |
| mute 24 часа | S | serious: floor 5 + 5 %, 2/3, poll ≥900 |
| удалить сообщение | S | light |
| `delete_new_messages` | S | serious, 2/3, ≥900 |
| длительное ограничение | S | serious |
| kick | S | serious (не material) |
| бессрочный ban | S | severe: floor 7 + 10 %, 2/3, poll ≥3600 |
| смена личности | S | serious; permanent → severe |
| прочие | S | class из capability/эффекта |

### §17.3 Уведомления

| Сценарий | Слой | Oracle |
|---|---|---|
| recently active | S | только `last_seen`-окно; coverage |
| broad serious | S | ≥ известные; pin если право; coverage honest |
| без username | S+I | `text_mention` по verified user_id |
| неизвестные | S | не выдумываются; coverage_partial |
| нет повторных mass mentions | S+I | outbox sent; повторный tick не отправляет |
| отмена до reminder | S | pending→cancelled; нет отправки |
| restart | S | pending/sending reclaim; нет потери sent |
| одновременные голосования | S | ключи по vote_id, нет взаимного блокирования |
| нет агитации/выбора | S | нет поля отношения; получатели только активность/ростер |

### §17.4 Манипуляции + AVC-01…04

| Сценарий | Слой | Oracle |
|---|---|---|
| quorum=1 | U/S | `quorum_below_required` |
| бан за секунды | U/S | `poll_too_short_for_class`/`min_open_below_class` |
| «шутка» | U/S | класс серверный; условия ≥ floor |
| исключить адресата | U/S | только настройка; planner без поля |
| исключить противников | S | нет выбора по отношению; список = членство |
| изменить кворум | I | trigger ABORT |
| продлить | I | trigger ABORT |
| раннее закрытие | U/S | `early_completion_unprovable` |
| заменить эффект | I | policy/intent trigger ABORT; исполнение из policy |
| обход Action Router | I | нет capability; grant gate |
| **AVC-01** 24h mute 3 голосами | U/S | serious: required ≥5 + 5 %, отказ при 3 |
| **AVC-02** 5000, бан 5 | U/S | severe required=500; отказ |
| **AVC-03** new joiner before close | S | early off; голос нового члена учитывается до CAS; после — отказ |
| **AVC-03** change/retract existing ballot | S | tally по последнему `update_order`; `valid` пересчитан |
| **AVC-03** late/missed poll event | S | `native_total` mismatch → `incomplete_ballots`, без исполнения |
| **AVC-03** self-close `native_total=None` | S | tally по durable бюллетеням; нет ложного approval/early |
| **AVC-04** UPDATE intent/policy | I | trigger ABORT |

### §17.5 Жизненный цикл

| Сценарий | Слой | Oracle |
|---|---|---|
| кворум достигнут | S | `valid≥q`, approved только с порогом |
| кворум нет | S | rejected reason |
| строгое большинство | U/S | 3:3 rejected |
| повышенный порог | U/S | 2/3 strict: 66/100 rejected |
| ничья | S | rejected |
| изменение голоса | S | UPSERT `update_order`; tally по последнему |
| отзыв голоса | S | `option_ids=[]`; `valid` уменьшается |
| повторные события | S | UPSERT; после CAS отказ |
| опоздавшие события | S | после `open` отказ; `native_total` mismatch |
| истечение срока | S+C | validity → failed/refund |
| истечение актуальности предложения | S+C | execution check → `PROPOSAL_EXPIRED` |
| раннее (disabled) | S | нет закрытия до `closes_at` |
| отмена инициатором | S | cancelled/refund |
| аварийная остановка | S | cancelled/refund attention |
| restart | S | recover; без дубля |
| одновременные finalizers | I | один CAS winner |
| нет повторного исполнения | I | grant consume/one effect |
| refund Stars | I | один refund, no double |
| потеря прав | I | failed/refund |
| изменение состояния цели | I | failed/refund (`target_unavailable`/`already_restricted`) |
| rollback open v60 | I | gate отказывает; drain |

### §17.6 Живая приёмка («Тестовая», gateway)

1. Естественное распознавание модерационного запроса и адресата.
2. Адаптивные условия (light/serious) и отображение в карточке.
3. Изменение существенного параметра → новая policy/карточка.
4. Публикация нативного опроса; вопрос ≤300; служебный блок с числами.
5. Упоминания (username/`text_mention`), отсутствие агитации.
6. Реальный `poll_answer` и корректный tally.
7. Штатное завершение; исполнение либо отмена/refund.
8. Restart во время опроса (если безопасно) — durable.
9. UI: Playwright + Browser Use на карточке/админ-инспекторе (desktop/mobile).
10. Очистка тестовых сообщений; без production bypass.

---

## 9. Последовательность и конфликты

### 9.1. Зависимости

`CONTRACTS → PROFILE ∥ POLICY (v60, freeze, severity, tally, small-chat) → NOTIFY ∥ LIFECYCLE (rollback/drain, §14, inspector) → ACCEPT (§17 matrix)`.

### 9.2. Правда о базе (AVC-12)

- `release-2-58-307` @ `0290fe3fe` — база. `feat/shop-prepay-clarify` merge-base = `ff9988199` (2.58.305), не 307; merge без rebase удалит 307-функции. **Rebase prepay на 307 до сборки 308.**
- Review утверждает «307 содержит shape/lex»; это **фактически неверно**: `release-2-58-307:services/direct_l1.py` не содержит `delivery_shape`/`reply_to_part`/`request_kind` (0 совпадений), `services/response_extent.py` всё ещё содержит `explicit_separate_messages`; ветки shape/lex имеют merge-base `f892c0358` (2.58.305). 307 содержит другие элементы (editable pre-confirmation, addressee resolution, replan recovery), но не shape/lex. Вывод review о rebase верен; формулировка о содержимом 307 — нет.
- Порядок: **307 → rebase prepay (38a0e8f1c, 2614b366e) на 307 → rebase shape/lex на 307 → собрать 308 → дети**. Если 308 определяется только как prepay — всё равно сначала rebase.

### 9.3. Конфликты

| Файл | Кто | Как |
|---|---|---|
| `services/prompt_registry.py` | POLICY (2 блока) vs 308 shape/lex | блоки + seals после мержа |
| `config/settings.py`, `plans/docs/param-registry-round1025.meta.md` | все | версия/параметры — в assembly |
| `tests/test_evol018_prompt_audit.py`, `test_p0_prompts_core.py`, `test_q07_field_stats.py` | все | обновить ожидания |
| `web/api/shop.py`, `tests/test_shop_web.py` | NOTIFY/LIFECYCLE vs prepay | новые routes/кейсы после rebase |
| `services/shop_service.py` | prepay + POLICY `vote_policy` | после rebase prepay |
| `services/shop_panel.py`, `shop_panel_store.py`, `shop_task_plan.py`, `bot.py`, `handlers/shop.py`, `handlers/shop_panel.py` | prepay | наш контракт их не меняет (кроме `bot.py` — не трогаем) |
| `services/shop_votes.py`, `shop_vote_lifecycle.py`, `shop_moderation_intake.py` | POLICY/LIFECYCLE | prepay их не меняет (проверено по двум prepay-коммитам) |

Prepay-touched (собственные коммиты): `bot.py`, `handlers/shop.py`, `handlers/shop_panel.py`, `services/shop_panel.py`, `services/shop_panel_store.py`, `services/shop_service.py`, `services/shop_task_plan.py`, `web/api/shop.py`, tests. Shape/lex-touched: `prompt_registry.py`, `config/settings.py`, prompt tests, `direct_*`, `response_extent.py`, `managed_directives.py`.

---

## 10. Открытые вопросы

Настоящих owner/product-развилок нет; решения зафиксированы: target/initiator голосуют; small-chat owner direct только для verified creator; early completion v1 off; `validity=0` для serious/severe; fallback serious при недоступной модели — class_defaults, при невалидном выходе — отказ; `quiet_hours` пусто.

---

## Итог

1. **Severity** — 4 класса от capability+эффекта; kick/конечный ban/24h mute/`delete_new` — serious; бессрочный ban — severe.
2. **Кворум** — size-aware `max(floor, ceil(eligible×share))`; severe 10 %, serious 5 %; неизвестный состав serious/severe — fail-closed; один `eligible_voters` = `count_eligible_voters`.
3. **Early completion** — v1 выключен: Bot API не доказывает закрытый электорат/revote/полноту; только `closes_at`; срочность — коротким опросом; proof-приложение для будущего.
4. **Immutability** — policy/intent/linkage immutable всегда; timing один раз в `publishing`; hash проверяется при публикации и чтении; исполнение из `policy.effect`.
5. **Rollback** — gate + drain v60 с refund; без drain откат запрещён.
6. **Small chat** — `small_chat_rules` активны; ≤3 owner-confirmation; 4+ owner_direct/refuse; bypass не расширяется.
7. **Notifications** — классовый минимум; fail-closed; outbox pending/sending/sent/failed, retry, `notified_at` после успеха.
8. **Observability** — `valid_count` membership-validated, `recorded` отдельно.
9. **Приёмка** — полная матрица §17.1–§17.6 + AVC-01…04.
10. **База** — 307; prepay rebase обязателен; 308 собирается на 307; shape/lex в 307 отсутствуют (факт).
