# UR-10 proof review - tests-only pre-truncation proof (1fa1fbc22)

Роль: **Reviewer** (независимо от Builder). Дата: 2026-11-24 (UTC). Режим: read-only review; единственная запись - этот артефакт в master checkout. Продукт, тесты, карта, `progress_scope.json`, `workflow_state.md` не менялись. Deploy/SSH/LLM/прод не вызывались.

```json
{
  "review": "UR-10 proof (UR-10/10.0/10.2/10.5) - tests-only pre-truncation proof",
  "verdict": "APPROVED",
  "candidate": "1fa1fbc228f28db615964a213f0d8b7f271e2c9f",
  "base": "a5dbc26f6",
  "branch": "fix/ur-c-2-context-selection",
  "branch_synced_with_origin": true,
  "candidate_tree_clean": true,
  "plan_ref": "plans/features/unified-reply/evidence/ur-10/next-cluster-2026-11-24.md (faffe0a20)",
  "architect_ref": "628800dd0 (5.3 п.4)",
  "scope": {
    "product_diff": 0,
    "tests_added": ["tests/test_ur_10_no_pre_truncation.py (sha256 d6c569c1db8f3e473bec9901224d89983daecf2656b690f6a515a54fa090309b)"],
    "evidence_added": ["plans/features/unified-reply/evidence/ur-10/builder-2026-11-24.md (sha256 c29a1d8614ac649365f13d4f85b6e294bd3733c571c633f333da0a85902956b9)"],
    "forbidden_paths_touched": [],
    "map_scope_prompt_diff": 0
  },
  "reviewed_rows": ["UR-10", "UR-10.0", "UR-10.2", "UR-10.5"],
  "recommended_rows": {"UR-10": "VERIFIED", "UR-10.0": "VERIFIED", "UR-10.2": "VERIFIED", "UR-10.5": "VERIFIED"},
  "partial_rows_cleared": 4,
  "blockers": [],
  "blocking_findings": [],
  "nonblocking_findings": ["UR10-R1-NB-01", "UR10-R1-NB-02", "UR10-R1-NB-03", "UR10-R1-NB-04"],
  "pre_existing_unattributed": [
    "tests/test_initiative_speech_layers_chat_overrides.py: 4 failed (StubService has no _writer_evidence_capacity)",
    "tests/test_ur_c_clock.py::TestFallbackAdapterClock::test_generous_budget_keeps_block_intact_same_asof: 1 failed"
  ],
  "whole_ur_c": false,
  "release_gate": "RED: 28 PENDING UR-C + dependency UR-A after binding of the 4 rows",
  "deploy": "none",
  "production_claims": "none; deterministic preprod tests only"
}
```

## 1. Что реально проверено (команды и результаты)

Кандидат: ветка `fix/ur-c-2-context-selection`, base `a5dbc26f6`, tip `1fa1fbc228f28db615964a213f0d8b7f271e2c9f`; рабочее дерево чистое, tip совпадает с `origin` ветки. Диф кандидата: только `tests/test_ur_10_no_pre_truncation.py` (+325) и `plans/features/unified-reply/evidence/ur-10/builder-2026-11-24.md` (+99).

| Проверка | Команда | Результат |
|---|---|---|
| Scope | `git diff --name-status a5dbc26f6..1fa1fbc22` | 2 файла, оба A: тест + evidence |
| Product diff | `git diff --name-only a5dbc26f6..1fa1fbc22 -- . ':!plans' ':!tests' ':!docs'` | пусто (0) |
| Новые тесты, worktree кандидата | `pytest tests/test_ur_10_no_pre_truncation.py -q -p no:cacheprovider` | **7 passed** |
| Новые тесты, независимый чистый checkout | detached worktree на `1fa1fbc22` | **7 passed** (9.55s) |
| Смежные модули (импортируемые новым тестом) | `pytest tests/test_direct_chat.py tests/test_ur_turn_engine.py tests/test_ur_c_2_live_wiring.py` | **191 passed** |
| `git diff --check` | `a5dbc26f6..1fa1fbc22` | rc=0 |
| `py_compile` нового теста | venv python | rc=0 |
| Pre-existing failures | те же 5 тестов на base `a5dbc26f6` в scratch checkout | те же 5 падений (не атрибутируются кандидату) |

