# UR-C cluster A: независимое ревью r1 (UR-09.9 / UR-RES-03 / UR-BAN-03 / UR-21.11)

- Reviewer: independent subagent, DeepSeek V4.1 Flash 1017 (opencode-go/deepseek-v4.1-flash), session `ses_df459523dffeM70mPUg1Qox0to`.
- Время: 2026-11-24, +12:00.
- Кандидат: branch `fix/ur-c-2-context-selection`, base `8cf500325d5349db72bfc3069d86b690b655a0bb`, tip `9312e7accfce3f517309ff52cf9ee5f390e1fdae`; worktree `...\unified-reply-ur-c-2-context-9dfca0f5eb5f-c196e737`; HEAD = origin; worktree clean.
- Источник: `plans/owner_inputs/2026-11-05-unified-reply.md` L31/L164/L301/L481; `requirements-map.json` rows `UR-RES-03`, `UR-09.9`, `UR-21.11`, `UR-BAN-03`; PM final path `d1994066b`; Architect B `710f8e223` (B rows не входят в этот кандидат).
- Режим: read-only; product/tests/plans не правились. Deploy/SSH/LLM/prod/live не вызывались. UI/visual gate не применим (backend-only). Артефакт: только этот файл.

```json
{
  "review": "UR-C cluster A: read-path proof and additive reduction reason_code",
  "verdict": "APPROVED_WITH_PARTIAL_ROWS",
  "verdict_scope": "cluster A rows only; not whole UR-C, not release/deploy/live",
  "base": "8cf500325d5349db72bfc3069d86b690b655a0bb",
  "tip": "9312e7accfce3f517309ff52cf9ee5f390e1fdae",
  "branch": "fix/ur-c-2-context-selection",
  "branch_remote_matches": true,
  "worktree_clean": true,
  "reviewer_session": "ses_df459523dffeM70mPUg1Qox0to",
  "row_status": {"UR-09.9": "VERIFIED", "UR-RES-03": "PARTIAL", "UR-BAN-03": "VERIFIED", "UR-21.11": "PARTIAL"},
  "blockers": [],
  "partial_rows": [
    "UR-RES-03: смысловые caps сняты, физические пределы сохранены, Writer max виден в trace; anti-cycle cap/TTL не выводится в production trace/API, только тестовый repetition_view. Строка не закрывается literal 'видны в трассе'.",
    "UR-21.11: additive reason_code в legacy context-diagnostics есть; legacy UI-карточка его не отображает (только counts), turn-inspector читает selection.dropped. Видимая причина для legacy-пути не появилась; строка PARTIAL."
  ],
  "nonblocking": [
    "URCA-R1-01: BAN-03 test uses relevant ts=10_000 vs background 1_001..1_100, so newest-first would also pass; independent probe with old relevant (ts=100) confirms product behavior; test should be strengthened.",
    "URCA-R1-NB-02: writer unknown-resource test allows any value except 700/4096/16384; existing UR-D test already asserts None, but this test alone is weak.",
    "URCA-R1-NB-03: new L1 test asserts start/end markers, not the full 4200-char question; existing UR-10 test asserts full question; no product gap."
  ],
  "not_verified": [
    "No live/preprod/Telegram/real-model run; tests use fake LLM/memory and SQLite.",
    "No PG/large production load; bounded reads proven on SQLite.",
    "Legacy context-diagnostics reason_code is not rendered by current UI; no screenshot/e2e of the new field.",
    "Anti-cycle cap/TTL not present in turn_trace or an API; only repetition_view helper.",
    "No deploy/SSH/release/live evidence claimed."
  ]
}
```
## 1. Что проверено фактически

Diff ровно 4 файла (+497/-0): `services/direct_context_composer.py` +33 (read-only `reduction_reason_code` + `__all__`); `services/direct_chat_service.py` +7 (additive `reason_code` в двух diagnostics-словарях: live selection и legacy fail-open); `tests/test_ur_c_final_a.py` +321 (8 тестов); `plans/features/unified-reply/evidence/ur-c-final-a/builder-2026-11-24.md` +136 (builder evidence). Продуктовый diff только read-path. DDL/схемы, `web/**`, `param_catalog.py`, `mca_random_source.py`, `requirements.txt`, allocator/thresholds/prompts, `plans/progress_scope.json`, `plans/workflow_state.md` не менялись. `git diff --check` rc=0; `py_compile` rc=0.

