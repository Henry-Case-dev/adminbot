# Независимое ревью LP-VOTING-PROFILE-01

- Дата: 2026-12-05
- Кандидат: `07b14ebbd28273804c31c01626933f889f5743a3` (ветка `feat/chat-participation-profile`)
- База: `9c4caa67e` (2.58.308)
- Контракт: `plans/reports/adaptive-voting-contracts-2026-12-04.md` r5 @ `9e7884a60` (APPROVED @ `b9a7b6b0`). Примечание: файл контракта не является предком базы кандидата; прочитан через `git show 9e7884a60:plans/reports/adaptive-voting-contracts-2026-12-04.md`.
- Предмет: read-only `services/shop_participation.py` (ChatParticipationProfile §2.1), поля/формулы, electorate, completeness-данные, инкрементальность; правки `shop_moderation_intent` (`chat_population`) и `shop_votes` (`history_for_chat`); тесты.
- Ревью-ветка: `review-participation-profile`, создана от кандидата; коммит содержит только этот отчёт.

## Вердикт: APPROVED (только non-blocking замечания)

Блокеров нет. Реализация соответствует контракту §2.1 и §2.3 в части, релевантной профилю (electorate, confirmed_people/known_bots, voter_upper_bound, roster_quality, confidence, TTL). Второго хранилища/таблиц/DDL нет. Существующее поведение не сломано.

## 1. Фактический дифф

`git diff --name-status 9c4caa67e 07b14ebbd`:

```
M services/shop_moderation_intent.py   (+26/-13)
A services/shop_participation.py        (+658)
M services/shop_votes.py                (+25)
M tests/support/vote_simulation.py      (+16/-4)
M tests/test_shop_adaptive_votes.py     (+1/-1)
A tests/test_shop_participation.py      (+546)
```

## 2. Соответствие контракту

### 2.1. Поля `ChatParticipationProfile`

Все поля контракта §2.1 присутствуют (`services/shop_participation.py:91-127`): `chat_id, computed_at, window_days, eligible_voters, eligible_source, confirmed_people, known_bots, unaccounted_people, voter_upper_bound, identity_coverage, roster_quality, participant_count, restricted_members, active_1h/24h/7d/30d, regular_participants, hourly_activity, weekday_activity, votes_observed, typical_turnout, typical_first_vote_seconds, last_vote_at, active_votes, data_quality, confidence, unknown_reasons, sources`. `ActiveVoteRef` (`:78-88`) совпадает по полям.

### 2.2. Electorate = getChatMemberCount − 1

`_build` вызывает `chat_population` (`:320`). `chat_population` (`services/shop_moderation_intent.py:1013-1029`) из одного `get_chat_member_count` возвращает `(participant_count, eligible)`; при известном `bot_id` `eligible = max(0, total-1)`, при неизвестном боте — `eligible = total` (не ослабляет кворум). `count_eligible_voters` теперь делегирует в `chat_population` (`:1032-1039`) и даёт прежний результат. Каноническая формула соблюдена.

### 2.3. confirmed_people / known_bots и is_bot-разбиение

- `users_meta` → `confirmed_ids` без текущего бота (`:344-354`); `relationship_stage` не влияет на membership.
- `getChatAdministrators(return_bots=True)` (`_fetch_administrators`, `:181-198`); из результата `User.is_bot=false` → `confirmed_ids`, `User.is_bot=true` (кроме текущего бота) → `known_bot_ids` (`:356-370`). Без `return_bots` fallback намеренно отсутствует, чтобы не занизить `known_bots`.
- `getChatMember` для initiator/target (`:372-397`): бот → в `known_bot_ids`, присутствующий человек → в `confirmed_ids`, отсутствующий (`left`/`kicked`) → discard. `_member_is_present` учитывает `creator/administrator/member` и `restricted+is_member` (`:150-161`).
- `confirmed_ids -= known_bot_ids` и удаление bot_id (`:405-407`).

### 2.4. Формулы

