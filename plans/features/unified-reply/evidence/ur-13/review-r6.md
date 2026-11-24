# UR-13 / UR-13.8 - independent review r6 (proof-only B1)

- Дата: **2026-11-24 15:42 +12:00** (2026-11-24 03:42Z).
- Роль: **Reviewer** (независимо от Builder; продукт/тесты/карта/`progress_scope.json`/
  `workflow_state.md` не правились; только этот артефакт).
- Кандидат: branch `fix/ur-13-memory-types`, base `8cf500325`, tip
  **`8919a7c2e7a7b82424d28defa8f2b9029a0d006e`**; worktree чистый, tip = origin (`0 0`),
  push не выполнялся.
- Architect: `710f8e223`,
  `plans/features/unified-reply/evidence/ui21/arch-final-b-2026-11-24.md`
  (`UR-C-B-ARCH-2026-11-24`): `UR-13`/`UR-13.8` - proof-only, target VERIFIED after
  independent review; PG memory NOT_APPLICABLE; literal millions not acceptance.
- PM/path: PM final `c49f8a97...`; линия `8cf500325`.
- Evidence Builder: `plans/features/unified-reply/evidence/ur-13/builder-2026-11-24.md`.
- Rows: `UR-13`, `UR-13.8` (UR-C).

```json
{
  "review": "UR-13 / UR-13.8 proof-only real SQLite + bounded reads",
  "verdict": "APPROVED",
  "candidate": "8919a7c2e7a7b82424d28defa8f2b9029a0d006e",
  "base": "8cf500325",
  "branch": "fix/ur-13-memory-types",
  "branch_synced_with_origin": true,
  "candidate_tree_clean": true,
  "product_diff": "0 files (tests + evidence only)",
  "architect": "710f8e223 (UR-C-B-ARCH-2026-11-24)",
  "reviewed_rows": ["UR-13", "UR-13.8"],
  "recommended_rows": {
    "UR-13": "VERIFIED",
    "UR-13.8": "VERIFIED"
  },
  "documented_residuals": [
    "URC-B-13.8-NB-01 literal millions not simulated; bounded/LIMIT invariant + 20k seed is the finite acceptance (architect)"
  ],
  "blockers": [],
  "nonblocking_findings": ["UR13-R6-NB-01", "UR13-R6-NB-02", "UR13-R6-NB-03", "UR13-R6-NB-04"],
  "pre_existing_unattributed": [
    "tests/test_history_w4_fixes.py 8 failures (stale _render_thread stub)",
    "tests/test_direct_context_scenarios_asap3.py::test_lag400_middle_topk_under_pressure failure (stale Asap3FakeDB, file not in required 327)"
  ],
  "whole_ur_c": false,
  "release_gate": "RED: whole UR-C not closed; UR-13/13.8 bind; remaining UI/21.*, 12.1/12.4, 13.1/13.4/13.8 residuals and UR-A dependency",
  "deploy": "none",
  "production_claims": "none; deterministic preprod tests + local SQLite only"
}
```

## 1. Candidate delta (actual)

`git diff --name-status 8cf500325..HEAD` - ровно 2 файла; **продуктовый diff = 0**:

- `tests/test_ur_13_memory_types_scale.py` - M, +128/-3, 11 тестов (8 прежних + 3 новых);
  sha256 `436c010493f8cea2920c3ef2684d244af8d301ef3515aad90e998133c8eaf836`.
- `plans/features/unified-reply/evidence/ur-13/builder-2026-11-24.md` - M, evidence;
  sha256 `b48df598de7880c380f2808fa02ce714ebe3346d8a707c84524eee714bc805ce`.

`config/`, `requirements.txt`, `services/pg_db.py`, `services/embedding_control_plane.py`,
`services/mca_retrieval_context.py`, `services/summary_memory.py`, `services/database.py`,
DDL/схема/миграции, `web/**`, `param_catalog.py`, `mca_random_source.py`, промпты/пороги/
allocator, `progress_scope.json`, `workflow_state.md` не менялись. Deploy/SSH/LLM/прод
не вызывались.

## 2. UR-13 - real SQLite retrieval, не fake

`test_real_sqlite_retrieval_channels_and_sources` на реальном
`DatabaseService(":memory:")`:

