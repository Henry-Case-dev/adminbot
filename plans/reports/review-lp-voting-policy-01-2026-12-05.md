# Независимое ревью LP-VOTING-POLICY-01

> **r2 (2026-12-05): APPROVED.** Кандидат `97f26f16` закрывает F1 и NB-1/NB-2/NB-4; NB-3/NB-5 зафиксированы; см. §9. Раздел r1 ниже — историческая запись вердикта NEEDS_FIXES.

- Дата: 2026-12-05
- Кандидат: `08e0a55f60b69e8bf75dd394f15a5108e97990de` (ветка `feat/lp-voting-policy-01`)
- База: `9c4caa67e` (2.58.308)
- Контракт: `plans/reports/adaptive-voting-contracts-2026-12-04.md` r5 @ `9e7884a60` (APPROVED @ `b9a7b6b0`); прочитан в основном checkout.
- Предмет: planner+validator `services/shop_vote_policy.py`, регистрация `shop.vote_policy` в prompt registry / `TEXT_TASKS`, seals/counts, тесты.
- Ревью-ветка: `review-lp-voting-policy-01` от кандидата; этот коммит содержит только отчёт.

## Вердикт: NEEDS_FIXES

Один блокер **F1**: ключевой числовой выбор модели (кворум) исключён из контура repair, поэтому отклонённый план не получает ни repair-попытки, ни разрешённый контрактом `class_defaults` для light/moderate. Остальное в объёме planner+validator соответствует контракту; объявленные пробелы (v60 storage, wiring, cache, UI) — вне этого кандидата и не блокируются, но должны быть закрыты следующими задачами до полного v60.

## 1. Фактический дифф

`git show --stat 08e0a55f6` — 9 файлов, `+2744 / -10`:

- `services/shop_vote_policy.py` (+1882) — новый модуль;
- `services/prompt_registry.py` (+24/-1) — блок `shop.vote_policy`, label/seal, `FACTORY_SET_SHA256_12`;
- `services/model_slots.py` (+6) — task `shop.vote_policy`;
- `docs/prompt-versioning-contract.md` (+6/-1) — счётчики аудита;
- `tests/test_shop_vote_policy.py` (+813) — 36 тестов;
- `tests/test_evol018_prompt_audit.py`, `tests/test_expression_isolation_followup.py`, `tests/test_model_routing_registry_coverage.py`, `tests/test_p0_prompts_core.py` — обновление ожиданий счётчиков/печати/call-site.

Продуктового wiring, DDL, миграций, notification/profile-кода в диффе нет — это заявленный объём.

## 2. Подтверждено независимым прогоном

### 2.1. Классификация последствий

`classify_consequence` (`services/shop_vote_policy.py:663-720`) — детерминированная функция `capability + effect`, без текста. Сверено с таблицей §2.3 контракта (строки 294-311):

- mute ≤ `light_mute_max_seconds` (300) → light; ≤ `moderate_mute_max_seconds` (3600) → moderate; больше → serious;
- `delete_message` → light; `delete_new_messages` → serious; `kick` → serious; `ban` с конечным сроком → serious; `ban` без срока → severe;
- `personality_change` с конечным сроком → serious; без срока → severe; `grant_required=True`;
- неизвестная capability / mute без длительности → `None` (`capability_not_executable`).

Границы mute читаются из owner-настроек `shop.votes.short_effect_seconds` / `shop.votes.moderate_effect_seconds` (`:611-618`, `_owner_mute_thresholds`), а не из промпта. Тест `test_consequence_uses_owner_settings_for_mute_bounds` (monkeypatch hot) проходит; `test_consequence_uses_owner_editable_mute_bounds` — границы из `ClassBounds`.

### 2.2. Кворум — точная целочисленная формула

`required_quorum` (`:724-738`): `max(floor, (eligible*share_ppm + 999_999)//1_000_000)`; float не используется; `None` для неизвестного электората при `share>0`.

Фактический прогон (`default_class_bounds()`):

| eligible | light | moderate | serious | severe |
|---|---|---|---|---|
| 50 | 2 | 3 | 5 | 7 |
| 5000 | 2 | 50 | 250 | 500 |
| 110 | 2 | 3 | 6 | 11 |
| 75 | 2 | 3 | 5 | 8 |
| None | 2 | None | None | None |