### UR-09.9: blocks/source refs/one allocator

Проверен live `_compose_user_content(..., live_selection=True)`: live-путь собирает полную `ContextSelection`, вызывает `_composer.allocate_selection` один раз и материализует payload из `allocated` (`_materialize(allocated)` -> `payload_pairs`/`texts`), а не из отдельного legacy-рендера; `allocate_budget` в success-ветке не вызывается (legacy только fail-open). Тест `test_live_selection_keeps_blocks_and_source_refs`: реальный `DatabaseService` + `_compose_user_content`; в payload есть `<Current_Question>`, `<Conversation_Thread>`, `<Global_Context>`, `<RAG_Memory>`, `<Old_Episode>`; `prepared.event_blocks` содержит `current/thread/global_tail/rag/episode`; source ids `thread {msg:100,msg:101,msg:102}`, `global_tail {msg:100,msg:101}`, `episode msg:990`, `rag fact:5`. Spy: `allocate_selection=1`, `allocate_budget=0`. Вывод: блоки и refs живут в одном live selection; второго резака в success-пути нет. **UR-09.9: VERIFIED.**

### UR-RES-03: no 800/12x200/700; физические пределы

`test_live_l1_has_no_800_or_12x200`: 26 строк окна, 4200-символьный вопрос; `l1_window_rows_raw=26`, `l1_window_rows_selected=26`, `l1_line_chars_cap=0`; в payload все строки, длинные хвосты `Z*450`, начало/хвост вопроса. 800/12x200 на live L1 не применяются. `test_telegram_and_writer_limits_are_traced`: `l1.L1_CLIP_CHARS_MAX == 4096` (Telegram-физика сохранена); `window_line_chars(..., budget=100_000) > 200` (legacy-пол не активный cap); Writer `max_output_tokens=1234` реально уходит в LLM и виден в `turn_trace.writer_payload()["request"]["max_output_tokens"]`; `repetition_view` отдаёт `cap=REPEAT_WINDOW_MAX`, `ttl_seconds=REPEAT_TTL_SECONDS`, `window=1`. `test_writer_does_not_fall_back_to_semantic_700`: неизвестный model/base_url -> `None` или не 700/4096/16384; код `writer_max_output_tokens` физически считает `max_output`/остаток окна и для неизвестного ресурса возвращает `None` (существующий UR-D тест `min(8000, 32768-input)`/`None` это уже покрывает).

Ограничение: anti-cycle cap/TTL в production trace не попадают. `repetition_view` определён только в `style_policy.py` и вызывается только из тестов/старого probe; `style_event_payload`/`StyleOutcome.as_dict` не содержат `cap/ttl`; `turn_trace` не имеет anti-cycle полей. Это расходится с acceptance «антицикл-лимиты ... видны в трассе». **UR-RES-03: PARTIAL** (не блокер продукта: лимиты сохранены; не хватает trace-поля/явного сужения acceptance).

### UR-BAN-03: bounded reads и provenance/relevance

`test_large_context_reads_are_bounded_not_full_scan`: реальный SQLite, 5000 строк; `get_smart_window(...,50)` -> 50, `get_recent_messages(...,1200)` -> 1200; traced `SELECT ... FROM smart_messages` содержат `LIMIT`; `get_recent_messages` при limit>500 идёт keyset-страницами по 500 (`_RECENT_MESSAGES_PAGE_SIZE=500`), max LIMIT 500; `5000` как LIMIT не передаётся. Код `database.py` это подтверждает; полного материализующего скана в этих двух путях нет. `test_relevance_and_provenance_beat_chronological_bulk`: 100 P3 background + P1 thread; budget 120; relevant `msg:999` выживает; background снимается с `reason_code="irrelevant_background"`, survivors <101.

Независимый дискриминирующий probe (reviewer, не в кандидате): relevant thread **старее** bulk: `msg:999` ts=100, background ts=1_001..1_100, budget=60. Результат: `msg:999` выжил, 92 background сняты с `irrelevant_background`; чистый newest-first selector срезал бы именно старый relevant. Product behavior подтверждён; committed test этого не доказывает (в нём relevant ts=10_000, новее bulk). **UR-BAN-03: VERIFIED**; тестовая дискриминация: nonblocking `URCA-R1-01`.

