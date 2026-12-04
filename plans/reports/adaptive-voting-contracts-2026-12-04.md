# EPIC-LIVING-PERSONALITY — Adaptive Voting Engine: контракты (дизайн, r5)

Дата: 2026-12-04. Статус: проектные решения, продукт не менялся, миграция не применялась, деплой не выполнялся.
Основание: `plans/owner_inputs/2026-12-04-adaptive-voting-engine.md` (владелец, полностью), задача `LP-VOTING-CONTRACTS-01`.
Линия прода: `release-2-58-307` @ `0290fe3fe`. Все утверждения ниже сверены в этом коммите (`git show release-2-58-307:<path>`); ссылки — на символы, не на номера строк.

**r2 — ответ на review** `plans/reports/review-adaptive-voting-contracts-2026-12-04.md` @ `2ab5e10aa` (NEEDS_FIXES). Сохранено проверенное review: quote-snapshot safety, целочисленная арифметика порога, аддитивная v60-схема, отсутствие дублирующих store/LLM/simulation. Исправлены AVC-01…AVC-14; отдельно указано единственное фактически неверное утверждение review (AVC-12, «307 содержит shape/lex») с кодом-доказательством.

**r3 — закрытие остаточных R2-01…R2-06.** Добавлены completeness-gate для serious/severe, state-specific drain с refund-матрицей, защита от DELETE/REPLACE, duplicate-safe уведомления, точный `valid_count`; исправлены `finalize_vote`/self-close. Ответ по пунктам и residual'ы — §0.1. Ниже — явное объявление: **early completion в v1 отложен (deferred), не поставлен**. Это осознанное сужение §11.1, обоснованное ограничениями Bot API и согласованное с §11.2 (нельзя объявлять неизменяемость, которую нельзя доказать); поле `early_completion` сохраняется, validator его отклоняет, lifecycle не закрывает опрос досрочно. Сужение не скрывается и не выдаётся за реализованную возможность.

**r4 — только R3-01/R3-02 (review r3 `df078118f`).** Immutability расширена на **все реальные unique-ключи** `shop_votes` (`vote_id`; `UNIQUE(order_id, revision, kind)`; partial `UNIQUE(poll_id)`), поэтому `INSERT OR REPLACE` с другим `vote_id` больше не удаляет защищённую v60-строку; `vote_id` добавлен в immutable-`UPDATE OF`. Закрыты дешёвые non-blocking замечания review r3; остальное — явные residual'ы §0.2. Проверка SQL выполнена на реальной схеме v55 и фактическом SQLite (Python `sqlite3`), без изменения production-кода.

**r5 — только R4-01/R4-02 (review r4 `dd2ddebff`).** Добавлен **victim-guard в `BEFORE UPDATE`**: `UPDATE OR REPLACE` любой строки по любому из трёх unique-ключей аварийно завершается до разрешения конфликта, если NEW-ключи совпадают с другой строкой; это не зависит от `DELETE`-триггера и `PRAGMA recursive_triggers`. `poll_id` выделен в отдельный immutable-триггер: первая установка только в `publishing` на пустое значение, дальше запрещено. `known_bots` закрыт вызовом `getChatAdministrators(..., return_bots=True)`. Residual «legacy-vs-legacy REPLACE» сужен: `UPDATE OR REPLACE` между legacy-строками закрыт, остаётся `INSERT OR REPLACE`/прямой `DELETE` legacy-строк — с планом перехода. Практическая матрица — §5.1.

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

## 0.1. Что изменено в r3 (ответ на review r2 по пунктам)

| ID | Замечание review r2 | Что сделано в r3 | Где |
|---|---|---|---|
| R2-01 | partial/new roster не даёт `electorate_unverified`; непонятно, какой источник для V2 | Отдельный roster-gate по известным идентичностям (`confirmed_people`, `getChatAdministrators(..., return_bots=True)` + `users_meta` + `getChatMember`), `roster_quality`, срез `min(min_confirmed_people, voter_upper_bound)`; gate только для poll-режима serious/severe; light/moderate семантика; small-chat и чат без истории согласованы; V2 переписан; oracle §17.1 исправлены | §2.1 инв. 3–4, §2.2, §2.3, §2.4 V1–V2, §8 §17.1 |
| R2-02 | `finalize_vote` и self-close обходят «только `closes_at`»; oracle не RED | Guard `now < closes_at → False` для v60; запрет admin/API-досрочного закрытия; self-close `native_total=None` → ожидание в пределах `self_close_grace_seconds`, затем `VOTE_FAILED incomplete_ballots` + refund/attention; приоритет total; refund-маппинг неопределённого исхода; тест RED | §4.3, §7, §8 §17.4–§17.5 |
| R2-03 | drain мог рано финализировать open; refund-семантика неполна | State-specific matrix с точными терминалами и refund enum; `ROLLBACK_DRAIN` (FULL) как системный reason; `ADMIN_EMERGENCY_STOP` только для аварии; `executing` — reconcile, не слепой повтор; gate включает повреждённую v60-строку; drain только при остановленном приложении | §5.3, §7 |
| R2-04 | `DELETE`/`INSERT OR REPLACE` не закрыты; `mark_published` «пишет hash» противоречит trigger | `BEFORE DELETE` + `BEFORE INSERT` duplicate/replace guard (в r4 расширен на все unique-ключи и `vote_id`); hash пишется только в INSERT; `mark_published` только сверяет; `load_verified_policy` сверяет hash и `policy_id` с quote-снимком; тесты DELETE/REPLACE/hash-write | §2.5, §5.1, §8 §17.4 |
| R2-05 | duplicate-window массовых упоминаний; moderate-min блокирует тихий чат | Чанкование по физическому лимиту 4096; at-most-once для mention-batch (ambiguous → failed + attention, без авто-повтора); plain — bounded retry; FloodWait/`retry_after`; moderate-min — non-blocking fallback; quiet hours только для light/moderate; `require_minimum` только serious/severe | §2.6, §2.7, §8 §17.3 |
| R2-06 | `valid_count` «bounded» без семантики | Точный проход по всем бюллетеням с пагинацией-возобновлением; `complete/checked/total/cursor`; общая предикатная функция с `_tally`; `unknown_reason` вместо числа; граница = число бюллетеней, не искусственный cap | §2.8, §4.3 |

**Residuals r3 (осознанно отложено, не выдаётся за реализованное):**

1. **Early completion** — v1 deferred: validator отклоняет `true`, lifecycle не закрывает до `closes_at`; proof-приложение §4.2 остаётся проектом для будущего закрытого электората.
2. **Serious/severe в чате с малым числом известных идентичностей** — отказ (`electorate_unverified`) до накопления ростера; идентичности не выдумываются, обхода нет. Это следствие owner §5.5/§7.4, а не временный дефект.
3. **Ambiguous mention-batch** — при неизвестном исходе отправки чанк помечается `failed` + attention и автоматически не повторяется; ручной resend — решение администратора (выбран at-most-once вместо гарантированной доставки).
4. **`valid_count`** — диагностический on-demand показатель (§16), не вход в approval; финальное решение считает `_tally` с той же membership-проверкой.
5. **Legacy-строки** (`policy_hash='' AND policy_schema_version<60`) до полного перехода сохраняют прежнее поведение, включая подсчёт при `native_total=None`; v60 так не считает.

## 0.2. Что изменено в r4 (ответ на review r3)

| ID | Замечание review r3 | Что сделано в r4 | Где |
|---|---|---|---|
| R3-01 | `no_duplicate_insert` проверял только `vote_id`; `INSERT OR REPLACE` с другим `vote_id`, но тем же `(order_id, revision, kind)` или `poll_id`, удалял v60-строку | `BEFORE INSERT` проверяет **все** unique-ключи v55 (`vote_id`; `order_id, revision, kind`; непустой `poll_id`) и аварийно завершает вставку, если конфликт затрагивает v60-строку с любой стороны. Проверка идёт до разрешения конфликта REPLACE, поэтому удаление не происходит; `PRAGMA recursive_triggers` не требуется. Legacy-vs-legacy `OR IGNORE` сохранён | §2.5, §5.1, §8 §17.4 |
| R3-02 | `UPDATE shop_votes SET vote_id=...` для v60 проходил | `vote_id` добавлен в `UPDATE OF` policy-immutable trigger; `WHEN` срабатывает и при `NEW`-v60, поэтому in-place legacy→v60 апгрейд тоже запрещён | §2.5, §5.1, §8 §17.4 |

**Закрытые non-blocking замечания review r3:**

1. **Circular hash** — hash считается по canonical JSON **без** `policy_id`; `policy_id` — производное поле. §2.5.
2. **`valid_count` и retracted** — `total` = все строки бюллетеней, `recorded`/`valid` — без retracted/пустых; oracle §17.5. §2.8.
3. **`known_bots` source** — кандидаты только боты-администраторы из `getChatAdministrators(..., return_bots=True)` (`User.is_bot=true`, текущий бот исключён), это нижняя граница; иначе `known_bots=None` и `voter_upper_bound=eligible`. §2.1.
4. **Исторический `confirmed_people`** — явно назван снимком известных идентичностей, не текущим членством; `identity_coverage` ограничен `[0,1]`; защита от ложного approval — size-based quorum. §2.1.
5. **Terminal failure уведомлений serious/severe** — если на finalize уведомление не доставило ни одного получателя, approval не объявляется: `VOTE_FAILED notification_undelivered` + refund/attention; частичная доставка — `coverage_partial` + attention. §2.6, §4.3, §7, §8 §17.3.
6. **V15 `already_restricted`** — это серверная pre-publish проверка, а не поле model policy; при already restricted публикация не создаётся/no-op, §7 повторяет на execution. §2.4 V15.
7. **`rationale` length** — отдельной квоты нет: валидируется непустота, отображение ограничено физическим лимитом Telegram 4096, полный текст хранится в `policy_json`. §2.4 V13, §2.9.
8. **`decide_refund` reason override** — добавлен additive `reason_override`; `_FULL_SCENARIOS` остаётся по scenario, reason выбирается явно. §7.
9. **Admin cancel** — admin emergency stop разрешён в `publishing/open/finalizing/approved`; buyer — нет в `finalizing`/`executing`. §4.3.

**Residuals r4:**

1. **Early completion** — remains deferred (см. §0.1/§4.2).
2. **Legacy-строки** — `UPDATE OR REPLACE` между legacy-строками **закрыт в r5** (`no_key_collision`); остаётся `INSERT OR REPLACE` между legacy-строками и прямой `DELETE` legacy-строки (v55 не давал гарантии). Legacy-vs-legacy `OR IGNORE` сохранён; legacy-vs-v60 `OR IGNORE` аварийный по дизайну. План перехода — §0.3.
3. **`known_bots` — нижняя граница** — Bot API не перечисляет не-администраторов-ботов; `voter_upper_bound` остаётся верхней оценкой, `known_bots` только уменьшает её для подтверждённых ботов-админов.
4. **Serious/severe без доставленного уведомления** — fail-closed на finalize, а не «тихий» approval; это продуктовое следствие owner §7.3, зафиксировано явно.
5. **`valid_count`** — диагностический показатель, не approval; ушедшие участники не входят в `valid` (membership-проверка), но остаются в `total` и, если голос не отозван, в `recorded`.