Тип возврата — всегда `int` (проверено `type(...)`), включая граничные 110/75: 5.5 % → 6, 7.5 % → 8. Совпадает с §2.3 (стр. 314-325) и §4.1 (стр. 602-620).

### 2.3. Валидатор V1–V15

`VotePolicyValidator.validate` (`:1179-1395`) и `_notification_issues` проверяют:

- **V1/V2**: quorum ≥ `required`; unknown eligible — light требует ровно floor (`quorum<floor` → `quorum_below_required`, `>floor` → `electorate_unverified`), moderate/serious/severe → `electorate_unverified`; `required > voter_upper_bound` → `quorum_unreachable`; roster-gate serious/severe только при `required ≤ voter_upper_bound` и по `min(min_confirmed_people, voter_upper_bound)` (`:1253-1287`).
- **V3/V4**: `threshold_invalid` (den≤0, num>den, неизвестное сравнение), `approval_weaker_than_class` (перекрёстное умножение; `at_least` с той же долей при классовом strict запрещён), `threshold_unsatisfiable` (strict `num==den`) — `:1335-1349`, `threshold_weaker_than_class` `:747-760`.
- **V5/V6**: poll ∈ [global MIN/MAX] и [class poll_min/poll_max]; `min_open ≥ class.min_open` и `≤ poll` (`:1319-1329`).
- **V7**: `early_completion=true` → `early_completion_unprovable`; `EARLY_COMPLETION_SUPPORTED=False` (`:94`, `:1331-1333`).
- **V8/V9**: validity обязателен для light/moderate и `urgency=high`; `>0` ⇒ `≥ poll`; serious/severe `validity=0` допустим (`:1351-1359`).
- **V10**: классовый минимум уведомлений, `broad_chat` требует `allow_mass_mentions`, pin — `allow_pin`, reminder — `reminder_allowed` и длительности; serious/severe fail-closed, moderate — non-blocking fallback (`:1125-1175`).
- **V11/V12**: `target_not_in_chat`, `bot_rights_missing` по capability-правам, `capability_not_executable`, `effect_mismatch` (capability/duration/target_user_id), конфликты active_votes/active_services, `already_restricted` (`:1252-1379`).
- **V13/V14/V15**: rationale, start_time, decision_mode/small-chat, `already_restricted` (`:1361-1376`, `:1103-1122`).

Классовые границы берутся из `policy_bounds`/`class_bounds` серверного входа либо из owner-настройки `shop.votes.class_bounds` (`resolve_class_bounds` `:621-648`), не из model output. Модель не может подменить класс: `server_consequence.class` только сверяется (`_class_for_action` `:962-986`), расхождение → `effect_mismatch`. Невалидные owner-границы (floor<2, share вне 0..1e6, den≤0, poll вне native, early=true) → `PolicyBoundsError` → `policy_bounds_invalid` (fail-closed); проверено входом с `floor=1`.

Независимые пробы: light unknown eligible quorum=2 → ok; quorum=3 → `electorate_unverified`; serious confirmed=4 → `electorate_unverified`, confirmed=5 → ok; target_user_id 5005 vs resolved 5006 → `effect_mismatch`; `policy_bounds` с `floor=1` → `policy_bounds_invalid`.

### 2.4. Планировщик, repair, fallback

- Вход: `_messages` (`:1610-1616`) сериализует `plan_input`; `_target_facts`/`_effect_mismatch` читают только типизированные поля. Цены/заказа/валюты/chat_id в самом модуле нет; `user_id` читается только как `target.user_id` для сверки эффекта (см. NB-2).
- Выход: `parse_vote_plan` (`:787-851`) строгий: неизвестные поля игнорируются, отсутствие/неверный тип обязательного → `planner_invalid`; `bool`/`float` не принимаются как `int` (проверено тестом `test_plan_rejects_floats_and_bools_for_integers` и пробой).
- Repair: `_plan_call_budget()` = `max(2, L1_MAX_CALLS_PER_LEG)` = 3 (`direct_l1.py:1325`), вызов существующего `build_repair_messages` (`services/direct_l1.py:1138`); идентичная ошибка останавливает цикл (`:1721-1731`). Repair реально работает для `poll_too_short` (проба: `attempts=2, calls=2, repaired=True`) и для `threshold_invalid`.
- Fallback: `class_defaults` для light/moderate; для serious/severe при **invalid** выходе — `refuse` (`:1775-1800`); при **unavailable** модели `class_defaults` разрешён для всех классов (проба: serious timeout → ok, quorum 5). Fallback сам проходит валидатор; serious с `confirmed=4` → `electorate_unverified` (fail-closed).