### UR-21.11: additive read-only reason_code

`test_legacy_diagnostics_reason_code`: legacy fail-open (`live_selection=False`, budget=1) -> captured diagnostics `reason_code="physical_overflow"` при `physical_overflow=True`. Реальная ветка вызывает `reduction_reason_code(excluded=..., compressed_or_dropped=..., physical_overflow=...)`. `test_reduction_reason_code_unknown_is_honest`: `None` без сокращения; `"unknown"` при записях без кода; `"compressed"` только compression; фактический `budget_exceeded`; `physical_overflow` приоритетнее. Live path тоже получает поле (`test_live_selection_keeps_blocks...` проверяет наличие ключа). `reduction_reason_code` не бросает, не меняет существующие значения/поведение.

Но UI legacy-карточки (`web/index.html` 7284-7293) отображает только `window/available/payload/recent/old_episode/compressed/excluded/policy`; `directDiagnostics.reason_code` нигде не читается. `ur21ReductionLine` (`web/app.js` 21242-21272) читает `turnDiag.selection.dropped`, а не `/api/direct/context-diagnostics`. Поэтому для legacy-прогона UI по-прежнему покажет «Сокращение: не зафиксировано»; «UI уже умеет» из PM-плана фактически не подтверждается. **UR-21.11: PARTIAL** (backend DTO закрыт; видимая legacy-причина не выведена).
## 2. Findings (stable IDs)

- `URCA-R1-01` (P2, NONBLOCKING_TEST; UR-BAN-03 / PM «relevant old vs bulk»): `tests/test_ur_c_final_a.py:304-312` uses relevant ts=10_000, background ts=1_001..1_100; newest-first would pass. Reviewer probe: relevant ts=100, background ts=1_001..1_100, budget=60 -> `msg:999` survived, 92 background dropped `irrelevant_background`. Expected: committed test with relevant older than bulk. Actual: product behavior verified by probe; test gap. Disposition: nonblocking test improvement; BAN-03 bind supported by reviewer probe.
- `URCA-R1-02` (P2, PARTIAL_ROW; UR-RES-03 «лимиты ... видны в трассе»): `rg -n "repetition_view"` -> only `services/style_policy.py:2215`, tests and `plans/.../w3/_w3_probe.py`; `style_event_payload`/`as_dict` no cap/ttl; `turn_trace` no anti-cycle. Expected: read-only trace field anti-cycle cap/TTL or explicit narrowing. Actual: caps preserved but only test helper; Telegram 4096 is static constant; Writer max in trace. Disposition: PARTIAL/REVIEW; no product blocker; row not bindable VERIFIED literal.
- `URCA-R1-03` (P2, PARTIAL_ROW; UR-21.11; UI-21 `RFL-UI21-6`; PM «UI уже умеет»): `web/index.html:7284-7293` no `directDiagnostics.reason_code`; `web/app.js:21242-21272` `ur21ReductionLine` reads `turnDiag.selection.dropped`; `rg "directDiagnostics\\."` no reason_code. Expected: legacy card/inspector shows reason from new field. Actual: field in DTO, not rendered; legacy UI remains «не зафиксировано». Disposition: PARTIAL/REVIEW; additive backend ok, visible part not closed; UI binding or explicit narrowing needed.
- `URCA-R1-NB-02` (P3, NONBLOCKING_TEST; UR-RES-03 writer-unknown): `test_writer_does_not_fall_back_to_semantic_700` allows any value except 700/4096/16384. Expected: explicit None or capacity-derived. Actual: weaker than existing UR-D None assert. Disposition: backlog test hardening.
- `URCA-R1-NB-03` (P3, NONBLOCKING_TEST; UR-RES-03 4200 question): `test_live_l1_has_no_800_or_12x200` asserts only `ВОПРОС_НАЧАЛО/ВОПРОС_ХВОСТ`, not full text. Expected: full text (as in `test_ur_10`). Actual: full text covered by existing test; new test partial. Disposition: backlog/test hygiene.