- Засеяны message `ZXOLDMESSAGE` (id=100, ts=1000), `graph_facts`
  `ZXGRAPHFACT` (через `insert_graph_fact`, FTS), `lore_stories` `ZXLORETOPIC`
  (через `upsert_lore_story`; `list_lore_stories` реально читает строку).
- `mca_retrieval_context.retrieve(db, MemoryManager(db, None), RetrievalRequest(
  chat_id=CHAT, query="ZXOLDMESSAGE ZXGRAPHFACT ZXLORETOPIC",
  channels=("lexical","vector","episode"), top_k=10))`:
  `status == RETRIEVAL_OK`; `channels_used` содержит lexical/vector/episode;
  `chat_ids == (CHAT,)`; `len(candidates) <= top_k`.
- Реально найдены: lexical message с `ZXOLDMESSAGE`; `graph_fact` с
  `ZXGRAPHFACT`; episode с `ZXLORETOPIC`; у кандидатов есть `id`/`sent_at >= 0`.
- `_ensure_vec_retry` возвращает False (сетевой embedding-edge не дергается);
  `_vec_available=False`; vector-нога - честный fallback, не подмена fake-данными.

`test_vector_search_fts_fallback_old_and_bounded`: `save_archive_fact` +
`MemoryManager.vector_search` при `_vec_available=False` реально возвращает
`ZXARCHIVEOLD` из `smart_archive_facts`; traced SQL `smart_archive_facts`
содержит `LIMIT ?`, параметр `<= 5`.
- `test_pg_is_companion_not_memory_backend`: `inspect.getsource(pg_db)` не содержит
  `smart_messages`/`graph_facts`/`lore_stories`/`mca_retrieval_context`. Это
  согласуется с architect §4.2 (PG DDL: `bot_settings`, `bot_roles`, `bot_admins`,
  `chat_lore_history` и т.п.; memory-таблиц нет) - PG companion, не второй memory-backend.
  Статическая проверка (NB-03), не real-PG run, но architect переклассифицировал
  PG-memory в NOT_APPLICABLE.

UR-13 - **VERIFIED** по proof-only контракту architect: реальный SQLite,
`mca_retrieval_context.retrieve`, lexical/graph/episode каналы, vector-fallback,
PG companion. Вектор - fallback (`_vec_available=False`), не реальный KNN/provider
(NB-02); architect это принял как честную деградацию, не fake.

## 3. UR-13.8 - bounded/LIMIT на 20k seed

Расширен `test_large_seed_bounded_paging_and_old_retrieval` (20 000 реальных
`smart_messages`, timestamps 1..20000):

- `get_smart_window(CHAT, 0, 500)` -> ровно 500 самых новых в ASC
  (`window[0]=19501`, `window[-1]=20000`); код `database.py:8598-8614`:
  `WHERE chat_id=? AND timestamp>=? ORDER BY timestamp DESC LIMIT ?` + reverse.
- `MemoryManager(db, None).search_long_term(CHAT, ["СТАРЫЙМАРКЕР"], 5)` находит
  сообщение **id=1** (text обновлён на маркер, FTS-строка) старше окна 2000.
- Traced `execute`: `len(page_params) >= 5`; `max(page_params) <= 500`;
  `5 in page_params`; `20_000` не передаётся; все `SELECT ... FROM smart_messages`
  в проверяемом пути содержат `LIMIT`; max LIMIT-параметр = 500.
- `get_recent_messages(2000)` по-прежнему 4 страницы <=500 (2000 строк,
  ts 18001..20000); прежние assert'ы сохранены.

Literal millions не симулировались - это documented residual
`URC-B-13.8-NB-01` (architect: не acceptance). Bounded/LIMIT invariant +
20k seed - finite acceptance. UR-13.8 - **VERIFIED**.

## 4. Прогоны (фактические, Windows worktree)

`C:\Code\Python\adminbot\.venv\Scripts\python.exe`, `-p no:cacheprovider`:

- `tests/test_ur_13_memory_types_scale.py` - **11 passed** (3.82s).
- required 327 (`test_ur_turn_engine`, `test_er08_limits_context`,
  `test_p0b_current_question_priority`, `test_asap2_boundary_marker`,
  `test_direct_l1_l1d_contract`, `test_evol_evidence_window`,
  `test_ur_context_selection`, `test_ur_bot_output_history`) - **327 passed**
  (15.32s).