**Блокер F1** — см. §4: `quorum_below_required` не входит в repair и не доходит до fallback.

### 2.5. Печати и счётчики

Независимый прогон `services.prompt_registry`:

- `sha12(policy.SYSTEM_PROMPT)` = `0a1ea8cff5af`; `FACTORY_REVISION_SEALS['shop.vote_policy']` = `('shop-vote-policy-01', '0a1ea8cff5af')`; label `shop-vote-policy-01`;
- `factory_set_fingerprint()` = `fea0d773b465` = `FACTORY_SET_SHA256_12`; `seal_integrity()` = `{}`;
- `pr.block('shop.vote_policy')` присутствует; `code_source='services.shop_vote_policy.SYSTEM_PROMPT'`, `consumers=('shop_vote_policy.py:plan_vote_policy',)`, `speech=False`, `migration='factory'`.

`test_policy_prompt_block_is_registered_and_sealed` и `test_grep_audit_counts_are_stable` (371/87/85, allowlist 2, outside 0) проходят; обновление ожиданий — без ослабления (вторая проверка `pin == factory_set_fingerprint()` сохранена).

### 2.6. Схема `vote_plan/v1` (интеграционный шов)

`VotePlan.as_dict()` (`:315-331`) содержит ровно ключи контракта §2.2 (стр. 264-283): `schema, urgency, impact, reversibility, poll_duration_seconds, quorum, approval_threshold{numerator,denominator,comparison}, minimum_open_seconds, early_completion, notification_strategy, pin_important, reminder_strategy, proposal_validity_seconds, rationale`. Независимая проба: набор ключей совпал полностью (`P4 match True`). Значения enum совпадают с §2.2/§2.6. Поля профиля, которые читает валидатор (`eligible_voters`, `confirmed_people`, `known_bots`, `voter_upper_bound`, `participant_count`), присутствуют в доставленном LP-VOTING-PROFILE-01 (отчёт `review-lp-voting-profile-01-2026-12-05.md`, §2.1/§2.4).

Оговорка по интеграции: LP-VOTING-NOTIFY-01 собирается в отдельном worktree (`26fb8ae83`, clean); его `services/shop_vote_notify.py::NotificationPolicy.from_mapping` читает `minimum`/`strategy` и `severity`/`class`, но **не** читает `pin_important`/`reminder_strategy`. Это не дефект схемы `vote_plan/v1` (она контрактна), но assembler/NOTIFY должны согласовать перенос этих двух полей в `policy.notification`; иначе выбор модели по pin/reminder будет потерян. См. NB-5.

## 3. Тесты: RED → GREEN и честность

- **RED на базе `9c4caa67e`**: `tests/test_shop_vote_policy.py` (файл кандидата, код базы) → `ERROR ... ImportError: cannot import name 'shop_vote_policy' from 'services'`. Воспроизведено.
- **GREEN на кандидате**: `pytest tests/test_shop_vote_policy.py -q` → **36 passed in 4.48s**.
- **Заявленные 166**: в точности как отдельный набор не воспроизведены. Более широкий релевантный набор из 11 файлов (policy, 6 vote-сьютов, 4 затронутых prompt/registry-теста) собрал 169 тестов: **167 passed, 2 failed**; оба падения — `test_model_routing_registry_coverage.py`, вызваны BOM в `services/image_credits.py` (`SyntaxError: U+FEFF`), файл не менялся кандидатом. Те же 2 падения воспроизведены на базе.
- **Более широкий prompt-набор** (10 файлов, ссылающихся на fingerprint): кандидат **189 passed, 9 failed**; база — **189 passed, 9 failed**, имена падений идентичны (asap_fc_voice01 ×6, samples_fewshot ×2, soul1_registry ×1). Новых падений кандидат не добавил.
- Тесты не подогнаны: `test_size_aware_quorum_examples_50_and_5000` проверяет точные значения 50/5000/110/75; `test_unknown_electorate_follows_class_rule`, `test_roster_completeness_gate_for_serious_and_severe`, `test_notification_rules`, `test_conflicts_are_structured_not_lexical` вызывают реальные валидаторы; planner-тесты используют FakeLLM и проверяют `attempts`/`calls`. Тест `test_quorum_below_required_rejected` (`tests/test_shop_vote_policy.py:338`) проверяет только валидатор, не planner — поэтому F1 тестами не покрыт.

