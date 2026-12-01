# UNIFIED-REPLY — residual evidence closure (2026-12-02)

Feature: `unified-reply`. Base: `24d7c2439` (production 2.58.290).
Этот прогон — evidence/map-only: product code, prompts, settings, schema, media и `web/app.js`
не менялись. Локальный коммит поверх `24d7c2439`; push/deploy не выполнялись.

## Что проверено сначала (факты против старых заметок)

- `UR-C-SCHED` доставлен: exact evidence-only candidate `c451e0f93` (parent `46ed79a10`),
  review artifact SHA256 `256592C9…`, delivery `PROOF_COMPLETE` — зафиксировано в
  `plans/workflow_state.md` и `plans/progress_scope.json` (read-only, не правились).
  Product/test-файлы UR-C-SCHED уже в 2.58.290: `tests/test_ur_c_sched.py`,
  `tests/test_ur_per_chat_schedule.py`, `services/slot_claims.py`.
- `UR-C-CLOCK` residual baseline `46ed79a10` — docs-only evidence, product baseline не менял.
- Старая причина «fixture диалог.txt отсутствует» неверна для 2.58.290:
  `tests/fixtures/unified_reply/historical_dialog_2026_11_04.json` (23 сообщения + 1 ответ бота)
  и `tests/test_ur_17_historical_dialog.py` существуют.

## Прогоны (exact, на 24d7c2439)

```text
python -m pytest -q tests/test_ur_17_historical_dialog.py
8 passed in 3.59s

python -m pytest -q tests/test_ur_acceptance_trace.py
7 passed in 15.91s

python -m pytest -q tests/test_ur_17_historical_dialog.py tests/test_ur_acceptance_trace.py
15 passed in 19.08s

python -m pytest -q tests/test_ur_c_clock.py
40 passed in 9.02s

python -m pytest -q tests/test_ur_c_sched.py
15 passed in 5.69s

python -m pytest -q tests/test_ur_per_chat_schedule.py
7 passed, 1 warning in 6.08s

python -m pytest -q tests/test_ur_c_sched.py tests/test_ur_per_chat_schedule.py
22 passed, 1 warning in 8.79s

python -m pytest -q tests/test_ur_c_clock.py tests/test_ur26_other_routes_payloads.py
58 passed in 9.97s
```

Warning — существующее pytest-предупреждение `StarletteDeprecationWarning` (httpx/starlette
testclient), не связано с изменением.

## Строки карты: что сдвинуто

`plans/features/unified-reply/requirements-map.json` (структурно, по `req_id`):

| req_id | было → стало | evidence |
|---|---|---|
| `UR-17` | PENDING → VERIFIED (accepted-with-limitation) | `tests/test_ur_17_historical_dialog.py` (provenance, chronological series, threads exactly once), 8 passed |
| `UR-17.3` | PENDING → VERIFIED (accepted-with-limitation) | `tests/test_ur_17_historical_dialog.py` (reply-edges → real target author, no self-reply) + `tests/test_ur_d_writer.py::TestDeliveryBoundary` |
| `UR-17.5` | PENDING → VERIFIED | `tests/test_ur_c_clock.py::TestHistoryIsNotClock::test_past_four_am_phrase_does_not_become_current_time` |
| `UR-17.6` | PENDING → VERIFIED (accepted-with-limitation) | `tests/test_ur_17_historical_dialog.py::test_refrain_is_not_claimed_where_it_is_unobservable`; межходовый рефрен остаётся live |
| `UR-ACC-E5` | PENDING → VERIFIED | `tests/test_ur_c_sched.py` (per-chat 00/06/12/18, DST, dedup) + `tests/test_ur_per_chat_schedule.py` (manual summary / next_run) |
| `UR-ACC-E6` | PENDING → VERIFIED | `tests/test_ur_c_sched.py::TestGoodmorningPerChat` |
| `UR-28.4` | PENDING → VERIFIED | `tests/test_ur_per_chat_schedule.py` (manual /summary, next_run, no second tz) + `tests/test_ur_c_sched.py::TestNextDue` |

Причины исправлены без закрытия (статус PENDING сохранён):