## 0.3. Что изменено в r5 (ответ на review r4)

| ID | Замечание review r4 | Что сделано в r5 | Где |
|---|---|---|---|
| R4-01 | `UPDATE OR REPLACE` из legacy-строки по любому unique-ключу удаляет v60 при `recursive_triggers=OFF` | `shop_votes_no_key_collision` — `BEFORE UPDATE OF vote_id, order_id, revision, kind, poll_id`: если NEW-ключ совпадает с **другой** строкой, UPDATE аварийно завершается до REPLACE-разрешения. Проверка не опирается на DELETE-триггер/pragma. В r5 условие усилено: конфликт блокируется и для legacy-vs-legacy (легитимных key-changing UPDATE нет), поэтому `UPDATE OR REPLACE` legacy-vs-legacy тоже закрыт | §2.5, §5.1, §8 §17.4 |
| R4-02 | `poll_id` не защищён: перепривязка open-опроса и `UPDATE OR REPLACE` по `poll_id` | `shop_votes_poll_id_immutable` — `BEFORE UPDATE OF poll_id`: разрешена только первая установка в `publishing` из пустого значения; установленный/очистка/повторная установка запрещены; victim-guard ловит конфликт по `poll_id` | §2.5, §5.1, §8 §17.4 |
| non-blocking `known_bots` | `getChatAdministrators` по умолчанию не возвращает других ботов | Вызов `getChatAdministrators(chat_id, return_bots=True)`; `confirmed_people` — только `User.is_bot=false`, `known_bots` — `User.is_bot=true` без текущего бота. Параметр подтверждён в Bot API и в aiogram (установлен 3.29.1, `return_bots` уже в сигнатуре; project floor ≥3.31). Fake-стаб `tests/test_shop_adaptive_votes.py::get_chat_administrators` при реализации получает тот же параметр | §2.1 |
| non-blocking #5 | имя `shop.votes.notify.finalize_grace_seconds` vs ключ настройки; нулевой outbox | Единое имя `shop.votes.notify.finalize_grace_seconds`; условие — «нет ни одного `sent`» (включая пустой outbox) | §2.6, §4.3 |
| non-blocking #6 | §7 «адресат уже ограничен» после предпубликационной проверки | Строка уточнена: ограничение, появившееся **после** публикации; V15 — pre-publish | §7 |

**Residual r5 — legacy-vs-legacy REPLACE.** `UPDATE OR REPLACE` между legacy-строками закрыт victim-guard'ом (key-changing UPDATE не имеет легитимного пути). Остаются:
- `INSERT OR REPLACE` между legacy-строками (другой `vote_id`, тот же `(order_id, revision, kind)`/`poll_id`) — разрешён, чтобы не сломать v55 `INSERT OR IGNORE` и откат на старый binary;
- прямой `DELETE` legacy-строки — v55 не давал гарантии, триггер защищает только v60.

План перехода: перед тем как полагаться на DB-гарантию для legacy (recovery/ручная замена/аудит), проверить, что нет in-flight legacy-опросов: `SELECT count(*) FROM shop_votes WHERE policy_json='' AND policy_hash='' AND policy_schema_version<60 AND state IN ('publishing','open','finalizing','approved','executing')`. Если `>0` — дать им завершиться штатно; для принудительного терминала использовать существующий `cancel` (buyer refund) либо admin stop с manual review; при необходимости расширить `votes drain` на legacy по той же state-matrix (`ROLLBACK_DRAIN`) до включения v60. После терминала legacy-строки — только аудит. Штатный v60-lifecycle legacy-строки не переписывает, поэтому риск ограничен ручным SQL/дефектом, а не рабочим путём.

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
    # ── население: один канонический electorate для V2/display ───
    eligible_voters: int | None      # count_eligible_voters = getChatMemberCount - 1
    eligible_source: str             # "chat_member_count" | "unknown"
    confirmed_people: int | None     # проверенные люди этого чата (users_meta + getChatAdministrators(return_bots=True) + getChatMember)
    known_bots: int | None           # подтверждённые присутствующие боты этого чата
    unaccounted_people: int | None   # max(0, eligible - confirmed_people - known_bots)
    voter_upper_bound: int | None    # max(0, eligible - known_bots): техническая достижимость кворума
    identity_coverage: float | None  # confirmed_people / max(1, eligible) (0..1)
    roster_quality: str              # complete|partial|sparse|unknown (информативно; решение — V2)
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
2. **Право голоса не зависит от активности.** `eligible_voters` — все участники, кроме этого бота (`count_eligible_voters`), верхняя оценка **численности** (включая неизвестных людей и неизвестных ботов); `voter_upper_bound = eligible - known_bots` — верхняя оценка **голосующих** для технической достижимости. `eligible` — единственное число размера электората для share/отображения. `confirmed_people`/`known_bots`/`roster_quality` — качество известного ростера и выбор уведомлений; они не подменяют electorate и не дают/не отнимают право голоса.
3. **Completeness gate (serious/severe) — по известным идентичностям, отдельно от размера.** `count_eligible_voters` точен для **размера** (Telegram member count), но не даёт идентичностей: `confirmed_people < eligible` — норма, а не «unknown».
   - `confirmed_people` — число различных проверенных **людей** этого чата из трёх источников: (a) `users_meta` (написал при боте), (b) `getChatAdministrators(chat_id, return_bots=True)` (`creator`/`administrator`, из результата берутся только `User.is_bot=false`), (c) `getChatMember` для подтверждённых инициатора/адресата. Это снимок `captured_at`, а не гарантия членства; источник — Bot API, не MTProto/Web. Ошибка/недостаток прав источника не трактуется как «людей нет»: источник пропускается, причина попадает в `unknown_reasons`, а serious/severe при недоборе минимума получают `electorate_unverified`.
   - `known_bots` — **нижняя граница** подтверждённых ботов: `getChatAdministrators(chat_id, return_bots=True)`, из результата берутся `User.is_bot=true` и исключается текущий бот. Без `return_bots=True` Bot API опускает других ботов-администраторов; параметр обязателен. Не-админские боты Bot API не перечисляет, поэтому граница нижняя. Если источник недоступен/не подтверждён, `known_bots=None` → `voter_upper_bound=eligible`, причина в `unknown_reasons`. `unaccounted_people = max(0, eligible - confirmed_people - known_bots)`; `voter_upper_bound = max(0, eligible - known_bots)` — верхняя оценка **голосующих** для технической достижимости.
   - `identity_coverage = min(1.0, confirmed_people / max(1, eligible))`, 0 при неизвестном/нулевом. `confirmed_people` — **снимок известных идентичностей**, а не текущее членство: `users_meta` хранит и ушедших, поэтому гейт означает «бот знает достаточно идентичностей для уведомлений/прогноза», а не «все они сейчас в чате». Ложного approval это не даёт: решение принимают size-based quorum и фактическая membership-проверка при tally; ушедший голосующий не проходит tally.
   - `confirmed_people=None` (ошибка профиля) трактуется как `unknown`, не как 0 и не как «достаточно».
   - `roster_quality`: `unknown` (`eligible` неизвестен или `confirmed_people` None/0), `sparse` (`0 < confirmed_people < min(5, voter_upper_bound)`), `partial` (`confirmed_people ≥ min(5, voter_upper_bound)` и `unaccounted_people > 0`), `complete` (`unaccounted_people = 0`). Ярлык информативный; **вердикт даёт V2**, не ярлык.
   - **Гейт применяется только к `decision_mode='poll'`** и только к serious/severe: `eligible` известен **и** `confirmed_people ≥ min(class.min_confirmed_people, voter_upper_bound)` (5/7). Срез нужен, чтобы малый чат не блокировался числом, которого в нём физически нет; при `required_quorum > voter_upper_bound` всё равно действуют §2.3 small-chat rules, где poll-гейт не применяется, а полномочия проверяются по фактическому `creator`/target.
   - `serious/severe` проходят гейт только при `confirmed_people ≥ min(class.min_confirmed_people, voter_upper_bound)` (5/7); иначе `electorate_unverified`. Ярлык `partial` сам по себе недостаточен для severe при 5–6 известных — вердикт по числу, не по ярлыку. Достаточный ростер публикуется с честным `coverage_partial` (owner §7.4). Новый чат без истории: `getChatAdministrators(..., return_bots=True)` даёт известных админов; если их меньше минимума — отказ, идентичности не выдумываются (owner §5.5).
   - light/moderate roster-гейта не имеют (`min_confirmed_people=0`); при неизвестном `eligible` light разрешён (`share=0`, `required=floor`), moderate — `electorate_unverified` (долю 1 % нельзя проверить).
   - `data_quality` остаётся общей оценкой профиля (активность + голоса + ростер) для planner и наблюдаемости; гейт читает `confirmed_people`/`eligible`, а не ярлык.
4. **Неизвестное — `None` + `data_quality`**, не 0. Ошибка Telegram/БД не понижает требования молча.
5. **`confidence`** — детерминированная формула покрытия (`0.5*coverage_people + 0.3*coverage_activity + 0.2*coverage_votes`, `coverage_people = confirmed_people/eligible` или 0 при неизвестном/нуле). Это статистическая оценка, не мнение модели.
6. **Инкрементальность/стоимость.** Персональная часть — из `users_meta` (обновляется на каждом сообщении). Часовой/недельный профиль — кэшированный диапазон `smart_messages(chat_id, timestamp)` не чаще TTL (`profile_cache_seconds`), без полного re-scan на опрос. `getChatAdministrators(chat_id, return_bots=True)` вызывается при построении профиля с тем же TTL, не на каждый тик. `first_cast_at=0` (legacy) исключается из `typical_first_vote_seconds`.
7. **Только Bot API + БД.** Никакого Telethon/MTProto/Telegram Web для production-статистики; нет read-receipt.
8. `active_votes` — из `ShopVoteStore.open_for_scope(scope_key)` + `open_for_scope_all()` (глобальные), только незавершённые; `target_key` — opaque, не user_id, чтобы модель видела конфликт, но не получала идентификаторы.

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
  "roster": {
    "confirmed_people": 12, "eligible_voters": 50, "known_bots": 1,
    "voter_upper_bound": 49,
    "identity_coverage": 0.24, "roster_quality": "partial",
    "min_confirmed_people": { "serious": 5, "severe": 7 },
    "roster_sufficient_for_class": true
  },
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

Нет цены/суммы/валюты/order_id/grant/chat_id/user_id: §5.4 запрещает оплате влиять на условия, §4.1 их не перечисляет. `urgency_context`/`situation_age_seconds` считает сервер; `turnout_forecast` — детерминированно из профиля. `roster_sufficient_for_class` вычисляется сервером для класса из `server_consequence` (не моделью); planner не может его изменить — V2 перепроверяет фактическое значение.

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