- `voter_upper_bound = max(0, eligible - known_bots)`, при `known_bots is None` — `eligible` (`:417-418`). Совпадает с §2.1 инв. 2/3.
- `unaccounted_people = max(0, eligible - confirmed_people - known_bots)` (`:419-421`), при неизвестном `known_bots` боты считаются 0 — это верхняя, а не заниженная оценка (безопасно).
- `identity_coverage = min(1.0, confirmed_people/max(1,eligible))`, 0.0 при неизвестном/нулевом основании (`:422-428`) — ровно формула §2.1 (стр. 196 контракта).
- `roster_quality` по порогам §2.1: unknown при `confirmed is None/0`, sparse при `confirmed < min(5, voter_upper_bound)`, partial при `>=` и `unaccounted>0`, complete при `unaccounted=0` (`_roster_quality`, `:235-246`). Порог 5 = `min_confirmed_people` serious (§2.1/§2.3).
- `confidence = 0.5*coverage_people + 0.3*coverage_activity + 0.2*coverage_votes`, `coverage_people = confirmed/eligible` (0 при неизвестном/нуле), клампится в [0,1] (`:544-561`). Совпадает с §2.1 инв. 5.
- Неизвестное → `None` + причина `unknown_reasons`: `member_count_unavailable`, `users_meta_unavailable`, `administrators_unavailable`, `member_check_unavailable`, `activity_history_unavailable`, `vote_history_unavailable`, `active_votes_unavailable`, `member_roster_partial/sparse`, `restrictions_unavailable` (`:317-597`).
- `restricted_members = None` + `restrictions_unavailable` (`:437-440`) — источника нет, 0 не выдумывается (§2.1 инв. 4).
- `regular_participants` из авто-стадии `relationship_stage ∈ {regular, veteran}` (`:67-68, 343-354`) — совпадает с существующим enum `services/user_relations.py` (`STAGE_VETERAN`, стадии stranger/acquaintance/regular/veteran).

### 2.5. Голосования

`ShopVoteStore.history_for_chat` (`services/shop_votes.py:773-796`) — `SELECT ... LEFT JOIN shop_vote_ballots ... GROUP BY v.vote_id`, `recorded` = число бюллетеней с непустым `option_ids`, `first_cast_at = MIN(b.updated_at)`. Профиль:
- `typical_turnout` только по завершённым состояниям `approved/rejected/executed/expired` и `recorded/intent.eligible_voters` (`:510-533`); если базы нет — `None` + `vote_turnout_basis_unknown`.
- `typical_first_vote_seconds` исключает `first_cast_at <= 0` (legacy) и `latency <= 0` (`:525-536`), как требует §2.1 инв. 6.
- `active_votes` — `open_for_scope(chat:<id>)` + `open_for_scope("global")` (`:621-627`), только незавершённые (`shop_votes.py:756-763`, states publishing/open/finalizing). `target_key` — `sha256(chat|scope|ref)` (`:201-204`), user_id в открытом виде не публикуется.

## 3. Хранилище / DDL / миграции

- `services/database.py` байт-идентичен базе: `git hash-object` = `git rev-parse 9c4caa67e:services/database.py` = `git rev-parse 07b14ebbd:services/database.py` = `afd16c5dbf6e4eee6033b45f0888783196693fe2`.
- В диффе нет миграций, `CREATE TABLE`, `ALTER`, изменения `SHOP_VOTES_SCHEMA_VERSION`.
- `history_for_chat` — единственный `SELECT`; `_read_activity` — `SELECT` (`:600-606`). Второго store/таблицы нет.

## 4. Инкрементальность и стоимость

- TTL-кэш `(chat, initiator, target)` с `now < cached_expiry` (`:291-311`); повторный вызов до TTL не строит. `_locks` сериализует конкурентные вызовы одного ключа и делает второй проверочный `cached` внутри lock (один build на ключ).
- TTL по умолчанию 300 с из `shop.votes.profile_cache_seconds` (`:49-50, 130-138`), как §2.1 инв. 6 и §2.7.
- Активность — диапазонный `SELECT` по `smart_messages(chat_id, timestamp)` за 30 дней (`:600-606`); индекс `idx_smart_messages_chat_ts ON smart_messages(chat_id, timestamp)` существует (`services/database.py:2488`), полного re-scan таблицы нет.
- `getChatAdministrators`/`get_chat_member_count` вызываются при построении профиля, не на каждый тик (проверено тестом TTL, см. §7).

