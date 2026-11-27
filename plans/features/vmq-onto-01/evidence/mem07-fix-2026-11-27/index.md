# VMQ-MEM-07 — фикс вытеснения старшего периода из добора (2026-11-27)

Роль: Builder, ограниченное исправление измеренной регрессии. Прод-код не выкладывался,
production не трогался (0 SSH, 0 записей, 0 провайдерских вызовов), схема/флаги/промпты/
квоты не менялись. База — выложенный SHA `c974d3b81d0c7c92da97ca6e5a1e03db4d8a2a0c`
(2.58.256), не планировочная линия.

## 0. Идентичность

| Что | Значение |
|---|---|
| База | `c974d3b81d0c7c92da97ca6e5a1e03db4d8a2a0c` (2.58.256, выложено) |
| Ветка / tip | `fix/vmq-mem07-oldrow` @ `6dfc1d3661535a972880262621758ed5f0a74bf0` |
| Worktree | `WorkspaceData/worktrees/c742e4de9e92c489/vmq-onto-01-3689dd92710d-cdd30d72` (чистый) |
| Изменённые файлы | `services/mca_retrieval_context.py` (+43), `services/direct_chat_service.py` (+13/−4), `tests/test_vmq_mem07_oldrow_reservation.py` (новый, 321 строка) |
| Регрессия-источник | `plans/features/vmq-onto-01/evidence/mem07-2.58.256/index.md`, sha256 `80e3957108e0f0cadb3d5619f9d5afede89a3589404554b8ad9cc54d1015440f` |
| Архив замера | `snapshot-2.58.225.db`, sha256 `b907d4c1e24321fffa48e3719974fd2293b1b1ff721ad21661446d22033e06e7` (не открывался в этом проходе) |

## 1. Машиночитаемый результат

```json
{
  "row": "VMQ-MEM-07",
  "kind": "bounded_corrective",
  "candidate": "6dfc1d3661535a972880262621758ed5f0a74bf0",
  "base": "c974d3b81d0c7c92da97ca6e5a1e03db4d8a2a0c",
  "branch": "fix/vmq-mem07-oldrow",
  "changed_files": [
    "services/mca_retrieval_context.py",
    "services/direct_chat_service.py",
    "tests/test_vmq_mem07_oldrow_reservation.py"
  ],
  "rule": "When the rank-ordered append budget is filled entirely from the top period while the accepted set also allows a strictly older period, the last budget slot is reserved for the best-ranked such older-period row; the remaining slots and the intra-period rank are unchanged.",
  "regression": {
    "A1_historical": {"base_coverage": 0.20, "fixed_coverage": 0.40, "base_years": {"2026": 12}, "fixed_years": {"2024": 1, "2026": 11}},
    "A1P_historical": {"base_coverage": 0.20, "fixed_coverage": 0.40, "base_years": {"2026": 12}, "fixed_years": {"2025": 1, "2026": 11}}
  },
  "unchanged": {
    "A1_auto": {"coverage": 0.20, "years": {"2026": 12}, "period_rows": 0},
    "A1_budget": {"budget": 2, "appended": 2, "limit": 12, "budget_increased": false},
    "B_retell": {"delivered_years": {"2026": 10, "2024": 2}, "appended_ids": [4249, 3893], "coverage": 0.40},
    "D_conflict_2025": {"selected_ids": [7491, 6095], "selection_identical_to_prefix": true, "reason": "accepted set is target-year only; reservation has no older period"}
  },
  "tests": {
    "new_file": {"passed": 11, "failed": 0},
    "focused_suites_fixed": {"passed": 333, "failed": 1, "failed_node": "tests/test_vmq_mem_slice_b.py::TestHistoricalMeaningSelection::test_quota_is_bounded_by_slots_and_never_adds_current_year"},
    "focused_suites_base_same_set_minus_new_file": {"passed": 322, "failed": 1, "failed_node": "same"},
    "pre_existing_failure": true,
    "base_red_nodes_new_file": [
      "tests/test_vmq_mem07_oldrow_reservation.py::TestA1HistoricalOldPeriodKept::test_a1_historical_covers_old_period",
      "tests/test_vmq_mem07_oldrow_reservation.py::TestA1PHistoricalOldPeriodKept::test_a1p_historical_covers_old_period",
      "tests/test_vmq_mem07_oldrow_reservation.py::TestDConflictOrderUnchanged::test_d_selected_pair_and_order_are_unchanged",
      "tests/test_vmq_mem07_oldrow_reservation.py::TestReservationBounded::test_never_exceeds_budget_and_keeps_rank",
      "tests/test_vmq_mem07_oldrow_reservation.py::TestReservationBounded::test_single_period_is_byte_identical",
      "tests/test_vmq_mem07_oldrow_reservation.py::TestReservationBounded::test_unknown_year_is_not_a_period",
      "tests/test_vmq_mem07_oldrow_reservation.py::TestReservationBounded::test_already_diverse_selection_is_untouched",
      "tests/test_vmq_mem07_oldrow_reservation.py::TestReservationBounded::test_multiple_old_periods_take_one_slot"
    ],
    "base_green_nodes_new_file": [
      "tests/test_vmq_mem07_oldrow_reservation.py::TestA1HistoricalOldPeriodKept::test_a1_auto_control_stays_current_only",
      "tests/test_vmq_mem07_oldrow_reservation.py::TestA1HistoricalOldPeriodKept::test_a1_budget_is_still_two",
      "tests/test_vmq_mem07_oldrow_reservation.py::TestBRetellUnchanged::test_b_composition_and_order_are_unchanged"
    ],
    "base_red_reason_split": {
      "behavioural": ["test_a1_historical_covers_old_period", "test_a1p_historical_covers_old_period"],
      "new_symbol": "8 nodes fail on base with AttributeError: module 'services.mca_retrieval_context' has no attribute 'reserve_period_append' (the mechanism did not exist)"
    }
  },
  "provider_calls": {"embed": 0, "llm": 0, "rerank": 0},
  "production_access": {"ssh": 0, "writes": 0, "deploy": false},
  "unverifiable": [
    {
      "item": "full-archive re-measurement of the 8 scenarios on the fixed SHA",
      "precondition": "provider of the index MSI (gemini-embedding-001, dims=3072, casefold-strip-v1) available to the measuring machine; the archive is a 4.72 GB read-only copy",
      "impact": "the fixed numbers are proven on the measured accepted/base sets replayed deterministically, not on the live 8-scenario probe; the FTS/DB leg is what the artifact itself compares"
    },
    {
      "item": "query-embedding (KNN) half of the period leg",
      "precondition": "same embedding provider",
      "impact": "unchanged by this fix: it touches only the fact-append selection, not retrieval channels or the vector leg"
    }
  ]
}
```