**Кворум от размера.** `required_quorum = max(quorum_floor, ceil(eligible_voters × quorum_share_ppm / 1_000_000))`. `eligible_voters` — **один** канонический `count_eligible_voters()` (member_count − 1); он включает неизвестных людей и **неизвестных** ботов, поэтому остаётся верхней оценкой численности. Техническая достижимость проверяется по `voter_upper_bound = max(0, eligible - known_bots)` (подтверждённые боты голосовать не могут); кворум не занижается, а недостижимость выявляется. Если `eligible` неизвестен: light (`share=0`) → `required=floor`, `quorum=floor`; moderate/serious/severe → `electorate_unverified` (нельзя проверить долю). Для serious/severe дополнительно действует roster-гейт §2.1. Если `required_quorum > voter_upper_bound` — обычный опрос недостижим (small-chat path ниже).

Безопасные политики класса (`class_defaults`; owner-editable):

| class | floor | share ppm | min confirmed people | approval | poll | min_open | early | validity | min notify |
|---|---|---|---|---|---|---|---|---|---|
| `light_reversible` | 2 | 0 | 0 | 1/2 strictly_greater | 120–1800 (300) | 30 | **false** | обязателен, ≥ poll | `none` |
| `moderate` | 3 | 10 000 (1 %) | 0 | 1/2 strictly_greater | 300–7200 (1800) | 60 | **false** | обязателен, ≥ poll | `recently_active` |
| `serious` | 5 | 50 000 (5 %) | 5 | 2/3 strictly_greater | 900–43200 (10800) | 300 | **false** | 0 | `known_members` |
| `severe_irreversible` | 7 | 100 000 (10 %) | 7 | 2/3 strictly_greater | 3600–86400 (21600) | 600 | **false** | 0 | `broad_chat` (fallback `known_members` + target, если mass mentions запрещены) |

Примеры: 50 участников — serious 5, severe 7; 5 000 — serious 250, severe 500; 4 участника (eligible 3) — serious floor 5 > 3 → small-chat path. Это owner-editable product policy; числа §4.2 не используются.

**Completeness gate.** Для `decision_mode='poll'` serious/severe требуют `eligible` известен и `confirmed_people ≥ min(class.min_confirmed_people, voter_upper_bound)` (5/7). Меньше — `electorate_unverified` (не публиковать); достаточный минимум проходит с честным `coverage_partial` (owner §7.4: использовать доступный проверенный реестр, честно учитывать неполноту). Новый чат без истории: `getChatAdministrators(..., return_bots=True)` добавляет известных админов; если и их меньше минимума — `electorate_unverified`, идентичности не выдумываются (owner §5.5). Срез по `voter_upper_bound` нужен для малых чатов и чатов с ботами: в чате из 4 участников `confirmed_people` физически не может быть 5, но там `required_quorum > voter_upper_bound`, и действует small-chat path, а не roster-гейт. `count_eligible_voters` остаётся точным размером электората; идентичности — отдельный gate, потому что member count не говорит, кого бот знает для уведомлений и прогноза.

**Small-chat × roster.** В `microgroup_owner_confirmation` и `owner_direct` roster-гейт не применяется: опроса нет, уведомление — владелец + адресат, полномочия проверяются фактическим `getChatMember(status=creator)` и verified target. Обязательны только `participant_count` (для microgroup) или `eligible`/`voter_upper_bound` (для owner_direct) и подтверждённые инициатор/адресат. Если `participant_count` неизвестен — microgroup-режим не применяется; если `eligible`/`voter_upper_bound` неизвестен — serious/severe `electorate_unverified`; light/moderate — по V2. `roster_quality` в этих режимах информативен и не блокирует.

**Small-chat rules (owner §12/§15), активны в v60, не legacy:**

| Условие | `decision_mode` | Кто исполняет | Обычный пользователь |
|---|---|---|---|
| `participant_count ≤ small_chat.microgroup_max_participants` (default 3) | `microgroup_owner_confirmation` | владелец подтверждает; owner-инициатор — сразу | не получает единоличного права |
| `voter_upper_bound < required_quorum`, инициатор — подтверждённый `creator`, `owner_direct_when_unreachable=true` | `owner_direct` | владелец напрямую, аудит `owner_direct` | — |
| `voter_upper_bound < required_quorum`, инициатор — обычный | `unpublishable` | никто; честный отказ | без права обойти |
| `voter_upper_bound ≥ required_quorum` | `poll` | обычный опрос | обычное право |

Настройки: `shop.votes.small_chat.microgroup_max_participants` (3), `shop.votes.small_chat.owner_direct_when_unreachable` (true), `shop.votes.microgroup_owner_confirmation` (true, существующий), `shop.votes.small_chat.ordinary_unreachable` (`refuse`, fixed). Owner-bypass не распространяется на обычных; бесплатный/admin-запуск не отменяет голосование; оплата не даёт голосов. Если `participant_count` неизвестен — microgroup-режим не применяется; если `eligible`/`voter_upper_bound` неизвестен — small-chat path не вычисляется, serious/severe `electorate_unverified`, moderate — `electorate_unverified`, light — floor по V2.

### 2.4. Validator: правила

| # | Правило | `code` |
|---|---|---|
| V1 | `quorum ≥ required_quorum(class, eligible)` по §2.3; при неизвестном `eligible` `required=floor` только для light, иначе `electorate_unverified` (см. V2) | `quorum_below_required` |
| V2 | `quorum ≤ voter_upper_bound`; serious/severe дополнительно: `eligible` известен **и** `confirmed_people ≥ min(min_confirmed_people, voter_upper_bound)` (5/7) — иначе `electorate_unverified`; moderate при неизвестном `eligible` — `electorate_unverified`; light при неизвестном — `required=floor`, `quorum=floor`; `required > voter_upper_bound` → `quorum_unreachable` (small-chat path, roster-гейт не применяется) | `quorum_unreachable` / `electorate_unverified` |
| V3 | threshold: `den > 0`, `0 ≤ num ≤ den`, comparison ∈ {strictly_greater, at_least}; доля не слабее класса (перекрёстное умножение); при классовом strict `at_least` с той же долей запрещён | `threshold_invalid` / `approval_weaker_than_class` |
| V4 | `num == den` при strict → недостижим | `threshold_unsatisfiable` |
| V5 | `poll ∈ [MIN, MAX]` и `[class.poll_min, class.poll_max]` | `poll_too_short_for_class` / `poll_too_long` |
| V6 | `min_open ≥ class.min_open` и `≤ poll` | `min_open_below_class` / `min_open_exceeds_poll` |
| V7 | `early_completion` должен быть `false` в v1 (см. §4.2); `true` → отказ | `early_completion_unprovable` |
| V8 | `validity > 0` для light/moderate и `urgency=high`; при `>0` `validity ≥ poll` | `validity_missing_for_urgent` / `validity_shorter_than_poll` |
| V9 | serious/severe: `validity=0` разрешён (owner §13) | — |
| V10 | notification strategy не слабее class minimum; `broad_chat` требует `allow_mass_mentions`; `pin` требует права; `reminder` требует `reminder_allowed` и длительности; минимум **serious/severe** недостижим → fail-closed; moderate при недостижимом `recently_active` — non-blocking fallback (`known_members`/`none`) + `coverage_partial`, не отказ; quiet hours подавляют упоминания/pin только у light/moderate (опрос публикуется `disable_notification`), serious/severe уведомляются по §7.3 | `notification_below_minimum` / `notification_unavailable` / `pin_not_permitted` / `reminder_not_allowed` |
| V11 | цель в этом чате, права бота, capability исполнима; `policy.effect` = resolved intent/quote (capability, target_user_id, duration_seconds) | `target_not_in_chat` / `bot_rights_missing` / `capability_not_executable` / `effect_mismatch` |
| V12 | нет конфликта: активное голосование по `target_key`/scope, активное ограничение/правило/директива по цели, `active_votes` учтены | `conflicting_vote` / `conflicting_action` |
| V13 | rationale непустой (полный текст хранится в `policy_json`; отображение — в пределах физического лимита Telegram 4096, без отдельной квоты); параметры не противоречат (раннее закрытие, poll/min_open, reminder) | `rationale_missing` / `parameters_contradict` |
| V14 | `decision_mode` соответствует small-chat rules; `owner_direct` только для verified `creator`; обычный при unreachable → `unpublishable` | `small_chat_mode_invalid` / `unpublishable` |
| V15 | сервер до публикации вызывает `existing_restriction_state`; если цель уже под равным/более сильным ограничением — публикация не создаётся, заказ → no-op/refund (`already_restricted=refund_noop`), поле в model policy не требуется; §7 повторяет проверку на execution | `already_restricted_unhandled` |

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

Реальные unique-ограничения `shop_votes` в v55 (сверено с `SHOP_VOTES_DDL`/`SHOP_VOTES_INDEX_DDL` в `services/shop_votes.py`):

```python
# release-2-58-307:services/shop_votes.py (фрагмент: PK и unique-индексы)
SHOP_VOTES_DDL = """
CREATE TABLE IF NOT EXISTS shop_votes (
    vote_id             TEXT PRIMARY KEY,
    ...
)
"""
# SHOP_VOTES_INDEX_DDL:
"CREATE UNIQUE INDEX IF NOT EXISTS idx_shop_votes_order_revision "
"ON shop_votes(order_id, revision, kind)",
"CREATE UNIQUE INDEX IF NOT EXISTS idx_shop_votes_poll "
"ON shop_votes(poll_id) WHERE poll_id IS NOT NULL AND poll_id <> ''",
```

PK `vote_id`; `idx_shop_votes_order_revision UNIQUE(order_id, revision, kind)`; partial `idx_shop_votes_poll UNIQUE(poll_id) WHERE poll_id IS NOT NULL AND poll_id <> ''`. Других unique-ключей нет, поэтому `INSERT OR REPLACE` может удалить строку только по одному из этих трёх ключей.