## 5. Лексические эвристики / лимиты / скрытая деградация

- Регулярок/ключевых слов/фраз→инструмент нет. Используются только перечисления: `_PRESENT_STATUSES`, `_REGULAR_STAGES`, `_CLOSED_VOTE_STATES` — допустимые state-enum (§ «Семантика — модель, исполнение — код»).
- `PROFILE_WINDOW_DAYS = 30` — аналитическое окно агрегатов, а не ограничение действий; задокументировано в docstring. TTL — инженерный параметр кэша. Ограничений пользовательских возможностей, скрытого усечения, тихой деградации нет; неизвестные значения не подменяются нулём, причины фиксируются.

## 6. Объявленные неоднозначности (сверка с документом)

| Неоднозначность | Решение в кандидате | Оценка |
|---|---|---|
| `identity_coverage` 0.0 vs None | 0.0 при неизвестном/нулевом (`:422-428`) | Соответствует явной формуле §2.1 стр.196 «0 при неизвестном/нулевом»; консервативно, гейт его не читает. NB-01 |
| `coverage_activity`/`coverage_votes` | `active_30d/eligible` и `typical_turnout`, кламп [0,1] (`:548-557`) | Контракт задаёт только `coverage_people`; интерпретация детерминирована и консервативна. NB-05 |
| Пороги `data_quality` | complete ≥0.75 и roster complete, partial ≥0.5, иначе sparse/unknown (`:70-73, 249-257`) | Опирается на пример контракта `confidence=0.71 → partial`; ярлык информативный, решение принимает V2 по числам. NB-05 |
| `opens_at = created_at` | `:227-229` (v55 не хранит opens_at) | Честно задокументировано; влияет только на сортировку active_votes. |
| `first_cast_at = MIN(ballot.updated_at)` | `shop_votes.py:789` | Соответствует §2.1 инв.6; legacy 0 исключается. |
| `restricted_members = None` | `:437-440` | Источника нет; 0 не выдумывается. |
| `regular_participants` из auto-stage | `:67-68, 351-352` | Совпадает с существующим enum стадий. |

Искажения требований к кворуму нет: gate-поля (`eligible_voters`, `confirmed_people`, `voter_upper_bound`) считаются по каноническим формулам; `roster_quality`/`data_quality`/`identity_coverage` — информативные.

## 7. Самостоятельно выполненные прогоны

Окружение: `C:\Users\main\AppData\Local\Python\bin\python.exe` (`Python 3.12.0`), `pytest 9.1.1`.

### RED на базе `9c4caa67e`

С тем же `tests/test_shop_participation.py` (взят из кандидата, модуль продукта — базовый):

```
ERROR collecting tests/test_shop_participation.py
ImportError ... from services.shop_participation import ParticipationProfileService
1 error in 0.32s
```

Существующие 5 родственных сьютов на базе: `tests/test_shop_adaptive_votes.py tests/test_shop_vote_store.py tests/test_shop_vote_lifecycle.py tests/test_shop_moderation_intent.py tests/test_vote_simulation_acceptance.py` → **106 passed** за 13.11 s.

### GREEN на кандидате `07b14ebbd`

- Шесть затронутых сьютов (`test_shop_participation`, `test_shop_adaptive_votes`, `test_shop_vote_store`, `test_shop_vote_lifecycle`, `test_shop_moderation_intent`, `test_vote_simulation_acceptance`): **124 passed**, 2 warnings (отсутствует pytest-timeout плагин — окружение, не кандидат), 15.94 s. Разбивка: 18 + 19 + 6 + 37 + 19 + 25.
- `tests/test_shop_participation.py` отдельно: **18 passed**, 6.16 s.
- Дополнительно `test_shop_moderation_intake`, `test_shop_release_258297`, `test_shop_durable`, `test_shop_votes_handlers`: **106 passed**.
- Более широкий набор `tests/test_shop_*.py` + `test_vote_simulation_acceptance.py`: **787 passed, 31 failed**, 92.94 s.