Реально вызываемый код под тестами: `_run_direct` -> реальный `DirectChatService._plan_direct_l1` -> `_resolve_turn_slot_meta` -> `_l1.build_l1_context` и затем `_execute_turn`; `_build_user_content` -> `_composer.build_context_selection/allocate_selection`; `generate_initiative_reply` -> `_composer.build_context_selection`, `_l1.render_window_lines`, `_l2_write_answer` (стаб только чтобы захватить kwargs); `_l1.resolve_l1_context_budget` вызывается реально. Monkeypatch стоит на внешних границах: `resolve_l1_context_budget` (только оконный proof), `auto_budget.resolve_stage_budget`, `model_capacity.resolve_stage_window/fallback_window_for_model`, `resolve_l1_model`, `authorize_l1_call`, `hot.get`, persona/character/preflight, `_l2_write_answer` (захват). Продуктовый код под проверкой не подменялся.

Инспектированные пути: `services/direct_chat_service.py` (8200-8283 `_l1_reply_block`/`_resolve_turn_slot_meta`; 8904-8974 и 9096-9178 `_plan_direct_l1`/L1 call site; 10768-10790 `_l2_write_answer`; 13460-13515 provenance `selection_texts`; 15061-15106 `_render_current_question`; 19150-19245 initiative L1; 19290-19414 initiative L2 selection/render; 19730-19773 initiative writer call), `services/direct_l1.py` (1679-1757 константы/`window_line_chars`; 2138-2263 `resolve_l1_context_budget`; 2434-2754 `build_l1_context`, preallocated/legacy, `_cap_context guard_only`), `services/model_capacity.py` (584-591 `window_is_verified`), `tests/test_ur_turn_engine.py` (35-125 harness), `tests/test_direct_chat.py` (FakeLLM/FakeMemory/_make_service/_message), `tests/test_ur_10_no_pre_truncation.py`.

## 2. Falsifiability: независимые мутации продукта (в отдельном scratch checkout)

Каждая мутация применялась к `1fa1fbc22` в отдельном detached worktree, запускался ровно соответствующий тест, файл восстанавливался побайтово (sha256 совпал после каждого прогона).

| Мутация (старое поведение) | Ожидание | Факт |
|---|---|---|
| M1b: активный L1 `preallocated=True` -> `False` (legacy 20/200) | fail | **FAILED** (KeyError `l1_window_rows_selected`, тест падает на мете selected) |
| M2: `_render_current_question` обрезает вопрос до 800 | fail | **FAILED** `test_live_l1_question_has_no_800_cap` |
| M3: legacy L1 больше не применяет 20 строк | fail | **FAILED** строка 110 (`[msg:5]` присутствует) |
| M4a: initiative `render_window_lines(..., 12)` | fail | **FAILED** строка 216 (нет строк 13-24) |
| M4b: initiative `line_chars=200` | fail | **FAILED** строка 217 (нет `Z*450`) |
| M5: initiative writer получает `max_tokens=700` | fail | **FAILED** строка 218 |
| M6: fallback-clamp в `resolve_l1_context_budget` отключён | fail | **FAILED** строка 300 (source не `model_window_fallback`) |
| M7: reply preserve -> физический срез 400 | fail | **FAILED** строка 259 (неполный reply) |
| M8: реальный cut owner `direct_l1.py` рендерит окно с `line_chars=200` | fail | **FAILED** строка 85 (нет `Z*450`) |
| M9: `build_l1_context` режет P0 current до 800 | fail | **FAILED** строка 258 (неполный current) |
| M1a: активный call site передаёт `line_chars=200` (preallocated остаётся True) | fail | **PASSED** - параметр не является cut owner, см. NB-02 |
| M10: первый проход `_project` получает только 20 строк | fail | **PASSED** - продукт после history-note пересчитывает окно на полном candidate (direct_l1.py:2638); мутация не эмулирует 20-cap, вывода нет |