## 4. Блокер F1 — кворум исключён из repair

**Ожидаемо (контракт §2.2, строки 286-291):** «при отклонении planner получает `issue.code`+`constraint` и до двух repair-попыток… невалидный выход после repair: light/moderate — `class_defaults`; serious/severe — не публиковать». Кворум — числовой выбор модели (`SYSTEM_PROMPT`: «Кворум считай по `roster.eligible_voters`»), поэтому его отклонение — именно тот случай, для которого предусмотрен repair.

**Фактически:** `REASON_QUORUM_BELOW_REQUIRED` отсутствует в `_REPAIRABLE_ISSUES` (`services/shop_vote_policy.py:131-149`). `plan()` при любом non-repairable issue делает немедленный возврат (`:1732-1738`), не вызывая `build_repair_messages` и не вызывая `_fallback`.

Независимые пробы (FakeLLM, первый ответ — валидный JSON с заниженным quorum, второй — корректный):

```
LIGHT quorum=1 then valid:    ok=False attempts=1 calls=1 fallback=False reason=quorum_below_required
MODERATE quorum=1 then valid: ok=False attempts=1 calls=1 fallback=False reason=quorum_below_required
SERIOUS weak repeated:        ok=False reason=quorum_below_required attempts=1
```

Контроль (repairable issue) подтверждает, что контур repair работает:

```
LIGHT poll=10 then valid: ok=True attempts=2 calls=2 repaired=True
```

**Влияние:** центральное адаптивное значение (кворум) не может быть исправлено моделью; одна арифметическая ошибка (например, 5 % от 50 посчитаны как 2 или 3 вместо 5) роняет всё голосование, а для light/moderate не срабатывает разрешённый `class_defaults`. Это противоречит §2.2 и пункту приёмки «repair через существующий контур; fallback class_defaults только для light/moderate».

**Ожидаемое исправление:** добавить `REASON_QUORUM_BELOW_REQUIRED` в `_REPAIRABLE_ISSUES` (это выбор модели, в отличие от серверных `quorum_unreachable`/`electorate_unverified`, которые остаются non-repairable); добавить planner-тесты: light/moderate — repair до валидного или `class_defaults` после исчерпания; serious — отказ после repair.

## 5. Non-blocking находки

- **NB-1 (V10/V11, права бота).** Валидатор не читает `action.bot_rights.can_pin_messages`/`can_send_polls`: план с `pin_important=true` и `can_pin_messages=false` проходит (`ok=True`), как и `can_send_polls=false`. `_rights_missing` (`:1028-1039`) проверяет только capability-права (`can_restrict_members`/`can_delete_messages`/`managed_action_gate`). Контракт V10 «pin требует права» и V11 «права бота» буквально опираются на эти поля §2.2. Существующий lifecycle ловит сбой `send_poll` (`services/shop_vote_lifecycle.py:473-486`, → `publish_failed`), pin опционален, поэтому это не блокер; но если V10/V11 должны проверяться pre-publish, это нужно закрыть в policy-валидаторе или явно в NOTIFY/LIFECYCLE.
- **NB-2 (вход planner).** `_messages` отправляет `plan_input` целиком; `_target_facts`/`_effect_mismatch` читают `target.user_id`. §2.2 запрещает `user_id`/цену/заказ/`chat_id` во входе. В тестовом фикстуре и в самом модуле их нет, но модуль не проверяет отсутствие: assembler обязан строить вход строго по §2.2. Если `target.user_id` понадобится для сверки effect, его нельзя класть в JSON, уходящий модели — передавать отдельным `resolved_effect` (он уже отдельный параметр).
- **NB-3 (`resolve_class_bounds(bounds=...)`).** При явном override (`:631-634`) не применяются `_owner_mute_thresholds()`; override-снимок должен сам содержать корректные mute-границы. Production-путь без override читает hot-настройки. Не блокер, но важно для будущего assembler-снимка.
- **NB-4 (moderate fallback strategy).** `class_defaults` для moderate всегда ставит `recently_active` (`:1439`), даже если `NotificationSettings.recently_active_available=False`; валидатор это принимает как non-blocking preference. NOTIFY должен сам сделать fallback `known_members`/`none` + `coverage_partial` (§2.6). Не блокер в объёме policy-level.
- **NB-5 (интеграция NOTIFY).** `vote_plan/v1` контрактен (§2.6 выше), но `NotificationPolicy.from_mapping` в worktree NOTIFY (`26fb8ae83`) читает `minimum`/`strategy` и `severity`/`class`, не читая `pin_important`/`reminder_strategy`. Assembler должен перенести `VotePlan.notification_strategy`→`strategy`/`minimum`, добавить серверный `severity`/`class`, и согласовать pin/reminder; иначе два поля политики будут проигнорированы. Это риск эпика, не дефект данного кандидата.
- **NB-6 (`_hot_bool`).** Небольшой список `1/true/on/yes` — парсер типизированных настроек, не пользовательского текста; §3 не нарушает.