Блокеров продукта нет: оба продуктовых изменения аддитивны, read-only, не меняют существующие diagnostics-значения, allocator/thresholds/prompts/UI. `reason_code` не влияет на payload/LLM/отправку.

## 3. Тесты и независимые проверки

Worktree кандидата, `C:\Code\Python\adminbot\.venv\Scripts\python.exe`:

- `pytest tests/test_ur_c_final_a.py -q` -> 8 passed.
- `pytest tests/test_ur_context_selection.py tests/test_ur_10_no_pre_truncation.py tests/test_ur_11_single_owner.py tests/test_ur_d_writer.py -q` -> 89 passed.
- `pytest tests/test_direct_chat.py -q` -> 161 passed.
- `pytest tests/test_ur_d_writer.py tests/test_ur_b_live_wiring.py tests/test_ur_e_speech.py tests/test_ur_c_3_real_fts.py -q` -> 62 passed.
- `pytest tests/test_ur_12_summary_watermark.py tests/test_ur_13_memory_types_scale.py tests/test_ur_c_3_live_proof.py -q` -> 21 passed.
- `pytest tests/test_ur_turn_engine.py tests/test_direct_l1_corrective_r1.py tests/test_direct_l1_l1d_contract.py tests/test_evol_evidence_routing.py tests/test_evol_evidence_window.py tests/test_asap2_boundary_marker.py tests/test_asap2_clar_contract.py tests/test_asap2_telemetry_clar.py -q` -> 254 passed, 3 failed: `test_direct_l1_corrective_r1.py::test_build_l1_context_bot_replies_caps_and_limit` (stale reply-cap assert), 2 `test_asap2_clar_contract.py` (factory revision/parity drift); diff не затрагивает эти пути, required groups их не включают.
- `git diff --check` rc=0; `py_compile` rc=0.

Pre-existing (not attributable to candidate, incidental):

- `tests/test_history_w4_fixes.py` -> 8 failed (stale `_render_thread(projection=...)` in test `_Svc`), builder already noted.
- `tests/test_direct_context_scenarios_asap3.py::TestStaleSummary::test_lag400_middle_topk_under_pressure` -> 1 failed (stale assert/FakeDB), builder already noted.
- additionally `tests/test_asap2_clar_contract.py` (2) and `tests/test_direct_l1_corrective_r1.py` (1): stale/fake-DB asserts, not in required 327; not blocking cluster.

Independent counterexample (reviewer):

```
build_context_selection(current="напомни про бюджет", thread=[msg:999 ts=100],
  background=[msg:1..100 ts=1001..1100], budget=60)
-> survivors include msg:999; 92 background dropped reason_code=irrelevant_background
```

It deliberately makes relevant older than bulk to distinguish relevance from newest-first; product passes, committed test does not, hence `URCA-R1-01`.

## 4. Scope / source / gate

- Covered rows: `UR-09.9`, `UR-RES-03`, `UR-BAN-03`, `UR-21.11` (source L164/L31/L481/L301).
- Whole UR-C: **not closed**. Bind: `UR-09.9`, `UR-BAN-03`; PARTIAL: `UR-RES-03`, `UR-21.11`; B rows `UR-21.18`, `UR-23.6`, `UR-13`, `UR-13.8` are outside this candidate and remain open (Architect B `710f8e223`, PM `d1994066b`).
- Release gate: **blocked** (not all UR-C rows; no whole-UR-C closure; deploy not performed/claimed). No production/live evidence substitutes literal acceptance.
- Residual/backlog: `URCA-R1-02` (anti-cycle trace), `URCA-R1-03` (legacy reason UI), `URCA-R1-01`/`NB-02`/`NB-03` (test hardening), pre-existing stale tests above. Owner is not QA; live/prod checks belong to agents, not claimed here.

## 5. Verdict

**APPROVED_WITH_PARTIAL_ROWS** for the cluster A read-path candidate: product diff is correct, additive and non-regressing; `UR-09.9` and `UR-BAN-03` bind, `UR-RES-03` and `UR-21.11` remain PARTIAL on literal acceptance. Whole UR-C/release not closed; next action is either a small UI binding for legacy reason_code plus an anti-cycle trace field (two additive changes), or an explicit narrowing of those two row acceptances; B decisions are separate.