Прямые runtime-пробы на кандидате (без изменения файлов):
- P1 (tight budget, UR-10.2 "no second cut"): `build_l1_context(preallocated=True, budget=1600, current 2000, reply 2000)` -> оба P0 полные, `used_tokens=1640`, `overflow=True`, `window_rows_selected=0`. Второго semantic cut P0 нет, overflow честный.
- P2 (preallocated): `line_chars=0` и `line_chars=200` дают идентичный текст; `Z*450` сохраняется.

## 3. Строки: binding

**UR-10 -> VERIFIED.** Acceptance (карта): "Пред-усечение смыслового входа удалено из активного маршрута: ввод L1/L2 формируется из отобранных фрагментов и бюджета стадии."
- L1 direct: `test_live_l1_keeps_all_rows_and_long_lines` через реальный `_plan_direct_l1`: 26 строк, `l1_window_rows_raw=26`, `l1_window_rows_selected=26` (из status единственного allocator), полные хвосты `Z*450`, `[msg]`-маркеры; мутации M1b/M8 падают.
- L2 direct: `_build_user_content` отдаёт все 26 строк в blocks; `out_fallback["selection_texts"] == tuple(blocks)`, `selection_payload_tokens` совпадает с суммой `count_tokens`.
- L2 initiative: `generate_initiative_reply` -> selection содержит 24 строки и полные `Z*450`.
- Ограничение: оконный proof изолирует бюджет monkeypatch'ем `resolve_l1_context_budget`; сам бюджет проверяется в UR-10.5.

**UR-10.0 -> VERIFIED.** Acceptance: способы пред-усечения удалены из активного маршрута, старые пути совместимы отдельно и не влияют на новый.
- 800: вопрос 4200 символов доходит целиком (`ВОПРОС_НАЧАЛО` и `ВОПРОС_ХВОСТ`); M2 падает.
- 700: initiative call site не передаёт `max_tokens`; в `_l2_write_answer` нет `max_tokens=700`; в `services/` grep = 0; M5 падает.
- 12: initiative рендерит 24 строки, не 12; M4a падает.
- 200: активный L1 сохраняет полные хвосты (M8 падает при 200 в реальном cut owner).
- Legacy: `preallocated=False` сохраняет 20 строк (`[msg:5]` нет, `[msg:6]`/`[msg:25]` есть) и cap 200 (`window_line_chars(...)=200`, длинная строка срезана); M3 падает, если legacy перестаёт резать.
- Active preallocated: все 25 строк.

**UR-10.2 -> VERIFIED.** Acceptance: `build_l1_context` принимает отобранные фрагменты, полный текст важных сообщений, маркеры reply и рассчитанный бюджет стадии.
- current ~3003 и reply ~3000 полные; `[user:77]` и `(ответ на msg:5)` на месте; `clip_body` после сборки reply не вызывается; `window_rows_selected=6`, `overflow=False`, `used_tokens<=budget`; M7 (reply 400) и M9 (current 800) падают.
- "Второй semantic cut" отсутствует: preallocated + `_cap_context(guard_only=True)`; на tight budget прямая проба P1 (2000+2000 @1600) сохраняет оба P0, `used_tokens=1640`, `overflow=True`; свойство связано с UR-C-1 `review-r2.md` (b381a13de) и не отменено этим кандидатом (product diff 0).
- Reply >4096 - pre-existing `UR11A-R1-NB3`, вне acceptance.