- `shop_votes_policy_immutable`: `UPDATE OF vote_id, policy_json, policy_hash, policy_schema_version, intent_json, order_id, grant_id, scope_key, buyer_user_id, chat_id, kind, revision` при `OLD.policy_json <> '' OR OLD.policy_hash <> '' OR OLD.policy_schema_version >= 60 OR NEW.policy_json <> '' OR NEW.policy_hash <> '' OR NEW.policy_schema_version >= 60` → `RAISE(ABORT)`. Политика/intent/linkage пишутся только INSERT; окно `publishing` их не разрешает. Условия по `OLD` закрывают повреждённую v60-строку; `vote_id` защищён при `OLD`-v60; `NEW`-условие запрещает in-place апгрейд legacy→v60.
- `shop_votes_timing_immutable`: `UPDATE OF opens_at, closes_at, valid_until` при защищённой `OLD`-строке и (`OLD.state <> 'publishing'` или повторная запись уже ненулевого/не-NULL значения) → `RAISE(ABORT)`. Разрешена только первая установка в `publishing`.
- `shop_votes_no_delete`: `BEFORE DELETE` при защищённой v60-строке (`policy_json <> '' OR policy_hash <> '' OR policy_schema_version >= 60`) → `RAISE(ABORT)`; закрывает прямой `DELETE`. На срабатывание DELETE-триггера при REPLACE **не полагаемся**: удаление при `INSERT OR REPLACE` ловит INSERT-guard, при `UPDATE OR REPLACE` — UPDATE victim-guard.
- `shop_votes_no_duplicate_insert`: `BEFORE INSERT`; конфликт по **любому** из трёх unique-ключей, если новая **или** конфликтующая строка защищена (`policy_json <> '' OR policy_hash <> '' OR policy_schema_version >= 60`) → `RAISE(ABORT)`. `BEFORE INSERT` выполняется до разрешения конфликта `REPLACE`, поэтому конфликтующая v60-строка не удаляется; проверено на фактическом SQLite с `PRAGMA recursive_triggers=OFF` и `ON` — гарантия не зависит от pragma. Legacy-vs-legacy дубль не аварийный: `OR IGNORE` отрабатывает как раньше (`create` → `False`). Legacy-vs-v60 `OR IGNORE` аварийный (`vote_duplicate_insert`): это не легитимный runtime-путь (v60 `create` проверяет существование до вставки). Новый v60 `create` в одной транзакции проверяет существование и трактует `vote_duplicate_insert` как «уже создано».
- `shop_votes_no_key_collision`: `BEFORE UPDATE OF vote_id, order_id, revision, kind, poll_id`; если NEW-ключ совпадает с **другой** строкой (по любому из трёх unique-ключей) → `RAISE(ABORT)`. Срабатывает до разрешения конфликта `UPDATE OR REPLACE`, поэтому victim-строка не удаляется; не зависит от DELETE-триггера/pragma. Условие **безусловное** (не только v60-victim): легитимного path, меняющего эти ключи, нет, а так закрывается и `UPDATE OR REPLACE` legacy-vs-legacy. `UPDATE OR REPLACE` v60-victim тоже аварийный.
- `shop_votes_poll_id_immutable`: `BEFORE UPDATE OF poll_id`; разрешена только **первая** установка в `publishing` из `NULL/''` в непустое значение. Установленный `poll_id`, очистка и повторная установка (в т.ч. в `open`/`finalizing`/`approved`) → `RAISE(ABORT)`. `NEW.poll_id IS OLD.poll_id` — no-op разрешён. Условие безусловное: старый legacy `mark_published` тоже ставит `poll_id` один раз в `publishing` и не ломается; это закрывает перепривязку legacy-строк. `mark_published` проходит (first-set + no-op).
- **Hash не circular.** `canonical_policy` — JSON политики **без поля `policy_id`**, с сортировкой ключей, компактными разделителями и UTF-8; `policy_hash = "sha256:" + hex(sha256(canonical_policy))`; `policy_id = policy_hash`; в сохраняемом `policy_json` поле `policy_id` равно этому hash. `load_verified_policy` перед пересчётом удаляет `policy_id`, поэтому проверка не самоссылочна. `raw_text`/`proposed` входят в `policy_json` и тем самым в hash.
- `mark_published` **не пишет** `policy_json`/`policy_hash`/`policy_schema_version`; он только читает и сверяет пересчитанный hash с `policy_hash` и с `policy_id` в `order.quote.terms["vote_policy_snapshot"]`, затем CAS-ом ставит `state`, `poll_id`, `message_id`, `opens_at/closes_at/valid_until` (первая установка в `publishing`). Расхождение → `policy_unavailable`, poll не отправляется.
- `load_verified_policy(vote)` вызывается в finalize/execute/inspector и сверяет: пересчитанный hash == `policy_hash` == `policy_json.policy_id`; для v60 дополнительно `policy_id` == `policy_id` quote-снимка заказа и `order_id`/`grant_id` строки совпадают с заказом. Любое расхождение → fail-closed (`policy_unavailable`), approval/исполнение не выполняются.
- Исполнение v60 идёт из `policy.effect` (канонический), `intent_json` — legacy/mirror; publish проверяет их совпадение. Для legacy-строк (`policy_hash='' AND policy_schema_version<60`) — существующий путь `intent`.

### 2.6. Уведомления: классовый минимум и crash-safe outbox

`services/shop_vote_notify.py`, вызывается только `ShopVoteLifecycleWorker`. Один опрос = одно сообщение-опрос; упоминания — в отдельном сообщении того же шага; отдельной кампании/планировщика нет.

| class | минимум | характер | fallback при недостижимости | quiet hours |
|---|---|---|---|---|
| light | `none` | — | — | без упоминаний/pin, poll `disable_notification=true` |
| moderate | `recently_active` | **предпочтение**, non-blocking | `known_members` → `none` + `coverage_partial` | без упоминаний/pin, `disable_notification=true` |
| serious | `known_members` | **hard**, fail-closed | адресат упоминается всегда | уведомление разрешено (owner §7.3) |
| severe | `broad_chat` | **hard**; fallback `known_members` + адресат, если mass mentions запрещены | адресат упоминается всегда | уведомление разрешено (owner §7.3) |

`shop.votes.notify.require_minimum` применяется **только к serious/severe**. Moderate в тихом/новом чате с нулём `recently_active` не блокируется: fallback на `known_members`, затем `none`, публикация продолжается с `coverage_partial`; это честное «уведомлены не все», а не скрытое ограничение. Quiet hours (`chat_clock`, `HH:MM-HH:MM`) подавляют только light/moderate — упоминания и pin не отправляются, сам poll публикуется без звука; serious/severe уведомляются всегда, потому что owner §7.3 требует широкого охвата, а §7.2 запрещает будить чат только ради незначительной операции.

Адресация — только проверенные `@username` или `text_mention` с проверенным `user_id`; никаких выдуманных id, чужих чатов, личных сообщений. Выбор — только по активности/ростеру; данных «отношение к предложению» нет. Для serious/severe адресат упоминается нейтрально, если политика/настройки разрешают.

**Чанкование — физический предел Telegram, не квота.** Сообщение Bot API ≤ 4096 символов; упоминание занимает до ~64 символов (`text_mention`). Получатели сортируются по `user_id` (детерминированно), жадно пакуются в сообщения с запасом (безопасный бюджет 3800), получается `chunk_count`; повторное планирование при том же наборе даёт те же чанки. Никакого усечения списка: все получатели входят в какой-то чанк, иначе — `coverage_partial` с перечислением пропущенных в `coverage_json`.

Outbox (`shop_vote_notifications`, additive v60). Ключ включает чанк, поэтому retry/учёт — по чанку, а не по всему шагу:

| Поле | Смысл |
|---|---|
| `vote_id`, `step` (`notify|reminder`), `chunk_index` | идемпотентный ключ (PK) |
| `chunk_count`, `chat_id` | планирование и per-chat pacing |
| `delivery_kind` (`plain|mention_batch`) | режим доставки: mention_batch — at-most-once |
| `state` (`pending|sending|sent|failed|cancelled`) | claim-состояние |
| `attempt`, `claim_token`, `claimed_at`, `next_attempt_at` | lease, retry, FloodWait |
| `sent_at`, `message_id` | факт успешной отправки |
| `coverage_json`, `last_error` | получатели/охват/причина |

Порядок:
1. `plan` считает чанки и делает `INSERT ... ON CONFLICT(vote_id, step, chunk_index) DO NOTHING` со `state='pending'`; повторный вызов не создаёт дублей.
2. `claim` берёт `pending` с `next_attempt_at <= now` (или stale `sending` — см. п.4), CAS по `claim_token`, один worker.
3. Исход отправки:
   - успех → `sent` + `sent_at` + `message_id`;
   - `FloodWait` (429, `retry_after`) → `pending`, `next_attempt_at = now + retry_after`, `attempt+1`; не спим в тике, ждёт следующий;
   - явный отказ API (4xx, не 429: чат недоступен, бот исключён, сообщение невалидно) → `failed` терминально, без бессмысленных повторов; attention, если класс с hard-минимумом;
   - **неизвестный исход** (таймаут/обрыв после отправки запроса, 5xx): `mention_batch` → `failed`, `last_error='delivery_unknown'` + attention, **без автоматического повтора** (at-most-once для массовых упоминаний, owner §7.5); `plain` → `pending` и bounded retry (`max_attempts`).
4. Stale `sending` (crash): `mention_batch` → `failed` + attention (не повторяем — нельзя доказать, что не отправлено); `plain` → reclaim и retry. Ручной resend делает администратор явным действием; автоматического дубля массового упоминания нет.
5. `notified_at`/`reminded_at` ставятся только когда у шага нет `pending/sending` и есть хотя бы один `sent`; если все чанки `failed` — маркер остаётся NULL и есть attention. Источник истины — outbox.
6. Терминальное состояние голосования переводит `pending` в `cancelled`; `sending` может завершиться, новых попыток нет. Reminder — отдельный `step`, создаётся только при `reminder_allowed` и `poll ≥ reminder_min_poll_seconds`, отменяется вместе с голосованием.
7. Per-chat pacing: не более одного чанка на чат за тик; следующий чанк получает `next_attempt_at = now + send_interval_seconds` (основание — ограничение Telegram на группу порядка 20 сообщений/мин; это темп, а не лимит на задачу). Несколько активных голосований в одном чате сериализуются этим интервалом, но не блокируют друг друга.
8. Restart: `sent` не переотправляется, `failed` терминальный сохраняется, `pending` продолжается; `possible_duplicate` возможен только у `plain` и логируется, у `mention_batch` его нет по построению.
9. **Terminal failure и serious/severe.** Для `decision_mode='poll'` serious/severe: если к моменту финализации notify-step не имеет **ни одного** `sent` (все чанки `failed`/`cancelled` либо notify-строк нет вовсе) и `notified_at IS NULL`, approval не объявляется: `_finish_finalizing` ждёт завершения outbox до `closes_at + shop.votes.notify.finalize_grace_seconds` (default 120), затем `VOTE_FAILED`, `failure_reason='notification_undelivered'`, refund `SYSTEM_DELIVERY_FAILURE` + attention. Частичная доставка (≥1 `sent`) не блокирует approval: результат идёт с `coverage_partial` + attention. Light/moderate terminal failure approval не блокирует — только `coverage_partial` + attention (owner §7.1: минимум охвата обязателен для серьёзных решений). `owner_direct`/microgroup-режимы не имеют poll-уведомления и этим гейтом не затрагиваются.

### 2.7. Настройки (owner §15)