## 2. Причина и правило

Механизм: `_rag_unified_rows` → `select_period_rows` (принято `kept` 4–5) →
`_rag_evidence_rank` → цикл добора, который брал первые `budget = top_k // 5 = 2`
принятые строки. Порядок доказательств отдавал оба слота строкам 2026; принятая
строка 2024 (3775) / 2025 (5908) не доезжала до среза → покрытие 0.40 → 0.20.

Правило (одно предложение): **если первые `budget` кандидатов принадлежат одному
(верхнему) периоду, а далее есть кандидат строго старшего периода, последний слот
бюджета отдаётся лучшему по существующему рангу такому кандидату; остальные слоты
и ранг внутри периода не меняются.**

Реализация: `mca_retrieval_context.reserve_period_append(rows, *, budget)` — чистая
функция порядка без новых флагов/капов. Гарантии, закреплённые тестами: результат
никогда не длиннее `budget`; бюджет не повышается; при одном периоде в кандидатах —
байт-паритет `rows[:budget]`; строка без времени периодом не считается; резерв ровно
один (второй старший период не отнимает место у верхнего); если ранг уже покрывает
два периода — ничего не двигается. Потребитель (`_rag_unified_rows`) передаёт в неё
уже отфильтрованных кандидатов (дедуп против base + self-origin), затем прежний
`_rag_append_period_rows` добавляет их в том же порядке.

Не затронуто: каналы retrieval, векторная нога, episode/lore-канал, профиль субъекта,
current-fact нога, факты/вердикты/evidence-map, схема, промпты, настройки, квоты.

## 3. RED / GREEN

Один и тот же тест-файл, SHA кода переключался `git checkout c974d3b81 -- services/...`
(ветка и коммит не менялись).

| Прогон | Итог | A1 historical | A1P historical |
|---|---|---:|---:|
| База `c974d3b81` | 8 failed, 3 passed | добор `[2026, 2026]`, покрытие **0.20** | добор `[2026, 2026]`, покрытие **0.20** |
| Фикс `6dfc1d366` | 11 passed | `[2024, 2026]`, покрытие **0.40** | `[2025, 2026]`, покрытие **0.40** |

Метрика покрытия — та же, что в артефакте: `|hit ∩ ref_years| / |ref_years|`,
`ref_years = [2022, 2023, 2024, 2025, 2026]` (`reviewer-independent-comparison.json`).

На базе поведенческие RED-узлы падают именно на числах регрессии:

