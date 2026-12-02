# UR-C-SCHED — Architect preflight

Дата: 2026-11-29. Роль: Architect. Проверка выполнена read-only по exact
candidate `46ed79a10f2da499af55a4d66d27fa9cf7834220`; production reference:
`9923cc41c1b5dc6508400ead94d4fbdec85640a9`. Product code, tests, queue,
checkpoint и чужие worktrees не изменялись.

## Verdict

**ARCHITECT_NOT_NEEDED — нового material architecture decision не требуется.**

Срез должен переиспользовать уже замороженный контракт unified-reply §4
(Per-chat planning) и существующий механизм `services/slot_claims.py` v42.
В exact candidate уже есть один общий тикер на каждый тип расписания, общий
атомарный claim-механизм и ChatClock как единственный resolver. Введение ещё
одного scheduler, resolver, ключа или схемы было бы нарушением контракта.
Следовательно, Architect не назначает альтернативный дизайн; Builder может
делать только точечные исправления в заявленном write scope, если targeted
тест exact-base докажет residual defect.

## Проверенная база и существующие границы

- `summary_scheduler.py`: один `AsyncIOScheduler`, interval 60 s,
  `max_instances=1`, `coalesce=True`; на каждом тике для каждого group-chat
  вызывается `claim_slot_if_due(kind="summary", slot_seq=((0,0),(6,0),
  (12,0),(18,0)))`, затем генерация. Личные чаты (`chat_id > 0`) не имеют
  periodic summary; ручной `/summary` остаётся отдельным явным вызовом.
- `goodmorning_scheduler.py`: один такой же тикер для всех targets; час
  берётся из `GOODMORNING_TIME`, а timezone — только через `ChatClock` внутри
  общего claim path. `GOODMORNING_TZ` не читается scheduler'ом и не является
  отдельным runtime source.
- `slot_claims.py`: уникальность — `(kind, chat_id, local_date,
  local_slot)`, `INSERT OR IGNORE` на отдельном SQLite connection. `fired=1`
  запускает ровно одного победителя; просроченный слот записывается один раз
  как `fired=0`, `reason_code="missed_slot_expired"`. `slot_utc_instant` и
  `config_version` диагностические/пересчётные поля, не часть uniqueness.
- DST rule уже конкретизирована в `slot_instant_for`: spring gap сдвигается
  к первому валидному instant того же local day; fall fold использует раннее
  появление (`fold=0`). Claim остаётся по local date + label, поэтому второй
  instant fold не создаёт повтор.
- смена timezone не переписывает уже fired claim. Для ранее записанного
  `fired=0` разрешён ограниченный CAS-пересчёт при отличии instant; будущий
  слот получает новую instant/config version, прошедшее не публикуется снова.
- coalescing достигается не перебором истории, а выбором только latest slot и
  bounded due window (120 s). После downtime старые слоты не запускаются
  пачкой; один актуальный слот может быть fire только внутри окна, иначе
  честный `missed_slot_expired`.
- `summary_generator.py` уже импортирует единый `summary_effective_enabled`
  из scheduler и прикрепляет ChatClock answer snapshot. Manual summary
  поэтому использует timezone чата, а не отдельный global scheduler timezone.
- `chat_params.py` остаётся владельцем per-chat overrides и optimistic
  profile semantics; изменение timezone инвалидирует существующий источник
  ChatClock. `summary_generator.py` не должен становиться resolver'ом.

Примечание: `slot_claims.py` и database migration уже существуют в baseline,
но **не входят** в разрешённый write scope. В этом preflight запрещены DDL,
schema/migration edits, flags, UI, media, второй resolver и второй scheduler.

## Implementation-ready contract

1. Для каждого `(kind, chat_id, local_date, local_slot)` возможен максимум
   один durable claim и максимум один `generate_and_send`/relay attempt с
   `action="fire"`, включая конкурентные процессы и restart.
2. `kind` различает только Summary и Goodmorning; они используют один claim
   primitive, но не делят ключи друг с другом.
3. `local_date` и `local_slot` — значения календаря в effective ChatClock
   timezone на момент расчёта. UTC instant хранится/передаётся только как
   derived due value; UTC-date не может быть ключом локального слота.
