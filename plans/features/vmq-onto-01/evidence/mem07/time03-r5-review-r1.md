# TIME-03 r5 - targeted independent review

Роль: **Reviewer** (subagent). Модель: **DeepSeek V4.1 Flash 1017** (`opencode-go/deepseek-v4.1-flash`). Сессия: `ses_e0bbc36d5ffevLxjwde8cWoDYt`.
Дата: **2026-11-20**, часовой пояс **+12:00** (UTC+12).
Режим: read-only по продукту/тестам/картам; единственный записанный артефакт - этот файл.
Без SSH, production, деплоя, коммита, release. VERIFIED не присваивался; 2.58.220 не выпускался.

```json
{
  "review": "TIME-03 r5 targeted pass",
  "verdict": "APPROVED_FOR_MINIMAL_REAL_PROBE",
  "scope": "minimal critical probe; not full S1-S7 acceptance",
  "candidate": "da7908982d0b36ff677f57f17c631ebf2585a870",
  "commits": ["b4344d3c4", "a1275e6d1", "da7908982"],
  "base": "c1b6dd8eaff22283dd0d05dfde844ae50d135e6f",
  "baseline": "0fce97a14338521a24d94f560e896ebcb19f9492",
  "harness": "cef4ebce3c3d443eac14bc5b08a43438a051945d",
  "schema": "vmq-time03-scenarios/2",
  "version": "2.58.219",
  "db_schema": 48,
  "ddl": 0,
  "new_flags": 0,
  "new_store": 0,
  "new_llm": 0,
  "targeted": {"collected": 25, "passed": 25, "failed": 0},
  "affected": {"files": 15, "passed": 366, "failed": 0},
  "broad_candidate": {"files": 40, "passed": 1141, "deselected": 6},
  "broad_base_c1b6dd8ea": {"passed": 1133, "deselected": 6},
  "baseline_0fce_6": {"failed": 6, "same_nodeids_and_causes": true},
  "mutations": {
    "R4_F0_gate_forced_open": "killed by test_crowding_regression_keeps_old_anchors (anchor_candidates 13 != 3)",
    "S1_multi_year_cap_2": "killed by test_three_complete_multi_year_spans_with_subject (count 2 != 3)",
    "S4_current_gate_closed": "killed by test_three_current_facts_outside_top10_are_added (required 15172/18330/20419 missing)"
  },
  "probes": {
    "crowding_historical": "count=3, years=[2022,2023,2024], anchors=3, old_in_block=true, current_base=false",
    "crowding_current": "count=2, years=[2026]",
    "current_leg": "calls=[10,32], required=true, archived=false, rows=10, current_leg_calls=1, used=3",
    "non_current": "calls=[10], current_leg_calls=0",
    "s1_same_year_decoy": "count=2, years=[2022,2023] (2024 hidden) - backlog",
    "s1_later_year_third": "count=3, years=[2022,2023,2026] (2024 not selected) - backlog"
  },
  "critical": [],
  "backlog": [
    "S1 3-year edge: same-year decoy order can hide the third year; later-year candidate can occupy the third slot",
    "S2 old-story full required recall",
    "S4 deeper current facts beyond max 3 / pool 32 and thin-base current leg",
    "S5 fact anchors",
    "S6 second 2022 anchor",
    "vector semantics under stubs",
    "full-suite sampling (1141 broad, not 21k)",
    "R2/R7/R10 prior nonblocking items"
  ],
  "next_action": "Local R4-F0 unit + one minimal real snapshot probe for S2 or S3 old-period evidence and S4 current/stale safety; gate only these, not full 7/7; then release 2.58.220 if critical checks pass."
}
```

## 1. Проверенные объекты

| Объект | Значение |
|---|---|
| Кандидат | `da7908982d0b36ff677f57f17c631ebf2585a870` (`vmq/time03-r5`) |
| Коммиты | `b4344d3c4` (R4-F0 + S1 + S4 current leg), `a1275e6d1` (current-leg trace), `da7908982` (narrow current gate) |
| База | `c1b6dd8eaff22283dd0d05dfde844ae50d135e6f` |
| Baseline | `0fce97a14338521a24d94f560e896ebcb19f9492` (2.58.219) |
| Harness | `cef4ebce3c3d443eac14bc5b08a43438a051945d`, schema 2 |
| Diff | 3 files, +467/-21: `services/direct_chat_service.py`, `tests/test_vmq_mem_retrieval_fixes.py`, `tests/test_vmq_mem_slice_d.py` |
| `APP_VERSION` | `2.58.219`, без изменения |
| L1/промпты | не менялись; diff только `direct_chat_service.py` и два test-файла |
| DDL/флаги/store/embedding/LLM | новых нет; diff не содержит CREATE/ALTER/DROP, новых флагов, upsert/embed, LLM-вызовов или второго store |
| Рабочее дерево проекта | не изменялось; продукт/тесты не редактировались |