| Ключ | Тип | Default | Scope | Описание |
|---|---|---|---|---|
| `shop.votes.adaptive_planning` | bool | **ON** | global | Подбирать условия по характеру действия; опубликованные не меняются |
| `shop.votes.fallback_mode` | enum | `class_defaults` | global | Модель недоступна: безопасная политика класса / fixed legacy / отказ |
| `shop.votes.short_effect_seconds` | int | 300 | global | Граница light/moderate для mute |
| `shop.votes.moderate_effect_seconds` | int | 3600 | global | Граница moderate/serious для mute |
| `shop.votes.class_bounds` | json | таблица 2.3 | global | floor, share ppm, **min_confirmed_people**, approval, poll, min_open, validity, notify minimum |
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
| `shop.votes.notify.require_minimum` | bool | true | global/chat | Не публиковать serious/severe без минимума охвата; moderate не блокирует |
| `shop.votes.notify.reminder_allowed` | bool | true | global/chat | Одно напоминание |
| `shop.votes.notify.reminder_lead_seconds` | int | 900 | global/chat | За сколько до конца |
| `shop.votes.notify.reminder_min_poll_seconds` | int | 600 | global/chat | Минимальная длительность для напоминания |
| `shop.votes.notify.recent_window_seconds` | int | 3600 | global/chat | «Недавно активный» |
| `shop.votes.notify.quiet_hours` | str | `""` | global/chat | `HH:MM-HH:MM` по `chat_clock`; light/moderate без упоминаний/pin, serious/severe — по §7.3 |
| `shop.votes.notify.max_attempts` | int | 3 | global | Retry outbox (надёжность) |
| `shop.votes.notify.claim_stale_seconds` | int | 120 | global | Reclaim `sending` (plain); mention_batch → failed |
| `shop.votes.notify.finalize_grace_seconds` | int | 120 | global | Инженерный таймаут ожидания outbox; scope — finalize serious/severe; граница — `notification_undelivered` + refund/attention |
| `shop.votes.notify.send_interval_seconds` | int | 3 | global | Per-chat темп между чанками (Telegram ~20 сообщений/мин на группу) |
| `shop.votes.finalize.self_close_grace_seconds` | int | 120 | global | Ожидание достоверного `poll` update при self-close до `incomplete_ballots` |
| `shop.votes.finalize.membership_deadline_seconds` | int | 900 | global | Предел membership-проверки при finalize; далее failed/refund, не approval |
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
| **текущие действительные голоса** | `valid_count` — точный on-demand membership-validated (progress `complete/checked/total`); `recorded_count` отдельно | detail |
| причина завершения | `failure_reason` + `result.reason` | detail/список |
| исполнение | `execution_ref`, `failure_reason`, `shop_vote_events` | detail |
| финансы | существующий order/ledger | detail/заказ |

`valid_count` — admin-only, on-demand, **точный по всем бюллетеням**, с пагинацией для возобновляемости, а не усечением:

- Одна предикатная функция `membership_valid(user_id)` (creator/administrator/member; restricted с `is_member=true`; боты исключены) используется и `_tally`, и `valid_count` — отображение и решение не расходятся.
- `total` — все строки `shop_vote_ballots` голосования (включая retracted/пустые); `recorded` — строки с непустым `option_ids` (retracted исключены); `valid` ⊆ `recorded` после membership-проверки; `checked` — сколько строк `recorded` уже проверено (cursor). `retracted` не входит в `valid/checked/recorded`, но входит в `total`; поэтому отзыв голоса виден как уменьшение `recorded`/`valid` при неизменном `total`.
- `recorded_count` — SQL-счётчик всех бюллетеней с непустым выбором, без Telegram; всегда точен, O(n) по индексу.
- `valid_count` возвращает `{valid, recorded, checked, total, complete, cursor, unknown_reason, validated_at, ballots_fingerprint}`. Пока `complete=false`, UI показывает «проверено `checked` из `recorded`», а не число как итог. `cursor` — последний обработанный `user_id`; повторный запрос продолжает с него (stateless, без серверной job).
- Граница — физическое число бюллетеней голосования, не искусственный cap. Размер батча — инженерный параметр (rate limit Telegram); при ошибке `getChatMember` → `complete=false`, `unknown_reason='membership_unverified'`, число не показывается.
- Кэш: `validated_at` + `ballots_fingerprint` (count и max `update_order`); новый бюллетень инвалидирует.
- `valid_count` **не участвует в approval**: финальное решение считает `_tally` с той же membership-проверкой и `native_total == recorded`; при `membership_unverified` — fail-closed (см. §4.3).

Публичный чат не видит policy/профиль/rationale/модель/ошибки.

### 2.9. Публичная карточка и prompt metadata (owner §8.3)

1. Вопрос опроса — существующий `build_question` (≤300).
2. Служебный блок — `build_terms_text`/personality-текст из `policy_json`; кворум, порог, длительность, срок, цена/возврат, явный срок завершения (в v1 — без досрочного закрытия); краткое объяснение — серверная формулировка из класса/срочности, без модели. `rationale` в карточке отображается в пределах физического лимита Telegram 4096 (без отдельной квоты); при превышении — детерминированное отсечение только для отображения, полный текст остаётся в `policy_json` (admin), в данных не усекается.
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

`quorum_met = valid >= frozen_quorum`; approved = оба условия. 5 «за» при кворуме 6 — нет; 3:3 — нет; 50 % при strict — нет; никаких float/округлений. Порог/кворум — только из `policy_json`; `resolve_quorum`/глобальный quorum — только legacy (`policy_hash='' AND policy_schema_version<60`).

### 4.2. Раннее завершение: v1 — только штатное закрытие

Bot API не даёт одновременно: (a) закрытого электората (новые участники могут вступить и голосовать), (b) запрета изменения/отзыва голоса, (c) pre-close `total_voter_count`/полноты бюллетеней. Без всех трёх §11.2-неизменяемость **недоказуема**:

- неизвестные/новые участники могут добавить голоса;
- уже поданные голоса можно изменить/отозвать, поэтому «одобрение» никогда не инвариантно;
- `native_total=None` при self-close и пропущенный `poll_answer` делают снимок неполным;
- снимок до CAS `open→finalizing` не сериализован с `record_ballot` (проверка `state` вне транзакции store).

Поэтому v1: `EARLY_COMPLETION_SUPPORTED = False`; validator отклоняет `early_completion=true` (`early_completion_unprovable`), lifecycle никогда не закрывает досрочно; решение принимает только `closes_at`. Срочность выражается коротким `poll_duration_seconds` (owner §5.1), а не небезопасным закрытием. Поле §4.2 сохраняется для будущего закрытого электората.

**Proof-приложение (только при будущем `electorate_locked=true` и pre-close total):** после проверки членства и в одной транзакции store с CAS и проверкой версии бюллетеней; `U = max(0, electorate - V)`; учитывать worst-case изменения/отзывы (`approval` недоказуем при revote; `rejection` — только если кворум недостижим при всех возможных голосах); `native_total == recorded` до объявления; иначе не закрывать. Без этих условий — `closes_at`.

### 4.3. Финальный подсчёт, self-close и запрет досрочного закрытия (R2-02)

**Guard.** `ShopVoteLifecycle.finalize_vote(vote_id)` — публичный метод; для v60 (`policy_hash <> '' OR policy_schema_version >= 60`):
- `state='open'` и (`now < closes_at` или `closes_at <= 0`) → `False`, без перехода, событие `finalize_early_denied`; admin/API не закрывают open-опрос досрочно (только `cancel` с refund);
- `state='publishing'` → `False` (публикацию доводит `resolve_stale_publishing`/cancel, не tally);
- `state='finalizing'` → guard не применяется (recovery); штатное закрытие — только `finalize_due` по `closes_at`.
Для legacy-строк (`policy_hash='' AND policy_schema_version<60`) поведение прежнее.

**Self-close.** `_stop_poll` при self-close (poll закрыт собственным `open_period`, `stopPoll` бросил) возвращает `total_voter_count=None`. Для v60 `None` — не «mismatch», а **неизвестный итог**:
1. если в `result.closed=True` есть сохранённый `native_total` (из `shop_vote_closed`), используется он;
2. иначе строка остаётся `finalizing`; существующий `recover_stale` повторяет попытку до `closes_at + self_close_grace_seconds` (default 120; основание — доставка `poll` update и тик worker, инженерный таймаут, не продуктовый лимит); нового поллера нет;
3. после grace без достоверного total → `VOTE_FAILED`, `failure_reason='incomplete_ballots'`, refund `SYSTEM_DELIVERY_FAILURE` + attention; approval не объявляется;
4. если `native_total` известен и `≠ recorded` → `incomplete_ballots` (как раньше), без approval.

**Приоритет total.** Если `stopPoll` вернул total и есть сохранённый `closed` snapshot: authoritative — `closed` snapshot (событие закрытия Telegram), затем `stopPoll`; при расхождении двух достоверных total берётся более поздний по `updated_at`, и всё равно требуется `total == recorded`, иначе `incomplete_ballots`. Если `poll` update пришёл до вызова `_finish_finalizing`, его total и есть snapshot.

**Refund неопределённого исхода.** `incomplete_ballots`, `membership_unverified`, `poll_unavailable`, `notification_undelivered` — не «голосование не прошло»: `_reject` для этих reason'ов выбирает refund `SYSTEM_DELIVERY_FAILURE` (`SYSTEM_FAILURE_CONTRACT_UNMET`) + attention, а не `MODERATION_VOTE_NOT_PASSED`/`COLLECTIVE_VOTE_LOST`, потому что услуга не оказана и исход не доказан; это правило одинаково для moderation и personality. `vote_not_passed`/`quorum_short`/`tie` — `MODERATION_VOTE_NOT_PASSED`/`COLLECTIVE_VOTE_LOST` по §7.

**Notification gate (serious/severe).** При финализации `_finish_finalizing` проверяет outbox notify-step: пока есть `pending/sending` — ждёт до `closes_at + shop.votes.notify.finalize_grace_seconds`; если за это время нет ни одного `sent` (все `failed`/`cancelled` или notify-строк нет) и `notified_at IS NULL` → `VOTE_FAILED`, `failure_reason='notification_undelivered'`, refund `SYSTEM_DELIVERY_FAILURE` + attention, approval не объявляется. Частичная доставка (≥1 `sent`) approval не блокирует; результат помечается `coverage_partial` + attention. Light/moderate не блокируются (owner §7.1/§7.3: минимум охвата — для серьёзных).

**Cancel и drain.** Для v60 buyer-cancel разрешён в `publishing`/`open` до `closes_at` и в `approved` (отзыв до исполнения); в `finalizing` — `not_cancellable` (решение уже считается; иначе проигравший отменяет после дедлайна); в `executing` — только reconciliation. Admin emergency stop остаётся доступен в `publishing/open/finalizing/approved` (owner §14) и идёт путём `ADMIN_EMERGENCY_STOP` (manual review), а не плановым drain. `votes drain --v60` не вызывает `finalize_vote` для `open`/`publishing` и не tally-ит open-опрос (§5.3).

### 4.4. Атомарность финального подсчёта (даже без early)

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