## 6. Объявленные пробелы — оценка

Все перечисленные Orchestrator'ом пробелы подтверждены и **не блокируют** этот кандидат, поскольку §1/§9.1 контракта выносит storage/lifecycle/notify/profile в отдельные owner-задачи, а предмет LP-VOTING-POLICY-01 здесь — planner+validator:

- нет policy-cache TTL (§2.2) — отдельный слой/задача;
- нет регистрации настроек в каталоге/UI (§2.7) — отдельная задача; модуль читает hot-ключи;
- нет v60 storage/DDL/triggers/`policy_id`/`load_verified_policy` (§2.5/§5) — отдельный owner; без него кандидат **не является** полным v60 и не должен деплоиться как таковой;
- нет wiring в intake/lifecycle (§2.2/§5.5) — отдельная задача; реальные вызовы planner/validator не проверены;
- `owner_direct` доверяет серверному `initiator_is_owner` (§2.3) — в объёме policy-модуля; проверка `creator` остаётся за lifecycle;
- уведомления только policy-level — доставка/outbox за NOTIFY-01;
- conflict mode один (`active_votes`/`active_services`) — соответствует §2.4 V12;
- базовые падения: в 11-файловом наборе 2 (BOM `image_credits.py`), в широком prompt-наборе 9; все идентичны на базе и не связаны с кандидатом.

## 7. Что осталось непроверенным

- Живой Bot API/Telegram, реальная LLM-генерация, реальный `poll_answer`/tally/lifecycle, NOTIFY-доставка и UI — не входят в этот кандидат и не проверялись; модуль ни к чему не подключён.
- v60 storage/DDL/triggers, `policy_id`/hash/quote-freeze, rollback/drain — не реализованы в кандидате; проверять нечего.
- Профиль участия и NOTIFY — отдельные ветки; проверена совместимость по контракту/полям, не end-to-end.
- `test_model_routing_registry_coverage` не доходит до проверки нового call-site из-за pre-existing BOM-падения; AST-проверка `_call_policy_model` в этом окружении не выполнена (функция и строка существуют, `test_every_task_has_a_runtime_consumer_and_vice_versa` проходит).

## 8. Итог

Planner+validator в основном точно реализуют §2.2–§2.4, §4.1–§4.2: классы, целочисленный size-aware кворум, electorate/roster-гейты, V1–V15, disabled early completion, безопасные fallback'и, печати и счётчики. **Блокер один:** `quorum_below_required` не проходит repair и не даёт light/moderate `class_defaults`, что прямо расходится с контрактом §2.2 и заявленным поведением планировщика. После исправления F1 и добавления planner-теста кандидат может быть повторно рассмотрен; текущий вердикт — **NEEDS_FIXES**.

## 9. r2 (2026-12-05) — повторное ревью кандидата `97f26f16`