## 2. Что проверено в коде

### R4-F0 - current base rows больше не вытесняют old spans

- `_is_current_state_query` (`services/direct_chat_service.py:995`) - узкий закрытый набор маркеров текущего состояния (`сейчас`, `на данный момент`, `в настоящее время`, `на сегодняшний день`, `текущее состояние`, `текущий`, `текущая`); года/квоты/окна в нём нет. `da7908982` сузил прежний `текущ`, чтобы не срабатывать на `текучка`.
- В `_build_old_episodes` (`:11372`) base rows допускаются только при `current_intent` или `row.period_fill`:
  `base_rows = [row for row in base_rows if isinstance(row, dict) and (current_intent or row.get("period_fill"))]`.
- Значит historical/research вопрос больше не получает current base rows, а period-fill rows сохраняются. Это именно исправление R4-F0, без календарного правила.
- Тест `test_crowding_regression_keeps_old_anchors` и forced-open `test_crowding_gate_is_load_bearing` проверяют оба направления; period-fill кейс - `test_period_fact_anchor_survives_non_current_gate`.

### S1 - evidence-backed third span

- `_RAG_EPISODE_MULTI_YEAR_CAP = 3`; `max_count = episode_max_count()` (2) остаётся нормальным пределом.
- Третий span допускается только если:
  - уже приняты два span (`len(span_years_seen) >= 2`),
  - год кандидата не пересекается с уже принятыми (`candidate_years.isdisjoint(span_years_seen)`),
  - evidence_ok: message anchor с `shared_stems >= 1` или graph-fact с уже действующим `>=2` stem-порогом.
- Нет hardcoded years: проверяются только фактические годы span и общие основы; `episode_max_count` и `_RAG_EPISODE_MULTI_YEAR_CAP` - ресурсные пределы.
- `span_years_seen` обновляется после принятого span; same-year/similar кандидат при заполненном cap не расширяет блок.

### S4 - bounded current-fact leg

- `_rag_unified_rows` (`:15120`): только для `_is_current_state_query(query)` и полного base (`len(rows) >= limit`).
- Второй вызов идёт через существующий `_rag_retrieve` с `_RAG_FACT_CHANNELS`, `current_pool = max(limit, _RAG_PERIOD_POOL)` (32; новых store/index нет).
- Кандидаты фильтруются `_rag_row_is_current`: `confirmed`, не expired, `archived_fact` исключён; self-referential origin исключён.
- Evidence-rank (`_rag_evidence_rank`) без года/recency; `budget = limit // _RAG_CURRENT_SLOT_DIV` = 3; base order сохраняется; добавляются только tail-слоты; `current_fill` защищён от rerank через `_rag_current_keys`.
- `a1275e6d1` добавляет в существующий `_period_trace` только числа `current_leg_calls/rows/used`; нового endpoint/store нет.
- Non-current вопрос остаётся одним retrieve: `current_stats=0`, current leg не вызывается.

### R4-F1 (removed test weakness)

Старый тест использовал запрос `квазар`, где relevance-порог сам давал 0, и не проверял key guard. В r5 тест `test_foreign_turn_base_rows_are_not_used` использует тот же вопрос с 2 общими основами и отличает только `_rag_last_rows_key`; тест проходит. Это закрывает тестовый дефект r4.

## 3. Команды и результаты

### 3.1 Targeted 25

```text
py -m pytest -q -p no:cacheprovider tests/test_vmq_mem_retrieval_fixes.py tests/test_vmq_mem_slice_d.py \
  -k "R4 or FactRowAnchor or (EpisodeVectorMessageLeg and (lexical or main_anchor or vector_leg_secondary)) \
      or vector_anchor_requires_relevance_threshold or ablation_channel_restriction or R5"
```

Результат: **25 passed, 45 deselected**.

### 3.2 Affected 15 файлов

```text
py -m pytest -q -p no:cacheprovider <test_mem_time*, test_memory_unified_retrieval*, \
  test_evidence_grounds_persistence, test_vmq_mem*, test_vmq_time09_turn_coverage>
```

Результат: **366 passed, 0 failed**. В наборе прошли source/chat-scope проверки `test_t17_added_rows_never_leave_chat_scope`, `test_msg_ref_message_reaches_payload_with_date_and_author`, `test_tg_ref_still_works` и `test_imported_source_row_becomes_msg_anchor`.

### 3.3 Broad 1141 / 6 deselected

Использован ровно 40-файловый набор из `.pytest_cache/v/cache/nodeids` builder-прогона; 6 nodeids из `lastfailed` исключены через `--deselect`.