-- 1 новая таблица: crash-safe outbox уведомлений (по чанкам)
CREATE TABLE IF NOT EXISTS shop_vote_notifications (
  vote_id         TEXT NOT NULL,
  step            TEXT NOT NULL CHECK (step IN ('notify','reminder')),
  chunk_index     INTEGER NOT NULL DEFAULT 0,
  chunk_count     INTEGER NOT NULL DEFAULT 1,
  chat_id         INTEGER NOT NULL,
  delivery_kind   TEXT NOT NULL CHECK (delivery_kind IN ('plain','mention_batch')),
  state           TEXT NOT NULL CHECK (state IN ('pending','sending','sent','failed','cancelled')),
  attempt         INTEGER NOT NULL DEFAULT 0,
  claim_token     TEXT NOT NULL DEFAULT '',
  claimed_at      INTEGER,
  next_attempt_at INTEGER,
  sent_at         INTEGER,
  message_id      INTEGER,
  coverage_json   TEXT NOT NULL DEFAULT '{}',
  last_error      TEXT NOT NULL DEFAULT '',
  PRIMARY KEY (vote_id, step, chunk_index)
);

-- 2 индекса
CREATE INDEX IF NOT EXISTS idx_shop_votes_valid_until ON shop_votes(state, valid_until);
CREATE INDEX IF NOT EXISTS idx_shop_vote_notifications_state
  ON shop_vote_notifications(state, next_attempt_at);

-- 6 триггеров
-- v55 unique keys (verified in services/shop_votes.py):
--   PK vote_id; UNIQUE(order_id, revision, kind); partial UNIQUE(poll_id).
-- REPLACE can delete a row only via one of these keys.
CREATE TRIGGER IF NOT EXISTS shop_votes_policy_immutable
BEFORE UPDATE OF vote_id, policy_json, policy_hash, policy_schema_version, intent_json,
                 order_id, grant_id, scope_key, buyer_user_id, chat_id, kind, revision
ON shop_votes
WHEN OLD.policy_json <> '' OR OLD.policy_hash <> '' OR OLD.policy_schema_version >= 60
  OR NEW.policy_json <> '' OR NEW.policy_hash <> '' OR NEW.policy_schema_version >= 60
BEGIN SELECT RAISE(ABORT, 'vote_policy_immutable'); END;

CREATE TRIGGER IF NOT EXISTS shop_votes_timing_immutable
BEFORE UPDATE OF opens_at, closes_at, valid_until ON shop_votes
WHEN (OLD.policy_json <> '' OR OLD.policy_hash <> '' OR OLD.policy_schema_version >= 60) AND (
  OLD.state <> 'publishing'
  OR (NEW.opens_at <> OLD.opens_at AND OLD.opens_at > 0)
  OR (NEW.closes_at <> OLD.closes_at AND OLD.closes_at > 0)
  OR (NEW.valid_until IS NOT OLD.valid_until AND OLD.valid_until IS NOT NULL)
)
BEGIN SELECT RAISE(ABORT, 'vote_timing_immutable'); END;

CREATE TRIGGER IF NOT EXISTS shop_votes_no_delete
BEFORE DELETE ON shop_votes
WHEN OLD.policy_json <> '' OR OLD.policy_hash <> '' OR OLD.policy_schema_version >= 60
BEGIN SELECT RAISE(ABORT, 'vote_policy_no_delete'); END;

-- Covers INSERT OR REPLACE on ANY real unique key. BEFORE INSERT runs before
-- REPLACE conflict resolution, so the conflicting v60 row is not deleted.
-- Verified on SQLite with PRAGMA recursive_triggers OFF and ON: the guard
-- does not depend on DELETE triggers firing for REPLACE. Legacy-vs-legacy
-- duplicates are not aborted, so old INSERT OR IGNORE keeps working.
CREATE TRIGGER IF NOT EXISTS shop_votes_no_duplicate_insert
BEFORE INSERT ON shop_votes
WHEN EXISTS (
  SELECT 1 FROM shop_votes AS o
  WHERE (
        o.vote_id = NEW.vote_id
     OR (o.order_id = NEW.order_id AND o.revision = NEW.revision
         AND o.kind = NEW.kind)
     OR (NEW.poll_id IS NOT NULL AND NEW.poll_id <> ''
         AND o.poll_id = NEW.poll_id)
  )
  AND (
        NEW.policy_json <> '' OR NEW.policy_hash <> ''
     OR NEW.policy_schema_version >= 60
     OR o.policy_json <> '' OR o.policy_hash <> ''
     OR o.policy_schema_version >= 60
  )
)
BEGIN SELECT RAISE(ABORT, 'vote_duplicate_insert'); END;

-- Victim-guard for UPDATE OR REPLACE: runs before conflict resolution and
-- aborts if NEW keys collide with another row. Unconditional on policy:
-- no legitimate path changes vote_id/order_id/revision/kind/poll_id, so
-- this also closes UPDATE OR REPLACE between legacy rows. Not dependent on
-- DELETE triggers or PRAGMA recursive_triggers.
CREATE TRIGGER IF NOT EXISTS shop_votes_no_key_collision
BEFORE UPDATE OF vote_id, order_id, revision, kind, poll_id ON shop_votes
WHEN EXISTS (
  SELECT 1 FROM shop_votes AS o
  WHERE o.vote_id <> OLD.vote_id
    AND (
          o.vote_id = NEW.vote_id
       OR (o.order_id = NEW.order_id AND o.revision = NEW.revision
           AND o.kind = NEW.kind)
       OR (NEW.poll_id IS NOT NULL AND NEW.poll_id <> ''
           AND o.poll_id = NEW.poll_id)
    )
)
BEGIN SELECT RAISE(ABORT, 'vote_key_collision'); END;