## 8. Известные базовые падения (не связаны с кандидатом)

31 падение — в `tests/test_shop_personality_task_effects.py` и `tests/test_shop_task_delivery_state.py`. На базе `9c4caa67e` тот же набор из двух файлов даёт **идентичные 31 failed / 39 passed** (причина в тестах: `assert grant_id` → `None`). Файлы не импортируют `shop_participation`/`chat_population` и не связаны с изменёнными модулями. Не блокируют.

## 9. Independent adversarial probes (не входят в коммит)

Отдельный временный скрипт на реальном `DatabaseService`/`ShopVoteStore` и fake Bot API:

- P1: `administrators_unavailable` + цель-бот подтверждена через `getChatMember` → `known_bots=1`, `voter_upper_bound=9` (eligible 10), причина `administrators_unavailable` сохранена. Безопасная нижняя граница (NB-02).
- P2: цель со статусом `left`/`is_member=False` → `confirmed_people=0` (не подтверждена).
- P3: id текущего бота в `users_meta` исключён → `confirmed_people=0`, `regular_participants=0`.
- P4: `restricted` с `is_member=True` → учитывается как присутствующий (`confirmed_people=1`).

Все результаты соответствуют ожидаемой семантике.

## 10. Что осталось непроверенным

- Сервис пока не подключён к planner/валидатору (компонент 2 — отдельная задача). Реальные вызовы из планировщика, поведение V2-гейта на живых данных и фактическое использование `ChatParticipationProfile` в planner input в этом кандидате не проверялись и не входят в объём LP-VOTING-PROFILE-01.
- Живой Bot API не вызывался: модуль read-only и без потребителя; `return_bots=True` и семантика `getChatMemberCount` проверены контрактом/существующей линией, а здесь — fake Bot API, воспроизводящий реальное поведение `return_bots`. Живой Telegram-прогон для этого read-only модуля ничего дополнительного не доказывает.
- Отчёт не подтверждает line `release-2-58-307`; кандидат базируется на 308, что соответствует заданию.

## 11. Non-blocking замечания (стабильные ID)

- **NB-01** `identity_coverage` типизирован `float | None`, но при неизвестном/нулевом возвращает `0.0`, а не `None` (общий инв. 4 §2.1). Явная формула §2.1 предписывает 0, значение консервативно и не влияет на гейт.
- **NB-02** `known_bots` может быть выставлен из `getChatMember`-подтверждённого бота при недоступном `getChatAdministrators`; буквально контракт говорит `known_bots=None` при недоступном источнике. Верхняя граница остаётся корректной, причина фиксируется.
- **NB-03** Ключ кэша включает `(chat, initiator, target)`, поэтому TTL фактически «на ключ», а не строго «на чат»; разные цели в пределах TTL пересобирают admin/member_count. Один build на ключ и без пересборки на каждый тик соблюдено.
- **NB-04** `chat_population` не добавлен в `__all__` `services/shop_moderation_intent.py` (явный импорт работает).
- **NB-05** Пороги `data_quality` (0.75/0.5) не формализованы в контракте; обоснованы примером `0.71=partial` и не влияют на кворум.
- **NB-06** `regular_participants` определён через `relationship_stage ∈ {regular, veteran}`; контракт поле не раскрывает, но использует существующий enum.
- **NB-07** При недоступном vote store `votes_observed=0` и `active_votes=()` (поля по контракту не optional) с причиной в `unknown_reasons` — «нет голосов» и «источник недоступен» различаются только причиной.
- **NB-08** Тест legacy `first_cast_at=0` дополнительно отсекается guard `latency>0`, поэтому не изолирует только guard `first_cast_at>0`; контрактное поведение при этом покрыто.

## 12. Итог

Контракт §2.1 выполнен по полям, electorate, roster-данным, формулам и неизменяемости источника; второго хранилища/DDL/миграций нет; TTL и стоимость запросов в порядке; лексических эвристик и скрытых лимитов нет; RED→GREEN воспроизведены, существующее поведение `count_eligible_voters` не сломано. **APPROVED** с перечисленными non-blocking замечаниями.