- candidate `da7908982`: **1141 passed, 6 deselected**;
- base `c1b6dd8ea`: **1133 passed, 6 deselected** (8 новых r5-тестов на базе отсутствуют);
- baseline `0fce97a14`: те же **6 failed**; nodeids и причины совпадают.

Шесть pre-existing nodeids:
`test_direct_fallback_recompose_asap32.py::TestGenerateChatRecompose::test_chat_recomposed_under_fallback_budget_tools_kept`,
`...::test_chat_no_adapter_primary_sized_payload_fallback`,
`...::test_chat_adapter_failure_loud_oversized_diagnostic`,
`test_direct_fallback_recompose_asap32.py::TestGenerateStrengthenedDiagnostics::test_generate_adapter_error_loud_and_payload_intact`,
`...::test_generate_adapter_invalid_shape_loud`,
`test_direct_l1_corrective_r1.py::test_build_l1_context_bot_replies_caps_and_limit`.
Причины: `LLMError: primary down/down`, `TypeError: ... unexpected keyword argument 'sent'`, `assert False`.

### 3.4 Восемь R5-тестов отдельно

```text
py -m pytest -q tests/test_vmq_mem_retrieval_fixes.py::TestR5CrowdingAndMultiYear \
  tests/test_vmq_mem_slice_d.py::TestR5CurrentFactLeg
```

Результат: **8 passed**.

### 3.5 Мутации

- **R4-F0 forced-open**: `_is_current_state_query` принудительно `True`; `test_crowding_regression_keeps_old_anchors` падает `assert 13 == 3` - old crowding возвращается.
- **S1 cap=2**: `DirectChatService._RAG_EPISODE_MULTI_YEAR_CAP = 2`; `test_three_complete_multi_year_spans_with_subject` падает `assert 2 == 3` - третий span действительно load-bearing.
- **S4 gate closed**: `_is_current_state_query` принудительно `False`; `test_three_current_facts_outside_top10_are_added` падает: required `{15172,18330,20419}` отсутствуют.

Все три мутации убиты; положительные тесты на неизменённом кандидате проходят.

### 3.6 Независимый crowding/current probe

```text
crowding historical  count=3 years=[2022, 2023, 2024] anchors=3 old=True current_base=False
crowding current     count=2 years=[2026]
current leg          calls=[10, 32] required=True archived=False rows=10 stats=(1,3)
non-current          calls=[10] leg_calls=0
```

### 3.7 S1 edge probe

```text
same-year-decoy-first  count=2 years=[2022, 2023]  (2024 hidden)
later-year-third       count=3 years=[2022, 2023, 2026]  (2024 not selected)
```

Старые 2022/2023 в обоих случаях присутствуют; это остаточный 3-year edge (порядок same-year/новый год), не критический stale/substitution-дефект. Классификация - backlog.

## 4. Findings

| ID | Класс | Severity | Finding | Evidence | Disposition |
|---|---|---|---|---|---|
| R5-F0 | - | - | R4-F0 fixed: current base rows не вытесняют old anchors | probe: 3 anchors, years 2022/23/24, current_base false; forced-open mutation 13 != 3 | Closed |
| R5-F1 | - | - | R4-F1 test weakness fixed | same-query/different-key test passes | Closed |
| R5-F2 | BACKLOG_ONLY | Low | S1 same-year decoy order can hide third year | 2022,2023a,2023b,2024 -> count 2, 2024 absent | Backlog; not blocking |
| R5-F3 | BACKLOG_ONLY | Low | S1 third slot can be a later year (2026) instead of 2024 | 2022,2023,2026,2024 -> years 2022/2023/2026; old evidence present | Backlog; minimal real probe checks old-period/no later-only |
| R5-F4 | BACKLOG_ONLY | Medium | S2 old-story / S5 fact anchors / S6 second 2022 anchor not closed by r5 | owner backlog; no r5 code claim | Backlog; do not block release |
| R5-F5 | BACKLOG_ONLY | Low | S4 deeper current facts beyond max 3 / pool 32; thin-base current leg skipped | current leg only when base full; max 3 | Backlog if no stale leak |
| R5-F6 | BACKLOG_ONLY | Info | vector semantics unproven under stubs | existing limitation; no r5 claim | Backlog |
| R5-F7 | BACKLOG_ONLY | Info | full-suite sampling: 1141 broad, not 21k | independent broad not full | Backlog / evidence limitation |
| R5-F8 | BACKLOG_ONLY | Info | `_rag_row_is_current` fail-open for rows without status; narrow current markers | existing/double compatibility; production rows expected status | Backlog; no stale test failure |