**UR-10.5 -> VERIFIED.** Acceptance: бюджет по реальной L1-модели, включая dedicated slot и fallback; L1 получает осмысленный selected window, не случайный хвост 20x200.
- `resolve_l1_context_budget` (реальная функция): без fallback бюджет = stage `effective_input_budget` (8000), `source=model_window`; с fallback - минимум двух бюджетов, `source=model_window_fallback`, `effective_limit <= available_input_budget`, `fallback_model=fb-small`; M6 падает при отключении минимума.
- `_resolve_turn_slot_meta` (реальный метод): `slot=l1_slot`, `budget_source=model_window_fallback`, `fallback_model` из hot main-модели, бюджет > 0 и <= fallback-бюджета.
- Граница: внутренности `model_capacity`/`auto_budget` инжектированы (внешняя граница), не перепроверяются здесь; наследуется из UR-11a. См. NB-03.

## 4. Nonblocking findings

| id | severity | статус | где | expected | actual | disposition |
|---|---|---|---|---|---|---|
| UR10-R1-NB-01 | Info | OPEN_NONBLOCKING | мета/status assert'ы теста | мета отражает фактический cut | `meta["l1_line_chars_cap"]=0` жёстко задан в call site (direct_chat_service.py:8974); `status["window_preserved"]=True` жёстко в preallocated ветке (direct_l1.py:2709) | BACKLOG_ONLY: доказательство держат контентные assert'ы, они дискриминируют (M8/M9) |
| UR10-R1-NB-02 | Info | OPEN_NONBLOCKING | preallocated API `line_chars` | параметр управляет капом строки | рендер окна в preallocated жёстко `line_chars=0` (direct_l1.py:2647); передача 200 не меняет вывод (M1a, P2) | BACKLOG_ONLY: избыточный параметр/док, усечения нет |
| UR10-R1-NB-03 | Info | OPEN_NONBLOCKING | UR-10.5 proof | доказать резолв реального окна | арифметика продукта доказана при инжектированной границе stage/fallback; внутренности резолвера наследуются | BACKLOG_ONLY: без новых runtime-заявлений |
| UR10-R1-NB-04 | Info | OPEN_NONBLOCKING | UR-10.2 tight budget | тест сам дискриминирует "no second cut" | тест использует generous budget 20000; свойство подтверждено пробой P1 + UR-C-1 review-r2 | BACKLOG_ONLY: усилить тест при следующем касании L1 |

## 5. Pre-existing, не атрибутируется кандидату

- `tests/test_initiative_speech_layers_chat_overrides.py`: 4 failed (`_StubService` без `_writer_evidence_capacity`) - те же 4 на base `a5dbc26f6`.
- `tests/test_ur_c_clock.py::TestFallbackAdapterClock::test_generous_budget_keeps_block_intact_same_asof`: failed на base и на tip.
- Причина: product diff кандидата = 0, эти тесты кандидат не меняет. В текущий corrective scope не входят.

## 6. Счётчики и гейт

- По карте (`counts_2026_11_24_ur_11b`): total 262, VERIFIED 177, PENDING 85; UR-C 66 = 34 V / 32 P, partial 4.
- После binding 4 строк: **181 / 81**, UR-C **38 / 28**, partial 0. PM-план `next-cluster-2026-11-24.md` указывал 179/83 от pre-UR-11b базы (175/87) и устарел на 2; Orchestrator должен пересчитать по фактической карте.
- Whole UR-C **не закрыт**; release gate остаётся красным (28 PENDING UR-C + зависимость UR-A). Новых гейтов нет.

## 7. RFL и next action

- RFL: reply >4096 (UR11A-R1-NB3); усиление тестовой дискриминации меты (NB-01/NB-04); резолвер окна вне этого proof (NB-03).
- Артефакт меняет только этот файл; `requirements-map.json`, `progress_scope.json`, `workflow_state.md` не трогались. Deploy/SSH/LLM не вызывались.
- Next action: Orchestrator/PM может привязать `UR-10`, `UR-10.0`, `UR-10.2`, `UR-10.5` к `1fa1fbc22` (covers_row_acceptance=true, partial снять) и продолжить очередь UR-C; whole UR-C не закрывать.