- Кандидат: `97f26f163afcf846193b796993397917b9663a68` (родитель `08e0a55f6`, база `9c4caa67e`).
- Дифф r2: 2 файла, `+214/-16` (`services/shop_vote_policy.py`, `tests/test_shop_vote_policy.py`). Печати/реестр/счётчики не менялись.
- **Вердикт r2: APPROVED** (только non-blocking; блокеров нет).

### 9.1. F1 закрыт по существу

`REASON_QUORUM_BELOW_REQUIRED` добавлен в `_REPAIRABLE_ISSUES` (`services/shop_vote_policy.py:131-153`); constraint теперь точный: `required=<N> proposed=<M>` (`:1268-1281`). Повторная проба на реальном planner с FakeLLM:

```
A repair-success (bad quorum=1 -> good):
  light   ok=True attempts=2 repaired=True quorum=2 required=2 proposed=1 in repair=True
  moderate ok=True attempts=2 repaired=True quorum=3 required=3 proposed=1 in repair=True
  serious  ok=True attempts=2 repaired=True quorum=5 required=5 proposed=1 in repair=True
  severe   ok=True attempts=2 repaired=True quorum=7 required=7 proposed=1 in repair=True

B repeated identical weak:
  light   ok=True  attempts=2 fallback=True  no_progress=True quorum=2
  moderate ok=True attempts=2 fallback=True  no_progress=True quorum=3
  serious  ok=False attempts=2 fallback=False no_progress=True plan=None
  severe   ok=False attempts=2 fallback=False no_progress=True plan=None

C two different repairable failures, then weak:
  light   ok=True  attempts=3 calls=3 fallback=True  quorum=2
  moderate ok=True attempts=3 calls=3 fallback=True  quorum=3
  serious  ok=False attempts=3 calls=3 fallback=False plan=None
  severe   ok=False attempts=3 calls=3 fallback=False plan=None
```

Итог: exact constraint доходит до модели; до двух repair-попыток в существующем `direct_l1.build_repair_messages`/`L1_MAX_CALLS_PER_LEG=3`; identical-error stop сохранён; после repair light/moderate получают `class_defaults`, serious/severe отказывают. Новых циклов/бюджетов нет.

### 9.2. Обхода нет: кворум и лимиты

- `parse_vote_plan` по-прежнему отвергает `float`/`bool` (`planner_invalid`); проба: `quorum=1.0` и `quorum=True` → `planner_invalid`.
- Проверки `plan.quorum < required` и `plan.quorum > voter_upper_bound` не изменены; `required_quorum` — `int` для всех классов; `EARLY_COMPLETION_SUPPORTED=False`; `_plan_call_budget()=3`.
- Новых продуктовых лимитов/квот не добавлено; `_MODEL_FORBIDDEN_KEYS` — фильтр полей, не лимит.

### 9.3. NB-1…NB-5

- **NB-1 (права) — закрыт.** Добавлены проверки `can_send_polls` для `decision_mode='poll'` и `can_pin_messages` при `pin_important=true` (`:1389-1393`). Пробы: poll без `can_send_polls` → `bot_rights_missing`; microgroup/owner_direct без `can_send_polls` → ok (опроса нет); pin=true без `can_pin_messages` → `pin_not_permitted`; pin=false → ok. Тест `test_pin_and_send_poll_rights_are_enforced` зелёный.
- **NB-2 (вход модели) — закрыт.** `_model_input` рекурсивно удаляет `user_id/chat_id/buyer_user_id/order_id/grant_id/quote_id/quote_revision/price/amount/currency` только из копии для промпта (`:1639-1664`); серверная валидация продолжает использовать полный snapshot. Проба: в промпте нет `5005/424242/order-secret/987654`, `capability` остаётся; при этом `resolved_effect.target_user_id=5006` против `target.user_id=5005` → `effect_mismatch`, т.е. серверная сверка не сломана. Тест `test_planner_prompt_strips_user_and_order_fields` зелёный. Остаётся ответственность assembler: строить §2.2-вход и передавать `target_key` opaque.
- **NB-3 (bounds snapshot) — зафиксирован.** Комментарий в `resolve_class_bounds` (`:640-641`) явно говорит, что явный snapshot доверяется как есть и должен содержать owner mute-границы; production-путь без override читает hot-настройки. Поведение не менялось — это корректная фиксация ответственности assembler.
- **NB-4 (moderate fallback) — закрыт.** `_default_notification_strategy` (`:1441-1455`) для moderate при `recently_active_available=False` выбирает `known_members`, иначе `none`; severe/broad fallback сохранён. Тест `test_moderate_class_defaults_use_fallback_strategy` зелёный.
- **NB-5 (NOTIFY) — зафиксирован.** Комментарий в `VotePlan` (`:304-309`) требует от assembler перенести `notification_strategy`+`pin_important`+`reminder_strategy` в notification policy. Это документирует ответственность, но **не** доказывает end-to-end: текущий `NotificationPolicy.from_mapping` в ветке NOTIFY (`26fb8ae83`) читает `minimum`/`strategy` и `severity`/`class`, но не `pin_important`/`reminder_strategy`; assembler/NOTIFY должны согласовать это до живой приёмки. Non-blocking для данного кандидата.
- **NB-6** — без изменений: `_hot_bool` парсит типизированные настройки, не пользовательский текст.

