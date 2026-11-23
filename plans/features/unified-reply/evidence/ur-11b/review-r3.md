# UR-11b r3 (UR-11.4 + umbrella UR-11) - независимое ревью r3 - 2026-11-24

- Роль: **Reviewer** (read-only по продукту, тестам, картам и `progress_scope.json`).
- Кандидат: `fix/ur-c-2-context-selection`, база r2 **`5261f3db5`**, HEAD
  **`a5dbc26f6b5123b05d9c1830d674c74f8f845ba3`**, дерево чистое, ветка
  синхронизирована с origin.
- Diff `5261f3db5..a5dbc26f6`, 4 файла: `services/direct_chat_service.py`,
  `tests/test_ur_11_writer_fallback.py`, `tests/test_ur_d_writer.py`,
  `plans/features/unified-reply/evidence/ur-11b/builder-2026-11-24.md`.
- Продукт/тесты/карты/`progress_scope.json`/`workflow_state.md` не изменялись;
  deploy/SSH/LLM/прод не вызывались.

## Вердикт

**`APPROVED_FOR_RELEASE_PREPARATION`.** F6 и F9 закрыты; F2/F5 остаются
закрытыми; F1 Direct/Initiative и F3 подтверждены; критических регрессий не
найдено. Nonblocking: три test-scope остатка и один legacy RFL; они не
блокируют кандидат.

```json
{
  "artifact": "review-r3",
  "feature": "unified-reply",
  "slice": "UR-11b",
  "verdict": "APPROVED_FOR_RELEASE_PREPARATION",
  "reviewed_base": "5261f3db5",
  "reviewed_tip": "a5dbc26f6b5123b05d9c1830d674c74f8f845ba3",
  "candidate_branch": "fix/ur-c-2-context-selection",
  "candidate_clean": true,
  "blockers": [],
  "nonblocking": ["UR11B-F7", "UR11B-F8", "UR11B-F10", "UR11B-F4"],
  "rows_recommended": {
    "UR-11.4": "VERIFIED",
    "UR-11": "VERIFIED",
    "UR-11b": "ACCEPTABLE",
    "UR-C": "NOT_CLOSED"
  },
  "rfl": {
    "UR11B-RFL-01": "CLOSED",
    "UR11B-RFL-02": "BACKLOG",
    "UR11B-RFL-03": "BACKLOG"
  },
  "ur10_dispatch": "ONLY_AFTER_ACCEPTED_HEAD",
  "deploy": "NO",
  "human_gate": false
}
```

## Факты

### 1. F6 - закрыт: Initiative final fit в default config

- `generate_initiative_reply`: `_init_fb_factory` создаётся при
  `_init_fb_budget or _init_stage_budget is not None`
  (`services/direct_chat_service.py:19413-19416`), а не только при
  fallback-модели.
- `_base_budget`: при final fit используется переданный `selection_budget`
  (primary allocator-фрагменты) без повторного вычитания; без selection
  fallback-ветка вычитает `fixed_context` ровно один раз из fallback/primary
  бюджета (`:19425-19432`).
- `_body` prepared budget: `_init_fb_budget or primary effective or base`
  (`:19491-19497`); final fit дополнительно ставит primary budget (см. F9).
- T5 обновлён на default: `_fallback_model=""`, `llm.invoke_fallback=False`,
  `fallback_budget_tokens is None`; factory callable; final fit через
  `_l2_write_answer` - factory 1x, legacy adapter не строится, prepared
  `budget=4000`, `policy_mode=final_fit`.
- Независимый probe (реальный `generate_initiative_reply`, default no fallback):
  `factory=True`, `fb_budget=None`, `primary=4000`, `selection=3920`,
  `fit_calls=1`, `mode=final_fit`, `budget=4000`, `payload=309`.
  Двойного вычитания fixed_context нет.

### 2. F9 - закрыт: final-fit capacity prepared primary budget

- `_l2_write_answer` при `_fit_capacity` ставит `budget=_primary_budget`,
  `payload_tokens` фактически отправленного user-тела, `selection_budget`
  фабрики как есть, `policy_mode=fallback_capacity`, `degraded=True`,
  `physical_overflow=True`, `capacity_limited=True`; `final_fit` не
  выставляется (`:11043-11070`).
- T5 capacity (Initiative, primary=100, selection=1): prepared `budget=100`,
  `payload_tokens == count_tokens(sent)`, mode capacity, `final_fit` нет.
- `test_final_fit_capacity_prepared_uses_primary_budget` (Direct): factory
  capacity prepared с fallback budget 400 -> prepared `budget=100`,
  payload фактический, selection=1, mode capacity, без final_fit.
- Независимый probe Initiative default capacity: `cap_mode=fallback_capacity`,
  `cap_budget=100`, `cap_payload=124`, `cap_sel=1`, `final_fit=None`.
  Инспектор больше не видит 124/100 как влезающие в fallback-бюджет.

### 3. F2 / F5 / F1 - остаются закрытыми

- F2: `_writer_extras_tokens` учитывает anchored media/voice/dig/ev-note,
  evidence, closing и `history_assembly_block`; `_insert_writer_extras`
  не теряет extras; legacy adapter ставит `[CAPACITY]`/`fallback_window_exceeded`
  при любом plain-clip; T2/T8/T10 зелёные.
- F5: 15 собранных тестов writer-fallback; T1/T2/T5-T10 через реальный
  `_l2_write_answer`; T1 - factory 1x/legacy 0x; T7 - success path; T8 -
  давление 800/400; T9 - ambiguous split; T10 - legacy capacity. Ложный
  "no loss" тест не вернулся.