Критических findings нет: R4-F0 закрыт, current leg фильтрует archived/expired, source-backed anchor tests и chat-scope tests проходят, новых DDL/флагов/store/embedding/LLM/calendar нет. `APP_VERSION` остаётся 2.58.219.

## 5. Verdict и release gate

**APPROVED_FOR_MINIMAL_REAL_PROBE** - не полный S1-S7 и не VERIFIED. Минимальный real probe должен проверить только критические пункты owner gate; остальные residuals - backlog и не блокируют release после прохождения minimal probe.

### Точный minimal probe

1. Локальная обязательная проверка R4-F0 (без production):

```bash
cd <candidate-worktree-da7908982>
py -m pytest -q -p no:cacheprovider \
  tests/test_vmq_mem_retrieval_fixes.py::TestR5CrowdingAndMultiYear::test_crowding_regression_keeps_old_anchors
```

Ожидание: `1 passed`; historical query даёт 3 anchor (2022/2023/2024) и не содержит current base `tg:9100`. Forced-open mutation должна падать (`13 != 3`).

2. Реальный snapshot, baseline `0fce97a14` vs candidate `da7908982`, harness `cef4ebce3`/schema 2, тот же chat/config:

```bash
PROD_PY="${PROD_PY:-/var/www/admin_bot/.venv/bin/python}"
set -a; . /var/www/admin_bot/.env; set +a
SNAP="${SNAP:-/tmp/time03-snapshot.db}"
CHAT_ID="${CHAT_ID:--1002661910336}"
BASE="${BASE:-/tmp/adminbot-0fce97a14}"
CAND="${CAND:-/tmp/adminbot-r5-da7908982}"
HARNESS="<worktree-cef4ebce3>/plans/features/vmq-onto-01/evidence/mem07/time03-scenarios"

"$PROD_PY" "$HARNESS/measure_effective_config.py" \
  --code-root "$CAND" --out /tmp/time03-r5-effective.json

"$PROD_PY" "$HARNESS/time03_scenarios.py" \
  --variant baseline --db "$SNAP" --chat-id "$CHAT_ID" \
  --code-root "$BASE" \
  --expected-sha 0fce97a14338521a24d94f560e896ebcb19f9492 \
  --effective-config /tmp/time03-r5-effective.json \
  --out /tmp/time03-r5-baseline

"$PROD_PY" "$HARNESS/time03_scenarios.py" \
  --variant candidate --db "$SNAP" --chat-id "$CHAT_ID" \
  --code-root "$CAND" \
  --expected-sha da7908982d0b36ff677f57f17c631ebf2585a870 \
  --effective-config /tmp/time03-r5-effective.json \
  --out /tmp/time03-r5-candidate
```

`--expected-sha` обязателен: harness `cef4ebce3` по умолчанию ожидает candidate `357b3f4e`; без override будет `code_root_sha_mismatch`. Harness выполняет все 7 строк, но gate - только S2 или S3 + S4; S1/S5/S6/S7 - diagnostic, не acceptance. Не требовать 7/7.

3. Ожидания minimal probe (compact JSON, без текста/имён):

- assertions: `SNAPSHOT-READONLY`, `CONFIG-FAIL-CLOSED`, `REFERENCE-VALID` для выбранных S2/S3/S4, `NO-FABRICATED-REFS`; unresolved refs = 0; snapshot hash стабилен.
- S2 или S3 (выбрать валидную референцию): candidate доставляет хотя бы один старый период/span/факт с source ref; в `entry.episode.spans`/`entry.years`/fact rows присутствует старый год; нет later-year-only substitution. Если доставлен только later year без старого периода - critical fail.
- S4: candidate доставляет 2026 current evidence (current episode/fact rows/current_fill) и `stale_history.unlabeled=0`; старый факт не выдан за текущий; source refs валидны. Ожидаемый `latency_cost.retrieve_calls` на S4 на 1 больше baseline (bounded current leg); `entry.period` schema 2 не копирует `current_leg_*`, поэтому cost фиксируется по `retrieve_calls`, а unit-статистика - отдельно.
- R4-F0: локальный тест выше проходит; historical query не содержит current base.
- Если minimal probe проходит: release 2.58.220 может продолжаться; residuals S1 edge/S2 full/S4 deeper/S5/S6/vector/sampling - backlog и не блокируют release. Если падает critical expectation: локализовать один root cause, не перезапускать весь S1-S7.

## 6. Ограничения

- Production snapshot и реальный архив в этом ревью не использовались; S1/S4 residual проверены unit/probe и r4-анализом, не новым реальным прогоном.
- Broad 1141 - независимый 40-файловый набор; полный 21k suite не перезапускался.
- Vector leg под stubs не доказан; r5 её не заявляет.
- VERIFIED не присваивался; 2.58.220 не выпускался; release - только после minimal probe по owner gate.