| req_id | что исправлено |
|---|---|
| `UR-17.1` | fixture существует; детерминированная серия доказана, факты/инструменты/самоповторы — live/preprod |
| `UR-17.9` | fixture не фиксирует конкретную шутку/мат; сценарные маркеры проверяются и объявляются непокрытыми |
| `UR-30.5` | снята ложная причина «per-chat слоты не реализованы»; остаётся композитный cron-прогон |

Read-only proof добавлен (строки остаются PENDING):

| req_id | evidence |
|---|---|
| `UR-30.1` | `evidence/ur-e-2026-12-02/no-product-change-proof.md`: пустой diff настроек/промптов base→HEAD, blob-хеши 8 файлов совпадают, evidence-слайсы docs-only |
| `UR-SAVETY` | тот же read-only proof; полная эпическая проверка сохранности не выполнялась |

## Итог по карте

```text
required 261: VERIFIED 161, PENDING 100  (было 154 VERIFIED до этого прогона; +7)
UR-C-SCHED 8/8 VERIFIED (0 PENDING)
UR-E       14/20 VERIFIED (6 PENDING: UR-17.1 UR-17.2 UR-17.4 UR-17.9 UR-14.1 UR-16.2)
UR-D       18/19 (1 PENDING: UR-04.3)
UR-B       13/24 (11 PENDING)
UR-G       35/47 (12 PENDING)
```

## Что осталось открытым (честно)

- **UR-E (6):** `UR-17.1`/`UR-17.9` — живая часть fixture-сценария; `UR-17.2`/`UR-17.4` — модель
  (игра/память/атрибуция); `UR-16.2` — живость; `UR-14.1` — «полноценный участник по всем осям»
  относится к UR-C/UR-23, в этом прогоне не переоткрывался.
- **UR-G (12):** `UR-30.2`, `UR-30.5`, `UR-ACC-B2`, `UR-ACC-D6`, `UR-ACC-E9`, `UR-30.7`,
  `UR-SAVETY`, `UR-DONE-CRITERION`, `UR-EXEC-RULE`, `UR-BAN-10`, `UR-EXEC-WORKFLOW`, `UR-ACC-TRACE`.
  Из них `UR-ACC-E9`/`UR-30.7` — postdeploy live; `UR-30.5` — композитный cron-прогон.
- **UR-C-CLOCK (9):** `UR-RES-08`, `UR-24`, `UR-25`, `UR-25.4`, `UR-26`, `UR-26.6`, `UR-26.7`,
  `UR-27.2`, `UR-SCOPE-TIME-MANDATORY`. Причины частично устарели (есть тесты 24/25/26.7), но
  umbrella-строки не закрывались: `UR-26.6` (автоответ) и `UR-27.2` («старая дата поиска не
  свежеет») не покрыты полностью. Это следующий безопасный кандидат на отдельный evidence-прогон.
- **UR-B/UR-D:** `UR-B` 11 PENDING; `UR-D` — только `UR-04.3`.
- `UR-C` 44 PENDING — большой отдельный объём, здесь не трогался.

## Ограничения

- Живая модель/preprod и production не запускались; live-части строк не выдаются за доказанные.
- `UR-17.6` закрыт как accepted-with-limitation: fixture содержит один ход бота, поэтому
  межходовый рефрен не наблюдаем; доказан только отказ объявлять его проверенным.
- `UR-30.1`/`UR-SAVETY` остаются PENDING: read-only proof покрывает только эти evidence-слайсы,
  не весь эпик.

## Historical traceability (added 2026-12-02)

The UR-C-SCHED delivery is older than the map implied: per-chat schedules existed by 2.58.161 (`slot_claims` v42, ChatClock DST/fold), and commit `9d5bcc729` records "UR-28.4 review r2 APPROVED - bind VERIFIED, UR-C-SCHED 7/7" (2.58.246). The PENDING reason on UR-28.4 was therefore stale since at least 2.58.246. The builder evidence commits `c451e0f93` and `46ed79a10` are docs-only commits on the 2.58.275 line and are not ancestors of `24d7c2439`; the rows above are closed by tests executed on the 2.58.290 base, not by a reference to a file that does not exist in that base.