- F1: Direct `selection_texts` provenance, strict ordered split, live factory;
  T1/T7 и probe. Initiative default final fit - F6; fallback recompose с
  fallback-моделью проверен отдельным probe: `fallback_calls=1`,
  `<Initiative_Context>` и `<Fresh_Chat_Window>` в теле, prepared
  `fallback_recompose`, budget fallback.
- F4 остаётся nonblocking (`UR11B-RFL-02`): legacy/tool
  `_fallback_adapter_factory` primary as-is, не writer-путь UR-11.4.
  `UR11B-RFL-03` pre-existing, не дефект UR-11b.

### 4. Test integrity

- Nonblocking `UR11B-F8` (`tests/test_ur_d_writer.py`): tiny budget 40 -> 450. Проверено probe с
  принудительным 40: final fit capacity даёт 0 window-строк, поэтому старое
  `0 < markers <= 12` падает; 450 всё ещё tiny относительно 16384 и
  сохраняет исходный allocator-сценарий, assertions не ослаблены. Это
  fixture headroom, не маскировка; capacity-поведение покрыто T5/F9.
- Nonblocking `UR11B-F7` (`tests/test_ur_f_inspector_step1.py`): `model_window` 11000 -> 11400
  retained с r2; при 11000 final fit законно уменьшает prepared thread
  source_ids до 2, старое ожидание 8 относилось к primary allocation; 11400
  сохраняет сценарий, assertions не ослаблены. Final fit покрыт T5/T6/F9.
- T5 теперь default no-fallback; fallback-recompose Initiative с
  fallback-моделью больше не в suite (только независимый probe) -
  nonblocking test gap `UR11B-F10`.

### 5. Pre-existing

На HEAD `a5dbc26f6` и на detached-базе `5261f3db5` одинаково падают 5:
- `tests/test_ur_c_clock.py::TestFallbackAdapterClock::test_generous_budget_keeps_block_intact_same_asof`;
- 4 теста `tests/test_initiative_speech_layers_chat_overrides.py`
  (`_StubService` без `_writer_evidence_capacity`).
Не атрибутируется кандидату.

## Команды и результаты

Окружение: Windows; worktree `...\unified-reply-ur-c-2-context-9dfca0f5eb5f-c196e737`;
`C:\Code\Python\adminbot\.venv\Scripts\python.exe`; `-p no:cacheprovider`.

| Команда | Результат |
|---|---|
| `pytest tests/test_ur_11_writer_fallback.py` | **15 passed** |
| `pytest ...writer_fallback.py tests/test_ur_c_2_live_wiring.py` | **26 passed** |
| `pytest inspector + d04 + writer_fallback` | **109 passed** |
| `pytest live_wiring + C3 proof/FTS + single_owner + context_selection` | **87 passed** |
| `pytest tests/test_direct_chat.py tests/test_ur_turn_engine.py` | **180 passed** |
| `pytest inspector + d04 + writer_fallback + live_wiring + d_writer` | **141 passed** |
| `pytest tests/test_caps_context.py` | **16 passed** |
| pre-existing 5 на HEAD `a5dbc26f6` | **5 failed** |
| те же 5 на detached `5261f3db5` | **5 failed** |
| `py_compile` изменённых `.py` | rc=0 |
| `git diff --check 5261f3db5..a5dbc26f6` | rc=0 |

Точные группы 327/169 Builder не раскрыл по файлам; вместо них прогнаны
перечисленные наборы (15/26/109/87/180/141), включая все затронутые и
соседние области. Это ограничение evidence, не заявка на полный ре-ран.

## Scope / безопасность

- Diff: только `services/direct_chat_service.py`, два test-файла и evidence;
  нет DDL/БД/UI/`web/**`/промптов/`param_catalog`/`model_capacity`/
  `auto_budget`/composer policy/новых классов/событий/флагов/порогов/
  второго allocator.
- `progress_scope.json`, `workflow_state.md`, карты не менялись.
- Deploy/SSH/LLM/прод не вызывались; секретов/приватных данных нет.

## Рекомендованные статусы строк

| Строка | Рекомендация | Причина |
|---|---|---|
| `UR-11.4` | **VERIFIED** | F1/F2/F3/F6/F9/F5 подтверждены; Direct и Initiative default; legacy-путь не active |
| `UR-11` (umbrella) | **VERIFIED** | 11.1/11.7/11.8 уже VERIFIED + 11.4 |
| `UR-11b` | **ACCEPTABLE** | кандидат `a5dbc26f6`, re-review r3 |
| `UR-C` | **NOT CLOSED** | остаются UR-10/12/13/21/23 и др. |
| `UR-10` | **dispatch после accepted HEAD** | proof только с corrected SHA `a5dbc26f6` |
| `UR11B-RFL-01` | **CLOSED** | anchored fixed-block recompose реализован |
| `UR11B-RFL-02` | **BACKLOG** | legacy/tool primary as-is |
| `UR11B-RFL-03` | **BACKLOG** | tool/single Writer selection factory, pre-existing |

## Итог для Orchestrator

Кандидат **принят для подготовки релиза**; blockers нет. Orchestrator может
bind `UR-11.4`/`UR-11` по этому re-review и запускать `UR-10` proof только с
accepted HEAD `a5dbc26f6`. Nonblocking test-scope: F7/F8/F10; product-код
F2/F5 не затронут. Деплой/SSH/LLM не выполнялись; production не проверялся.