```text
tests/test_vmq_mem07_oldrow_reservation.py::TestA1HistoricalOldPeriodKept::test_a1_historical_covers_old_period
  AssertionError: принятая строка 2024 обязана попасть в добор: [2026, 2026]
tests/test_vmq_mem07_oldrow_reservation.py::TestA1PHistoricalOldPeriodKept::test_a1p_historical_covers_old_period
  AssertionError: принятая строка 2025 обязана попасть в добор: [2026, 2026]
```

Остальные 6 узлов на базе падают `AttributeError` (символа `reserve_period_append`
нет) — это новые тесты механизма, а не поведенческая регрессия.

## 4. B и D не изменились

* **B retell** (`перескажи историю конфы с самого начала`): принятый набор после
  вычета base — две строки 2024 (4249, 3893), ранг даёт `[4249, 3893]`; тест
  фиксирует `appended_ids == [4249, 3893]`, доставленные годы `2026:10 + 2024:2`,
  покрытие 0.40 — совпадает с артефактом 2.58.256 (`lore` 5/14 живёт в
  episode-канале, который не затрагивался; см. §6).
* **D conflict 2025**: принятый набор целиком из целевого 2025 (intent
  `explicit_year`), поэтому резерв не имеет старшего периода; `reserve_period_append`
  возвращает прежний `accepted[:2]` байт-в-байт, тест фиксирует `[7491, 6095]` —
  тот же порядок, что в измерении (`appended_ids [7491, 6095]`). D-ошибки
  (60823 не доставлено, хронологическая точность 0.167) этой правкой не
  затрагиваются и не меняются.

## 5. Тесты (точные числа)

Новый файл (все GREEN после фикса, 11 узлов):

```text
tests/test_vmq_mem07_oldrow_reservation.py ................... 11 passed
```

Фокусные наборы retrieval-контекста и памяти:

```text
tests/test_vmq_mem_period_intent.py
tests/test_vmq_mem_slice_d.py
tests/test_mem_time_policy.py
tests/test_vmq_mem_rc3_period_slots.py
tests/test_vmq_mem_rc4_short_stem.py
tests/test_memory_period_vector_leg.py
tests/test_vmq_recent_window.py
tests/test_vmq_mem_slice_b.py
tests/test_vmq_mem_rc7_story_bridge.py
tests/test_vmq_mem_retrieval_fixes.py
tests/test_vmq_mem_slice_c.py
tests/test_memory_unified_retrieval.py
tests/test_memory_unified_retrieval_06.py
tests/test_mem_time_natural_scenarios.py
tests/test_vmq_mem07_oldrow_reservation.py
→ 1 failed, 333 passed  (фикс)
→ 1 failed, 322 passed  (база, тот же набор без нового файла)
```

Единственный красный узел одинаков на базе и на фиксе — предсуществующий, не связан
с правкой:

```text
tests/test_vmq_mem_slice_b.py::TestHistoricalMeaningSelection::test_quota_is_bounded_by_slots_and_never_adds_current_year
  assert len(accepted) <= 2  →  4
```

Классификация: **BACKLOG_ONLY / предсуществующий**. Узел проверяет удалённую
контрактом TIME-03 календарную квоту (`historical_quota`, «2026 не добавляется») и
красен на выложенном SHA без этой правки. Ассерты не ослаблялись и не переписывались
(задача запрещает менять существующие проверки); это отдельное решение владельца
контракта памяти.

## 6. Ограничения (честно)

1. Числа §3–§4 получены детерминированным воспроизведением **измеренных наборов**
   (принятые/базовые строки, id и годы из артефакта 2.58.256) через реальный
   `_rag_unified_rows` / `select_period_rows` / `_rag_evidence_rank`, а не повторным
   прогоном 8 сценариев по архиву 4.72 ГБ.
2. Полный прогон с **эмбеддингом запроса** по-прежнему не исполним на машине
   замера: нет провайдера той же MSI (`gemini-embedding-001`, 3072,
   `casefold-strip-v1`). KNN-половина правкой не затрагивается.
3. `lore` 5/14 и `D` хронология — из артефакта 2.58.256; правка меняет только
   выбор факт-добора, episode/lore-код не тронут, но повторный замер lore на новой
   сборке не делался (нет провайдера/живого хода).
4. Прод не выкладывался; effective-state на проде не проверялся — это следующий
   шаг деплой-полосы, не часть этой задачи.

## 7. Гигиена

* Worktree фичи чистый, коммит `6dfc1d366` на `fix/vmq-mem07-oldrow`; worktree
  зарегистрирован в housekeeping (`--unit mem07-oldrow`).
* Прод: 0 SSH-коннектов, 0 временных файлов, 0 записей.
* Архив 2.58.225 не открывался и не изменялся в этом проходе.
* Этот файл — единственный новый артефакт evidence; в планировочном checkout
  закоммичен на `master`.