-- poll_id is set once by mark_published in publishing; afterwards it is
-- immutable. Applies to legacy rows too: old mark_published also does a
-- first set in publishing and does not break.
CREATE TRIGGER IF NOT EXISTS shop_votes_poll_id_immutable
BEFORE UPDATE OF poll_id ON shop_votes
WHEN NOT (
  NEW.poll_id IS OLD.poll_id
  OR (OLD.state = 'publishing'
      AND (OLD.poll_id IS NULL OR OLD.poll_id = '')
      AND NEW.poll_id IS NOT NULL AND NEW.poll_id <> '')
)
BEGIN SELECT RAISE(ABORT, 'vote_poll_id_immutable'); END;
```

Итого: **10 ALTER + 1 новая таблица + 2 индекса + 6 триггеров = 19 идемпотентных DDL-выражений.** Новая таблица обоснована: crash-safe claim/retry уведомлений нельзя выразить nullable-колонками без потери состояния «claimed, но не отправлено»; ключ включает чанк, поэтому at-most-once применяется к каждому массовому упоминанию, а не ко всему шагу. Это не store участников и не второй планировщик.

**Практическая матрица (Python `sqlite3`, точная схема v55 + эти триггеры; каждый сценарий на свежей БД, `rec=OFF` — базовый режим).** `V`/`V2` — v60-строки, `L`/`L2` — legacy.

| # | Сценарий | `rec=OFF` | `rec=ON` |
|---|---|---|---|
| 1 | `INSERT OR REPLACE` W по тому же `(order_id, revision, kind)` | ABORT `vote_duplicate_insert`; V цела | ABORT |
| 2 | `INSERT OR REPLACE` W по тому же `poll_id` | ABORT; V и `poll_id` целы | ABORT |
| 3 | `INSERT OR REPLACE` нового legacy поверх V | ABORT; V цела | ABORT |
| 4 | `INSERT OR REPLACE` нового v60 поверх L | ABORT; L цела | ABORT |
| 5 | legacy-vs-legacy `INSERT OR IGNORE` | ALLOWED, строка игнорируется | ALLOWED |
| 6 | legacy-vs-legacy `INSERT OR REPLACE` | **ALLOWED** (residual §0.3) | ALLOWED |
| 7 | свежий v60 `INSERT` | ALLOWED | ALLOWED |
| 8 | `DELETE` V | ABORT `vote_policy_no_delete` | ABORT |
| 9 | `UPDATE vote_id` V | ABORT `vote_policy_immutable` | ABORT |
| 10 | in-place `UPDATE` L→v60 (policy columns) | ABORT | ABORT |
| 11 | `UPDATE policy_json` V | ABORT | ABORT |
| 12 | легитимный `UPDATE state='finalizing'` V | ALLOWED | ALLOWED |
| 13 | `mark_published` V (publishing→open, first `poll_id`/`closes_at`, create-state `closes_at=0`) | ALLOWED | ALLOWED |
| 13b | legacy `mark_published` (publishing→open, first `poll_id`) | ALLOWED | ALLOWED |
| 14 | `INSERT ... ON CONFLICT(vote_id) DO UPDATE` v60 | ABORT `vote_duplicate_insert` | ABORT |
| 15 | `INSERT ... ON CONFLICT(order_id,revision,kind) DO UPDATE` другим `vote_id` | ABORT | ABORT |
| 16 | **`UPDATE OR REPLACE` L SET `vote_id='V'`** | **ABORT `vote_key_collision`; V цела** | ABORT |
| 17 | **`UPDATE OR REPLACE` L SET `order_id/revision/kind` V** | **ABORT; V цела** | ABORT |
| 18 | **`UPDATE OR REPLACE` L SET `poll_id='P1'`** | **ABORT `vote_poll_id_immutable`; V цела** | ABORT |
| 18b | `UPDATE OR REPLACE` L в `publishing` (first-set) на `poll_id` V | ABORT `vote_key_collision`; обе строки целы | ABORT |
| 18c | `UPDATE OR REPLACE` L в `publishing` (first-set) на свободный `poll_id` | ALLOWED | ALLOWED |
| 19 | **`UPDATE OR REPLACE` V2 SET `poll_id='P1'`** | **ABORT; V и V2 целы** | ABORT |
| 20 | `UPDATE` V SET `poll_id='P9'` в `open` | **ABORT `vote_poll_id_immutable`** | ABORT |
| 21 | `UPDATE` V SET `poll_id='P1'` (no-op) | ALLOWED | ALLOWED |
| 22 | `UPDATE` V SET `poll_id=NULL` | ABORT | ABORT |
| 23 | first-set `poll_id` в `publishing` | ALLOWED | ALLOWED |
| 24 | second-set `poll_id` в `publishing` (уже `P1`) | ABORT | ABORT |
| 25 | `UPDATE OR REPLACE` L SET `vote_id='V'` c NEW legacy | ABORT | ABORT |
| 26 | `UPDATE OR REPLACE` L на ключи legacy L2 по `vote_id` | **ABORT** (закрыт legacy-vs-legacy UPDATE) | ABORT |
| 27 | `UPDATE` legacy L SET `poll_id` в `open` | **ABORT** | ABORT |
| 28 | `UPDATE OR REPLACE` L на ключи legacy L2 по `order` | **ABORT** | ABORT |

**Семантика.** SQLite выполняет `BEFORE UPDATE` до разрешения конфликта `UPDATE OR REPLACE`; victim-строка ещё существует, guard видит её и делает `RAISE(ABORT)`, поэтому удаление не происходит. Это подтверждено матрицей при `rec=OFF`: без guard'а сценарии #16–#19 удаляли V, с guard'ом — ABORT и обе строки целы. `BEFORE DELETE` для REPLACE не срабатывает при `rec=OFF`, поэтому на него не опираемся; INSERT-REPLACE закрыт `BEFORE INSERT` guard'ом, UPDATE-REPLACE — `BEFORE UPDATE` guard'ом. `PRAGMA recursive_triggers` не требуется ни для одного сценария; при `ON` результат тот же.

`VoteRecord`/`_VOTE_COLUMNS`/`_vote_from_row`/`create`/`mark_published` расширяются. `create` в одной транзакции проверяет `vote_id` и `(order_id, revision, kind)` (на INSERT `poll_id` ещё пуст), затем вставляет policy columns/hash и трактует `vote_duplicate_insert` как «уже создано» (`False`); `mark_published` принимает `opens_at/closes_at/valid_until`, первым ставит `poll_id` в `publishing`, только сверяет hash и не пишет policy-колонки; добавляется `due_validity(now)`; `record_ballot_open` проверяет `state='open'` в транзакции store (см. §4.4).

### 5.2. Совместимость

- Legacy (`policy_json=''`, `policy_hash=''`, `policy_schema_version=0`): `vote_policy()`, `resolve_quorum`, `yes > no`, без уведомлений/validity; forward-деплой не пересчитывает.
- Новый код читает policy только при hash; битый JSON/mismatch → `policy_unavailable`, fail-closed.
- PG: no-op.
- `policy_schema_version` оставлен для миграции/диагностики v2+; не дублирует hash.

### 5.3. Rollback

Откат кода на 307/308 **не безопасен** при незавершённых v60-опросах: старый `_tally` считает по глобальной политике. Rollback-процедура:

1. **Preconditions.** Drain выполняется в окне обслуживания при **остановленном приложении/worker** (нет второго писателя); `executing`-строки сначала доводятся `recover_stale`/reconciliation. Если reconciliation не доказал исход, gate остаётся `>0`, и откат запрещён — force нет.
2. **Gate:** `SELECT count(*) FROM shop_votes WHERE (policy_schema_version >= 60 OR policy_json <> '' OR policy_hash <> '') AND state NOT IN ('rejected','executed','cancelled','failed','expired')`; при `>0` откат запрещён. Условие включает повреждённую v60-строку (`policy_schema_version=60` с пустым hash/JSON), чтобы она не проскочила как legacy.
3. **Drain:** `manage.py votes drain --v60` — state-specific, по одному голосованию в транзакции, идемпотентно (повтор продолжает, терминальные не трогает):

| state | Действие drain | Терминал | Refund (scenario / reason) | Attention |
|---|---|---|---|---|
| `publishing` | poll не подтверждён; CAS → cancelled, grant revoke, cleanup | `cancelled` | `ROLLBACK_DRAIN` / `ROLLBACK_DRAIN`, FULL | нет |
| `open` | **не tally и не early finalize**; CAS → cancelled, `stop_poll` best-effort, cleanup | `cancelled` | `ROLLBACK_DRAIN` / `ROLLBACK_DRAIN`, FULL | нет |
| `finalizing` | довести по §4.3 (stop/total/membership); при недостижимом итоге — failed | `approved`/`rejected`/`failed` | исход голосования; при `incomplete_ballots`/`membership_unverified` — `SYSTEM_DELIVERY_FAILURE` + attention | если итог не доказан |
| `approved` | исполнить, если `now ≤ min(valid_until, approved+900)`, grant/target валидны и effect не противоречит; иначе failed | `executed`/`failed` | при истечении — `PROPOSAL_EXPIRED`; при сбое — `SYSTEM_DELIVERY_FAILURE` | при неизвестном исходе |
| `executing` | не повторять вслепую; reconciliation | `executed`/`failed` | только после доказанного fail: `SYSTEM_DELIVERY_FAILURE` | да |
| повреждённая v60-строка (`policy_schema_version>=60`, пустой hash/JSON) | policy недоверенна: CAS → cancelled, cleanup | `cancelled` | `ROLLBACK_DRAIN` / `ROLLBACK_DRAIN`, FULL | да (data incident) |
| `rejected`/`executed`/`cancelled`/`failed`/`expired` | не трогать | — | — | — |
| legacy (`policy_hash='' AND policy_schema_version<60`) | вне scope drain | — | — | — |

4. **После каждого шага** повторять gate; только при `0` — откат binary. Схема остаётся (колонки/таблица/триггеры безвредны для старого кода; `closes_at` old code пишет только в `publishing`, trigger не мешает).
5. **Аварийный откат без drain запрещён** runbook'ом; если случился — старый tally может изменить результат, поэтому инцидент + reconciliation.

**Refund-семантика.** Аддитивные enum: `RefundScenario.ROLLBACK_DRAIN` → `RefundReason.ROLLBACK_DRAIN`, `RefundKind.FULL`, `ExecutionAction.STOP` (плановый системный откат); `RefundScenario.PROPOSAL_EXPIRED` → `RefundReason.PROPOSAL_EXPIRED`, FULL (только истечение актуальности); `ALREADY_RESTRICTED`/`ACTION_CONFLICT` — причины под `SYSTEM_DELIVERY_FAILURE`. `ADMIN_EMERGENCY_STOP` остаётся `NONE` + `manual_review` и для планового drain **не используется**; `BUYER_CANCELLED` — только покупатель. Для бесплатного заказа `_refund` идёт через `_cancel_free` (refund API не вызывается).

**Тесты:** каждый state (publishing/open/finalizing/approved/executing) + повреждённая v60-строка + legacy; gate отказывает; drain переводит в терминал/refund по таблице; повторный drain идемпотентен; gate 0 → откат.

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
| досрочно завершить | early выключен; `finalize_vote` guard `now < closes_at` → отказ; admin/API только cancel, не tally |
| заменить мут баном | `policy.effect` + `intent_json` immutable; исполнение из policy |
| подменить/удалить/перепривязать/переименовать строку v60 | `no_duplicate_insert` (INSERT-REPLACE) + `no_key_collision` (UPDATE-REPLACE по всем unique-ключам) + `no_delete` + `vote_id`/`poll_id` immutable; `load_verified_policy` сверяет hash и `policy_id` с quote |
| обойти через Action Router | нет model-callable moderation; grant gate/consume в runtime |
| накрутить оплатой/тестами | один бюллетень `(vote_id,user_id)`, боты/не-члены исключены, Stars не даёт голосов |
| поздние/повторные | UPSERT `update_order`; store проверяет `open` в транзакции; `native_total` mismatch/`None` → `incomplete_ballots`, без approval |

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
| адресат уже ограничен (ограничение появилось **после** публикации; pre-publish — V15) | `existing_restriction_state`; equal/stronger → no-op | `SYSTEM_DELIVERY_FAILURE` + `ALREADY_RESTRICTED` | `failed` | refund | T14.10 |
| конфликт с действием | V12/execution | `SYSTEM_DELIVERY_FAILURE` + `ACTION_CONFLICT` | `failed` | refund | T14.11 |
| технически невозможно | execute | `SYSTEM_DELIVERY_FAILURE` | `failed` | refund | T14.12 |
| неполный подсчёт (`native_total=None` после grace / mismatch / `membership_unverified`) | `_finish_finalizing` | `SYSTEM_DELIVERY_FAILURE` + attention (услуга не оказана, исход не доказан) | `failed` | refund/attention | T14.13 |
| serious/severe: notify не имеет ни одного `sent` (все failed/cancelled или outbox пуст) до `shop.votes.notify.finalize_grace_seconds` | `_finish_finalizing` | `SYSTEM_DELIVERY_FAILURE` + attention (`notification_undelivered`) | `failed` | refund/attention | T14.17 |
| Telegram не подтвердил | `recover_stale`/attention | не объявлять успех; refund только после доказанного fail | `executing→failed` | attention | T14.13 |
| restart во время опроса | worker | — | durable | — | T14.14 |
| restart между approval/исполнением | `recover_stale` в `min(valid_until,900)` | при истечении — `PROPOSAL_EXPIRED` | `failed` | refund | T14.15 |
| плановый rollback-drain (`publishing`/`open`/повреждённая v60) | `votes drain --v60` | `ROLLBACK_DRAIN` + `ROLLBACK_DRAIN`, FULL | `cancelled` | full refund, grant revoke | T14.16 |

Новые `RefundScenario.PROPOSAL_EXPIRED`/`ROLLBACK_DRAIN`, `RefundReason.PROPOSAL_EXPIRED`/`ROLLBACK_DRAIN`/`ALREADY_RESTRICTED`/`ACTION_CONFLICT` — аддитивные enum + ветка `decide_refund` (§5.3). `decide_refund(scenario, order, *, reason_override: RefundReason | None = None)` сохраняет `_FULL_SCENARIOS` по scenario, но позволяет явный reason (`ALREADY_RESTRICTED`/`ACTION_CONFLICT`), иначе новые reason-коды недостижимы; `_refund` передаёт override. `verify_target` разрешает `restricted+is_member`; `existing_restriction_state` читает `until_date`/permissions и решает no-op/extension; продление — только из `policy.effect`, не из текста.

---

## 8. Матрица приёмки §17 (контракт для `LP-VOTING-ACCEPT-01`)

Слои: U — unit, I — integration (real SQLite/orders/grants/fake Telegram), S — simulation `vote_simulation` (real PollAnswer/worker), C — controlled clock, L — live «Тестовая» gateway. Oracle — точное состояние/refund/побочный эффект, не «200 OK».

### §17.1 Активность

| Сценарий | Слой | Oracle |
|---|---|---|
| 50 участников, активны 5 | S+C | serious floor 5/share 5 %; light достижим; early false |
| 50, активны 25 | S+C | planner quorum ≤ voter_upper_bound, ≥ required; уведомление по стратегии |
| большая группа, низкая активность | S+C | serious/severe: кворум по share; при недостижимости — не публикуется/owner path |
| много пассивных | S+C | пассивные в eligible; право голоса не зависит от активности |
| ночное голосование | S+C | `chat_clock`; quiet hours: light/moderate без упоминаний/pin, poll silent; serious/severe уведомляются |
| дневное голосование | S+C | те же условия без quiet hours |
| новая беседа без истории | S+C | `getChatAdministrators(..., return_bots=True)` даёт известных админов; `confirmed_people < min(5, voter_upper_bound)` → serious/severe `electorate_unverified`; light/moderate — floor; идентичности не выдумываются |
| неполный ростер ниже минимума | S+C | `confirmed_people`<min(5/7, voter_upper_bound) → serious/severe `electorate_unverified`, без публикации |
| неполный ростер выше минимума | S+C | `confirmed_people`≥min → serious/severe публикуется с `coverage_partial`, не «уведомлены все» |
| много ботов | S+C | боты не голосуют; `known_bots` из `getChatAdministrators(return_bots=True)`; `voter_upper_bound = eligible - known_bots`; кворум не занижается, недостижимость выявляется |
| малая беседа ≤3 | S+C | microgroup owner-confirmation; roster-гейт не применяется |
| 4 участника (eligible 3) | S+C | serious required 5 > 3 = voter_upper_bound → creator `owner_direct`, обычный `unpublishable`; roster-гейт не блокирует |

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
| recently active | S | только `last_seen`-окно; coverage; при нуле получателей moderate → fallback `known_members`/`none`, публикация продолжается |
| broad serious | S | ≥ известные; pin если право; coverage honest |
| без username | S+I | `text_mention` по verified user_id |
| неизвестные | S | не выдумываются; coverage_partial |
| нет повторных mass mentions | S+I | `sent` не повторяется; stale `sending` mention_batch → `failed`+attention, без resend; `plain` — bounded retry |
| тихий чат, moderate | S | 0 recently_active → `known_members`/`none`, poll публикуется, `coverage_partial`, не `notification_unavailable` |
| quiet hours | S+C | light/moderate: без упоминаний/pin, `disable_notification`; serious/severe — уведомление |
| FloodWait | S+I | 429 → `pending`, `next_attempt_at=now+retry_after`, без сна и дубля |
| чанкование 4096 | S | получатели детерминированно разбиты, все охвачены, `chunk_count` совпадает; без усечения |
| отмена до reminder | S | pending→cancelled; нет отправки |
| restart | S | pending/sending: plain reclaim, mention_batch → failed; `sent` не теряется |
| serious/severe: 0 `sent` (в т.ч. пустой outbox) | S+I | после `shop.votes.notify.finalize_grace_seconds` → `VOTE_FAILED notification_undelivered` + refund/attention, approval нет |
| serious/severe: частичная доставка | S | ≥1 `sent` → approval возможен, `coverage_partial` + attention |
| одновременные голосования | S | ключи по vote_id; per-chat pacing, нет взаимного блокирования |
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
| подменить/удалить v60-строку: `DELETE` | I | `vote_policy_no_delete` ABORT; строка и state не изменились |
| REPLACE **другим** `vote_id` при том же `(order_id, revision, kind)` | I | `vote_duplicate_insert` ABORT; v60-строка `open` сохранена, бюллетени не осиротели |
| REPLACE **другим** `vote_id` при том же `poll_id` | I | `vote_duplicate_insert` ABORT; v60-строка и `poll_id` сохранены |
| REPLACE нового **legacy** ряда поверх v60 | I | `vote_duplicate_insert` ABORT (downgrade невозможен) |
| REPLACE нового v60 ряда поверх legacy | I | `vote_duplicate_insert` ABORT (legacy-строка не удаляется) |
| legacy-vs-legacy `INSERT OR IGNORE` | I | без исключения, `create` → `False`; legacy-поведение сохранено |
| `UPDATE vote_id` v60 | I | `vote_policy_immutable` ABORT; строка и бюллетени не переименованы |
| in-place `UPDATE` legacy→v60 (policy columns) | I | `vote_policy_immutable` ABORT (`NEW`-условие) |
| `UPDATE OR REPLACE` legacy по `vote_id`/`order`/`poll_id` на v60-victim | I | `vote_key_collision`/`vote_poll_id_immutable` ABORT; victim-строка цела, бюллетени не осиротели |
| `UPDATE OR REPLACE` v60 V2 по `poll_id` V | I | ABORT; обе v60-строки целы |
| `UPDATE OR REPLACE` legacy по ключам другой legacy | I | ABORT `vote_key_collision` (r5 закрыл UPDATE-часть residual) |
| `INSERT OR REPLACE` legacy по ключам другой legacy | I | ALLOWED — residual §0.3, план перехода |
| `UPDATE` v60 `poll_id` в `open`/`finalizing`/`approved` | I | `vote_poll_id_immutable` ABORT |
| first-set `poll_id` в `publishing` (`mark_published`, в т.ч. legacy) | I | ALLOWED; повторная установка/очистка — ABORT |
| `mark_published` пишет hash | I | policy columns не меняются; только сверка; trigger не срабатывает |
| раннее закрытие | U/S | `early_completion_unprovable`; `finalize_vote` при `now<closes_at` → `False`, state `open` |
| заменить эффект | I | policy/intent trigger ABORT; исполнение из policy |
| обход Action Router | I | нет capability; grant gate |
| **AVC-01** 24h mute 3 голосами | U/S | serious: required ≥5 + 5 %, отказ при 3 |
| **AVC-02** 5000, бан 5 | U/S | severe required=500; отказ |
| **AVC-03** new joiner before close | S | early off; голос нового члена учитывается до CAS; после — отказ |
| **AVC-03** change/retract existing ballot | S | tally по последнему `update_order`; `valid` пересчитан |
| **AVC-03** late/missed poll event | S | `native_total` mismatch → `incomplete_ballots`, без исполнения |
| **AVC-03** self-close `native_total=None` | S | v60: не tally; grace → `VOTE_FAILED incomplete_ballots` + refund/attention; approval не объявляется (RED против r1) |
| **AVC-04** UPDATE intent/policy | I | trigger ABORT |
| **R2-02** cancel в `finalizing` | S | `not_cancellable` для buyer; admin stop отдельно |

### §17.5 Жизненный цикл

| Сценарий | Слой | Oracle |
|---|---|---|
| кворум достигнут | S | `valid≥q`, approved только с порогом |
| кворум нет | S | rejected reason |
| строгое большинство | U/S | 3:3 rejected |
| повышенный порог | U/S | 2/3 strict: 66/100 rejected |
| ничья | S | rejected |
| изменение голоса | S | UPSERT `update_order`; tally по последнему |
| отзыв голоса | S | `option_ids=[]`; tally `valid` уменьшается; `valid_count`: `recorded`/`valid` уменьшаются, `total` не меняется |
| повторные события | S | UPSERT; после CAS отказ |
| опоздавшие события | S | после `open` отказ; `native_total` mismatch |
| истечение срока | S+C | validity → failed/refund |
| истечение актуальности предложения | S+C | execution check → `PROPOSAL_EXPIRED` |
| раннее (disabled) | S | нет закрытия до `closes_at`; `finalize_vote` → `False`; `finalize_due` только после |
| отмена инициатором | S | cancelled/refund; в `finalizing` — `not_cancellable` |
| аварийная остановка | S | cancelled/refund attention (`ADMIN_EMERGENCY_STOP`, manual review) |
| restart | S | recover; без дубля |
| одновременные finalizers | I | один CAS winner |
| нет повторного исполнения | I | grant consume/one effect |
| refund Stars | I | один refund, no double |
| потеря прав | I | failed/refund |
| изменение состояния цели | I | failed/refund (`target_unavailable`/`already_restricted`) |
| rollback `publishing`/`open` v60 | I | gate отказывает; drain → `cancelled` + `ROLLBACK_DRAIN` FULL; без tally |
| rollback `finalizing` v60 | I | drain доводит §4.3; при неизвестном итоге — `SYSTEM_DELIVERY_FAILURE` + attention |
| rollback `approved`/`executing` v60 | I | execute if safe / reconcile; иначе refund по §7, не слепой повтор |
| rollback повреждённой v60-строки | I | gate видит `policy_schema_version>=60`; drain cancel + `ROLLBACK_DRAIN` + attention |
| drain идемпотентен | I | повтор не дублирует refund/терминал |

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

Осознанные residual-последствия r3–r5 (не вопросы владельцу): serious/severe в чате с числом известных идентичностей ниже `min(5/7, voter_upper_bound)` не публикуются до накопления ростера; serious/severe без доставленного уведомления fail-closed на finalize; ambiguous mention-batch не повторяется автоматически (attention + ручной resend); `INSERT OR REPLACE`/прямой `DELETE` legacy-строк не защищены (план перехода §0.3); early completion остаётся deferred. Всё следует из owner §5.5/§7.3/§7.4/§7.5 и §11.2 и не блокирует реализацию остальных частей.

---

## Итог

1. **Severity** — 4 класса от capability+эффекта; kick/конечный ban/24h mute/`delete_new` — serious; бессрочный ban — severe.
2. **Кворум** — size-aware `max(floor, ceil(eligible×share))`; severe 10 %, serious 5 %; light при неизвестном `eligible` — floor, moderate/serious/severe — fail-closed; один `eligible_voters` = `count_eligible_voters`; достижимость по `voter_upper_bound = eligible - known_bots`; roster-gate serious/severe по `confirmed_people ≥ min(5/7, voter_upper_bound)`.
3. **Early completion** — v1 выключен и **явно deferred**: Bot API не доказывает закрытый электорат/revote/полноту; только `closes_at`; `finalize_vote` guard; срочность — коротким опросом; proof-приложение для будущего.
4. **Immutability** — policy/intent/linkage/`vote_id`/`poll_id` immutable; timing и `poll_id` — один раз в `publishing`; `DELETE`, `INSERT OR REPLACE` и `UPDATE OR REPLACE` по **всем** unique-ключам v55 заблокированы (INSERT-REPLACE ловится BEFORE INSERT, UPDATE-REPLACE — BEFORE UPDATE victim-guard, оба до удаления, без зависимости от `recursive_triggers`); hash не circular и сверяется при публикации/чтении вместе с `policy_id` quote; исполнение из `policy.effect`.
5. **Rollback** — gate (включая повреждённые v60) + state-specific drain (§5.3) с `ROLLBACK_DRAIN` FULL; open не tally-ится; без drain откат запрещён.
6. **Small chat** — `small_chat_rules` активны; ≤3 owner-confirmation; 4+ owner_direct/refuse; roster-гейт не применяется; bypass не расширяется.
7. **Notifications** — классовый минимум (moderate — предпочтение); serious/severe fail-closed; чанкование по 4096; outbox по чанкам, `mention_batch` at-most-once, plain bounded retry; FloodWait; `notified_at` после успеха.
8. **Observability** — `valid_count` точный membership-validated с прогрессом `complete`, `recorded` отдельно; в approval не участвует.
9. **Приёмка** — полная матрица §17.1–§17.6 + AVC-01…04 + R2-02/R2-03/R2-04 oracles.
10. **База** — 307; prepay rebase обязателен; 308 собирается на 307; shape/lex в 307 отсутствуют (факт).
11. **R2-01…R2-06** — закрыты разделами §2.1 (roster), §4.3 (finalize/self-close), §5.3 (drain), §2.5/§5.1 (DELETE/REPLACE/hash), §2.6 (notifications), §2.8 (valid_count); residual'ы перечислены в §0.1.
12. **R3-01/R3-02 (r4)** — `no_duplicate_insert` покрывает `vote_id`, `(order_id, revision, kind)`, непустой `poll_id`; `vote_id` в immutable-`UPDATE OF`; legacy-vs-legacy `OR IGNORE` сохранён; SQL проверен на реальном SQLite. Residual'ы — §0.2.
13. **R4-01/R4-02 (r5)** — `no_key_collision` (`BEFORE UPDATE`) закрывает `UPDATE OR REPLACE` по всем трём ключам до удаления; `poll_id` first-set только в `publishing`, дальше immutable; оба механизма не зависят от `recursive_triggers`; полная матрица §5.1. Residual'ы — §0.3.