- required 89 (`test_asap7_direct_l1`, `test_ur_b_live_wiring`,
  `test_ur_d_writer`, `test_ur_e_speech`) - **89 passed** (9.04s).
- required 241 (`test_ur_f_inspector_step1` 59 + `test_direct_chat` 161 +
  `test_history_isolation` 21) - **241 passed** (21.43s).
- required 60 (`test_ur_c_3_live_proof` 5 + `test_ur_c_3_real_fts` 10 +
  UR-11a 12 + UR-11b 15 + UR-10 7 + live 11) - **60 passed** (9.39s).
- `py_compile tests/test_ur_13_memory_types_scale.py` - rc=0.
- `git diff --check 8cf500325..HEAD` - rc=0.

## 5. Nonblocking findings

- **UR13-R6-NB-01 (literal millions).** Реальный корпус 20k, не миллионы;
  literal millions не симулировались. Architect: не acceptance; residual
  `URC-B-13.8-NB-01`. Не блокер.
- **UR13-R6-NB-02 (vector leg).** `channels_used` включает vector, но
  `_vec_available=False`: это fallback, не реальный KNN/embedding-provider;
  отдельный `test_vector_search_fts_fallback...` доказывает честную деградацию.
  Architect принял vector-fallback; real-provider не заявляется.
- **UR13-R6-NB-03 (PG static).** `test_pg_is_companion...` - source-string check
  имён таблиц, не real-PG run; architect переклассифицировал PG-memory в
  NOT_APPLICABLE; новых PG DDL нет.
- **UR13-R6-NB-04 (chat scope assertion).** В retrieval-тесте
  `candidate.chat_id in (None, CHAT)` допускает None (проекция graph_fact);
  сильнее `result.chat_ids == (CHAT,)`; чужой chat_id не появляется.
**Pre-existing, не атрибутируется:** `tests/test_history_w4_fixes.py` - 8 failed/
27 passed (stale `_render_thread`); broad
`tests/test_direct_context_scenarios_asap3.py::TestStaleSummary::test_lag400_middle_topk_under_pressure`
- 1 failed (наблюдал `AttributeError: 'Asap3FakeDB' object has no attribute 'db'`
в `_memorize_direct_reply`; файл не в required 327 и не в diff; Builder описывал
другой stale-assert 74 vs <=60 - расхождение режима прогона, не кандидат).

## 6. Строки, scope, RFL

- **UR-13 - VERIFIED.** Real-SQLite retrieve, lexical/graph/episode каналы,
  vector-fallback, chat scope/top_k, PG companion; product diff 0. Residual:
  real vector provider/KNN не упражнялся (NB-02), PG static (NB-03).
- **UR-13.8 - VERIFIED.** Bounded/LIMIT invariant, `get_smart_window` и
  `search_long_term` на 20k, old id=1, no 20000 parameter, 4 pages preserved;
  literal millions - documented residual `URC-B-13.8-NB-01`.
- **Whole UR-C не закрыт.** Release gate RED: остаются UI/21.*, 12.1/12.4 и
  зависимости UR-A; новые гейты/очереди не вводились; owner QA не назначался.
- Scope: только tests/evidence; DDL/config/requirements/pg_db/embedding/UI/
  param/QRNG не менялись; `progress_scope.json`/`workflow_state.md` не тронуты;
  deploy/SSH/LLM/прод не вызывались.
- RFL без изменений: `UR13-R5-NB-01..04`, `UR23-R1-NB-01..04`,
  `UR12-R1-NB-01..03`, `UR11*`, `UR10-R1-NB-01..04`, `URC2B-R2-NB-02/03`,
  `URC3-*`, `URC-B-13.8-NB-01`. Новые: `UR13-R6-NB-01..04`.
- Ограничения: preprod, без live/LLM/PG; vector provider не упражнялся;
  visual gate не применим (UI не менялся).

## 7. Очистка

Temp probes `C:\Users\main\AppData\Local\Temp\opencode\ur13-r6-probe\` удалены после
прогона. В репозитории создан только этот артефакт.