### 9.4. Печати и совместимость схемы

Независимый прогон: `sha12(SYSTEM_PROMPT)=0a1ea8cff5af`, `FACTORY_REVISION_SEALS=('shop-vote-policy-01','0a1ea8cff5af')`, `factory_set_fingerprint()=fea0d773b465 = FACTORY_SET_SHA256_12`, `seal_integrity()={}` — не изменились и честны. `VotePlan.as_dict()` по-прежнему содержит ровно 14 ключей §2.2; `vote_plan/v1` не менялся, совместимость с PROFILE-01 (те же поля `eligible_voters`/`confirmed_people`/`known_bots`/`voter_upper_bound`/`participant_count`) и NOTIFY-01 по схеме не сломана. Схема-проверка: `vote_plan_keys_match True`.

### 9.5. Тесты r2

- **RED на `08e0a55f6`** (новый `tests/test_shop_vote_policy.py`, старый код): **6 failed / 36 passed**; падают именно новые: `test_pin_and_send_poll_rights_are_enforced`, `test_moderate_class_defaults_use_fallback_strategy`, `test_planner_repairs_under_quorum_and_passes_exact_constraint`, `test_planner_under_quorum_falls_back_or_refuses_after_identical_stop`, `test_planner_uses_two_repairs_before_fallback`, `test_planner_prompt_strips_user_and_order_fields`.
- **GREEN на `97f26f16`**: `pytest tests/test_shop_vote_policy.py -q` → **42 passed**; 6 новых — **6 passed**.
- **Заявленные 172**: точный список 172 не воспроизведён; прогон более широкого релевантного набора (11 файлов, 175 собранных) → **173 passed / 2 failed**; оба падения — pre-existing BOM `services/image_credits.py` в `test_model_routing_registry_coverage`, идентичны на базе. Новых падений нет; 172 — подмножество этого набора.
- Тесты не подогнаны: новые planner-тесты используют реальный `VotePolicyPlanner`/FakeLLM и проверяют `attempts`/`calls`/`fallback`/`no_progress`, а constraint проверяется в фактическом repair-сообщении; rights/sanitizer-тесты вызывают реальный валидатор/planner.

### 9.6. Остаточные non-blocking и непроверенное

- Объявленные ранее пробелы остаются вне объёма: v60 storage/DDL/`policy_id`/quote-freeze, intake/lifecycle wiring, policy cache, регистрация настроек в UI; живой Telegram/LLM/NOTIFY/PROFILE end-to-end не проверялись. AST-проверка нового call-site в `test_model_routing_registry_coverage` по-прежнему не доходит из-за pre-existing BOM.
- NB-5: NOTIFY должен реально читать `pin_important`/`reminder_strategy` (или assembler должен отобразить их в те поля, которые NOTIFY читает); это отдельная задача.

### 9.7. Вердикт r2

F1 закрыт по существу, NB-1/NB-2/NB-4 закрыты, NB-3/NB-5 корректно зафиксированы, печати/схема не изменились, новых лимитов и обходов нет, RED/GREEN воспроизведены. **APPROVED** (non-blocking: NB-5 end-to-end, объявленные пробелы, pre-existing BOM-падения).