4. Gap/fold детерминированы: gap → первый валидный instant тех же локальных
   суток; fold → раннее появление; повторный тик на позднем fold не fire.
5. Timezone update влияет только на будущие слоты. `fired=1` immutable;
   допустимый CAS касается лишь ранее `fired=0` и только при изменении
   derived instant.
6. Никакого catch-up burst: после простоя обрабатывается максимум текущий
   latest slot, и только в due window; expired slot получает один skip-код.
7. Manual `/summary` и Goodmorning используют effective chat timezone через
   ChatClock; `limits.summary_timezone` остаётся только legacy layer цепочки,
   `GOODMORNING_TZ` — read-only legacy compatibility, не новый setting.
8. Один process scheduler per service type is the existing runtime boundary;
   не добавлять job, worker, cron или resolver.

## Ownership, failures and compatibility

- ChatClock owns timezone resolution and local-wall-clock conversion.
- `slot_claims` owns atomic persistence/dedup; scheduler owns eligibility and
  invokes the side effect only after `fire`.
- A claim-store failure follows the existing explicit degraded path (warning
  plus process-local dedup); it must not be presented as durable exactly-once.
  No silent schema creation or migration may be added to this slice.
- Generator/relay exceptions must not release a second claim or cause a
  retry that bypasses the key. Existing run/ledger recovery remains the
  delivery owner; scheduler changes must not alter it.
- Preserve public scheduler constructors, `send_time`, manual generator
  signature, existing gates, target semantics, UTC epoch storage, and
  read-only legacy compatibility. Rollback is code-only to production
  `9923cc41c1b5dc6508400ead94d4fbdec85640a9`; no data/schema rollback is
  required or permitted here.

## Builder test plan and risks

Run on an isolated checkout pinned to exact candidate before changing code;
do not use the dirty planning checkout as product baseline.

Required focused tests in `tests/test_ur_per_chat_schedule.py` (and adjacent
existing slot/scheduler tests as read-only oracles):

- two chats, same UTC instant, different IANA zones → distinct local due
  slots and correct Summary/Goodmorning decisions;
- two concurrent claim attempts for one `(kind, chat, date, slot)` → one
  `fire`, one quiet/busy, no duplicate side effect;
- Berlin spring gap and fall fold, plus Kathmandu/Auckland or another
  non-whole-hour/date-boundary zone;
- restart/repeated ticks and downtime beyond due window → no historical burst,
  exactly one `missed_slot_expired` marker where applicable;
- timezone change before a future slot versus after a fired slot → future
  calculation changes, fired slot does not replay;
- manual Summary payload/call uses chat timezone; Goodmorning has no
  `GOODMORNING_TZ` runtime dependency; no second scheduler is instantiated;
- existing per-chat enable/gate and DM exclusion remain unchanged.

Static/contract checks: no DDL/schema/flags/UI/media diff, no second timezone
resolver, one scheduler job per service, `git diff --check`, `py_compile`,
and targeted pytest. Mutation risks for Reviewer: replacing the composite key
with UTC instant/config version, changing `fold=0`, iterating all overdue
dates, moving claim after generation, or making manual Summary read the global
legacy timezone.

## Exact handoff

Builder: start from `46ed79a10f2da499af55a4d66d27fa9cf7834220`, preserve the
contracts above and the exact write scope:

```text
services/summary_scheduler.py
services/goodmorning_scheduler.py
services/chat_params.py
services/summary_generator.py
tests/test_ur_per_chat_schedule.py
```

Do not edit `services/slot_claims.py`, database/schema/migrations, flags, UI,
media, or any UR-SRC-DATE/parallel writer surface. If implementation requires
changing the claim schema, adding a resolver/scheduler, or changing the
frozen gap/fold/coalescing semantics, stop and report back to Architect rather
than widening scope. This is a handoff only: no Builder assignment, review or
delivery is claimed by this artifact.

## Artifact identity

Artifact: `plans/features/unified-reply/evidence/ur-c-sched/preflight-2026-11-29.md`

Verdict: **ARCHITECT_NOT_NEEDED**; approved §4/`slot_claims` reuse.
